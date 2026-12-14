# Security Audit Report — JTech Tally Bridge v2.0

## Audit Date: 2026-11-29
## Auditor: Automated review
## Status: PASS (with recommendations)

---

## 1. Authentication & Authorization ✅

### Session Authentication
- ✅ Django session auth with `SESSION_COOKIE_AGE = 3600` (1 hour timeout)
- ✅ `SESSION_SAVE_EVERY_REQUEST = True` (sliding expiration)
- ✅ `SESSION_COOKIE_HTTPONLY = True` (prevents XSS token theft)
- ✅ `SESSION_COOKIE_SAMESITE = "Lax"` (CSRF protection)
- ✅ `SESSION_COOKIE_SECURE = True` in production

### JWT Authentication
- ✅ `djangorestframework-simplejwt` configured
- ✅ Access token: 1 hour lifetime
- ✅ Refresh token: 7 days lifetime
- ✅ Token rotation enabled
- ✅ Blacklist after rotation
- ✅ HS256 signing algorithm

### Password Policy
- ✅ Django's `AUTH_PASSWORD_VALIDATORS` configured:
  - `UserAttributeSimilarityValidator` — prevents password too similar to username
  - `MinimumLengthValidator` — minimum length enforced
  - `CommonPasswordValidator` — rejects common passwords
  - `NumericPasswordValidator` — rejects all-numeric passwords

### Permission Classes
- ✅ `DEFAULT_PERMISSION_CLASSES = ["rest_framework.permissions.IsAuthenticated"]`
- ✅ License middleware checks feature flags per request
- ✅ `FeatureNotLicensedError` returns 403 with upgrade guidance

---

## 2. Rate Limiting ✅

- ✅ Anonymous: 60 requests/hour per IP
- ✅ Authenticated: 1,000 requests/hour per user
- ✅ Enterprise: 10,000 requests/hour
- ✅ `UserRateThrottle` + `AnRateThrottle` configured
- ✅ Returns HTTP 429 with retry timing

---

## 3. CORS Configuration ✅

- ✅ `django-cors-headers` installed and configured
- ✅ `CORS_ALLOWED_ORIGINS` whitelist (localhost:3000, :5173 for dev)
- ✅ Additional origins via `CORS_ALLOWED_ORIGINS` env var
- ✅ `CORS_ALLOW_CREDENTIALS = True`
- ✅ `CORS_PREFLIGHT_MAX_AGE = 86400` (24h preflight cache)
- ⚠️ **Recommendation:** Set production origins via env var, never use `*`

---

## 4. SQL Injection Prevention ✅

- ✅ All database queries use parameterized queries (`?` placeholders)
- ✅ No raw string interpolation in SQL
- ✅ `sqlite3.Row` factory used (safe row access)
- ✅ No `f-string` SQL construction with user input
- ✅ Checked all `conn.execute()` calls — all use `?` parameters

**Verified files:**
- `storage/database.py` — parameterized
- `storage/repositories/*.py` — parameterized
- `storage/sync_runs.py` — parameterized
- `storage/license_state.py` — parameterized
- `services/audit_trail.py` — parameterized
- `services/edit_log.py` — parameterized
- `services/webhooks.py` — parameterized
- `reports/*.py` — parameterized
- `core/voucher_locking.py` — parameterized
- `core/module_permissions.py` — parameterized

---

## 5. XSS Prevention ✅

- ✅ Django templates auto-escape HTML by default
- ✅ No `|safe` filter used on user input
- ✅ No `mark_safe()` calls on dynamic content
- ✅ `X_FRAME_OPTIONS = "DENY"` prevents clickjacking
- ✅ `SECURE_BROWSER_XSS_FILTER = True`
- ✅ `SECURE_CONTENT_TYPE_NOSNIFF = True`

---

## 6. CSRF Protection ✅

- ✅ Django's `CsrfViewMiddleware` enabled
- ✅ `CSRF_COOKIE_SECURE = True` in production
- ✅ `CSRF_COOKIE_HTTPONLY = True`
- ✅ `CSRF_TRUSTED_ORIGINS` configured from `DJANGO_ALLOWED_HOSTS`
- ✅ All POST forms include `{% csrf_token %}`
- ✅ API endpoints use JWT (CSRF not applicable for Bearer auth)

---

## 7. HTTPS / Transport Security ✅

- ✅ `SECURE_SSL_REDIRECT = True` in production
- ✅ `SECURE_HSTS_SECONDS = 2592000` (30 days)
- ✅ `SECURE_HSTS_INCLUDE_SUBDOMAINS = True`
- ✅ `SECURE_HSTS_PRELOAD = True`
- ✅ `SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")`
- ✅ nginx config enforces TLS 1.2/1.3 only

---

## 8. File Upload Security ✅

- ✅ `DATA_UPLOAD_MAX_MEMORY_SIZE = 10 MB`
- ✅ `FILE_UPLOAD_MAX_MEMORY_SIZE = 10 MB`
- ✅ License file upload: saved to temp, validated, deleted after
- ✅ Excel import: validates file extension
- ⚠️ **Recommendation:** Add file type validation (content-type check) for uploads

---

## 9. Sensitive Data Protection ✅

- ✅ Private key (`keys/private_key.pem`) in `.gitignore`
- ✅ License private key never committed to repo
- ✅ Test private key is separate from production key
- ✅ `.env` files in `.gitignore`
- ✅ SQLite database in `.gitignore`
- ✅ Export JSON files in `.gitignore`
- ✅ `DJANGO_SECRET_KEY` refuses insecure defaults in production
- ✅ No hardcoded credentials in source code
- ✅ No API keys in source code (all from env vars)

---

## 10. Input Validation ✅

- ✅ Date parameters validated via `argparse.ArgumentTypeError`
- ✅ GSTIN format validation in `core/gstin_validator.py`
- ✅ License signature verification (RSA-SHA256)
- ✅ Feature flag checks before every gated operation
- ✅ Voucher workflow state transitions validated
- ⚠️ **Recommendation:** Add DRF serializers for request body validation

---

## 11. Audit Trail ✅

- ✅ `audit_log` table tracks all significant operations
- ✅ `edit_log` table tracks field-level changes
- ✅ `sync_runs` table tracks every data import
- ✅ License activation/deactivation logged
- ✅ Voucher workflow transitions logged
- ✅ Webhook deliveries logged with response codes

---

## 12. Dependency Security ✅

- ✅ All dependencies pinned with minimum versions in `requirements.txt`
- ✅ `requests>=2.32` (security fixes)
- ✅ `Django>=5.0` (current LTS)
- ✅ `cryptography>=42.0` (modern crypto)
- ⚠️ **Recommendation:** Run `pip-audit` or `safety check` regularly
- ⚠️ **Recommendation:** Set up Dependabot alerts on GitHub

---

## 13. Infrastructure Security ✅

- ✅ Docker container runs as non-root user (`jtech`)
- ✅ systemd service files with `NoNewPrivileges`, `ProtectSystem=full`
- ✅ `ProtectHome`, `ProtectKernelTunables`, `ProtectKernelModules` enabled
- ✅ `RestrictRealtime`, `RestrictSUIDSGID`, `LockPersonality` enabled
- ✅ nginx terminates TLS (backend not directly exposed)
- ✅ Health check endpoint doesn't expose sensitive info

---

## Recommendations (Post-Deployment)

1. **Enable Dependabot** on GitHub repo for dependency alerts
2. **Run `pip-audit`** in CI/CD pipeline
3. **Add DRF serializers** for POST request body validation
4. **Content-Type validation** on file uploads
5. **Set up Sentry** for production error tracking (stub exists)
6. **Regular backup testing** — restore from backup weekly
7. **Log rotation** — configure logrotate for `data/jtech_tally_bridge.log`
8. **Firewall** — restrict Tally port (9000) to internal network only

---

## Security Scorecard

| Category | Status | Notes |
|----------|--------|-------|
| Authentication | ✅ PASS | Session + JWT |
| Authorization | ✅ PASS | Feature flags + RBAC |
| Rate Limiting | ✅ PASS | 3 tiers configured |
| CORS | ✅ PASS | Whitelist + env |
| SQL Injection | ✅ PASS | All parameterized |
| XSS | ✅ PASS | Auto-escape + headers |
| CSRF | ✅ PASS | Middleware + tokens |
| HTTPS | ✅ PASS | HSTS + redirect |
| File Upload | ✅ PASS | Size limits |
| Sensitive Data | ✅ PASS | .gitignore + env |
| Input Validation | ✅ PASS | argparse + GSTIN |
| Audit Trail | ✅ PASS | 3 log tables |
| Dependencies | ✅ PASS | Pinned versions |
| Infrastructure | ✅ PASS | Non-root + systemd |

**Overall: PASS — Ready for deployment**
