"""Shared SSH/deploy credentials for local scripts — never hardcode secrets.

Reads from process env first, then repo `.env` (gitignored).

Required:
  DEPLOY_PASSWORD

Optional:
  DEPLOY_SSH_HOST  (default 178.128.92.242)
  DEPLOY_SSH_USER  (default root)
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

_SCRIPTS_DIR = Path(__file__).resolve().parent
_REPO_ROOT = _SCRIPTS_DIR.parent


def _load_dotenv() -> None:
    env_path = _REPO_ROOT / '.env'
    if not env_path.is_file():
        return
    try:
        text = env_path.read_text(encoding='utf-8')
    except OSError:
        return
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith('#') or '=' not in line:
            continue
        key, _, value = line.partition('=')
        key = key.strip()
        if not key or key in os.environ:
            continue
        value = value.strip()
        if len(value) >= 2 and value[0] == value[-1] and value[0] in ('"', "'"):
            value = value[1:-1]
        os.environ[key] = value


_load_dotenv()


def ssh_host() -> str:
    return (os.environ.get('DEPLOY_SSH_HOST') or '178.128.92.242').strip()


def ssh_user() -> str:
    return (os.environ.get('DEPLOY_SSH_USER') or 'root').strip()


def ssh_password() -> str:
    pw = (os.environ.get('DEPLOY_PASSWORD') or '').strip()
    if not pw:
        print(
            'Missing DEPLOY_PASSWORD. Set it in .env or the environment before running deploy scripts.',
            file=sys.stderr,
        )
        raise SystemExit(2)
    return pw


# Back-compat aliases used by older scripts
def get_password() -> str:
    return ssh_password()


PASSWORD = property  # placeholder; scripts should call ssh_password()
