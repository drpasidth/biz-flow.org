# Biz-Flow Changelog

## Version strategy (ISO/IEC 29110 aligned)

เลขเวอร์ชันใช้รูปแบบ **`x.y.z`** (ไม่ใช้วันที่เป็น suffix) ตามความคืบหน้าของการพัฒนาซอฟต์แวร์
และแนวทางระบุเวอร์ชัน/คอนฟิกูเรชันใน ISO/IEC 29110:

| ส่วน | ความหมาย | เมื่อไหร่เพิ่ม |
|------|----------|----------------|
| **x** (MAJOR) | เปลี่ยนฐานสำคัญ / ไม่เข้ากันกับเวอร์ชันก่อน (breaking) | baseline ใหม่, เปลี่ยนสถาปัตยกรรมหรือสัญญา API หลัก |
| **y** (MINOR) | เพิ่มความสามารถใหม่ที่เข้ากันได้ย้อนหลัง | ฟีเจอร์ใหม่, โมดูลใหม่ |
| **z** (PATCH) | แก้ข้อผิดพลาด / ปรับปรุงเล็กน้อย | bug fix, ปรับข้อความ, hardening |

- ไฟล์ `VERSION` เก็บเลขปัจจุบัน เช่น `1.5.0`
- GitHub tag ใช้เลขเดียวกัน เช่น `1.5.0` (หรือ `v1.5.0` ถ้าต้องการ prefix `v` — ต้องสม่ำเสมอ)
- วันที่ในหัวข้อ changelog เป็นวันที่ปล่อย ไม่ใช่ส่วนของเลขเวอร์ชัน

---

## [2.0.4] — 2026-12-31

### Notes
- Add platform ops, tenant storage, superadmin views, DN issue and print forms

### Git
- Tag: `2.0.4`
- Base commit (before release commit): `93d5dae`

---

## [2.0.3] — 2026-12-31

### Notes
- Fix CSP blocking jsDelivr source maps

### Git
- Tag: `2.0.3`
- Base commit (before release commit): `20215cc`

---

## [2.0.1] — 2026-10-16

### Notes
- Minor change in Product Repository in Git Hub

### Git
- Tag: `2.0.1`
- Base commit (before release commit): `2752b72`

---

## [2.0.0] — 2026-10-16

### Notes
- Breaking change

### Git
- Tag: `2.0.0`
- Base commit (before release commit): `d1b4ffa`

---

## [1.5.0] — 2026-10-16

### Added
- Tenant backup pack (ZIP): SQL + media + activity log + tax audit trail
- Scheduled automatic tenant backup + Backup log / evidence page
- Custom Menu (sidebar show/hide) for tenant admins
- Storefront layout builder
- Public SLA page (`/sla/`) for backup/restore responsibilities
- DPA / Terms updates for PDPA backup retention and processor role
- Superuser release log panel (reads `CHANGELOG.md` / `VERSION`)

### Notes
- Replaces interim date-style tag `v2026.10.16` with ISO 29110-style `x.y.z`

### Git
- Tag: `1.5.0`

---

## How to bump revision on GitHub

1. Decide bump type: patch → `1.5.1`, minor → `1.6.0`, major → `2.0.0`
2. Update `VERSION` and add a `## [x.y.z]` section at the top of this file
3. Commit, tag, and push:

```bash
python scripts/bump_revision.py 1.5.1 --notes "Fix …" --tag --push
```

หรือ:

```bash
git tag -a 1.5.1 -m "1.5.1 — patch summary"
git push origin main --tags
```
