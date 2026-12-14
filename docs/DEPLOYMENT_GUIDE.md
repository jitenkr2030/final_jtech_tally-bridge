# JTech Tally Bridge - Deployment Guide

**Version:** 1.0
**Audience:** System administrators performing the first production deployment of JTech Tally Bridge.
**Product:** JTech Tally Bridge - accounting integration engine for TallyPrime (Django REST + SQLite, gunicorn + nginx + systemd, 5 freemium tiers, 30+ third-party integrations).
**Deployment models:** bare-metal / VM (systemd) or Docker Compose.
**Last updated:** 2025

---

## How to Use This Guide

This guide is a step-by-step procedure. It is intentionally more hands-on than the **Administrator Manual**, which is a reference. If you are deploying for the first time, follow the sections in order:

1. Work through the **Pre-Deployment Checklist** (Section 1) until every item is satisfied.
2. Choose one of the three install paths:
   - **Quick Deploy** (Section 2) - 30 minutes, fastest path, suitable for proof-of-concept or single-SME installs.
   - **Standard Deploy** (Section 3) - 1 to 2 hours, production recommended, includes SSL, firewall, fail2ban, log rotation, backups.
   - **Docker Deploy** (Section 4) - containerised, suitable when an orchestrator or container registry is already in use.
3. Complete **Post-Install Configuration** (Section 5) before declaring the deployment live.
4. Run the **Verification Smoke Tests** (Section 9) and tick off the **Printable Checklist** (Appendix C).

Commands are shown in fenced code blocks. Expected output is shown indented beneath each command where it aids verification. Replace placeholder values such as `jtech.yourdomain.com`, `203.0.113.10`, and license file paths with your own.

---

## Table of Contents

1. [Pre-Deployment Checklist](#1-pre-deployment-checklist)
2. [Quick Deploy (30 Minutes)](#2-quick-deploy-30-minutes)
3. [Standard Deploy (1-2 Hours)](#3-standard-deploy-1-2-hours)
4. [Docker Deploy](#4-docker-deploy)
5. [Post-Install Configuration](#5-post-install-configuration)
6. [SSL/TLS Configuration](#6-ssltls-configuration)
7. [Firewall Configuration](#7-firewall-configuration)
8. [Service Management Commands](#8-service-management-commands)
9. [Verification Smoke Tests](#9-verification-smoke-tests)
10. [First-Day Operations](#10-first-day-operations)
11. [Rollback Procedure](#11-rollback-procedure)
12. [Common Deployment Issues and Fixes](#12-common-deployment-issues-and-fixes)
13. [Production Hardening Post-Deploy](#13-production-hardening-post-deploy)
14. [Multi-Tenant / Multi-Company Deploy Notes](#14-multi-tenant--multi-company-deploy-notes)
15. [Appendix A: Bootstrap Script](#appendix-a-bootstrap-script)
16. [Appendix B: Sample .env.prod](#appendix-b-sample-envprod)
17. [Appendix C: Deployment Checklist (Printable)](#appendix-c-deployment-checklist-printable)

---

## 1. Pre-Deployment Checklist

Complete every item in this section before beginning the install. Skipping any item will cause a failure downstream that is more expensive to remediate under deployment pressure.

### 1.1 Server Sizing

| Configuration | vCPU | RAM | Disk | Target workload |
|---------------|------|-----|------|-----------------|
| Minimum | 2 | 4 GB | 20 GB HDD | SME with up to 5 TallyPrime companies, single concurrent user, no OCR-heavy workflows. |
| Recommended | 4 | 8 GB | 50 GB SSD | CA firm or mid-size finance team with up to 50 client companies, 5 concurrent users, OCR scanning, GST filing, and 5-10 integrations enabled. |
| Enterprise | 8 | 16 GB | 100 GB SSD | 100+ companies, multi-branch, high API traffic, full integration suite, multi-region compliance. |

Disk usage scales with the number of cached vouchers. A single SME with five years of history typically occupies 200-600 MB of SQLite. A CA firm with 50 clients at similar depth occupies 5-15 GB. Plan for at least 30 percent headroom for backups, exports, and log rotation.

### 1.2 Operating System

Use an LTS release only. Non-LTS releases are not supported in production.

| Distribution | Version | Status |
|--------------|---------|--------|
| Ubuntu | 22.04 LTS (Jammy) | Primary test platform. |
| Ubuntu | 24.04 LTS (Noble) | Supported; Python 3.12 is the default. |
| RHEL | 9 (Plow) | Supported; enable EPEL and CodeReady Builder repositories. |
| Debian | 12 (Bookworm) | Supported. |

### 1.3 Python Runtime

Python 3.11 or 3.12 is required. Python 3.13 is not yet supported because the Tesseract OCR bindings and several ML dependencies are not stable on 3.13 across all distros.

```bash
python3 --version
# expected: Python 3.11.x or Python 3.12.x
```

### 1.4 TallyPrime Reachability

The TallyPrime host must be reachable from the JTech server on TCP port 9000 (the default TallyPrime XML/HTTP gateway port). Verify with `nc` before continuing:

```bash
nc -zv 192.168.1.50 9000
# expected: Connection to 192.168.1.50 9000 port [tcp/*] succeeded!
```

If the connection fails, confirm that:

- TallyPrime is running on the host.
- TallyPrime is configured to accept client requests (Gateway of Tally > F1 (Help) > Settings > Connectivity > `TallyPrime as Server` is enabled).
- The TallyPrime host firewall allows inbound 9000 from the JTech server's IP.

### 1.5 Domain and DNS

A fully qualified domain name (FQDN) must resolve to the JTech server's public IP. Verify with `dig`:

```bash
dig +short jtech.yourdomain.com
# expected: 203.0.113.10 (your server's public IP)
```

### 1.6 SSL Certificate

Provision one of the following:

- A free Let's Encrypt certificate (automated via `certbot`; covered in Section 6).
- A paid commercial certificate (GeoTrust, DigiCert, Sectigo, etc.). Obtain both the certificate chain (`fullchain.pem`) and the private key (`privkey.pem`).

Self-signed certificates are acceptable for staging only. Production deployments must use a certificate signed by a trusted CA.

### 1.7 Email and SMS for Alerts

The scheduler and monitoring hooks notify via email, Telegram, Slack, or Microsoft Teams. Configure at least one outbound channel before going live:

- SMTP credentials for transactional email (Mailgun, SES, SendGrid, or in-house MTA).
- A Telegram bot token, or a Slack incoming webhook, for real-time alerts.

### 1.8 Backup Storage

A destination outside the JTech server is mandatory. Use one of:

- AWS S3 bucket (recommended; create a dedicated IAM user with `s3:PutObject` scoped to the bucket).
- Azure Blob Storage container.
- Backblaze B2 bucket.
- Local NAS or NFS mount (acceptable for on-prem; pair with weekly offsite copy).

Retention policy: 7 daily, 4 weekly, 12 monthly. Capacity: at least 10x the size of the SQLite database.

### 1.9 License Keypair

The license system uses an RSA 2048-bit keypair. The **private key** stays with the issuer (the vendor or the deployment owner who issues customer licenses). The **public key** is embedded in the application at `keys/public_key.pem`.

If this is a fresh codebase checkout and `keys/private_key.pem` does not exist, generate the keypair once on the issuing workstation (not the customer server):

```bash
python scripts/generate_keypair.py
# expected:
# Private key written: keys/private_key.pem
# Public key written:  keys/public_key.pem
```

Confirm that `keys/private_key.pem` is in `.gitignore` and that `keys/public_key.pem` is committed.

### 1.10 Customer License File

Issue a customer license file (`.lic`) signed with the vendor private key, using `scripts/issue_license.py`:

```bash
python scripts/issue_license.py \
    --customer "ABC Traders Pvt Ltd" \
    --email "it@abctraders.com" \
    --tier business
# expected:
# License file written: license_abc_traders_pvt_ltd_20251201.lic
```

Transfer the `.lic` file to the customer server over a secure channel (e.g. `scp` or a password-protected zip exchanged via email). The customer will activate it in Section 5.

### 1.11 Prerequisite Sign-Off

| Item | Owner | Sign-off |
|------|-------|----------|
| Server provisioned with correct sizing | Infrastructure | |
| OS updated to latest LTS patch level | Infrastructure | |
| Python 3.11 or 3.12 installed | Infrastructure | |
| TallyPrime host reachable on 9000 | Network | |
| Domain resolves to server IP | Network | |
| SSL certificate provisioned | Security | |
| SMTP and alert channel configured | Operations | |
| Backup target reachable and credentials tested | Operations | |
| License keypair generated | Vendor | |
| Customer `.lic` file issued and delivered | Vendor / Sales | |

---

## 2. Quick Deploy (30 Minutes)

The Quick Deploy path uses the bootstrap script in Appendix A. It is the fastest route to a running installation and is suitable for proof-of-concept deployments, single-SME installs, or pre-staging a server before applying the Standard Deploy hardening steps.

### 2.1 SSH to the Server as Root

```bash
ssh root@203.0.113.10
# expected: root@jtech:~#
```

Update the package index and apply pending security updates:

```bash
apt-get update && apt-get -y upgrade
# RHEL: dnf -y check-update && dnf -y update
```

### 2.2 Create the jtech User

The application runs as a dedicated non-login-capable user named `jtech`. Do not run the application as `root` or as a personal account.

```bash
useradd --system --create-home --shell /bin/bash jtech
# expected: no output on success
id jtech
# expected: uid=999(jtech) gid=999(jtech) groups=999(jtech)
```

### 2.3 Clone or Upload the Code

If the codebase is in a Git repository accessible from the server:

```bash
mkdir -p /opt
git clone https://github.com/your-org/jtech-tally-bridge.git /opt/jtech-tally-bridge
# expected: Cloning into '/opt/jtech-tally-bridge'...
#           Resolving deltas: 100%, done.
```

If the codebase is delivered as a tarball:

```bash
scp jtech-tally-bridge-1.0.0.tar.gz root@203.0.113.10:/tmp/
ssh root@203.0.113.10
mkdir -p /opt
tar -xzf /tmp/jtech-tally-bridge-1.0.0.tar.gz -C /opt
mv /opt/jtech-tally-bridge-1.0.0 /opt/jtech-tally-bridge
```

Transfer ownership to the `jtech` user:

```bash
chown -R jtech:jtech /opt/jtech-tally-bridge
```

### 2.4 Run the Bootstrap Script

Switch to the `jtech` user and run the bootstrap script. The script is idempotent and safe to re-run.

```bash
sudo -u jtech bash /opt/jtech-tally-bridge/scripts/bootstrap.sh
# expected (abridged):
# [bootstrap] creating venv at /opt/jtech-tally-bridge/.venv
# [bootstrap] installing requirements
# [bootstrap] initialising database
# [bootstrap] collecting static files
# [bootstrap] creating admin user (prompt for password)
# [bootstrap] installing systemd units
# [bootstrap] reloading systemd daemon
# [bootstrap] enabling and starting services
# [bootstrap] DONE
```

If `scripts/bootstrap.sh` does not yet exist on your tree, copy the script from Appendix A into place and `chmod +x` it before running.

### 2.5 Configure .env.prod

Copy the template and edit it. The full template is in Appendix B.

```bash
sudo -u jtech cp /opt/jtech-tally-bridge/.env.prod.example /opt/jtech-tally-bridge/.env.prod
sudo -u jtech nano /opt/jtech-tally-bridge/.env.prod
```

At minimum set the following values:

| Variable | Example value | Notes |
|----------|---------------|-------|
| `DJANGO_SECRET_KEY` | 50+ random characters | Generate with `python -c "import secrets;print(secrets.token_urlsafe(64))"`. |
| `DJANGO_ALLOWED_HOSTS` | `jtech.yourdomain.com,localhost` | Comma-separated. |
| `DJANGO_DEBUG` | `False` | Force `False` in production. |
| `TALLY_HOST` | `192.168.1.50` | TallyPrime host IP or hostname. |
| `TALLY_PORT` | `9000` | Default TallyPrime XML gateway port. |
| `TALLY_TIMEOUT` | `60` | Seconds. Increase to 120 for slow TallyPrime hosts. |
| `LOG_LEVEL` | `INFO` | Use `WARNING` to reduce log volume in steady state. |

### 2.6 Initialise the Database and Create the Admin User

```bash
cd /opt/jtech-tally-bridge
sudo -u jtech .venv/bin/python manage.py migrate
# expected: Applying migrations... OK (a series of lines)

sudo -u jtech .venv/bin/python manage.py collectstatic --noinput
# expected: N static files copied to '/opt/jtech-tally-bridge/data/static'.

sudo -u jtech .venv/bin/python manage.py createsuperuser
# expected prompts: Username, Email, Password, Password (again)
```

### 2.7 Install systemd and nginx

```bash
cp /opt/jtech-tally-bridge/deploy/jtech-tally-bridge.service /etc/systemd/system/
cp /opt/jtech-tally-bridge/deploy/jtech-scheduler.service    /etc/systemd/system/
systemctl daemon-reload
systemctl enable --now jtech-tally-bridge jtech-scheduler
# expected:
# Created symlink /etc/systemd/system/multi-user.target.wants/jtech-tally-bridge.service
# Created symlink /etc/systemd/system/multi-user.target.wants/jtech-scheduler.service

cp /opt/jtech-tally-bridge/deploy/nginx.conf /etc/nginx/sites-available/jtech
ln -sf /etc/nginx/sites-available/jtech /etc/nginx/sites-enabled/jtech
nginx -t && systemctl reload nginx
# expected: nginx: configuration file /etc/nginx/nginx.conf test is successful
```

### 2.8 Activate the License

```bash
sudo -u jtech /opt/jtech-tally-bridge/.venv/bin/python /opt/jtech-tally-bridge/main.py \
    activate-license --file /opt/jtech-tally-bridge/data/license.lic
# expected:
# ============================================================
# LICENSE ACTIVATED
# ============================================================
#   Customer : ABC Traders Pvt Ltd
#   Tier     : business
#   Expires  : 2026-12-01T00:00:00+00:00
#   Days left: 365
```

If no license file is available yet, start a 14-day trial instead:

```bash
sudo -u jtech /opt/jtech-tally-bridge/.venv/bin/python /opt/jtech-tally-bridge/main.py start-trial
```

### 2.9 Verify the Deployment

```bash
systemctl is-active jtech-tally-bridge jtech-scheduler nginx
# expected:
# active
# active
# active

curl -k https://localhost/api/health/
# expected: {"status":"ok","license":"business","version":"2.0.0"}
```

The Quick Deploy is complete. Continue with Section 5 for post-install configuration, then proceed to Section 3 to apply production hardening before declaring the deployment live.

---

## 3. Standard Deploy (1-2 Hours)

The Standard Deploy path performs the same end state as Quick Deploy, but with explicit steps for SSL, firewall, fail2ban, log rotation, and backup cron. Use this path for any deployment that will serve real users.

### 3.1 Prepare the Server

Follow Sections 2.1 through 2.6 (SSH, create user, clone or upload, bootstrap, configure `.env.prod`, migrate, collectstatic, create superuser).

### 3.2 Install nginx and Certbot

```bash
apt-get install -y nginx certbot python3-certbot-nginx
# RHEL: dnf install -y nginx certbot python3-certbot-nginx
```

### 3.3 Configure nginx

Place the site configuration. Edit `/etc/nginx/sites-available/jtech` so that the server names and certificate paths match your deployment:

```bash
cp /opt/jtech-tally-bridge/deploy/nginx.conf /etc/nginx/sites-available/jtech
sed -i 's/server_name _;/server_name jtech.yourdomain.com;/g' /etc/nginx/sites-available/jtech
ln -sf /etc/nginx/sites-available/jtech /etc/nginx/sites-enabled/jtech
rm -f /etc/nginx/sites-enabled/default
nginx -t
# expected: nginx: configuration file /etc/nginx/nginx.conf test is successful
systemctl reload nginx
```

### 3.4 Issue the SSL Certificate with Certbot

```bash
certbot --nginx -d jtech.yourdomain.com \
    --non-interactive --agree-tos \
    --email admin@yourdomain.com \
    --redirect
# expected (abridged):
# Obtaining a new certificate
# Deploying certificate
# Congratulations! You have successfully enabled HTTPS
```

Certbot installs a systemd timer that renews the certificate automatically. Verify the timer:

```bash
systemctl status certbot.timer
# expected: active (running); TriggeredBy: certbot.service
```

Test the renewal dry-run:

```bash
certbot renew --dry-run
# expected: Congratulations, all simulated renewals succeeded.
```

If you are using a paid commercial certificate instead, see Section 6.2.

### 3.5 Configure the Firewall

```bash
ufw default deny incoming
ufw default allow outgoing
ufw allow from 198.51.100.42 to any port 22 proto tcp   # office IP only
ufw allow 80/tcp
ufw allow 443/tcp
ufw --force enable
ufw status verbose
# expected: Status: active; 22/tcp ALLOW IN 198.51.100.42; 80/tcp ALLOW; 443/tcp ALLOW
```

Do not expose port 8000 (gunicorn direct) or port 9000 (TallyPrime) externally. See Section 7 for the full firewall policy.

### 3.6 Install and Configure fail2ban

```bash
apt-get install -y fail2ban
# RHEL: dnf install -y fail2ban fail2ban-firewalld
```

Create `/etc/fail2ban/jail.d/jtech.local` with the following content:

```ini
[sshd]
enabled = true
port = ssh
filter = sshd
logpath = /var/log/auth.log
maxretry = 5
bantime = 1h
findtime = 10m

[nginx-limit-req]
enabled = true
port = http,https
filter = nginx-limit-req
logpath = /var/log/nginx/error.log
maxretry = 10
bantime = 30m
findtime = 1m
```

Enable and start the service:

```bash
systemctl enable --now fail2ban
fail2ban-client status
# expected: Status and a list of active jails: sshd, nginx-limit-req
```

### 3.7 Configure Log Rotation

Create `/etc/logrotate.d/jtech-tally-bridge`:

```text
/var/log/jtech-tally-bridge/*.log {
    daily
    rotate 14
    compress
    delaycompress
    missingok
    notifempty
    create 0640 jtech jtech
    sharedscripts
    postrotate
        systemctl reload jtech-tally-bridge jtech-scheduler >/dev/null 2>&1 || true
    endscript
}
```

If the application logs to journald only (the default systemd configuration), the journal already rotates based on `/etc/systemd/journald.conf`. Adjust `SystemMaxUse` to `500M` or `1G` if disk is constrained.

Test the rotation:

```bash
logrotate -d /etc/logrotate.d/jtech-tally-bridge
# expected: dry-run output showing the rotation plan, no errors
```

### 3.8 Schedule the Backup Cron Job

Switch to the `jtech` user and edit the crontab:

```bash
sudo -u jtech crontab -e
```

Add the following line to run a daily backup at 02:00 server time:

```text
0 2 * * * cd /opt/jtech-tally-bridge && .venv/bin/python main.py backup --keep 7
```

For an additional weekly offsite copy to S3 (run as root, because it needs AWS credentials in `/root/.aws/credentials`):

```bash
crontab -e
```

```text
0 3 * * 0 aws s3 sync /opt/jtech-tally-bridge/data/backups s3://jtech-backups/$(hostname)/ --delete
```

### 3.9 Start and Verify Services

```bash
systemctl enable --now jtech-tally-bridge jtech-scheduler nginx
systemctl status jtech-tally-bridge --no-pager
# expected: active (running); Main PID matches; "Started JTech Tally Bridge"

systemctl status jtech-scheduler --no-pager
# expected: active (running)

systemctl status nginx --no-pager
# expected: active (running)
```

### 3.10 Health Check Verification

```bash
curl -k https://localhost/api/health/
# expected: {"status":"ok",...}

curl -k -I https://jtech.yourdomain.com/
# expected: HTTP/2 200; server: nginx; strict-transport-security header present
```

### 3.11 Optional: Load Test

A simple load test using `hey` or `wrk` confirms the deployment can handle expected concurrency:

```bash
apt-get install -y hey   # or download the binary
hey -z 30s -c 20 -q 10 -m GET -H "Authorization: Bearer <token>" \
    https://jtech.yourdomain.com/api/health/
# expected: ~200 requests/sec, p99 < 500ms, no 5xx responses
```

A production-grade deployment should sustain at least 100 requests/sec on a 4 vCPU / 8 GB server with the health endpoint. Realistic API endpoints (`/api/vouchers/`, `/api/reports/trial-balance/`) will be slower because they involve SQLite reads and TallyPrime XML gateway round-trips.

The Standard Deploy is complete. Continue with Section 5 (Post-Install Configuration) and Section 9 (Verification Smoke Tests).

---

## 4. Docker Deploy

The Docker deployment uses the repository's `Dockerfile` (multi-stage build) and `docker-compose.yml` (web + scheduler + nginx). It is suitable when the operations team already manages a container runtime or when the deployment must be portable across environments.

### 4.1 Prerequisites on the Host

| Requirement | Verification |
|-------------|--------------|
| Docker Engine 24+ | `docker --version` |
| Docker Compose v2 | `docker compose version` |
| 4 vCPU / 8 GB RAM host | `nproc && free -h` |
| 50 GB free disk | `df -h /var/lib/docker` |
| Ports 80 and 443 free on host | `ss -lntp \| grep -E ':80\|:443'` (no output) |

### 4.2 Build the Image Locally or Pull from a Registry

To build from source:

```bash
cd /opt/jtech-tally-bridge
docker compose build
# expected:
# => [web builder 1/7] FROM python:3.12-slim
# => [web internal] load .dockerignore
# => [web builder 7/7] RUN python -m venv /opt/venv ...
# => exporting layers
# => writing image sha256:...
# => naming to docker.io/library/jtech-tally-bridge:latest
```

To pull a pre-built image from a private registry (preferred for repeatable deployments):

```bash
docker login registry.yourdomain.com
docker pull registry.yourdomain.com/jtech-tally-bridge:1.0.0
docker tag registry.yourdomain.com/jtech-tally-bridge:1.0.0 jtech-tally-bridge:latest
```

### 4.3 docker-compose.yml Walkthrough

The repository ships with `docker-compose.yml` that defines three services. The full file is reproduced and annotated below.

| Service | Container | Purpose | Volume |
|---------|-----------|---------|--------|
| `web` | `jtech-web` | Django + gunicorn, listens on 8000 inside the network. | `./data:/app/data` |
| `scheduler` | `jtech-scheduler` | Background sync loop via `python main.py run-scheduler`. | `./data:/app/data` |
| `nginx` | `jtech-nginx` | Reverse proxy with HTTPS termination, listens on 80 and 443 on the host. | `./deploy/nginx.conf` and `./deploy/certs` mounted read-only. |

The `web` and `scheduler` services share the same `./data` volume so that the SQLite database, backups, exports, and license state are visible to both. This is intentional and required.

### 4.4 Volumes Layout

Create the host directories before first start so that file ownership is correct:

```bash
mkdir -p /opt/jtech-tally-bridge/{data,deploy/certs,keys,logs,backups}
chown -R 999:999 /opt/jtech-tally-bridge/data
# 999 is the in-container jtech UID (see Dockerfile)
```

| Host path | Container path | Contents |
|-----------|----------------|----------|
| `./data` | `/app/data` | SQLite database, exports, backups, static files. |
| `./keys` | `/app/keys` | RSA public key (and private key only on the issuing workstation, never on the customer server). |
| `./logs` | (mapped per service if needed) | Optional file logs when `LOG_FILE` is set. |
| `./deploy/certs` | `/etc/nginx/certs` (nginx container, read-only) | `fullchain.pem`, `privkey.pem`. |
| `./deploy/nginx.conf` | `/etc/nginx/conf.d/default.conf` (nginx container, read-only) | Reverse proxy configuration. |

### 4.5 Environment File

Place `.env.prod` at the repository root (next to `docker-compose.yml`). Use the template from Appendix B. Compose reads it via the `env_file:` directive and passes every variable into both `web` and `scheduler` containers.

```bash
cp .env.prod.example .env.prod
nano .env.prod
```

### 4.6 Start Services

```bash
docker compose up -d
# expected:
# [+] Running 4/4
#  ✔ Network jtech-tally-bridge_jtech-net  Created
#  ✔ Container jtech-web        Started
#  ✔ Container jtech-scheduler  Started
#  ✔ Container jtech-nginx      Started

docker compose ps
# expected: all three services "Up"
```

### 4.7 Initialise the Database Inside the Container

Run Django migrations and collectstatic inside the `web` container:

```bash
docker compose exec web python manage.py migrate
# expected: Applying migrations... OK

docker compose exec web python manage.py collectstatic --noinput
# expected: N static files copied to '/app/data/static'.

docker compose exec web python manage.py createsuperuser
# expected: prompts for username, email, password
```

Activate the license:

```bash
docker compose exec web python main.py activate-license --file /app/data/license.lic
```

### 4.8 View Logs

```bash
docker compose logs -f web
# expected: live streaming of gunicorn access + error logs

docker compose logs -f scheduler
# expected: live streaming of scheduler task logs

docker compose logs --tail 100 nginx
# expected: last 100 lines of nginx access + error logs
```

### 4.9 Backup Container Data

The `data` volume is a bind mount to `./data` on the host, so backups work identically to the bare-metal case:

```bash
docker compose exec web python main.py backup --keep 7
# expected: Backup: /app/data/backups/jtech_backup_20251201_020000.sqlite3.tar.gz
```

To copy the backup off the host:

```bash
scp -r /opt/jtech-tally-bridge/data/backups/* backup-server:/backups/jtech/
```

### 4.10 Update to a New Version

```bash
cd /opt/jtech-tally-bridge
git fetch --tags
git checkout v1.1.0
# or: docker pull registry.yourdomain.com/jtech-tally-bridge:1.1.0

docker compose build
docker compose up -d
# expected: web and scheduler recreated; nginx reloaded; no data lost

docker compose exec web python manage.py migrate
# expected: any new migrations applied

docker compose ps
# expected: all services "Up" with the new image SHA
```

The Docker Deploy is complete. Continue with Section 5 for post-install configuration and Section 9 for smoke tests.

---

## 5. Post-Install Configuration

Regardless of which install path you used, perform the following steps before declaring the deployment live.

### 5.1 Activate the Customer License

```bash
cd /opt/jtech-tally-bridge
sudo -u jtech .venv/bin/python main.py activate-license --file /path/license.lic
# expected: license activation banner with customer name and tier
```

### 5.2 Verify the Tier

```bash
sudo -u jtech .venv/bin/python main.py license-info
# expected:
# Tier        : business
# Customer    : ABC Traders Pvt Ltd
# Expires     : 2026-12-01
# Days left   : 365
# Companies   : 10
# Users       : 5
```

### 5.3 Start a Trial (Only If No License Is Available Yet)

Each installation may receive exactly one 14-day Pro trial. Use it only for evaluation, not as a stopgap while a license is being issued.

```bash
sudo -u jtech .venv/bin/python main.py start-trial
# expected: TRIAL STARTED - 14 days of Pro features
```

### 5.4 Configure the TallyPrime Connection

Edit `.env.prod` and set `TALLY_HOST`, `TALLY_PORT`, and `TALLY_TIMEOUT`. If TallyPrime listens on a non-default port or is behind a load balancer, set the values explicitly. Restart the services to pick up the change:

```bash
systemctl restart jtech-tally-bridge jtech-scheduler
```

### 5.5 Test the TallyPrime Connection

```bash
sudo -u jtech .venv/bin/python main.py check-connection
# expected:
# TallyPrime host : 192.168.1.50:9000
# Status          : reachable
# TallyPrime ver. : 4.1
# Companies seen  : 3
```

### 5.6 Sync the First Company

```bash
sudo -u jtech .venv/bin/python main.py sync-companies
# expected: Discovered 3 companies; stored in registry

sudo -u jtech .venv/bin/python main.py list-companies
# expected: a numbered list of discovered companies

sudo -u jtech .venv/bin/python main.py select-company 1
# expected: Active company set to "ABC Traders Pvt Ltd" (id=1)
```

### 5.7 Initial Master Sync

```bash
sudo -u jtech .venv/bin/python main.py sync-masters
# expected: sync summary for ledgers, groups, voucher types, stock items, etc.
```

### 5.8 Initial Voucher Sync

```bash
sudo -u jtech .venv/bin/python main.py sync-vouchers
# expected: incremental voucher sync from the last checkpoint (or full FY if first run)
```

For an explicit date range (e.g. last 90 days):

```bash
sudo -u jtech .venv/bin/python main.py sync-vouchers --from 2025-09-01 --to 2025-12-01
```

### 5.9 Configure Integrations

Set the environment variables for each integration you intend to enable. Common ones:

| Integration | Key environment variables |
|-------------|---------------------------|
| GST GSP (e-invoice, e-way bill) | `GSP_PROVIDER`, `GSP_CLIENT_ID`, `GSP_CLIENT_SECRET`, `GSP_GSTIN` |
| Banking (statement import) | `BANK_API_PROVIDER`, `BANK_API_KEY`, `BANK_API_SECRET` |
| Razorpay | `RAZORPAY_KEY_ID`, `RAZORPAY_KEY_SECRET` |
| Tally connectors (Zoho, SAP B1, Odoo, QuickBooks, Busy, Marg) | `<CONNECTOR>_API_BASE`, `<CONNECTOR>_API_KEY`, `<CONNECTOR>_API_SECRET` |
| Communication (Telegram, Slack, Teams) | `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`; `SLACK_WEBHOOK_URL`; `TEAMS_WEBHOOK_URL` |
| Email (SMTP) | `SMTP_HOST`, `SMTP_PORT`, `SMTP_USER`, `SMTP_PASSWORD`, `SMTP_FROM` |
| Cloud backup (S3) | `AWS_ACCESS_KEY_ID`, `AWS_SECRET_ACCESS_KEY`, `AWS_S3_BUCKET`, `AWS_S3_REGION` |
| Sentry (error tracking) | `SENTRY_DSN` |
| SSO (Google, Microsoft) | `GOOGLE_OAUTH_CLIENT_ID`, `GOOGLE_OAUTH_CLIENT_SECRET`; `MICROSOFT_OAUTH_CLIENT_ID`, `MICROSOFT_OAUTH_CLIENT_SECRET` |

After editing `.env.prod`, restart both services so the new variables are picked up:

```bash
systemctl restart jtech-tally-bridge jtech-scheduler
```

### 5.10 Test Integrations

```bash
sudo -u jtech .venv/bin/python main.py integration-status
# expected: a table listing each integration with "configured: yes" or "configured: no"
```

The output should show "yes" for every integration you configured and "no" for every integration you intentionally did not configure. Any entry showing an error (rather than a clean "no") indicates a misconfigured variable.

---

## 6. SSL/TLS Configuration

### 6.1 Let's Encrypt with Certbot

Install certbot and the nginx plugin:

```bash
apt-get install -y certbot python3-certbot-nginx
# RHEL: dnf install -y certbot python3-certbot-nginx
```

Issue the certificate and let certbot edit the nginx configuration automatically:

```bash
certbot --nginx -d jtech.yourdomain.com \
    --non-interactive --agree-tos \
    --email admin@yourdomain.com \
    --redirect
# expected: certificate obtained; nginx reloaded
```

Verify the auto-renewal timer is active:

```bash
systemctl status certbot.timer
# expected: active (running); next trigger at the next 12:00 UTC

certbot renew --dry-run
# expected: simulated renewal succeeded
```

The certificate files are placed at:

- `/etc/letsencrypt/live/jtech.yourdomain.com/fullchain.pem`
- `/etc/letsencrypt/live/jtech.yourdomain.com/privkey.pem`

Certbot edits the nginx server block to reference these paths automatically.

### 6.2 Manual Certificate (Paid CA)

Place the certificate chain and private key:

```bash
sudo cp /path/to/fullchain.pem /etc/ssl/certs/jtech.crt
sudo cp /path/to/privkey.pem    /etc/ssl/private/jtech.key
sudo chown root:root /etc/ssl/certs/jtech.crt /etc/ssl/private/jtech.key
sudo chmod 644 /etc/ssl/certs/jtech.crt
sudo chmod 600 /etc/ssl/private/jtech.key
```

Edit `/etc/nginx/sites-available/jtech` and update the certificate directives:

```nginx
ssl_certificate     /etc/ssl/certs/jtech.crt;
ssl_certificate_key /etc/ssl/private/jtech.key;
```

Test and reload:

```bash
nginx -t && systemctl reload nginx
# expected: nginx: configuration file /etc/nginx/nginx.conf test is successful
```

For paid certificates, set a calendar reminder to renew at least 30 days before expiry. Certbot cannot renew these.

### 6.3 Force HTTPS Redirect

The repository's `deploy/nginx.conf` already contains an HTTP-to-HTTPS redirect. Verify it is present:

```nginx
server {
    listen 80;
    server_name jtech.yourdomain.com;
    return 301 https://$host$request_uri;
}
```

### 6.4 HSTS Header

Confirm the HSTS header is set with a `max-age` of 31536000 seconds (one year). The repository's `deploy/nginx.conf` already includes:

```nginx
add_header Strict-Transport-Security "max-age=31536000; includeSubDomains" always;
```

Django's production settings also enable HSTS at the application layer (`SECURE_HSTS_SECONDS = 2592000` by default in `web/settings.py`). To enforce one year at both layers, set the following in `.env.prod` and restart the web service:

```text
SECURE_HSTS_SECONDS=31536000
```

After applying the change, verify with `curl`:

```bash
curl -sI https://jtech.yourdomain.com/ | grep -i strict-transport
# expected: strict-transport-security: max-age=31536000; includeSubDomains
```

---

## 7. Firewall Configuration

The recommended policy uses `ufw` on Ubuntu and Debian, and `firewalld` on RHEL. Both achieve the same outcome: deny everything inbound except SSH (restricted to the office IP), HTTP (for certbot and redirect), and HTTPS (main access). Gunicorn (8000) and TallyPrime (9000) must never be exposed externally.

### 7.1 ufw Policy (Ubuntu / Debian)

```bash
# Set default policies
ufw default deny incoming
ufw default allow outgoing

# SSH restricted to the office IP (replace 198.51.100.42 with your office IP)
ufw allow from 198.51.100.42 to any port 22 proto tcp

# HTTP for certbot challenges and HTTP-to-HTTPS redirect
ufw allow 80/tcp

# HTTPS for main access
ufw allow 443/tcp

# Explicitly deny direct gunicorn access
ufw deny 8000/tcp

# Explicitly deny TallyPrime external access
ufw deny 9000/tcp

# Enable (must be the last step)
ufw --force enable

# Verify
ufw status verbose
```

Expected output (abridged):

```text
Status: active
Logging: on (low)
Default: deny (incoming), allow (outgoing), disabled (routed)
22/tcp                     ALLOW IN    198.51.100.42
80/tcp                     ALLOW IN    Anywhere
443/tcp                    ALLOW IN    Anywhere
8000/tcp                   DENY IN     Anywhere
9000/tcp                   DENY IN     Anywhere
```

### 7.2 firewalld Policy (RHEL 9)

```bash
firewall-cmd --permanent --set-default-zone=drop
firewall-cmd --permanent --zone=public --add-rich-rule='rule family="ipv4" source address="198.51.100.42" port port="22" protocol="tcp" accept'
firewall-cmd --permanent --zone=public --add-service=http
firewall-cmd --permanent --zone=public --add-service=https
firewall-cmd --permanent --zone=public --add-rich-rule='rule family="ipv4" port port="8000" protocol="tcp" reject'
firewall-cmd --permanent --zone=public --add-rich-rule='rule family="ipv4" port port="9000" protocol="tcp" reject'
firewall-cmd --reload

firewall-cmd --zone=public --list-all
```

### 7.3 TallyPrime Host Firewall

On the TallyPrime host itself, allow inbound 9000 from the JTech server IP only. The exact configuration depends on the TallyPrime host's OS; on a Windows host, use Windows Firewall with an inbound rule scoped to the JTech server IP.

---

## 8. Service Management Commands

The deployment consists of three systemd units: `jtech-tally-bridge` (gunicorn/Django), `jtech-scheduler` (background sync loop), and `nginx` (reverse proxy). Below are the routine administration commands.

### 8.1 Start, Stop, Restart

```bash
# Start both application services
sudo systemctl start jtech-tally-bridge jtech-scheduler

# Stop both application services
sudo systemctl stop jtech-tally-bridge jtech-scheduler

# Restart both (e.g. after editing .env.prod)
sudo systemctl restart jtech-tally-bridge jtech-scheduler
```

### 8.2 Status

```bash
sudo systemctl status jtech-tally-bridge --no-pager
# expected: active (running); CPU and memory stats; last 10 log lines

sudo systemctl status jtech-scheduler --no-pager
sudo systemctl status nginx --no-pager
```

### 8.3 Logs

```bash
# Live log streaming
sudo journalctl -u jtech-tally-bridge -f
sudo journalctl -u jtech-scheduler -f

# Logs since last boot
sudo journalctl -u jtech-tally-bridge -b

# Last 100 error-level entries
sudo journalctl -u jtech-tally-bridge -n 100 -p err

# Logs for a specific time range
sudo journalctl -u jtech-tally-bridge --since "2025-12-01 09:00:00" --until "2025-12-01 12:00:00"
```

### 8.4 nginx

```bash
# Test configuration without reloading
sudo nginx -t
# expected: nginx: configuration file /etc/nginx/nginx.conf test is successful

# Reload configuration gracefully (no dropped connections)
sudo systemctl reload nginx

# Hard restart only if reload is not sufficient
sudo systemctl restart nginx
```

### 8.5 Enabling and Disabling Autostart

```bash
# Enable autostart on boot (recommended)
sudo systemctl enable jtech-tally-bridge jtech-scheduler nginx

# Disable autostart (e.g. during maintenance)
sudo systemctl disable jtech-tally-bridge jtech-scheduler
```

---

## 9. Verification Smoke Tests

Run every test below in order. The deployment is not considered live until all of them pass.

### 9.1 Service Health

```bash
curl -k https://localhost/api/health/
# expected: HTTP 200; JSON body containing "status":"ok"
```

### 9.2 License Active

```bash
sudo -u jtech /opt/jtech-tally-bridge/.venv/bin/python /opt/jtech-tally-bridge/main.py license-info
# expected: tier matches the issued license; days left > 0
```

### 9.3 TallyPrime Connection

```bash
sudo -u jtech /opt/jtech-tally-bridge/.venv/bin/python /opt/jtech-tally-bridge/main.py check-connection
# expected: "Status : reachable"; one or more companies discovered
```

### 9.4 First Sync

```bash
sudo -u jtech /opt/jtech-tally-bridge/.venv/bin/python /opt/jtech-tally-bridge/main.py sync-companies
# expected: "Discovered N companies" with N >= 1
```

### 9.5 API Authentication

```bash
curl -k -X POST https://localhost/api/auth/token/ \
     -H "Content-Type: application/json" \
     -d '{"username":"admin","password":"<your-admin-password>"}'
# expected: HTTP 200; JSON body containing "access" and "refresh" tokens
```

### 9.6 Web Dashboard

Open a browser to `https://jtech.yourdomain.com/`. Log in with the superuser credentials created in Section 2.6 (or 3.1). Confirm the dashboard renders the index page with sync status, license badge, and the company selector populated.

### 9.7 Integration Status

```bash
sudo -u jtech /opt/jtech-tally-bridge/.venv/bin/python /opt/jtech-tally-bridge/main.py integration-status
# expected: a table of integrations; every configured integration shows "yes";
#           every unconfigured integration shows "no" without errors
```

### 9.8 HTTPS and HSTS

```bash
curl -sI https://jtech.yourdomain.com/ | grep -iE 'HTTP/|strict-transport|x-frame|x-content'
# expected:
# HTTP/2 200
# strict-transport-security: max-age=31536000; includeSubDomains
# x-frame-options: DENY
# x-content-type-options: nosniff
```

### 9.9 Backup

```bash
sudo -u jtech /opt/jtech-tally-bridge/.venv/bin/python /opt/jtech-tally-bridge/main.py backup
# expected: "Backup: /opt/jtech-tally-bridge/data/backups/jtech_backup_YYYYMMDD_HHMMSS.sqlite3.tar.gz"
ls -lh /opt/jtech-tally-bridge/data/backups/
# expected: the new tar.gz file with non-zero size
```

Record the smoke test results in the deployment record. If any test fails, consult Section 12 before declaring the deployment live.

---

## 10. First-Day Operations

After the smoke tests pass, perform the following on day one. These operations bring the deployment from "installed" to "operationally useful".

### 10.1 Sync All Companies' Masters

If the deployment will manage multiple TallyPrime companies, iterate over each and run the master sync:

```bash
for cid in 1 2 3; do
    sudo -u jtech /opt/jtech-tally-bridge/.venv/bin/python /opt/jtech-tally-bridge/main.py select-company $cid
    sudo -u jtech /opt/jtech-tally-bridge/.venv/bin/python /opt/jtech-tally-bridge/main.py sync-masters
done
```

### 10.2 Sync Last 90 Days of Vouchers (Initial)

```bash
sudo -u jtech /opt/jtech-tally-bridge/.venv/bin/python /opt/jtech-tally-bridge/main.py sync-vouchers --from 2025-09-01 --to 2025-12-01
# expected: per-month summary of vouchers fetched and inserted
```

For the first full sync of the current financial year, omit the date range:

```bash
sudo -u jtech /opt/jtech-tally-bridge/.venv/bin/python /opt/jtech-tally-bridge/main.py sync-vouchers
```

### 10.3 Run a Trial Balance to Verify Data Integrity

```bash
sudo -u jtech /opt/jtech-tally-bridge/.venv/bin/python /opt/jtech-tally-bridge/main.py trial-balance
# expected: trial balance output; closing balances should match TallyPrime to the rupee
```

If totals do not match TallyPrime, re-run the voucher sync with a wider date range or consult the **Administrator Manual** troubleshooting section.

### 10.4 Configure the Daily Backup Cron Job

If you did not configure this during Standard Deploy (Section 3.8), do so now:

```bash
sudo -u jtech crontab -e
# add:
# 0 2 * * * cd /opt/jtech-tally-bridge && .venv/bin/python main.py backup --keep 7
```

### 10.5 Set Up Monitoring (Optional but Recommended)

Sentry provides error tracking with a one-line setup. Add the DSN to `.env.prod`:

```text
SENTRY_DSN=https://<key>@sentry.io/<project>
```

Restart the web service:

```bash
sudo systemctl restart jtech-tally-bridge
```

Verify the SDK initialised:

```bash
sudo journalctl -u jtech-tally-bridge -n 50 | grep -i sentry
# expected: "Sentry initialised" or no errors
```

### 10.6 Configure Alert Channels

Set the appropriate environment variables for at least one real-time alert channel (Telegram, Slack, or Microsoft Teams) and one email channel. See Section 5.9 for the variable names. Restart both services after editing `.env.prod`.

Send a test alert:

```bash
sudo -u jtech /opt/jtech-tally-bridge/.venv/bin/python /opt/jtech-tally-bridge/main.py comm-send \
    --channel telegram \
    --message "JTech deployment $(hostname) is live."
# expected: message delivered to the configured Telegram chat
```

### 10.7 Train End Users

Direct end users (accountants, CA firm staff, business owners) to the **User Manual** at `docs/USER_MANUAL.md`. Schedule a one-hour walkthrough covering:

- Logging in to the web dashboard.
- Selecting a TallyPrime company.
- Triggering a sync from the dashboard.
- Generating a trial balance, day book, and ledger statement.
- Exporting a report to Excel.
- Activating and using the mobile dashboard.

---

## 11. Rollback Procedure

Use this procedure if a deployment, upgrade, or configuration change causes a regression that cannot be fixed forward within the agreed maintenance window.

### 11.1 Stop the Services

```bash
sudo systemctl stop jtech-tally-bridge jtech-scheduler
# expected: both services reach "inactive (dead)"
```

### 11.2 Back Up the Current (Failed) State

Before rolling back, preserve the failed state for post-mortem analysis:

```bash
sudo cp -r /opt/jtech-tally-bridge /opt/jtech-tally-bridge.failed.$(date +%Y%m%d_%H%M%S)
# expected: no output on success; verify with ls /opt/jtech-tally-bridge.failed.*
```

### 11.3 Restore the Previous Code

If the codebase is in Git:

```bash
cd /opt/jtech-tally-bridge
sudo -u jtech git fetch --tags
sudo -u jtech git checkout v1.0.0   # the previously known-good tag
# expected: HEAD is now at <commit> <tag>
```

If the codebase is delivered as tarballs:

```bash
sudo rm -rf /opt/jtech-tally-bridge
sudo cp -r /backups/jtech-prev /opt/jtech-tally-bridge
sudo chown -R jtech:jtech /opt/jtech-tally-bridge
```

### 11.4 Restore the Database (If Needed)

If the regression corrupted data, restore from the most recent good backup. The backup utility is interactive and will ask for confirmation:

```bash
sudo -u jtech /opt/jtech-tally-bridge/.venv/bin/python /opt/jtech-tally-bridge/main.py \
    restore /backups/jtech_2024-12-08.tar.gz
# expected:
# WARNING: This will overwrite /opt/jtech-tally-bridge/data/jtech_tally_bridge.sqlite3
# Pre-restore snapshot: .../jtech_tally_bridge.pre_restore_YYYYMMDD_HHMMSS.sqlite3
# Type 'yes' to continue: yes
# Restored from .../jtech_backup_20241208_020000.sqlite3
```

### 11.5 Restart the Services

```bash
sudo systemctl start jtech-tally-bridge jtech-scheduler
sudo systemctl status jtech-tally-bridge jtech-scheduler --no-pager
# expected: both "active (running)"
```

### 11.6 Verify

Repeat the smoke tests in Section 9. If all pass, communicate to stakeholders that the rollback is complete and the system is operating on the previous version. Schedule a post-mortem to identify the root cause and re-attempt the upgrade with a fix.

---

## 12. Common Deployment Issues and Fixes

The table below lists the issues most frequently encountered during first production deployments. Each row gives the symptom, the root cause, and the fix.

| Symptom | Root cause | Fix |
|---------|-----------|-----|
| `RuntimeError: Refusing to start in production with an insecure SECRET_KEY.` | `DJANGO_SECRET_KEY` is unset or still the default `dev-only-insecure-key`. | Generate a strong key with `python -c "import secrets;print(secrets.token_urlsafe(64))"` and set `DJANGO_SECRET_KEY` in `.env.prod`. Restart `jtech-tally-bridge`. |
| `ModuleNotFoundError: No module named 'rest_framework_simplejwt'` | The virtualenv was not created or requirements were not installed. | Re-run `python -m venv .venv && .venv/bin/pip install -r requirements.txt` as the `jtech` user, then restart the service. |
| `Permission denied: /opt/jtech-tally-bridge/data` | The `jtech` user does not own the data directory (common after a `git pull` run as root). | Run `sudo chown -R jtech:jtech /opt/jtech-tally-bridge` and `sudo chmod -R u+rwX /opt/jtech-tally-bridge/data`. |
| `TallyPrime connection refused` | TallyPrime is not running, the wrong host was configured, or port 9000 is blocked. | Verify `TALLY_HOST` and `TALLY_PORT` in `.env.prod`. Confirm TallyPrime is running and `Gateway of Tally > Settings > Connectivity > TallyPrime as Server` is enabled. Test with `nc -zv <tally_host> 9000` from the JTech server. |
| `License invalid signature` | The public key in `keys/public_key.pem` does not match the private key used to sign the `.lic` file. | Confirm `keys/public_key.pem` is the one paired with the issuing private key. If the keypair was regenerated after the license was issued, re-issue the license with `scripts/issue_license.py`. |
| `502 Bad Gateway` from nginx | gunicorn is not running or crashed on start. | Run `sudo journalctl -u jtech-tally-bridge -n 100 -p err` to find the Python traceback. Common causes: missing env var, migration not applied, port 8000 already in use. Fix the underlying error and restart. |
| Static files return 404 | `collectstatic` was not run, or nginx is pointing to the wrong alias. | Run `sudo -u jtech /opt/jtech-tally-bridge/.venv/bin/python manage.py collectstatic --noinput`. Verify nginx `location /static/` aliases to `/opt/jtech-tally-bridge/data/static/`. Reload nginx. |
| OCR not working (`pytesseract.NotFoundError`) | Tesseract binary is not installed on the host. | Run `sudo apt-get install -y tesseract-ocr tesseract-ocr-hin` (Ubuntu/Debian) or `sudo dnf install -y tesseract tesseract-langpack-hin` (RHEL). Reinstall `pytesseract` in the venv: `.venv/bin/pip install --force-reinstall pytesseract`. |
| `ProgrammingError: no such table: vouchers` | Migrations were not applied. | Run `sudo -u jtech .venv/bin/python manage.py migrate` and restart the service. |
| `OperationalError: database is locked` | SQLite write contention, usually because the scheduler and a long-running CLI command are both writing. | Wait for the CLI command to finish. If persistent, reduce the scheduler frequency or move to PostgreSQL for high-write deployments. |
| Cert renewal fails | The HTTP-01 challenge cannot reach port 80 because the firewall blocks it. | Temporarily `ufw allow 80/tcp`, run `certbot renew`, then restore the firewall. Or use DNS-01 challenges. |
| `systemctl status` shows `failed` with exit code 203 | The venv path in the systemd unit does not match the actual venv location. | Confirm `/opt/jtech-tally-bridge/.venv/bin/gunicorn` exists. If not, re-run the bootstrap script. |

---

## 13. Production Hardening Post-Deploy

Perform the following within the first week of going live. These steps reduce the attack surface and improve recoverability.

### 13.1 SSH Hardening

Edit `/etc/ssh/sshd_config`:

```text
PermitRootLogin no
PasswordAuthentication no
PubkeyAuthentication yes
AllowUsers jtech admin
```

Reload SSH:

```bash
sudo systemctl reload ssh
```

Before closing the current SSH session, open a second terminal and confirm you can still log in with a key. This avoids locking yourself out.

### 13.2 fail2ban

If you did not install fail2ban during Standard Deploy, install and configure it now per Section 3.6. Verify the jails are active:

```bash
sudo fail2ban-client status sshd
sudo fail2ban-client status nginx-limit-req
```

### 13.3 Log Rotation

Confirm the logrotate configuration from Section 3.7 is in place. Test it:

```bash
sudo logrotate -d /etc/logrotate.d/jtech-tally-bridge
# expected: dry-run completes without errors
```

### 13.4 Daily Offsite Backup

Schedule a daily S3 sync (or equivalent) in root's crontab:

```bash
sudo crontab -e
# add:
# 30 2 * * * aws s3 sync /opt/jtech-tally-bridge/data/backups s3://jtech-backups/$(hostname)/ --delete --no-follow-symlinks
```

Verify the next morning that the bucket contains the previous night's backup.

### 13.5 Weekly Database Vacuum

SQLite accumulates free pages after deletions. A weekly `VACUUM` reclaims space and slightly improves read performance:

```bash
sudo -u jtech crontab -e
# add:
# 0 4 * * 0 cd /opt/jtech-tally-bridge && .venv/bin/python -c "import sqlite3; sqlite3.connect('data/jtech_tally_bridge.sqlite3').execute('VACUUM')"
```

Stop the services before running `VACUUM` manually; the cron above is fire-and-forget and SQLite handles short locks gracefully.

### 13.6 Monthly Security Updates

```bash
sudo apt-get update && sudo apt-get -y upgrade
sudo systemctl restart jtech-tally-bridge jtech-scheduler
```

Review the package list before rebooting. Kernel updates require a reboot; schedule a maintenance window.

### 13.7 Quarterly Restore Drill

A backup that has never been restored is unproven. Once per quarter, perform a full restore drill on a staging server:

1. Provision a fresh VM of the same OS.
2. Install JTech Tally Bridge per Section 2 (Quick Deploy).
3. Copy the most recent backup tarball from production.
4. Run `python main.py restore /path/to/backup.tar.gz`.
5. Start services and run the smoke tests (Section 9).
6. Spot-check a trial balance against production.

Record the drill outcome (pass/fail, time taken, issues found) in the operations logbook. A drill that takes more than two hours indicates a process gap that should be remediated before the next drill.

---

## 14. Multi-Tenant / Multi-Company Deploy Notes

### 14.1 Single Installation, Multiple Companies

One JTech Tally Bridge installation can manage multiple TallyPrime companies on the same or different TallyPrime hosts. The company registry stores connection details per company, and the `select-company` command (or the dashboard company selector) switches the active context.

### 14.2 Tier Limits on Companies

| Tier | Max companies | Max concurrent users | Best for |
|------|---------------|----------------------|----------|
| Free | 1 | 1 (CLI only) | Trying the bridge. |
| Pro | 3 | 1 | Individual accountants. |
| Business | 10 | 5 | SME finance teams. |
| Enterprise | Unlimited | Unlimited | CA firms, large orgs, multi-entity. |

For CA firms managing more than 10 client companies, the **Enterprise** tier is required. The optional `per_company_pricing` feature flag (Enterprise only) enables per-company invoicing for firms that bill clients individually.

### 14.3 Database Layout

The application uses a single SQLite database file at `data/jtech_tally_bridge.sqlite3`. All companies share this database; per-company schema isolation is **not** supported in the current version. The `company_id` column on every voucher, ledger, and master row enforces logical separation.

For deployments requiring physical isolation (e.g. regulated industries with strict data segregation), deploy a separate JTech installation per company on separate servers.

### 14.4 Licensing Model

Licenses are issued **per installation**, not per company. One license covers all companies managed by that installation, up to the tier limit. There is no per-company license activation.

### 14.5 White-Label Option

For partners rebranding the product, customise the dashboard templates at `web/dashboard/templates/dashboard/`. The most commonly modified files are:

- `base.html` - logo, navigation bar, footer.
- `index.html` - landing page after login.
- `login.html` - login page branding.

Replace the static logo at `web/dashboard/static/` and update the `BRAND_NAME` and `BRAND_SUPPORT_EMAIL` environment variables in `.env.prod`. Do not modify Python source files for branding; use templates and env vars only, so future upgrades do not overwrite branding.

---

## Appendix A: Bootstrap Script

Save the following as `scripts/bootstrap.sh` in the repository root, then `chmod +x scripts/bootstrap.sh`. The script is idempotent: re-running it will recreate the venv if missing, re-install requirements, re-run migrations, and restart services, but will not overwrite existing `.env.prod` or destroy the SQLite database.

```bash
#!/usr/bin/env bash
#
# JTech Tally Bridge - Bootstrap script
# Automates the Quick Deploy steps (Sections 2.1 - 2.7) of the Deployment Guide.
#
# Usage:
#   sudo -u jtech bash /opt/jtech-tally-bridge/scripts/bootstrap.sh
#
# Exit codes:
#   0  success
#   1  prerequisite missing
#   2  pip install failed
#   3  migration failed

set -euo pipefail

APP_DIR="/opt/jtech-tally-bridge"
VENV_DIR="${APP_DIR}/.venv"
SERVICE_USER="jtech"

log() {
    printf '[bootstrap] %s\n' "$*"
}

fail() {
    printf '[bootstrap] ERROR: %s\n' "$*" >&2
    exit "${2:-1}"
}

# --- Prerequisites -----------------------------------------------------------
[[ "$(id -un)" == "${SERVICE_USER}" ]] || fail "must be run as ${SERVICE_USER}"
[[ -d "${APP_DIR}" ]]                 || fail "app dir not found: ${APP_DIR}"
[[ -f "${APP_DIR}/requirements.txt" ]] || fail "requirements.txt not found"
[[ -f "${APP_DIR}/main.py" ]]         || fail "main.py not found"

command -v python3 >/dev/null 2>&1 || fail "python3 not on PATH"
PY_VER="$(python3 -c 'import sys;print(f"{sys.version_info.major}.{sys.version_info.minor}")')"
case "${PY_VER}" in
    3.11|3.12) ;;
    *) fail "Python ${PY_VER} is not supported; need 3.11 or 3.12" ;;
esac

# --- Virtualenv --------------------------------------------------------------
if [[ ! -d "${VENV_DIR}" ]]; then
    log "creating venv at ${VENV_DIR}"
    python3 -m venv "${VENV_DIR}"
fi

log "upgrading pip"
"${VENV_DIR}/bin/pip" install --quiet --upgrade pip wheel setuptools

log "installing requirements"
if ! "${VENV_DIR}/bin/pip" install --quiet -r "${APP_DIR}/requirements.txt"; then
    fail "pip install failed" 2
fi

# --- Environment file --------------------------------------------------------
if [[ ! -f "${APP_DIR}/.env.prod" ]]; then
    if [[ -f "${APP_DIR}/.env.prod.example" ]]; then
        log "copying .env.prod.example to .env.prod (edit before going live)"
        cp "${APP_DIR}/.env.prod.example" "${APP_DIR}/.env.prod"
    else
        log "warning: no .env.prod and no .env.prod.example; services may fail to start"
    fi
fi

# --- Database ----------------------------------------------------------------
log "initialising database (migrate)"
cd "${APP_DIR}"
"${VENV_DIR}/bin/python" manage.py migrate --noinput || fail "migrate failed" 3

log "collecting static files"
"${VENV_DIR}/bin/python" manage.py collectstatic --noinput

# --- Data dir ownership ------------------------------------------------------
log "ensuring data directory is writable"
mkdir -p "${APP_DIR}/data" "${APP_DIR}/data/backups" "${APP_DIR}/data/exports" "${APP_DIR}/data/static"

# --- systemd units (requires sudo; skip if not available) --------------------
if sudo -n true 2>/dev/null; then
    log "installing systemd units"
    sudo cp "${APP_DIR}/deploy/jtech-tally-bridge.service" /etc/systemd/system/
    sudo cp "${APP_DIR}/deploy/jtech-scheduler.service"    /etc/systemd/system/
    sudo systemctl daemon-reload
    sudo systemctl enable --now jtech-tally-bridge jtech-scheduler
else
    log "sudo not available non-interactively; install systemd units manually as root:"
    log "  cp deploy/jtech-tally-bridge.service /etc/systemd/system/"
    log "  cp deploy/jtech-scheduler.service    /etc/systemd/system/"
    log "  systemctl daemon-reload"
    log "  systemctl enable --now jtech-tally-bridge jtech-scheduler"
fi

log "DONE"
```

---

## Appendix B: Sample .env.prod

The template below covers every variable the application reads from the environment. Lines beginning with `#` are comments. Replace placeholder values with your own. Variables you do not use can be left commented out; defaults are documented in `config/settings.py` and `web/settings.py`.

```dotenv
# =============================================================================
# JTech Tally Bridge - Production environment file
# =============================================================================
# Place this file at /opt/jtech-tally-bridge/.env.prod (systemd) or
# at the repository root next to docker-compose.yml (Docker).
# Restrict permissions: chmod 600 .env.prod && chown jtech:jtech .env.prod
# =============================================================================

# --- Django core ------------------------------------------------------------
DJANGO_SETTINGS_MODULE=web.settings
DJANGO_SECRET_KEY=replace-with-50+-char-random-string-from-secrets-token-urlsafe
DJANGO_DEBUG=False
DJANGO_ALLOWED_HOSTS=jtech.yourdomain.com,localhost
# Comma-separated list of additional CORS origins (e.g. for a separate SPA)
CORS_ALLOWED_ORIGINS=https://app.yourdomain.com

# --- HSTS --------------------------------------------------------------------
SECURE_HSTS_SECONDS=31536000

# --- TallyPrime connection ---------------------------------------------------
TALLY_HOST=192.168.1.50
TALLY_PORT=9000
TALLY_TIMEOUT=60
# "auto" discovers the host; "primary" uses the active profile.
TALLY_PROFILE=auto

# --- Storage paths -----------------------------------------------------------
DATABASE_PATH=data/jtech_tally_bridge.sqlite3
OUTPUT_DIR=data
EXPORTS_DIR=data/exports
LOG_FILE=data/jtech_tally_bridge.log
LOG_LEVEL=INFO

# --- Application flags -------------------------------------------------------
DEBUG=False

# --- gunicorn ----------------------------------------------------------------
GUNICORN_BIND=127.0.0.1:8000
GUNICORN_WORKERS=5
GUNICORN_THREADS=2
GUNICORN_TIMEOUT=60
GUNICORN_GRACEFUL_TIMEOUT=30
GUNICORN_LOG_LEVEL=info

# --- SMTP / email ------------------------------------------------------------
SMTP_HOST=smtp.mailgun.org
SMTP_PORT=587
SMTP_USER=postmaster@yourdomain.com
SMTP_PASSWORD=replace-with-smtp-password
SMTP_FROM=jtech@yourdomain.com
SMTP_USE_TLS=True

# --- Communication channels --------------------------------------------------
TELEGRAM_BOT_TOKEN=123456:ABC-DEF
TELEGRAM_CHAT_ID=-1001234567890
SLACK_WEBHOOK_URL=https://hooks.slack.com/services/T000/B000/XXXX
TEAMS_WEBHOOK_URL=https://outlook.office.com/webhook/XXXX

# --- Cloud backup (AWS S3) ---------------------------------------------------
AWS_ACCESS_KEY_ID=AKIAEXAMPLE
AWS_SECRET_ACCESS_KEY=replace-with-secret-key
AWS_S3_BUCKET=jtech-backups
AWS_S3_REGION=ap-south-1

# --- GST GSP (e-invoice / e-way bill) ----------------------------------------
GSP_PROVIDER=jasper
GSP_CLIENT_ID=replace-with-gsp-client-id
GSP_CLIENT_SECRET=replace-with-gsp-client-secret
GSP_GSTIN=27ABCDE1234F1Z5

# --- Banking APIs ------------------------------------------------------------
BANK_API_PROVIDER=razorpay
BANK_API_KEY=replace-with-bank-api-key
BANK_API_SECRET=replace-with-bank-api-secret

# --- Payment gateways --------------------------------------------------------
RAZORPAY_KEY_ID=rzp_live_XXXXXXXX
RAZORPAY_KEY_SECRET=replace-with-razorpay-secret
PAYTM_MERCHANT_ID=replace-with-paytm-mid
PAYTM_MERCHANT_KEY=replace-with-paytm-key

# --- E-commerce integrations -------------------------------------------------
SHOPIFY_API_KEY=replace-with-shopify-key
SHOPIFY_API_SECRET=replace-with-shopify-secret
SHOPIFY_SHOP_DOMAIN=your-store.myshopify.com
AMAZON_SELLER_ID=replace-with-amazon-seller-id
AMAZON_MWS_AUTH_TOKEN=replace-with-amazon-mws-token
AMAZON_MARKPLACE_ID=ATVPDKIKX0DER
WOOCOMMERCE_CONSUMER_KEY=ck_xxxxxxxx
WOOCOMMERCE_CONSUMER_SECRET=cs_xxxxxxxx
WOOCOMMERCE_STORE_URL=https://shop.yourdomain.com

# --- CRM integrations --------------------------------------------------------
ZOHOCRM_CLIENT_ID=replace-with-zoho-crm-client-id
ZOHOCRM_CLIENT_SECRET=replace-with-zoho-crm-client-secret
ZOHOCRM_REFRESH_TOKEN=replace-with-zoho-crm-refresh-token
HUBSPOT_API_KEY=replace-with-hubspot-api-key

# --- Accounting connectors ---------------------------------------------------
ZOHO_BOOKS_API_BASE=https://www.zohoapis.in/books/v3
ZOHO_BOOKS_API_TOKEN=replace-with-zoho-books-token
SAP_B1_API_BASE=https://sap.yourdomain.com:50000
SAP_B1_API_USER=manager
SAP_B1_API_PASSWORD=replace-with-sap-b1-password
ODOO_API_BASE=https://odoo.yourdomain.com
ODOO_API_DB=odoo
ODOO_API_USER=admin
ODOO_API_KEY=replace-with-odoo-key
QUICKBOOKS_CLIENT_ID=replace-with-qb-client-id
QUICKBOOKS_CLIENT_SECRET=replace-with-qb-client-secret
QUICKBOOKS_REFRESH_TOKEN=replace-with-qb-refresh-token
BUSY_API_BASE=http://busy.yourdomain.com
BUSY_API_KEY=replace-with-busy-key
MARG_API_BASE=http://marg.yourdomain.com
MARG_API_KEY=replace-with-marg-key

# --- HR / Payroll ------------------------------------------------------------
RazorpayX_API_KEY=replace-with-razorpayx-key
Keka_API_BASE=https://yourcompany.keka.com
Keka_API_KEY=replace-with-keka-key

# --- Shipping ----------------------------------------------------------------
SHIPROCKET_API_TOKEN=replace-with-shiprocket-token
DELHIVERY_API_KEY=replace-with-delhivery-key

# --- POS ---------------------------------------------------------------------
CLOVER_API_BASE=https://api.clover.com
CLOVER_API_TOKEN=replace-with-clover-token
SQUARE_API_BASE=https://connect.squareupsandbox.com
SQUARE_API_TOKEN=replace-with-square-token

# --- Government portals ------------------------------------------------------
MCA_API_BASE=https://api.mca.gov.in
MCA_API_KEY=replace-with-mca-key
INCOME_TAX_API_BASE=https://eportal.incometax.gov.in
INCOME_TAX_API_KEY=replace-with-it-key

# --- BI tools ----------------------------------------------------------------
POWERBI_CLIENT_ID=replace-with-powerbi-client-id
POWERBI_CLIENT_SECRET=replace-with-powerbi-client-secret
POWERBI_WORKSPACE_ID=replace-with-powerbi-workspace-id
METABASE_API_BASE=http://metabase.yourdomain.com
METABASE_API_KEY=replace-with-metabase-key

# --- Cloud storage -----------------------------------------------------------
GOOGLE_DRIVE_CLIENT_ID=replace-with-gdrive-client-id
GOOGLE_DRIVE_CLIENT_SECRET=replace-with-gdrive-client-secret
GOOGLE_DRIVE_REFRESH_TOKEN=replace-with-gdrive-refresh-token
DROPBOX_API_TOKEN=replace-with-dropbox-token

# --- Error tracking ----------------------------------------------------------
SENTRY_DSN=https://<key>@sentry.io/<project>

# --- SSO ---------------------------------------------------------------------
GOOGLE_OAUTH_CLIENT_ID=replace-with-google-oauth-client-id
GOOGLE_OAUTH_CLIENT_SECRET=replace-with-google-oauth-client-secret
MICROSOFT_OAUTH_CLIENT_ID=replace-with-ms-oauth-client-id
MICROSOFT_OAUTH_CLIENT_SECRET=replace-with-ms-oauth-client-secret

# --- Webhooks ----------------------------------------------------------------
WEBHOOKS_DEFAULT_TIMEOUT=30

# --- Scheduler ---------------------------------------------------------------
SCHEDULER_INTERVAL_SECONDS=300
SCHEDULER_RUN_ON_STARTUP=True
```

After saving, restrict permissions:

```bash
chmod 600 /opt/jtech-tally-bridge/.env.prod
chown jtech:jtech /opt/jtech-tally-bridge/.env.prod
```

---

## Appendix C: Deployment Checklist (Printable)

Print this checklist and tick each item as it is completed. The deployment is not considered complete until every item is ticked.

### Pre-Deployment

1. [ ] Server provisioned with correct sizing (2-4 vCPU, 4-8 GB RAM, 20-50 GB disk).
2. [ ] Operating system is Ubuntu 22.04 LTS, RHEL 9, or Debian 12, fully patched.
3. [ ] Python 3.11 or 3.12 installed and verified with `python3 --version`.
4. [ ] TallyPrime host reachable on TCP 9000 from the JTech server (`nc -zv` succeeds).
5. [ ] Domain name resolves to the server's public IP (`dig +short` confirms).
6. [ ] SSL certificate provisioned (Let's Encrypt or paid CA).
7. [ ] SMTP credentials for transactional email obtained and tested.
8. [ ] At least one real-time alert channel configured (Telegram, Slack, or Teams).
9. [ ] Backup storage target created and credentials tested (S3, Azure Blob, B2, or NAS).
10. [ ] RSA 2048-bit license keypair generated (`scripts/generate_keypair.py`).
11. [ ] Customer `.lic` file issued (`scripts/issue_license.py`) and delivered securely.
12. [ ] License private key verified as absent from the customer server and git.

### Install

13. [ ] `jtech` system user created (`id jtech` returns a valid UID).
14. [ ] Codebase cloned or uploaded to `/opt/jtech-tally-bridge`.
15. [ ] Ownership set to `jtech:jtech` recursively.
16. [ ] Bootstrap script executed successfully (or manual steps completed).
17. [ ] `.env.prod` created from template; `DJANGO_SECRET_KEY`, `DJANGO_ALLOWED_HOSTS`, `TALLY_HOST`, `TALLY_PORT` set.
18. [ ] `.env.prod` permissions set to `chmod 600`, owner `jtech:jtech`.
19. [ ] Database migrations applied (`manage.py migrate` exits 0).
20. [ ] Static files collected (`manage.py collectstatic --noinput` succeeds).
21. [ ] Superuser created (`manage.py createsuperuser`).
22. [ ] systemd units copied to `/etc/systemd/system/` and `daemon-reload` run.
23. [ ] Services enabled and started (`systemctl enable --now` succeeds).
24. [ ] nginx site configured and config test passes (`nginx -t`).

### SSL and Firewall

25. [ ] Let's Encrypt certificate issued (`certbot --nginx` succeeds) or paid certificate placed at `/etc/ssl/certs/jtech.crt` and `/etc/ssl/private/jtech.key`.
26. [ ] Certbot renewal timer active (`systemctl status certbot.timer`).
27. [ ] HTTPS redirect verified (`curl -I http://...` returns `301` to `https://`).
28. [ ] HSTS header verified (`curl -sI https://...` shows `max-age=31536000`).
29. [ ] ufw or firewalld configured: 22 (restricted), 80 (open), 443 (open), 8000 (deny), 9000 (deny).
30. [ ] Firewall enabled and status verified.

### Post-Install

31. [ ] License activated (`python main.py activate-license --file ...` succeeds).
32. [ ] Tier verified (`python main.py license-info` shows expected tier and expiry).
33. [ ] TallyPrime connection tested (`python main.py check-connection` reports reachable).
34. [ ] First company synced (`python main.py sync-companies` discovers >= 1).
35. [ ] Active company selected (`python main.py select-company 1`).
36. [ ] Initial master sync completed (`python main.py sync-masters`).
37. [ ] Initial voucher sync completed (`python main.py sync-vouchers`).
38. [ ] Integrations configured in `.env.prod` and services restarted.
39. [ ] Integration status verified (`python main.py integration-status`).

### Verification

40. [ ] Service health check passes (`curl -k https://localhost/api/health/` returns 200).
41. [ ] API auth token issued successfully (`POST /api/auth/token/` returns access + refresh).
42. [ ] Web dashboard loads in browser at `https://jtech.yourdomain.com/` and login succeeds.
43. [ ] Backup created and verified (`python main.py backup`; tarball exists with non-zero size).
44. [ ] Daily backup cron job installed (`crontab -l -u jtech` shows the line).
45. [ ] Log rotation configured and dry-run tested.
46. [ ] fail2ban installed and jails active (`fail2ban-client status`).
47. [ ] Monitoring (Sentry) DSN set if applicable and verified in logs.
48. [ ] End-user training scheduled or completed; users pointed to `USER_MANUAL.md`.

### Sign-Off

49. [ ] Deployment record completed (date, version, server, admin name).
50. [ ] Stakeholder notification sent.

---

End of Deployment Guide.
