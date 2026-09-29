# Biz-Flow.org — Configuration

เอกสารสรุป**configuration การผลิต**ของเว็บแอป [https://biz-flow.org](https://biz-flow.org)  
(อัปเดตจากเซิร์ฟเวอร์จริง + โค้ดใน repo · **ไม่รวมค่า secret**)

| รายการ | ค่า |
|--------|-----|
| โดเมนหลัก | `https://biz-flow.org` |
| โดเมนรอง | `https://www.biz-flow.org` |
| โปรเจกต์ | Biz-Flow Accounting / Ecommerce (Django) |
| โค้ดบนเซิร์ฟเวอร์ | `/var/www/accounting_ecommerce` |
| Repo ท้องถิ่น (deploy) | `E:\biz-flow` |

---

## 1. สถาปัตยกรรมภาพรวม

```text
Browser
   │  HTTPS (HTTP/2 · TLS ที่ edge)
   ▼
Cloudflare  ─────────────────────────────────────
   │  proxy → origin (server header: cloudflare)
   ▼
Origin VPS  178.128.92.242  (DigitalOcean · Singapore)
   Ubuntu 20.04 LTS
   hostname: django32lts324onubuntu2004-s-1vcpu-1gb-amd-sgp1-01
   │
   ▼
Gunicorn  bind 0.0.0.0:3014
   workers=3 · timeout=180s
   WSGI: config.wsgi:application
   │
   ▼
Django (accounting app)  +  PostgreSQL (accounting2_db)
```

**หมายเหตุ reverse proxy บน origin:** บน VPS นี้ **ไม่มี nginx vhost สำหรับ `biz-flow.org`**  
(nginx ฟังพอร์ต 80 แต่มีแค่ `qdrant-reader`) — การเข้าถึงสาธารณะผ่าน **Cloudflare → Gunicorn `:3014`**

---

## 2. เซิร์ฟวิสแอป (systemd + Gunicorn)

**Unit:** `/etc/systemd/system/gunicorn-accounting_ecommerce.service`  
**ชื่อ service:** `gunicorn-accounting_ecommerce.service`  
**สถานะ:** `enabled` + `active`

```ini
[Unit]
Description=Accounting Ecommerce (E-Shop)
After=network.target

[Service]
Type=simple
User=www-data
Group=www-data
WorkingDirectory=/var/www/accounting_ecommerce/
Environment="PATH=/var/www/accounting_ecommerce/venv/bin:..."
Environment="DJANGO_DEBUG=False"
ExecStart=/var/www/accounting_ecommerce/venv/bin/python3 -m gunicorn \
  --workers 3 \
  --bind 0.0.0.0:3014 \
  --timeout 180 \
  --access-logfile /var/www/accounting_ecommerce/logs/gunicorn-access.log \
  --error-logfile /var/www/accounting_ecommerce/logs/gunicorn-error.log \
  config.wsgi:application
Restart=always
RestartSec=10

[Install]
WantedBy=multi-user.target
```

### Drop-in ความปลอดภัย

ไฟล์: `/etc/systemd/system/gunicorn-accounting_ecommerce.service.d/security-2fa.conf`

| ตัวแปร | ความหมาย |
|--------|----------|
| `REQUIRE_SUPERUSER_2FA=true` | บังคับ 2FA สำหรับ Superuser |
| `DJANGO_DEBUG=false` | โหมด production (ทับซ้ำ) |
| `SECRETS_FERNET_KEY` | คีย์เข้ารหัสความลับใน DB (ค่าอยู่บนเซิร์ฟเวอร์เท่านั้น) |
| `SECURITY_INCIDENT_POLL_TOKEN` | โทเคน poll เหตุการณ์ความปลอดภัย (ค่าอยู่บนเซิร์ฟเวอร์เท่านั้น) |

คำสั่งที่ใช้บ่อย:

```bash
systemctl status gunicorn-accounting_ecommerce
systemctl restart gunicorn-accounting_ecommerce
journalctl -u gunicorn-accounting_ecommerce -n 100 --no-pager
```

ตรวจพอร์ต origin:

```bash
curl -s -o /dev/null -w '%{http_code}\n' http://127.0.0.1:3014/
# มักได้ 301 เพราะ SECURE_SSL_REDIRECT=true
```

---

## 3. Django settings (production)

ไฟล์โค้ด: `config/settings.py` · โหลด `.env` จาก root โปรเจกต์ (ไม่ทับ env ที่มีอยู่แล้ว เช่น จาก systemd)

| การตั้งค่า | ค่า / พฤติกรรม production |
|------------|---------------------------|
| `WSGI` | `config.wsgi.application` |
| `ROOT_URLCONF` | `config.urls` |
| `LANGUAGE_CODE` | `th` |
| `TIME_ZONE` | `Asia/Bangkok` |
| `USE_TZ` | `True` |
| `SITE_URL` | `https://biz-flow.org` |
| `ALLOWED_HOSTS` | `localhost`, `127.0.0.1`, `biz-flow.org`, `www.biz-flow.org`, `178.128.92.242` |
| `CSRF_TRUSTED_ORIGINS` | `https://biz-flow.org`, `https://www.biz-flow.org` |
| `SECURE_PROXY_SSL_HEADER` | `HTTP_X_FORWARDED_PROTO` = `https` |
| `USE_X_FORWARDED_HOST` | `True` |
| `SECURE_SSL_REDIRECT` | `true` (ค่าเริ่มต้นเมื่อไม่ DEBUG) |
| `SECURE_HSTS_SECONDS` | `31536000` + includeSubDomains + preload |
| `SESSION_COOKIE_SECURE` / `CSRF_COOKIE_SECURE` | `True` เมื่อไม่ DEBUG |
| `X_FRAME_OPTIONS` | `DENY` |
| Idle session | `SESSION_IDLE_SECONDS` = 15 นาที |
| Static | WhiteNoise · `STATIC_ROOT=/var/www/accounting_ecommerce/staticfiles` |
| Media | `MEDIA_ROOT=/var/www/accounting_ecommerce/media` · `MEDIA_URL=/media/` |
| Admin path | `DJANGO_ADMIN_URL` (ค่าเริ่มต้น `admin/` — แนะนำตั้งชื่ออื่นบน production) |

Middleware สำคัญ: Security · WhiteNoise · Tenant · IdleSession · Elevated 2FA · UI Language · Feature Permission · Package Lock · Security Headers

### คำเตือนเรื่อง `DJANGO_DEBUG` ใน `.env`

บนเซิร์ฟเวอร์ไฟล์ `/var/www/accounting_ecommerce/.env` มี `DJANGO_DEBUG=True`  
แต่ **process ของ Gunicorn ได้ `DJANGO_DEBUG=False` จาก systemd** ก่อนโหลดแอป (loader ไม่ทับ env ที่มีอยู่แล้ว)  
ดังนั้น runtime จริงของเว็บ = **DEBUG off** · แต่การรัน `manage.py` จาก SSH โดยไม่มี env จาก systemd อาจได้ DEBUG on จาก `.env` — ควรแก้ `.env` เป็น `False` เพื่อไม่สับสน

---

## 4. ตัวแปรสภาพแวดล้อม (`.env`)

ไฟล์บนเซิร์ฟเวอร์: `/var/www/accounting_ecommerce/.env` (สิทธิ์จำกัด · เจ้าของ `www-data`)  
ตัวอย่างโครง (อ้างอิง `.env.example` + ค่าที่ตรวจได้บน production โดยไม่โชว์ secret):

```env
DJANGO_SECRET_KEY=<secret>
DJANGO_DEBUG=False                    # แนะนำให้ตรงกับ systemd
DJANGO_ALLOWED_HOSTS=localhost,127.0.0.1,biz-flow.org,www.biz-flow.org,178.128.92.242

DB_ENGINE=django.db.backends.postgresql
DB_NAME=accounting2_db
DB_USER=root
DB_PASSWORD=<secret>
DB_HOST=178.128.92.242
DB_PORT=5432

SITE_URL=https://biz-flow.org
CSRF_TRUSTED_ORIGINS=https://biz-flow.org,https://www.biz-flow.org
```

ตัวแปรเพิ่มที่รองรับในโค้ด (ตั้งใน `.env` หรือ systemd ตามต้องการ):

| ตัวแปร | ใช้ทำอะไร |
|--------|-----------|
| `SECRETS_FERNET_KEY` | เข้ารหัส PKCS#12 / ความลับ (มีใน drop-in แล้ว) |
| `REQUIRE_SUPERUSER_2FA` | บังคับ 2FA |
| `DJANGO_ADMIN_URL` | เปลี่ยน path Django admin |
| `GOOGLE_CLIENT_ID` / `GOOGLE_REDIRECT_URI` | Google Sign-In |
| `MOBILE_BASE_URL` | base URL สำหรับ QR แนบมือถือ (LAN) |
| `N8N_INVOICE_OCR_WEBHOOK_URL` | AI-OCR |
| `N8N_AI_CHAT_WEBHOOK_URL` | AI Chat |
| `N8N_AI_CHAT_COA_INGEST_WEBHOOK_URL` | ingest ผังบัญชีเข้า RAG |
| `N8N_*_TIMEOUT` | timeout webhook (ค่าเริ่ม 120s) |
| `EMAIL_HOST` / `EMAIL_*` | SMTP fallback ของแพลตฟอร์ม |
| `PACKAGE_SIGNUP_NOTIFY_EMAIL` | แจ้งเตือนสมัครแพ็กเกจ |
| `SECURE_SSL_REDIRECT` / `SECURE_HSTS_SECONDS` | ปรับ HTTPS/HSTS |
| `DEPLOY_PASSWORD` | ใช้เฉพาะเครื่อง dev สำหรับสคริปต์ deploy (ไม่ใส่บนแอป) |

---

## 5. ฐานข้อมูล

| รายการ | ค่า |
|--------|-----|
| Engine | PostgreSQL (`django.db.backends.postgresql`) |
| Database | `accounting2_db` |
| Host | `178.128.92.242` |
| Port | `5432` |
| User | `root` (ตาม `.env`) |

โมเดล multi-tenant แยกข้อมูลด้วย `Tenant` / FK ในฐานข้อมูลเดียวกัน

---

## 6. Cloudflare / HTTPS / Headers

จากการเรียก `https://biz-flow.org/login/`:

| Header / พฤติกรรม | ค่าที่สังเกตได้ |
|-------------------|-----------------|
| Edge | Cloudflare (`server: cloudflare`, HTTP/2) |
| HSTS | `max-age=31536000; includeSubDomains; preload` |
| CSP | `default-src 'self'` + CDN jsDelivr / Google accounts / fonts |
| COOP | `same-origin` |
| Permissions-Policy | camera=(), microphone=(self) |
| X-Frame-Options | `DENY` |
| Cookies | `csrftoken` · `Secure` · `SameSite=Lax` |

Google OAuth (ใน settings):

- JS origin: `https://biz-flow.org`
- Redirect: `https://biz-flow.org/register/google/callback/`

---

## 7. พาธและไฟล์สำคัญบนเซิร์ฟเวอร์

```text
/var/www/accounting_ecommerce/
├── .env                          # secrets (อย่า commit)
├── manage.py
├── config/                       # settings, wsgi, asgi
├── accounting/                   # Django app
├── templates/
├── static/ → collect → staticfiles/
├── media/                        # อัปโหลดผู้ใช้ / โลโก้ / แนบไฟล์
├── assets/                       # ฟอนต์ · VAT form · ฯลฯ
├── logs/
│   ├── gunicorn-access.log
│   └── gunicorn-error.log
├── venv/
├── manual_accounting.html
└── requirements.txt
```

เจ้าของไฟล์หลัก: `www-data:www-data`

---

## 8. Deploy จากเครื่องพัฒนา

สคริปต์ภายใต้ `scripts/deploy_*.py` ใช้พารามิเตอร์มาตรฐาน:

| พารามิเตอร์ | ค่า |
|-------------|-----|
| SSH Host | `178.128.92.242` |
| User | `root` |
| Remote path | `/var/www/accounting_ecommerce` |
| Service | `gunicorn-accounting_ecommerce.service` |
| Health check | `http://127.0.0.1:3014/` |
| Password | จาก `.env` ท้องถิ่น → `DEPLOY_PASSWORD` (`scripts/_ssh_env.py`) |

ขั้นตอนทั่วไปหลังอัปโค้ด:

1. SCP ไฟล์ที่เปลี่ยน  
2. `chown www-data:www-data …`  
3. `pip install` / `migrate` ถ้าจำเป็น  
4. `systemctl restart gunicorn-accounting_ecommerce`  
5. ตรวจ HTTP บน `:3014`

---

## 9. Local development (เปรียบเทียบ)

ดู `.env.example`:

```env
DJANGO_DEBUG=True
DJANGO_ALLOWED_HOSTS=localhost,127.0.0.1
SITE_URL=http://127.0.0.1:8000
DB_NAME=accounting2_db
DB_HOST=127.0.0.1
```

รัน:

```bash
venv\Scripts\activate
pip install -r requirements.txt
python manage.py migrate
python manage.py runserver
```

---

## 10. Checklist ความปลอดภัย / ปฏิบัติการ

- [ ] Secrets อยู่แค่ `.env` + systemd drop-in — ไม่ commit  
- [ ] `DJANGO_DEBUG=False` ทั้งใน systemd และ `.env` production  
- [ ] Cloudflare / origin firewall จำกัดพอร์ตที่ไม่จำเป็น  
- [ ] สำรอง `accounting2_db` และ `media/` เป็นระยะ  
- [ ] หมุน `DJANGO_SECRET_KEY` / `SECRETS_FERNET_KEY` อย่างระมัดระวัง (กระทบการถอดรหัส)  
- [ ] ตรวจ log: `logs/gunicorn-error.log`  
- [ ] หลัง deploy: เปิด `https://biz-flow.org/login/` ได้ และ CSRF POST ทำงาน  

---

## 11. สรุปพอร์ตที่เกี่ยวข้องบน VPS

| พอร์ต | บริการ |
|------|--------|
| **3014** | **Biz-Flow Gunicorn (production app)** |
| 80 | nginx (โฮสต์อื่น เช่น qdrant-reader — ไม่ใช่ vhost biz-flow) |
| 5432 | PostgreSQL |
| อื่น ๆ (3005, 8019, …) | แอปอื่นบนเครื่องเดียวกัน — **อย่าสับสนกับ Biz-Flow** |

---

*เอกสารนี้เป็นคู่มือปฏิบัติการ — ค่า secret จริงเก็บบนเซิร์ฟเวอร์และ `.env` เท่านั้น*
