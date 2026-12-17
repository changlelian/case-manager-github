"""Smoke test a bundle without contacting a platform or connecting to real hardware."""
import argparse
import json
import os
import shutil
import struct
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path


def inspect_bundle(path, target):
    magic = b'MZ' if target == 'windows' else b'\x7fELF\x02\x01'
    with path.open('rb') as source:
        assert source.read(len(magic)) == magic, f'Invalid {target} launcher'
    with zipfile.ZipFile(path) as archive:
        suffix = '.exe' if target == 'windows' else ''
        for binary in ('node', 'electron'):
            info = archive.getinfo(binary + suffix)
            if target == 'linux':
                assert info.create_system == 3 and (info.external_attr >> 16) & 0o100, binary
            with archive.open(info) as src:
                assert src.read(len(magic)) == magic, binary
        files = archive.namelist()
        for file in ('resources/app/main.cjs', 'runner/desktop/main.cjs', 'runner/desktop/headless.mjs',
                     'runner/run.mjs', 'runner/platform-retry.mjs', 'runner/midscene-test.mjs',
                     'runner/skill-context.mjs', 'runner/exploration.mjs', 'runner/page-recovery.mjs',
                     'runner/node_modules/@midscene/android/package.json'):
            assert file in files, file
        assert any('sharp-' + ('win32' if target == 'windows' else 'linux') + '-x64/' in f
                   and f.endswith('.node') for f in files), 'Missing native sharp'
        assert not any(f.endswith(('/automation-node.json', '.session', '/.env')) for f in files)
        print('Archive check OK', target, json.loads(archive.read('runner/package.json'))['version'])


if __name__ == '__main__':
    target = 'windows' if sys.platform == 'win32' else 'linux'
    parser = argparse.ArgumentParser()
    parser.add_argument('--dist', type=Path, default=Path(__file__).resolve().parents[1]/'dist')
    parser.add_argument('--cache', type=Path)
    parser.add_argument('--inspect', action='store_true', help='Only check the Windows and Linux archives')
    args = parser.parse_args()
    if args.inspect:
        for os_name in ('windows', 'linux'):
            inspect_bundle(args.dist/f'{os_name}-x64.bin', os_name)
        raise SystemExit(0)
    inspect_bundle(args.dist/f'{target}-x64.bin', target)
    with tempfile.TemporaryDirectory(dir=args.cache) as work:
        exe = Path(work).resolve() / ('test.exe' if target == 'windows' else 'test')
        shutil.copy(args.dist/f'{target}-x64.bin', exe)
        record = json.dumps(dict(id=1, platform='android', ticket='init_'+'a'*43,
                                 origin='http://127.0.0.1:1')).encode()
        with exe.open('ab') as file:
            file.write(record + struct.pack('<I', len(record)) + b'CMNODE01')
        exe.chmod(0o700)
        result = subprocess.run([str(exe), '--self-test'], timeout=240, cwd=work,
                                env=dict(os.environ, XDG_CACHE_HOME=work, LOCALAPPDATA=work),
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        print(result.stdout.decode('utf8', errors='replace'))
        if result.returncode or b'Offline check OK' not in result.stdout:
            raise SystemExit('Packaged runner failed the offline check')
