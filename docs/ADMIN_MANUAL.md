# JTech Tally Bridge - Administrator Manual

**Version:** 1.0
**Audience:** System Administrators, IT Operations Engineers, DevOps Engineers, Infrastructure Owners
**Product:** JTech Tally Bridge - Accounting Integration Engine for TallyPrime
**Deployment Model:** On-premises Linux server (systemd + gunicorn + nginx, or Docker Compose)
**Last updated:** 2025

---

## Table of Contents

1. [System Administrator Overview](#1-system-administrator-overview)
2. [Server Sizing & Prerequisites](#2-server-sizing--prerequisites)
3. [Production Deployment](#3-production-deployment)
4. [Configuration Files Reference](#4-configuration-files-reference)
5. [License Management](#5-license-management)
6. [User & Permission Management](#6-user--permission-management)
7. [Database Administration](#7-database-administration)
8. [Monitoring & Logging](#8-monitoring--logging)
9. [Performance Tuning](#9-performance-tuning)
10. [Security Hardening Checklist](#10-security-hardening-checklist)
11. [Integration Setup (Admin Tasks)](#11-integration-setup-admin-tasks)
12. [Compliance Calendar (Admin View)](#12-compliance-calendar-admin-view)
13. [Backup & Disaster Recovery](#13-backup--disaster-recovery)
14. [Upgrades & Patching](#14-upgrades--patching)
15. [Troubleshooting Runbook](#15-troubleshooting-runbook)
16. [Runbook: Common Operations](#16-runbook-common-operations)
17. [Compliance & Privacy](#17-compliance--privacy)
18. [Support Escalation](#18-support-escalation)
19. [Appendix](#19-appendix)

---

## 1. System Administrator Overview

### 1.1 Role of the Administrator

The System Administrator is the technical owner of a JTech Tally Bridge installation. This role is responsible for the availability, performance, security, licensing, and recoverability of the application in a production environment. The administrator does not perform accounting operations and does not write application code, but works at the boundary between infrastructure and application behaviour.

The core duties of this role are summarised in the table below.

| Duty | Description |
|------|-------------|
| Deploy | Install the application on a Linux server using systemd, gunicorn, and nginx, or alternatively via Docker Compose. |
| Configure | Maintain `.env.prod`, nginx, gunicorn, and systemd configuration files. Rotate secrets when staff change. |
| Monitor | Tail application, gunicorn, scheduler, and nginx logs. Track sync success rates, license state, disk usage, and TallyPrime connectivity. |
| License | Generate RSA-signed license files for paid customers, activate them on the customer server, and renew before expiry. |
| Backup | Schedule daily SQLite backups, push weekly encrypted archives to S3 or Glacier, and verify restore drills quarterly. |
| Troubleshoot | Diagnose service failures, TallyPrime connectivity issues, OCR problems, license activation failures, and slow syncs. |
| Harden | Apply the security checklist (HTTPS, HSTS, firewall, fail2ban, file permissions, dedicated `jtech` user). |
| Upgrade | Pull new releases, run schema migrations, restart services, and roll back if the health check fails. |

### 1.2 Relationship to Other Manuals

JTech Tally Bridge ships with three complementary manuals. The administrator should know the boundary of each so that issues are routed to the right audience.

| Manual | Primary Audience | Scope |
|--------|------------------|-------|
| **User Manual** | Accountants, CA firms, business owners | Day-to-day operations: syncing vouchers, generating reports, importing Excel, running OCR scans, using the web dashboard. |
| **Developer Manual** | In-house developers, integrators | Code internals, plugin API, TDL generator, integration SDKs, contribution workflow, test suite. |
| **Administrator Manual** (this document) | System administrators, IT operations | Deployment, configuration, licensing, monitoring, backup, security hardening, troubleshooting, upgrades. |

### 1.3 Prerequisites for the Administrator

Before reading the rest of this manual, the administrator should satisfy the following prerequisites.

- **Operating system knowledge**: Comfortable with Ubuntu 22.04 LTS, RHEL 9, or Debian 12 command line, including `systemctl`, `journalctl`, `nginx`, and `ufw`.
- **Python runtime**: Familiarity with Python 3.11 or 3.12 virtualenvs, `pip`, and Django management commands.
- **TallyPrime access**: A reachable TallyPrime installation on the network with the Tally HTTP/XML gateway enabled on port 9000.
- **Privileged access**: `sudo` or root on the target server for installing packages, copying systemd units, and configuring nginx.
- **Network egress**: Outbound HTTPS (443) for cloud integrations (S3, GST GSP, banking, e-commerce APIs).
- **SSL capability**: A domain name and the ability to provision TLS certificates (Let's Encrypt via certbot, or a commercial CA).
- **Backup target**: An off-server destination such as AWS S3, Azure Blob, Backblaze B2, or an NFS mount for nightly archives.

---

## 2. Server Sizing & Prerequisites

### 2.1 Sizing Tiers

Select server size based on the number of TallyPrime companies that will be synchronised and the expected concurrency. The table below provides three reference configurations.

| Configuration | vCPU | RAM | Disk | Target |
|---------------|------|------|------|--------|
| **Minimum** | 2 | 4 GB | 20 GB HDD | SME with up to 5 companies, single user, no OCR-heavy workflows. |
| **Recommended** | 4 | 8 GB | 50 GB SSD | CA firm with up to 50 clients, 5 concurrent users, OCR scanning and integrations active. |
| **Enterprise** | 8 | 16 GB | 100 GB SSD | 100+ companies, PostgreSQL backend, high API traffic, full integration suite, multi-region compliance. |

Disk space grows roughly with the number of vouchers cached. A typical SME with 5 years of history occupies 200-600 MB of SQLite. A CA firm with 50 clients at similar depth occupies 5-15 GB.

### 2.2 Operating System

Supported operating systems are listed below. Use an LTS release only; non-LTS releases are not supported in production.

- Ubuntu 22.04 LTS (Jammy) - primary test platform.
- Ubuntu 24.04 LTS (Noble) - supported, Python 3.12 default.
- RHEL 9 (Plow) - supported with EPEL and PowerTools repositories enabled.
- Debian 12 (Bookworm) - supported.

### 2.3 Python Runtime

Use **Python 3.11 or Python 3.12**. Python 3.13 is not yet supported because the Tesseract OCR bindings (`pytesseract`) and several ML dependencies are not yet stable on 3.13 across all distros.

```bash
# Ubuntu 22.04
sudo apt-get update
sudo apt-get install -y python3.11 python3.11-venv python3.11-dev

# Ubuntu 24.04 / Debian 12
sudo apt-get install -y python3.12 python3.12-venv python3.12-dev

# RHEL 9
sudo dnf install -y python3.11 python3.11-devel
```

### 2.4 Tesseract OCR

Tesseract and the Hindi language pack are required for the OCR-driven bill-to-voucher feature (`ocr-scan`, `import-bank-tally`).

```bash
# Debian / Ubuntu
sudo apt-get install -y tesseract-ocr tesseract-ocr-hin tesseract-ocr-eng

# RHEL 9 (EPEL required)
sudo dnf install -y tesseract tesseract-langpack-hin
```

Verify the install:

```bash
tesseract --version
tesseract --list-langs | grep -E '^(eng|hin)$'
```

Python-side dependencies (`pytesseract`, `Pillow`, `PyMuPDF`) are installed automatically from `requirements.txt`.

### 2.5 Network Requirements

| Direction | Port | Purpose | Required |
|-----------|------|---------|----------|
| Inbound | 80 / 443 | Public HTTPS via nginx | Yes |
| Inbound | 8000 | gunicorn direct (internal only) | No (bind to 127.0.0.1) |
| Outbound | 9000 (or LAN IP) | TallyPrime HTTP/XML gateway | Yes |
| Outbound | 443 | Cloud integrations (S3, GST GSP, banking, e-commerce) | Conditional |

The TallyPrime host must accept inbound TCP 9000 from the bridge server. If TallyPrime runs on Windows, ensure the Windows Defender Firewall rule allows the bridge server's IP.

### 2.6 Database

- **SQLite** (default): sufficient up to approximately 100 companies and 1 million cached vouchers. WAL mode is enabled automatically; concurrent writes are serialised but read throughput is high.
- **PostgreSQL 14+** (optional): recommended when voucher count exceeds 1 million, when more than 10 concurrent users hammer the API, or when the installation serves multiple branch offices. See section 7.4 for the migration path.

### 2.7 System Packages

The following system packages should be present before installation:

```bash
sudo apt-get install -y \
    build-essential libssl-dev libffi-dev libxml2-dev libxslt1-dev \
    libsqlite3-dev zlib1g-dev libjpeg-dev libpq-dev \
    nginx git curl unzip \
    sqlite3
```

---

## 3. Production Deployment

This section documents three deployment paths. The recommended path for most installations is **3.1 Manual deployment (systemd + gunicorn + nginx)** because it offers the most direct control over process lifecycle, logging, and hardening. Docker Compose (3.2) is recommended for installations that prefer immutable infrastructure or that already run containerised workloads.

### 3.1 Manual Deployment (systemd + gunicorn + nginx)

The following steps assume a clean Ubuntu 22.04 LTS server. Run as a user with `sudo` privileges.

#### Step 1: Create the dedicated service user

```bash
sudo useradd -r -s /bin/bash -d /opt/jtech-tally-bridge -m jtech
sudo passwd -l jtech   # lock password login; sudo -u jtech still works
```

The `jtech` user owns the application code, the virtualenv, the data directory, and the RSA keys. It must not be the `root` user.

#### Step 2: Install system packages

```bash
sudo apt-get update
sudo apt-get install -y python3.11 python3.11-venv python3.11-dev \
    build-essential libssl-dev libffi-dev libxml2-dev libxslt1-dev \
    libsqlite3-dev zlib1g-dev libjpeg-dev \
    nginx git curl unzip sqlite3 \
    tesseract-ocr tesseract-ocr-hin tesseract-ocr-eng
```

#### Step 3: Copy the application code

```bash
sudo -u jtech git clone https://github.com/your-org/jtech-tally-bridge.git /opt/jtech-tally-bridge
# OR, if installing from a release archive:
# sudo -u jtech unzip /tmp/jtech-tally-bridge-1.0.zip -d /opt/jtech-tally-bridge
```

#### Step 4: Create the Python virtualenv and install dependencies

```bash
sudo -u jtech python3.11 -m venv /opt/jtech-tally-bridge/.venv
sudo -u jtech /opt/jtech-tally-bridge/.venv/bin/pip install --upgrade pip wheel setuptools
sudo -u jtech /opt/jtech-tally-bridge/.venv/bin/pip install -r /opt/jtech-tally-bridge/requirements.txt
```

#### Step 5: Configure environment

```bash
sudo -u jtech cp /opt/jtech-tally-bridge/.env.prod.example /opt/jtech-tally-bridge/.env.prod
sudo -u jtech nano /opt/jtech-tally-bridge/.env.prod
```

At minimum, set the following variables. See section 4.1 for the full reference.

- `DJANGO_SECRET_KEY` - generate with `python -c "from secrets import token_urlsafe; print(token_urlsafe(50))"`.
- `DJANGO_ALLOWED_HOSTS` - your domain and IP.
- `TALLY_HOST` - LAN IP of the TallyPrime host.
- `TALLY_PORT` - usually 9000.
- `GUNICORN_BIND=127.0.0.1:8000` - bind only to loopback; nginx terminates TLS.

#### Step 6: Generate the RSA license keypair

If this is the first deployment in a new environment (no inherited keys), generate a fresh RSA keypair. The private key signs license files for downstream customers; the public key is bundled with the application to verify them.

```bash
sudo -u jtech mkdir -p /opt/jtech-tally-bridge/keys
sudo -u jtech openssl genrsa -out /opt/jtech-tally-bridge/keys/prod_private.pem 2048
sudo -u jtech openssl rsa -in /opt/jtech-tally-bridge/keys/prod_private.pem \
    -pubout -out /opt/jtech-tally-bridge/keys/prod_public.pem
sudo chmod 600 /opt/jtech-tally-bridge/keys/prod_private.pem
sudo chmod 644 /opt/jtech-tally-bridge/keys/prod_public.pem
```

Alternatively, use the built-in generator (preferred for the cryptography library's safer defaults):

```bash
sudo -u jtech /opt/jtech-tally-bridge/.venv/bin/python /opt/jtech-tally-bridge/scripts/generate_keypair.py
```

#### Step 7: Initialise the database

```bash
sudo -u jtech /opt/jtech-tally-bridge/.venv/bin/python /opt/jtech-tally-bridge/main.py db-init
```

This creates the SQLite file under `data/jtech_tally_bridge.sqlite3` and applies the latest schema migration. The schema version is recorded in the `schema_meta` table.

#### Step 8: Create the Django superuser

```bash
sudo -u jtech /opt/jtech-tally-bridge/.venv/bin/python /opt/jtech-tally-bridge/manage.py createsuperuser
```

This user is required for first login to `/admin/` and to bootstrap API users and permissions.

#### Step 9: Collect static files

```bash
sudo -u jtech /opt/jtech-tally-bridge/.venv/bin/python \
    /opt/jtech-tally-bridge/manage.py collectstatic --noinput
```

#### Step 10: Install systemd service units

```bash
sudo cp /opt/jtech-tally-bridge/deploy/jtech-tally-bridge.service /etc/systemd/system/
sudo cp /opt/jtech-tally-bridge/deploy/jtech-scheduler.service    /etc/systemd/system/
sudo systemctl daemon-reload
```

#### Step 11: Install and enable the nginx site

```bash
sudo cp /opt/jtech-tally-bridge/deploy/nginx.conf /etc/nginx/sites-available/jtech
sudo ln -sf /etc/nginx/sites-available/jtech /etc/nginx/sites-enabled/jtech
sudo rm -f /etc/nginx/sites-enabled/default
sudo nginx -t          # validate syntax
```

#### Step 12: Enable and start services

```bash
sudo systemctl enable --now jtech-tally-bridge
sudo systemctl enable --now jtech-scheduler
sudo systemctl reload nginx
```

#### Step 13: Verify

```bash
systemctl status jtech-tally-bridge
systemctl status jtech-scheduler
curl -sS http://localhost/api/health/   # expect 200 OK with JSON payload
```

If the health check returns anything other than `200`, proceed to section 15 (Troubleshooting Runbook).

### 3.2 Docker Deployment

Docker Compose is the alternative path for installations that prefer immutable infrastructure. The reference `docker-compose.yml` shipped in the repository defines three services: `web` (Django + gunicorn), `scheduler` (background loop), and `nginx` (reverse proxy).

#### Step 1: Build the image

```bash
cd /opt/jtech-tally-bridge
docker build -t jtech-tally-bridge:latest .
```

#### Step 2: Prepare environment and keys

```bash
cp .env.prod.example .env.prod
# edit .env.prod as in section 3.1, step 5
mkdir -p data keys deploy/certs
# generate RSA keys as in section 3.1, step 6
# place TLS certs in deploy/certs/fullchain.pem and privkey.pem
```

#### Step 3: Bring the stack up

```bash
docker compose up -d
docker compose ps          # all three services should be Up
docker compose logs -f web # tail application logs
```

#### docker-compose.yml walkthrough

| Service | Container | Purpose | Volume |
|---------|-----------|---------|--------|
| `web` | `jtech-web` | Django + gunicorn on port 8000 (exposed only within the `jtech-net` network). | `./data:/app/data` |
| `scheduler` | `jtech-scheduler` | Runs `python main.py run-scheduler` continuously. Depends on `web`. | `./data:/app/data` |
| `nginx` | `jtech-nginx` | Terminates TLS on 80/443, proxies to `web:8000`. | `./deploy/nginx.conf`, `./deploy/certs` |

The `data` volume is the single source of truth for SQLite, backups, logs, and licenses. The `keys` directory holds RSA keys and is mounted read-only into the `web` container. The `logs` volume is optional; by default the containers write to stdout and are captured by Docker's logging driver.

#### Operational notes

- To execute a management command inside the container: `docker compose exec web python main.py license-info`.
- To apply an upgrade: `git pull && docker compose build && docker compose up -d`.
- To take a backup: `docker compose exec web python main.py backup --keep 30`.
- To rotate logs: rely on Docker's `json-file` driver with size limits configured in `/etc/docker/daemon.json` (`"log-opts": {"max-size": "50m", "max-file": "5"}`).

### 3.3 Reverse Proxy (nginx) Configuration

The shipped `deploy/nginx.conf` is a production-ready reverse proxy configuration. The key responsibilities of nginx in this stack are:

1. **TLS termination**: nginx holds the certificates; gunicorn only sees plain HTTP on the loopback interface.
2. **HTTP to HTTPS redirect**: all port 80 traffic is redirected to 443 with a `301` response.
3. **Static file delivery**: `/static/` is served directly from disk by nginx, bypassing gunicorn entirely.
4. **Header forwarding**: `X-Forwarded-For`, `X-Forwarded-Proto`, and `X-Real-IP` are passed so Django can reconstruct the original client IP.
5. **Body size limit**: `client_max_body_size` is raised to `50M` to allow OCR file uploads (PDFs and scanned images).
6. **Rate limiting**: a `limit_req_zone` directive throttles abusive clients to a configurable burst.

#### TLS certificate provisioning with Let's Encrypt

For non-Docker deployments, use `certbot` to obtain and auto-renew certificates:

```bash
sudo apt-get install -y certbot python3-certbot-nginx
sudo certbot --nginx -d tally.example.com -d api.tally.example.com
sudo systemctl status certbot.timer   # auto-renewal is enabled
```

For Docker deployments, mount certificates into `deploy/certs/fullchain.pem` and `deploy/certs/privkey.pem`. Renewal can be handled by running `certbot renew` on the host and reloading nginx via `docker compose exec nginx nginx -s reload`.

#### Rate limiting snippet

Add the following to the `http` block (or `/etc/nginx/conf.d/jtech_rate.conf`) to protect the API from burst traffic:

```nginx
limit_req_zone $binary_remote_addr zone=jtech_api:10m rate=10r/s;

server {
    # ...
    location /api/ {
        limit_req zone=jtech_api burst=20 nodelay;
        proxy_pass http://jtech_django;
        # ... other proxy headers
    }
}
```

#### WebSocket support (forward-looking)

The current release does not use WebSockets. If a future release introduces real-time features, add the following to the `/` location:

```nginx
proxy_set_header Upgrade $http_upgrade;
proxy_set_header Connection "upgrade";
proxy_read_timeout 86400s;
```

---

## 4. Configuration Files Reference

### 4.1 `.env.prod`

All runtime configuration is read from the `.env.prod` file. The file is sourced by systemd via `EnvironmentFile=` and by Docker Compose via `env_file:`. The table below documents every variable. Variables marked **CRITICAL** must be changed from the example value before production deployment.

#### Application core

| Variable | Default | Description |
|----------|---------|-------------|
| `DJANGO_SECRET_KEY` | `REPLACE_WITH_STRONG_RANDOM_KEY` | **CRITICAL.** Django session and CSRF signing key. Generate 50+ random URL-safe characters. |
| `DJANGO_DEBUG` | `False` | **CRITICAL.** Must be `False` in production. `True` exposes stack traces to clients. |
| `DJANGO_ALLOWED_HOSTS` | `tally.example.com` | Comma-separated list of FQDNs and IPs that Django will accept. |
| `LOG_LEVEL` | `INFO` | One of `DEBUG`, `INFO`, `WARNING`, `ERROR`, `CRITICAL`. |
| `LOG_FILE` | `data/jtech_tally_bridge.log` | Path to the rotating application log. |

#### TallyPrime connection

| Variable | Default | Description |
|----------|---------|-------------|
| `TALLY_PROFILE` | `manual` | Connection profile. `manual` reads `TALLY_HOST`/`TALLY_PORT`. |
| `TALLY_HOST` | `192.168.1.10` | LAN IP or hostname of the TallyPrime host. |
| `TALLY_PORT` | `9000` | TallyPrime HTTP/XML gateway port. |
| `TALLY_TIMEOUT` | `60` | Per-request timeout in seconds. Increase for slow TallyPrime hosts. |

#### Storage

| Variable | Default | Description |
|----------|---------|-------------|
| `DATABASE_PATH` | `data/jtech_tally_bridge.sqlite3` | SQLite file path. |
| `OUTPUT_DIR` | `data` | Root directory for generated reports. |
| `EXPORTS_DIR` | `data/exports` | Subdirectory for Excel/PDF exports. |

#### Authentication

| Variable | Default | Description |
|----------|---------|-------------|
| `JWT_ACCESS_TOKEN_LIFETIME_MINUTES` | `60` | Access token lifetime. Do not exceed 60 in production. |
| `JWT_REFRESH_TOKEN_LIFETIME_DAYS` | `7` | Refresh token lifetime. |
| `JTECH_LICENSE_PUBLIC_KEY_PATH` | `keys/prod_public.pem` | RSA public key used to verify customer licenses. |

#### Web security

| Variable | Default | Description |
|----------|---------|-------------|
| `CORS_ALLOWED_ORIGINS` | `https://tally.example.com` | Comma-separated list of origins permitted to use the API from a browser. |
| `SECURE_SSL_REDIRECT` | `True` | Django-level HTTP to HTTPS redirect. |
| `SECURE_HSTS_SECONDS` | `31536000` | HSTS max-age (one year). |
| `SESSION_COOKIE_SECURE` | `True` | Marks session cookie HTTPS-only. |
| `CSRF_COOKIE_SECURE` | `True` | Marks CSRF cookie HTTPS-only. |

#### Gunicorn

| Variable | Default | Description |
|----------|---------|-------------|
| `GUNICORN_WORKERS` | `5` | Number of worker processes. Formula: `(2 x CPU) + 1`. |
| `GUNICORN_THREADS` | `2` | Threads per worker. Increase to 4 for I/O-bound integrations. |
| `GUNICORN_BIND` | `127.0.0.1:8000` | Bind address. Loopback only in production behind nginx. |
| `GUNICORN_TIMEOUT` | `60` | Worker timeout. Increase to 120 if OCR syncs exceed 60 s. |
| `GUNICORN_LOG_LEVEL` | `info` | Gunicorn log verbosity. |

#### Integration variables (selection)

Integration variables are documented in full in section 11 and in the appendix (Appendix A). The most common are listed here.

| Category | Variables |
|----------|-----------|
| E-commerce | `FLIPKART_API_KEY`, `FLIPKART_API_SECRET`, `MEESHO_TOKEN`, `AMAZON_SP_API_REFRESH_TOKEN`, `INDIAMART_AUTH_KEY`, `TRADEINDIA_API_KEY` |
| CRM | `ZOHO_CRM_CLIENT_ID`, `ZOHO_CRM_CLIENT_SECRET`, `SALESFORCE_USERNAME`, `SALESFORCE_SECURITY_TOKEN`, `HUBSPOT_API_KEY`, `PIPEDRIVE_API_TOKEN` |
| Communication | `TELEGRAM_BOT_TOKEN`, `TEAMS_WEBHOOK_URL`, `SLACK_API_TOKEN`, `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD` |
| Banking | `RBI_AA_CLIENT_ID`, `RBI_AA_CLIENT_SECRET`, `HDFC_API_KEY`, `ICICI_API_KEY` |
| Payment | `PHONEPE_MERCHANT_ID`, `PHONEPE_SALT_KEY`, `STRIPE_API_KEY`, `CASHFREE_APP_ID`, `CASHFREE_SECRET_KEY` |
| Cloud | `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, `AWS_S3_BUCKET`, `AWS_S3_REGION`, `ONEDRIVE_CLIENT_ID`, `DROPBOX_ACCESS_TOKEN` |
| Government | `GST_GSP_CODE`, `GST_GSP_API_KEY`, `IT_PORTAL_USERNAME`, `IT_PORTAL_PASSWORD`, `MCA_USER_ID`, `EPFO_API_KEY` |
| HR / Payroll | `KEKA_API_KEY`, `ZOHO_PEOPLE_TOKEN`, `GREYTHR_API_KEY` |
| Shipping | `DELHIVERY_TOKEN`, `BLUEDART_LICENSE_KEY`, `EKART_API_KEY` |
| Observability | `SENTRY_DSN` |

### 4.2 `gunicorn.conf.py`

The gunicorn configuration file is shipped at `deploy/gunicorn.conf.py`. The key settings are summarised below.

```python
workers = int(os.environ.get("GUNICORN_WORKERS", multiprocessing.cpu_count() * 2 + 1))
threads = int(os.environ.get("GUNICORN_THREADS", "2"))
bind    = os.environ.get("GUNICORN_BIND", "0.0.0.0:8000")
timeout = int(os.environ.get("GUNICORN_TIMEOUT", "60"))
graceful_timeout = int(os.environ.get("GUNICORN_GRACEFUL_TIMEOUT", "30"))

accesslog = "-"
errorlog  = "-"
loglevel  = os.environ.get("GUNICORN_LOG_LEVEL", "info")

worker_class = "sync"
limit_request_line  = 8190
limit_request_fields = 100

max_requests = 1000          # recycle workers to prevent memory leaks
max_requests_jitter = 50
```

| Setting | Production value | Rationale |
|---------|------------------|-----------|
| `workers` | `(2 x CPU) + 1` | Standard gunicorn recommendation. |
| `threads` | `2` (default) or `4` | Raise to 4 when integrations dominate (I/O-bound). |
| `bind` | `127.0.0.1:8000` | Loopback only; nginx is the public front. |
| `timeout` | `60` (default) or `120` | 120 when OCR syncs are common. |
| `max_requests` | `1000` | Recycles workers to release leaked memory in long-running integrations. |
| `accesslog` / `errorlog` | `-` | Logs to stdout; systemd journal captures them. |

When running under systemd, set `GUNICORN_BIND=127.0.0.1:8000` in `.env.prod` and ensure `systemctl edit jtech-tally-bridge` does not override the bind.

### 4.3 `nginx.conf`

The full production nginx configuration is reproduced and explained below. The shipped version is at `deploy/nginx.conf`.

```nginx
upstream jtech_django {
    server 127.0.0.1:8000;     # use "web:8000" under Docker Compose
    keepalive 32;
}

server {
    listen 80;
    server_name tally.example.com;
    return 301 https://$host$request_uri;
}

server {
    listen 443 ssl http2;
    server_name tally.example.com;

    ssl_certificate     /etc/letsencrypt/live/tally.example.com/fullchain.pem;
    ssl_certificate_key /etc/letsencrypt/live/tally.example.com/privkey.pem;
    ssl_protocols TLSv1.2 TLSv1.3;
    ssl_ciphers ECDHE-ECDSA-AES128-GCM-SHA256:ECDHE-RSA-AES128-GCM-SHA256;
    ssl_prefer_server_ciphers on;

    add_header X-Frame-Options "DENY" always;
    add_header X-Content-Type-Options "nosniff" always;
    add_header Referrer-Policy "strict-origin-when-cross-origin" always;
    add_header Strict-Transport-Security "max-age=31536000; includeSubDomains" always;

    client_max_body_size 50M;     # OCR uploads
    gzip on;
    gzip_types application/json text/css application/javascript;

    location /static/ {
        alias /opt/jtech-tally-bridge/static/;
        expires 30d;
        add_header Cache-Control "public, immutable";
    }

    location /api/ {
        proxy_pass http://jtech_django;
        proxy_http_version 1.1;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_read_timeout 120s;
        proxy_connect_timeout 10s;
    }

    location / {
        proxy_pass http://jtech_django;
        # same proxy headers as above
    }

    location /health/ {
        proxy_pass http://jtech_django;
        access_log off;
    }
}
```

Key points to verify in production:

- The upstream target is `127.0.0.1:8000` for systemd deployments and `web:8000` for Docker Compose.
- `client_max_body_size` must be at least `50M` because OCR endpoints accept PDF and image uploads.
- `proxy_read_timeout` should match or exceed `GUNICORN_TIMEOUT` so that long-running sync requests are not aborted by the proxy.
- The `/static/` alias must point to the directory produced by `manage.py collectstatic`.

### 4.4 systemd Service Files

#### `jtech-tally-bridge.service`

The web service unit. It runs gunicorn with the application's WSGI entrypoint.

```ini
[Unit]
Description=JTech Tally Bridge - Django + gunicorn
After=network.target postgresql.service
Wants=network.target

[Service]
Type=notify
User=jtech
Group=jtech
WorkingDirectory=/opt/jtech-tally-bridge
Environment="DJANGO_SETTINGS_MODULE=web.settings"
Environment="PATH=/opt/jtech-tally-bridge/.venv/bin:/usr/bin"
EnvironmentFile=/opt/jtech-tally-bridge/.env.prod
ExecStart=/opt/jtech-tally-bridge/.venv/bin/gunicorn \
    --config /opt/jtech-tally-bridge/deploy/gunicorn.conf.py \
    web.wsgi:application
ExecReload=/bin/kill -s HUP $MAINPID
KillMode=mixed
TimeoutStopSec=30
Restart=on-failure
RestartSec=5

NoNewPrivileges=true
PrivateTmp=true
ProtectSystem=full
ProtectHome=true
ReadWritePaths=/opt/jtech-tally-bridge/data
ProtectKernelTunables=true
ProtectKernelModules=true
ProtectControlGroups=true
RestrictRealtime=true
RestrictSUIDSGID=true
LockPersonality=true

[Install]
WantedBy=multi-user.target
```

#### `jtech-scheduler.service`

The scheduler unit. It runs the background loop that polls TallyPrime for incremental voucher syncs, dispatches compliance alerts, and sends scheduled notifications.

```ini
[Unit]
Description=JTech Tally Bridge - Scheduler
After=network.target jtech-tally-bridge.service

[Service]
Type=simple
User=jtech
Group=jtech
WorkingDirectory=/opt/jtech-tally-bridge
Environment="PATH=/opt/jtech-tally-bridge/.venv/bin:/usr/bin"
EnvironmentFile=/opt/jtech-tally-bridge/.env.prod
ExecStart=/opt/jtech-tally-bridge/.venv/bin/python main.py run-scheduler
KillMode=process
Restart=on-failure
RestartSec=10

NoNewPrivileges=true
ProtectSystem=full
ProtectHome=true
ReadWritePaths=/opt/jtech-tally-bridge/data

[Install]
WantedBy=multi-user.target
```

Notes on the hardening directives:

- `ProtectSystem=full` makes `/usr`, `/boot`, and `/etc` read-only for the service. `ReadWritePaths` whitelists the data directory.
- `NoNewPrivileges=true` blocks `setuid` escalation.
- `Restart=on-failure` with `RestartSec=5` (web) or `RestartSec=10` (scheduler) ensures transient failures self-heal without operator intervention.

---

## 5. License Management

The license system gates the freemium tier model (Free, Pro, Business, Enterprise, Trial). Licenses are JSON payloads signed with RSA-SHA256. The signing private key is held by the issuer (reseller, CA firm with multiple clients, or the vendor); the verification public key is bundled with the application.

### 5.1 Generating License Keys

#### One-time master keypair generation

If you are a reseller issuing licenses for many customers, generate a single master RSA keypair and reuse it for every license. Use a 4096-bit key for the master keypair since it is long-lived.

```bash
openssl genrsa -out /opt/jtech-tally-bridge/keys/master_private.pem 4096
openssl rsa -in /opt/jtech-tally-bridge/keys/master_private.pem \
    -pubout -out /opt/jtech-tally-bridge/keys/master_public.pem
chmod 600 /opt/jtech-tally-bridge/keys/master_private.pem
```

The `master_private.pem` file must never leave the issuing host. Store it on an air-gapped machine or in a hardware security module if available. Back it up to encrypted offline media.

#### Per-customer license generation

Use the bundled `scripts/issue_license.py` to generate a signed license file for a paying customer.

```bash
python scripts/issue_license.py \
    --customer "ABC Traders" \
    --email "owner@abctraders.com" \
    --tier business \
    --duration-days 365
```

The script writes the license file to `data/licenses/license_abc_traders_business_YYYYMMDD.lic`. Transfer this file to the customer over a secure channel (encrypted email, SFTP, or a password-protected archive).

#### License file format

The license file is a JSON document with the following structure:

```json
{
  "version": 1,
  "tier": "business",
  "customer_name": "ABC Traders",
  "customer_email": "owner@abctraders.com",
  "license_id": "550e8400-e29b-41d4-a716-446655440000",
  "issued_at": "2025-01-15T10:30:00+00:00",
  "expiry": "2026-01-15T10:30:00+00:00",
  "max_companies": 50,
  "max_users": 5,
  "features": ["ai_anomaly_detection", "auto_einvoice", "gst_recon", "..."],
  "trial": false,
  "signature": "<base64-encoded RSA-SHA256 signature>"
}
```

The signature is computed over the JSON payload with the `signature` field omitted, using `sort_keys=True` and `separators=(",", ":")` to ensure deterministic serialisation.

### 5.2 Activating a Customer License

On the customer's server, place the `license.lic` file in a readable location and run the activation command.

```bash
sudo -u jtech /opt/jtech-tally-bridge/.venv/bin/python \
    /opt/jtech-tally-bridge/main.py activate-license /path/to/license.lic
```

The activation flow performs the following steps:

1. Load the license file and parse the JSON payload.
2. Recompute the SHA-256 hash of the payload (excluding `signature`) and verify it against the embedded signature using the configured public key.
3. Verify the `expiry` field is in the future.
4. Verify the `customer_name` and `customer_email` fields are non-empty.
5. Cache the license in the `license_cache` table with the activation timestamp.
6. Reload the feature flags so that the licensed features are immediately available.

On success, the command prints a summary of the activated tier, expiry, and enabled feature count.

### 5.3 Trial System

The trial system grants 14 days of Pro-tier access on a fresh installation. It is intended for evaluation by prospective customers.

```bash
sudo -u jtech /opt/jtech-tally-bridge/.venv/bin/python \
    /opt/jtech-tally-bridge/main.py start-trial
```

Key properties of the trial:

- **One per installation**: trials are tracked by a machine fingerprint derived from the host's MAC addresses, disk serial numbers, and CPU ID. Attempts to start a second trial on the same host are rejected.
- **14-day duration**: the trial starts at the moment the command runs and expires exactly 14 days later.
- **No restart after expiry**: once a trial has expired, it cannot be restarted on the same host. The customer must purchase a paid license.
- **Auto-expiry**: the trial does not require any action to expire. The scheduler checks the trial end time on every run and reverts features automatically.

### 5.4 License Renewal

To renew a customer's license:

1. Generate a new license file with an extended `expiry` date (and possibly a higher tier) using `scripts/issue_license.py`.
2. Transfer the new `.lic` file to the customer.
3. The customer runs `activate-license` again. The new license replaces the old one in the `license_cache` table.

```bash
sudo -u jtech /opt/jtech-tally-bridge/.venv/bin/python \
    /opt/jtech-tally-bridge/main.py activate-license /path/to/new_license.lic
```

No restart of the services is required; the feature flag cache is reloaded immediately.

### 5.5 Grace Period

A 7-day grace period follows the expiry date of a paid license. During the grace period:

- The application remains fully functional at the licensed tier.
- A warning is logged at INFO level on every scheduler tick.
- The web dashboard displays a non-blocking banner advising the administrator to renew.

After the grace period elapses, the application reverts to the Free tier. Vouchers and historical data are not lost, but premium features (AI, auto e-invoice, integrations) become unavailable until a new license is activated.

### 5.6 License Troubleshooting

| Symptom | Likely cause | Remedy |
|---------|--------------|--------|
| "Invalid signature" on activation | Public key mismatch | Ensure the correct `prod_public.pem` (or `master_public.pem`) is in `keys/` and `JTECH_LICENSE_PUBLIC_KEY_PATH` points to it. |
| "License expired" | `expiry` date is in the past | Generate a new license with `scripts/issue_license.py` and re-activate. |
| "Tier not upgraded after activation" | Stale cache in `license_cache` table | Clear the cache and re-activate: `sqlite3 data/jtech_tally_bridge.sqlite3 "DELETE FROM license_cache;"` then `python main.py activate-license license.lic`. |
| "Feature not licensed" | Feature codename not in the customer's tier | Verify with `python main.py license-features \| grep <codename>`. If absent, the tier does not include it; upgrade the tier. |
| "License file corrupted" | Truncated or modified JSON | Re-download the `.lic` file. Validate with `python -c "import json; json.load(open('license.lic'))"`. |
| "Trial already started on this host" | Machine fingerprint matches a previous trial | Trials are one per host. Purchase a paid license. |

---

## 6. User & Permission Management

### 6.1 Creating an Admin User

The first admin user is created from the command line:

```bash
sudo -u jtech /opt/jtech-tally-bridge/.venv/bin/python \
    /opt/jtech-tally-bridge/manage.py createsuperuser
```

The command prompts for username, email, and password. This user has full access to the Django admin at `/admin/` and to all API endpoints.

Subsequent admin users may be created via the API (admin-only):

```bash
curl -X POST https://tally.example.com/api/auth/register/ \
  -H "Authorization: Bearer <admin-jwt>" \
  -H "Content-Type: application/json" \
  -d '{"username":"alice","email":"alice@example.com","password":"...","role":"accountant"}'
```

### 6.2 Roles

Roles are defined in `core/module_permissions.py` and apply to the eleven modules listed below: `sync`, `vouchers`, `reports`, `exports`, `imports`, `license`, `webhooks`, `audit_log`, `settings`, `companies`, and `masters`. Each role is a bundle of default permission levels across these modules.

| Role | Description | Vouchers | Reports | License | Settings |
|------|-------------|----------|---------|---------|----------|
| `admin` | Full access; reserved for the system owner and senior IT staff. | edit | edit | admin | admin |
| `accountant` | Read and write vouchers; cannot change license or settings. | edit | edit | view | none |
| `approver` | Approve or reject vouchers in workflow; cannot create or edit. | view | edit | view | none |
| `viewer` | Read-only across all modules. | view | view | view | none |

### 6.3 Assigning a Role

A role is granted to a user with the `grant-role` command:

```bash
sudo -u jtech /opt/jtech-tally-bridge/.venv/bin/python \
    /opt/jtech-tally-bridge/main.py grant-role --role accountant --user alice
```

For per-module overrides (for example, granting a viewer write access to the reports module only), use the more granular `grant-permission` command:

```bash
sudo -u jtech /opt/jtech-tally-bridge/.venv/bin/python \
    /opt/jtech-tally-bridge/main.py grant-permission --user alice --module reports --level edit
```

Permission levels are `none`, `view`, `edit`, and `admin`.

### 6.4 Permission Matrix

To inspect the effective permission matrix for all users:

```bash
sudo -u jtech /opt/jtech-tally-bridge/.venv/bin/python \
    /opt/jtech-tally-bridge/main.py permission-matrix
```

The output is a table of users versus modules with the effective level in each cell. This is useful for compliance audits and for verifying that role changes propagated correctly.

---

## 7. Database Administration

### 7.1 Schema Versions

The application uses an internal schema versioning system. The current schema version is **v4**. Migrations are applied automatically on application startup by `storage/database.py`; no manual `migrate` command is required for SQLite.

To inspect the schema version:

```bash
sudo -u jtech sqlite3 /opt/jtech-tally-bridge/data/jtech_tally_bridge.sqlite3 \
    "SELECT * FROM schema_meta;"
```

Expected output:

```
1|version|4
2|upgraded_at|2025-01-15T10:30:00+00:00
```

If the schema version is older than expected after an upgrade, force a migration by restarting the service; the startup hook in `storage/database.py` will detect the version skew and apply the migration.

### 7.2 Backup

#### Manual backup

```bash
sudo -u jtech /opt/jtech-tally-bridge/.venv/bin/python \
    /opt/jtech-tally-bridge/main.py backup --output /backups --keep 30
```

The backup is created using SQLite's online backup API, which does not lock the source database. The backup is safe to run while the application is in use. The output is a compressed tar archive named `jtech_backup_YYYYMMDD_HHMMSS.sqlite3.tar.gz`. The `--keep 30` flag prunes the directory to retain only the 30 most recent backups.

#### Scheduled backup (cron)

Add the following to the `jtech` user's crontab (`sudo -u jtech crontab -e`):

```cron
# Daily 02:00 backup, keep 30 days
0 2 * * * cd /opt/jtech-tally-bridge && .venv/bin/python main.py backup --keep 30 >> /var/log/jtech-tally-bridge/backup.log 2>&1
```

#### Cloud backup

To push a backup to AWS S3 (requires `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, `AWS_S3_BUCKET`, `AWS_S3_REGION` in `.env.prod`):

```bash
sudo -u jtech /opt/jtech-tally-bridge/.venv/bin/python \
    /opt/jtech-tally-bridge/main.py cloud-backup aws_s3 \
    --file /backups/jtech_backup_2025-01-15_020000.sqlite3.tar.gz
```

List cloud backups:

```bash
sudo -u jtech /opt/jtech-tally-bridge/.venv/bin/python \
    /opt/jtech-tally-bridge/main.py cloud-list
```

#### Backup contents

A complete backup includes:

1. The SQLite database file (`jtech_tally_bridge.sqlite3`).
2. The RSA keypair (`keys/prod_private.pem`, `keys/prod_public.pem`). The private key is essential to issue renewals; the public key is essential to verify licenses.
3. The environment file (`.env.prod`) for forensic reconstruction. The `DJANGO_SECRET_KEY` and integration secrets inside this file are sensitive; store backups encrypted.
4. The `data/licenses/` directory containing all issued license files.

### 7.3 Restore

Restoring a backup replaces the live database. The procedure must be performed during a maintenance window.

```bash
# 1. Stop the services to release the SQLite file lock
sudo systemctl stop jtech-tally-bridge jtech-scheduler

# 2. Restore from the backup file
sudo -u jtech /opt/jtech-tally-bridge/.venv/bin/python \
    /opt/jtech-tally-bridge/main.py restore /backups/jtech_backup_2025-01-15_020000.sqlite3.tar.gz

# 3. The restore command creates an emergency pre-restore snapshot
#    at data/jtech_tally_bridge.pre_restore_YYYYMMDD_HHMMSS.sqlite3
#    Inspect it if needed.

# 4. Restart services
sudo systemctl start jtech-tally-bridge jtech-scheduler

# 5. Verify health
curl -sS http://localhost/api/health/
```

The `restore` command prompts for confirmation (`yes`) before overwriting. It always creates a pre-restore snapshot so that a mistaken restore can itself be rolled back.

### 7.4 Migration to PostgreSQL

For installations exceeding 100 companies or 1 million vouchers, migrate to PostgreSQL.

```bash
# 1. Install PostgreSQL and create the database
sudo apt-get install -y postgresql postgresql-contrib libpq-dev
sudo -u postgres createuser jtech --pwprompt
sudo -u postgres createdb jtech_tally_bridge --owner=jtech

# 2. Update .env.prod
# DATABASE_URL=postgres://jtech:password@127.0.0.1:5432/jtech_tally_bridge

# 3. Apply schema to PostgreSQL
sudo -u jtech /opt/jtech-tally-bridge/.venv/bin/python \
    /opt/jtech-tally-bridge/manage.py migrate

# 4. Import data from SQLite
sudo -u jtech /opt/jtech-tally-bridge/.venv/bin/python \
    /opt/jtech-tally-bridge/scripts/sqlite_to_pg.py \
    --sqlite /opt/jtech-tally-bridge/data/jtech_tally_bridge.sqlite3 \
    --postgres "postgres://jtech:password@127.0.0.1:5432/jtech_tally_bridge"

# 5. Restart services
sudo systemctl restart jtech-tally-bridge jtech-scheduler
```

After migration, retain the SQLite file as an additional backup for at least 90 days.

### 7.5 Vacuum and Optimise SQLite

For SQLite-backed installations, periodic maintenance keeps the database lean.

```bash
# Vacuum to reclaim free pages and defragment
sudo -u jtech sqlite3 /opt/jtech-tally-bridge/data/jtech_tally_bridge.sqlite3 "VACUUM;"

# Checkpoint the WAL to merge the write-ahead log into the main file
sudo -u jtech sqlite3 /opt/jtech-tally-bridge/data/jtech_tally_bridge.sqlite3 "PRAGMA wal_checkpoint(TRUNCATE);"

# Inspect integrity
sudo -u jtech sqlite3 /opt/jtech-tally-bridge/data/jtech_tally_bridge.sqlite3 "PRAGMA integrity_check;"
```

Recommended cadence:

- `VACUUM`: monthly, during a low-traffic window.
- `wal_checkpoint(TRUNCATE)`: weekly.
- `integrity_check`: monthly, after backups.

---

## 8. Monitoring & Logging

### 8.1 Log Locations

| Log file | Producer | Rotation |
|----------|----------|----------|
| `/var/log/jtech-tally-bridge/app.log` | Django application | 10 MB x 5 files (Python `RotatingFileHandler`) |
| `/var/log/jtech-tally-bridge/gunicorn_access.log` | gunicorn access log | Daily, 30 days retention (logrotate) |
| `/var/log/jtech-tally-bridge/gunicorn_error.log` | gunicorn error log | Daily, 30 days retention |
| `/var/log/nginx/jtech_access.log` | nginx access log | Daily, 30 days retention |
| `/var/log/nginx/jtech_error.log` | nginx error log | Daily, 30 days retention |
| `/var/log/jtech-tally-bridge/scheduler.log` | Background scheduler | 10 MB x 5 files |
| `/var/log/jtech-tally-bridge/backup.log` | Backup cron job | Append-only; prune manually |

Create the directory and assign ownership once during installation:

```bash
sudo mkdir -p /var/log/jtech-tally-bridge
sudo chown jtech:jtech /var/log/jtech-tally-bridge
sudo chmod 750 /var/log/jtech-tally-bridge
```

### 8.2 Log Levels

| Level | Use in production | Typical events |
|-------|-------------------|----------------|
| `DEBUG` | Never | Verbose request bodies, SQL queries. Use only during development. |
| `INFO` | Default | Sync runs, login events, license activations, report generation. |
| `WARNING` | Yes | License nearing expiry, TallyPrime retries, integration rate limits. |
| `ERROR` | Yes | Failed syncs, unhandled exceptions in integrations, OCR failures. |
| `CRITICAL` | Yes | Authentication floods, database corruption, disk full, scheduler crash. |

### 8.3 Systemd Journal

The systemd journal captures stdout/stderr from the service units. It is the fastest way to inspect live behaviour.

```bash
# Live tail of the web service
journalctl -u jtech-tally-bridge -f

# Last 100 lines of the scheduler
journalctl -u jtech-scheduler -n 100

# All events since one hour ago for both services
journalctl -u jtech-tally-bridge -u jtech-scheduler --since "1 hour ago"

# Filter by priority (ERROR and above)
journalctl -u jtech-tally-bridge -p err
```

### 8.4 Health Checks

#### API health

```bash
curl -sS http://localhost/api/health/
# Expect HTTP 200 with JSON: {"status":"ok","version":"1.0",...}
```

For an external monitoring system, wrap this in a script that returns non-zero on anything other than `200`:

```bash
#!/bin/bash
# /usr/local/bin/jtech_healthcheck
status=$(curl -sS -o /dev/null -w "%{http_code}" http://localhost/api/health/)
if [ "$status" != "200" ]; then
    echo "JTech API health check failed: HTTP $status"
    exit 2
fi
exit 0
```

#### Database health

Check that the scheduler is recording sync runs in the last hour:

```bash
sudo -u jtech sqlite3 /opt/jtech-tally-bridge/data/jtech_tally_bridge.sqlite3 \
    "SELECT count(*) FROM sync_runs WHERE created_at > datetime('now', '-1 hour');"
```

A count of zero when the scheduler is running indicates that the scheduler is not picking up work (verify with `systemctl status jtech-scheduler`).

#### TallyPrime connectivity

```bash
sudo -u jtech /opt/jtech-tally-bridge/.venv/bin/python \
    /opt/jtech-tally-bridge/main.py check-connection
```

The command attempts a lightweight `<ENVELOPE>` request to the TallyPrime host and reports latency and any HTTP errors.

### 8.5 Metrics (Prometheus + Grafana)

The optional `integration_grafana` feature exposes a Prometheus-format metrics endpoint at `/api/metrics/` via `django-prometheus`.

To enable:

1. Ensure `django-prometheus` is in `requirements.txt` and installed.
2. Add `prometheus` to `INSTALLED_APPS` and `PrometheusBeforeMiddleware` to `MIDDLEWARE` in `web/settings.py`.
3. Scrape the endpoint from Prometheus:

```yaml
# /etc/prometheus/prometheus.yml (excerpt)
scrape_configs:
  - job_name: 'jtech'
    metrics_path: '/api/metrics/'
    static_configs:
      - targets: ['localhost:8000']
```

Recommended Grafana dashboards:

- **Sync success rate**: `rate(sync_runs_total{status="success"}[5m]) / rate(sync_runs_total[5m])`
- **Voucher creation rate**: `rate(vouchers_created_total[5m])`
- **License activations**: `increase(license_activated_total[24h])`
- **API latency p95**: `histogram_quantile(0.95, rate(http_request_duration_seconds_bucket[5m]))`

### 8.6 Sentry Integration

To capture unhandled exceptions and slow transactions in production, configure Sentry.

```bash
# .env.prod
SENTRY_DSN=https://<public-key>@sentry.io/<project-id>
SENTRY_ENVIRONMENT=production
SENTRY_TRACES_SAMPLE_RATE=0.1   # 10% of transactions for performance monitoring
```

The Sentry SDK initialises early in `web/settings.py` if `SENTRY_DSN` is set. Verify by deliberately triggering an exception in a staging environment and confirming it appears in the Sentry dashboard.

---

## 9. Performance Tuning

### 9.1 gunicorn

- **Workers**: `(2 x CPU) + 1`. For an 8 vCPU server, use 17 workers.
- **Threads**: 2 for CPU-bound workloads; 4 for integration-heavy workloads. Threads within a worker share memory; raising the count reduces context-switch overhead for I/O-bound integrations.
- **Max requests**: 1000 with jitter 50. Recycles workers to release leaked memory in long-running integrations.

### 9.2 SQLite PRAGMAs

The application sets the following PRAGMAs on every connection. They can be overridden in `.env.prod` if required.

```sql
PRAGMA journal_mode = WAL;        -- concurrent readers, single writer
PRAGMA synchronous = NORMAL;      -- safe with WAL, much faster than FULL
PRAGMA cache_size = -64000;       -- 64 MB page cache per connection
PRAGMA foreign_keys = ON;
PRAGMA temp_store = MEMORY;
PRAGMA mmap_size = 268435456;     -- 256 MB memory-mapped I/O
```

### 9.3 nginx

- Enable gzip for JSON, CSS, JavaScript, and SVG.
- Set `keepalive 32` on the upstream block to reuse connections to gunicorn.
- Serve `/static/` directly from disk with a 30-day cache and `immutable` flag.
- Disable access logging on `/health/` to reduce log noise from monitoring probes.

### 9.4 Django cache

- **Single worker**: `CACHE_BACKEND=locmemcache` is sufficient.
- **Multiple workers**: use Redis to share the cache across workers. Set `CACHE_BACKEND=redis` and `REDIS_URL=redis://127.0.0.1:6379/0`.

### 9.5 API pagination

Default page size is 100 records. Maximum is 1000. Rate limits per tier are enforced at the application layer and at nginx via `limit_req`. For bulk export workloads, instruct users to use the `/api/exports/` endpoints which stream CSV or Excel rather than paginated JSON.

### 9.6 Background jobs

The scheduler handles the following recurring work:

- Incremental voucher sync (every 15 minutes per company).
- Compliance calendar evaluation (daily at 09:00 server time).
- Notification dispatch (continuous).
- License expiry warnings (daily).
- Trial expiry checks (daily).

If the scheduler falls behind, increase `RestartSec` tolerance and inspect `scheduler.log` for backpressure from slow TallyPrime hosts.

---

## 10. Security Hardening Checklist

The following checklist must be completed before exposing the application to the internet. Items marked **CRITICAL** are non-negotiable; an installation without them is considered out of compliance.

- [ ] **CRITICAL** Generate a strong `DJANGO_SECRET_KEY` (32+ random chars).
- [ ] **CRITICAL** Set `DJANGO_DEBUG=False` in `.env.prod`.
- [ ] **CRITICAL** Configure `DJANGO_ALLOWED_HOSTS` to specific FQDNs and IPs.
- [ ] **CRITICAL** Enable HTTPS via Let's Encrypt or a commercial certificate.
- [ ] Set `SECURE_SSL_REDIRECT=True`.
- [ ] Set `SECURE_HSTS_SECONDS=31536000`.
- [ ] Configure `CORS_ALLOWED_ORIGINS` to whitelist specific origins; do not use `*`.
- [ ] Generate a fresh RSA license keypair; do not reuse development keys in production.
- [ ] Restrict file permissions: `chmod 600 keys/*.pem .env.prod`, `chmod 750 /opt/jtech-tally-bridge`.
- [ ] Create a dedicated `jtech` user; never run the application as `root`.
- [ ] Configure the firewall (ufw): allow inbound 80 and 443 only; deny direct 8000.
      ```bash
      sudo ufw default deny incoming
      sudo ufw allow 22/tcp
      sudo ufw allow 80/tcp
      sudo ufw allow 443/tcp
      sudo ufw enable
      ```
- [ ] Enable fail2ban for SSH and for the Django admin login endpoint.
- [ ] Configure log rotation in `/etc/logrotate.d/jtech-tally-bridge`.
- [ ] Schedule daily backups with off-site replication (S3 or NFS).
- [ ] Disable unused integrations by removing their environment variables from `.env.prod` to prevent accidental misconfiguration.
- [ ] Set `JWT_ACCESS_TOKEN_LIFETIME_MINUTES=60`; do not lengthen this without a security review.
- [ ] Rotate the `DJANGO_SECRET_KEY` when an administrator with access departs the organisation. Note: rotation invalidates all active sessions.
- [ ] Enable `SECURE_PROXY_SSL_HEADER` only if nginx is trusted to set the header (it is in this deployment).
- [ ] Audit `user_permissions` quarterly for stale entries: `python main.py permission-matrix`.

---

## 11. Integration Setup (Admin Tasks)

Integrations are configured through environment variables. The application does not call any external service unless its variables are present and non-empty. To list the configuration status of every integration:

```bash
sudo -u jtech /opt/jtech-tally-bridge/.venv/bin/python \
    /opt/jtech-tally-bridge/main.py integration-status
```

The output is a table with one row per integration showing: name, status (`configured` or `not configured`), last sync timestamp, and last error message if any.

### 11.1 E-commerce

| Integration | Required env vars | Dry-run command |
|-------------|-------------------|-----------------|
| Flipkart | `FLIPKART_API_KEY`, `FLIPKART_API_SECRET`, `FLIPKART_SELLER_ID` | `python main.py ecommerce-sync flipkart --dry-run` |
| Meesho | `MEESHO_TOKEN`, `MEESHO_SELLER_ID` | `python main.py ecommerce-sync meesho --dry-run` |
| Snapdeal | `SNAPDEAL_API_KEY`, `SNAPDEAL_API_SECRET` | `python main.py ecommerce-sync snapdeal --dry-run` |
| IndiaMART | `INDIAMART_AUTH_KEY`, `INDIAMART_SELLER_ID` | `python main.py ecommerce-sync indiamart --dry-run` |
| TradeIndia | `TRADEINDIA_API_KEY`, `TRADEINDIA_SELLER_ID` | `python main.py ecommerce-sync tradeindart --dry-run` |
| Amazon | `AMAZON_SP_API_REFRESH_TOKEN`, `AMAZON_SP_API_CLIENT_ID`, `AMAZON_SP_API_CLIENT_SECRET`, `AMAZON_SP_API_REGION` | `python main.py ecommerce-sync amazon --dry-run` |

Common setup errors:

- **401 Unauthorized**: API key expired. Re-generate in the seller dashboard.
- **403 Forbidden**: IP not whitelisted. Add the bridge server's public IP to the marketplace's allowlist.
- **429 Too Many Requests**: Rate limit hit. Reduce sync frequency in the scheduler.

### 11.2 CRM

| Integration | Required env vars | Dry-run command |
|-------------|-------------------|-----------------|
| Zoho CRM | `ZOHO_CRM_CLIENT_ID`, `ZOHO_CRM_CLIENT_SECRET`, `ZOHO_CRM_REFRESH_TOKEN`, `ZOHO_CRM_DATA_CENTER` | `python main.py crm-sync zoho --dry-run` |
| Salesforce | `SALESFORCE_USERNAME`, `SALESFORCE_PASSWORD`, `SALESFORCE_SECURITY_TOKEN`, `SALESFORCE_CONSUMER_KEY`, `SALESFORCE_CONSUMER_SECRET` | `python main.py crm-sync salesforce --dry-run` |
| HubSpot | `HUBSPOT_API_KEY` (or `HUBSPOT_PRIVATE_APP_TOKEN`) | `python main.py crm-sync hubspot --dry-run` |
| Pipedrive | `PIPEDRIVE_API_TOKEN`, `PIPEDRIVE_COMPANY_DOMAIN` | `python main.py crm-sync pipedrive --dry-run` |

### 11.3 Communication

| Integration | Required env vars | Test command |
|-------------|-------------------|--------------|
| Telegram | `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID` | `python main.py notify telegram --message "test"` |
| MS Teams | `TEAMS_WEBHOOK_URL` | `python main.py notify teams --message "test"` |
| Slack | `SLACK_API_TOKEN`, `SLACK_CHANNEL` | `python main.py notify slack --message "test"` |
| Email (SMTP) | `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, `SMTP_FROM` | `python main.py notify email --to ops@example.com --message "test"` |

### 11.4 Banking

| Integration | Required env vars | Notes |
|-------------|-------------------|-------|
| RBI Account Aggregator | `RBI_AA_CLIENT_ID`, `RBI_AA_CLIENT_SECRET`, `RBI_AA_API_BASE` | Requires VCI registration with the AA. |
| HDFC | `HDFC_API_KEY`, `HDFC_CLIENT_ID`, `HDFC_API_BASE` | Corporate banking API access required. |
| ICICI | `ICICI_API_KEY`, `ICICI_CLIENT_ID`, `ICICI_API_BASE` | B2B Corporate Internet Banking access required. |

### 11.5 Payment

| Integration | Required env vars | Test command |
|-------------|-------------------|--------------|
| PhonePe | `PHONEPE_MERCHANT_ID`, `PHONEPE_SALT_KEY`, `PHONEPE_SALT_INDEX` | `python main.py payment-sync phonepe --dry-run` |
| Stripe | `STRIPE_API_KEY`, `STRIPE_WEBHOOK_SECRET` | `python main.py payment-sync stripe --dry-run` |
| Cashfree | `CASHFREE_APP_ID`, `CASHFREE_SECRET_KEY`, `CASHFREE_API_VERSION` | `python main.py payment-sync cashfree --dry-run` |

### 11.6 Cloud Storage

| Integration | Required env vars | Test command |
|-------------|-------------------|--------------|
| AWS S3 | `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, `AWS_S3_BUCKET`, `AWS_S3_REGION` | `python main.py cloud-list --provider aws_s3` |
| OneDrive | `ONEDRIVE_CLIENT_ID`, `ONEDRIVE_CLIENT_SECRET`, `ONEDRIVE_TENANT_ID`, `ONEDRIVE_REFRESH_TOKEN` | `python main.py cloud-list --provider onedrive` |
| Dropbox | `DROPBOX_ACCESS_TOKEN` | `python main.py cloud-list --provider dropbox` |

### 11.7 Government Portals

| Integration | Required env vars | Notes |
|-------------|-------------------|-------|
| GST portal | `GST_GSP_CODE`, `GST_GSP_API_KEY`, `GST_GSP_API_SECRET` | Requires an authorised GSP (GST Suvidha Provider). |
| Income Tax portal | `IT_PORTAL_USERNAME`, `IT_PORTAL_PASSWORD`, `IT_PORTAL_TAN` | TAN-registered entity credentials. |
| MCA portal | `MCA_USER_ID`, `MCA_PASSWORD` | For company filings (AOC-4, MGT-7, DPT-3). |
| EPFO | `EPFO_API_KEY`, `EPFO_ESTABLISHMENT_ID` | For PF returns. |

### 11.8 HR / Payroll

| Integration | Required env vars | Test command |
|-------------|-------------------|--------------|
| Keka | `KEKA_API_KEY`, `KEKA_COMPANY_ID` | `python main.py hr-sync keka --dry-run` |
| Zoho People | `ZOHO_PEOPLE_TOKEN`, `ZOHO_PEOPLE_COMPANY_ID` | `python main.py hr-sync zoho-people --dry-run` |
| GreytHR | `GREYTHR_API_KEY`, `GREYTHR_COMPANY_ID` | `python main.py hr-sync greythr --dry-run` |

### 11.9 Shipping

| Integration | Required env vars | Test command |
|-------------|-------------------|--------------|
| Delhivery | `DELHIVERY_TOKEN`, `DELHIVERY_CLIENT_ID` | `python main.py shipping-sync delhivery --dry-run` |
| BlueDart | `BLUEDART_LICENSE_KEY`, `BLUEDART_LOGIN_ID`, `BLUEDART_API_TYPE` | `python main.py shipping-sync bluedart --dry-run` |
| Ekart | `EKART_API_KEY`, `EKART_MERCHANT_ID` | `python main.py shipping-sync ekart --dry-run` |

### 11.10 Common setup errors and fixes

| Symptom | Cause | Fix |
|---------|-------|-----|
| Integration shown as "not configured" after env vars set | Service not restarted | `sudo systemctl restart jtech-tally-bridge jtech-scheduler` |
| `KeyError` in scheduler.log | Env var referenced in code but missing in `.env.prod` | Add the missing variable; restart scheduler |
| 401 / 403 from the third-party API | Credentials wrong or expired | Re-issue credentials in the third-party dashboard; update `.env.prod` |
| 429 Too Many Requests | Rate limit exceeded | Reduce sync frequency or batch size; contact the provider for a higher quota |
| SSL: CERTIFICATE_VERIFY_FAILED | Outdated CA bundle | `sudo apt-get install --reinstall ca-certificates && sudo update-ca-certificates` |

---

## 12. Compliance Calendar (Admin View)

The compliance calendar is computed by the scheduler daily at 09:00 server time. The administrator's role is to ensure that the scheduler is running, that notification integrations are configured (so alerts reach the right people), and that the calendar is reviewed when statutory dates change.

| Frequency | Return / Filing | Due date | Authority |
|-----------|-----------------|----------|-----------|
| Monthly | GSTR-1 | 11th of following month | GSTN |
| Monthly | GSTR-3B | 20th of following month | GSTN |
| Monthly | TDS deposit | 7th of following month | Income Tax |
| Monthly | PF return | 15th of following month | EPFO |
| Monthly | ESI return | 21st of following month | ESIC |
| Quarterly | TDS return 24Q (salary) | Last day of month following quarter end | Income Tax |
| Quarterly | TDS return 26Q (non-salary) | Last day of month following quarter end | Income Tax |
| Quarterly | TDS return 27Q | Last day of month following quarter end | Income Tax |
| Half-yearly | MSME-1 (unpaid dues) | January and July | MCA |
| Half-yearly | DPT-3 (deposits) | June 30 | MCA |
| Annual | GSTR-9 (annual return) | December 31 following FY | GSTN |
| Annual | GSTR-9C (reconciliation) | December 31 following FY | GSTN |
| Annual | AOC-4 (financials) | 30 days from AGM | MCA |
| Annual | MGT-7 (annual return) | 60 days from AGM | MCA |
| Annual | ITR (individual) | July 31 | Income Tax |
| Annual | ITR (corporate) | October 31 | Income Tax |

The scheduler reads this calendar from `compliance/calendar.py`. To override a due date for a specific client (for example, an extension granted by a circular), edit the `compliance_overrides` table:

```sql
INSERT INTO compliance_overrides (return_code, due_date, reason, valid_for_fy)
VALUES ('GSTR-3B', '2025-12-26', 'Extension per CBIC circular 232/2025', '2025-26');
```

---

## 13. Backup & Disaster Recovery

### 13.1 Objectives

| Objective | Target | Notes |
|-----------|--------|-------|
| Recovery Point Objective (RPO) | 24 hours | Daily 02:00 backup. |
| Recovery Time Objective (RTO) | 1 hour | Restore from backup, restart services, verify health. |
| Backup retention | 30 days hot, 12 months cold | Hot = local disk and S3 Standard; cold = S3 Glacier. |
| Restore drill cadence | Quarterly | Restore to a staging server; verify row counts and a sample report. |

### 13.2 Backup Strategy

1. **Daily SQLite backup at 02:00** via cron (section 7.2). Retains 30 days on local disk.
2. **Weekly full backup** every Sunday at 03:00. Includes the SQLite file, RSA keys, `.env.prod`, and `data/licenses/`. Pushed to S3 Standard.
3. **Monthly archive** on the 1st of each month at 04:00. Pushed to S3 Glacier for long-term retention (12 months).

### 13.3 Restore Drill

Quarterly, perform a full restore drill on a staging server:

1. Provision a staging server identical in size to production.
2. Install the application as in section 3.1 (steps 1-12).
3. Copy the latest weekly backup to staging.
4. Run `python main.py restore /path/to/backup.tar.gz`.
5. Verify row counts: `sqlite3 data/jtech.sqlite3 "SELECT count(*) FROM vouchers_cache;"`
6. Run a sample report: `python main.py trial-balance --from 2025-04-01 --to 2025-04-30`.
7. Document the restore time and any anomalies in the operations runbook.

### 13.4 Runbook

The restore procedure is documented in section 7.3. The runbook entry should also include:

- The on-call engineer's contact details.
- The location of the off-site backup credentials (AWS key, S3 bucket name).
- The DNS TTL value to lower during a failover (recommended 300 seconds).
- The estimated time to provision a replacement server (e.g. 30 minutes via cloud image).

---

## 14. Upgrades & Patching

### 14.1 Upgrade Procedure

1. **Check current version**:

   ```bash
   sudo -u jtech /opt/jtech-tally-bridge/.venv/bin/python \
       /opt/jtech-tally-bridge/main.py version
   # OR
   sudo -u jtech git -C /opt/jtech-tally-bridge rev-parse HEAD
   ```

2. **Schedule a maintenance window**. Inform users via the dashboard banner or via the configured notification integration at least 24 hours in advance.

3. **Take a pre-upgrade backup**:

   ```bash
   sudo -u jtech /opt/jtech-tally-bridge/.venv/bin/python \
       /opt/jtech-tally-bridge/main.py backup --output /backups/pre-upgrade --keep 5
   ```

4. **Pull the latest code**:

   ```bash
   sudo -u jtech git -C /opt/jtech-tally-bridge pull origin main
   # OR for a tagged release:
   sudo -u jtech git -C /opt/jtech-tally-bridge fetch --tags
   sudo -u jtech git -C /opt/jtech-tally-bridge checkout v1.1.0
   ```

5. **Update dependencies** (only if `requirements.txt` changed):

   ```bash
   sudo -u jtech /opt/jtech-tally-bridge/.venv/bin/pip install \
       -r /opt/jtech-tally-bridge/requirements.txt
   ```

6. **Run migrations** (the application auto-migrates SQLite on startup, but run explicitly to surface errors before traffic returns):

   ```bash
   sudo -u jtech /opt/jtech-tally-bridge/.venv/bin/python \
       /opt/jtech-tally-bridge/manage.py migrate
   ```

7. **Collect static files**:

   ```bash
   sudo -u jtech /opt/jtech-tally-bridge/.venv/bin/python \
       /opt/jtech-tally-bridge/manage.py collectstatic --noinput
   ```

8. **Restart services**:

   ```bash
   sudo systemctl restart jtech-tally-bridge jtech-scheduler
   sudo systemctl reload nginx
   ```

9. **Verify**:

   ```bash
   curl -sS http://localhost/api/health/
   sudo -u jtech /opt/jtech-tally-bridge/.venv/bin/python \
       /opt/jtech-tally-bridge/main.py version
   ```

10. **Smoke test** a few key flows: list companies, run a trial balance, trigger a sync, send a test notification.

### 14.2 Rollback

If the upgrade introduces a regression:

```bash
sudo systemctl stop jtech-tally-bridge jtech-scheduler

# Roll back the code
sudo -u jtech git -C /opt/jtech-tally-bridge checkout <previous-tag-or-commit>

# Roll back the database from the pre-upgrade backup
sudo -u jtech /opt/jtech-tally-bridge/.venv/bin/python \
    /opt/jtech-tally-bridge/main.py restore /backups/pre-upgrade/jtech_backup_*.tar.gz

# Restart services
sudo systemctl start jtech-tally-bridge jtech-scheduler
```

Rollback is supported within the same major version. Cross-major-version rollbacks (e.g. v2 to v1) are not supported because the v2 schema may have irreversible migrations; consult the release notes before any major upgrade.

---

## 15. Troubleshooting Runbook

### 15.1 Service Will Not Start

```bash
sudo systemctl status jtech-tally-bridge
sudo journalctl -u jtech-tally-bridge -n 100 --no-pager
```

Common causes:

| Symptom in log | Cause | Fix |
|----------------|-------|-----|
| `FileNotFoundError: .env.prod` | Environment file missing or not readable | `sudo chown jtech:jtech .env.prod && sudo chmod 600 .env.prod` |
| `OperationalError: database is locked` | Another process holds an exclusive lock | Stop the scheduler, restart the web service, then restart the scheduler |
| `ImproperlyConfigured: DJANGO_SECRET_KEY` | Secret key still set to the example value | Generate a strong key per section 4.1 |
| `Permission denied: data/jtech.sqlite3` | Wrong ownership | `sudo chown -R jtech:jtech /opt/jtech-tally-bridge/data` |

### 15.2 TallyPrime Connection Refused

```bash
# 1. Verify TallyPrime is reachable from the bridge server
curl -v http://<tally-host>:9000

# 2. Verify the gateway is enabled in TallyPrime
#    TallyPrime > Gateway of Tally > Configure > Data Configuration
#    Ensure "Client/Server configuration" port is 9000 and "TallyPrime as Server" is Yes

# 3. Open the firewall on the TallyPrime host (Windows Defender or netsh)
#    netsh advfirewall firewall add rule name="Tally HTTP" dir=in action=allow protocol=TCP localport=9000

# 4. Test from the bridge
sudo -u jtech /opt/jtech-tally-bridge/.venv/bin/python \
    /opt/jtech-tally-bridge/main.py check-connection
```

If the curl returns `Connection refused`, TallyPrime is not listening on port 9000 (gateway disabled or different port). If it returns `Connection timed out`, a firewall is dropping the packets.

### 15.3 OCR (Tesseract) Not Working

```bash
# 1. Install system packages
sudo apt-get install -y tesseract-ocr tesseract-ocr-hin tesseract-ocr-eng

# 2. Install Python dependencies (should be in requirements.txt)
sudo -u jtech /opt/jtech-tally-bridge/.venv/bin/pip install pytesseract pillow PyMuPDF

# 3. Verify Tesseract is on PATH
which tesseract
tesseract --version

# 4. Verify the Python wrapper can find it
sudo -u jtech /opt/jtech-tally-bridge/.venv/bin/python -c \
    "from ai.ocr_tally_write import is_ocr_available; print(is_ocr_available())"
# Expect: True
```

Common causes:

- Tesseract not installed at the system level.
- `tesseract` not on the `PATH` of the `jtech` user (systemd units inherit a minimal PATH; add `/usr/bin` explicitly if needed).
- Hindi language pack missing for Hindi-language bills.

### 15.4 License Activation Fails

```bash
# 1. Validate the JSON
python -c "import json; json.load(open('license.lic'))"

# 2. Verify the public key matches the issuer
sudo -u jtech /opt/jtech-tally-bridge/.venv/bin/python \
    /opt/jtech-tally-bridge/main.py license-info
# Compare the "issuer key fingerprint" with the one published by the issuer

# 3. Clear the cache and re-activate
sudo -u jtech sqlite3 /opt/jtech-tally-bridge/data/jtech_tally_bridge.sqlite3 \
    "DELETE FROM license_cache;"
sudo -u jtech /opt/jtech-tally-bridge/.venv/bin/python \
    /opt/jtech-tally-bridge/main.py activate-license license.lic
```

### 15.5 API Returns 403 (Feature Not Licensed)

```bash
# 1. Check the current tier
sudo -u jtech /opt/jtech-tally-bridge/.venv/bin/python \
    /opt/jtech-tally-bridge/main.py license-info

# 2. Verify the feature is in the tier
sudo -u jtech /opt/jtech-tally-bridge/.venv/bin/python \
    /opt/jtech-tally-bridge/main.py license-features | grep <feature_codename>

# 3. If absent, generate and activate a higher-tier license (section 5.1, 5.2)
```

### 15.6 Slow Sync (Vouchers)

```bash
# 1. Check the voucher cache size
sudo -u jtech sqlite3 /opt/jtech-tally-bridge/data/jtech_tally_bridge.sqlite3 \
    "SELECT count(*) FROM vouchers_cache;"

# 2. Run an incremental sync instead of a full sync
sudo -u jtech /opt/jtech-tally-bridge/.venv/bin/python \
    /opt/jtech-tally-bridge/main.py sync-vouchers --incremental

# 3. Vacuum the database to defragment
sudo -u jtech sqlite3 /opt/jtech-tally-bridge/data/jtech_tally_bridge.sqlite3 "VACUUM;"

# 4. If the cache exceeds 1 million vouchers, consider PostgreSQL migration (section 7.4)
```

### 15.7 Disk Full

```bash
# 1. Inspect disk usage
df -h /opt/jtech-tally-bridge
du -sh /opt/jtech-tally-bridge/data/*
du -sh /var/log/jtech-tally-bridge

# 2. Delete old backups
find /backups -mtime +30 -delete

# 3. Delete old logs (after confirming they are not needed)
find /var/log/jtech-tally-bridge -mtime +30 -delete

# 4. Check the SQLite file size
du -sh /opt/jtech-tally-bridge/data/jtech_tally_bridge.sqlite3

# 5. If the database is large, vacuum it (section 7.5) and consider migrating to PostgreSQL
```

### 15.8 Other Common Issues

| Symptom | Likely cause | Remedy |
|---------|--------------|--------|
| Login returns 401 with `Token is expired` | JWT access token lifetime elapsed | Client must refresh using the refresh token; no admin action |
| Web dashboard shows stale data | Browser cache | Hard refresh (Ctrl+Shift+R) or clear Django cache |
| Scheduler not running jobs | `jtech-scheduler.service` stopped | `sudo systemctl start jtech-scheduler` and inspect `journalctl -u jtech-scheduler` |
| Notifications not delivered | Integration env vars missing or expired | Run `python main.py integration-status` |

---

## 16. Runbook: Common Operations

### 16.1 Add a New Customer (CA Firm Workflow)

1. Confirm the customer's tier (Pro, Business, or Enterprise) and the number of companies.
2. Generate a license: `python scripts/issue_license.py --customer "..." --email "..." --tier business --duration-days 365`.
3. Deliver the `.lic` file to the customer securely (encrypted email or SFTP).
4. The customer installs the application (section 3) and runs `python main.py activate-license /path/to/license.lic`.
5. Verify activation by asking the customer to run `python main.py license-info` and share the output.
6. Record the customer in the internal CRM with the license ID, expiry date, and renewal reminder date.

### 16.2 Re-enable Expired Customer After Payment

1. Generate a new license with `--duration-days` covering the paid period (and possibly back-dated start).
2. Deliver to the customer.
3. The customer runs `activate-license` again. The new license replaces the expired entry in `license_cache`.
4. If the grace period has already elapsed and the customer's data is intact, no further action is needed. The customer's vouchers, ledgers, and audit trail are preserved across the Free-tier fallback.

### 16.3 Move Installation to a New Server

1. On the old server, stop services and take a final backup (section 7.2).
2. Transfer the backup tarball to the new server (SFTP or S3).
3. Install the application on the new server (section 3.1, steps 1-9).
4. Restore the backup (section 7.3).
5. Update DNS to point at the new server's IP (lower TTL beforehand to speed propagation).
6. Start services on the new server and verify health.
7. Decommission the old server only after 7 days of clean operation on the new server.

### 16.4 Split Installation for Two Separate Companies

This scenario arises when a single installation was used by two related companies and they now need to separate their data.

1. Take a backup of the original installation.
2. Provision two new installations (or reuse the original for one company).
3. Restore the backup onto both installations.
4. On installation A, delete companies belonging to company B:
   ```bash
   sudo -u jtech sqlite3 data/jtech_tally_bridge.sqlite3 \
       "DELETE FROM companies WHERE id IN (<ids-for-company-b>);"
   ```
5. On installation B, delete companies belonging to company A (symmetric).
6. Restart services on both installations and verify.
7. Issue separate licenses if the original license covered both companies.

### 16.5 Audit Trail Export for Compliance Audit

```bash
sudo -u jtech /opt/jtech-tally-bridge/.venv/bin/python \
    /opt/jtech-tally-bridge/main.py edit-log \
    --from 2025-04-01 --to 2026-03-31 \
    --format csv --output /tmp/audit_2025-26.csv
```

The export contains every edit event with user, timestamp, voucher ID, field changed, old value, new value, and IP address. It satisfies the audit trail requirement of the Companies (Accounts and Records) Rules, 2014.

### 16.6 Bulk Delete Test Data

For installations that were used for testing before go-live:

```bash
# WARNING: irreversible. Take a backup first.
sudo systemctl stop jtech-tally-bridge jtech-scheduler
sudo -u jtech sqlite3 data/jtech_tally_bridge.sqlite3 "
    DELETE FROM vouchers_cache;
    DELETE FROM sync_runs;
    DELETE FROM sync_state;
    VACUUM;
"
sudo systemctl start jtech-tally-bridge jtech-scheduler
```

Masters (companies, ledgers, stock items) are preserved because they originate from TallyPrime and will be re-fetched on the next sync.

### 16.7 Reset Admin Password

```bash
sudo -u jtech /opt/jtech-tally-bridge/.venv/bin/python \
    /opt/jtech-tally-bridge/manage.py changepassword <admin-username>
```

If the username is unknown:

```bash
sudo -u jtech /opt/jtech-tally-bridge/.venv/bin/python \
    /opt/jtech-tally-bridge/manage.py shell -c \
    "from django.contrib.auth.models import User; print([u.username for u in User.objects.filter(is_superuser=True)])"
```

---

## 17. Compliance & Privacy

### 17.1 Data Residency

All customer data resides on the customer's own server. The application does not transmit financial data to any external service unless an integration is explicitly configured and enabled. The default installation has zero outbound data flows other than OS package updates and (optionally) Let's Encrypt certificate renewal.

### 17.2 Statutory Records

Indian financial regulations require that certain records be retained for specific periods. The application enforces these retention rules at the storage layer.

| Record type | Retention period | Authority |
|-------------|------------------|-----------|
| Vouchers (sales, purchase, payment, receipt, journal) | Permanent (8 financial years minimum) | Income Tax Act, 1961 sec. 44AA; Companies Act, 2013 sec. 128 |
| Audit trail (edit log) | 7 years from the end of the financial year | Companies (Accounts and Records) Rules, 2014 |
| Edit log of accounting software | 3 years from the end of the financial year | Rule 8A |
| Bank statements | 8 years | RBI / Income Tax |
| GST returns and invoices | 6 years from the due date of filing | CGST Act, 2017 sec. 36 |

### 17.3 Right to be Forgotten

The right to be forgotten under the GDPR and the Digital Personal Data Protection Act, 2023 does not apply to financial records that are subject to statutory retention. The application will refuse deletion requests for vouchers within the retention window.

### 17.4 Backup Encryption

Backups contain the `DJANGO_SECRET_KEY`, integration API keys, and the RSA private key. Encrypt backups at rest using symmetric GPG before transferring to off-site storage.

```bash
gpg --symmetric --cipher-algo AES256 \
    --output /backups/jtech_backup_2025-01-15.tar.gz.gpg \
    /backups/jtech_backup_2025-01-15.tar.gz
```

Store the GPG passphrase in a password manager or KMS, not alongside the encrypted file.

### 17.5 GDPR and the IT Act, 2000

Although the application is on-premises and primarily subject to Indian law, the administrator should be aware of the following:

- The Information Technology Act, 2000 (and the 2011 Rules) mandate reasonable security practices for handling sensitive personal data. The security checklist in section 10 satisfies these requirements.
- If the installation serves users in the European Union, the GDPR applies to those users' personal data (e.g., username, email). Ensure that the audit trail records consent and that data subject access requests can be fulfilled from the edit log export.

---

## 18. Support Escalation

### 18.1 Diagnostic Bundle

Before contacting support, the administrator should generate a diagnostic bundle. The bundle contains logs, configuration (with secrets redacted), and environment information.

```bash
sudo -u jtech /opt/jtech-tally-bridge/.venv/bin/python \
    /opt/jtech-tally-bridge/main.py support-diagnostic
```

The command writes a tarball to `data/diagnostics/jtech_diagnostic_YYYYMMDD_HHMMSS.tar.gz`. The bundle includes:

- The last 1000 lines of `app.log`, `gunicorn_error.log`, and `scheduler.log`.
- A sanitised copy of `.env.prod` with all secret values replaced by `<redacted>`.
- The output of `license-info`, `integration-status`, and `version`.
- The schema version and table row counts.
- System information: OS, Python version, installed packages.

### 18.2 Support Tiers

| Tier | Channel | Response time | Available to |
|------|---------|---------------|--------------|
| Tier 1 | Self-service: User Manual, Administrator Manual, FAQ | Immediate | All |
| Tier 2 | Email `support@jtech-tally-bridge.example.com` with the diagnostic bundle attached | 24 hours (business days) | Pro and above |
| Tier 3 | Phone + remote screen-share | 4 hours | Enterprise only |

### 18.3 Severity Levels

| Severity | Definition | Target resolution |
|----------|------------|-------------------|
| P1 | Production down: API unreachable, data loss in progress, security breach | 4 hours (Enterprise) / 8 hours (others) |
| P2 | Feature broken: sync failing, OCR down, integration broken | 24 hours (Enterprise) / 48 hours (others) |
| P3 | How-to: configuration question, usage clarification | 72 hours |
| P4 | Enhancement: feature request, documentation improvement | Next release |

### 18.4 SLA Summary

| Severity | Enterprise | Pro / Business |
|----------|------------|----------------|
| P1 | 4 hours | 8 hours |
| P2 | 24 hours | 48 hours |
| P3 | 72 hours | 72 hours |
| P4 | Next release | Next release |

---

## 19. Appendix

### Appendix A. Complete Environment Variable Reference

The following is the complete list of environment variables read by the application. Variables marked with an asterisk (`*`) are required in production.

#### Application

```
DJANGO_SECRET_KEY*              # 50+ random URL-safe characters
DJANGO_DEBUG*                   # False in production
DJANGO_ALLOWED_HOSTS*           # comma-separated FQDNs and IPs
DJANGO_SETTINGS_MODULE          # web.settings (default)
LOG_LEVEL                       # INFO (default)
LOG_FILE                        # data/jtech_tally_bridge.log (default)
```

#### TallyPrime

```
TALLY_PROFILE*                  # manual
TALLY_HOST*                     # IP or hostname
TALLY_PORT                      # 9000 (default)
TALLY_TIMEOUT                   # 60 (default)
```

#### Storage

```
DATABASE_PATH                   # data/jtech_tally_bridge.sqlite3
DATABASE_URL                    # postgres://... (optional, for PostgreSQL)
OUTPUT_DIR                      # data
EXPORTS_DIR                     # data/exports
```

#### Authentication

```
JWT_ACCESS_TOKEN_LIFETIME_MINUTES    # 60 (default)
JWT_REFRESH_TOKEN_LIFETIME_DAYS      # 7 (default)
JTECH_LICENSE_PUBLIC_KEY_PATH        # keys/prod_public.pem
```

#### Web security

```
CORS_ALLOWED_ORIGINS            # comma-separated https origins
SECURE_SSL_REDIRECT             # True
SECURE_HSTS_SECONDS             # 31536000
SESSION_COOKIE_SECURE           # True
CSRF_COOKIE_SECURE              # True
SECURE_PROXY_SSL_HEADER         # HTTP_X_FORWARDED_PROTO
```

#### Gunicorn

```
GUNICORN_WORKERS                # (2 x CPU) + 1
GUNICORN_THREADS                # 2 or 4
GUNICORN_BIND                   # 127.0.0.1:8000
GUNICORN_TIMEOUT                # 60 or 120
GUNICORN_GRACEFUL_TIMEOUT       # 30
GUNICORN_LOG_LEVEL              # info
```

#### E-commerce integrations

```
FLIPKART_API_KEY, FLIPKART_API_SECRET, FLIPKART_SELLER_ID
MEESHO_TOKEN, MEESHO_SELLER_ID
SNAPDEAL_API_KEY, SNAPDEAL_API_SECRET
INDIAMART_AUTH_KEY, INDIAMART_SELLER_ID
TRADEINDIA_API_KEY, TRADEINDIA_SELLER_ID
AMAZON_SP_API_REFRESH_TOKEN, AMAZON_SP_API_CLIENT_ID, AMAZON_SP_API_CLIENT_SECRET, AMAZON_SP_API_REGION
```

#### CRM integrations

```
ZOHO_CRM_CLIENT_ID, ZOHO_CRM_CLIENT_SECRET, ZOHO_CRM_REFRESH_TOKEN, ZOHO_CRM_DATA_CENTER
SALESFORCE_USERNAME, SALESFORCE_PASSWORD, SALESFORCE_SECURITY_TOKEN, SALESFORCE_CONSUMER_KEY, SALESFORCE_CONSUMER_SECRET
HUBSPOT_API_KEY, HUBSPOT_PRIVATE_APP_TOKEN
PIPEDRIVE_API_TOKEN, PIPEDRIVE_COMPANY_DOMAIN
```

#### Communication integrations

```
TELEGRAM_BOT_TOKEN, TELEGRAM_CHAT_ID
TEAMS_WEBHOOK_URL
SLACK_API_TOKEN, SLACK_CHANNEL
WHATSAPP_API_KEY, WHATSAPP_PHONE_NUMBER_ID
SMTP_HOST, SMTP_PORT, SMTP_USER, SMTP_PASSWORD, SMTP_FROM, SMTP_USE_TLS
```

#### Banking integrations

```
RBI_AA_CLIENT_ID, RBI_AA_CLIENT_SECRET, RBI_AA_API_BASE
HDFC_API_KEY, HDFC_CLIENT_ID, HDFC_API_BASE
ICICI_API_KEY, ICICI_CLIENT_ID, ICICI_API_BASE
```

#### Payment integrations

```
PHONEPE_MERCHANT_ID, PHONEPE_SALT_KEY, PHONEPE_SALT_INDEX
STRIPE_API_KEY, STRIPE_WEBHOOK_SECRET
CASHFREE_APP_ID, CASHFREE_SECRET_KEY, CASHFREE_API_VERSION
RAZORPAY_KEY_ID, RAZORPAY_KEY_SECRET
PAYTM_MERCHANT_ID, PAYTM_MERCHANT_KEY
```

#### Cloud storage integrations

```
AWS_ACCESS_KEY_ID, AWS_SECRET_ACCESS_KEY, AWS_S3_BUCKET, AWS_S3_REGION
ONEDRIVE_CLIENT_ID, ONEDRIVE_CLIENT_SECRET, ONEDRIVE_TENANT_ID, ONEDRIVE_REFRESH_TOKEN
DROPBOX_ACCESS_TOKEN
GOOGLE_DRIVE_CLIENT_ID, GOOGLE_DRIVE_CLIENT_SECRET, GOOGLE_DRIVE_REFRESH_TOKEN
```

#### Government portal integrations

```
GST_GSP_CODE, GST_GSP_API_KEY, GST_GSP_API_SECRET
IT_PORTAL_USERNAME, IT_PORTAL_PASSWORD, IT_PORTAL_TAN
MCA_USER_ID, MCA_PASSWORD
EPFO_API_KEY, EPFO_ESTABLISHMENT_ID
```

#### HR / Payroll integrations

```
KEKA_API_KEY, KEKA_COMPANY_ID
ZOHO_PEOPLE_TOKEN, ZOHO_PEOPLE_COMPANY_ID
GREYTHR_API_KEY, GREYTHR_COMPANY_ID
```

#### Shipping integrations

```
DELHIVERY_TOKEN, DELHIVERY_CLIENT_ID
BLUEDART_LICENSE_KEY, BLUEDART_LOGIN_ID, BLUEDART_API_TYPE
EKART_API_KEY, EKART_MERCHANT_ID
```

#### Observability

```
SENTRY_DSN, SENTRY_ENVIRONMENT, SENTRY_TRACES_SAMPLE_RATE
```

#### BI tools

```
METABASE_SITE_URL, METABASE_API_KEY
POWERBI_CLIENT_ID, POWERBI_CLIENT_SECRET, POWERBI_TENANT_ID, POWERBI_WORKSPACE_ID
```

### Appendix B. Log File Locations

| File | Owner | Producer |
|------|-------|----------|
| `/var/log/jtech-tally-bridge/app.log` | `jtech:jtech` | Django `RotatingFileHandler` |
| `/var/log/jtech-tally-bridge/gunicorn_access.log` | `jtech:jtech` | gunicorn |
| `/var/log/jtech-tally-bridge/gunicorn_error.log` | `jtech:jtech` | gunicorn |
| `/var/log/jtech-tally-bridge/scheduler.log` | `jtech:jtech` | Scheduler `RotatingFileHandler` |
| `/var/log/jtech-tally-bridge/backup.log` | `jtech:jtech` | Cron job redirect |
| `/var/log/nginx/jtech_access.log` | `www-data:adm` | nginx |
| `/var/log/nginx/jtech_error.log` | `www-data:adm` | nginx |
| `/var/log/syslog` (excerpt) | `syslog:adm` | systemd journal passthrough |
| `/opt/jtech-tally-bridge/data/diagnostics/*.tar.gz` | `jtech:jtech` | `support-diagnostic` command |

### Appendix C. Cron Job Examples

Edit the `jtech` user's crontab with `sudo -u jtech crontab -e`.

```cron
# Daily SQLite backup at 02:00, retain 30 days
0 2 * * * cd /opt/jtech-tally-bridge && .venv/bin/python main.py backup --keep 30 >> /var/log/jtech-tally-bridge/backup.log 2>&1

# Weekly full backup to S3 on Sundays at 03:00
0 3 * * 0 cd /opt/jtech-tally-bridge && .venv/bin/python main.py backup --output /tmp/weekly && .venv/bin/python main.py cloud-backup aws_s3 --file /tmp/weekly/jtech_backup_*.tar.gz >> /var/log/jtech-tally-bridge/backup.log 2>&1

# Monthly SQLite vacuum on the 1st at 04:00
0 4 1 * * sqlite3 /opt/jtech-tally-bridge/data/jtech_tally_bridge.sqlite3 "VACUUM;" >> /var/log/jtech-tally-bridge/maintenance.log 2>&1

# Daily license expiry check at 08:55 (before the 09:00 scheduler pass)
55 8 * * * cd /opt/jtech-tally-bridge && .venv/bin/python main.py license-info | grep -i "expir" >> /var/log/jtech-tally-bridge/license.log 2>&1

# Daily disk usage check at 06:00
0 6 * * * df -h /opt/jtech-tally-bridge | tail -1 >> /var/log/jtech-tally-bridge/disk.log
```

### Appendix D. systemd Service File Templates

The full content of the two systemd units is reproduced in section 4.4. Save them as `/etc/systemd/system/jtech-tally-bridge.service` and `/etc/systemd/system/jtech-scheduler.service` respectively, then:

```bash
sudo systemctl daemon-reload
sudo systemctl enable jtech-tally-bridge jtech-scheduler
sudo systemctl start jtech-tally-bridge jtech-scheduler
```

### Appendix E. nginx Configuration Template

The full nginx configuration is reproduced in section 4.3. Save it as `/etc/nginx/sites-available/jtech` (Debian/Ubuntu) or `/etc/nginx/conf.d/jtech.conf` (RHEL), then:

```bash
sudo ln -sf /etc/nginx/sites-available/jtech /etc/nginx/sites-enabled/jtech
sudo nginx -t
sudo systemctl reload nginx
```

### Appendix F. Backup Script Template

The application ships with `scripts/backup.py`, which is invoked by `main.py backup`. The script performs the following:

1. Connects to the live SQLite database using the online backup API (no lock).
2. Writes the backup to `data/backups/jtech_backup_YYYYMMDD_HHMMSS.sqlite3`.
3. Compresses with `tar.gz` and removes the uncompressed file.
4. Prunes the directory to retain only the most recent N backups (default 7).
5. Logs the result to the application logger.

For a custom off-site copy, wrap the script:

```bash
#!/bin/bash
# /usr/local/bin/jtech_backup_offsite.sh
set -euo pipefail

BACKUP_DIR=/backups
REMOTE=s3://jtech-backups/$(date +%Y/%m/)
KEEP=30

cd /opt/jtech-tally-bridge
sudo -u jtech .venv/bin/python main.py backup --output "$BACKUP_DIR" --keep "$KEEP"

LATEST=$(ls -t "$BACKUP_DIR"/jtech_backup_*.tar.gz | head -1)
aws s3 cp "$LATEST" "$REMOTE" --sse AES256

echo "Off-site backup complete: $LATEST -> $REMOTE"
```

Add to root's crontab (not `jtech`'s, since the `aws` CLI may need root credentials):

```cron
0 3 * * 0 /usr/local/bin/jtech_backup_offsite.sh >> /var/log/jtech-tally-bridge/offsite.log 2>&1
```

### Appendix G. Restore Script Template

The application's `main.py restore` command handles the core restore. The following wrapper automates the full maintenance-window procedure:

```bash
#!/bin/bash
# /usr/local/bin/jtech_restore.sh
set -euo pipefail

BACKUP_FILE=${1:?Usage: jtech_restore.sh <backup.tar.gz>}

echo "Stopping services..."
sudo systemctl stop jtech-tally-bridge jtech-scheduler

echo "Restoring from $BACKUP_FILE..."
sudo -u jtech /opt/jtech-tally-bridge/.venv/bin/python \
    /opt/jtech-tally-bridge/main.py restore "$BACKUP_FILE"

echo "Starting services..."
sudo systemctl start jtech-tally-bridge jtech-scheduler

sleep 5
echo "Health check:"
curl -sS http://localhost/api/health/
echo
echo "Restore complete."
```

Usage:

```bash
sudo /usr/local/bin/jtech_restore.sh /backups/jtech_backup_2025-01-15_020000.sqlite3.tar.gz
```

---

End of Administrator Manual
