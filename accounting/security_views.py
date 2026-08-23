"""Security incident list / acknowledge / configure (superuser)."""

from __future__ import annotations

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.http import HttpResponseForbidden, JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_GET, require_http_methods

from .models import SecurityIncident
from .security_monitor import (
    PDPC_COMPLAINT_URL,
    PDPC_HOME_URL,
    append_timeline,
    dispatch_alerts,
    list_pending_review_for_escalation,
    poll_pending_review_escalations,
)
from .views import tenant_redirect


def _poll_token_ok(request) -> bool:
    import os
    from django.conf import settings as dj_settings
    expected = (
        (os.environ.get('SECURITY_INCIDENT_POLL_TOKEN') or '').strip()
        or (getattr(dj_settings, 'SECURITY_INCIDENT_POLL_TOKEN', '') or '').strip()
    )
    if not expected:
        return False
    got = (
        (request.headers.get('X-Security-Poll-Token') or '').strip()
        or (request.GET.get('token') or '').strip()
        or (request.POST.get('token') or '').strip()
    )
    return bool(got) and got == expected


def _pending_like(status: str) -> bool:
    return status in (
        SecurityIncident.STATUS_OPEN,
        SecurityIncident.STATUS_PENDING_REVIEW,
    )


@login_required
@require_http_methods(['GET', 'POST'])
def security_incidents_view(request):
    """Tenant-scoped incident timeline — superuser only."""
    if not request.user.is_superuser:
        return HttpResponseForbidden('เฉพาะ Superuser')
    tenant = getattr(request, 'tenant', None)
    if not tenant:
        return HttpResponseForbidden('Tenant not found')
    if request.method == 'POST':
        action = (request.POST.get('action') or '').strip()
        incident = get_object_or_404(
            SecurityIncident, pk=request.POST.get('incident_id'), tenant=tenant,
        )
        if action == 'acknowledge':
            incident.status = SecurityIncident.STATUS_ACK
            incident.save(update_fields=['status', 'updated_at'])
            append_timeline(
                incident,
                event='acknowledged',
                detail=f'by {request.user.username}',
            )
            messages.success(request, 'รับทราบเหตุการณ์แล้ว')
        elif action == 'resolve':
            incident.status = SecurityIncident.STATUS_RESOLVED
            incident.save(update_fields=['status', 'updated_at'])
            append_timeline(
                incident,
                event='resolved',
                detail=f'by {request.user.username}',
            )
            messages.success(request, 'ปิดเหตุการณ์แล้ว')
        elif action == 'resend_alert' and request.user.is_superuser:
            dispatch_alerts(incident)
            messages.success(request, 'ส่งแจ้งเตือนซ้ำแล้ว')
        return tenant_redirect(request, 'accounting:security_incidents')

    status = (request.GET.get('status') or '').strip()
    qs = SecurityIncident.objects.filter(tenant=tenant)
    if status in dict(SecurityIncident.STATUS_CHOICES):
        qs = qs.filter(status=status)
    page = Paginator(qs, 30).get_page(request.GET.get('page') or 1)
    rows = []
    now = timezone.now()
    for inc in page.object_list:
        deadline = inc.pdpa_deadline_at()
        hours_left = inc.hours_until_pdpa_deadline(now=now)
        rows.append({
            'incident': inc,
            'deadline': deadline,
            'hours_left': hours_left,
            'needs_escalation': (
                _pending_like(inc.status)
                and hours_left is not None
                and hours_left <= 12
            ),
        })
    return render(request, 'accounting/security_incidents.html', {
        'section': 'security_incidents',
        'page': page,
        'rows': rows,
        'status': status,
        'status_choices': SecurityIncident.STATUS_CHOICES,
        'pdpc_home_url': PDPC_HOME_URL,
        'pdpc_complaint_url': PDPC_COMPLAINT_URL,
    })


@login_required
@require_http_methods(['GET', 'POST'])
def security_incidents_platform_view(request):
    """Platform-wide incidents (superuser)."""
    if not request.user.is_superuser:
        return HttpResponseForbidden('เฉพาะ Superuser')
    if request.method == 'POST':
        action = (request.POST.get('action') or '').strip()
        incident = get_object_or_404(SecurityIncident, pk=request.POST.get('incident_id'))
        if action == 'acknowledge':
            incident.status = SecurityIncident.STATUS_ACK
            incident.save(update_fields=['status', 'updated_at'])
            append_timeline(incident, event='acknowledged', detail=f'by {request.user.username}')
            messages.success(request, 'รับทราบเหตุการณ์แล้ว')
        elif action == 'resolve':
            incident.status = SecurityIncident.STATUS_RESOLVED
            incident.save(update_fields=['status', 'updated_at'])
            append_timeline(incident, event='resolved', detail=f'by {request.user.username}')
            messages.success(request, 'ปิดเหตุการณ์แล้ว')
        elif action == 'resend_alert':
            dispatch_alerts(incident)
            messages.success(request, 'ส่งแจ้งเตือนซ้ำแล้ว')
        return redirect('security_incidents_platform')

    status = (request.GET.get('status') or '').strip()
    qs = SecurityIncident.objects.all().select_related('tenant', 'actor_user')
    if status in dict(SecurityIncident.STATUS_CHOICES):
        qs = qs.filter(status=status)
    page = Paginator(qs, 40).get_page(request.GET.get('page') or 1)
    now = timezone.now()
    rows = []
    for inc in page.object_list:
        deadline = inc.pdpa_deadline_at()
        hours_left = inc.hours_until_pdpa_deadline(now=now)
        rows.append({
            'incident': inc,
            'deadline': deadline,
            'hours_left': hours_left,
            'needs_escalation': (
                _pending_like(inc.status)
                and hours_left is not None
                and hours_left <= 12
            ),
        })
    return render(request, 'accounting/security_incidents_platform.html', {
        'section': 'security_incidents_platform',
        'page': page,
        'rows': rows,
        'status': status,
        'status_choices': SecurityIncident.STATUS_CHOICES,
        'pdpc_home_url': PDPC_HOME_URL,
        'pdpc_complaint_url': PDPC_COMPLAINT_URL,
    })


@require_GET
def security_escalation_candidates_api(request):
    """n8n Schedule Trigger polls this "sheet": Pending Review + deadline calc."""
    if not (
        _poll_token_ok(request)
        or (getattr(request, 'user', None) and request.user.is_authenticated and request.user.is_superuser)
    ):
        return HttpResponseForbidden('ต้องใช้ SECURITY_INCIDENT_POLL_TOKEN หรือ Superuser')
    rows = list_pending_review_for_escalation()
    return JsonResponse({
        'count': len(rows),
        'hours_threshold': 12,
        'pdpc_home_url': PDPC_HOME_URL,
        'pdpc_complaint_url': PDPC_COMPLAINT_URL,
        'rows': rows,
    })


@csrf_exempt
@require_http_methods(['POST', 'GET'])
def security_escalation_run_api(request):
    """n8n can POST here to run escalation poll (or use manage.py on cron)."""
    if not (
        _poll_token_ok(request)
        or (getattr(request, 'user', None) and request.user.is_authenticated and request.user.is_superuser)
    ):
        return HttpResponseForbidden('ต้องใช้ SECURITY_INCIDENT_POLL_TOKEN หรือ Superuser')
    dry = (request.GET.get('dry_run') or request.POST.get('dry_run') or '') in ('1', 'true', 'yes')
    result = poll_pending_review_escalations(dry_run=dry)
    return JsonResponse(result)
