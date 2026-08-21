"""Full sync of accounting_2-pos -> cloud /var/www/accounting_ecommerce/"""
import sys as _sys
from pathlib import Path as _Path
_sys.path.insert(0, str(_Path(__file__).resolve().parent))
from _ssh_env import ssh_password as _ssh_password  # noqa: E402

from __future__ import annotations

import os
import tarfile
import tempfile
from pathlib import Path

import paramiko

HOST = '178.128.92.242'
USER = 'root'
PASSWORD = _ssh_password()
REMOTE_ROOT = '/var/www/accounting_ecommerce'
LOCAL_ROOT = Path(r'E:/accounting_2-pos')

EXCLUDE_DIR_NAMES = {
    'venv', '.venv', '__pycache__', '.git', '.cursor', 'node_modules',
    '_recover', '_recover_views_snippets', '.pytest_cache', '.mypy_cache',
}
EXCLUDE_FILE_SUFFIXES = {'.pyc', '.pyo', '.log'}
EXCLUDE_FILE_PREFIXES = ('_tmp_',)


def should_exclude(path: Path) -> bool:
    parts = set(path.parts)
    if parts & EXCLUDE_DIR_NAMES:
        return True
    name = path.name
    if name.startswith(EXCLUDE_FILE_PREFIXES):
        return True
    if path.suffix.lower() in EXCLUDE_FILE_SUFFIXES:
        return True
    return False


def make_archive(archive_path: Path) -> int:
    count = 0
    with tarfile.open(archive_path, 'w:gz') as tar:
        for root, dirs, files in os.walk(LOCAL_ROOT):
            root_path = Path(root)
            # prune excluded dirs in-place
            dirs[:] = [d for d in dirs if d not in EXCLUDE_DIR_NAMES and not d.startswith('.git')]
            for fname in files:
                full = root_path / fname
                rel = full.relative_to(LOCAL_ROOT)
                if should_exclude(rel):
                    continue
                if should_exclude(full):
                    continue
                tar.add(full, arcname=str(rel).replace('\\', '/'))
                count += 1
    return count


def main():
    print(f'Local:  {LOCAL_ROOT}')
    print(f'Remote: {USER}@{HOST}:{REMOTE_ROOT}')

    with tempfile.TemporaryDirectory() as tmp:
        archive = Path(tmp) / 'accounting_ecommerce.tgz'
        print('Creating archive (excluding venv/__pycache__/.git/_tmp_*) ...')
        n = make_archive(archive)
        size_mb = archive.stat().st_size / (1024 * 1024)
        print(f'Archive: {n} files, {size_mb:.1f} MB')

        ssh = paramiko.SSHClient()
        ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
        print('Connecting ...')
        ssh.connect(HOST, username=USER, password=PASSWORD, timeout=60)
        sftp = ssh.open_sftp()

        def run(cmd: str, timeout: int = 300) -> tuple[str, str, int]:
            stdin, stdout, stderr = ssh.exec_command(cmd, timeout=timeout)
            code = stdout.channel.recv_exit_status()
            out = stdout.read().decode('utf-8', 'replace')
            err = stderr.read().decode('utf-8', 'replace')
            return out, err, code

        out, err, code = run(f'mkdir -p {REMOTE_ROOT}')
        if code != 0:
            raise SystemExit(f'mkdir failed: {err or out}')

        remote_tar = '/tmp/accounting_ecommerce_upload.tgz'
        print(f'Uploading to {remote_tar} ...')
        sftp.put(str(archive), remote_tar)
        print('Upload complete. Extracting ...')

        # Preserve remote venv if present: extract into REMOTE_ROOT
        extract_cmd = (
            f'set -e; '
            f'cd {REMOTE_ROOT}; '
            f'tar -xzf {remote_tar}; '
            f'rm -f {remote_tar}; '
            f'ls -la {REMOTE_ROOT} | head -n 30; '
            f'echo FILE_COUNT=$(find {REMOTE_ROOT} -type f ! -path "*/venv/*" ! -path "*/.venv/*" | wc -l)'
        )
        out, err, code = run(extract_cmd, timeout=600)
        print(out)
        if err.strip():
            print('stderr:', err)
        if code != 0:
            raise SystemExit(f'extract failed with code {code}')

        # Optional: migrate + restart if environment already set up
        py_candidates = [
            f'{REMOTE_ROOT}/venv/bin/python',
            f'{REMOTE_ROOT}/.venv/bin/python',
            'python3',
        ]
        py = None
        for cand in py_candidates:
            out, err, code = run(f'test -x {cand} && echo OK || true')
            if 'OK' in out or (cand == 'python3' and code == 0):
                # verify executable
                out2, _, code2 = run(f'{cand} -V')
                if code2 == 0 and out2.strip():
                    py = cand
                    print('Python:', out2.strip(), f'({cand})')
                    break

        if py and py.endswith('python'):
            print('Running migrate ...')
            out, err, code = run(
                f'cd {REMOTE_ROOT} && {py} manage.py migrate --noinput',
                timeout=600,
            )
            print(out)
            if err.strip():
                print('migrate stderr:', err)
            print('migrate exit:', code)

        # Try restart common service names
        for svc in (
            'gunicorn-accounting_ecommerce.service',
            'accounting_ecommerce.service',
            'gunicorn-accounting-ecommerce.service',
        ):
            out, err, code = run(f'systemctl list-unit-files {svc} 2>/dev/null | grep -q {svc} && echo FOUND || true')
            if 'FOUND' in out:
                print(f'Restarting {svc} ...')
                out2, err2, code2 = run(f'systemctl restart {svc} && systemctl is-active {svc}')
                print('service:', out2.strip(), err2.strip(), 'exit', code2)
                break
        else:
            print('No matching systemd service found — files synced only.')

        sftp.close()
        ssh.close()
        print('DONE')


if __name__ == '__main__':
    main()
