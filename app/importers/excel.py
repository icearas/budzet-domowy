"""Import arkusza budżetu z Excela (układ: grupa | pozycja | kolumny miesięcy).

Obsługiwany układ (jak w arkuszu „budżet”):
- wiersz z rokiem (np. 2026) nad nagłówkiem miesięcy,
- wiersz z nazwami miesięcy (październik, listopad, ...),
- kolumna z nazwą grupy (np. Osoba 1, Osoba 2, Wydatki stałe, Wydatki zmienne; komórki mogą być scalone),
- kolumna z nazwą pozycji (wypłata, czynsz, ...),
- kwoty: przychody dodatnie, wydatki ujemne. Wiersze „Nadwyżka” i sumy są pomijane,
  bo aplikacja liczy je sama.
"""
from __future__ import annotations

import io
import unicodedata
from dataclasses import asdict, dataclass

from openpyxl import load_workbook

from app.money import parse_amount

MONTHS = {
    "styczen": 1, "luty": 2, "marzec": 3, "kwiecien": 4, "maj": 5, "czerwiec": 6,
    "lipiec": 7, "sierpien": 8, "wrzesien": 9, "pazdziernik": 10, "listopad": 11, "grudzien": 12,
}
SKIP_LABELS = ("nadwyzka", "saldo", "suma", "razem", "bilans")


def norm(s) -> str:
    s = str(s or "").strip().lower()
    s = unicodedata.normalize("NFKD", s)
    s = "".join(c for c in s if not unicodedata.combining(c)).replace("ł", "l")
    return " ".join(s.split())


def month_of(value) -> int | None:
    return MONTHS.get(norm(value))


@dataclass
class ExcelEntry:
    year: int
    month: int
    group: str
    name: str
    kind: str  # income | expense
    amount_cents: int  # wartość ze znakiem, jak w arkuszu


def parse_budget_xlsx(data: bytes, default_year: int, sheet: str | None = None) -> list[ExcelEntry]:
    wb = load_workbook(io.BytesIO(data), data_only=True)
    ws = wb[sheet] if sheet else wb.worksheets[0]
    grid = [[c for c in row] for row in ws.iter_rows(values_only=True)]
    if not grid:
        return []

    # 1. Nagłówek miesięcy: pierwszy wiersz z co najmniej 1 nazwą miesiąca.
    header_row = None
    for r, row in enumerate(grid):
        if sum(1 for v in row if month_of(v)) >= 1:
            header_row = r
            break
    if header_row is None:
        raise ValueError("Nie znalazłem wiersza z nazwami miesięcy (np. „październik”).")

    month_cols = {c: month_of(v) for c, v in enumerate(grid[header_row]) if month_of(v)}
    first_month_col = min(month_cols)

    # 2. Rok dla każdej kolumny: komórka z liczbą 2000–2100 nad nagłówkiem, na lewo lub w tej kolumnie.
    year_cells: list[tuple[int, int]] = []
    for r in range(header_row):
        for c, v in enumerate(grid[r]):
            if isinstance(v, (int, float)) and 2000 <= v <= 2100:
                year_cells.append((c, int(v)))
            elif isinstance(v, str) and v.strip().isdigit() and 2000 <= int(v.strip()) <= 2100:
                year_cells.append((c, int(v.strip())))
    year_cells.sort()

    col_year: dict[int, int] = {}
    prev_month, wrap = None, 0
    for c in sorted(month_cols):
        explicit = [y for yc, y in year_cells if yc <= c]
        if explicit:
            base = explicit[-1]
        elif year_cells:
            base = year_cells[0][1]  # rok zapisany na prawo nad grudniem dotyczy całego bloku
        else:
            base = default_year
        m = month_cols[c]
        if prev_month is not None and m < prev_month:
            wrap += 1
        prev_month = m
        col_year[c] = base + (wrap if not explicit else 0)

    # 3. Kolumny etykiet: pozycja = najbliższa kolumna z tekstem na lewo od miesięcy, grupa = na lewo od niej.
    label_col, group_col = None, None
    for c in range(first_month_col - 1, -1, -1):
        texts = sum(1 for row in grid[header_row + 1:] if c < len(row) and isinstance(row[c], str) and row[c].strip())
        if texts >= 2:
            if label_col is None:
                label_col = c
            else:
                group_col = c
                break
    if label_col is None:
        raise ValueError("Nie znalazłem kolumny z nazwami pozycji.")

    # Scalone komórki w kolumnie grup -> wartość dla każdego wiersza.
    merged_group: dict[int, str] = {}
    if group_col is not None:
        for rng in ws.merged_cells.ranges:
            if rng.min_col <= group_col + 1 <= rng.max_col:
                val = ws.cell(rng.min_row, rng.min_col).value
                if isinstance(val, str) and val.strip():
                    for rr in range(rng.min_row, rng.max_row + 1):
                        merged_group[rr - 1] = " ".join(val.split())

    def group_at(r: int) -> str:
        if r in merged_group:
            return merged_group[r]
        if group_col is not None and group_col < len(grid[r]):
            v = grid[r][group_col]
            if isinstance(v, str) and v.strip():
                return " ".join(v.split())
        return ""

    # 4. Przejście po wierszach. Powtórzony nagłówek miesięcy dzieli arkusz na bloki.
    blocks: list[list[int]] = [[]]
    for r in range(header_row + 1, len(grid)):
        if any(month_of(v) for v in grid[r]):
            blocks.append([])
        else:
            blocks[-1].append(r)

    entries: list[ExcelEntry] = []
    for block_rows in blocks:
        labels = {r: group_at(r) for r in block_rows}
        expense_labels = [r for r in block_rows if "wydatk" in norm(labels[r])]
        for r in block_rows:
            row = grid[r]
            label = row[label_col] if label_col < len(row) else None
            if not isinstance(label, str) or not label.strip():
                continue
            label = " ".join(label.split())
            if norm(label).startswith(SKIP_LABELS):
                continue
            values = {c: parse_amount(row[c]) if c < len(row) else None for c in month_cols}
            values = {c: v for c, v in values.items() if v}
            if not values:
                continue
            group = labels[r]
            if group:
                kind = "expense" if "wydatk" in norm(group) else "income"
            else:
                negatives = sum(1 for v in values.values() if v < 0)
                kind = "expense" if negatives * 2 >= len(values) else "income"
                if kind == "expense" and expense_labels:
                    before = [n for n in expense_labels if n <= r]
                    after = [n for n in expense_labels if n > r]
                    group = labels[before[-1]] if before else labels[after[0]]
                elif kind == "expense":
                    group = "Wydatki zmienne"
                else:
                    group = "Inne przychody"
            for c, cents in values.items():
                entries.append(ExcelEntry(
                    year=col_year[c], month=month_cols[c], group=group, name=label,
                    kind=kind, amount_cents=cents,
                ))
    return entries


def entries_to_dicts(entries: list[ExcelEntry]) -> list[dict]:
    return [asdict(e) for e in entries]
