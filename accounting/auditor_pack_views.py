"""Views for auditor working-papers pack."""
from datetime import date

from django.contrib import messages
from django.http import HttpResponse
from django.shortcuts import render

from .auditor_pack import AUDITOR_PACK_OPTIONS, build_auditor_pack_zip
from .models import FiscalYear
from .services import is_tenant_admin_user
from .views import (
    build_monthly_vat_report,
    build_monthly_wht_report,
    build_report_context,
    file_response,
    get_company_setting_safe,
    tenant_redirect,
)


def _current_fy(request):
    fy_id = request.session.get('fiscal_year_id')
    if fy_id:
        fy = FiscalYear.objects.filter(pk=fy_id, tenant=request.tenant).first()
        if fy:
            return fy
    return FiscalYear.objects.filter(tenant=request.tenant, is_active=True).first()


def auditor_pack_view(request):
    if not hasattr(request, 'tenant') or not request.tenant:
        return HttpResponse('Tenant not found', status=404)
    if not is_tenant_admin_user(request.user, request.tenant):
        messages.error(request, 'สรุปรายงานผู้ตรวจสอบบัญชีเปิดได้เฉพาะ Tenant admin')
        return tenant_redirect(request, 'accounting:dashboard')

    current_fy = _current_fy(request)
    fy_choices = list(FiscalYear.objects.filter(tenant=request.tenant).order_by('-start_date'))
    selected_fy_id = request.GET.get('fy_id') or (str(current_fy.pk) if current_fy else '')
    selected_fy = None
    if selected_fy_id:
        selected_fy = next((fy for fy in fy_choices if str(fy.pk) == str(selected_fy_id)), None)
    if selected_fy is None:
        selected_fy = current_fy

    default_selected = {key for key, _label, on in AUDITOR_PACK_OPTIONS if on}
    context = {
        'section': 'auditor_pack',
        'current_fy': selected_fy,
        'fy_choices': fy_choices,
        'selected_fy_id': selected_fy.pk if selected_fy else '',
        'pack_options': AUDITOR_PACK_OPTIONS,
        'default_selected': default_selected,
        'company_settings': get_company_setting_safe(request.tenant),
    }
    return render(request, 'accounting/auditor_pack.html', context)


def export_auditor_pack_zip_view(request):
    if not hasattr(request, 'tenant') or not request.tenant:
        return HttpResponse('Tenant not found', status=404)
    if not is_tenant_admin_user(request.user, request.tenant):
        return HttpResponse('Forbidden - tenant admin only', status=403)

    tenant = request.tenant
    fy_id = request.GET.get('fy_id') or request.session.get('fiscal_year_id')
    fiscal_year = None
    if fy_id:
        fiscal_year = FiscalYear.objects.filter(pk=fy_id, tenant=tenant).first()
    if fiscal_year is None:
        fiscal_year = FiscalYear.objects.filter(tenant=tenant, is_active=True).first()

    selected = request.GET.getlist('include')
    if not selected:
        selected = [key for key, _label, on in AUDITOR_PACK_OPTIONS if on]

    use_mapping = request.session.get('report_mapping_mode', 'mapping') == 'mapping'
    report = build_report_context(fiscal_year, tenant=tenant, use_mapping=use_mapping)
    company = get_company_setting_safe(tenant)

    try:
        content, filename = build_auditor_pack_zip(
            tenant=tenant,
            company=company,
            fiscal_year=fiscal_year,
            report=report,
            selected=selected,
            build_monthly_vat_report=build_monthly_vat_report,
            build_monthly_wht_report=build_monthly_wht_report,
        )
    except Exception as exc:
        messages.error(request, f'สร้างแพ็กเกจไม่สำเร็จ: {exc}')
        return tenant_redirect(request, 'accounting:auditor_pack')

    return file_response(content, 'application/zip', filename)
