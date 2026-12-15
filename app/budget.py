"""Logika budżetu: podsumowania miesiąca i roku, saldo przeniesione, importy."""
from __future__ import annotations

import sqlite3
from datetime import date

from app.db import get_setting
from app.importers.excel import ExcelEntry, norm


def month_range(year: int, month: int) -> tuple[str, str]:
    start = date(year, month, 1)
    end = date(year + (month == 12), month % 12 + 1, 1)
    return start.isoformat(), end.isoformat()


def categories(conn: sqlite3.Connection, include_archived: bool = False) -> list[dict]:
    sql = "SELECT * FROM categories"
    if not include_archived:
        sql += " WHERE archived = 0"
    sql += " ORDER BY parent_id IS NOT NULL, sort, name"
    return [dict(r) for r in conn.execute(sql)]


def category_tree(conn: sqlite3.Connection, include_archived: bool = False) -> list[dict]:
    cats = categories(conn, include_archived)
    groups = [dict(c, children=[]) for c in cats if c["parent_id"] is None]
    by_id = {g["id"]: g for g in groups}
    for c in cats:
        if c["parent_id"] is not None and c["parent_id"] in by_id:
            by_id[c["parent_id"]]["children"].append(c)
    return groups


def _opening(conn) -> tuple[int, str | None]:
    bal = int(get_setting(conn, "opening_balance_cents", "0") or 0)
    om = get_setting(conn, "opening_month")
    if not om:
        row = conn.execute("SELECT MIN(year * 100 + month) FROM plans").fetchone()[0]
        trow = conn.execute("SELECT MIN(substr(date, 1, 7)) FROM transactions").fetchone()[0]
        candidates = []
        if row:
            candidates.append(f"{row // 100:04d}-{row % 100:02d}")
        if trow:
            candidates.append(trow)
        om = min(candidates) if candidates else None
    return bal, om


def _kind_map(conn) -> dict[int, str]:
    return {r["id"]: r["kind"] for r in conn.execute("SELECT id, kind FROM categories")}


def carryover(conn: sqlite3.Connection, year: int, month: int) -> dict:
    """Saldo na początek miesiąca: wg planu (jak w Excelu) i rzeczywiste (z transakcji)."""
    bal, om = _opening(conn)
    key = f"{year:04d}-{month:02d}"
    if not om or key <= om:
        return {"plan": bal, "actual": bal}
    oy, omm = int(om[:4]), int(om[5:7])
    kinds = _kind_map(conn)
    plan = bal
    for r in conn.execute(
        "SELECT category_id, amount_cents FROM plans WHERE (year * 100 + month) >= ? AND (year * 100 + month) < ?",
        (oy * 100 + omm, year * 100 + month),
    ):
        k = kinds.get(r["category_id"])
        if k == "income":
            plan += r["amount_cents"]
        elif k == "expense":
            plan -= r["amount_cents"]
    actual = bal + (conn.execute(
        """SELECT COALESCE(SUM(t.amount_cents), 0) FROM transactions t
           LEFT JOIN categories c ON c.id = t.category_id
           WHERE t.date >= ? AND t.date < ? AND COALESCE(c.kind, '') != 'transfer'""",
        (f"{om}-01", f"{key}-01"),
    ).fetchone()[0])
    return {"plan": plan, "actual": actual}


def month_summary(conn: sqlite3.Connection, year: int, month: int) -> dict:
    start, end = month_range(year, month)
    plans = {r["category_id"]: r["amount_cents"] for r in conn.execute(
        "SELECT category_id, amount_cents FROM plans WHERE year = ? AND month = ?", (year, month))}
    actuals: dict[int | None, int] = {}
    counts: dict[int | None, int] = {}
    for r in conn.execute(
        "SELECT category_id, SUM(amount_cents) s, COUNT(*) n FROM transactions WHERE date >= ? AND date < ? GROUP BY category_id",
        (start, end),
    ):
        actuals[r["category_id"]] = r["s"]
        counts[r["category_id"]] = r["n"]

    tree = category_tree(conn)
    totals = {"plan_income": 0, "plan_expense": 0, "actual_income": 0, "actual_expense": 0}
    groups = []
    for g in tree:
        sign = -1 if g["kind"] == "expense" else 1
        items = []
        gp = ga = 0
        for c in [g, *g["children"]]:
            p = plans.get(c["id"], 0)
            a = sign * actuals.get(c["id"], 0)
            if c is g and not p and not a:
                continue
            items.append({
                "id": c["id"], "name": c["name"] if c is not g else f"{c['name']} (ogólne)",
                "icon": c["icon"], "color": c["color"], "plan": p, "actual": a,
                "count": counts.get(c["id"], 0),
            })
            gp += p
            ga += a
        groups.append({"id": g["id"], "name": g["name"], "kind": g["kind"], "icon": g["icon"],
                       "color": g["color"], "plan": gp, "actual": ga, "items": items})
        if g["kind"] == "income":
            totals["plan_income"] += gp
            totals["actual_income"] += ga
        elif g["kind"] == "expense":
            totals["plan_expense"] += gp
            totals["actual_expense"] += ga

    unc = actuals.get(None, 0)
    unc_income = conn.execute(
        "SELECT COALESCE(SUM(amount_cents),0) FROM transactions WHERE category_id IS NULL AND date >= ? AND date < ? AND amount_cents > 0",
        (start, end)).fetchone()[0]
    unc_expense = unc_income - unc
    totals["actual_income"] += unc_income
    totals["actual_expense"] += unc_expense

    tr = conn.execute(
        """SELECT COALESCE(SUM(CASE WHEN t.amount_cents < 0 THEN -t.amount_cents END), 0),
                  COALESCE(SUM(CASE WHEN t.amount_cents > 0 THEN t.amount_cents END), 0)
           FROM transactions t JOIN categories c ON c.id = t.category_id
           WHERE c.kind = 'transfer' AND t.date >= ? AND t.date < ?""", (start, end)).fetchone()
    opening = carryover(conn, year, month)
    return {
        "transfers": {"out": tr[0], "in": tr[1]},
        "year": year, "month": month, "groups": groups, "totals": totals,
        "uncategorized": {"income": unc_income, "expense": unc_expense, "count": counts.get(None, 0)},
        "opening": opening,
        "closing": {
            "plan": opening["plan"] + totals["plan_income"] - totals["plan_expense"],
            "actual": opening["actual"] + totals["actual_income"] - totals["actual_expense"],
        },
    }


def year_summary(conn: sqlite3.Connection, year: int) -> dict:
    months = []
    for m in range(1, 13):
        s = month_summary(conn, year, m)
        months.append({"month": m, **s["totals"], "closing": s["closing"]})
    # Struktura roczna wg podkategorii
    kinds = {}
    for r in conn.execute("""
        SELECT c.id, c.name, c.icon, c.color, c.kind, c.parent_id, p.name AS parent_name,
               p.color AS parent_color
        FROM categories c LEFT JOIN categories p ON p.id = c.parent_id"""):
        kinds[r["id"]] = dict(r)
    start, end = f"{year}-01-01", f"{year + 1}-01-01"
    actual_by_cat = {r[0]: r[1] for r in conn.execute(
        "SELECT category_id, SUM(amount_cents) FROM transactions WHERE date >= ? AND date < ? GROUP BY category_id",
        (start, end))}
    plan_by_cat = {r[0]: r[1] for r in conn.execute(
        "SELECT category_id, SUM(amount_cents) FROM plans WHERE year = ? GROUP BY category_id", (year,))}

    def structure(kind: str, source: str) -> list[dict]:
        out = []
        data = actual_by_cat if source == "actual" else plan_by_cat
        sign = -1 if (kind == "expense" and source == "actual") else 1
        for cid, val in data.items():
            c = kinds.get(cid)
            if not c or c["kind"] != kind:
                continue
            v = sign * val
            if v <= 0:
                continue
            out.append({"id": cid, "name": c["name"], "icon": c["icon"],
                        "group": c["parent_name"] or c["name"], "color": c["color"], "value": v})
        return sorted(out, key=lambda x: -x["value"])

    totals = {k: sum(m[k] for m in months) for k in ("plan_income", "plan_expense", "actual_income", "actual_expense")}
    return {
        "year": year, "months": months, "totals": totals,
        "income": {"actual": structure("income", "actual"), "plan": structure("income", "plan")},
        "expense": {"actual": structure("expense", "actual"), "plan": structure("expense", "plan")},
    }


def copy_plan(conn: sqlite3.Connection, year: int, month: int, overwrite: bool = False) -> int:
    py, pm = (year, month - 1) if month > 1 else (year - 1, 12)
    rows = conn.execute("SELECT category_id, amount_cents FROM plans WHERE year = ? AND month = ?", (py, pm)).fetchall()
    n = 0
    for r in rows:
        if overwrite:
            conn.execute(
                "INSERT INTO plans VALUES (?, ?, ?, ?) ON CONFLICT(year, month, category_id) DO UPDATE SET amount_cents = excluded.amount_cents",
                (year, month, r["category_id"], r["amount_cents"]))
        else:
            conn.execute("INSERT OR IGNORE INTO plans VALUES (?, ?, ?, ?)", (year, month, r["category_id"], r["amount_cents"]))
        n += conn.execute("SELECT changes()").fetchone()[0]
    return n


# ---------- kategoryzacja ----------

def suggest_category(conn: sqlite3.Connection, text: str, counterparty: str | None = None) -> int | None:
    """Najdłuższy pasujący wzorzec reguły. Jeśli podano kontrahenta, reguły pasujące do niego mają
    pierwszeństwo (np. "jan kowalski" wygrywa z tytułem "przelew środków")."""
    rules = [(r["pattern"].lower(), r["category_id"]) for r in conn.execute("SELECT pattern, category_id FROM rules")]

    def best_in(t: str):
        best = None
        for p, cid in rules:
            if p and p in t and (best is None or len(p) > len(best[0])):
                best = (p, cid)
        return best[1] if best else None

    # Bramki płatności (PayPro, PayU…) to nie sklep: tam decyduje opis (np. adres zalando.pl w tytule BLIK).
    if not counterparty or not any(g in counterparty.lower() for g in PAYMENT_GATEWAYS):
        if counterparty:
            cid = best_in(counterparty.lower())
            if cid:
                return cid
        return best_in((text or "").lower())
    # Kontrahent to bramka: reguły z nazwą bramki ("autopay", "payu"…) są tylko ostatecznością,
    # żeby nie przebiły krótszej nazwy sklepu z opisu (np. "tauron").
    shop = [(p, c) for p, c in rules if not any(g in p for g in PAYMENT_GATEWAYS)]
    t = (text or "").lower()
    best = None
    for p, cid in shop:
        if p and p in t and (best is None or len(p) > len(best[0])):
            best = (p, cid)
    return best[1] if best else best_in(t)


PAYMENT_GATEWAYS = ("paypro", "payu", "autopay", "przelewy24", "tpay", "blue media", "paynow", "dotpay", "imoje")


# ---------- import z Excela ----------

def _find_or_create(conn, group: str, name: str, kind: str, cache: dict) -> tuple[int, bool]:
    key = (norm(group), norm(name), kind)
    if key in cache:
        return cache[key], False
    created = False
    gid = None
    for r in conn.execute("SELECT id, name FROM categories WHERE parent_id IS NULL AND kind = ?", (kind,)):
        if norm(r["name"]) == norm(group):
            gid = r["id"]
            break
    if gid is None:
        gid = conn.execute(
            "INSERT INTO categories(parent_id, name, kind, icon, color, sort) VALUES (NULL, ?, ?, '📁', '#8a8f98', 50)",
            (group, kind)).lastrowid
        created = True
    children = conn.execute("SELECT id, name FROM categories WHERE parent_id = ?", (gid,)).fetchall()
    cid = next((c["id"] for c in children if norm(c["name"]) == norm(name)), None)
    if cid is None:
        prefixed = [c["id"] for c in children if norm(c["name"]).startswith(norm(name))]
        cid = prefixed[0] if len(prefixed) == 1 else None
    if cid is None:
        cid = conn.execute(
            "INSERT INTO categories(parent_id, name, kind, icon, color, sort) "
            "SELECT ?, ?, ?, '•', color, 99 FROM categories WHERE id = ?",
            (gid, name, kind, gid)).lastrowid
        created = True
    cache[key] = cid
    return cid, created


def apply_excel(conn: sqlite3.Connection, entries: list[ExcelEntry], actuals_before: str | None) -> dict:
    """Zapisuje plan z arkusza. Dla miesięcy przed `actuals_before` (YYYY-MM) tworzy też
    transakcje „wykonania”, żeby historia z Excela była widoczna w przeglądach."""
    cache: dict = {}
    created_cats = 0
    plans = txs = 0
    for e in entries:
        cid, created = _find_or_create(conn, e.group, e.name, e.kind, cache)
        created_cats += created
        amount = abs(e.amount_cents)
        conn.execute(
            "INSERT INTO plans VALUES (?, ?, ?, ?) ON CONFLICT(year, month, category_id) DO UPDATE SET amount_cents = excluded.amount_cents",
            (e.year, e.month, cid, amount))
        plans += 1
        if actuals_before and f"{e.year:04d}-{e.month:02d}" < actuals_before:
            signed = -amount if e.kind == "expense" else amount
            h = f"excel|{e.year}|{e.month}|{cid}"
            conn.execute(
                """INSERT INTO transactions(date, amount_cents, category_id, description, source, import_hash)
                   VALUES (?, ?, ?, ?, 'excel', ?)
                   ON CONFLICT(import_hash) DO UPDATE SET amount_cents = excluded.amount_cents""",
                (f"{e.year:04d}-{e.month:02d}-01", signed, cid, f"{e.name} (z Excela)", h))
            txs += 1
    return {"plans": plans, "transactions": txs, "created_categories": created_cats}


def assign_refunds(conn: sqlite3.Connection) -> int:
    """Zwroty i anulowania kartowe przenosi do kategorii zakupu, którego dotyczą, żeby kategoria
    (np. Zalando) pokazywała kwotę po zwrotach. Kolejność: sklep z opisu (reguła), potem zakup
    o tej samej kwocie w ciągu 60 dni przed zwrotem."""
    row = conn.execute("SELECT c.id FROM categories c JOIN categories p ON p.id = c.parent_id "
                       "WHERE c.name = 'zwroty i korekty kartowe' AND c.kind = 'expense'").fetchone()
    if not row:
        return 0
    korekty = row[0]
    rules = [(r[0].lower(), r[1]) for r in conn.execute(
        "SELECT r.pattern, r.category_id FROM rules r JOIN categories c ON c.id = r.category_id "
        "WHERE c.kind = 'expense' AND r.category_id != ?", (korekty,))]
    rules = [(p, c) for p, c in rules if p and not any(g in p for g in PAYMENT_GATEWAYS)]
    moved = 0
    for t in conn.execute("SELECT id, date, amount_cents, description, counterparty FROM transactions WHERE category_id = ?",
                          (korekty,)).fetchall():
        desc = f"{t[3] or ''} {t[4] or ''}".lower()
        best = None
        for p, cid in rules:
            if p in desc and (best is None or len(p) > len(best[0])):
                best = (p, cid)
        cid = best[1] if best else None
        if cid is None:
            m = conn.execute(
                "SELECT t.category_id FROM transactions t JOIN categories c ON c.id = t.category_id "
                "WHERE c.kind = 'expense' AND t.category_id != ? AND t.amount_cents = ? "
                "AND t.date <= ? AND t.date >= date(?, '-60 days') ORDER BY t.date DESC LIMIT 1",
                (korekty, -abs(t[2]), t[1], t[1])).fetchone()
            cid = m[0] if m else None
        if cid:
            conn.execute("UPDATE transactions SET category_id = ? WHERE id = ?", (cid, t[0]))
            moved += 1
    return moved
