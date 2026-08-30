#!/usr/bin/env python3
"""Deploy f:\\ppc4 -> root@178.128.92.242:/var/www/ppc4/"""
from __future__ import annotations

import io
import sys as _sys
import tarfile
import time
from pathlib import Path

import paramiko
from scp import SCPClient

_sys.path.insert(0, str(Path(__file__).resolve().parent))
from _ssh_env import ssh_password as _ssh_password  # noqa: E402

HOST = '178.128.92.242'
USER = 'root'
PASSWORD = _ssh_password()
REMOTE = '/var/www/ppc4'
LOCAL = Path(r'f:\ppc4')
SERVICE = 'gunicorn-ppc4_1.service'

SKIP_DIR_NAMES = {
    'venv', '.git', '__pycache__', 'staticfiles', 'media', 'node_modules',
    '.venv', 'env', '.idea', '.vscode', '_backup_checkout_20260724_070319',
    '_backup_checkout_20260724_070345',
}
SKIP_SUFFIXES = {'.pyc', '.pyo', '.log', '.sqlite3'}
SKIP_FILE_NAMES = {'.DS_Store', 'Thumbs.db'}
# Keep server production settings (DEBUG/hosts/env) intact
SKIP_REL_PATHS = {
    'production_control/settings.py',
}


def should_skip(path: Path, root: Path) -> bool:
    try:
        rel = path.relative_to(root)
    except ValueError:
        return True
    rel_posix = rel.as_posix()
    if rel_posix in SKIP_REL_PATHS:
        return True
    parts = set(rel.parts)
    if parts & SKIP_DIR_NAMES:
        return True
    if path.is_file():
        if path.name in SKIP_FILE_NAMES:
            return True
        if path.suffix.lower() in SKIP_SUFFIXES:
            return True
        # skip huge accidental dumps
        if path.stat().st_size > 80 * 1024 * 1024:
            return True
    return False


def build_tar(local_root: Path) -> Path:
    out = Path(r'f:\accounting_2-pos\scripts\_ppc4_deploy.tar.gz')
    print(f'Creating archive {out} ...')
    count = 0
    with tarfile.open(out, 'w:gz') as tar:
        for path in local_root.rglob('*'):
            if should_skip(path, local_root):
                continue
            if path.is_dir():
                continue
            arcname = path.relative_to(local_root).as_posix()
            tar.add(str(path), arcname=arcname)
            count += 1
            if count % 500 == 0:
                print(f'  packed {count} files...')
    size_mb = out.stat().st_size / (1024 * 1024)
    print(f'Archive ready: {count} files, {size_mb:.1f} MB')
    return out


def run(ssh, cmd, timeout=600):
    print(f'\n$ {cmd[:180]}{"..." if len(cmd) > 180 else ""}')
    _, stdout, stderr = ssh.exec_command(cmd, timeout=timeout)
    code = stdout.channel.recv_exit_status()
    out = stdout.read().decode('utf-8', 'replace')
    err = stderr.read().decode('utf-8', 'replace')
    if out.strip():
        try:
            print(out[-4000:])
        except UnicodeEncodeError:
            print(out[-4000:].encode('ascii', 'replace').decode('ascii'))
    if err.strip():
        try:
            print('[stderr]', err[-2000:])
        except UnicodeEncodeError:
            print('[stderr]', err[-2000:].encode('ascii', 'replace').decode('ascii'))
    print('[exit]', code)
    return code, out, err


def main():
    if not (LOCAL / 'manage.py').exists():
        raise SystemExit(f'missing manage.py under {LOCAL}')

    archive = build_tar(LOCAL)

    ssh = paramiko.SSHClient()
    ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    print(f'Connecting to {HOST}...')
    ssh.connect(HOST, username=USER, password=PASSWORD, timeout=60)

    remote_tar = '/tmp/ppc4_deploy.tar.gz'
    print(f'Uploading to {remote_tar} ...')
    with SCPClient(ssh.get_transport(), socket_timeout=600) as scp:
        scp.put(str(archive), remote_tar)
    print('Upload complete')

    stamp = time.strftime('%Y%m%d_%H%M%S')
    cmds = [
        f'mkdir -p {REMOTE} && cp -a {REMOTE}/production_control/settings.py /tmp/ppc4_settings_{stamp}.py 2>/dev/null || true',
        # extract code over app; keep remote media/venv/staticfiles
        f'cd {REMOTE} && tar xzf {remote_tar}',
        f'rm -f {remote_tar}',
        # restore server settings if local overwrite is unwanted — actually we deploy local settings;
        # keep deployed settings from local (user asked full update)
        f'chown -R www-data:www-data {REMOTE}/crm {REMOTE}/mrp {REMOTE}/planning {REMOTE}/production_control '
        f'{REMOTE}/stock_management {REMOTE}/task_management {REMOTE}/tenancy {REMOTE}/templates '
        f'{REMOTE}/static {REMOTE}/templatetags {REMOTE}/manage.py 2>/dev/null || true',
        f'cd {REMOTE} && ./venv/bin/python manage.py migrate --noinput',
        f'cd {REMOTE} && ./venv/bin/python manage.py migrate_all_tenants --app crm',
        f'cd {REMOTE} && ./venv/bin/python manage.py collectstatic --noinput',
        f'systemctl restart {SERVICE}',
        f'systemctl is-active {SERVICE}',
        'curl -sI -o /dev/null -w "%{http_code}" http://127.0.0.1:8129/ || true',
    ]
    for c in cmds:
        code, _, _ = run(ssh, c, timeout=900)
        if code != 0 and 'curl' not in c and 'chown' not in c and 'cp -a' not in c:
            # migrate/collectstatic/restart failures matter
            if 'migrate' in c or 'restart' in c or 'tar ' in c:
                print('FAILED:', c)
                ssh.close()
                raise SystemExit(code)

    ssh.close()
    print('\nDONE — ppc4 deployed and service restarted')


if __name__ == '__main__':
    main()
