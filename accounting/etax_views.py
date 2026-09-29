"""e-Tax Invoice / e-Receipt UI — XML stub + PDF/A-3 package + digital signature."""
from __future__ import annotations

from django.contrib import messages
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse

from .etax_cert import (
    ETaxCertError,
    clear_company_etax_cert,
    company_has_etax_cert,
    store_company_etax_cert,
)
from .etax_ereceipt import (
    generate_etax_from_invoice,
    generate_etax_from_receipt,
    get_company_for_tenant,
    mark_etax_ready,
    mark_etax_submitted_stub,
    payload_pretty,
)
from .etax_pdf import attach_pdf_to_etax_document
from .models import ETaxDocument, Invoice, Receipt
from .permissions import user_has_feature_permission


def tenant_redirect(request, url_name, *args, **kwargs):
    url = reverse(url_name, args=args, kwargs=kwargs)
    if hasattr(request, 'tenant') and request.tenant:
        return redirect(f'/{request.tenant.slug}{url}')
    return redirect(url)


def _require_feature(request):
    if not hasattr(request, 'tenant') or not request.tenant:
        return HttpResponse('Tenant not found', status=404)
    if not user_has_feature_permission(request.user, request.tenant, 'etax_ereceipt', 'view'):
        messages.error(request, 'แพ็กเกจปัจจุบันไม่มีฟีเจอร์ e-Tax Invoice / e-Receipt')
        return tenant_redirect(request, 'accounting:tax_reports')
    return None


def etax_documents_view(request):
    blocked = _require_feature(request)
    if blocked:
        return blocked
    tenant = request.tenant
    company = get_company_for_tenant(tenant)

    if request.method == 'POST':
        action = (request.POST.get('action') or '').strip()
        try:
            if action == 'upload_cert':
                if not user_has_feature_permission(request.user, tenant, 'etax_ereceipt', 'update'):
                    # allow tenant admins via view+create; fall back to view for simplicity
                    if not user_has_feature_permission(request.user, tenant, 'etax_ereceipt', 'create'):
                        messages.error(request, 'ไม่มีสิทธิ์อัปโหลดใบรับรอง')
                        return tenant_redirect(request, 'accounting:etax_documents')
                if not company:
                    messages.error(request, 'ยังไม่ได้ตั้งค่าบริษัท')
                    return tenant_redirect(request, 'accounting:etax_documents')
                upload = request.FILES.get('pkcs12_file')
                password = (request.POST.get('pkcs12_password') or '').strip()
                if not upload:
                    messages.error(request, 'กรุณาเลือกไฟล์ .p12 / .pfx')
                    return tenant_redirect(request, 'accounting:etax_documents')
                name = (upload.name or '').lower()
                if not (name.endswith('.p12') or name.endswith('.pfx')):
                    messages.error(request, 'รองรับเฉพาะไฟล์ .p12 หรือ .pfx')
                    return tenant_redirect(request, 'accounting:etax_documents')
                raw = upload.read()
                if len(raw) > 2_000_000:
                    messages.error(request, 'ไฟล์ใหญ่เกินไป (จำกัด 2MB)')
                    return tenant_redirect(request, 'accounting:etax_documents')
                meta = store_company_etax_cert(company, raw, password)
                messages.success(
                    request,
                    f'ติดตั้งใบรับรองแล้ว: {meta["subject"][:80]} '
                    f'(หมดอายุ {meta["not_after"].strftime("%d/%m/%Y")})',
                )
            elif action == 'clear_cert':
                if not company:
                    messages.error(request, 'ยังไม่ได้ตั้งค่าบริษัท')
                    return tenant_redirect(request, 'accounting:etax_documents')
                clear_company_etax_cert(company)
                messages.success(request, 'ลบใบรับรอง e-Tax แล้ว')
            elif action == 'generate_invoice':
                invoice = get_object_or_404(
                    Invoice, pk=request.POST.get('invoice_id'), tenant=tenant,
                )
                doc = generate_etax_from_invoice(
                    tenant, invoice,
                    user=request.user if request.user.is_authenticated else None,
                )
                extra = ' + ลงนามแล้ว' if doc.pdf_signed else ' (PDF ยังไม่ลงนาม — ติดตั้งใบรับรองถ้าต้องการ)'
                messages.success(
                    request,
                    f'สร้าง e-Tax Invoice XML+PDF สำหรับ {doc.document_no} แล้ว{extra}',
                )
            elif action == 'generate_receipt':
                receipt = get_object_or_404(
                    Receipt, pk=request.POST.get('receipt_id'), tenant=tenant,
                )
                doc = generate_etax_from_receipt(
                    tenant, receipt,
                    user=request.user if request.user.is_authenticated else None,
                )
                extra = ' + ลงนามแล้ว' if doc.pdf_signed else ' (PDF ยังไม่ลงนาม)'
                messages.success(
                    request,
                    f'สร้าง e-Receipt XML+PDF สำหรับ {doc.document_no} แล้ว{extra}',
                )
            elif action == 'rebuild_pdf':
                doc = get_object_or_404(ETaxDocument, pk=request.POST.get('doc_id'), tenant=tenant)
                doc, result = attach_pdf_to_etax_document(doc, company, sign=True)
                if result.get('signed'):
                    messages.success(request, f'สร้าง/ลงนาม PDF ของ {doc.document_no} แล้ว')
                else:
                    messages.warning(
                        request,
                        f'สร้าง PDF ของ {doc.document_no} แล้ว แต่ยังไม่ลงนาม: {result.get("warning") or "-"}',
                    )
            elif action == 'mark_ready':
                doc = get_object_or_404(ETaxDocument, pk=request.POST.get('doc_id'), tenant=tenant)
                mark_etax_ready(doc)
                messages.success(request, f'ตั้งสถานะ {doc.document_no} เป็นพร้อมส่ง (ออฟไลน์)')
            elif action == 'mark_submitted_stub':
                doc = get_object_or_404(ETaxDocument, pk=request.POST.get('doc_id'), tenant=tenant)
                mark_etax_submitted_stub(doc)
                messages.success(
                    request,
                    f'ทำเครื่องหมาย {doc.document_no} ว่าส่งแล้ว (stub — ยังไม่เชื่อม API สรรพากร)',
                )
            elif action == 'delete':
                doc = get_object_or_404(ETaxDocument, pk=request.POST.get('doc_id'), tenant=tenant)
                no = doc.document_no
                doc.delete()
                messages.success(request, f'ลบเอกสาร e-Tax {no} แล้ว')
            else:
                messages.error(request, 'คำสั่งไม่ถูกต้อง')
        except ETaxCertError as exc:
            messages.error(request, str(exc))
        except ValueError as exc:
            messages.error(request, str(exc))
        except Exception as exc:
            messages.error(request, f'ดำเนินการไม่สำเร็จ: {exc}')
        return tenant_redirect(request, 'accounting:etax_documents')

    docs = list(
        ETaxDocument.objects.filter(tenant=tenant)
        .select_related('invoice', 'receipt', 'generated_by')
        .order_by('-issue_date', '-id')[:200]
    )
    recent_invoices = list(
        Invoice.objects.filter(tenant=tenant)
        .exclude(status='voided')
        .select_related('customer')
        .order_by('-idate', '-id')[:40]
    )
    recent_receipts = list(
        Receipt.objects.filter(tenant=tenant)
        .select_related('customer', 'invoice')
        .order_by('-rdate', '-id')[:40]
    )
    existing_inv_ids = {d.invoice_id for d in docs if d.invoice_id}
    existing_rec_ids = {d.receipt_id for d in docs if d.receipt_id}

    return render(request, 'accounting/etax_documents.html', {
        'section': 'etax_documents',
        'docs': docs,
        'recent_invoices': recent_invoices,
        'recent_receipts': recent_receipts,
        'existing_inv_ids': existing_inv_ids,
        'existing_rec_ids': existing_rec_ids,
        'company': company,
        'has_etax_cert': company_has_etax_cert(company),
    })


def etax_download_xml_view(request, doc_id):
    blocked = _require_feature(request)
    if blocked:
        return blocked
    doc = get_object_or_404(ETaxDocument, pk=doc_id, tenant=request.tenant)
    if not doc.xml_content:
        messages.error(request, 'ยังไม่มีไฟล์ XML')
        return tenant_redirect(request, 'accounting:etax_documents')
    filename = f'etax_{doc.doc_type_code}_{doc.document_no}.xml'.replace('/', '-')
    response = HttpResponse(doc.xml_content, content_type='application/xml; charset=utf-8')
    response['Content-Disposition'] = f'attachment; filename="{filename}"'
    return response


def etax_download_pdf_view(request, doc_id):
    blocked = _require_feature(request)
    if blocked:
        return blocked
    tenant = request.tenant
    doc = get_object_or_404(ETaxDocument, pk=doc_id, tenant=tenant)
    if not doc.pdf_content:
        company = get_company_for_tenant(tenant)
        try:
            doc, _ = attach_pdf_to_etax_document(doc, company, sign=True)
        except Exception as exc:
            messages.error(request, f'สร้าง PDF ไม่สำเร็จ: {exc}')
            return tenant_redirect(request, 'accounting:etax_documents')
    filename = f'etax_{doc.doc_type_code}_{doc.document_no}.pdf'.replace('/', '-')
    response = HttpResponse(bytes(doc.pdf_content), content_type='application/pdf')
    response['Content-Disposition'] = f'attachment; filename="{filename}"'
    return response


def etax_preview_view(request, doc_id):
    blocked = _require_feature(request)
    if blocked:
        return blocked
    doc = get_object_or_404(ETaxDocument, pk=doc_id, tenant=request.tenant)
    return render(request, 'accounting/etax_document_preview.html', {
        'section': 'etax_documents',
        'doc': doc,
        'payload_pretty': payload_pretty(doc),
        'has_pdf': bool(doc.pdf_content),
    })
