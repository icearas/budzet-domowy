"""Parsowanie kwot i dat w polskich formatach."""
from __future__ import annotations

import re
from datetime import date, datetime

_MONEY_CLEAN = re.compile(r"[^\d,.\-+]")


def parse_amount(value) -> int | None:
    """Zamienia '1 234,56 PLN', '-12.5', 1500 itp. na grosze (int). None gdy pusto."""
    if value is None:
        return None
    if isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        return round(value * 100)
    s = str(value).strip().replace("\xa0", " ").replace("−", "-")
    if not s:
        return None
    negative = s.startswith("-") or s.endswith("-") or (s.startswith("(") and s.endswith(")"))
    s = _MONEY_CLEAN.sub("", s).replace("+", "").replace("-", "")
    if not s:
        return None
    if "," in s and "." in s:
        # zakładamy, że ostatni separator jest dziesiętny
        if s.rfind(",") > s.rfind("."):
            s = s.replace(".", "").replace(",", ".")
        else:
            s = s.replace(",", "")
    elif "," in s:
        s = s.replace(",", ".")
    elif s.count(".") > 1:
        s = s.replace(".", "")
    try:
        cents = round(float(s) * 100)
    except ValueError:
        return None
    return -cents if negative else cents


_DATE_FORMATS = ("%Y-%m-%d", "%d-%m-%Y", "%d.%m.%Y", "%Y.%m.%d", "%d/%m/%Y", "%Y/%m/%d")


def parse_date(value) -> str | None:
    """Zwraca datę ISO 'YYYY-MM-DD' albo None."""
    if value is None:
        return None
    if isinstance(value, datetime):
        return value.date().isoformat()
    if isinstance(value, date):
        return value.isoformat()
    s = str(value).strip()
    if not s:
        return None
    s = s.split(" ")[0].split("T")[0]
    for fmt in _DATE_FORMATS:
        try:
            return datetime.strptime(s, fmt).date().isoformat()
        except ValueError:
            continue
    return None


def fmt_pln(cents: int) -> str:
    sign = "-" if cents < 0 else ""
    cents = abs(cents)
    zl, gr = divmod(cents, 100)
    return f"{sign}{zl:,}".replace(",", " ") + f",{gr:02d} zł"
