#!/usr/bin/env bash
# Aktualizacja: pobranie kodu z GitHuba (jeśli jest skonfigurowany), zależności, kopia bazy, restart usługi.
# Uruchamiane ręcznie albo przyciskiem w Ustawieniach (wtedy log w data/update.log).
set -uo pipefail
cd "$(dirname "$0")/.."
echo "== $(date '+%Y-%m-%d %H:%M:%S') aktualizacja"
export GIT_TERMINAL_PROMPT=0
if [ -d .git ] && git remote get-url origin 2>/dev/null | grep -q github.com; then
  if git fetch -q origin main; then
    git reset -q --hard origin/main && echo "kod: $(git log -1 --format='%h %s')"
  else
    echo "kod: nie udało się pobrać z GitHuba, zostaje obecna wersja plików"
  fi
else
  echo "kod: brak powiązania z GitHubem, zostaje obecna wersja plików"
fi
.venv/bin/pip install -q -r requirements.txt || { echo "BŁĄD: pip install"; exit 1; }
.venv/bin/python manage.py backup >/dev/null && echo "kopia bazy: OK" || echo "UWAGA: kopia bazy nie powiodła się"
echo "restart aplikacji…"
launchctl kickstart -k "gui/$(id -u)/pl.budzet.app"
echo "Zaktualizowano i zrestartowano."
