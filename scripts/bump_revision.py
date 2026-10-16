#!/usr/bin/env python3
"""
Bump Biz-Flow revision using ISO 29110-style x.y.z (not date suffixes).

  x = MAJOR  — breaking / new baseline
  y = MINOR  — backward-compatible features
  z = PATCH  — fixes / small corrections

Examples:
  python scripts/bump_revision.py 1.5.1 --notes "Fix WHT export" --tag --push
  python scripts/bump_revision.py 1.6.0 --notes "New feature" --tag --push --all-tracked
  python scripts/bump_revision.py 1.5.1 --dry-run
"""
from __future__ import annotations

import argparse
import re
import subprocess
import sys
from datetime import date
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
VERSION_RE = re.compile(r'^v?(?P<x>0|[1-9]\d*)\.(?P<y>0|[1-9]\d*)\.(?P<z>0|[1-9]\d*)$')


def run(cmd: list[str], *, check: bool = True) -> subprocess.CompletedProcess:
    print('>', ' '.join(cmd))
    return subprocess.run(cmd, cwd=ROOT, check=check, text=True, capture_output=False)


def normalize_version(raw: str) -> str:
    m = VERSION_RE.match((raw or '').strip())
    if not m:
        raise SystemExit(
            'Version must be x.y.z (ISO 29110 / SemVer style), e.g. 1.5.1 — not a date suffix'
        )
    return f"{int(m.group('x'))}.{int(m.group('y'))}.{int(m.group('z'))}"


def git_head_short() -> str:
    try:
        out = subprocess.check_output(
            ['git', 'rev-parse', '--short', 'HEAD'],
            cwd=ROOT,
            text=True,
        ).strip()
        return out
    except Exception:
        return ''


def main() -> int:
    parser = argparse.ArgumentParser(
        description='Bump Biz-Flow x.y.z revision for GitHub (ISO 29110 aligned)'
    )
    parser.add_argument('version', help='Revision x.y.z, e.g. 1.5.1 or 1.6.0')
    parser.add_argument('--notes', default='', help='Short release notes (one line or \\n separated)')
    parser.add_argument(
        '--date',
        default='',
        help='Release date YYYY-MM-DD (metadata only; not part of version)',
    )
    parser.add_argument('--tag', action='store_true', help='Create annotated git tag x.y.z')
    parser.add_argument('--push', action='store_true', help='git push origin main --tags')
    parser.add_argument('--no-commit', action='store_true', help='Update files only, do not git commit')
    parser.add_argument(
        '--all-tracked',
        action='store_true',
        help='Also stage all modified/deleted tracked files (git add -u) before commit',
    )
    parser.add_argument('--dry-run', action='store_true')
    args = parser.parse_args()

    version = normalize_version(args.version)
    release_date = date.fromisoformat(args.date) if args.date else date.today()
    notes = args.notes.replace('\\n', '\n').strip()

    version_file = ROOT / 'VERSION'
    changelog_file = ROOT / 'CHANGELOG.md'

    if args.dry_run:
        print(f'[dry-run] VERSION={version} release_date={release_date}')
        print(f'[dry-run] notes={notes or "(none)"}')
        print(f'[dry-run] tag={args.tag} push={args.push} all_tracked={args.all_tracked}')
        return 0

    # Refuse if tag already exists locally
    tag_check = subprocess.run(
        ['git', 'rev-parse', '-q', '--verify', f'refs/tags/{version}'],
        cwd=ROOT,
        capture_output=True,
    )
    if tag_check.returncode == 0 and args.tag:
        raise SystemExit(f'Tag {version} already exists locally. Choose a new x.y.z or delete the tag first.')

    version_file.write_text(version + '\n', encoding='utf-8')

    entry_notes = ''
    if notes:
        entry_notes = '### Notes\n' + '\n'.join(
            f'- {line}' if line.strip() and not line.strip().startswith('-') else line
            for line in notes.splitlines()
        ) + '\n\n'
    commit_short = git_head_short()
    entry = (
        f'## [{version}] — {release_date.isoformat()}\n\n'
        f'{entry_notes}'
        f'### Git\n'
        f'- Tag: `{version}`\n'
    )
    if commit_short:
        entry += f'- Base commit (before release commit): `{commit_short}`\n'
    entry += '\n---\n\n'

    existing = (
        changelog_file.read_text(encoding='utf-8')
        if changelog_file.exists()
        else (
            '# Biz-Flow Changelog\n\n'
            '## Version strategy (ISO/IEC 29110 aligned)\n\n'
            'เลขเวอร์ชันใช้รูปแบบ **`x.y.z`**\n\n---\n\n'
        )
    )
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
        if args.all_tracked:
            run(['git', 'add', '-u'])
        run(['git', 'add', 'VERSION', 'CHANGELOG.md'])
        # Include release tooling if modified
        for extra in (
            'scripts/bump_revision.py',
            'scripts/update_github.bat',
            'update-github.bat',
            'accounting/release_log.py',
            'templates/accounting/app_version.html',
        ):
            if (ROOT / extra).exists():
                run(['git', 'add', '--', extra], check=False)
        msg = f'Release {version}' + (f': {notes.splitlines()[0]}' if notes else '')
        result = run(['git', 'commit', '-m', msg], check=False)
        if result.returncode != 0:
            print('Note: nothing new to commit (working tree may already be clean for staged files).')

    if args.tag:
        tag_msg = f'{version}' + (f' — {notes.splitlines()[0]}' if notes else '')
        run(['git', 'tag', '-a', version, '-m', tag_msg], check=False)

    if args.push:
        run(['git', 'push', 'origin', 'HEAD:main'])
        run(['git', 'push', 'origin', '--tags'])

    print(f'\nDone. GitHub updated with version {version}')
    print(f'  Tag: https://github.com/drpasidth/biz-flow.org/releases/tag/{version}')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
