# Budżet domowy: notatki dla agentów (Claude Code i podobnych)

- Język interfejsu i komunikatów: polski.
- Backend: `app/` (FastAPI, SQLite przez `sqlite3`, bez ORM). Schemat w `app/db.py` (`CREATE TABLE IF NOT EXISTS`;
  przy zmianie schematu dopisz migrację zamiast zmieniać istniejące kolumny).
- Kwoty zawsze w groszach (int). Transakcje: wydatek < 0, przychód > 0. Plan: kwota dodatnia.
- Kategorie: poziom 1 = grupa (kind: income/expense/transfer), poziom 2 = podkategoria (dziedziczy kind).
  `transfer` nie liczy się do sum.
- Frontend: `static/` (bez kroku budowania, ES modules, własne wykresy SVG). CSP blokuje zewnętrzne skrypty/CDN.
- Importy: `app/importers/bank_csv.py` (mBank/ING/Pekao/Revolut, wykrywanie nagłówka po aliasach kolumn),
  `app/importers/excel.py` (układ arkusza „budżet”).
- Reguły: ogólne w `app/seed.py`, osobiste wyłącznie w `data/rules_local.json` (poza repo).
- Testy: `.venv/bin/python -m pytest -q` (fixtures generowane w `tests/make_fixtures.py`, dane fikcyjne).
  Dodawaj test do każdej zmiany importów.
- Uruchomienie na Macu: launchd `pl.budzet.app` (127.0.0.1:8791) + `tailscale serve`. Restart: `./scripts/update.sh`.
- Nigdy nie commituj `data/` ani prawdziwych danych (wyciągi, nazwiska, numery kont i telefonów, kwoty).
  Nie wystawiaj aplikacji poza Tailscale (bez Funnel).
