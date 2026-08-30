"""Security anomaly detection, thresholds, immediate alerts, and incident timeline.

PDPA: the 72-hour breach-notification clock starts at SecurityIncident.detected_at
(the moment the system detected the anomaly), not when a human notices later.
"""

from __future__ import annotations

import json
import logging
import time
import urllib.error
import urllib.request
from datetime import timedelta

from django.core.cache import cache
from django.utils import timezone

logger = logging.getLogger(__name__)

# Default thresholds (overridden by AppSetting when present)
DEFAULT_PII_EXPORT_THRESHOLD = 1000
DEFAULT_PII_EXPORT_WINDOW_MIN = 5
SQL_EXPORT_RECORD_WEIGHT = 10_000  # treat full SQL dump as large PII-capable export
LOGIN_KNOWN_IP_LOOKBACK_DAYS = 90
LOGIN_MIN_KNOWN_IPS = 1  # need at least one prior IP before flagging a new one
DEDUP_SECONDS = 15 * 60
ESCALATION_HOURS_BEFORE_DEADLINE = 12
ESCALATION_DEDUP_HOURS = 6
PDPA_DEADLINE_HOURS = 72
# สำนักงานคณะกรรมการคุ้มครองข้อมูลส่วนบุคคล (สคส.)
PDPC_HOME_URL = 'https://www.pdpc.or.th/'
PDPC_COMPLAINT_URL = 'https://complaint.pdpc.or.th/'


def _app():
    from .models import AppSetting
    return AppSetting.get_singleton()


def _ip(request) -> str:
    if request is None:
        return ''
    from .security_utils import client_ip
    return (client_ip(request) or '')[:64]


def _username(user) -> str:
    if user is None:
        return ''
    return (getattr(user, 'username', '') or str(user))[:150]


def parse_alert_emails(raw: str) -> list[str]:
    emails = []
    for part in (raw or '').replace(';', ',').replace('\n', ',').split(','):
        e = part.strip()
        if e and '@' in e and e not in emails:
            emails.append(e)
    return emails


def append_timeline(incident, *, event: str, detail: str = '', at=None):
    """Append an immutable timeline entry (ISO timestamps)."""
    at = at or timezone.now()
    entry = {
        'at': at.isoformat(),
        'event': event,
        'detail': (detail or '')[:2000],
    }
    timeline = list(incident.timeline or [])
    timeline.append(entry)
    incident.timeline = timeline
    incident.save(update_fields=['timeline', 'updated_at'])
    return entry


def create_incident(
    *,
    category: str,
    title: str,
    summary: str = '',
    severity: str | None = None,
    tenant=None,
    actor_user=None,
    request=None,
    record_count: int = 0,
    threshold_key: str = '',
    detail: dict | None = None,
    detected_at=None,
):
    """Create incident with explicit detected_at and first timeline row = detected."""
    from .models import SecurityIncident

    detected_at = detected_at or timezone.now()
    severity = severity or SecurityIncident.SEV_HIGH
    ip = _ip(request)
    incident = SecurityIncident.objects.create(
        tenant=tenant,
        category=category,
        severity=severity,
        title=(title or 'Security anomaly')[:255],
        summary=(summary or '')[:5000],
        detail=dict(detail or {}),
        detected_at=detected_at,
        actor_user=actor_user if getattr(actor_user, 'pk', None) else None,
        actor_username=_username(actor_user),
        ip_address=ip,
        record_count=int(record_count or 0),
        threshold_key=(threshold_key or '')[:80],
        timeline=[{
            'at': detected_at.isoformat(),
            'event': 'detected',
            'detail': 'ระบบตรวจพบความผิดปกติ — นาฬิกา PDPA 72 ชม. เริ่มนับจากจุดนี้',
        }],
        status=SecurityIncident.STATUS_PENDING_REVIEW,
    )
    try:
        dispatch_alerts(incident)
    except Exception:
        logger.exception('Alert dispatch failed for incident #%s', incident.pk)
        append_timeline(incident, event='alert_error', detail='dispatch_alerts raised')
    return incident


def _dedup_ok(key: str) -> bool:
    cache_key = f'sec:dedup:{key}'
    if cache.get(cache_key):
        return False
    cache.set(cache_key, 1, timeout=DEDUP_SECONDS)
    return True


def build_alert_text(incident, *, escalation: bool = False) -> str:
    """Compose alert body including deadline calc + สคส. links."""
    from .models import hours_until_pdpa_deadline

    deadline = incident.pdpa_deadline_at()
    hours_left = hours_until_pdpa_deadline(incident.detected_at)
    tenant_slug = getattr(incident.tenant, 'slug', '') or '-'
    if hours_left is None:
        hours_label = '-'
    elif hours_left < 0:
        hours_label = f'เลยกำหนดแล้ว {abs(hours_left):.1f} ชม.'
    else:
        hours_label = f'เหลือ {hours_left:.1f} ชม.'

    head = (
        '[Biz-Flow] ESCALATION — ใกล้ครบกำหนด PDPA 72 ชม.'
        if escalation
        else '[Biz-Flow Security Alert]'
    )
    lines = [
        f'{head} {incident.get_severity_display()}',
        f'Status: {incident.get_status_display()} ({incident.status})',
        f'Severity: {incident.get_severity_display()}',
        f'Title: {incident.title}',
        f'Detected at: {incident.detected_at.isoformat()}',
        f'PDPA deadline (detected+{PDPA_DEADLINE_HOURS}h): {deadline.isoformat() if deadline else "-"}',
        f'Time left: {hours_label}',
        f'Tenant: {tenant_slug}',
        f'Actor: {incident.actor_username or "-"}',
        f'IP: {incident.ip_address or "-"}',
        f'Record count: {incident.record_count}',
        f'Summary: {incident.summary}',
        f'Incident ID: {incident.pk}',
        '',
        '— ลิงก์ สคส. (สำนักงานคณะกรรมการคุ้มครองข้อมูลส่วนบุคคล) —',
        f'เว็บไซต์ สคส.: {PDPC_HOME_URL}',
        f'ยื่นเรื่องร้องเรียนออนไลน์: {PDPC_COMPLAINT_URL}',
    ]
    if escalation:
        lines.insert(
            1,
            f'⚠ เคสยังเป็น Pending Review และเหลือเวลาน้อยกว่า {ESCALATION_HOURS_BEFORE_DEADLINE} ชม. ก่อน deadline — เตือน DPO/IR ซ้ำกันตกหล่น',
        )
    return '\n'.join(lines)


def build_accept_login_ip_url(incident) -> str:
    from django.conf import settings as dj_settings
    from .security_utils import make_accept_login_ip_token

    token = make_accept_login_ip_token(incident_id=incident.pk)
    base = (getattr(dj_settings, 'SITE_URL', '') or 'https://biz-flow.org').rstrip('/')
    return f'{base}/security/incidents/accept-ip/{token}/'


def incident_ip_accepted(incident) -> bool:
    detail = incident.detail or {}
    return bool(detail.get('ip_accepted_at'))


def known_login_ip_fingerprints(user, *, since=None) -> set[str]:
    """IPs/fingerprints treated as trusted for unusual-login detection."""
    from .models import TenantActivityLog
    from .security_utils import login_ip_fingerprint

    if not user or not getattr(user, 'pk', None):
        return set()
    if since is None:
        since = timezone.now() - timedelta(days=LOGIN_KNOWN_IP_LOOKBACK_DAYS)
    known_fps: set[str] = set()
    qs = TenantActivityLog.objects.filter(
        user=user,
        action__in=('user.login', 'security.ip_baseline'),
        created_at__gte=since,
    ).exclude(ip_address='')
    for raw in qs.values_list('ip_address', flat=True).distinct()[:256]:
        fp = login_ip_fingerprint(raw)
        if fp:
            known_fps.add(fp)
    return known_fps


def accept_login_ip_for_incident(incident, *, accepted_via: str = 'email', actor_label: str = ''):
    """Mark incident IP as trusted baseline (TenantActivityLog security.ip_baseline)."""
    from .models import SecurityIncident, TenantActivityLog
    from .security_utils import login_ip_fingerprint

    if incident.category != SecurityIncident.CAT_UNUSUAL_LOGIN:
        raise ValueError('รองรับเฉพาะเหตุการณ์ Login จาก IP ใหม่')
    if incident_ip_accepted(incident):
        return {
            'already': True,
            'ip': (incident.detail or {}).get('accepted_ip') or incident.ip_address,
        }

    detail = dict(incident.detail or {})
    ip = (detail.get('new_ip') or incident.ip_address or '').strip()[:64]
    if not ip:
        raise ValueError('ไม่พบ IP ในเหตุการณ์นี้')
    fingerprint = detail.get('new_ip_fingerprint') or login_ip_fingerprint(ip)

    tenant = incident.tenant
    user = incident.actor_user
    if not tenant and user:
        from .services import get_user_profile
        profile = get_user_profile(user, tenant=None)
        tenant = profile.tenant if profile else None
    if not tenant:
        raise ValueError('ไม่พบ Tenant สำหรับบันทึก baseline')

    TenantActivityLog.objects.create(
        tenant=tenant,
        user=user if getattr(user, 'pk', None) else None,
        username=incident.actor_username or _username(user),
        category=TenantActivityLog.CATEGORY_USER,
        action='security.ip_baseline',
        summary=f'ยอมรับ IP เข้า baseline: {ip}',
        object_type='SecurityIncident',
        object_id=str(incident.pk),
        object_label=incident.title[:255],
        detail=f'via={accepted_via}; fingerprint={fingerprint}; by={actor_label or "-"}',
        ip_address=ip,
    )

    now = timezone.now()
    detail['ip_accepted_at'] = now.isoformat()
    detail['accepted_ip'] = ip
    detail['accepted_ip_fingerprint'] = fingerprint
    detail['accepted_via'] = accepted_via
    if actor_label:
        detail['accepted_by'] = actor_label[:255]
    incident.detail = detail
    if incident.status in (
        SecurityIncident.STATUS_OPEN,
        SecurityIncident.STATUS_PENDING_REVIEW,
    ):
        incident.status = SecurityIncident.STATUS_RESOLVED
    incident.save(update_fields=['detail', 'status', 'updated_at'])
    append_timeline(
        incident,
        event='ip_accepted',
        detail=f'IP {ip} added to login baseline via {accepted_via}' + (f' by {actor_label}' if actor_label else ''),
        at=now,
    )
    return {'already': False, 'ip': ip, 'fingerprint': fingerprint}


def build_alert_html(incident, *, escalation: bool = False) -> str:
    """HTML body for security alert emails (includes Accept IP button when applicable)."""
    from .models import SecurityIncident
    import html as html_module

    text = build_alert_text(incident, escalation=escalation)
    safe_text = html_module.escape(text).replace('\n', '<br>\n')
    accept_block = ''
    if (
        incident.category == SecurityIncident.CAT_UNUSUAL_LOGIN
        and not incident_ip_accepted(incident)
        and not escalation
    ):
        accept_url = build_accept_login_ip_url(incident)
        ip_show = html_module.escape(
            (incident.detail or {}).get('new_ip') or incident.ip_address or '-'
        )
        accept_block = f'''
        <div style="margin:24px 0;padding:16px;background:#ecfdf5;border:1px solid #6ee7b7;border-radius:8px;">
            <p style="margin:0 0 12px;font-size:15px;color:#065f46;">
                หากการ login จาก IP <strong>{ip_show}</strong> เป็นของคุณหรือทีมที่ไว้ใจได้
                กดปุ่มด้านล่างเพื่อ<strong>ยอมรับ IP</strong> และบันทึกเข้า baseline — จะไม่แจ้งเตือนซ้ำสำหรับ IP/เครือข่ายนี้
            </p>
            <p style="margin:0 0 16px;text-align:center;">
                <a href="{html_module.escape(accept_url)}"
                   style="display:inline-block;padding:12px 24px;background:#059669;color:#ffffff;
                          text-decoration:none;border-radius:6px;font-weight:600;font-size:16px;">
                    ✓ Accept IP address
                </a>
            </p>
            <p style="margin:0;font-size:12px;color:#047857;word-break:break-all;">
                ลิงก์หมดอายุใน 7 วัน · หากไม่ใช่คุณ อย่ากด — ให้เปลี่ยนรหัสผ่านและตรวจสอบบัญชี
            </p>
        </div>
        '''
    return f'''<!DOCTYPE html>
<html><body style="font-family:Segoe UI,Arial,sans-serif;font-size:14px;color:#1e293b;line-height:1.5;">
{accept_block}
<div style="padding:12px;background:#f8fafc;border-radius:8px;border:1px solid #e2e8f0;">
{safe_text}
</div>
</body></html>'''


def dispatch_alerts(incident, *, escalation: bool = False) -> dict:
    """Send immediate alerts via Email / Telegram / Slack / Webhook."""
    app = _app()
    results = {'email': None, 'telegram': None, 'slack': None, 'webhook': None}
    deadline = incident.pdpa_deadline_at()
    tenant_slug = getattr(incident.tenant, 'slug', '') or '-'
    text = build_alert_text(incident, escalation=escalation)
    html_body = build_alert_html(incident, escalation=escalation)
    subject_prefix = 'ESCALATION' if escalation else f'Security/{incident.severity}'

    # Email
    emails = parse_alert_emails(getattr(app, 'security_alert_emails', '') or '')
    if not emails:
        emails = parse_alert_emails(getattr(app, 'notify_email', '') or '')
    if emails:
        try:
            from .models import SecurityIncident
            plain = text
            if (
                incident.category == SecurityIncident.CAT_UNUSUAL_LOGIN
                and not incident_ip_accepted(incident)
                and not escalation
            ):
                plain = text + '\n\nAccept IP (add to baseline):\n' + build_accept_login_ip_url(incident)
            from .mail_notify import send_platform_mail
            send_platform_mail(
                subject=f'[{subject_prefix}] {incident.title}'[:200],
                message=plain,
                html_message=html_body,
                recipient_list=emails,
                fail_silently=True,
            )
            results['email'] = {'ok': True, 'to': emails}
            append_timeline(
                incident,
                event='alert_email_escalation' if escalation else 'alert_email',
                detail=f'to={",".join(emails)}',
            )
        except Exception as exc:
            results['email'] = {'ok': False, 'error': str(exc)[:300]}
            append_timeline(incident, event='alert_email_failed', detail=str(exc)[:500])
            logger.exception('Security email alert failed')

    # Telegram Bot API
    tg_token = (getattr(app, 'security_telegram_bot_token', '') or '').strip()
    tg_chat = (getattr(app, 'security_telegram_chat_id', '') or '').strip()
    if tg_token and tg_chat:
        try:
            results['telegram'] = _post_telegram(tg_token, tg_chat, text[:3900])
            append_timeline(
                incident,
                event='alert_telegram_escalation' if escalation else 'alert_telegram',
                detail='ok' if results['telegram'].get('ok') else results['telegram'].get('error', ''),
            )
        except Exception as exc:
            results['telegram'] = {'ok': False, 'error': str(exc)[:300]}
            append_timeline(incident, event='alert_telegram_failed', detail=str(exc)[:500])
    elif tg_token or tg_chat:
        results['telegram'] = {'ok': False, 'error': 'ต้องตั้งทั้ง Bot Token และ Chat ID'}
        append_timeline(incident, event='alert_telegram_failed', detail='missing token or chat_id')

    # Slack
    slack_url = (getattr(app, 'security_slack_webhook_url', '') or '').strip()
    if slack_url:
        try:
            results['slack'] = _post_json(slack_url, {'text': text})
            append_timeline(
                incident,
                event='alert_slack_escalation' if escalation else 'alert_slack',
                detail='ok' if results['slack'].get('ok') else results['slack'].get('error', ''),
            )
        except Exception as exc:
            results['slack'] = {'ok': False, 'error': str(exc)[:300]}
            append_timeline(incident, event='alert_slack_failed', detail=str(exc)[:500])

    # Generic webhook
    webhook_url = (getattr(app, 'security_webhook_url', '') or '').strip()
    if webhook_url:
        from .models import hours_until_pdpa_deadline
        payload = {
            'event': 'security_incident_escalation' if escalation else 'security_incident',
            'incident_id': incident.pk,
            'category': incident.category,
            'severity': incident.severity,
            'status': incident.status,
            'title': incident.title,
            'summary': incident.summary,
            'detected_at': incident.detected_at.isoformat(),
            'pdpa_deadline_at': deadline.isoformat() if deadline else None,
            'hours_until_deadline': hours_until_pdpa_deadline(incident.detected_at),
            'tenant': tenant_slug,
            'actor': incident.actor_username,
            'ip': incident.ip_address,
            'record_count': incident.record_count,
            'timeline': incident.timeline,
            'detail': incident.detail,
            'pdpc_home_url': PDPC_HOME_URL,
            'pdpc_complaint_url': PDPC_COMPLAINT_URL,
            'escalation': escalation,
        }
        try:
            results['webhook'] = _post_json(webhook_url, payload)
            append_timeline(
                incident,
                event='alert_webhook_escalation' if escalation else 'alert_webhook',
                detail='ok' if results['webhook'].get('ok') else results['webhook'].get('error', ''),
            )
        except Exception as exc:
            results['webhook'] = {'ok': False, 'error': str(exc)[:300]}
            append_timeline(incident, event='alert_webhook_failed', detail=str(exc)[:500])

    any_ok = any(isinstance(v, dict) and v.get('ok') for v in results.values() if v)
    any_attempt = any(v is not None for v in results.values())
    incident.notification_results = results
    incident.notified_at = timezone.now() if any_attempt else incident.notified_at
    if not any_attempt:
        incident.notification_status = 'no_channel_configured'
        append_timeline(
            incident,
            event='alert_skipped',
            detail='ยังไม่ได้ตั้งค่า Email / Telegram / Slack / Webhook ใน App Setting',
        )
    elif any_ok:
        incident.notification_status = 'escalated' if escalation else 'sent'
    else:
        incident.notification_status = 'failed'
    update_fields = [
        'notification_results', 'notified_at', 'notification_status', 'updated_at',
    ]
    if escalation and any_ok:
        incident.last_escalation_at = timezone.now()
        incident.escalation_count = int(incident.escalation_count or 0) + 1
        update_fields.extend(['last_escalation_at', 'escalation_count'])
        append_timeline(
            incident,
            event='escalation_sent',
            detail=f'count={incident.escalation_count}; hours_left<{ESCALATION_HOURS_BEFORE_DEADLINE}',
        )
    incident.save(update_fields=update_fields)
    return results


def list_pending_review_for_escalation(*, hours_threshold: float = ESCALATION_HOURS_BEFORE_DEADLINE):
    """Rows equivalent to polling a sheet: Pending Review + time-left calc."""
    from .models import SecurityIncident, hours_until_pdpa_deadline

    pending_statuses = (
        SecurityIncident.STATUS_PENDING_REVIEW,
        SecurityIncident.STATUS_OPEN,
    )
    rows = []
    now = timezone.now()
    qs = SecurityIncident.objects.filter(status__in=pending_statuses).select_related('tenant')
    for inc in qs.iterator():
        hours_left = hours_until_pdpa_deadline(inc.detected_at, now=now)
        if hours_left is None:
            continue
        # ≤ threshold hours remaining (รวมเคสเลยกำหนดแล้ว)
        if hours_left > hours_threshold:
            continue
        deadline = inc.pdpa_deadline_at()
        rows.append({
            'incident_id': inc.pk,
            'status': inc.status,
            'status_label': inc.get_status_display(),
            'title': inc.title,
            'tenant': getattr(inc.tenant, 'slug', '') or '',
            'detected_at': inc.detected_at.isoformat(),
            'pdpa_deadline_at': deadline.isoformat() if deadline else None,
            'hours_until_deadline': round(hours_left, 2),
            'escalation_count': inc.escalation_count,
            'last_escalation_at': inc.last_escalation_at.isoformat() if inc.last_escalation_at else None,
            'pdpc_home_url': PDPC_HOME_URL,
            'pdpc_complaint_url': PDPC_COMPLAINT_URL,
        })
    return rows


def poll_pending_review_escalations(
    *,
    hours_threshold: float = ESCALATION_HOURS_BEFORE_DEADLINE,
    dedup_hours: float = ESCALATION_DEDUP_HOURS,
    dry_run: bool = False,
) -> dict:
    """Schedule-trigger equivalent: poll Pending Review incidents and escalate near deadline."""
    from .models import SecurityIncident, hours_until_pdpa_deadline

    now = timezone.now()
    pending_statuses = (
        SecurityIncident.STATUS_PENDING_REVIEW,
        SecurityIncident.STATUS_OPEN,
    )
    scanned = 0
    candidates = 0
    sent = 0
    skipped_dedup = 0
    details = []

    for inc in SecurityIncident.objects.filter(status__in=pending_statuses).iterator():
        scanned += 1
        hours_left = hours_until_pdpa_deadline(inc.detected_at, now=now)
        if hours_left is None or hours_left > hours_threshold:
            continue
        candidates += 1
        if inc.last_escalation_at:
            since = (now - inc.last_escalation_at).total_seconds() / 3600.0
            if since < dedup_hours:
                skipped_dedup += 1
                details.append({'id': inc.pk, 'action': 'skip_dedup', 'hours_left': hours_left})
                continue
        if dry_run:
            details.append({'id': inc.pk, 'action': 'dry_run_escalate', 'hours_left': hours_left})
            continue
        dispatch_alerts(inc, escalation=True)
        sent += 1
        details.append({'id': inc.pk, 'action': 'escalated', 'hours_left': hours_left})

    return {
        'scanned': scanned,
        'candidates': candidates,
        'sent': sent,
        'skipped_dedup': skipped_dedup,
        'hours_threshold': hours_threshold,
        'details': details,
        'pdpc_home_url': PDPC_HOME_URL,
        'pdpc_complaint_url': PDPC_COMPLAINT_URL,
    }


def send_telegram_test(*, bot_token: str = '', chat_id: str = '') -> tuple[bool, str]:
    """Send a one-off test message. Uses AppSetting when args are blank."""
    app = _app()
    token = (bot_token or getattr(app, 'security_telegram_bot_token', '') or '').strip()
    chat = (chat_id or getattr(app, 'security_telegram_chat_id', '') or '').strip()
    if not token:
        return False, 'ยังไม่มี Telegram Bot Token — กรอกแล้วกดบันทึก หรือใส่ในฟอร์มก่อนทดสอบ'
    if not chat:
        return False, 'ยังไม่มี Telegram Chat ID — กรอก Chat ID ของกลุ่ม/ผู้รับก่อน'
    from django.utils import timezone as dj_tz
    msg = (
        '[Biz-Flow] ทดสอบแจ้งเตือน Telegram สำเร็จ\n'
        f'เวลา: {dj_tz.now().isoformat()}\n'
        'ระบบพร้อมส่ง Security Alert ไปยังแชทนี้'
    )
    result = _post_telegram(token, chat, msg)
    if result.get('ok'):
        return True, f'ส่งข้อความทดสอบไป Telegram Chat ID {chat} แล้ว'
    err = result.get('error') or result.get('body') or 'ส่งไม่สำเร็จ'
    return False, f'Telegram ไม่สำเร็จ: {err}'


def _post_telegram(bot_token: str, chat_id: str, message: str) -> dict:
    """Send message via Telegram Bot API (sendMessage)."""
    url = f'https://api.telegram.org/bot{bot_token}/sendMessage'
    payload = {
        'chat_id': chat_id,
        'text': message,
        'disable_web_page_preview': True,
    }
    raw = json.dumps(payload, ensure_ascii=False).encode('utf-8')
    req = urllib.request.Request(
        url,
        data=raw,
        method='POST',
        headers={'Content-Type': 'application/json'},
    )
    try:
        with urllib.request.urlopen(req, timeout=12) as resp:
            body = resp.read().decode('utf-8', errors='replace')
            ok = 200 <= resp.status < 300
            if ok:
                try:
                    data = json.loads(body)
                    ok = bool(data.get('ok', True))
                except Exception:
                    pass
            return {'ok': ok, 'status': resp.status, 'body': body[:200]}
    except urllib.error.HTTPError as exc:
        return {
            'ok': False,
            'status': exc.code,
            'error': exc.read().decode('utf-8', errors='replace')[:300],
        }
    except Exception as exc:
        return {'ok': False, 'error': str(exc)[:300]}


def _post_json(url: str, payload: dict) -> dict:
    raw = json.dumps(payload, ensure_ascii=False, default=str).encode('utf-8')
    req = urllib.request.Request(
        url,
        data=raw,
        method='POST',
        headers={'Content-Type': 'application/json'},
    )
    try:
        with urllib.request.urlopen(req, timeout=12) as resp:
            return {'ok': 200 <= resp.status < 300, 'status': resp.status}
    except urllib.error.HTTPError as exc:
        return {'ok': False, 'status': exc.code, 'error': exc.read().decode('utf-8', errors='replace')[:300]}
    except Exception as exc:
        return {'ok': False, 'error': str(exc)[:300]}


# --- PII export threshold detector ---


def note_pii_export(
    *,
    request=None,
    tenant=None,
    user=None,
    record_count: int,
    source: str,
    detail: dict | None = None,
):
    """Accumulate PII export volume in the rolling window; alert when over threshold."""
    try:
        count = int(record_count or 0)
    except (TypeError, ValueError):
        count = 0
    if count <= 0:
        return None

    app = _app()
    threshold = int(getattr(app, 'security_pii_export_threshold', None) or DEFAULT_PII_EXPORT_THRESHOLD)
    window_min = int(getattr(app, 'security_pii_export_window_minutes', None) or DEFAULT_PII_EXPORT_WINDOW_MIN)
    window_min = max(1, min(window_min, 120))
    threshold = max(1, threshold)

    tenant_id = getattr(tenant, 'pk', None) or 0
    user_id = getattr(user, 'pk', None) or 0
    cache_key = f'sec:pii_export:{tenant_id}:{user_id}'
    now = time.time()
    entries = cache.get(cache_key) or []
    if not isinstance(entries, list):
        entries = []
    cutoff = now - (window_min * 60)
    entries = [(t, c) for t, c in entries if isinstance(t, (int, float)) and t >= cutoff]
    entries.append((now, count))
    cache.set(cache_key, entries, timeout=window_min * 60 + 120)
    total = sum(int(c or 0) for _, c in entries)

    if total < threshold:
        return None

    dedup = f'pii:{tenant_id}:{user_id}:{threshold}:{window_min}'
    if not _dedup_ok(dedup):
        return None

    from .models import SecurityIncident
    return create_incident(
        category=SecurityIncident.CAT_BULK_EXPORT,
        severity=SecurityIncident.SEV_CRITICAL if total >= threshold * 2 else SecurityIncident.SEV_HIGH,
        title=f'Export PII เกินเกณฑ์ ({total:,} รายการ / {window_min} นาที)',
        summary=(
            f'ตรวจพบการดึง/ส่งออกข้อมูลส่วนบุคคลรวม {total:,} รายการ '
            f'ภายใน {window_min} นาที (เกณฑ์ {threshold:,}) · แหล่งล่าสุด: {source}'
        ),
        tenant=tenant,
        actor_user=user,
        request=request,
        record_count=total,
        threshold_key=f'pii_export>{threshold}/{window_min}m',
        detail={
            'source': source,
            'window_minutes': window_min,
            'threshold': threshold,
            'window_total': total,
            'this_export': count,
            **(detail or {}),
        },
    )


def note_sql_export(*, request=None, tenant=None, user=None, source: str = 'sql_export'):
    """Full tenant SQL dump is treated as a high-volume export signal."""
    return note_pii_export(
        request=request,
        tenant=tenant,
        user=user,
        record_count=SQL_EXPORT_RECORD_WEIGHT,
        source=source,
        detail={'kind': 'sql_dump'},
    )


def record_successful_login(*, request, user):
    """Write login activity + unusual-IP check once auth_login succeeds."""
    try:
        from .activity_log import CAT_USER, log_activity
        from .services import get_user_profile

        profile = get_user_profile(user)
        tenant = profile.tenant if profile else None
        note_unusual_login(request=request, user=user, tenant=tenant)
        if tenant:
            log_activity(
                tenant=tenant,
                user=user,
                category=CAT_USER,
                action='user.login',
                summary=f'เข้าสู่ระบบ: {user.username}',
                object_type='User',
                object_id=str(user.pk),
                object_label=user.username,
                request=request,
                write_tax_audit=False,
            )
    except Exception:
        logger.exception('record_successful_login failed for %s', _username(user))


def note_unusual_login(*, request=None, user=None, tenant=None):
    """Alert when login IP fingerprint is not among the user's recent known IPs.

    IPv6 mobile addresses rotate suffixes within the same /64 — compare /64 prefixes.
    Baseline is user-wide (all tenants) because superusers share one account.
    Call BEFORE writing the current login activity row so the baseline excludes this IP.
    """
    app = _app()
    if not getattr(app, 'security_unusual_login_enabled', True):
        return None
    if user is None or not getattr(user, 'pk', None):
        return None

    from .security_utils import client_ip, login_ip_fingerprint

    ip = (client_ip(request) if request else '')[:64]
    if not ip:
        return None

    from .models import TenantActivityLog

    since = timezone.now() - timedelta(days=LOGIN_KNOWN_IP_LOOKBACK_DAYS)
    known_fps = known_login_ip_fingerprints(user, since=since)

    if len(known_fps) < LOGIN_MIN_KNOWN_IPS:
        return None

    current_fp = login_ip_fingerprint(ip)
    if not current_fp or current_fp in known_fps:
        return None

    dedup = f'login:{getattr(user, "pk", 0)}:{current_fp}'
    if not _dedup_ok(dedup):
        return None

    from .models import SecurityIncident
    fp_note = f' (fingerprint {current_fp})' if current_fp != ip else ''
    return create_incident(
        category=SecurityIncident.CAT_UNUSUAL_LOGIN,
        severity=SecurityIncident.SEV_HIGH,
        title=f'Login จาก IP ใหม่: {ip}',
        summary=(
            f'ผู้ใช้ {_username(user)} เข้าสู่ระบบจาก IP {ip}{fp_note} '
            f'ซึ่งไม่ตรงกับเครือข่าย/IP ที่เคยใช้ ({len(known_fps)} รูปแบบใน {LOGIN_KNOWN_IP_LOOKBACK_DAYS} วัน)'
        ),
        tenant=tenant,
        actor_user=user,
        request=request,
        threshold_key='unusual_login_ip',
        detail={
            'known_fingerprints_sample': sorted(known_fps)[:10],
            'new_ip': ip,
            'new_ip_fingerprint': current_fp,
        },
    )


def note_privilege_escalation(
    *,
    request=None,
    tenant=None,
    actor=None,
    target_user=None,
    before_role: str = '',
    after_role: str = '',
    extra: dict | None = None,
):
    """Alert when a user is elevated to tenant_admin (or similar)."""
    app = _app()
    if not getattr(app, 'security_privilege_alert_enabled', True):
        return None

    before = (before_role or '').strip()
    after = (after_role or '').strip()
    elevated = after == 'tenant_admin' and before != 'tenant_admin'
    if not elevated:
        return None

    actor_is_admin = False
    try:
        if actor and getattr(actor, 'is_superuser', False):
            actor_is_admin = True
        elif actor and tenant:
            from .models import UserProfile
            actor_is_admin = UserProfile.objects.filter(
                user=actor, tenant=tenant, role='tenant_admin',
            ).exists()
    except Exception:
        pass

    dedup = f'priv:{getattr(tenant, "pk", 0)}:{getattr(target_user, "pk", 0)}:{after}'
    if not _dedup_ok(dedup):
        return None

    from .models import SecurityIncident
    severity = SecurityIncident.SEV_CRITICAL if not actor_is_admin else SecurityIncident.SEV_HIGH
    return create_incident(
        category=SecurityIncident.CAT_PRIVILEGE,
        severity=severity,
        title=f'ยกระดับสิทธิ์ → tenant_admin: {_username(target_user)}',
        summary=(
            f'{_username(actor) or "unknown"} เปลี่ยนบทบาทของ {_username(target_user)} '
            f'จาก "{before or "-"}" เป็น "{after}"'
            + ('' if actor_is_admin else ' · ผู้กระทำไม่ใช่ admin ที่รู้จัก')
        ),
        tenant=tenant,
        actor_user=actor,
        request=request,
        threshold_key='privilege_escalation',
        detail={
            'before_role': before,
            'after_role': after,
            'target': _username(target_user),
            'actor_is_admin': actor_is_admin,
            **(extra or {}),
        },
    )


def count_export_package_records(package: dict) -> int:
    """Rough PII record count from a DSAR export package dict."""
    if not isinstance(package, dict):
        return 1
    n = 0
    for key, val in package.items():
        if key in ('meta', 'exported_at', 'version'):
            continue
        if isinstance(val, list):
            n += len(val)
        elif isinstance(val, dict):
            n += 1
            for nested in val.values():
                if isinstance(nested, list):
                    n += len(nested)
        else:
            n += 1
    return max(n, 1)
