"""Install and run a local, cache-only Windows Redis. Never touches system services."""
import argparse
import hashlib
import os
from pathlib import Path
import platform
import re
import secrets
import shutil
import socket
import subprocess
import tempfile
import zipfile

from dotenv import dotenv_values
from redis import Redis, RedisError

BASE = Path(__file__).resolve().parent
HOME = BASE.parent / '.runtime'
ENV = BASE / '.env'
PACKAGE = 'Redis-8.12.2-Windows-x64-msys2'
URL = f'https://github.com/redis-windows/redis-windows/releases/download/8.12.2/{PACKAGE}.zip'
SHA256 = '885bbe7c561448d65b7330a74b173a215a9003ef6299eaf765d6e0f9f775c16a'
SERVER = HOME / PACKAGE / 'redis-server.exe'
PREFIX = 'redis://:'
END = '@127.0.0.1:16379/0'


def install(archive):
    if os.name != 'nt' or platform.machine().lower() not in ('amd64', 'x86_64'):
        raise SystemExit('Windows x64 required.')
    HOME.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=HOME) as temp:
        if not archive:
            archive = Path(temp) / 'redis.zip'
            subprocess.run(['curl.exe', '--fail', '--location', '--retry', '2', '--max-time', '300',
                            '--proto', '=https', '-o', str(archive), URL], check=True)
        if hashlib.sha256(archive.read_bytes()).hexdigest() != SHA256:
            raise SystemExit('Redis archive checksum mismatch. Nothing installed.')
        with zipfile.ZipFile(archive) as package:
            package.extractall(temp)
        if not SERVER.exists():
            shutil.move(str(Path(temp) / PACKAGE), HOME)
    if not SERVER.exists():
        raise SystemExit('Missing redis-server.exe')
    if not dotenv_values(ENV, interpolate=False).get('AUTOMATION_REDIS_URL'):
        with socket.socket() as sock:
            sock.bind(('127.0.0.1', 16379))
        with ENV.open('a', encoding='utf8') as config:
            config.write(f'\nAUTOMATION_REDIS_URL={PREFIX}{secrets.token_hex(32)}{END}\n')
    print('Redis installed. Keep backend/.env private.')


def run():
    url = os.getenv('AUTOMATION_REDIS_URL', dotenv_values(ENV, interpolate=False).get('AUTOMATION_REDIS_URL'))
    if not SERVER.exists() or not url:
        return
    match = re.fullmatch(re.escape(PREFIX) + '([a-f0-9]{64})' + re.escape(END), url)
    if not match:
        print('External Redis configuration. Skipping portable server.')
        return
    try:
        with Redis.from_url(url, socket_connect_timeout=1, socket_timeout=1) as client:
            if client.ping():
                print('Local Redis already running.')
                return
    except RedisError:
        pass
    # Avoid writing the password into argv, a log or redis.conf.
    config = f"""bind 127.0.0.1
port 16379
protected-mode yes
requirepass {match[1]}
save ""
appendonly no
maxmemory 128mb
maxmemory-policy allkeys-lru
"""
    raise SystemExit(subprocess.run([str(SERVER), '-'], cwd=SERVER.parent, input=config.encode()).returncode)


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--install', action='store_true')
    parser.add_argument('--archive', type=Path)
    args = parser.parse_args()
    if args.install:
        install(args.archive)
    else:
        run()
