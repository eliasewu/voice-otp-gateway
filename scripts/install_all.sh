#!/usr/bin/env bash
# ─────────────────────────────────────────────────────────────────────────────
# Multi-Language Voice OTP Gateway — Full Dependency Installer
# Target: Debian 12 (Bookworm)
# Run as root: sudo bash scripts/install_all.sh
# ─────────────────────────────────────────────────────────────────────────────
set -euo pipefail

RED='\033[0;31m'; GREEN='\033[0;32m'; YELLOW='\033[1;33m'; NC='\033[0m'
info()  { echo -e "${GREEN}[INFO]${NC}  $*"; }
warn()  { echo -e "${YELLOW}[WARN]${NC}  $*"; }
error() { echo -e "${RED}[ERROR]${NC} $*"; exit 1; }

[[ $EUID -ne 0 ]] && error "This script must be run as root (sudo bash $0)"

info "=== OTP Gateway Dependency Installer — Debian 12 ==="

# ── 1. Base system ────────────────────────────────────────────────────────
info "Updating base system..."
apt update && apt upgrade -y
apt install -y \
    curl wget gnupg2 lsb-release ca-certificates \
    build-essential software-properties-common apt-transport-https \
    git unzip net-tools htop vim sox \
    python3 python3-pip python3-venv python3-dev \
    libpq-dev libssl-dev libffi-dev \
    redis-server ufw fail2ban

# ── 2. MariaDB ────────────────────────────────────────────────────────────
info "Installing MariaDB..."
apt install -y mariadb-server mariadb-client
systemctl enable --now mariadb

# Apply auto-detected tuning if available
if [[ -f /etc/otp-gateway/db_tuning.cnf ]]; then
    cp /etc/otp-gateway/db_tuning.cnf /etc/mysql/conf.d/otp_tuning.cnf
    systemctl restart mariadb
    info "Applied auto-tuning from system_detect"
fi

# ── 3. Asterisk ───────────────────────────────────────────────────────────
info "Installing Asterisk dependencies..."
apt install -y \
    libedit-dev libjansson-dev libxml2-dev libsqlite3-dev \
    uuid-dev libnewt-dev libncurses5-dev zlib1g-dev \
    libiksemel-dev libsrtp2-dev libopus-dev libogg-dev \
    libvorbis-dev libcurl4-openssl-dev

ASTERISK_VER="21"
AST_TGZ="asterisk-${ASTERISK_VER}-current.tar.gz"

if [[ ! -d /usr/local/src/asterisk-build ]]; then
    mkdir -p /usr/local/src/asterisk-build
    cd /usr/local/src/asterisk-build
    wget "https://downloads.asterisk.org/pub/telephony/asterisk/${AST_TGZ}"
    tar xzf "${AST_TGZ}"
    cd asterisk-*/
    contrib/scripts/install_prereq install
    ./configure --with-jansson-bundled
    make -j"$(nproc)"
    make install && make samples && make config
    ldconfig
else
    warn "Asterisk source already exists, skipping compile"
fi

usermod -aG audio asterisk 2>/dev/null || true
systemctl enable --now asterisk
info "Asterisk installed"

# ── 4. Kannel ─────────────────────────────────────────────────────────────
info "Installing Kannel..."
apt install -y kannel kannel-dev 2>/dev/null || {
    warn "Kannel not in apt, installing build deps for source compile..."
    apt install -y autoconf automake libtool libxml2-dev libssl-dev bison
    cd /usr/local/src
    git clone https://github.com/markjeee/kannel.git kannel-src
    cd kannel-src
    autoreconf -fi
    ./configure --prefix=/usr/local/kannel --with-ssl=/usr --enable-pcre
    make -j"$(nproc)" && make install
}

mkdir -p /var/log/kannel /var/run/kannel /var/spool/kannel
chown -R kannel:kannel /var/log/kannel /var/run/kannel 2>/dev/null || true
info "Kannel installed"

# ── 5. Nginx ──────────────────────────────────────────────────────────────
info "Installing Nginx..."
apt install -y nginx certbot python3-certbot-nginx
systemctl enable --now nginx

# ── 6. Python venv & FastAPI deps ────────────────────────────────────────
info "Setting up Python virtual environment..."
OTP_DIR="/opt/otp-gateway"
mkdir -p "${OTP_DIR}"
python3 -m venv "${OTP_DIR}/venv"
source "${OTP_DIR}/venv/bin/activate"
pip install --upgrade pip
pip install \
    fastapi uvicorn[standard] sqlalchemy asyncpg aiomysql \
    python-multipart "python-jose[cryptography]" "passlib[bcrypt]" \
    aiofiles jinja2 httpx "pydantic-settings" redis \
    slowapi alembic databases

# ── 7. Sound directories ──────────────────────────────────────────────────
info "Creating sound directory structure..."
for lang in en bn ar hi; do
    mkdir -p "/var/lib/asterisk/sounds/${lang}/digits"
    mkdir -p "/var/lib/asterisk/sounds/${lang}/letters"
done
mkdir -p /var/lib/asterisk/sounds/greetings
chown -R asterisk:asterisk /var/lib/asterisk/sounds

# ── 8. AGI scripts ────────────────────────────────────────────────────────
info "Installing AGI scripts..."
cp agi-bin/build_sequence.agi /var/lib/asterisk/agi-bin/
chmod +x /var/lib/asterisk/agi-bin/build_sequence.agi
chown asterisk:asterisk /var/lib/asterisk/agi-bin/build_sequence.agi

# ── 9. Asterisk config ────────────────────────────────────────────────────
info "Installing Asterisk dialplan..."
cp asterisk/extensions.conf /etc/asterisk/extensions.conf
chown asterisk:asterisk /etc/asterisk/extensions.conf

# ── 10. Kannel config ─────────────────────────────────────────────────────
info "Installing Kannel config..."
cp kannel/kannel.conf /etc/kannel/kannel.conf

# ── 11. Systemd service ───────────────────────────────────────────────────
info "Installing systemd service..."
useradd -r -s /bin/false otpgw 2>/dev/null || warn "User otpgw already exists"
chown -R otpgw:otpgw "${OTP_DIR}"

cat > /etc/systemd/system/otp-gateway.service <<'EOF'
[Unit]
Description=Multi-Language Voice OTP Gateway
After=network.target mariadb.service asterisk.service kannel.service
Requires=mariadb.service

[Service]
Type=exec
User=otpgw
WorkingDirectory=/opt/otp-gateway
EnvironmentFile=/etc/otp-gateway/env
ExecStartPre=/opt/otp-gateway/venv/bin/python3 scripts/system_detect.py
ExecStart=/opt/otp-gateway/venv/bin/uvicorn main:app \
          --host 127.0.0.1 --port 8000 --workers 4 \
          --access-log --log-level info
Restart=always
RestartSec=5
StandardOutput=journal
StandardError=journal

[Install]
WantedBy=multi-user.target
EOF

systemctl daemon-reload
systemctl enable otp-gateway

# ── 12. Firewall ──────────────────────────────────────────────────────────
info "Configuring UFW firewall..."
ufw --force reset
ufw default deny incoming
ufw default allow outgoing
ufw allow 22/tcp    comment "SSH"
ufw allow 80/tcp    comment "HTTP (redirect to HTTPS)"
ufw allow 443/tcp   comment "HTTPS admin panel"
ufw allow 2775/tcp  comment "SMPP inbound"
ufw allow 5060/udp  comment "SIP signaling"
ufw allow 10000:20000/udp comment "RTP media"
ufw --force enable
info "Firewall configured"

# ── Done ──────────────────────────────────────────────────────────────────
echo ""
info "=== Installation Complete ==="
info "Next steps:"
echo "  1. Edit config/.env with your credentials"
echo "  2. Run: mysql -u root -p < db/schema.sql"
echo "  3. Run: sudo systemctl start otp-gateway"
echo "  4. Access admin panel: https://your-domain.com"
echo ""
info "Run 'journalctl -u otp-gateway -f' to follow logs"
