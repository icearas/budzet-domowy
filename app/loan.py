"""Kredyt hipoteczny: harmonogram spłat (z banku), dane kredytu i raty z transakcji.

Wszystko trzymamy w tabeli settings pod kluczem "loan" (JSON), żeby kopie zapasowe
i eksport JSON obejmowały kredyt bez zmian w schemacie. Kwoty w groszach.
"""
from __future__ import annotations

import csv
import io
import json
import sqlite3
from datetime import date

from app.db import get_setting, set_setting

KEY = "loan"
PAYMENT_CATEGORY = "kredyt mieszkanie"
OVERPAYMENT_CATEGORY = "nadpłata kredytu"


def _cents(v: str) -> int:
    s = (v or "").strip().replace("\xa0", "").replace(" ", "").replace("zł", "")
    if "," in s and "." in s:
        s = s.replace(".", "").replace(",", ".") if s.rfind(",") > s.rfind(".") else s.replace(",", "")
    else:
        s = s.replace(",", ".")
    return round(float(s) * 100)


def parse_schedule_csv(data: bytes) -> list[dict]:
    """CSV z kolumnami: lp, termin (RRRR-MM-DD), rata, kapital, odsetki, pozostaly_kapital.
    Separator , lub ; (wykrywany), nagłówki bez względu na wielkość liter i polskie znaki."""
    text = data.decode("utf-8-sig", errors="replace")
    first = text.splitlines()[0] if text.strip() else ""
    delim = ";" if first.count(";") > first.count(",") else ","
    rdr = csv.DictReader(io.StringIO(text), delimiter=delim)
    norm = {"kapitał": "kapital", "pozostały_kapitał": "pozostaly_kapital", "pozostaly kapital": "pozostaly_kapital",
            "pozostały kapitał": "pozostaly_kapital", "data": "termin"}
    rows = []
    for raw in rdr:
        r = {}
        for k, v in raw.items():
            if k is None:
                continue
            k = k.strip().lower()
            r[norm.get(k, k)] = v
        missing = {"termin", "rata", "kapital", "odsetki", "pozostaly_kapital"} - r.keys()
        if missing:
            raise ValueError("Brak kolumn: " + ", ".join(sorted(missing)))
        termin = r["termin"].strip()
        if len(termin) == 10 and termin[2] == ".":  # DD.MM.RRRR
            termin = f"{termin[6:]}-{termin[3:5]}-{termin[:2]}"
        date.fromisoformat(termin)
        rows.append({
            "lp": int(r.get("lp") or len(rows) + 1),
            "due": termin,
            "payment": _cents(r["rata"]),
            "principal": _cents(r["kapital"]),
            "interest": _cents(r["odsetki"]),
            "balance": _cents(r["pozostaly_kapital"]),
        })
    if not rows:
        raise ValueError("Plik nie zawiera rat.")
    rows.sort(key=lambda x: x["due"])
    return rows


def load(conn: sqlite3.Connection) -> dict:
    raw = get_setting(conn, KEY)
    return json.loads(raw) if raw else {"meta": {}, "schedule": []}


def save(conn: sqlite3.Connection, data: dict) -> None:
    set_setting(conn, KEY, json.dumps(data, ensure_ascii=False, separators=(",", ":")))


def _cat_id(conn: sqlite3.Connection, name: str) -> int | None:
    row = conn.execute("SELECT id FROM categories WHERE name = ? AND kind = 'expense' AND parent_id IS NOT NULL "
                       "ORDER BY archived, id LIMIT 1", (name,)).fetchone()
    return row[0] if row else None


def _tx_by_month(conn: sqlite3.Connection, cid: int | None) -> dict[str, list[dict]]:
    out: dict[str, list[dict]] = {}
    if cid is None:
        return out
    for t in conn.execute("SELECT id, date, amount_cents, description FROM transactions WHERE category_id = ? ORDER BY date",
                          (cid,)):
        out.setdefault(t[1][:7], []).append({"id": t[0], "date": t[1], "amount": -t[2], "description": t[3]})
    return out


def summary(conn: sqlite3.Connection, today: date | None = None) -> dict:
    today = today or date.today()
    data = load(conn)
    meta, sched = data.get("meta", {}), data.get("schedule", [])
    payments = _tx_by_month(conn, _cat_id(conn, PAYMENT_CATEGORY))
    overpay = _tx_by_month(conn, _cat_id(conn, OVERPAYMENT_CATEGORY))
    t = today.isoformat()

    if not sched:
        return {"meta": meta, "schedule": [], "has_schedule": False, "payments": payments, "overpayments": overpay}

    past = [r for r in sched if r["due"] <= t]
    future = [r for r in sched if r["due"] > t]
    balance = past[-1]["balance"] if past else sched[0]["balance"] + sched[0]["principal"]
    amount = meta.get("amount_cents") or 0

    # status raty: czy w miesiącu terminu jest wpłata z kategorii "kredyt mieszkanie"
    rows = []
    for r in sched:
        m = r["due"][:7]
        paid = sum(p["amount"] for p in payments.get(m, []))
        status = "paid" if paid >= r["payment"] * 0.95 else ("partial" if paid > 0 else ("due" if r["due"] <= t else "future"))
        rows.append({**r, "paid": paid, "status": status})

    years: dict[int, dict] = {}
    for r in sched:
        y = years.setdefault(int(r["due"][:4]), {"year": int(r["due"][:4]), "principal": 0, "interest": 0, "payment": 0, "count": 0})
        y["principal"] += r["principal"]
        y["interest"] += r["interest"]
        y["payment"] += r["payment"]
        y["count"] += 1

    overpaid_total = sum(p["amount"] for ps in overpay.values() for p in ps)
    return {
        "meta": meta,
        "has_schedule": True,
        "schedule": rows,
        "years": sorted(years.values(), key=lambda x: x["year"]),
        "payments": payments,
        "overpayments": overpay,
        "overpaid_total": overpaid_total,
        "today": t,
        "card": {
            "amount": amount,
            "balance": balance,
            "paid_pct": round((1 - balance / amount) * 100, 1) if amount else None,
            "remaining_count": len(future),
            "next": future[0] if future else None,
            "end_date": sched[-1]["due"],
            "remaining_interest": sum(r["interest"] for r in future),
            "remaining_total": sum(r["payment"] for r in future),
        },
    }
