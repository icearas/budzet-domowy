"""Buduje plik testowy w układzie arkusza „budżet” (październik–grudzień 2026)."""
from pathlib import Path

from openpyxl import Workbook

NADWYZKA = [16270, 19440, 28010]  # saldo narastające na koniec października, listopada, grudnia
INCOME = [
    ("Osoba 1", "wyplata", [7000, 6500, 6500]),
    ("Osoba 1", "dodatki", [None, 1000, 1000]),
    ("Osoba 2", "wyplata", [8000, 8000, 8000]),
    ("Osoba 2", "dodatki", [None, None, None]),
    (None, "swiadczenie", [None, 800, 800]),
    (None, "gotowka", [500, None, None]),
    (None, "oszczednosci", [10000, None, None]),
    (None, "Nadwyzka", [None, NADWYZKA[0], NADWYZKA[1]]),
]
FIXED = [
    ("kredyt mieszkanie", [-2000] * 3), ("nadpłata kredytu", [None] * 3), ("czynsz", [-600] * 3),
    ("ubezp 1", [-50] * 3), ("tel 1", [-40] * 3), ("wydatki 1", [-500] * 3),
    ("prad", [None, -400, None]), ("paliwo", [-600] * 3), ("garaz", [-150] * 3),
    ("jedzenie", [-2500] * 3), ("Żłobek", [-1500, -1500, None]), ("ubezp 2", [-50] * 3),
    ("Sub", [-200] * 3), ("tel 2", [-40] * 3), ("wydatki 2", [-500] * 3),
]
VARIABLE = [
    ("Auto", [None] * 3), ("Kredyt", [None] * 3), ("Ubezp dom", [None] * 3), ("Ubezp auto", [None] * 3),
    ("wakacje", [None] * 3), ("swieta", [None, -2500, None]), ("uroczystosci rodzinne", [None] * 3),
    ("ubrania", [None] * 3), ("dentysta", [None] * 3), ("fizjo", [None] * 3), ("Oczyszczacz", [None] * 3),
    ("Rata za rower", [-500] * 3), ("Rower przegląd", [None, -1000, None]),
]


def build(path: Path) -> Path:
    wb = Workbook()
    ws = wb.active
    ws.title = "budżet"
    ws["E1"] = 2026
    ws["C2"], ws["D2"], ws["E2"] = "październik", "listopad", "grudzień"
    r = 3
    start = {}
    for group, name, vals in INCOME:
        if group and group not in start:
            start[group] = r
            ws.cell(r, 1, group)
        ws.cell(r, 2, name)
        for i, v in enumerate(vals):
            if v is not None:
                ws.cell(r, 3 + i, v)
        r += 1
    ws.merge_cells("A3:A4")
    ws.merge_cells("A5:A6")
    first_fixed = r
    for name, vals in FIXED:
        ws.cell(r, 2, name)
        for i, v in enumerate(vals):
            if v is not None:
                ws.cell(r, 3 + i, v)
        r += 1
    ws.cell(first_fixed, 1, "Wydatki Stale")
    ws.merge_cells(start_row=first_fixed, start_column=1, end_row=r - 1, end_column=1)
    ws.cell(r, 3, "październik"); ws.cell(r, 4, "listopad"); ws.cell(r, 5, "grudzień")
    r += 1
    first_var = r
    for name, vals in VARIABLE:
        ws.cell(r, 2, name)
        for i, v in enumerate(vals):
            if v is not None:
                ws.cell(r, 3 + i, v)
        r += 1
    # etykieta bez scalenia, w środku bloku (najtrudniejszy przypadek)
    ws.cell(first_var + 6, 1, "Wydatki zmienne")
    ws.cell(r, 3, NADWYZKA[0]); ws.cell(r, 4, NADWYZKA[1]); ws.cell(r, 5, NADWYZKA[2])
    wb.save(path)
    return path


MBANK = """mBank S.A. Bankowość Detaliczna;
Lista operacji;
;
#Za okres:;01.11.2026;30.11.2026;
;
#Data operacji;#Opis operacji;#Rachunek;#Kategoria;#Kwota;
2026-11-03;"BIEDRONKA 1234 WARSZAWA  ";eKonto 1234;Żywność i chemia domowa;-123,45 PLN;
2026-11-03;"BIEDRONKA 1234 WARSZAWA  ";eKonto 1234;Żywność i chemia domowa;-123,45 PLN;
2026-11-05;"ORLEN STACJA 55";eKonto 1234;Paliwo;-250,00 PLN;
2026-11-10;"WYNAGRODZENIE ZA 10/2026";eKonto 1234;Wpływy;8 000,00 PLN;
;
;;;#Saldo końcowe;1 234,56 PLN;
"""

ING = """"Lista transakcji"
"Dokument nr 0123456/2026"
"Wygenerowany dnia: 2026-12-01"

"Data transakcji";"Data księgowania";"Dane kontrahenta";"Tytuł";"Nr rachunku";"Nazwa banku";"Szczegóły";"Nr transakcji";"Kwota transakcji (waluta rachunku)";"Waluta";"Kwota blokady/zwolnienie blokady";"Waluta";"Kwota płatności w walucie";"Waluta";"Konto";"Saldo po transakcji";"Waluta";;;
2026-11-28;2026-11-29;"ZALANDO SE  BERLIN";"Płatność kartą 27.11.2026 Nr karty 4246xx1234";"";"";"TR.KART";"'2026112912345";-249,99;PLN;;;;;Konto Direct;1000,00;PLN;;;
2026-11-29;;"ŻABKA Z1234";"Płatność kartą";"";"";"TR.KART";"";;;-12,50;PLN;;;Konto Direct;;;;;
2026-11-30;2026-11-30;"PGE OBRÓT";"Rachunek za prąd";"'12 3456";"";"PRZELEW";"'2026113000001";-450,00;PLN;;;;;Konto Direct;550,00;PLN;;;

"Dokument ma charakter informacyjny"
"""

PEKAO = """Data księgowania;Data waluty;Nadawca / Odbiorca;Adres nadawcy / odbiorcy;Rachunek źródłowy;Rachunek docelowy;Tytułem;Kwota operacji;Waluta;Numer referencyjny;Typ operacji;Kategoria
02.11.2026;02.11.2026;Wspólnota Mieszkaniowa;ul. Prosta 1;11 1240 0000;22 1020 0000;Czynsz listopad;-900,00;PLN;C123;PRZELEW;Mieszkanie
15.11.2026;15.11.2026;Pracodawca Sp. z o.o.;;33 1050 0000;11 1240 0000;Wynagrodzenie;6 500,00;PLN;C124;PRZELEW PRZYCHODZĄCY;Wynagrodzenie
"""

if __name__ == "__main__":
    here = Path(__file__).parent / "fixtures"
    build(here / "budzet.xlsx")
    (here / "mbank.csv").write_bytes(MBANK.encode("cp1250"))
    (here / "ing.csv").write_bytes(ING.encode("cp1250"))
    (here / "pekao.csv").write_bytes(PEKAO.encode("utf-8"))
    print("ok")
