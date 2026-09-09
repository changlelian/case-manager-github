"""Safe, file-backed storage for assistant skills."""

from __future__ import annotations

from dataclasses import dataclass
import os
from pathlib import Path
import re
import tempfile
from typing import Any

from django.conf import settings
import yaml


_SKILL_FILENAME = 'SKILL.md'
_SLUG_RE = re.compile(r'^[a-z0-9]+(?:-[a-z0-9]+)*$')
_METADATA_FIELDS = {
    'name', 'slug', 'enabled', 'priority', 'scope', 'keywords',
    'semantic_intent', 'action',
}
_SCOPES = {'global', 'scenario'}
_ACTIONS = {'fixed_reply', 'prompt_constraint'}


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
    if scope not in _SCOPES:
        raise AiSkillValidationError('Skill scope is invalid.')
    if action not in _ACTIONS:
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


def _skill_root() -> Path:
    configured_root = Path(settings.AI_SKILL_DIRECTORY).expanduser()
    if configured_root.exists() and configured_root.is_symlink():
        raise AiSkillStorageError('The skill root cannot be a symbolic link.')
    return configured_root.resolve()


def _ensure_root(*, create: bool) -> Path:
    root = _skill_root()
    try:
        if create:
            root.mkdir(parents=True, exist_ok=True)
        elif not root.exists():
            raise AiSkillNotFoundError('The skill root does not exist.')
    except OSError as error:
        raise AiSkillStorageError('The skill root could not be accessed.') from error
    if root.is_symlink() or not root.is_dir():
        raise AiSkillStorageError('The skill root is not a safe directory.')
    return root


def _skill_path(slug: str, *, create_directory: bool = False) -> Path:
    slug = _validate_slug(slug)
    root = _ensure_root(create=create_directory)
    skill_directory = root / slug
    if not skill_directory.is_relative_to(root):
        raise AiSkillStorageError('Skill path escapes the configured root.')
    try:
        if create_directory:
            skill_directory.mkdir(exist_ok=True)
        elif not skill_directory.exists():
            raise AiSkillNotFoundError('The skill does not exist.')
    except OSError as error:
        raise AiSkillStorageError('The skill directory could not be accessed.') from error
    if skill_directory.is_symlink() or not skill_directory.is_dir():
        raise AiSkillStorageError('The skill directory is not safe.')
    path = skill_directory / _SKILL_FILENAME
    if not path.is_relative_to(root) or path.is_symlink():
        raise AiSkillStorageError('The skill file is not safe.')
    return path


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
        metadata = yaml.safe_load(''.join(lines[1:closing_index]))
    except yaml.YAMLError as error:
        raise AiSkillValidationError('Skill front matter is malformed.') from error
    if not isinstance(metadata, dict) or set(metadata) != _METADATA_FIELDS:
        raise AiSkillValidationError('Skill metadata fields are invalid.')
    body = ''.join(lines[closing_index + 1:])
    try:
        return AiSkill(body=body, **metadata)
    except TypeError as error:
        raise AiSkillValidationError('Skill metadata is invalid.') from error


def load_skill(slug: str) -> AiSkill:
    """Load one validated skill by its safe slug."""
    path = _skill_path(slug)
    return _parse_skill(path)


def list_skills() -> list[AiSkill]:
    """Load all skills, highest-priority first."""
    root = _ensure_root(create=False)
    skills = []
    try:
        entries = list(root.iterdir())
    except OSError as error:
        raise AiSkillStorageError('The skill root could not be listed.') from error
    for entry in entries:
        if entry.is_symlink():
            raise AiSkillStorageError('Symbolic links are not allowed in skill storage.')
        if entry.is_dir() and (entry / _SKILL_FILENAME).exists():
            skills.append(load_skill(entry.name))
    return sorted(skills, key=lambda skill: (-skill.priority, skill.slug))


def enabled_skills() -> list[AiSkill]:
    """Return enabled skills in evaluation order."""
    return [skill for skill in list_skills() if skill.enabled]


def write_skill(skill: AiSkill) -> AiSkill:
    """Atomically persist a validated skill without exposing partial contents."""
    if not isinstance(skill, AiSkill):
        raise AiSkillValidationError('write_skill requires an AiSkill.')
    path = _skill_path(skill.slug, create_directory=True)
    rendered = '---\n' + yaml.safe_dump(
        _metadata_for(skill),
        allow_unicode=True,
        default_flow_style=False,
        sort_keys=False,
    ) + '---\n' + skill.body
    temporary_name = None
    try:
        with tempfile.NamedTemporaryFile(
            mode='w',
            encoding='utf-8',
            dir=path.parent,
            prefix='.skill-',
            suffix='.tmp',
            delete=False,
        ) as temporary_file:
            temporary_name = temporary_file.name
            temporary_file.write(rendered)
            temporary_file.flush()
            os.fsync(temporary_file.fileno())
        os.replace(temporary_name, path)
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
    return skill


def delete_skill(slug: str) -> None:
    """Delete only the exact SKILL.md file for a safe slug."""
    path = _skill_path(slug)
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
