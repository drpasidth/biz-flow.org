#!/usr/bin/env python3
import sys as _sys
from pathlib import Path as _Path
_sys.path.insert(0, str(_Path(__file__).resolve().parent))
from _ssh_env import ssh_password as _ssh_password  # noqa: E402
"""Deploy accounting_2-pos changes to cloud ecommerce."""
from pathlib import Path

import paramiko
from scp import SCPClient

HOST = '178.128.92.242'
USER = 'root'
PASSWORD = _ssh_password()
REMOTE = '/var/www/accounting_ecommerce'
LOCAL = Path(r'e:\accounting_2-pos')
SERVICE = 'gunicorn-accounting_ecommerce.service'

FILES = [
    'accounting/models.py',
    'accounting/views.py',
    'accounting/urls.py',
    'accounting/permissions.py',
    'accounting/permission_middleware.py',
    'accounting/ui_i18n.py',
    'accounting/exports.py',
    'accounting/services.py',
    'accounting/cost_accounting.py',
    'accounting/forms.py',
    'accounting/warehouse_stock.py',
    'accounting/tax_compliance.py',
    'accounting/print_i18n.py',
    'accounting/activity_log.py',
    'accounting/audit_trail.py',
    'accounting/registration_views.py',
    'accounting/migrations/0121_purchase_receive_warehouse.py',
    'accounting/migrations/0122_purchase_stock_received.py',
    'accounting/migrations/0123_stockmove_lot_number.py',
    'accounting/migrations/0124_invoice_sale_warehouse.py',
    'accounting/migrations/0125_invoiceitem_warehouse.py',
    'accounting/migrations/0126_customer_supplier_contact_bank_fields.py',
    'accounting/migrations/0127_wht_certificate_no_monthly_running.py',
    'accounting/migrations/0128_invoice_salesperson.py',
    'accounting/migrations/0129_invoice_print_signature_stamp.py',
    'accounting/migrations/0130_employee_deduct_social_security.py',
    'accounting/migrations/0131_companysetting_voucher_colors.py',
    'accounting/migrations/0132_tenant_signup_note.py',
    'accounting/migrations/0133_package_applicant_tracking.py',
    'accounting/migrations/0134_packageapplicant_login_credentials.py',
    'accounting/migrations/0135_appsetting_platform_smtp.py',
    'accounting/migrations/0136_packagepayment_payer_billing.py',
    'accounting/migrations/0137_packagepayment_quotation.py',
    'accounting/migrations/0138_appsetting_package_payment_bank.py',
    'accounting/migrations/0139_appsetting_package_quotation_tenant.py',
    'accounting/package_billing.py',
    'accounting/package_payment_qr.py',
    'accounting/applicant_tracker.py',
    'accounting/forms.py',
    'templates/accounting/company_settings.html',
    'templates/accounting/package_payment.html',
    'templates/accounting/package_payments_admin.html',
    'templates/accounting/tenants.html',
    'accounting/package_payment_views.py',
    'accounting/management/commands/send_package_expiry_notices.py',
    'templates/accounting/package_applicants.html',
    'templates/accounting/package_applicant_detail.html',
    'templates/accounting/tenants.html',
    'templates/accounting/packages.html',
    'templates/accounting/home.html',
    'manual_accounting.html',
    'BizFlow_User_Manual_Detailed.docx',
    'static/brochure/biz-flow-brochure.html',
    'static/brochure/biz-flow-function-map.html',
    'static/brochure/biz-flow-infographic.html',
    'accounting/registration_views.py',
    'accounting/mail_notify.py',
    'accounting/package_payment_views.py',
    'accounting/package_renewal_views.py',
    'templates/accounting/purchases.html',
    'templates/accounting/quotations.html',
    'templates/accounting/_invoice_print_copy.html',
    'templates/accounting/payments.html',
    'templates/accounting/payment_print.html',
    'templates/accounting/receipt_voucher_print.html',
    'templates/accounting/package_renew.html',
    'templates/accounting/partials/package_compare_table.html',
    'templates/accounting/package_quotation_preview.html',
    'templates/accounting/package_payment.html',
    'templates/accounting/purchase_orders.html',
    # Never deploy config/settings.py — cloud has no .env; local settings hard-require DJANGO_SECRET_KEY.
    'accounting/middleware.py',
    'accounting/package_renewal_views.py',
    'accounting/package_payment_views.py',
    'accounting/package_rules.py',
    'templates/accounting/inventory.html',
    'templates/accounting/sales.html',
    'templates/accounting/edit_invoice.html',
    'templates/accounting/sales_history.html',
    'templates/accounting/edit_receipt.html',
    'templates/accounting/company_settings.html',
    'templates/accounting/warehouse_issue_print.html',
    'templates/accounting/credit_debit_notes.html',
    'templates/accounting/payroll.html',
    'templates/accounting/dashboard.html',
    'templates/accounting/print_purchase.html',
    'templates/accounting/edit_purchase.html',
    'templates/accounting/wht_reports.html',
    'templates/accounting/base.html',
    'templates/accounting/journals.html',
    'templates/accounting/auto_journal.html',
    'templates/accounting/reports.html',
    'accounting/templatetags/accounting_extras.py',
    'templates/accounting/_receipt_print_copy.html',
    'templates/accounting/contacts.html',
    'templates/accounting/_contact_extra_fields.html',
    'templates/accounting/_contact_branch_fields.html',
    'templates/accounting/accounts.html',
    'templates/accounting/withholding_tax_certificate_form.html',
    'templates/accounting/ecommerce_products_manage.html',
    'templates/accounting/_online_product_card.html',
    'templates/accounting/online_product_detail.html',
    'templates/accounting/online_products.html',
    'templates/accounting/online_store_base.html',
    'accounting/migrations/0140_product_online_show_cart.py',
    'accounting/migrations/0141_ecommercesetting_logo_height.py',
    'accounting/migrations/0142_ecommercesetting_about_title_size.py',
    'accounting/migrations/0143_ecommercecontactmessage.py',
    'accounting/migrations/0144_userprofile_multi_tenant_superuser_admin.py',
    'accounting/migrations/0145_journal_virtual_staging.py',
    'accounting/migrations/0146_companysetting_virtual_journal_enabled.py',
    'accounting/migrations/0147_package_virtual_journals_feature.py',
    'accounting/migrations/0148_package_dbd_xbrl_feature.py',
    'accounting/migrations/0149_purchase_doc_kind_service.py',
    'accounting/migrations/0150_payment_proof_attachments.py',
    'accounting/migrations/0151_wht_income_type_form_50tavi.py',
    'accounting/wht_exports.py',
    'templates/accounting/withholding_tax_certificate_print.html',
    'accounting/dbd_xbrl.py',
    'templates/accounting/dbd_xbrl.html',
    'templates/accounting/virtual_journals.html',
    'accounting/context_processors.py',
    'config/urls.py',
]


def run(ssh, cmd, timeout=300):
    print(f'\n$ {cmd[:160]}{"..." if len(cmd) > 160 else ""}')
    _, stdout, stderr = ssh.exec_command(cmd, timeout=timeout)
    code = stdout.channel.recv_exit_status()
    out = stdout.read().decode('utf-8', 'replace')
    err = stderr.read().decode('utf-8', 'replace')
    if out.strip():
        print(out[-3000:].encode('ascii', 'replace').decode('ascii'))
    if err.strip():
        print('[stderr]', err[-1500:].encode('ascii', 'replace').decode('ascii'))
    print('[exit]', code)
    return code


def main():
    ssh = paramiko.SSHClient()
    ssh.set_missing_host_key_policy(paramiko.AutoAddPolicy())
    print(f'Connecting {HOST}...')
    ssh.connect(HOST, username=USER, password=PASSWORD, timeout=60)

    run(ssh, f'mkdir -p {REMOTE}/accounting/migrations {REMOTE}/templates/accounting/partials {REMOTE}/config {REMOTE}/accounting/management/commands')
    run(ssh, f'touch {REMOTE}/accounting/management/__init__.py {REMOTE}/accounting/management/commands/__init__.py')

    with SCPClient(ssh.get_transport(), socket_timeout=300) as scp:
        for rel in FILES:
            local = LOCAL / rel
            if not local.exists():
                print('SKIP missing', rel)
                continue
            remote = f'{REMOTE}/{rel.replace(chr(92), "/")}'
            print('Upload', rel)
            scp.put(str(local), remote)

    cmds = [
        f'cd {REMOTE} && ./venv/bin/python manage.py migrate accounting --noinput',
        f'cd {REMOTE} && ./venv/bin/python manage.py collectstatic --noinput',
        f'cd {REMOTE} && ./venv/bin/python manage.py shell -c "from accounting.applicant_tracker import refresh_all_applicant_statuses; print(refresh_all_applicant_statuses())"',
        f'chown -R www-data:www-data {REMOTE}/accounting {REMOTE}/templates {REMOTE}/config {REMOTE}/staticfiles',
        f'systemctl restart {SERVICE}',
        f'systemctl is-active {SERVICE}',
        'sleep 2; curl -sI -o /dev/null -w "%{http_code}\\n" http://127.0.0.1:3014/',
        'sleep 1; curl -sI -o /dev/null -w "%{http_code}\\n" http://127.0.0.1:3014/applicants/',
    ]
    for c in cmds:
        code = run(ssh, c)
        if code != 0 and ('migrate' in c or 'restart' in c):
            raise SystemExit(code)

    ssh.close()
    print('\nDONE')


if __name__ == '__main__':
    main()
