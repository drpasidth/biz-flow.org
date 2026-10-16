#!/usr/bin/env python3
"""Sync AppVersion DB row on cloud from local VERSION + CHANGELOG notes."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from _ssh_env import ssh_password  # noqa: E402

import paramiko
from scp import SCPClient

HOST = '178.128.92.242'
REMOTE = '/var/www/accounting_ecommerce'
LOCAL = Path(r'E:\biz-flow')


def main():
    version = (LOCAL / 'VERSION').read_text(encoding='utf-8').strip()
    notes = f'Release {version} (synced from GitHub VERSION/CHANGELOG)'
    changelog = (LOCAL / 'CHANGELOG.md').read_text(encoding='utf-8')
    marker = f'## [{version}]'
    if marker in changelog:
        chunk = changelog.split(marker, 1)[1]
        chunk = chunk.split('\n## [', 1)[0]
        note_lines = []
        in_notes = False
        for line in chunk.splitlines():
            if line.startswith('### Notes'):
                in_notes = True
                continue
            if line.startswith('### ') and in_notes:
                break
            if in_notes and line.strip().startswith('- '):
                note_lines.append(line.strip()[2:])
            elif in_notes and line.strip() and not line.startswith('#'):
                note_lines.append(line.strip())
        if note_lines:
            notes = '\n'.join(note_lines)

    remote_script = f'''from datetime import date
from accounting.models import AppVersion
v = {version!r}
notes = {notes!r}
obj, created = AppVersion.objects.get_or_create(
    version=v,
    defaults={{"release_date": date.today(), "notes": notes, "is_current": True}},
)
if not created:
    obj.notes = notes or obj.notes
    obj.is_current = True
    obj.save()
AppVersion.objects.exclude(pk=obj.pk).update(is_current=False)
print("synced", obj.version, "created=", created, "current=", obj.is_current)
print("file_version=", open("VERSION", encoding="utf-8").read().strip())
print("all=", list(AppVersion.objects.order_by("-release_date", "-id").values_list("version", "is_current")))
'''
    tmp_local = LOCAL / 'scripts' / '_sync_app_version_remote.py'
    tmp_local.write_text(remote_script, encoding='utf-8')
    remote_py = f'{REMOTE}/scripts/_sync_app_version_remote.py'

    ssh = paramiko.SSHClient()
    ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    ssh.connect(HOST, username='root', password=ssh_password(), timeout=60)
    try:
        with SCPClient(ssh.get_transport(), socket_timeout=120) as scp:
            scp.put(str(LOCAL / 'VERSION'), f'{REMOTE}/VERSION')
            scp.put(str(LOCAL / 'CHANGELOG.md'), f'{REMOTE}/CHANGELOG.md')
            scp.put(str(tmp_local), remote_py)
        # Use manage.py shell so Django settings/path are correct
        cmd = f'cd {REMOTE} && ./venv/bin/python manage.py shell < {remote_py}'
        print('$', cmd)
        _, stdout, stderr = ssh.exec_command(cmd, timeout=120)
        code = stdout.channel.recv_exit_status()
        print(stdout.read().decode('utf-8', errors='replace'))
        err = stderr.read().decode('utf-8', errors='replace')
        if err.strip():
            print('STDERR:', err)
        if code != 0:
            raise SystemExit(code)
    finally:
        ssh.close()
        try:
            tmp_local.unlink(missing_ok=True)
        except Exception:
            pass


if __name__ == '__main__':
    main()
