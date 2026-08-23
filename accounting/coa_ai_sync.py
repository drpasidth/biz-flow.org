"""Track chart-of-accounts fingerprint vs last successful n8n/Qdrant ingest."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from django.utils.text import get_valid_filename


def chart_file_qdrant_key(filename: str) -> str:
    name = (filename or '').strip()
    if not name:
        return ''
    return Path(name).stem


def _chart_of_accounts_storage_dir(*, create=False):
    from django.conf import settings

    chart_dir = Path(settings.MEDIA_ROOT) / 'chart_of_accounts'
    if create:
        chart_dir.mkdir(parents=True, exist_ok=True)
    return chart_dir


def selected_chart_of_accounts_name(tenant) -> str:
    if not tenant:
        return ''
    tenant_key = get_valid_filename(getattr(tenant, 'slug', '') or str(tenant.pk))
    selection_path = _chart_of_accounts_storage_dir() / 'selections' / f'{tenant_key}.txt'
    if not selection_path.exists():
        return ''
    filename = selection_path.read_text(encoding='utf-8').strip()
    if not filename:
        return ''
    chart_path = _chart_of_accounts_storage_dir() / Path(filename).name
    if not chart_path.exists() or not chart_path.is_file():
        return ''
    return Path(filename).name


def coa_fingerprint(tenant) -> str:
    from .models import Account

    if not tenant:
        return ''
    rows = list(
        Account.objects.filter(tenant=tenant, is_active=True)
        .order_by('code')
        .values_list('code', 'name', 'type', 'normal', 'parent')
    )
    selected = selected_chart_of_accounts_name(tenant) or ''
    lines = [f'selected={selected}']
    for code, name, account_type, normal, parent in rows:
        lines.append(f'{code}|{name}|{account_type}|{normal}|{parent or ""}')
    return hashlib.sha256('\n'.join(lines).encode('utf-8')).hexdigest()


def coa_ai_sync_state_path(tenant, *, create=False) -> Path:
    sync_dir = _chart_of_accounts_storage_dir(create=create) / 'ai_sync'
    if create:
        sync_dir.mkdir(parents=True, exist_ok=True)
    tenant_key = get_valid_filename(getattr(tenant, 'slug', '') or str(tenant.pk))
    return sync_dir / f'{tenant_key}.json'


def active_chart_file_key(tenant) -> str:
    """Qdrant metadata chart_file key (filename stem or tenant fallback)."""
    if not tenant:
        return ''
    return chart_file_qdrant_key(selected_chart_of_accounts_name(tenant)) or f'tenant_{tenant.slug}_active'


def build_coa_ingest_payload(tenant) -> dict:
    """Payload for n8n webhook path accounting-coa-ingest."""
    from .models import Account

    if not tenant:
        raise ValueError('Tenant is required')

    accounts = list(
        Account.objects.filter(tenant=tenant, is_active=True)
        .order_by('code')
        .values('code', 'name', 'type', 'normal', 'parent')
    )
    if not accounts:
        raise ValueError('No active accounts to sync')

    parent_codes = {row['parent'] for row in accounts if row.get('parent')}
    chart_file = active_chart_file_key(tenant)
    account_rows = []
    for row in accounts:
        code = str(row.get('code') or '').strip()
        name = str(row.get('name') or '').strip()
        is_postable = code not in parent_codes
        account_rows.append({
            'code': code,
            'name': name,
            'type': row.get('type') or '',
            'normal': row.get('normal') or '',
            'parent': row.get('parent') or '',
            'is_postable': is_postable,
            'text': (
                f'[{chart_file}] Account {code} | {name} | type={row.get("type") or ""} | '
                f'normal={row.get("normal") or ""} | parent={row.get("parent") or "-"} | '
                f'{"postable" if is_postable else "parent"}'
            ),
        })

    return {
        'action': 'upsert_chart_of_accounts',
        'replace_existing': True,
        'chart_file': chart_file,
        'chart_of_accounts_name': selected_chart_of_accounts_name(tenant) or chart_file,
        'tenant': {
            'slug': getattr(tenant, 'slug', '') or '',
            'name': getattr(tenant, 'name', '') or '',
        },
        'accounts': account_rows,
    }


def push_tenant_coa_to_ai(tenant, *, ingest_webhook_url='', timeout_seconds=120) -> dict:
    """POST live tenant accounts to n8n CoA ingest webhook, then mark local sync state."""
    import urllib.error
    import urllib.request

    from .ai_chat_config import ai_chat_webhook_headers, resolve_ai_chat_config

    if not tenant:
        raise ValueError('Tenant is required')

    cfg = resolve_ai_chat_config()
    url = (ingest_webhook_url or '').strip() or cfg.ingest_webhook_url
    timeout = max(30, min(int(timeout_seconds or cfg.timeout_seconds or 120), 300))
    if not url:
        raise ValueError(
            'ยังไม่ได้ตั้งค่า Chart-of-accounts ingest webhook URL '
            '(ตั้งค่าบริษัท → AI Chat → CoA Ingest หรือ Django Admin → AI Chat Setting)'
        )

    payload = build_coa_ingest_payload(tenant)
    request = urllib.request.Request(
        url,
        data=json.dumps(payload).encode('utf-8'),
        headers=ai_chat_webhook_headers(tenant=tenant),
        method='POST',
    )
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            response_text = response.read().decode('utf-8', errors='replace')
    except urllib.error.HTTPError as exc:
        error_text = exc.read().decode('utf-8', errors='replace') if exc.fp else str(exc)
        raise RuntimeError(f'n8n ingest error ({exc.code}): {error_text}') from exc
    except Exception as exc:
        raise RuntimeError(f'ไม่สามารถเชื่อมต่อ CoA ingest webhook ได้: {exc}') from exc

    parsed = {}
    if response_text.strip():
        try:
            parsed = json.loads(response_text)
        except json.JSONDecodeError:
            parsed = {'raw': response_text}

    mark_coa_synced_to_ai(tenant, chart_file=payload['chart_file'])
    return {
        'ok': True,
        'chart_file': payload['chart_file'],
        'account_count': len(payload['accounts']),
        'response': parsed,
    }


def mark_coa_synced_to_ai(tenant, *, chart_file=''):
    from django.utils import timezone

    from .models import Account

    if not tenant:
        return
    path = coa_ai_sync_state_path(tenant, create=True)
    key = chart_file or active_chart_file_key(tenant)
    payload = {
        'fingerprint': coa_fingerprint(tenant),
        'chart_file': key,
        'account_count': Account.objects.filter(tenant=tenant, is_active=True).count(),
        'synced_at': timezone.now().isoformat(),
    }
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding='utf-8')


def coa_ai_sync_status(tenant) -> dict:
    from .models import Account

    status = {
        'needs_resync': False,
        'never_synced': False,
        'synced_at': '',
        'synced_chart_file': '',
        'synced_account_count': 0,
    }
    if not tenant:
        return status
    if not Account.objects.filter(tenant=tenant, is_active=True).exists():
        return status

    path = coa_ai_sync_state_path(tenant)
    current_fp = coa_fingerprint(tenant)
    if not path.exists():
        status['needs_resync'] = True
        status['never_synced'] = True
        return status
    try:
        data = json.loads(path.read_text(encoding='utf-8'))
    except Exception:
        status['needs_resync'] = True
        status['never_synced'] = True
        return status

    status['synced_at'] = data.get('synced_at') or ''
    status['synced_chart_file'] = data.get('chart_file') or ''
    status['synced_account_count'] = int(data.get('account_count') or 0)
    if data.get('fingerprint') != current_fp:
        status['needs_resync'] = True
    return status
