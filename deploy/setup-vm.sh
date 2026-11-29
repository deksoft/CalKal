#!/usr/bin/env bash
# ติดตั้ง CalKal บน VM Ubuntu (เช่น Oracle Cloud Always Free) พร้อม HTTPS อัตโนมัติ
#
#   sudo bash setup-vm.sh <โดเมน> [branch]
#   ตัวอย่าง: sudo bash setup-vm.sh mycalkal.duckdns.org
#
# รันซ้ำได้ (ใช้อัปเดตโค้ดเป็นเวอร์ชันล่าสุดด้วย) ข้อมูลแชทอยู่ใน /var/lib/calkal ไม่หาย
set -euo pipefail

DOMAIN="${1:?ใส่โดเมน เช่น: sudo bash setup-vm.sh mycalkal.duckdns.org}"
BRANCH="${2:-claude/private-chat-app-pin-y28k42}"
REPO="${REPO:-https://github.com/deksoft/CalKal.git}"
APP=/opt/calkal
DATA=/var/lib/calkal

[ "$(id -u)" -eq 0 ] || { echo "ต้องรันด้วย sudo"; exit 1; }

echo "==> ติดตั้งแพ็กเกจ"
export DEBIAN_FRONTEND=noninteractive
apt-get update -q
apt-get install -y -q python3-venv python3-dev build-essential git curl gnupg \
  debian-keyring debian-archive-keyring apt-transport-https openssl

if ! command -v caddy >/dev/null; then
  echo "==> ติดตั้ง Caddy (ทำ HTTPS ให้อัตโนมัติ)"
  curl -1sLf https://dl.cloudsmith.io/public/caddy/stable/gpg.key \
    | gpg --dearmor --yes -o /usr/share/keyrings/caddy-stable-archive-keyring.gpg
  curl -1sLf https://dl.cloudsmith.io/public/caddy/stable/debian.deb.txt \
    > /etc/apt/sources.list.d/caddy-stable.list
  apt-get update -q
  apt-get install -y -q caddy
fi

echo "==> ผู้ใช้และโฟลเดอร์ข้อมูล"
id calkal >/dev/null 2>&1 || useradd --system --home "$DATA" --shell /usr/sbin/nologin calkal
mkdir -p "$DATA"
chown calkal: "$DATA"
chmod 700 "$DATA"

echo "==> ดึงโค้ด ($BRANCH)"
if [ -d "$APP/.git" ]; then
  git -C "$APP" fetch -q origin "$BRANCH"
  git -C "$APP" checkout -q -B "$BRANCH" FETCH_HEAD
else
  git clone -q -b "$BRANCH" "$REPO" "$APP"
fi
python3 -m venv "$APP/.venv"
"$APP/.venv/bin/pip" install -q --upgrade pip
"$APP/.venv/bin/pip" install -q -r "$APP/requirements.txt"

if [ ! -f "$DATA/env" ]; then
  echo "==> สร้างค่าตั้งต้น ($DATA/env)"
  {
    echo "SECRET_KEY=$(openssl rand -hex 32)"
    echo "PUSH_CONTACT=mailto:push@$DOMAIN"
    echo "# CHAT_PIN=123456   # เอา # ออกแล้วใส่ PIN ใหม่ จากนั้น: sudo systemctl restart calkal"
  } > "$DATA/env"
  chmod 600 "$DATA/env"
  chown calkal: "$DATA/env"
fi

echo "==> ตั้งค่า service"
cat > /etc/systemd/system/calkal.service <<EOF
[Unit]
Description=CalKal
After=network.target

[Service]
User=calkal
WorkingDirectory=$APP
EnvironmentFile=$DATA/env
Environment=DATA_DIR=$DATA
Environment=HTTPS=1
ExecStart=$APP/.venv/bin/gunicorn -w 1 --threads 16 --timeout 60 -b 127.0.0.1:8000 app:app
Restart=always
RestartSec=3

[Install]
WantedBy=multi-user.target
EOF

cat > /etc/caddy/Caddyfile <<EOF
$DOMAIN {
    encode gzip
    reverse_proxy 127.0.0.1:8000
}
EOF

echo "==> เปิดพอร์ต 80/443 ในเครื่อง"
for p in 80 443; do
  iptables -C INPUT -p tcp --dport "$p" -j ACCEPT 2>/dev/null || iptables -I INPUT 1 -p tcp --dport "$p" -j ACCEPT
done
if command -v netfilter-persistent >/dev/null; then netfilter-persistent save >/dev/null 2>&1 || true; fi
if command -v ufw >/dev/null && ufw status | grep -q active; then ufw allow 80/tcp; ufw allow 443/tcp; fi

systemctl daemon-reload
systemctl enable -q --now calkal
systemctl restart calkal
systemctl enable -q caddy
systemctl restart caddy

sleep 3
if curl -fsS -o /dev/null http://127.0.0.1:8000/; then
  echo
  echo "✅ เสร็จแล้ว เปิด: https://$DOMAIN"
  echo "   (ครั้งแรก Caddy อาจใช้ 10-60 วินาทีขอใบรับรอง HTTPS)"
else
  echo "⚠️  แอปยังไม่ตอบ ดู log: sudo journalctl -u calkal -n 50"
fi
