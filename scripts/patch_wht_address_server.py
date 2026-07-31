#!/usr/bin/env python3
from pathlib import Path

ROOT = Path('/var/www/accounting_3')

exports = ROOT / 'accounting' / 'exports.py'
text = exports.read_text(encoding='utf-8')
old_payer = "_clip_text(certificate.payer_address, 70), size=8"
new_payer = "_clip_text(certificate.payer_address, 100), size=7.5"
old_payee = "_clip_text(certificate.payee_address, 70), size=8"
new_payee = "_clip_text(certificate.payee_address, 100), size=7.5"
if old_payer not in text or old_payee not in text:
    raise SystemExit(f'exports.py patterns missing: payer={old_payer in text} payee={old_payee in text}')
exports.write_text(text.replace(old_payer, new_payer).replace(old_payee, new_payee), encoding='utf-8')
print('exports.py updated')

tpl = ROOT / 'templates' / 'accounting' / 'withholding_tax_certificate_print.html'
html = tpl.read_text(encoding='utf-8')
css_old = "          .small-text { font-size: 10.5px; line-height: 1.2; }\n          .signature-row { display: flex; gap: 4px; }\n"
css_new = (
    "          .small-text { font-size: 10.5px; line-height: 1.2; }\n"
    "          .address-field {\n"
    "              display: inline;\n"
    "              white-space: nowrap;\n"
    "          }\n"
    "          .signature-row { display: flex; gap: 4px; }\n"
)
if css_old not in html:
    if '.address-field' in html:
        print('print template css already patched')
    else:
        raise SystemExit('print template css pattern not found')
else:
    html = html.replace(css_old, css_new, 1)

html = html.replace(
    'class="line-field line-wide">{{ certificate.payer_address }}',
    'class="line-field line-wide address-field">{{ certificate.payer_address }}',
)
html = html.replace(
    'class="line-field line-wide">{{ certificate.payee_address }}',
    'class="line-field line-wide address-field">{{ certificate.payee_address }}',
)
tpl.write_text(html, encoding='utf-8')
print('print template updated')
print('done')
