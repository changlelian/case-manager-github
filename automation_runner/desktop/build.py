"""Build x64 hosts with pinned Electron and Node runtimes. No node keys in the output."""
import argparse
from contextlib import contextmanager
import hashlib
import json
import os
import shutil
import subprocess
import tarfile
import time
import urllib.request
import zipfile
from pathlib import Path

DESKTOP = Path(__file__).resolve().parent
ROOT = DESKTOP.parent
ELECTRON = "45.8.1"
NODE = "24.12.0"
CHECKSUMS = {
    'LICENSE.node': '537308465103a306d0e3eecf42632b4ff1b48aaaec044e9fc10a78c81fd00b34',
    'electron-v45.8.1-win32-x64.zip': '79952d052efe63056a11e868b1261585222a2bad42591d92ee90e7c0e10d1178',
    'electron-v45.8.1-linux-x64.zip': 'd481723fa62485b11f9fb475f8d22b4d5646f39a500d4b4767f105c98140ed97',
    'node-linux-x64.tgz': '0312687a29c9503f8c17a7892e8e5e7c46e8971c14130d787b3e828187e3ffe7',
    'node-win-x64.tgz': 'f39c9ab442bc598889a374c3ee806ba64ce88c859bf414ab757436f37d7b3cec',
}


def digest(file):
    with file.open('rb') as stream:
        return hashlib.file_digest(stream, 'sha256').hexdigest()


def payload_files():
    yield ROOT.parent/'frontend/public/favicon-aotai.png', 'runner/desktop/icon.png'
    for folder, extensions in ((ROOT, ('.mjs', '.cs', '.html')),
                               (DESKTOP, ('.mjs', '.cjs', '.html', '.css', '.js', '.png'))):
        for file in sorted(folder.iterdir()):
            if file.is_file() and not file.name.endswith('.test.mjs') and (
                    file.suffix in extensions or file == ROOT/'package.json'):
                yield file, 'runner/' + file.relative_to(ROOT).as_posix()


def source_digest():
    files = [file for file, _ in payload_files()]
    files.extend([ROOT/'package-lock.json', DESKTOP/'build.py', DESKTOP/'verify.py'])
    files.extend(sorted((DESKTOP/'launcher').glob('*.go')))
    result = hashlib.sha256()
    for file in files:
        result.update(file.relative_to(ROOT.parent).as_posix().encode() + b'\0')
        result.update(hashlib.sha256(file.read_bytes()).digest())
    return result.hexdigest()


def current(output, fingerprint):
    try:
        info = json.loads(output.with_suffix('.json').read_bytes())
        return (info['source'] == fingerprint and output.stat().st_size == info['size']
                and digest(output) == info['sha256'])
    except (OSError, ValueError, KeyError, TypeError):
        return False


@contextmanager
def build_lock(cache):
    # The development server and a manual build can share the runtime cache.
    with (cache/'runner-build.lock').open('a+b') as lock:
        if os.name == 'nt':
            import msvcrt
            lock.seek(0)
            while True:
                try:
                    msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
                    break
                except PermissionError:
                    time.sleep(0.5)
        else:
            import fcntl
            fcntl.flock(lock, fcntl.LOCK_EX)
        yield


def publish(staging, output):
    # Windows can hold the previous bundle open for an in-progress download.
    deadline = time.monotonic() + 20
    while True:
        try:
            staging.replace(output)
            return
        except PermissionError:
            if os.name != 'nt' or time.monotonic() >= deadline:
                raise
            time.sleep(0.5)


def download(file, url):
    if not file.exists():
        part = file.with_suffix('.part')
        with urllib.request.urlopen(url, timeout=300) as source, part.open('wb') as dest:
            shutil.copyfileobj(source, dest)
        part.replace(file)
    if digest(file) != CHECKSUMS[file.name]:
        raise ValueError(f'Checksum mismatch: {file}')
    return file


def runtime(cache, target):
    system = 'win32' if target == 'windows' else 'linux'
    electron = f'electron-v{ELECTRON}-{system}-x64.zip'
    shell = download(cache / electron, f'https://github.com/electron/electron/releases/download/v{ELECTRON}/{electron}')
    package = 'node-win-x64' if target == 'windows' else 'node-linux-x64'
    node = download(cache / f'{package}.tgz', f'https://registry.npmjs.org/{package}/-/{package}-{NODE}.tgz')
    deps = cache / f'deps-{system}'
    lock = digest(ROOT / 'package-lock.json')
    archive = cache / f'{electron}-{NODE}-{lock[:14]}-v2.zip'
    if archive.exists():
        return archive
    deps.mkdir(exist_ok=True)
    for f in ('package.json', 'package-lock.json'):
        shutil.copy(ROOT / f, deps / f)
    subprocess.run([shutil.which('npm.cmd' if os.name == 'nt' else 'npm'), 'ci', '--ignore-scripts',
                    '--no-audit', '--no-fund', '--prefer-offline', f'--os={system}', '--cpu=x64', '--libc=glibc'],
                   cwd=deps, check=True)
    part = archive.with_suffix('.part')
    with zipfile.ZipFile(part, 'w', zipfile.ZIP_DEFLATED, compresslevel=3) as out:
        with zipfile.ZipFile(shell) as z:
            for info in z.infolist():
                if info.is_dir() or info.filename == 'resources/default_app.asar':
                    continue
                out.writestr(info, z.read(info))
        out.write(download(cache/'LICENSE.node', f'https://raw.githubusercontent.com/nodejs/node/v{NODE}/LICENSE'), 'LICENSE.node')
        with tarfile.open(node) as tgz:
            name = 'node.exe' if target == 'windows' else 'node'
            info = zipfile.ZipInfo(name)
            info.create_system = 3
            info.external_attr = 0o100755 << 16
            out.writestr(info, tgz.extractfile('package/bin/' + name).read(), zipfile.ZIP_DEFLATED)
        for file in sorted((deps / 'node_modules').rglob('*')):
            if file.is_file() and '.bin' not in file.parts and not file.is_symlink() and file.name != '.env':
                out.write(file, 'runner/' + file.relative_to(deps).as_posix())
    part.replace(archive)
    return archive


def build(target, cache, dist, fingerprint):
    from verify import inspect_bundle

    print('Building', target, flush=True)
    archive = cache / f'{target}-runtime.zip'
    shutil.copyfile(runtime(cache, target), archive)
    with zipfile.ZipFile(archive, 'a', zipfile.ZIP_DEFLATED) as bundle:
        # ZIPs cross-built on Windows must carry POSIX executable bits in the central directory.
        if target == 'linux':
            for program in ('node', 'electron', 'chrome-sandbox', 'chrome_crashpad_handler',
                            'runner/node_modules/@esbuild/linux-x64/bin/esbuild',
                            'runner/node_modules/@ffmpeg-installer/linux-x64/ffmpeg'):
                info = bundle.getinfo(program)
                info.create_system = 3
                info.external_attr = 0o100755 << 16
        for file, name in payload_files():
            bundle.write(file, name)
        bundle.writestr('resources/app/package.json', json.dumps({
            'name': 'case-runner', 'version': json.loads((ROOT/'package.json').read_text())['version'],
            'main': 'main.cjs',
        }))
        bundle.writestr('resources/app/main.cjs', "require('../../runner/desktop/main.cjs')\n")
    env = dict(os.environ, GOOS=target, GOARCH='amd64', CGO_ENABLED='0', GO111MODULE='off',
               GOCACHE=str(cache/'go-cache'), GOTMPDIR=str(cache))
    flags = f'-s -w -X main.digest={digest(archive)} -X main.payloadSize={archive.stat().st_size}'
    if target == 'windows':
        flags += ' -H=windowsgui'
    output = dist / f'{target}-x64.bin'
    part = cache / f'{target}.bin'
    go = shutil.which('go') or cache/'go'/'bin'/('go.exe' if os.name == 'nt' else 'go')
    subprocess.run([go, 'build', '-trimpath', '-ldflags', flags, '-o', str(part), '.'],
                   cwd=DESKTOP/'launcher', env=env, check=True)
    with part.open('ab') as dest, archive.open('rb') as src:
        shutil.copyfileobj(src, dest)
    # Publish only a completed archive, including on servers with the cache on a separate volume.
    staging = output.with_suffix('.part')
    shutil.move(part, staging)
    try:
        inspect_bundle(staging, target)
        info = {'source': fingerprint, 'size': staging.stat().st_size, 'sha256': digest(staging),
                'version': json.loads((ROOT/'package.json').read_bytes())['version']}
        if source_digest() != fingerprint:
            raise RuntimeError('Sources changed during packaging. Rebuild required.')
        metadata = output.with_suffix('.json.part')
        metadata.write_text(json.dumps(info), encoding='utf-8')
        publish(staging, output)
        metadata.replace(output.with_suffix('.json'))
        print(output, info['sha256'], flush=True)
    finally:
        staging.unlink(missing_ok=True)


def package(targets, cache, dist, ensure=False):
    with build_lock(cache):
        fingerprint = source_digest()
        for target in targets:
            output = dist / f'{target}-x64.bin'
            if ensure and current(output, fingerprint):
                print('Up to date:', target, flush=True)
                continue
            build(target, cache, dist, fingerprint)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--cache', type=Path, default=os.getenv('AUTOMATION_RUNNER_CACHE') or ROOT/'build')
    parser.add_argument('--dist', type=Path, default=ROOT/'dist')
    parser.add_argument('--target', choices=['windows', 'linux', 'all'], default='all')
    parser.add_argument('--ensure', action='store_true', help='Only rebuild missing, outdated or damaged bundles')
    args = parser.parse_args()
    for folder in [args.cache, args.dist]:
        folder.mkdir(exist_ok=True, parents=True)
    targets = ['windows', 'linux'] if args.target == 'all' else [args.target]
    package(targets, args.cache.resolve(), args.dist.resolve(), args.ensure)
