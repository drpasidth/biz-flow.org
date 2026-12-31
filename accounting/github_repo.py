"""GitHub code repository helpers for the superuser panel: status, recent commits, push."""

from __future__ import annotations

import os
import re
import subprocess
from dataclasses import dataclass
from pathlib import Path

from django.conf import settings
from django.utils import timezone

DEFAULT_GITHUB_REPO_URL = 'https://github.com/DrPasidth/biz-flow.org.git'


@dataclass
class GitHubPushResult:
    ok: bool
    status: str
    summary: str
    detail: str = ''
    repo_url: str = ''
    branch: str = ''
    commit_sha: str = ''
    commit_message: str = ''
    files_changed: int = 0


def _repo_root() -> Path:
    configured = getattr(settings, 'GITHUB_REPO_PATH', None) or settings.BASE_DIR
    return Path(configured).resolve()


def _token() -> str:
    return (getattr(settings, 'GITHUB_TOKEN', None) or os.environ.get('GITHUB_TOKEN', '') or '').strip()


def _run_git(args, *, cwd: Path, env=None, timeout=180):
    try:
        completed = subprocess.run(
            ['git', *args],
            cwd=str(cwd),
            capture_output=True,
            text=True,
            encoding='utf-8',
            errors='replace',
            env=env,
            timeout=timeout,
            check=False,
        )
    except FileNotFoundError:
        return 127, '', 'git ไม่ได้ติดตั้งบนเซิร์ฟเวอร์', 'git ไม่ได้ติดตั้งบนเซิร์ฟเวอร์'
    except subprocess.TimeoutExpired:
        return 124, '', 'git timeout', 'git timeout'
    stdout = (completed.stdout or '').strip()
    stderr = (completed.stderr or '').strip()
    combined = '\n'.join(part for part in (stdout, stderr) if part)
    return completed.returncode, stdout, stderr, combined


def sanitize_output(text: str, token: str = '') -> str:
    """Remove access tokens / URL credentials from any text shown or stored."""
    cleaned = text or ''
    if token:
        cleaned = cleaned.replace(token, '***')
    cleaned = re.sub(r'https://[^:@/\s]+:[^@\s]+@', 'https://***:***@', cleaned)
    cleaned = re.sub(r'https://[^:@/\s]+@', 'https://***@', cleaned)
    cleaned = re.sub(r'x-access-token:[^@\s]+@', 'x-access-token:***@', cleaned)
    return cleaned.strip()


def get_repo_url() -> str:
    configured = (getattr(settings, 'GITHUB_REPO_URL', '') or '').strip()
    if configured:
        return configured
    root = _repo_root()
    if (root / '.git').exists():
        code, out, _, _ = _run_git(['remote', 'get-url', 'origin'], cwd=root)
        if code == 0 and out:
            return sanitize_output(out)
    return DEFAULT_GITHUB_REPO_URL


def get_web_url(repo_url: str = '') -> str:
    """Browser URL for the repository (strip .git / credentials)."""
    url = sanitize_output(repo_url or get_repo_url())
    if url.endswith('.git'):
        url = url[:-4]
    if url.startswith('git@github.com:'):
        url = 'https://github.com/' + url[len('git@github.com:'):]
    return url


def get_repo_status() -> dict:
    root = _repo_root()
    repo_url = get_repo_url()
    status = {
        'repo_path': str(root),
        'repo_url': sanitize_output(repo_url),
        'web_url': get_web_url(repo_url),
        'branch': '',
        'head_sha': '',
        'head_subject': '',
        'version': '',
        'describe': '',
        'dirty': False,
        'ahead': 0,
        'behind': 0,
        'changed_files': [],
        'error': '',
    }
    version_file = root / 'VERSION'
    if version_file.is_file():
        try:
            status['version'] = version_file.read_text(encoding='utf-8').strip()
        except OSError:
            pass
    if not (root / '.git').exists():
        status['error'] = f'ไม่พบ Git repository ที่ {root}'
        return status

    code, branch, _, combined = _run_git(['rev-parse', '--abbrev-ref', 'HEAD'], cwd=root)
    if code != 0:
        status['error'] = sanitize_output(combined)
        return status
    status['branch'] = branch

    code, sha, _, _ = _run_git(['rev-parse', '--short', 'HEAD'], cwd=root)
    if code == 0:
        status['head_sha'] = sha
    code, subject, _, _ = _run_git(['log', '-1', '--pretty=%s'], cwd=root)
    if code == 0:
        status['head_subject'] = subject
    code, described, _, _ = _run_git(['describe', '--tags', '--always'], cwd=root)
    if code == 0:
        status['describe'] = described

    code, porcelain, _, _ = _run_git(['status', '--porcelain'], cwd=root)
    if code == 0:
        lines = [line for line in porcelain.splitlines() if line.strip()]
        status['dirty'] = bool(lines)
        status['changed_files'] = lines[:40]
        status['changed_count'] = len(lines)

    code, counts, _, _ = _run_git(['rev-list', '--left-right', '--count', '@{upstream}...HEAD'], cwd=root)
    if code == 0 and counts:
        parts = counts.split()
        if len(parts) == 2 and parts[0].isdigit() and parts[1].isdigit():
            status['behind'] = int(parts[0])
            status['ahead'] = int(parts[1])
    return status


def get_recent_commits(limit: int = 20) -> list[dict]:
    """Recent commits of the local clone (the repository history shown in the logbook)."""
    root = _repo_root()
    if not (root / '.git').exists():
        return []
    sep = '\x1f'
    code, out, _, _ = _run_git(
        ['log', f'-n{int(limit)}', f'--pretty=format:%h{sep}%an{sep}%ad{sep}%s{sep}%D', '--date=format:%Y-%m-%d %H:%M'],
        cwd=root,
    )
    if code != 0 or not out:
        return []
    rows = []
    for line in out.splitlines():
        parts = line.split(sep)
        if len(parts) < 4:
            continue
        refs = parts[4] if len(parts) > 4 else ''
        tags = [r.strip()[5:] for r in refs.split(',') if r.strip().startswith('tag: ')]
        rows.append({
            'sha': parts[0],
            'author': parts[1],
            'date': parts[2],
            'subject': sanitize_output(parts[3]),
            'tags': tags,
        })
    return rows


def _authenticated_repo_url(repo_url: str, token: str) -> str:
    if not token:
        return repo_url
    if repo_url.startswith('https://'):
        rest = repo_url[len('https://'):]
        rest = re.sub(r'^[^@/]+@', '', rest)  # drop any existing credentials
        return f'https://x-access-token:{token}@{rest}'
    return repo_url


def _git_identity() -> list[str]:
    return [
        '-c', f"user.name={getattr(settings, 'GITHUB_COMMIT_NAME', 'Biz-Flow Superuser Panel')}",
        '-c', f"user.email={getattr(settings, 'GITHUB_COMMIT_EMAIL', 'noreply@biz-flow.org')}",
    ]


def _is_rejected_non_fast_forward(output: str) -> bool:
    text = (output or '').lower()
    return '[rejected]' in text and ('fetch first' in text or 'non-fast-forward' in text or 'stale info' in text)


def _merge_remote_branch(*, root, env, auth_url: str, branch: str, identity: list[str]):
    """Fetch the GitHub branch and merge it into HEAD. Never force: aborts cleanly on conflicts."""
    ref = f'refs/remotes/origin/{branch}'
    code, _, _, combined = _run_git(['fetch', auth_url, f'+refs/heads/{branch}:{ref}'], cwd=root, env=env, timeout=300)
    if code != 0:
        return False, 'fetch จาก GitHub ไม่สำเร็จ: ' + combined
    code, _, _, combined = _run_git(
        [*identity, 'merge', '--no-edit', '-m', f'Merge GitHub {branch} into server code', ref],
        cwd=root, env=env, timeout=300,
    )
    if code != 0:
        _, conflicts, _, _ = _run_git(['diff', '--name-only', '--diff-filter=U'], cwd=root, env=env)
        _run_git(['merge', '--abort'], cwd=root, env=env)
        note = 'merge ชนกัน (conflict) — ยกเลิก merge แล้ว'
        if conflicts:
            note += '\nไฟล์ที่ชนกัน:\n' + conflicts[:1500]
        return False, note + '\n' + combined
    return True, 'merge จาก GitHub สำเร็จ'


def push_code_to_github(*, commit_message: str = '', triggered_by=None) -> GitHubPushResult:
    """Commit all local changes (respecting .gitignore) and push HEAD to the GitHub branch."""
    from .models import GitHubPushLog

    root = _repo_root()
    repo_url = get_repo_url()
    token = _token()
    target_branch = (getattr(settings, 'GITHUB_BRANCH', None) or '').strip()
    username = ''
    if triggered_by is not None:
        username = getattr(triggered_by, 'username', '') or getattr(triggered_by, 'email', '') or ''
    safe_repo_url = sanitize_output(repo_url)

    def save_log(result: GitHubPushResult) -> GitHubPushResult:
        GitHubPushLog.objects.create(
            triggered_by=triggered_by if getattr(triggered_by, 'pk', None) else None,
            username=username,
            repo_url=(result.repo_url or safe_repo_url)[:500],
            branch=result.branch,
            commit_sha=result.commit_sha,
            commit_message=(result.commit_message or '')[:500],
            status=result.status,
            summary=(result.summary or '')[:500],
            detail=sanitize_output(result.detail, token)[:20000],
            files_changed=result.files_changed,
        )
        return result

    def fail(summary, detail='', **extra):
        return save_log(GitHubPushResult(
            ok=False, status=GitHubPushLog.STATUS_FAILED, summary=summary,
            detail=sanitize_output(detail, token), repo_url=safe_repo_url, **extra,
        ))

    if not (root / '.git').exists():
        return fail('ไม่พบ Git repository', f'path={root}')
    if not token:
        return fail('ยังไม่ได้ตั้งค่า GITHUB_TOKEN', 'ตั้งค่า env GITHUB_TOKEN (Personal Access Token ที่มีสิทธิ์ repo) แล้ว restart เซิร์ฟเวอร์')

    env = os.environ.copy()
    env['GIT_TERMINAL_PROMPT'] = '0'
    env.pop('GIT_ASKPASS', None)

    code, branch, _, combined = _run_git(['rev-parse', '--abbrev-ref', 'HEAD'], cwd=root, env=env)
    if code != 0:
        return fail('อ่าน branch ปัจจุบันไม่สำเร็จ', combined)
    push_branch = target_branch or branch
    if push_branch == 'HEAD':
        return fail('Git อยู่ในสถานะ detached HEAD', 'ตั้งค่า GITHUB_BRANCH หรือ checkout branch ก่อน push')

    code, _, _, combined = _run_git(['add', '-A'], cwd=root, env=env)
    if code != 0:
        return fail('git add ล้มเหลว', combined, branch=push_branch)

    code, porcelain, _, combined = _run_git(['status', '--porcelain'], cwd=root, env=env)
    if code != 0:
        return fail('อ่านสถานะไฟล์ไม่สำเร็จ', combined, branch=push_branch)
    changed_lines = [line for line in porcelain.splitlines() if line.strip()]
    files_changed = len(changed_lines)
    detail_parts = [f'changed_files={files_changed}']
    if changed_lines:
        detail_parts.append('files:\n' + '\n'.join(changed_lines[:80]))

    final_message = (commit_message or '').strip()
    if files_changed:
        if not final_message:
            stamp = timezone.localtime().strftime('%Y-%m-%d %H:%M')
            final_message = f'Update from Superuser Panel ({stamp})'
        identity = [
            '-c', f"user.name={getattr(settings, 'GITHUB_COMMIT_NAME', 'Biz-Flow Superuser Panel')}",
            '-c', f"user.email={getattr(settings, 'GITHUB_COMMIT_EMAIL', 'noreply@biz-flow.org')}",
        ]
        code, _, _, combined = _run_git([*identity, 'commit', '-m', final_message], cwd=root, env=env)
        if code != 0:
            return fail(
                'git commit ล้มเหลว', combined + '\n' + '\n'.join(detail_parts),
                branch=push_branch, commit_message=final_message, files_changed=files_changed,
            )
        detail_parts.append('commit: ok')
    else:
        code, subject, _, _ = _run_git(['log', '-1', '--pretty=%s'], cwd=root, env=env)
        final_message = final_message or subject or '(no local changes)'
        detail_parts.append('commit: skipped (clean working tree)')

    commit_sha = ''
    code, sha, _, _ = _run_git(['rev-parse', '--short', 'HEAD'], cwd=root, env=env)
    if code == 0:
        commit_sha = sha

    code, _, _, combined = _run_git(
        ['push', _authenticated_repo_url(repo_url, token), f'HEAD:refs/heads/{push_branch}'],
        cwd=root, env=env, timeout=300,
    )
    if code != 0 and _is_rejected_non_fast_forward(combined):
        # GitHub has commits this server does not (pushed from another machine): merge them, then retry.
        detail_parts.append('push rejected: GitHub มี commit ใหม่กว่า — กำลัง merge จาก GitHub')
        merged_ok, merge_note = _merge_remote_branch(
            root=root, env=env, auth_url=_authenticated_repo_url(repo_url, token),
            branch=push_branch, identity=_git_identity(),
        )
        detail_parts.append(sanitize_output(merge_note, token))
        if not merged_ok:
            return fail(
                'git push ล้มเหลว: GitHub มีโค้ดที่เซิร์ฟเวอร์ไม่มี และ merge อัตโนมัติไม่สำเร็จ (ไม่มีอะไรถูกเขียนทับบน GitHub)',
                '\n'.join(detail_parts),
                branch=push_branch, commit_sha=commit_sha, commit_message=final_message, files_changed=files_changed,
            )
        code, sha, _, _ = _run_git(['rev-parse', '--short', 'HEAD'], cwd=root, env=env)
        if code == 0:
            commit_sha = sha
        code, _, _, combined = _run_git(
            ['push', _authenticated_repo_url(repo_url, token), f'HEAD:refs/heads/{push_branch}'],
            cwd=root, env=env, timeout=300,
        )
    detail_parts.append(sanitize_output(combined, token) or 'push completed')
    if code != 0:
        return fail(
            'git push ล้มเหลว', '\n'.join(detail_parts),
            branch=push_branch, commit_sha=commit_sha, commit_message=final_message, files_changed=files_changed,
        )

    summary = (
        f'Push สำเร็จ → {push_branch}'
        + (f' · commit {commit_sha}' if commit_sha else '')
        + (f' · {files_changed} ไฟล์' if files_changed else ' · ไม่มีไฟล์ใหม่')
    )
    return save_log(GitHubPushResult(
        ok=True,
        status=GitHubPushLog.STATUS_SUCCESS if files_changed else GitHubPushLog.STATUS_SKIPPED,
        summary=summary, detail='\n'.join(detail_parts), repo_url=safe_repo_url,
        branch=push_branch, commit_sha=commit_sha, commit_message=final_message, files_changed=files_changed,
    ))


# ---------------------------------------------------------------------------
# Code versions (Git tags)
# ---------------------------------------------------------------------------

VERSION_RE = re.compile(r'^v\d+(\.\d+){1,3}(-[0-9A-Za-z][0-9A-Za-z.\-]{0,30})?$')


@dataclass
class VersionResult:
    ok: bool
    summary: str
    version: str = ''
    detail: str = ''


def normalize_version(raw: str) -> str:
    """'1.2.0' -> 'v1.2.0'. Returns '' when the name is not a valid version."""
    value = (raw or '').strip()
    if value and not value.lower().startswith('v'):
        value = f'v{value}'
    elif value:
        value = 'v' + value[1:]
    return value if VERSION_RE.match(value) else ''


def list_versions(limit: int = 50) -> list[dict]:
    """Git tags of the local clone, newest first, flagging the one that is on HEAD."""
    root = _repo_root()
    if not (root / '.git').exists():
        return []
    sep = '\x1f'
    fmt = sep.join([
        '%(refname:short)', '%(objectname:short)', '%(*objectname:short)',
        '%(creatordate:format:%Y-%m-%d %H:%M)', '%(contents:subject)', '%(taggername)',
    ])
    code, out, _, _ = _run_git(
        ['for-each-ref', '--sort=-creatordate', f'--count={int(limit)}', f'--format={fmt}', 'refs/tags'],
        cwd=root,
    )
    if code != 0 or not out:
        return []
    code, head, _, _ = _run_git(['rev-parse', '--short', 'HEAD'], cwd=root)
    head = head if code == 0 else ''
    rows = []
    for line in out.splitlines():
        parts = line.split(sep)
        if len(parts) < 5:
            continue
        commit = parts[2] or parts[1]  # annotated tags dereference to the commit
        rows.append({
            'version': parts[0],
            'sha': commit,
            'date': parts[3],
            'notes': sanitize_output(parts[4]),
            'tagger': parts[5] if len(parts) > 5 else '',
            'is_head': bool(head and commit == head),
        })
    return rows


def suggest_next_version(versions: list[dict] | None = None) -> str:
    """Latest semantic tag with the patch number bumped (v1.2.3 -> v1.2.4); 'v1.0.0' if none."""
    best = None
    for row in versions if versions is not None else list_versions(200):
        match = re.match(r'^v(\d+)\.(\d+)(?:\.(\d+))?$', row['version'])
        if not match:
            continue
        triple = (int(match.group(1)), int(match.group(2)), int(match.group(3) or 0))
        if best is None or triple > best:
            best = triple
    if best is None:
        return 'v1.0.0'
    return f'v{best[0]}.{best[1]}.{best[2] + 1}'


def create_code_version(
    *, version: str, notes: str = '', push_code_first: bool = True, commit_message: str = '', triggered_by=None,
) -> VersionResult:
    """Tag the current code as a version (annotated Git tag) and push the tag to GitHub."""
    from .models import CodeVersion

    root = _repo_root()
    token = _token()
    repo_url = get_repo_url()
    username = ''
    if triggered_by is not None:
        username = getattr(triggered_by, 'username', '') or getattr(triggered_by, 'email', '') or ''
    notes = (notes or '').strip()[:2000]
    tag = normalize_version(version)
    state = {'sha': '', 'subject': '', 'branch': '', 'pushed': False}

    def save(ok: bool, summary: str, detail: str = '') -> VersionResult:
        CodeVersion.objects.create(
            version=(tag or (version or '').strip())[:60],
            notes=notes,
            commit_sha=state['sha'],
            commit_subject=state['subject'][:500],
            branch=state['branch'],
            status=CodeVersion.STATUS_SUCCESS if ok else CodeVersion.STATUS_FAILED,
            pushed_to_github=state['pushed'],
            summary=summary[:500],
            detail=sanitize_output(detail, token)[:20000],
            created_by=triggered_by if getattr(triggered_by, 'pk', None) else None,
            username=username,
        )
        return VersionResult(ok=ok, summary=summary, version=tag, detail=detail)

    if not tag:
        return save(False, 'ชื่อเวอร์ชันไม่ถูกต้อง — ใช้รูปแบบเช่น v1.4.0 หรือ v1.4.0-beta1')
    if not (root / '.git').exists():
        return save(False, 'ไม่พบ Git repository', f'path={root}')
    if not token:
        return save(False, 'ยังไม่ได้ตั้งค่า GITHUB_TOKEN', 'ตั้งค่า env GITHUB_TOKEN แล้ว restart เซิร์ฟเวอร์')

    env = os.environ.copy()
    env['GIT_TERMINAL_PROMPT'] = '0'
    env.pop('GIT_ASKPASS', None)
    auth_url = _authenticated_repo_url(repo_url, token)

    code, _, _, _ = _run_git(['rev-parse', '-q', '--verify', f'refs/tags/{tag}'], cwd=root, env=env)
    if code == 0:
        return save(False, f'เวอร์ชัน {tag} มีอยู่แล้วในเครื่อง — เลือกชื่อเวอร์ชันใหม่')
    code, out, _, combined = _run_git(['ls-remote', '--tags', auth_url, f'refs/tags/{tag}'], cwd=root, env=env, timeout=120)
    if code != 0:
        return save(False, 'ตรวจสอบเวอร์ชันบน GitHub ไม่สำเร็จ', combined)
    if out.strip():
        return save(False, f'เวอร์ชัน {tag} มีอยู่แล้วบน GitHub — เลือกชื่อเวอร์ชันใหม่')

    detail = []
    if push_code_first:
        pushed = push_code_to_github(
            commit_message=(commit_message or '').strip() or f'Release {tag}', triggered_by=triggered_by,
        )
        detail.append(f'push code: {pushed.summary}')
        if not pushed.ok:
            return save(False, 'Push โค้ดก่อนสร้างเวอร์ชันไม่สำเร็จ — ไม่ได้สร้างเวอร์ชัน', '\n'.join(detail) + '\n' + pushed.detail)
    else:
        code, porcelain, _, _ = _run_git(['status', '--porcelain'], cwd=root, env=env)
        if code == 0 and porcelain.strip():
            detail.append('คำเตือน: มีไฟล์ที่ยังไม่ได้ commit — เวอร์ชันนี้ชี้ไปที่ commit ล่าสุดเท่านั้น (ไม่รวมไฟล์เหล่านั้น)')

    code, branch, _, _ = _run_git(['rev-parse', '--abbrev-ref', 'HEAD'], cwd=root, env=env)
    state['branch'] = branch if code == 0 else ''
    code, sha, _, _ = _run_git(['rev-parse', '--short', 'HEAD'], cwd=root, env=env)
    state['sha'] = sha if code == 0 else ''
    code, subject, _, _ = _run_git(['log', '-1', '--pretty=%s'], cwd=root, env=env)
    state['subject'] = subject if code == 0 else ''

    identity = [
        '-c', f"user.name={getattr(settings, 'GITHUB_COMMIT_NAME', 'Biz-Flow Superuser Panel')}",
        '-c', f"user.email={getattr(settings, 'GITHUB_COMMIT_EMAIL', 'noreply@biz-flow.org')}",
    ]
    message = f'{tag}\n\n{notes}'.strip() if notes else tag
    if username:
        message += f'\n\nTagged by {username} from Superuser Panel'
    code, _, _, combined = _run_git([*identity, 'tag', '-a', tag, '-m', message], cwd=root, env=env)
    if code != 0:
        return save(False, 'สร้าง Git tag ไม่สำเร็จ', '\n'.join(detail + [combined]))
    detail.append(f'tag created: {tag} -> {state["sha"]}')

    code, _, _, combined = _run_git(['push', auth_url, f'refs/tags/{tag}'], cwd=root, env=env, timeout=300)
    if code != 0:
        _run_git(['tag', '-d', tag], cwd=root, env=env)  # allow a clean retry
        detail.append(sanitize_output(combined, token))
        return save(False, 'Push tag ขึ้น GitHub ไม่สำเร็จ (ลบ tag ในเครื่องแล้ว — ลองใหม่ได้)', '\n'.join(detail))
    state['pushed'] = True
    detail.append('push tag: ok')
    return save(True, f'สร้างเวอร์ชัน {tag} สำเร็จ · commit {state["sha"]} · ส่งขึ้น GitHub แล้ว', '\n'.join(detail))
