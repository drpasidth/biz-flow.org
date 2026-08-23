"""Resolve AI Chat / CoA ingest webhook settings (separate from AI-OCR)."""

from __future__ import annotations

from dataclasses import dataclass

from django.conf import settings


@dataclass
class AIChatConfig:
    webhook_url: str
    ingest_webhook_url: str
    timeout_seconds: int
    system_prompt: str
    source: str  # appsetting | env | aichatsetting | none

    @property
    def is_configured(self) -> bool:
        return bool(self.webhook_url)


def _https_webhook_url(raw: str) -> str:
    url = (raw or '').strip()
    if not url:
        return ''
    if url.lower().startswith('https://'):
        return url
    allow_insecure = getattr(settings, 'ALLOW_INSECURE_AI_CHAT_WEBHOOK', False)
    if url.lower().startswith('http://') and allow_insecure:
        return url
    return ''


def _legacy_ai_chat_setting():
    try:
        from .models import AIChatSetting
        return AIChatSetting.objects.filter(is_enabled=True).first()
    except Exception:
        return None


def resolve_ai_chat_config() -> AIChatConfig:
    """AppSetting (superuser UI) → env → AIChatSetting (Django Admin legacy)."""
    webhook = ingest = ''
    timeout = int(getattr(settings, 'N8N_AI_CHAT_TIMEOUT', 120) or 120)
    system_prompt = (
        'You are an accounting advisor for a Thai managerial accounting system. '
        'Answer clearly and practically.'
    )
    source = 'none'

    try:
        from .models import AppSetting
        app = AppSetting.get_singleton()
        webhook = _https_webhook_url(getattr(app, 'ai_chat_webhook_url', '') or '')
        ingest = _https_webhook_url(getattr(app, 'ai_chat_coa_ingest_webhook_url', '') or '')
        if getattr(app, 'ai_chat_timeout_seconds', None):
            timeout = max(30, min(int(app.ai_chat_timeout_seconds or 120), 300))
        if webhook or ingest:
            source = 'appsetting'
    except Exception:
        pass

    if not webhook:
        webhook = _https_webhook_url(getattr(settings, 'N8N_AI_CHAT_WEBHOOK_URL', '') or '')
        if webhook and source == 'none':
            source = 'env'
    if not ingest:
        ingest = _https_webhook_url(getattr(settings, 'N8N_AI_CHAT_COA_INGEST_WEBHOOK_URL', '') or '')
        if ingest and source == 'none':
            source = 'env'

    legacy = _legacy_ai_chat_setting()
    if legacy:
        if not webhook:
            webhook = _https_webhook_url(legacy.webhook_url or '')
            if webhook:
                source = 'aichatsetting'
        if not ingest:
            ingest = _https_webhook_url(legacy.ingest_webhook_url or '')
        if legacy.system_prompt:
            system_prompt = legacy.system_prompt
        if legacy.timeout_seconds:
            timeout = max(30, min(int(legacy.timeout_seconds or 120), 300))

    return AIChatConfig(
        webhook_url=webhook,
        ingest_webhook_url=ingest,
        timeout_seconds=timeout,
        system_prompt=system_prompt,
        source=source,
    )


def ai_chat_webhook_headers(*, tenant=None, username='') -> dict:
    """Headers required by n8n / reverse proxy (User-Agent avoids 403)."""
    slug = getattr(tenant, 'slug', '') if tenant else ''
    return {
        'Content-Type': 'application/json',
        'Accept': 'application/json',
        'User-Agent': 'Biz-Flow-AI-Chat/1.0',
        'X-Source': 'biz-flow-ai-chat',
        'X-Tenant-Slug': slug or '',
        'X-Username': username or '',
    }
