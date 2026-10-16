"""Read/write VERSION + CHANGELOG.md for superuser App Version panel."""
from __future__ import annotations

from datetime import date
from pathlib import Path

from django.conf import settings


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
    version_path().write_text(version.strip() + '\n', encoding='utf-8')


def prepend_changelog_entry(
    *,
    version: str,
    release_date: date | None = None,
    notes: str = '',
    git_commit: str = '',
    git_tag: str = '',
) -> str:
    """
    Insert a new ## [version] section after the header block.
    Returns the full new changelog text.
    """
    version = version.strip()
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
            body_lines.append(f'- Tag: `{git_tag}`')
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
            'เลข revision ใช้รูปแบบ `vYYYY.MM.DD` หรือ `vMAJOR.MINOR.PATCH`\n\n---\n\n'
        )

    # Avoid duplicate section for same version
    marker = f'## [{version}]'
    if marker in existing:
        return existing

    # Insert after first horizontal rule following the title, else after first blank line block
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
