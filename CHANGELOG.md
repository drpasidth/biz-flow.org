# Biz-Flow Changelog

เลข revision ใช้รูปแบบ `vYYYY.MM.DD` หรือ `vMAJOR.MINOR.PATCH`  
บน GitHub ให้ติด **git tag** ชื่อเดียวกับเลขเวอร์ชันเมื่อ push อัปเดต

---

## [v2026.10.16] — 2026-10-16

### Added
- Tenant backup pack (ZIP): SQL + media + activity log + tax audit trail
- Scheduled automatic tenant backup + Backup log / evidence page
- Custom Menu (sidebar show/hide) for tenant admins
- Storefront layout builder
- Public SLA page (`/sla/`) for backup/restore responsibilities
- DPA / Terms updates for PDPA backup retention and processor role

### Git
- Commit: `a8374e5`
- Tag: `v2026.10.16`

---

## How to bump revision on GitHub

1. Update `VERSION` and add a section at the top of this file.
2. Commit and push to `main`.
3. Create and push a tag matching the version:

```bash
git tag -a v2026.10.16 -m "v2026.10.16 — release notes summary"
git push origin main --tags
```

Or use: `python scripts/bump_revision.py v2026.10.17 --notes "Short summary"`
