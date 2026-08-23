#!/usr/bin/env python3

import sys

from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from _ssh_env import ssh_password

import paramiko

from scp import SCPClient



HOST = '178.128.92.242'

REMOTE = '/var/www/accounting_ecommerce'

LOCAL = Path(r'e:\accounting_2-pos')

SERVICE = 'gunicorn-accounting_ecommerce.service'

PASSWORD = ssh_password()



FILES = [

    'accounting/models.py',

    'accounting/views.py',

    'accounting/forms.py',

    'accounting/urls.py',

    'accounting/permissions.py',

    'accounting/permission_middleware.py',

    'accounting/migrations/0192_ecommerce_storefront_styles.py',

    'templates/accounting/ecommerce_settings.html',

    'templates/accounting/online_store_base_fresh.html',

    'templates/accounting/online_products_fresh.html',

    'templates/accounting/online_about_fresh.html',

    'templates/accounting/online_contact_fresh.html',

    'templates/accounting/online_cart.html',

    'templates/accounting/online_checkout.html',

    'templates/accounting/online_payment.html',

    'templates/accounting/online_product_detail.html',

    'templates/accounting/online_category.html',

    'templates/accounting/online_products.html',

]





def run(ssh, cmd, timeout=180):

    print(f'\n$ {cmd[:150]}')

    _, stdout, stderr = ssh.exec_command(cmd, timeout=timeout)

    code = stdout.channel.recv_exit_status()

    out = stdout.read().decode('utf-8', 'replace')

    err = stderr.read().decode('utf-8', 'replace')

    if out.strip():

        print(out[-2500:].encode('ascii', 'replace').decode('ascii'))

    if err.strip():

        print('[stderr]', err[-1000:].encode('ascii', 'replace').decode('ascii'))

    print('[exit]', code)

    return code





def main():

    ssh = paramiko.SSHClient()

    ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())

    ssh.connect(HOST, username='root', password=PASSWORD, timeout=60)

    with SCPClient(ssh.get_transport(), socket_timeout=180) as scp:

        for rel in FILES:

            local = LOCAL / rel

            print('Upload', rel)

            scp.put(str(local), f'{REMOTE}/{rel.replace(chr(92), "/")}')



    for c in [

        f'chown -R www-data:www-data {REMOTE}/accounting {REMOTE}/templates',

        f'systemctl restart {SERVICE}',

        f'systemctl is-active {SERVICE}',

    ]:

        code = run(ssh, c)

        if code != 0 and 'restart' in c:

            raise SystemExit(code)

    ssh.close()

    print('\nDONE')





if __name__ == '__main__':

    main()

