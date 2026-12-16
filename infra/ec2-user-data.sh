#!/bin/bash
# EC2 bootstrap (Ubuntu 24.04): install Docker, clone the repo, run the stack, and
# install a pull-based deployer that redeploys whenever the tracked branch moves.
# __ADMIN_TOKEN__, __REPO_URL__, __BRANCH__ and the optional __DATABRICKS_*__ values are
# substituted by infra/deploy_ec2.py (production: Secrets Manager + an instance role instead).
set -euxo pipefail
exec > >(tee -a /var/log/aelake-setup.log | logger -t aelake-setup -s 2>/dev/console) 2>&1

export DEBIAN_FRONTEND=noninteractive
apt-get update -y
apt-get install -y docker.io docker-compose-v2 git openssl
systemctl enable --now docker

# 2 GB swap so image builds (npm, pip) never run out of memory on a small instance
if [ ! -f /swapfile ]; then
  fallocate -l 2G /swapfile && chmod 600 /swapfile && mkswap /swapfile && swapon /swapfile
  echo '/swapfile none swap sw 0 0' >> /etc/fstab
fi

APP_DIR=/opt/aelake
if [ ! -d "$APP_DIR/.git" ]; then
  git clone --branch "__BRANCH__" "__REPO_URL__" "$APP_DIR"
fi

# Secrets live only on the instance (.env is git-ignored), generated once at first boot.
if [ ! -f "$APP_DIR/.env" ]; then
  cat > "$APP_DIR/.env" <<EOF
POSTGRES_PASSWORD=$(openssl rand -hex 16)
ANALYST_PASSWORD=$(openssl rand -hex 16)
ADMIN_TOKEN=__ADMIN_TOKEN__
EXTRACTOR=rules
AWS_REGION=ap-south-1
WEB_PORT=80
DATABRICKS_HOST=__DATABRICKS_HOST__
DATABRICKS_TOKEN=__DATABRICKS_TOKEN__
DATABRICKS_WAREHOUSE_ID=__DATABRICKS_WAREHOUSE_ID__
EOF
  chmod 600 "$APP_DIR/.env"
fi

# Pull-based continuous deployment (GitOps style): no SSH, no inbound admin port.
cat > /usr/local/bin/aelake-sync.sh <<'EOF'
#!/bin/bash
set -uo pipefail
cd /opt/aelake
git fetch -q origin "__BRANCH__" || exit 0
changed=0
if [ "$(git rev-parse HEAD)" != "$(git rev-parse "origin/__BRANCH__")" ]; then
  git reset -q --hard "origin/__BRANCH__"
  changed=1
fi
if [ "$changed" = 1 ] || ! docker compose ps --status running --services 2>/dev/null | grep -qx web; then
  echo "deploying $(git rev-parse --short HEAD)"
  docker compose up -d --build --remove-orphans && docker image prune -f >/dev/null
fi
EOF
chmod +x /usr/local/bin/aelake-sync.sh

cat > /etc/systemd/system/aelake-sync.service <<'EOF'
[Unit]
Description=Redeploy adverse-event-lakehouse when the git branch changes
After=docker.service network-online.target
[Service]
Type=oneshot
ExecStart=/usr/local/bin/aelake-sync.sh
EOF

cat > /etc/systemd/system/aelake-sync.timer <<'EOF'
[Unit]
Description=Check for new commits every 2 minutes
[Timer]
OnBootSec=30s
OnUnitActiveSec=2min
[Install]
WantedBy=timers.target
EOF

systemctl daemon-reload
systemctl enable --now aelake-sync.timer
/usr/local/bin/aelake-sync.sh || true
echo "bootstrap finished"
