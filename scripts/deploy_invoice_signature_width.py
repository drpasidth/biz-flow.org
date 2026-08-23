#!/usr/bin/env python3
"""Deploy invoice signature-block width fix."""
from pathlib import Path
import paramiko
from scp import SCPClient

HOST = '178.128.92.242'
REMOTE = '/var/www/accounting_ecommerce'
LOCAL = Path(r'E:\accounting_2-pos')
SERVICE = 'gunicorn-accounting_ecommerce.service'
PASSWORD = 'pS@0922648640Sp'
FILES = [
    'templates/accounting/invoice_print.html',
    'templates/accounting/_invoice_print_copy.html',
    'templates/accounting/quotation_print.html',
    'templates/accounting/_quotation_print_copy.html',
    'templates/accounting/receipt_print.html',
    'templates/accounting/_receipt_print_copy.html',
    'templates/accounting/_doc_sign_block.html',
]


def run(ssh, cmd, timeout=90):
    print('\n$', cmd[:200])
    _, stdout, stderr = ssh.exec_command(cmd, timeout=timeout)
    code = stdout.channel.recv_exit_status()
    out = stdout.read().decode('utf-8', 'replace')
    err = stderr.read().decode('utf-8', 'replace')
    if out.strip():
        print(out[-1200:])
    if err.strip():
        print('[stderr]', err[-400:])
    print('[exit]', code)
    return code


def main():
    ssh = paramiko.SSHClient()
    ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    ssh.connect(HOST, username='root', password=PASSWORD, timeout=60)
    with SCPClient(ssh.get_transport(), socket_timeout=120) as scp:
        for rel in FILES:
            print('Upload', rel)
            scp.put(str(LOCAL / rel), f'{REMOTE}/{rel}')
    run(ssh, f'systemctl restart {SERVICE} && sleep 2 && systemctl is-active {SERVICE}')
    run(ssh, 'curl -s -o /dev/null -w %{http_code} http://127.0.0.1:3014/login/')
    ssh.close()
    print('\nDONE')


if __name__ == '__main__':
    main()
