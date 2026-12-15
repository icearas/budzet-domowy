"""Import wyciągów CSV z mBanku, ING i Pekao.

Formaty banków się zmieniają, więc parser nie zakłada sztywnego układu:
szuka wiersza nagłówka po nazwach kolumn, wykrywa kodowanie i separator.
"""
from __future__ import annotations

import csv
import hashlib
import io
import unicodedata
from dataclasses import asdict, dataclass

from app.money import parse_amount, parse_date


def _norm(s: str) -> str:
    s = s.strip().strip("#").strip().lower()
    s = unicodedata.normalize("NFKD", s)
    s = "".join(c for c in s if not unicodedata.combining(c)).replace("ł", "l")
    return " ".join(s.replace("/", " / ").split())


# Kolejność ma znaczenie: pierwsze pasujące wygrywa.
ALIASES: dict[str, list[str]] = {
    "date": ["data transakcji", "data operacji", "data ksiegowania", "data waluty", "data"],
    "amount": [
        "kwota transakcji (waluta rachunku)", "kwota operacji", "kwota transakcji",
        "kwota w walucie rachunku", "kwota",
    ],
    "description": ["opis operacji", "tytul", "tytulem", "szczegoly", "opis"],
    "counterparty": [
        "nadawca / odbiorca", "odbiorca / nadawca", "dane kontrahenta", "kontrahent",
        "nazwa odbiorcy", "nazwa nadawcy",
    ],
    "account": ["rachunek", "numer konta", "nr rachunku", "konto", "rachunek zrodlowy"],
    "bank_category": ["kategoria"],
    # dodatkowy opis (np. mBank: „#Opis operacji” = typ operacji, „#Tytuł” = sklep / tytuł przelewu)
    "title": ["tytul", "tytulem"],
    # Pekao: przy płatnościach przez bramki (PayPro, PayU) tu jest adres sklepu, np. "HTTPS://WWW.ZAL PASTELOWA 8,POZNAN"
    "address": ["adres nadawcy / odbiorcy", "adres odbiorcy / nadawcy", "adres kontrahenta", "adres odbiorcy", "adres nadawcy"],
}

GATEWAYS = ("paypro", "payu", "autopay", "przelewy24", "tpay", "blue media", "paynow", "dotpay", "imoje")


@dataclass
class ParsedRow:
    date: str
    amount_cents: int
    description: str
    counterparty: str
    account: str
    bank_category: str
    import_hash: str


@dataclass
class ParseResult:
    bank: str
    rows: list[ParsedRow]
    skipped: int

    def to_dict(self) -> dict:
        return {"bank": self.bank, "rows": [asdict(r) for r in self.rows], "skipped": self.skipped}


def decode(data: bytes) -> str:
    for enc in ("utf-8-sig", "cp1250", "iso-8859-2"):
        try:
            return data.decode(enc)
        except UnicodeDecodeError:
            continue
    return data.decode("utf-8", errors="replace")


def _find_columns(header: list[str]) -> dict[str, int]:
    normed = [_norm(h) for h in header]
    cols: dict[str, int] = {}
    for field, aliases in ALIASES.items():
        for alias in aliases:
            if alias in normed:
                idx = normed.index(alias)
                if idx not in cols.values():
                    cols[field] = idx
                    break
    return cols


REVOLUT_HEADERS = {"data zrealizowania", "completed date"}


def _parse_revolut(reader: list[list[str]], header_idx: int) -> ParseResult:
    """Revolut: Rodzaj, Produkt, Data rozpoczęcia, Data zrealizowania, Opis, Kwota, Opłata, Waluta, State, Saldo
    (albo to samo po angielsku). Liczą się tylko operacje zakończone; kwota pomniejszona o opłatę.
    Kontrahent = "Revolut: <opis>" (np. "Revolut: Netflix"), a doładowania mają kontrahenta "Revolut" (przelew własny)."""
    normed = [_norm(h) for h in reader[header_idx]]

    def idx(*names):
        for n in names:
            if n in normed:
                return normed.index(n)
        return None

    c_type, c_start, c_done = idx("rodzaj", "type"), idx("data rozpoczecia", "started date"), idx("data zrealizowania", "completed date")
    c_desc, c_amt, c_fee = idx("opis", "description"), idx("kwota", "amount"), idx("oplata", "fee")
    c_state, c_cur = idx("state", "stan"), idx("waluta", "currency")
    rows, seen, skipped = [], {}, 0

    def cell(row, i):
        return row[i].strip() if i is not None and i < len(row) else ""

    for row in reader[header_idx + 1:]:
        if not row or all(not c.strip() for c in row):
            continue
        state = _norm(cell(row, c_state))
        if state and state not in ("zakonczono", "completed"):
            skipped += 1
            continue
        if cell(row, c_cur) and cell(row, c_cur).upper() != "PLN":
            skipped += 1
            continue
        date = parse_date(cell(row, c_done) or cell(row, c_start))
        amount = parse_amount(cell(row, c_amt))
        fee = parse_amount(cell(row, c_fee)) or 0
        if not date or amount is None:
            skipped += 1
            continue
        amount -= fee
        if amount == 0:
            skipped += 1
            continue
        kind = " ".join(cell(row, c_type).split())
        opis = " ".join(cell(row, c_desc).split())
        is_topup = _norm(kind) in ("zasilenie", "topup", "top-up")
        # "Revolut: Netflix" — reguła "revolut: " (płatności kartą Revolut = subskrypcje) jest dłuższa niż
        # "revolut" (doładowanie = przelew własny); wyjątki dopisuje się regułą "revolut: glovo" itp.
        counterparty = "Revolut" if is_topup else f"Revolut: {opis}"
        description = f"Revolut · {kind.lower()}" + ("" if is_topup else f" · {opis}")
        base = f"revolut|{date}|{amount}|{kind}|{opis}"
        n = seen.get(base, 0)
        seen[base] = n + 1
        rows.append(ParsedRow(date=date, amount_cents=amount, description=description, counterparty=counterparty,
                              account="revolut", bank_category="",
                              import_hash=hashlib.sha1(f"{base}|{n}".encode()).hexdigest()))
    return ParseResult(bank="revolut", rows=rows, skipped=skipped)


def detect_bank(text: str, header: list[str]) -> str:
    normed = {_norm(h) for h in header}
    head = text[:2000].lower()
    if normed & REVOLUT_HEADERS:
        return "revolut"
    if "dane kontrahenta" in normed or "ing bank" in head:
        return "ing"
    if "tytulem" in normed or "pekao" in head:
        return "pekao"
    if any(h.startswith("#") for h in header) or "mbank" in head:
        return "mbank"
    return "inny"


def _sniff_delimiter(lines: list[str]) -> str:
    sample = "\n".join(lines[:60])
    counts = {d: sample.count(d) for d in (";", "\t", ",")}
    return max(counts, key=counts.get) if any(counts.values()) else ";"


def parse_bank_csv(data: bytes, bank_hint: str = "auto") -> ParseResult:
    text = decode(data)
    lines = text.splitlines()
    delimiter = _sniff_delimiter(lines)
    reader = list(csv.reader(io.StringIO(text), delimiter=delimiter))

    for i, row in enumerate(reader[:20]):
        if {_norm(c) for c in row} & REVOLUT_HEADERS:
            return _parse_revolut(reader, i)

    header_idx, cols = None, {}
    for i, row in enumerate(reader[:80]):
        found = _find_columns(row)
        if "date" in found and "amount" in found:
            header_idx, cols = i, found
            break
    if header_idx is None:
        raise ValueError(
            "Nie znalazłem nagłówka z kolumnami daty i kwoty. Sprawdź, czy to eksport listy operacji w CSV."
        )

    header = reader[header_idx]
    bank = bank_hint if bank_hint and bank_hint != "auto" else detect_bank(text, header)

    rows: list[ParsedRow] = []
    seen: dict[str, int] = {}
    skipped = 0

    def cell(row: list[str], field: str) -> str:
        idx = cols.get(field)
        return row[idx].strip() if idx is not None and idx < len(row) else ""

    for row in reader[header_idx + 1:]:
        if not row or all(not c.strip() for c in row):
            continue
        date = parse_date(cell(row, "date"))
        amount = parse_amount(cell(row, "amount"))
        if not date or amount is None or amount == 0:
            skipped += 1
            continue
        description = " ".join(cell(row, "description").split())
        title = " ".join(cell(row, "title").split())
        counterparty = " ".join(cell(row, "counterparty").split())
        account = cell(row, "account").replace(" ", "").strip("'")
        base = f"{bank}|{date}|{amount}|{description}|{counterparty}|{account}"
        n = seen.get(base, 0)
        seen[base] = n + 1
        digest = hashlib.sha1(f"{base}|{n}".encode()).hexdigest()
        # odcisk liczony z pierwotnego opisu (zgodność z wcześniejszymi importami),
        # a do bazy trafia pełny opis: typ operacji + tytuł
        if title and title.lower() not in description.lower():
            description = f"{description} · {title}" if description else title
        # adres dopisujemy tylko przy bramkach płatności i BLIK-u (tam zastępuje nazwę sklepu); przy zwrotach
        # kartowych Pekao podaje tylko adres swojego centrum kart, więc go pomijamy;
        # numery terminali kartowych ("12345678 ... ****0001234") pomijamy
        address = " ".join(cell(row, "address").split())
        if (address and "***" not in address and address.lower() not in description.lower()
                and "operacji kart" not in address.lower()
                and (any(g in counterparty.lower() for g in GATEWAYS) or description.lower().startswith("blik"))):
            description = f"{description} · {address}" if description else address
        rows.append(ParsedRow(
            date=date, amount_cents=amount, description=description, counterparty=counterparty,
            account=account, bank_category=cell(row, "bank_category"), import_hash=digest,
        ))
    return ParseResult(bank=bank, rows=rows, skipped=skipped)
