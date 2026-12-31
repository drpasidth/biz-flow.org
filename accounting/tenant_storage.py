"""Per-tenant storage backend (SQLite3 vs PostgreSQL) for superuser provisioning."""

from __future__ import annotations

import re
from pathlib import Path
from urllib.parse import unquote, urlparse

from django.conf import settings

BACKEND_SQLITE = 'sqlite'
BACKEND_POSTGRES = 'postgresql'
BACKEND_CHOICES = (
    (BACKEND_SQLITE, 'SQLite3'),
    (BACKEND_POSTGRES, 'PostgreSQL'),
)

_SLUG_SAFE = re.compile(r'[^a-zA-Z0-9_-]+')


class TenantStorageError(ValueError):
    """Invalid storage settings or connection failure."""


def normalize_backend(raw: str) -> str:
    value = (raw or '').strip().lower()
    if value in ('sqlite', 'sqlite3', 'file'):
        return BACKEND_SQLITE
    if value in ('postgresql', 'postgres', 'pgsql', 'pg'):
        return BACKEND_POSTGRES
    raise TenantStorageError('เลือกที่เก็บข้อมูลเป็น SQLite3 หรือ PostgreSQL เท่านั้น')


def tenant_data_root() -> Path:
    configured = getattr(settings, 'TENANT_DATA_ROOT', None)
    if configured:
        return Path(configured)
    return Path(settings.BASE_DIR) / 'tenant_data'


def default_sqlite_path(slug: str) -> Path:
    safe = _SLUG_SAFE.sub('_', (slug or 'tenant').strip()) or 'tenant'
    return tenant_data_root() / f'{safe}.sqlite3'


def parse_postgres_url(url: str) -> dict:
    """Parse a PostgreSQL URL / host string into connection parts (no credentials required).

    Accepted examples:
      postgresql://db.example.com:5432/accounting_acme
      postgres://db.example.com/accounting_acme
      db.example.com:5432/accounting_acme
      db.example.com/accounting_acme
    """
    raw = (url or '').strip()
    if not raw:
        raise TenantStorageError('กรุณาระบุ PostgreSQL URL')

    parsed = urlparse(raw if '://' in raw else f'postgresql://{raw}')
    scheme = (parsed.scheme or '').lower()
    if scheme and scheme not in ('postgresql', 'postgres', 'pgsql'):
        raise TenantStorageError('PostgreSQL URL ต้องขึ้นต้นด้วย postgresql:// หรือ postgres://')

    host = unquote(parsed.hostname or '') or ''
    if not host and parsed.path and '://' not in raw:
        # rare: "hostname" only
        host = raw.split('/')[0].split(':')[0]
    if not host:
        raise TenantStorageError('ไม่พบ host ใน PostgreSQL URL')

    port = parsed.port or 5432
    dbname = (parsed.path or '').lstrip('/')
    if not dbname:
        raise TenantStorageError('ไม่พบชื่อฐานข้อมูลใน PostgreSQL URL (เช่น …/dbname)')
    if '/' in dbname:
        dbname = dbname.split('/', 1)[0]
    dbname = unquote(dbname)

    user_from_url = unquote(parsed.username or '') if parsed.username else ''
    password_from_url = unquote(parsed.password or '') if parsed.password else ''

    return {
        'host': host,
        'port': int(port),
        'name': dbname,
        'user': user_from_url,
        'password': password_from_url,
    }


def django_db_config_for_sqlite(path: Path | str) -> dict:
    return {
        'ENGINE': 'django.db.backends.sqlite3',
        'NAME': str(path),
    }


def django_db_config_for_postgres(*, host: str, port: int, name: str, user: str, password: str) -> dict:
    return {
        'ENGINE': 'django.db.backends.postgresql',
        'NAME': name,
        'USER': user,
        'PASSWORD': password,
        'HOST': host,
        'PORT': str(port or 5432),
        'OPTIONS': {'connect_timeout': 8},
    }


def test_postgres_connection(*, host: str, port: int, name: str, user: str, password: str) -> None:
    try:
        import psycopg2
    except ImportError as exc:  # pragma: no cover
        raise TenantStorageError('เซิร์ฟเวอร์ยังไม่มี psycopg2 สำหรับทดสอบ PostgreSQL') from exc

    try:
        conn = psycopg2.connect(
            host=host,
            port=int(port or 5432),
            dbname=name,
            user=user,
            password=password,
            connect_timeout=8,
        )
    except Exception as exc:
        raise TenantStorageError(f'เชื่อมต่อ PostgreSQL ไม่สำเร็จ: {exc}') from exc
    try:
        with conn.cursor() as cur:
            cur.execute('SELECT 1')
            cur.fetchone()
    finally:
        conn.close()


def provision_sqlite_storage(slug: str, path: str | None = None) -> str:
    """Create the SQLite file (and parent dir) for a tenant; return absolute path string."""
    target = Path(path) if path else default_sqlite_path(slug)
    if not target.is_absolute():
        target = Path(settings.BASE_DIR) / target
    target.parent.mkdir(parents=True, exist_ok=True)
    if not target.exists():
        # empty sqlite file — Django migrate can be run later against this alias
        import sqlite3

        sqlite3.connect(str(target)).close()
    return str(target.resolve())


def apply_storage_from_post(tenant, post, *, require_postgres_secret=True) -> list[str]:
    """Apply storage fields from a POST dict onto a Tenant instance (unsaved ok).

    Returns list of human-readable notes for success messages.
    Raises TenantStorageError on validation / connection errors.
    """
    backend = normalize_backend(post.get('db_backend') or BACKEND_SQLITE)
    notes: list[str] = []
    tenant.db_backend = backend
    tenant.db_status = 'pending'
    tenant.db_last_error = ''

    if backend == BACKEND_SQLITE:
        path = provision_sqlite_storage(tenant.slug, (post.get('db_sqlite_path') or '').strip() or None)
        tenant.db_sqlite_path = path
        tenant.db_url = ''
        tenant.db_user = ''
        tenant.db_password = ''
        tenant.db_name = Path(path).name
        tenant.db_host = ''
        tenant.db_port = None
        tenant.db_status = 'ready'
        notes.append(f'SQLite3: {path}')
        return notes

    url = (post.get('db_url') or '').strip()
    user = (post.get('db_user') or '').strip()
    password = (post.get('db_password') or '').strip()
    parsed = parse_postgres_url(url)
    if not user:
        user = parsed.get('user') or ''
    if not password:
        password = parsed.get('password') or ''
    if require_postgres_secret and not user:
        raise TenantStorageError('กรุณาระบุ PostgreSQL username')
    if require_postgres_secret and not password:
        raise TenantStorageError('กรุณาระบุ PostgreSQL password')

    test_postgres_connection(
        host=parsed['host'],
        port=parsed['port'],
        name=parsed['name'],
        user=user,
        password=password,
    )
    tenant.db_url = url
    tenant.db_user = user
    tenant.db_password = password
    tenant.db_host = parsed['host']
    tenant.db_port = parsed['port']
    tenant.db_name = parsed['name']
    tenant.db_sqlite_path = ''
    tenant.db_status = 'ready'
    notes.append(f"PostgreSQL: {parsed['host']}:{parsed['port']}/{parsed['name']} (user={user})")
    return notes


def storage_summary(tenant) -> str:
    backend = getattr(tenant, 'db_backend', '') or BACKEND_SQLITE
    if backend == BACKEND_POSTGRES:
        host = tenant.db_host or tenant.db_url or '—'
        name = tenant.db_name or ''
        return f'PostgreSQL · {host}' + (f'/{name}' if name else '')
    path = getattr(tenant, 'db_sqlite_path', '') or ''
    return f'SQLite3 · {Path(path).name if path else "default"}'
