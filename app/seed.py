"""Domyślne kategorie i reguły przypisywania kategorii.

Reguły ogólne (sieci sklepów, stacje paliw, bramki płatności) są w kodzie. Reguły osobiste
(kontrahenci, pracodawcy, własne konta, numery telefonów) trzymaj w pliku lokalnym
`data/rules_local.json`, który nie trafia do repozytorium. Wzór: `rules_local.example.json`.
"""
from __future__ import annotations

import json
import sqlite3

# (nazwa grupy, rodzaj, ikona, kolor, [(podkategoria, ikona), ...])
DEFAULT_CATEGORIES: list[tuple[str, str, str, str, list[tuple[str, str]]]] = [
    ("Przychody", "income", "💰", "#2f9e77", [
        ("wypłata", "💼"), ("premie i dodatki", "➕"), ("odsetki", "🏦"),
        ("wypłata ubezpieczenia", "🛡️"), ("inne przychody", "💵"),
    ]),
    ("Wydatki stałe", "expense", "🏠", "#d9643a", [
        ("kredyt mieszkanie", "🏠"), ("nadpłata kredytu", "📉"), ("czynsz", "🔑"),
        ("prąd", "⚡"), ("internet", "🌐"), ("telefon", "📱"), ("ubezpieczenia", "🛡️"),
        ("subskrypcje", "📺"), ("jedzenie", "🛒"), ("paliwo", "⛽"), ("żłobek", "🧸"),
    ]),
    ("Wydatki zmienne", "expense", "🎲", "#e0a526", [
        ("auto", "🚗"), ("zakupy online", "🛍️"), ("ubrania", "👗"), ("dom", "🛋️"),
        ("jedzenie na mieście", "🍔"), ("zdrowie i uroda", "💊"), ("transport", "🚕"),
        ("wakacje", "🏖️"), ("święta", "🎄"), ("prezenty i uroczystości", "🎉"), ("podatki", "🧾"),
    ]),
    ("Przelewy własne", "transfer", "🔁", "#8a8f98", [("między kontami", "🔁")]),
]


def seed_categories(conn: sqlite3.Connection) -> int:
    """Tworzy domyślne kategorie, jeśli baza jest pusta. Zwraca liczbę utworzonych."""
    if conn.execute("SELECT COUNT(*) FROM categories").fetchone()[0]:
        return 0
    created = 0
    for gi, (group, kind, icon, color, subs) in enumerate(DEFAULT_CATEGORIES):
        cur = conn.execute(
            "INSERT INTO categories(parent_id, name, kind, icon, color, sort) VALUES (NULL, ?, ?, ?, ?, ?)",
            (group, kind, icon, color, gi),
        )
        created += 1
        for si, (name, sicon) in enumerate(subs):
            conn.execute(
                "INSERT INTO categories(parent_id, name, kind, icon, color, sort) VALUES (?, ?, ?, ?, ?, ?)",
                (cur.lastrowid, name, kind, sicon, color, si),
            )
            created += 1
    conn.commit()
    return created


# Przelewy między własnymi kontami nie są ani przychodem, ani wydatkiem;
# techniczne operacje kartowe (blokady, zwroty) korygują wydatki.
TRANSFER_PATTERNS = ["przelew własny", "przelew wlasny", "moje drugie konto", "oszczędności",
                     "przelew na rachunek własny", "przelew środków", "nabycie j.u.", "odkupienie j.u."]
CARD_PATTERNS = ["nierozliczonej transakcji", "anulowanie transakcji", "rozliczenie transakcji", "zwrot transakcji",
                 "zwrot płatności kartą"]

_FUEL = ["orlen", "shell", "circle k", "bp-", "bp ", "moya", "lotos", "amic", "mol polska", "huzar", "statoil",
         "totalenergies", "total energies", "anwim", "watis", "slovnaft", "e.leclerc stacja", "stacja paliw"]
_GROCERIES = ["biedronka", "lidl", "żabka", "zabka", "kaufland", "auchan", "carrefour", "netto", "dino ",
              "stokrotka", "lewiatan", "aldi", "spar ", "piekarnia", "bakery", "frisco"]
_ONLINE = ["allegro", "amazon", "empik", "smyk", "lego polska", "pepco", "inpost", "temu", "aliexpress",
           "rtv euro agd", "mediaexpert", "media expert", "x-kom", "morele"]
_CLOTHES = ["zalando", "hm.com", "reserved", "ccc ", "sinsay", "cropp", "decathlon", "shein"]
_HOME = ["ikea", "jysk", "castorama", "leroy merlin", "home and you"]
_EATING_OUT = ["uber eats", "uber * eats", "glovo", "pyszne.pl", "wolt", "mcdonalds", "kfc", "starbucks",
               "costa coffee", "restauracja", "pizza", "sushi", "kebab", "bar mleczny"]
_HEALTH = ["apteka", "doz ", "gemini.pl", "rossmann", "hebe", "douglas", "sephora", "notino", "super-pharm",
           "medicover", "luxmed", "lux med", "diagnostyka"]
_TRANSPORT = ["uber rides", "bolt.eu", "freenow", "free now", "koleo", "pkp intercity", "jakdojade", "skycash"]
_SUBSCRIPTIONS = ["netflix", "spotify", "prime video", "disney plus", "hbo max", "max.com", "youtube premium",
                  "apple.com/bill", "google one", "icloud"]

GENERIC_RULES: dict[str, tuple[str, str]] = {
    **{p: ("paliwo", "expense") for p in _FUEL},
    **{p: ("jedzenie", "expense") for p in _GROCERIES},
    **{p: ("zakupy online", "expense") for p in _ONLINE},
    **{p: ("ubrania", "expense") for p in _CLOTHES},
    **{p: ("dom", "expense") for p in _HOME},
    **{p: ("jedzenie na mieście", "expense") for p in _EATING_OUT},
    **{p: ("zdrowie i uroda", "expense") for p in _HEALTH},
    **{p: ("transport", "expense") for p in _TRANSPORT},
    **{p: ("subskrypcje", "expense") for p in _SUBSCRIPTIONS},
    "myjnia": ("auto", "expense"),
    "naliczone odsetki": ("odsetki", "income"), "podatek od odset": ("odsetki", "income"),
}


def _find_child(conn, name: str, kind: str) -> int | None:
    """Id podkategorii o danej nazwie (opcjonalnie "nazwa@grupa")."""
    from app.importers.excel import norm
    group = None
    if "@" in name:
        name, group = name.split("@", 1)
    for r in conn.execute(
        "SELECT c.id, c.name, g.name AS gname FROM categories c JOIN categories g ON g.id = c.parent_id "
        "WHERE c.kind = ? AND c.archived = 0 ORDER BY c.id", (kind,)):
        if norm(r[1]) == norm(name) and (group is None or norm(r[2]) == norm(group)):
            return r[0]
    return None


def _categorize_uncategorized(conn: sqlite3.Connection) -> int:
    from app.budget import suggest_category
    n = 0
    for t in conn.execute("SELECT id, description, counterparty FROM transactions WHERE category_id IS NULL").fetchall():
        cid = suggest_category(conn, f"{t[2]} {t[1]}", t[2])
        if cid:
            conn.execute("UPDATE transactions SET category_id = ? WHERE id = ?", (cid, t[0]))
            n += 1
    return n


def ensure_defaults(conn: sqlite3.Connection) -> dict:
    """Jednorazowo (flaga w settings) dodaje domyślne reguły i przypisuje nimi nieprzypisane transakcje."""
    from app.db import get_setting, set_setting

    if get_setting(conn, "defaults_v1"):
        return {}
    # kategoria dla przelewów własnych
    tr = conn.execute(
        "SELECT c.id FROM categories c JOIN categories g ON g.id = c.parent_id WHERE g.kind = 'transfer' ORDER BY c.sort LIMIT 1"
    ).fetchone()
    if tr:
        transfer_id = tr[0]
    else:
        gid = conn.execute(
            "INSERT INTO categories(parent_id, name, kind, icon, color, sort) VALUES (NULL, 'Przelewy własne', 'transfer', '🔁', '#8a8f98', 90)"
        ).lastrowid
        transfer_id = conn.execute(
            "INSERT INTO categories(parent_id, name, kind, icon, color, sort) VALUES (?, 'między kontami', 'transfer', '🔁', '#8a8f98', 0)", (gid,)
        ).lastrowid
    # korekty kartowe i zakupy za kogoś są w wydatkach, więc zwroty zmniejszają wydatki
    grp = conn.execute(
        "SELECT id FROM categories WHERE parent_id IS NULL AND kind = 'expense' ORDER BY (lower(name) LIKE '%zmienn%') DESC, sort LIMIT 1"
    ).fetchone()
    card_id = None
    if grp:
        for name, icon, sort in (("zakupy za kogoś (zwracane)", "🤝", 97), ("zwroty i korekty kartowe", "↩️", 98)):
            row = conn.execute("SELECT id FROM categories WHERE parent_id = ? AND name = ?", (grp[0], name)).fetchone()
            cid = row[0] if row else conn.execute(
                "INSERT INTO categories(parent_id, name, kind, icon, color, sort) "
                "SELECT ?, ?, 'expense', ?, color, ? FROM categories WHERE id = ?", (grp[0], name, icon, sort, grp[0])
            ).lastrowid
            if name.startswith("zwroty"):
                card_id = cid
    for p in TRANSFER_PATTERNS:
        conn.execute("INSERT OR IGNORE INTO rules(pattern, category_id) VALUES (?, ?)", (p, transfer_id))
    if card_id:
        for p in CARD_PATTERNS:
            conn.execute("INSERT OR IGNORE INTO rules(pattern, category_id) VALUES (?, ?)", (p, card_id))
    for pattern, (name, kind) in GENERIC_RULES.items():
        cid = _find_child(conn, name, kind)
        if cid:
            conn.execute("INSERT OR IGNORE INTO rules(pattern, category_id) VALUES (?, ?)", (pattern, cid))
    n = _categorize_uncategorized(conn)
    set_setting(conn, "defaults_v1", "1")
    conn.commit()
    return {"categorized": n}


def apply_local_rules(conn: sqlite3.Connection) -> dict:
    """Wczytuje reguły osobiste z data/rules_local.json (jeśli plik istnieje).

    Format: {"wzorzec": "podkategoria"} albo {"wzorzec": ["podkategoria@grupa", "expense|income|transfer"]}.
    Plik jest wczytywany tylko po zmianie (skrót w settings), a istniejących reguł nie nadpisuje,
    więc zmiany i usunięcia zrobione w aplikacji mają pierwszeństwo.
    """
    import hashlib

    from app.db import db_path, get_setting, set_setting

    path = db_path().parent / "rules_local.json"
    if not path.exists():
        return {}
    raw = path.read_bytes()
    digest = hashlib.sha256(raw).hexdigest()
    if get_setting(conn, "rules_local_sha256") == digest:
        return {}
    data = json.loads(raw.decode("utf-8"))
    added, missing = 0, []
    for pattern, target in data.items():
        if pattern.startswith("_"):
            continue
        name, kinds = (target, ("expense", "income", "transfer")) if isinstance(target, str) else (target[0], (target[1],))
        cid = next((c for c in (_find_child(conn, name, k) for k in kinds) if c), None)
        if not cid:
            missing.append(name)
            continue
        added += conn.execute("INSERT OR IGNORE INTO rules(pattern, category_id) VALUES (?, ?)",
                              (pattern.strip().lower(), cid)).rowcount
    n = _categorize_uncategorized(conn) if added else 0
    set_setting(conn, "rules_local_sha256", digest)
    conn.commit()
    return {"added": added, "categorized": n, "missing_categories": sorted(set(missing))}
