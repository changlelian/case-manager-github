"""Build x64 hosts with pinned Electron and Node runtimes. No node keys in the output."""
import argparse
import hashlib
import json
import os
import shutil
import subprocess
import tarfile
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


def build(target, cache, dist):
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
        bundle.write(ROOT.parent/'frontend/public/favicon-aotai.png', 'runner/desktop/icon.png')
        for file in ROOT.iterdir():
            if (file.suffix in ('.mjs', '.cs', '.html') and not file.name.endswith('.test.mjs')) or file.name == 'package.json':
                bundle.write(file, 'runner/' + file.name)
        for file in DESKTOP.iterdir():
            if file.suffix in ('.mjs', '.cjs', '.html', '.css', '.js', '.png') and not file.name.endswith('.test.mjs'):
                bundle.write(file, 'runner/desktop/' + file.name)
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
    subprocess.run(['go', 'build', '-trimpath', '-ldflags', flags, '-o', str(part), '.'],
                   cwd=DESKTOP/'launcher', env=env, check=True)
    with part.open('ab') as dest, archive.open('rb') as src:
        shutil.copyfileobj(src, dest)
    # Publish only a completed archive, including on servers with the cache on a separate volume.
    staging = output.with_suffix('.part')
    shutil.move(part, staging)
    staging.replace(output)
    print(output, digest(output), flush=True)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--cache', type=Path, default=ROOT/'build')
    parser.add_argument('--dist', type=Path, default=ROOT/'dist')
    parser.add_argument('--target', choices=['windows', 'linux', 'all'], default='all')
    args = parser.parse_args()
    for folder in [args.cache, args.dist]:
        folder.mkdir(exist_ok=True, parents=True)
    for os_name in (['windows', 'linux'] if args.target == 'all' else [args.target]):
        build(os_name, args.cache.resolve(), args.dist.resolve())
