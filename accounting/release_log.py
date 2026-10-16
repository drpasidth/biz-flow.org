"""Read/write VERSION + CHANGELOG.md for superuser App Version panel."""
from __future__ import annotations

import re
from datetime import date
from pathlib import Path

from django.conf import settings

# ISO 29110-style product version: x.y.z (optional leading v)
VERSION_RE = re.compile(r'^v?(?P<major>0|[1-9]\d*)\.(?P<minor>0|[1-9]\d*)\.(?P<patch>0|[1-9]\d*)$')


def normalize_version(version: str) -> str:
    """Return canonical x.y.z (no 'v' prefix). Raises ValueError if invalid."""
    raw = (version or '').strip()
    m = VERSION_RE.match(raw)
    if not m:
        raise ValueError(
            'เลขเวอร์ชันต้องเป็น x.y.z ตาม ISO 29110 (เช่น 1.5.0) — ไม่ใช้รูปแบบวันที่'
        )
    return f"{int(m.group('major'))}.{int(m.group('minor'))}.{int(m.group('patch'))}"


def version_path() -> Path:
    return Path(settings.BASE_DIR) / 'VERSION'


def changelog_path() -> Path:
    return Path(settings.BASE_DIR) / 'CHANGELOG.md'


def read_version_file() -> str:
    path = version_path()
    if not path.is_file():
        return ''
    try:
        return path.read_text(encoding='utf-8').strip()
    except OSError:
        return ''


def read_changelog_file() -> str:
    path = changelog_path()
    if not path.is_file():
        return ''
    try:
        return path.read_text(encoding='utf-8')
    except OSError:
        return ''


def write_version_file(version: str) -> None:
    version_path().write_text(normalize_version(version) + '\n', encoding='utf-8')


def prepend_changelog_entry(
    *,
    version: str,
    release_date: date | None = None,
    notes: str = '',
    git_commit: str = '',
    git_tag: str = '',
) -> str:
    """
    Insert a new ## [x.y.z] section after the first strategy/header block.
    Returns the full new changelog text.
    """
    version = normalize_version(version)
    release_date = release_date or date.today()
    date_str = release_date.isoformat()
    notes = (notes or '').strip()
    body_lines = []
    if notes:
        body_lines.append('### Notes')
        for line in notes.splitlines():
            body_lines.append(f'- {line}' if line.strip() and not line.strip().startswith('-') else line)
        body_lines.append('')
    if git_commit or git_tag:
        body_lines.append('### Git')
        if git_commit:
            body_lines.append(f'- Commit: `{git_commit}`')
        if git_tag:
            body_lines.append(f'- Tag: `{git_tag or version}`')
        body_lines.append('')

    entry = (
        f'## [{version}] — {date_str}\n\n'
        + ('\n'.join(body_lines) + '\n' if body_lines else '')
        + '---\n\n'
    )

    existing = read_changelog_file()
    if not existing.strip():
        existing = (
            '# Biz-Flow Changelog\n\n'
            '## Version strategy (ISO/IEC 29110 aligned)\n\n'
            'เลขเวอร์ชันใช้รูปแบบ **`x.y.z`** ตามความคืบหน้าของการพัฒนา\n\n---\n\n'
        )

    marker = f'## [{version}]'
    if marker in existing:
        return existing

    insert_at = existing.find('\n---\n')
    if insert_at >= 0:
        insert_at += len('\n---\n')
        new_text = existing[:insert_at] + '\n' + entry + existing[insert_at:].lstrip('\n')
    else:
        new_text = existing.rstrip() + '\n\n' + entry

    changelog_path().write_text(new_text, encoding='utf-8')
    return new_text


def save_changelog_file(content: str) -> None:
    changelog_path().write_text(content.replace('\r\n', '\n'), encoding='utf-8')
