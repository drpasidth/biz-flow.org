"""Sync server from local git bundle (no GitHub credentials needed on server)."""
import sys as _sys
from pathlib import Path as _Path
_sys.path.insert(0, str(_Path(__file__).resolve().parent))
from _ssh_env import ssh_password as _ssh_password  # noqa: E402

import paramiko
from pathlib import Path
import subprocess
import tempfile

HOST = '178.128.92.242'
USER = 'root'
PASSWORD = _ssh_password()
REMOTE = '/var/www/accounting_ecommerce'
LOCAL = Path(r'E:/accounting_2-pos')
REPO_URL = 'https://github.com/drpasidth/accounting_ecommerce.git'


def run(ssh, cmd, timeout=300):
    print('\n$', cmd[:200])
    _, stdout, stderr = ssh.exec_command(cmd, timeout=timeout)
    code = stdout.channel.recv_exit_status()
    out = stdout.read().decode('utf-8', 'replace')
    err = stderr.read().decode('utf-8', 'replace')
    def safe(s):
        try:
            print(s)
        except UnicodeEncodeError:
            print(s.encode('ascii', 'replace').decode('ascii'))
    if out.strip():
        safe(out[-3000:])
    if err.strip():
        safe('[stderr] ' + err[-1500:])
    print('[exit]', code)
    return code, out, err


def main():
    with tempfile.TemporaryDirectory() as tmp:
        bundle = Path(tmp) / 'accounting_ecommerce.bundle'
        print('Creating git bundle ...')
        subprocess.check_call(
            ['git', 'bundle', 'create', str(bundle), 'main'],
            cwd=str(LOCAL),
        )
        print('bundle size', round(bundle.stat().st_size / 1024 / 1024, 1), 'MB')

        ssh = paramiko.SSHClient()
        ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
        ssh.connect(HOST, username=USER, password=PASSWORD, timeout=60)
        sftp = ssh.open_sftp()
        remote_bundle = '/tmp/accounting_ecommerce.bundle'
        print('Uploading bundle ...')
        sftp.put(str(bundle), remote_bundle)
        sftp.close()

        run(ssh, f'git config --global --add safe.directory {REMOTE} || true')
        cmd = f'''
set -e
cd {REMOTE}
git config --global --add safe.directory {REMOTE} || true
if [ ! -d .git ]; then git init; fi
# fetch from uploaded bundle
git fetch {remote_bundle} main:refs/remotes/bundle/main
git checkout -f -B main refs/remotes/bundle/main
git reset --hard refs/remotes/bundle/main
# point origin at GitHub for future pushes/pulls (when credentials available)
git remote remove origin 2>/dev/null || true
git remote add origin {REPO_URL}
git remote remove bundle 2>/dev/null || true
# keep marker of synced commit
git rev-parse --short HEAD
git log -1 --oneline
git status -sb | head -n 10
# preserve runtime
test -d venv && echo VENV_OK
chown -R www-data:www-data {REMOTE}
chown -R root:root {REMOTE}/.git
chmod -R a+rX {REMOTE}/venv
rm -f {remote_bundle}
'''
        run(ssh, cmd, timeout=300)
        run(ssh, f'cd {REMOTE} && sudo -u www-data {REMOTE}/venv/bin/python manage.py migrate --noinput', timeout=300)
        run(ssh, 'systemctl restart gunicorn-accounting_ecommerce.service && sleep 1 && systemctl is-active gunicorn-accounting_ecommerce.service')
        run(ssh, 'curl -s -o /dev/null -w "%{http_code}\\n" http://127.0.0.1:3014/')
        ssh.close()
        print('DONE bundle sync')


if __name__ == '__main__':
    main()
