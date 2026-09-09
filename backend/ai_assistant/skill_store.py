"""Safe, file-backed storage for assistant skills."""

from __future__ import annotations

from collections.abc import Mapping
from contextlib import contextmanager
from dataclasses import dataclass
import logging
import os
from pathlib import Path
import re
import stat
import tempfile
from typing import Any

from django.conf import settings
import yaml
from yaml.constructor import ConstructorError
from yaml.resolver import BaseResolver


_SKILL_FILENAME = 'SKILL.md'
logger = logging.getLogger(__name__)
_SLUG_RE = re.compile(r'^[a-z0-9]+(?:-[a-z0-9]+)*$')
_METADATA_FIELDS = {
    'name', 'slug', 'enabled', 'priority', 'scope', 'keywords',
    'semantic_intent', 'action',
}
_SCOPES = {'global', 'scenario'}
_ACTIONS = {'fixed_reply', 'prompt_constraint'}


class _UniqueKeySafeLoader(yaml.SafeLoader):
    """Safe YAML loader that rejects ambiguous mapping keys."""


def _construct_unique_mapping(
    loader: _UniqueKeySafeLoader,
    node: yaml.nodes.MappingNode,
    deep: bool = False,
) -> dict[object, object]:
    mapping = {}
    for key_node, value_node in node.value:
        key = loader.construct_object(key_node, deep=deep)
        try:
            if key in mapping:
                raise ConstructorError(
                    'while constructing a mapping',
                    node.start_mark,
                    'found a duplicate key',
                    key_node.start_mark,
                )
        except TypeError as error:
            raise ConstructorError(
                'while constructing a mapping',
                node.start_mark,
                'found an unhashable key',
                key_node.start_mark,
            ) from error
        mapping[key] = loader.construct_object(value_node, deep=deep)
    return mapping


_UniqueKeySafeLoader.add_constructor(
    BaseResolver.DEFAULT_MAPPING_TAG,
    _construct_unique_mapping,
)


class AiSkillError(Exception):
    """Base exception for skill-store errors."""


class AiSkillValidationError(AiSkillError, ValueError):
    """A skill's slug, metadata, or body is invalid."""


class AiSkillStorageError(AiSkillError):
    """The configured skill storage could not be safely accessed."""


class AiSkillNotFoundError(AiSkillStorageError):
    """The requested valid skill does not exist."""


@dataclass(frozen=True)
class AiSkill:
    name: str
    slug: str
    enabled: bool
    priority: int
    scope: str
    keywords: tuple[str, ...]
    semantic_intent: str
    action: str
    body: str

    def __post_init__(self) -> None:
        keywords = _validate_values(
            name=self.name,
            slug=self.slug,
            enabled=self.enabled,
            priority=self.priority,
            scope=self.scope,
            keywords=self.keywords,
            semantic_intent=self.semantic_intent,
            action=self.action,
            body=self.body,
            allow_keyword_tuple=True,
        )
        object.__setattr__(self, 'keywords', tuple(keywords))


@dataclass(frozen=True)
class AiSkillSnapshot:
    """A validated skill and its exact on-disk bytes for safe restoration."""

    skill: AiSkill
    content: bytes


def _validate_slug(slug: object) -> str:
    if not isinstance(slug, str) or not _SLUG_RE.fullmatch(slug):
        raise AiSkillValidationError('Skill slug is invalid.')
    return slug


def _validate_values(
    *,
    name: object,
    slug: object,
    enabled: object,
    priority: object,
    scope: object,
    keywords: object,
    semantic_intent: object,
    action: object,
    body: object,
    allow_keyword_tuple: bool = False,
) -> list[str]:
    if not isinstance(name, str) or not name.strip():
        raise AiSkillValidationError('Skill name must be nonblank text.')
    _validate_slug(slug)
    if type(enabled) is not bool:
        raise AiSkillValidationError('Skill enabled must be a boolean.')
    if type(priority) is not int or not 0 <= priority <= 1000:
        raise AiSkillValidationError('Skill priority must be between 0 and 1000.')
    if not isinstance(scope, str) or scope not in _SCOPES:
        raise AiSkillValidationError('Skill scope is invalid.')
    if not isinstance(action, str) or action not in _ACTIONS:
        raise AiSkillValidationError('Skill action is invalid.')
    valid_keyword_type = isinstance(keywords, list) or (
        allow_keyword_tuple and isinstance(keywords, tuple)
    )
    if not valid_keyword_type or any(
        not isinstance(keyword, str) or not keyword.strip()
        for keyword in keywords
    ):
        raise AiSkillValidationError('Skill keywords must be a list of nonblank strings.')
    if not isinstance(semantic_intent, str):
        raise AiSkillValidationError('Skill semantic_intent must be text.')
    if not isinstance(body, str) or not body.strip():
        raise AiSkillValidationError('Skill body must be nonblank text.')
    if scope == 'global' and action == 'fixed_reply':
        raise AiSkillValidationError('Global skills cannot use fixed_reply.')
    if scope == 'scenario' and not keywords and not semantic_intent.strip():
        raise AiSkillValidationError(
            'Scenario skills require keywords or a semantic intent.',
        )
    return list(keywords)


def _exists_or_link(path: Path) -> bool:
    try:
        os.lstat(path)
    except FileNotFoundError:
        return False
    except OSError as error:
        raise AiSkillStorageError('The skill path could not be inspected.') from error
    return True


def _is_link_or_reparse_point(path: Path) -> bool:
    try:
        path_stat = os.lstat(path)
    except OSError as error:
        raise AiSkillStorageError('The skill path could not be inspected.') from error
    reparse_attribute = getattr(stat, 'FILE_ATTRIBUTE_REPARSE_POINT', 0x400)
    return (
        stat.S_ISLNK(path_stat.st_mode)
        or bool(getattr(path_stat, 'st_file_attributes', 0) & reparse_attribute)
    )


def _validate_configured_root(path: Path) -> Path:
    absolute_path = path if path.is_absolute() else Path.cwd() / path
    current = Path(absolute_path.anchor)
    for part in absolute_path.parts[1:]:
        current /= part
        if _exists_or_link(current) and _is_link_or_reparse_point(current):
            raise AiSkillStorageError(
                'Symbolic links and reparse points are not allowed in skill storage.',
            )
    try:
        return absolute_path.resolve()
    except OSError as error:
        raise AiSkillStorageError('The skill root could not be resolved.') from error


def _validate_path_under_root(root: Path, path: Path) -> None:
    """Reject links/reparse points and confirm each existing component stays rooted."""
    if not path.is_relative_to(root):
        raise AiSkillStorageError('Skill path escapes the configured root.')
    current = root
    if _is_link_or_reparse_point(current):
        raise AiSkillStorageError('The skill root is not a safe directory.')
    for part in path.relative_to(root).parts:
        current /= part
        if not _exists_or_link(current):
            return
        if _is_link_or_reparse_point(current):
            raise AiSkillStorageError(
                'Symbolic links and reparse points are not allowed in skill storage.',
            )
        try:
            resolved_current = current.resolve(strict=True)
        except OSError as error:
            raise AiSkillStorageError('The skill path could not be resolved.') from error
        if not resolved_current.is_relative_to(root):
            raise AiSkillStorageError('Skill path escapes the configured root.')


def _skill_root() -> Path:
    return _validate_configured_root(
        Path(settings.AI_SKILL_DIRECTORY).expanduser(),
    )


def _ensure_root(*, create: bool) -> Path:
    root = _skill_root()
    try:
        if create:
            root.mkdir(parents=True, exist_ok=True)
        elif not root.exists():
            raise AiSkillNotFoundError('The skill root does not exist.')
    except OSError as error:
        raise AiSkillStorageError('The skill root could not be accessed.') from error
    if _is_link_or_reparse_point(root) or not root.is_dir():
        raise AiSkillStorageError('The skill root is not a safe directory.')
    return root


def _skill_path(slug: str, *, create_directory: bool = False) -> Path:
    slug = _validate_slug(slug)
    root = _ensure_root(create=create_directory)
    skill_directory = root / slug
    _validate_path_under_root(root, skill_directory)
    try:
        if create_directory:
            skill_directory.mkdir(exist_ok=True)
        elif not skill_directory.exists():
            raise AiSkillNotFoundError('The skill does not exist.')
    except OSError as error:
        raise AiSkillStorageError('The skill directory could not be accessed.') from error
    _validate_path_under_root(root, skill_directory)
    if not skill_directory.is_dir():
        raise AiSkillStorageError('The skill directory is not safe.')
    path = skill_directory / _SKILL_FILENAME
    _validate_path_under_root(root, path)
    return path


def _acquire_skill_lock(lock_file) -> None:
    if os.name == 'nt':
        import msvcrt

        lock_file.seek(0, os.SEEK_END)
        if lock_file.tell() == 0:
            lock_file.write(b'\0')
            lock_file.flush()
        lock_file.seek(0)
        msvcrt.locking(lock_file.fileno(), msvcrt.LK_LOCK, 1)
        return

    import fcntl

    fcntl.flock(lock_file.fileno(), fcntl.LOCK_EX)


def _release_skill_lock(lock_file) -> None:
    if os.name == 'nt':
        import msvcrt

        lock_file.seek(0)
        msvcrt.locking(lock_file.fileno(), msvcrt.LK_UNLCK, 1)
        return

    import fcntl

    fcntl.flock(lock_file.fileno(), fcntl.LOCK_UN)


@contextmanager
def skill_lock(slug: str):
    """Hold an inter-process lock for one validated skill slug."""
    slug = _validate_slug(slug)
    root = _ensure_root(create=True)
    lock_path = root / f'.{slug}.lock'
    _validate_path_under_root(root, lock_path)
    try:
        lock_file = lock_path.open('a+b')
    except OSError as error:
        raise AiSkillStorageError('The skill lock could not be opened.') from error

    acquired = False
    try:
        try:
            _acquire_skill_lock(lock_file)
            acquired = True
        except OSError as error:
            raise AiSkillStorageError('The skill lock could not be acquired.') from error
        yield
    finally:
        if acquired:
            try:
                _release_skill_lock(lock_file)
            except OSError:
                pass
        try:
            lock_file.close()
        except OSError:
            pass


def _metadata_for(skill: AiSkill) -> dict[str, Any]:
    return {
        'name': skill.name,
        'slug': skill.slug,
        'enabled': skill.enabled,
        'priority': skill.priority,
        'scope': skill.scope,
        'keywords': list(skill.keywords),
        'semantic_intent': skill.semantic_intent,
        'action': skill.action,
    }


def _parse_skill(path: Path) -> AiSkill:
    try:
        content = path.read_text(encoding='utf-8')
    except FileNotFoundError as error:
        raise AiSkillNotFoundError('The skill does not exist.') from error
    except UnicodeError as error:
        raise AiSkillValidationError('The skill file must be valid UTF-8.') from error
    except OSError as error:
        raise AiSkillStorageError('The skill could not be read.') from error

    lines = content.splitlines(keepends=True)
    if not lines or lines[0].strip() != '---':
        raise AiSkillValidationError('Skill files need YAML front matter.')
    closing_index = next(
        (index for index, line in enumerate(lines[1:], 1) if line.strip() == '---'),
        None,
    )
    if closing_index is None:
        raise AiSkillValidationError('Skill front matter is not closed.')
    try:
        metadata = yaml.load(
            ''.join(lines[1:closing_index]),
            Loader=_UniqueKeySafeLoader,
        )
    except yaml.YAMLError as error:
        raise AiSkillValidationError('Skill front matter is malformed.') from error
    if not isinstance(metadata, dict) or set(metadata) != _METADATA_FIELDS:
        raise AiSkillValidationError('Skill metadata fields are invalid.')
    body = ''.join(lines[closing_index + 1:]).strip()
    try:
        skill = AiSkill(body=body, **metadata)
    except AiSkillValidationError:
        raise
    except (TypeError, ValueError) as error:
        raise AiSkillValidationError('Skill metadata is invalid.') from error
    if skill.slug != path.parent.name:
        raise AiSkillValidationError('Skill metadata slug does not match its directory.')
    return skill


def load_skill(slug: str) -> AiSkill:
    """Load one validated skill by its safe slug."""
    path = _skill_path(slug)
    return _parse_skill(path)


def snapshot_skill(slug: str) -> AiSkillSnapshot:
    """Capture a validated skill together with its exact file content."""
    path = _skill_path(slug)
    skill = _parse_skill(path)
    try:
        content = path.read_bytes()
    except FileNotFoundError as error:
        raise AiSkillNotFoundError('The skill does not exist.') from error
    except OSError as error:
        raise AiSkillStorageError('The skill could not be read.') from error
    return AiSkillSnapshot(skill=skill, content=content)


def list_skills() -> list[AiSkill]:
    """Load all skills, highest-priority first."""
    try:
        root = _ensure_root(create=False)
    except AiSkillNotFoundError:
        return []
    skills = []
    try:
        entries = list(root.iterdir())
    except OSError as error:
        raise AiSkillStorageError('The skill root could not be listed.') from error
    for entry in entries:
        _validate_path_under_root(root, entry)
        if entry.is_dir() and (entry / _SKILL_FILENAME).exists():
            try:
                skills.append(load_skill(entry.name))
            except AiSkillError:
                # Individual skill content is administrator-provided and may
                # be sensitive; never include it in logs.
                logger.warning('ai_skill_ignored_invalid')
    return sorted(skills, key=lambda skill: (-skill.priority, skill.slug))


def enabled_skills() -> list[AiSkill]:
    """Return enabled skills in evaluation order."""
    return [skill for skill in list_skills() if skill.enabled]


def _coerce_skill(skill: AiSkill | Mapping[str, object]) -> AiSkill:
    if isinstance(skill, AiSkill):
        return skill
    if not isinstance(skill, Mapping):
        raise AiSkillValidationError('write_skill requires an AiSkill or mapping.')
    expected_fields = _METADATA_FIELDS | {'body'}
    if set(skill) != expected_fields:
        raise AiSkillValidationError('Skill fields are invalid.')
    try:
        return AiSkill(**dict(skill))
    except AiSkillValidationError:
        raise
    except (TypeError, ValueError) as error:
        raise AiSkillValidationError('Skill fields are invalid.') from error


def _remove_new_empty_skill_directory(root: Path, directory: Path) -> None:
    try:
        _validate_path_under_root(root, directory)
        directory.rmdir()
    except (AiSkillStorageError, OSError):
        pass


def _render_skill(skill: AiSkill) -> bytes:
    try:
        rendered = '---\n' + yaml.safe_dump(
            _metadata_for(skill),
            allow_unicode=True,
            default_flow_style=False,
            sort_keys=False,
        ) + '---\n' + skill.body
        return rendered.encode('utf-8')
    except (yaml.YAMLError, UnicodeError) as error:
        raise AiSkillValidationError('Skill content could not be serialized.') from error


def write_skill(skill: AiSkill | Mapping[str, object]) -> AiSkill:
    """Atomically persist a validated skill without exposing partial contents."""
    skill = _coerce_skill(skill)
    rendered = _render_skill(skill)
    root = _ensure_root(create=True)
    skill_directory = root / skill.slug
    _validate_path_under_root(root, skill_directory)
    directory_already_exists = _exists_or_link(skill_directory)
    path = _skill_path(skill.slug, create_directory=True)
    temporary_name = None
    write_complete = False
    try:
        with tempfile.NamedTemporaryFile(
            mode='wb',
            dir=path.parent,
            prefix='.skill-',
            suffix='.tmp',
            delete=False,
        ) as temporary_file:
            temporary_name = temporary_file.name
            temporary_file.write(rendered)
            temporary_file.flush()
            os.fsync(temporary_file.fileno())
        _validate_path_under_root(path.parent.parent, path.parent)
        _validate_path_under_root(path.parent.parent, path)
        os.replace(temporary_name, path)
        write_complete = True
    except OSError as error:
        raise AiSkillStorageError('The skill could not be written.') from error
    finally:
        if temporary_name:
            try:
                os.unlink(temporary_name)
            except FileNotFoundError:
                pass
            except OSError:
                pass
        if not directory_already_exists and not write_complete:
            _remove_new_empty_skill_directory(root, path.parent)
    return skill


def restore_skill(snapshot: AiSkillSnapshot) -> AiSkill:
    """Atomically restore an exact, previously captured skill file."""
    if (
        not isinstance(snapshot, AiSkillSnapshot)
        or not isinstance(snapshot.skill, AiSkill)
    ):
        raise AiSkillValidationError('Skill snapshot is invalid.')
    if not isinstance(snapshot.content, bytes):
        raise AiSkillValidationError('Skill snapshot is invalid.')
    root = _ensure_root(create=True)
    path = _skill_path(snapshot.skill.slug, create_directory=True)
    temporary_name = None
    try:
        with tempfile.NamedTemporaryFile(
            mode='wb',
            dir=path.parent,
            prefix='.skill-',
            suffix='.tmp',
            delete=False,
        ) as temporary_file:
            temporary_name = temporary_file.name
            temporary_file.write(snapshot.content)
            temporary_file.flush()
            os.fsync(temporary_file.fileno())
        _validate_path_under_root(root, path.parent)
        _validate_path_under_root(root, path)
        os.replace(temporary_name, path)
    except OSError as error:
        raise AiSkillStorageError('The skill could not be restored.') from error
    finally:
        if temporary_name:
            try:
                os.unlink(temporary_name)
            except FileNotFoundError:
                pass
            except OSError:
                pass
    return snapshot.skill


def delete_skill(slug: str) -> None:
    """Delete only the exact SKILL.md file for a safe slug."""
    path = _skill_path(slug)
    _validate_path_under_root(path.parent.parent, path.parent)
    _validate_path_under_root(path.parent.parent, path)
    try:
        path.unlink()
    except FileNotFoundError as error:
        raise AiSkillNotFoundError('The skill does not exist.') from error
    except OSError as error:
        raise AiSkillStorageError('The skill could not be deleted.') from error
    try:
        path.parent.rmdir()
    except OSError:
        pass
