#!/usr/bin/env bash
# Instalacja na Macu mini: środowisko Pythona, baza, usługi launchd (aplikacja + nocna kopia), Tailscale.
# Uruchom z katalogu projektu:  ./scripts/install_mac.sh
set -euo pipefail

APP_DIR="$(cd "$(dirname "$0")/.." && pwd)"
PORT="${BUDZET_PORT:-8791}"
BACKUP_DIR="${BUDZET_BACKUP_DIR:-$APP_DIR/data/backups}"
LA="$HOME/Library/LaunchAgents"
UID_NUM="$(id -u)"

cd "$APP_DIR"
PY="$(command -v python3.12 || command -v python3.13 || command -v python3.11 || command -v python3)"
"$PY" - <<'PY'
import sys
if sys.version_info < (3, 11):
    sys.exit("Potrzebny Python 3.11+ (np. brew install python@3.12)")
PY

echo "› Środowisko Pythona"
[ -d .venv ] || "$PY" -m venv .venv
.venv/bin/pip install -q --upgrade pip
.venv/bin/pip install -q -r requirements.txt

echo "› Baza danych"
mkdir -p data && chmod 700 data
.venv/bin/python manage.py init

if ! .venv/bin/python -c "from app.db import connect; import sys; sys.exit(0 if connect().execute('select count(*) from users').fetchone()[0] else 1)"; then
  echo "› Tworzę konto logowania"
  read -rp "Login: " LOGIN
  .venv/bin/python manage.py create-user "$LOGIN"
fi

echo "› Usługi launchd"
# zatrzymaj poprzednią wersję usługi (mogła działać na innym porcie)
launchctl bootout "gui/$UID_NUM/pl.budzet.app" 2>/dev/null || true
sleep 1
if lsof -nP -iTCP:"$PORT" -sTCP:LISTEN >/dev/null 2>&1; then
  echo "  Port $PORT jest zajęty przez inny program:"
  lsof -nP -iTCP:"$PORT" -sTCP:LISTEN | tail -n +2
  echo "  Uruchom ponownie z innym portem, np.:  BUDZET_PORT=8792 ./scripts/install_mac.sh"
  exit 1
fi
mkdir -p "$LA" "$APP_DIR/data/logs" "$BACKUP_DIR"

cat > "$LA/pl.budzet.app.plist" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>pl.budzet.app</string>
  <key>WorkingDirectory</key><string>$APP_DIR</string>
  <key>ProgramArguments</key><array>
    <string>$APP_DIR/.venv/bin/uvicorn</string><string>app.main:app</string>
    <string>--host</string><string>127.0.0.1</string><string>--port</string><string>$PORT</string>
    <string>--proxy-headers</string>
  </array>
  <key>EnvironmentVariables</key><dict><key>BUDZET_COOKIE_SECURE</key><string>1</string></dict>
  <key>RunAtLoad</key><true/>
  <key>KeepAlive</key><true/>
  <key>StandardOutPath</key><string>$APP_DIR/data/logs/app.log</string>
  <key>StandardErrorPath</key><string>$APP_DIR/data/logs/app.log</string>
</dict></plist>
PLIST

cat > "$LA/pl.budzet.backup.plist" <<PLIST
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0"><dict>
  <key>Label</key><string>pl.budzet.backup</string>
  <key>WorkingDirectory</key><string>$APP_DIR</string>
  <key>ProgramArguments</key><array>
    <string>$APP_DIR/.venv/bin/python</string><string>manage.py</string><string>backup</string><string>$BACKUP_DIR</string>
  </array>
  <key>StartCalendarInterval</key><dict><key>Hour</key><integer>3</integer><key>Minute</key><integer>15</integer></dict>
  <key>StandardOutPath</key><string>$APP_DIR/data/logs/backup.log</string>
  <key>StandardErrorPath</key><string>$APP_DIR/data/logs/backup.log</string>
</dict></plist>
PLIST

for svc in pl.budzet.app pl.budzet.backup; do
  launchctl bootout "gui/$UID_NUM/$svc" 2>/dev/null || true
  launchctl bootstrap "gui/$UID_NUM" "$LA/$svc.plist"
done
sleep 2
if curl -fsS "http://127.0.0.1:$PORT/api/health" | grep -q '"ok"'; then
  echo "  aplikacja działa na 127.0.0.1:$PORT"
else
  echo "  Aplikacja nie odpowiada. Zobacz: tail -30 $APP_DIR/data/logs/app.log"
  exit 1
fi

echo "› Tailscale"
TS="$(command -v tailscale || echo /Applications/Tailscale.app/Contents/MacOS/Tailscale)"
if [ -x "$TS" ] || command -v tailscale >/dev/null; then
  "$TS" serve --bg "$PORT" && "$TS" serve status || echo "  Nie udało się włączyć 'tailscale serve' — zobacz README."
else
  echo "  Nie znalazłem Tailscale. Zainstaluj z https://tailscale.com/download/mac i uruchom ten skrypt ponownie."
fi

echo
URL="$("$TS" status --json 2>/dev/null | /usr/bin/python3 -c 'import json,sys; print("https://" + json.load(sys.stdin)["Self"]["DNSName"].rstrip("."))' 2>/dev/null || echo "https://<nazwa-maca>.<tailnet>.ts.net")"
echo "Gotowe. Otwórz na iPhonie/iPadzie (z włączonym Tailscale): $URL"
echo "i wybierz Udostępnij → Do ekranu początkowego."
