#!/usr/bin/env python3
"""
Bump Biz-Flow revision: VERSION + CHANGELOG.md + optional AppVersion DB row + git tag.

Examples:
  python scripts/bump_revision.py v2026.10.17 --notes "Fix WHT export"
  python scripts/bump_revision.py v2026.10.17 --notes "Fix WHT export" --tag --push
  python scripts/bump_revision.py v2026.10.17 --dry-run
"""
from __future__ import annotations

import argparse
import subprocess
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def run(cmd: list[str], *, check: bool = True) -> subprocess.CompletedProcess:
    print('>', ' '.join(cmd))
    return subprocess.run(cmd, cwd=ROOT, check=check, text=True, capture_output=False)


def main() -> int:
    parser = argparse.ArgumentParser(description='Bump Biz-Flow revision number for GitHub')
    parser.add_argument('version', help='Revision tag, e.g. v2026.10.17 or v1.4.0')
    parser.add_argument('--notes', default='', help='Short release notes (one line or \\n separated)')
    parser.add_argument('--date', default='', help='YYYY-MM-DD (default today)')
    parser.add_argument('--tag', action='store_true', help='Create annotated git tag')
    parser.add_argument('--push', action='store_true', help='git push origin main --tags')
    parser.add_argument('--no-commit', action='store_true', help='Update files only, do not git commit')
    parser.add_argument('--dry-run', action='store_true')
    args = parser.parse_args()

    version = args.version.strip()
    if not version.startswith('v'):
        version = 'v' + version

    release_date = date.fromisoformat(args.date) if args.date else date.today()
    notes = args.notes.replace('\\n', '\n').strip()

    sys.path.insert(0, str(ROOT))
    # File-only helpers without Django
    version_file = ROOT / 'VERSION'
    changelog_file = ROOT / 'CHANGELOG.md'

    if args.dry_run:
        print(f'[dry-run] would set VERSION={version} date={release_date}')
        print(f'[dry-run] notes={notes or "(none)"}')
        print(f'[dry-run] tag={args.tag} push={args.push}')
        return 0

    version_file.write_text(version + '\n', encoding='utf-8')

    # Prepend changelog via shared module (Django-free subset duplicated lightly)
    entry_notes = ''
    if notes:
        entry_notes = '### Notes\n' + '\n'.join(
            f'- {line}' if line.strip() and not line.strip().startswith('-') else line
            for line in notes.splitlines()
        ) + '\n\n'
    entry = (
        f'## [{version}] — {release_date.isoformat()}\n\n'
        f'{entry_notes}'
        f'### Git\n'
        f'- Tag: `{version}`\n\n'
        f'---\n\n'
    )
    existing = changelog_file.read_text(encoding='utf-8') if changelog_file.exists() else '# Biz-Flow Changelog\n\n---\n\n'
    if f'## [{version}]' not in existing:
        insert_at = existing.find('\n---\n')
        if insert_at >= 0:
            insert_at += len('\n---\n')
            new_text = existing[:insert_at] + '\n' + entry + existing[insert_at:].lstrip('\n')
        else:
            new_text = existing.rstrip() + '\n\n' + entry
        changelog_file.write_text(new_text, encoding='utf-8')
        print(f'Updated {changelog_file.name}')
    else:
        print(f'CHANGELOG already has {version} — skipped prepend')

    print(f'Updated VERSION -> {version}')

    if not args.no_commit:
        run(['git', 'add', 'VERSION', 'CHANGELOG.md'])
        # Also stage release_log / app_version if present in working tree
        msg = f'Release {version}' + (f': {notes.splitlines()[0]}' if notes else '')
        run(['git', 'commit', '-m', msg], check=False)

    if args.tag:
        tag_msg = f'{version}' + (f' — {notes.splitlines()[0]}' if notes else '')
        run(['git', 'tag', '-a', version, '-m', tag_msg], check=False)

    if args.push:
        run(['git', 'push', 'origin', 'main'])
        run(['git', 'push', 'origin', '--tags'])

    print('\nDone. On GitHub: Releases / Tags will show', version)
    print('In app: Documents → App Version (superuser) reads CHANGELOG.md')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
