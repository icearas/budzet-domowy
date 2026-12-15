"""Plan roczny z prognozą: pozycje stałe (wypłaty, czynsz, raty…), większe wydatki jednorazowe,
wydatki zmienne ze średniej z ostatnich miesięcy i rata kredytu z harmonogramu (zakładka Kredyt).

Dane w settings["forecast"] (JSON). Kwoty w groszach, zawsze dodatnie; znak wynika z rodzaju kategorii.
"""
from __future__ import annotations

import json
import sqlite3
import uuid
from datetime import date

from app import loan
from app.budget import carryover, month_range
from app.db import get_setting, set_setting

KEY = "forecast"
FREQS = ("monthly", "quarterly", "yearly", "once")


def load(conn: sqlite3.Connection) -> dict:
    raw = get_setting(conn, KEY)
    data = json.loads(raw) if raw else {}
    data.setdefault("items", [])
    data.setdefault("variable", {})
    data.setdefault("avg_months", 3)
    data.setdefault("include_loan", True)
    data.setdefault("start_override", None)
    data.setdefault("excluded", [])
    return data


def save(conn: sqlite3.Connection, data: dict) -> None:
    data["saved"] = True
    for it in data.get("items", []):
        it.setdefault("id", uuid.uuid4().hex[:10])
    set_setting(conn, KEY, json.dumps(data, ensure_ascii=False, separators=(",", ":")))


def _ym(y: int, m: int) -> str:
    return f"{y:04d}-{m:02d}"


def _shift(y: int, m: int, d: int) -> tuple[int, int]:
    t = y * 12 + (m - 1) + d
    return t // 12, t % 12 + 1


def item_amount(it: dict, y: int, m: int) -> int:
    """Kwota pozycji w danym miesiącu (0, jeśli w tym miesiącu nie występuje)."""
    key = _ym(y, m)
    if it.get("start") and key < it["start"]:
        return 0
    if it.get("end") and key > it["end"]:
        return 0
    f = it.get("freq", "monthly")
    amt = int(it.get("amount_cents") or 0)
    if f == "monthly":
        return amt
    if f == "quarterly":
        return amt if (m - int(it.get("month") or 1)) % 3 == 0 else 0
    if f == "yearly":
        return amt if m == int(it.get("month") or 1) else 0
    if f == "once":
        return amt if (y == int(it.get("year") or 0) and m == int(it.get("month") or 0)) else 0
    return 0


def _categories(conn) -> dict[int, dict]:
    return {r["id"]: {"id": r["id"], "name": r["name"], "kind": r["kind"], "parent_id": r["parent_id"], "icon": r["icon"],
                      "group": r["gname"]}
            for r in conn.execute("SELECT c.id, c.name, c.kind, c.parent_id, c.icon, g.name AS gname FROM categories c "
                                  "LEFT JOIN categories g ON g.id = c.parent_id WHERE c.archived = 0")}


def _loan_payments(conn) -> tuple[int | None, dict[str, int], int]:
    """(kategoria raty, rata wg miesiąca z harmonogramu, pierwsza rata) albo (None, {}, 0)."""
    data = loan.load(conn)
    sched = data.get("schedule") or []
    cid = loan._cat_id(conn, loan.PAYMENT_CATEGORY)
    if not sched or cid is None:
        return None, {}, 0
    return cid, {r["due"][:7]: r["payment"] for r in sched}, sched[0]["payment"]


def averages(conn, today: date, months: int, kind: str = "expense") -> dict[int, int]:
    """Średnia miesięczna kwota w kategorii (wydatki lub przychody) z ostatnich `months` pełnych miesięcy."""
    y, m = _shift(today.year, today.month, -months)
    start = month_range(y, m)[0]
    end = month_range(today.year, today.month)[0]
    sign = -1 if kind == "expense" else 1
    out = {}
    for r in conn.execute(
        "SELECT t.category_id, SUM(t.amount_cents) s FROM transactions t JOIN categories c ON c.id = t.category_id "
        "WHERE c.kind = ? AND t.date >= ? AND t.date < ? GROUP BY t.category_id", (kind, start, end)):
        v = (r["s"] or 0) * sign
        if v > 0:
            out[r["category_id"]] = round(v / months)
    return out


STARTER_SKIP = {"wypłata ubezpieczenia", "odsetki", "inne przychody", "jedzenie", "paliwo", "kredyt auto",
                "kredyt mieszkanie", "nadpłata kredytu", "zwroty i korekty kartowe"}


def starter_items(conn, today: date) -> list[dict]:
    """Propozycja na start: przychody i opłaty z grupy "Wydatki stałe" ze średniej z 3 miesięcy (zaokr. do 10 zł)."""
    cats = _categories(conn)
    out = []
    for kind in ("income", "expense"):
        for cid, v in sorted(averages(conn, today, 3, kind).items(), key=lambda kv: -kv[1]):
            c = cats.get(cid)
            if not c or c["name"] in STARTER_SKIP:
                continue
            if kind == "expense" and c["group"] != "Wydatki stałe":
                continue
            amt = max(1000, round(v / 1000) * 1000)
            name = f'{c["name"]} {c["group"]}' if c["name"] in ("wypłata", "dodatki") else c["name"]
            out.append({"id": f"s{cid}", "name": name, "category_id": cid, "amount_cents": amt, "freq": "monthly"})
    return out


def build(conn: sqlite3.Connection, year: int, today: date | None = None) -> dict:
    today = today or date.today()
    data = load(conn)
    draft = not data.get("saved")
    if draft:
        data["items"] = starter_items(conn, today)
    cats = _categories(conn)
    items = [it for it in data["items"] if it.get("category_id") in cats]
    loan_cid, loan_by_month, loan_first = _loan_payments(conn)
    use_loan = bool(loan_cid) and data["include_loan"]

    covered = {it["category_id"] for it in items}
    if use_loan:
        covered.add(loan_cid)
    n = int(data.get("avg_months") or 3)
    avg3, avg6 = averages(conn, today, 3), averages(conn, today, 6)
    skip_names = {"zwroty i korekty kartowe", "nadpłata kredytu", "kredyt auto", "kredyt mieszkanie"}
    variable = []
    for cid in sorted(set(avg3) | set(avg6) | {int(k) for k in data["variable"]}):
        c = cats.get(cid)
        if not c or c["kind"] != "expense" or cid in covered or cid in data["excluded"] or c["name"] in skip_names:
            continue
        sug = (avg3 if n == 3 else avg6).get(cid, 0)
        override = data["variable"].get(str(cid))
        amount = int(override) if override is not None else sug
        variable.append({"category_id": cid, "name": c["name"], "group": c["group"], "icon": c["icon"],
                         "avg3": avg3.get(cid, 0), "avg6": avg6.get(cid, 0), "amount": amount, "edited": override is not None})
    variable.sort(key=lambda v: -v["amount"])
    var_total = sum(v["amount"] for v in variable)

    # prognoza od następnego miesiąca; saldo startowe = saldo rzeczywiste po bieżącym miesiącu (albo ręczne)
    cur = _shift(today.year, today.month, 1)
    computed_start = carryover(conn, *cur)["actual"]
    start_balance = int(data["start_override"]) if data.get("start_override") is not None else computed_start
    rows = []
    # saldo narastające liczymy od bieżącego miesiąca; jeśli rok jest późniejszy, dochodzimy do niego prognozą
    bal = start_balance
    y, m = cur
    pre = []
    while (y, m) < (year, 1):
        pre.append((y, m))
        y, m = _shift(y, m, 1)

    def forecast_month(y: int, m: int) -> dict:
        inc = fixed = once = 0
        per_cat: dict[int, int] = {}
        lines = []
        for it in items:
            a = item_amount(it, y, m)
            if not a:
                continue
            kind = cats[it["category_id"]]["kind"]
            if kind == "income":
                inc += a
            elif it.get("freq") == "once":
                once += a
            else:
                fixed += a
            per_cat[it["category_id"]] = per_cat.get(it["category_id"], 0) + a
            lines.append({"name": it.get("name") or cats[it["category_id"]]["name"], "amount": a, "kind": kind,
                          "once": it.get("freq") == "once"})
        if use_loan:
            key = _ym(y, m)
            a = loan_by_month.get(key) or (loan_first if key < min(loan_by_month) else 0)
            if a:
                fixed += a
                per_cat[loan_cid] = per_cat.get(loan_cid, 0) + a
                lines.append({"name": "Rata kredytu (harmonogram)", "amount": a, "kind": "expense", "once": False})
        return {"income": inc, "fixed": fixed, "once": once, "variable": var_total, "per_category": per_cat, "lines": lines}

    bal_novar = bal
    for (py, pm) in pre:
        f = forecast_month(py, pm)
        bal += f["income"] - f["fixed"] - f["once"] - f["variable"]
        bal_novar += f["income"] - f["fixed"] - f["once"]

    for mm in range(1, 13):
        if (year, mm) < cur:
            s, e = month_range(year, mm)
            r = conn.execute(
                "SELECT COALESCE(SUM(CASE WHEN c.kind='income' THEN t.amount_cents END),0), "
                "COALESCE(-SUM(CASE WHEN c.kind='expense' OR (c.kind IS NULL AND t.amount_cents<0) THEN t.amount_cents END),0) "
                "FROM transactions t LEFT JOIN categories c ON c.id = t.category_id WHERE t.date >= ? AND t.date < ?",
                (s, e)).fetchone()
            rows.append({"month": mm, "mode": "actual", "income": r[0], "expense": r[1], "fixed": 0, "variable": 0,
                         "once": 0, "balance": r[0] - r[1], "cumulative": None, "cumulative_novar": None, "lines": []})
            continue
        f = forecast_month(year, mm)
        b = f["income"] - f["fixed"] - f["once"] - f["variable"]
        bal += b
        bal_novar += b + f["variable"]
        rows.append({"month": mm, "mode": "forecast", "income": f["income"], "expense": f["fixed"] + f["once"] + f["variable"],
                     "fixed": f["fixed"], "variable": f["variable"], "once": f["once"], "balance": b,
                     "cumulative": bal, "cumulative_novar": bal_novar, "lines": f["lines"]})

    return {
        "year": year,
        "today": today.isoformat(),
        "start_balance": start_balance,
        "computed_start": computed_start,
        "start_override": data.get("start_override"),
        "suggest": {**averages(conn, today, 3, "income"), **avg3},
        "start_month": _ym(*cur),
        "items": data["items"],
        "draft": draft,
        "avg_months": n,
        "include_loan": data["include_loan"],
        "loan": {"available": bool(loan_cid), "category_id": loan_cid, "first_payment": loan_first},
        "variable": variable,
        "variable_total": var_total,
        "excluded": data["excluded"],
        "covered": sorted(covered),
        "months": rows,
    }


def apply_to_plans(conn: sqlite3.Connection, year: int, include_variable: bool = True, today: date | None = None) -> dict:
    """Wpisuje prognozę do planu (tabela plans) dla bieżącego i przyszłych miesięcy roku.
    Nadpisuje tylko kategorie, które prognoza obejmuje; resztę planu zostawia."""
    today = today or date.today()
    data = build(conn, year, today)
    var = {v["category_id"]: v["amount"] for v in data["variable"]} if include_variable else {}
    loan_cid = data["loan"]["category_id"] if data["include_loan"] else None
    items = data["items"]
    cats = {it["category_id"] for it in items} | set(var) | ({loan_cid} if loan_cid else set())
    written = 0
    for mm in range(1, 13):
        if (year, mm) < _shift(today.year, today.month, 1):
            continue
        per = {cid: 0 for cid in cats}
        for it in items:
            if it["category_id"] in per:
                per[it["category_id"]] += item_amount(it, year, mm)
        for cid, a in var.items():
            per[cid] = per.get(cid, 0) + a
        row = next(r for r in data["months"] if r["month"] == mm)
        if loan_cid:
            per[loan_cid] = per.get(loan_cid, 0) + sum(l["amount"] for l in row["lines"] if l["name"].startswith("Rata kredytu"))
        for cid, a in per.items():
            if a:
                conn.execute("INSERT INTO plans(year, month, category_id, amount_cents) VALUES (?, ?, ?, ?) "
                             "ON CONFLICT(year, month, category_id) DO UPDATE SET amount_cents = excluded.amount_cents",
                             (year, mm, cid, a))
            else:
                conn.execute("DELETE FROM plans WHERE year = ? AND month = ? AND category_id = ?", (year, mm, cid))
            written += 1
    return {"written": written}
