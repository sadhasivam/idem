#!/usr/bin/env bash
# Install or update IDEM Lab on an Ubuntu/Debian server (e.g. a DigitalOcean droplet).
#
# Run as root on the server (the Makefile's `make deploy` does this for you):
#   sudo bash remote-setup.sh /path/to/idem_er-X.Y.Z-py3-none-any.whl
#   sudo bash remote-setup.sh --password-only          # change the reviewer password
#
# Environment (all optional):
#   IDEM_DOMAIN          domain pointing at this server -> automatic HTTPS. Empty -> HTTP on :80.
#   IDEM_LAB_USER        reviewer login name (default: reviewer)
#   IDEM_RESET_PASSWORD  1 -> set a new password even if one exists
#
# Layout:
#   /opt/idem-lab/venv        virtualenv with idem-er[web] (Python 3.12 managed by uv)
#   /opt/idem-lab/python      uv-managed Python
#   /opt/idem-lab/deploy      copy of these deploy files
#   /var/lib/idem-lab         working directory of the service (writable)
#   /etc/systemd/system/idem-lab.service
#   /etc/caddy/Caddyfile      reverse proxy with HTTPS + password prompt
#
# The app binds to 127.0.0.1:8080 only; port 8080 is never opened in the firewall.
# Re-running the script is safe; it upgrades the app and keeps the existing password.
set -euo pipefail

APP_DIR=/opt/idem-lab
STATE_DIR=/var/lib/idem-lab
SERVICE=idem-lab
SVC_USER=idem-lab
HASH_FILE=/etc/caddy/idem-lab.hash
USER_FILE=/etc/caddy/idem-lab.user
PYTHON_VERSION=3.12
HERE=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
LAB_USER=${IDEM_LAB_USER:-reviewer}
SITE=${IDEM_DOMAIN:-}
SITE=${SITE:-:80}

log() { printf '\n==> %s\n' "$*"; }
die() { printf 'ERROR: %s\n' "$*" >&2; exit 1; }

[[ $EUID -eq 0 ]] || die "run as root (sudo bash $0 ...)"
[[ $LAB_USER =~ ^[A-Za-z0-9._-]{1,32}$ ]] || die "IDEM_LAB_USER must be 1-32 chars of A-Z a-z 0-9 . _ -"
[[ $SITE == ":80" || $SITE =~ ^[A-Za-z0-9.-]+$ ]] || die "IDEM_DOMAIN must be a plain domain name"

set_password() {
  local pw pw2
  if [[ -t 0 ]]; then
    read -r -s -p "Password for reviewer '$LAB_USER' (empty = generate one): " pw; echo
    if [[ -n $pw ]]; then
      read -r -s -p "Repeat password: " pw2; echo
      [[ $pw == "$pw2" ]] || die "passwords do not match"
      (( ${#pw} >= 12 )) || die "use at least 12 characters"
    fi
  fi
  local generated=0
  if [[ -z ${pw:-} ]]; then
    pw=$(openssl rand -base64 18 | tr -d '/+=' | cut -c1-20)
    generated=1
  fi
  caddy hash-password --plaintext "$pw" > "$HASH_FILE"
  printf '%s\n' "$LAB_USER" > "$USER_FILE"
  chmod 600 "$HASH_FILE" "$USER_FILE"
  if (( generated )); then
    printf '\n  Reviewer login: %s\n  Password:       %s\n  (shown once; it is stored only as a bcrypt hash)\n' "$LAB_USER" "$pw"
  fi
  unset pw pw2
}

render_caddyfile() {
  local hash user
  hash=$(cat "$HASH_FILE")
  user=$(cat "$USER_FILE")
  [[ -f /etc/caddy/Caddyfile && ! -f /etc/caddy/Caddyfile.orig ]] && cp /etc/caddy/Caddyfile /etc/caddy/Caddyfile.orig
  sed -e "s|__SITE__|$SITE|" -e "s|__USER__|$user|" -e "s|__HASH__|$hash|" \
    "$APP_DIR/deploy/Caddyfile.template" > /etc/caddy/Caddyfile.new
  caddy validate --config /etc/caddy/Caddyfile.new --adapter caddyfile >/dev/null
  mv /etc/caddy/Caddyfile.new /etc/caddy/Caddyfile
  chown root:caddy /etc/caddy/Caddyfile
  chmod 640 /etc/caddy/Caddyfile
  systemctl enable --now caddy >/dev/null
  systemctl reload caddy || systemctl restart caddy
}

if [[ ${1:-} == "--password-only" ]]; then
  [[ -f $USER_FILE ]] && LAB_USER=${IDEM_LAB_USER:-$(cat "$USER_FILE")}
  # Keep the site address that is already configured.
  SITE=$(awk 'NF && $1 !~ /^#/ {print $1; exit}' /etc/caddy/Caddyfile)
  set_password
  render_caddyfile
  log "Password updated."
  exit 0
fi

WHEEL=${1:-}
[[ -n $WHEEL && -f $WHEEL ]] || die "usage: sudo bash $0 /path/to/idem_er-*.whl"
WHEEL=$(cd "$(dirname "$WHEEL")" && pwd)/$(basename "$WHEEL")

log "System packages"
export DEBIAN_FRONTEND=noninteractive
apt-get update -qq
apt-get install -y -qq curl ca-certificates gnupg openssl ufw debian-keyring debian-archive-keyring apt-transport-https >/dev/null

log "uv (Python package manager)"
if ! command -v uv >/dev/null; then
  curl -LsSf https://astral.sh/uv/install.sh | env UV_INSTALL_DIR=/usr/local/bin UV_NO_MODIFY_PATH=1 sh
fi
uv --version

log "Caddy (reverse proxy, HTTPS, password prompt)"
if ! command -v caddy >/dev/null; then
  curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/gpg.key' \
    | gpg --dearmor --yes -o /usr/share/keyrings/caddy-stable-archive-keyring.gpg
  curl -1sLf 'https://dl.cloudsmith.io/public/caddy/stable/debian.deb.txt' \
    > /etc/apt/sources.list.d/caddy-stable.list
  chmod o+r /usr/share/keyrings/caddy-stable-archive-keyring.gpg /etc/apt/sources.list.d/caddy-stable.list
  apt-get update -qq
  apt-get install -y -qq caddy >/dev/null
fi
caddy version

log "Service account and directories"
id "$SVC_USER" >/dev/null 2>&1 || useradd --system --home-dir "$STATE_DIR" --shell /usr/sbin/nologin "$SVC_USER"
mkdir -p "$APP_DIR/deploy" "$STATE_DIR"
chown "$SVC_USER:$SVC_USER" "$STATE_DIR"
chmod 750 "$STATE_DIR"
cp "$HERE/remote-setup.sh" "$HERE/idem-lab.service" "$HERE/Caddyfile.template" "$APP_DIR/deploy/"

log "Python $PYTHON_VERSION and idem-er[web] from $(basename "$WHEEL")"
export UV_PYTHON_INSTALL_DIR="$APP_DIR/python"
uv python install "$PYTHON_VERSION"
[[ -x $APP_DIR/venv/bin/python ]] || uv venv --python "$PYTHON_VERSION" "$APP_DIR/venv"
uv pip install --python "$APP_DIR/venv/bin/python" --reinstall-package idem-er "idem-er[web] @ file://$WHEEL"
chmod -R a+rX "$APP_DIR"
"$APP_DIR/venv/bin/python" -c "import idem, nicegui; print('idem', idem.__version__, '| nicegui', nicegui.__version__)"

log "systemd service ($SERVICE)"
install -m 644 "$APP_DIR/deploy/idem-lab.service" "/etc/systemd/system/$SERVICE.service"
systemctl daemon-reload
systemctl enable "$SERVICE" >/dev/null
systemctl restart "$SERVICE"
for _ in $(seq 1 30); do
  curl -fsS -o /dev/null http://127.0.0.1:8080/ && break
  sleep 1
done
curl -fsS -o /dev/null http://127.0.0.1:8080/ || { journalctl -u "$SERVICE" -n 50 --no-pager; die "IDEM Lab did not start"; }
echo "IDEM Lab is up on 127.0.0.1:8080 (loopback only)"

log "Reviewer login"
if [[ ! -f $HASH_FILE || ${IDEM_RESET_PASSWORD:-0} == 1 ]]; then
  set_password
else
  echo "Keeping the existing password for '$(cat "$USER_FILE")' (IDEM_RESET_PASSWORD=1 or 'make password' to change it)."
fi
render_caddyfile

log "Firewall (SSH, HTTP, HTTPS only)"
ufw allow OpenSSH >/dev/null
ufw allow 80/tcp >/dev/null
ufw allow 443/tcp >/dev/null
ufw --force enable >/dev/null
ufw status | sed 's/^/  /'

# DigitalOcean metadata service (link-local, no third party); falls back to the first local IP.
IP=$(curl -fsS --max-time 2 http://169.254.169.254/metadata/v1/interfaces/public/0/ipv4/address 2>/dev/null \
  || hostname -I | awk '{print $1}')
log "Done"
if [[ $SITE == ":80" ]]; then
  echo "  Open: http://$IP/   (plain HTTP: the password travels unencrypted; set DOMAIN for HTTPS)"
else
  echo "  Open: https://$SITE/   (certificate is issued automatically on the first request)"
fi
echo "  Logs: journalctl -u $SERVICE -f      Status: systemctl status $SERVICE"
