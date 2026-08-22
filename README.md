# Accounting Django (Biz-Flow POS)

Multi-tenant Django accounting / POS app.

## Setup (local)

1. Copy `.env.example` → `.env` and fill in values (never commit `.env`).
2. Install deps and migrate:

```bash
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
python manage.py migrate
python manage.py runserver
```

## Security notes

- Secrets live in `.env` (`DJANGO_SECRET_KEY`, `DB_*`, `DEPLOY_PASSWORD`).
- Tenant routes require login + membership (except public `/online/` storefront).
- Media under `/media/journals/...` etc. requires auth; storefront assets stay public.
- Superuser 2FA: open `/security/2fa/` after login (Authenticator app).
- Optional: set `DJANGO_ADMIN_URL=bf-admin/` and `REQUIRE_SUPERUSER_2FA=true` in `.env`.
- Clear leftover plaintext password copies:

```bash
python manage.py clear_plaintext_passwords --dry-run
python manage.py clear_plaintext_passwords
```

## Deploy scripts

SSH deploy helpers under `scripts/` read `DEPLOY_PASSWORD` from `.env`.
Do not hardcode server passwords in Python files.
