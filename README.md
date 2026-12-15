# Budżet domowy

Prosta, samodzielnie hostowana aplikacja do domowego budżetu: przegląd roku i miesiąca, plan vs wykonanie,
plan roczny z prognozą salda, transakcje, kategorie z ikonami, reguły automatycznego przypisywania kategorii,
import wyciągów CSV z banków (mBank, ING, Pekao, Revolut) i arkusza Excel, zakładka kredytu hipotecznego
z symulatorem nadpłat, kopie zapasowe.

Aplikacja działa na Twoim komputerze (np. Mac mini w domu), a z telefonu i tabletu korzystasz z niej jak
z aplikacji (PWA) przez [Tailscale](https://tailscale.com), także poza domem. Nic nie jest wystawione do internetu,
a dane nigdy nie opuszczają Twojego komputera.

**Stos:** Python 3.11+ (FastAPI) + SQLite, frontend w czystym JavaScript bez kroku budowania, własne wykresy SVG,
ikony [Lucide](https://lucide.dev). Interfejs jest po polsku.

## Szybki start (dowolny komputer)

```bash
git clone https://github.com/<użytkownik>/<repo>.git budzet && cd budzet
./scripts/dev.sh                                   # tworzy .venv, bazę w data/ i startuje na http://127.0.0.1:8765
.venv/bin/python manage.py create-user ola          # konto logowania (w drugim terminalu; pyta o hasło, min. 10 znaków)
```

Otwórz http://127.0.0.1:8765 i zaloguj się. Na Windowsie użyj WSL albo wykonaj kroki z `scripts/dev.sh` ręcznie.

## Instalacja na stałe na Macu (z dostępem z telefonu)

1. Zainstaluj [Tailscale](https://tailscale.com/download/mac) na Macu i zaloguj się.
   W panelu Tailscale (DNS) włącz **MagicDNS** i **HTTPS Certificates**.
2. W katalogu projektu uruchom:
   ```bash
   ./scripts/install_mac.sh            # inny port: BUDZET_PORT=8792 ./scripts/install_mac.sh
   ```
   Skrypt tworzy środowisko Pythona, bazę z domyślnymi kategoriami, konto logowania, dwie usługi launchd
   (aplikacja na `127.0.0.1:8791` i nocna kopia bazy o 3:15) i włącza `tailscale serve`.
3. Mac nie powinien usypiać: Ustawienia systemowe → Energia → „Zapobiegaj automatycznemu usypianiu,
   gdy ekran jest wyłączony” (albo `sudo pmset -a sleep 0`).
4. Na iPhonie / iPadzie / Androidzie zainstaluj Tailscale, zaloguj się, otwórz adres wypisany przez skrypt
   (`https://<nazwa-komputera>.<tailnet>.ts.net`) i dodaj stronę do ekranu początkowego.

Na Linuksie zrób to samo ręcznie: `uvicorn app.main:app --host 127.0.0.1 --port 8791 --proxy-headers`
jako usługa systemd (z `BUDZET_COOKIE_SECURE=1`), `manage.py backup` w cronie i `tailscale serve --bg 8791`.

### Kolejni użytkownicy
- Dostęp sieciowy: w panelu https://login.tailscale.com/admin udostępnij tylko ten jeden komputer
  (Machines → … → Share) albo zaproś osobę do swojej sieci.
- Konto w aplikacji: `.venv/bin/python manage.py create-user <login>`.

## Konfiguracja

| Zmienna | Znaczenie | Domyślnie |
|---|---|---|
| `BUDZET_DB` | ścieżka do bazy SQLite | `data/budzet.db` |
| `BUDZET_SECRET` | klucz podpisu sesji | losowy, zapisany w `data/.secret` |
| `BUDZET_COOKIE_SECURE` | ciasteczko tylko przez HTTPS | włączone przez `install_mac.sh` |
| `BUDZET_PORT` | port (skrypty) | 8791 (instalacja), 8765 (dev) |
| `BUDZET_BACKUP_DIR` | folder nocnych kopii | `data/backups` |

Wszystko, co osobiste, leży w `data/` (baza, kopie, sekret, logi, własne reguły). Ten folder jest w `.gitignore`.

## Kategorie i reguły

- Domyślne kategorie (`app/seed.py`) tworzą się przy pierwszym uruchomieniu. Potem zmieniasz je w aplikacji:
  nazwy, ikony, grupy, archiwizacja.
- Reguły przypisują kategorię po fragmencie nazwy kontrahenta lub opisu. W kodzie są tylko reguły ogólne
  (sieci sklepów, stacje paliw, apteki, subskrypcje). Reguły dodajesz w aplikacji (Import danych → Reguły)
  albo zaznaczając „zapamiętaj” przy imporcie. Zmiana reguły przenosi też istniejące transakcje.
- **Reguły osobiste w pliku:** skopiuj `rules_local.example.json` do `data/rules_local.json` i wpisz swoich
  kontrahentów (pracodawca, własne konta, wynajmujący itp.). Plik jest wczytywany przy starcie, gdy się zmieni.
  Dzięki temu takie dane nie trafiają do repozytorium.

## Import danych
- **CSV z banku:** parser sam rozpoznaje bank, nagłówek, kodowanie (UTF-8 / Windows-1250) i separator.
  Ponowny import tego samego okresu nie dubluje operacji. Obsługiwane: mBank, ING, Pekao, Revolut.
- **Excel:** arkusz w układzie grupa | pozycja | kolumny miesięcy, rok nad nagłówkiem, wydatki jako kwoty ujemne.
  Kwoty trafiają do planu; minione miesiące mogą też zostać zapisane jako wykonanie.
- **Przelewy między własnymi kontami** przypisz do „Przelewy własne”: nie liczą się do sum.
- **Kredyt:** harmonogram z banku jako CSV z kolumnami `lp, termin, rata, kapital, odsetki, pozostaly_kapital`.

## Kopie zapasowe
- Co noc: `data/backups/budzet-RRRRMMDD-HHMMSS.db`, trzymane 30 ostatnich.
- Ręcznie w aplikacji: Ustawienia → pobierz bazę (.db) lub eksport (.json).
- Przywrócenie: z pliku JSON w aplikacji albo podmiana `data/budzet.db` na kopię przy zatrzymanej usłudze
  (`launchctl bootout gui/$(id -u)/pl.budzet.app`).

## Aktualizacja
`./scripts/update.sh` (albo przycisk w Ustawieniach): pobiera kod z `origin/main`, instaluje zależności,
robi kopię bazy i restartuje usługę. Uwaga: robi `git reset --hard`, więc własne zmiany w kodzie trzymaj
w swoim forku.

## Bezpieczeństwo
- Aplikacja słucha tylko na `127.0.0.1`; z zewnątrz dostęp wyłącznie przez Tailscale (HTTPS, WireGuard).
  Nie używaj Tailscale Funnel ani przekierowania portów.
- Hasła scrypt, ciasteczko sesji `HttpOnly` + `SameSite=Strict` + `Secure`, limit prób logowania.
- Nagłówki CSP / X-Frame-Options, brak zewnętrznych skryptów i CDN.
- Aplikacja nie łączy się z bankami; dane przychodzą tylko z plików, które sam wczytasz.
- Service worker cache'uje tylko pliki aplikacji, nie dane. Włącz szyfrowanie dysku (FileVault).

## Rozwój
```bash
./scripts/dev.sh                    # http://127.0.0.1:8765 z automatycznym przeładowaniem
.venv/bin/python -m pytest -q       # testy (pliki testowe generuje tests/make_fixtures.py)
```

## Licencja
MIT, zobacz [LICENSE](LICENSE). Ikony: Lucide, licencja ISC.
