from app.importers.bank_csv import parse_bank_csv
from app.importers.excel import parse_budget_xlsx
from app.money import parse_amount, parse_date
from tests.conftest import FIX


def test_parse_amount_formats():
    assert parse_amount("1 234,56 PLN") == 123456
    assert parse_amount("-12,50") == -1250
    assert parse_amount("-1,572.00") == -157200
    assert parse_amount(1500) == 150000
    assert parse_amount("") is None
    assert parse_amount("abc") is None


def test_parse_date_formats():
    assert parse_date("02.11.2026") == "2026-11-02"
    assert parse_date("2026-11-02") == "2026-11-02"


def test_excel_layout_matches_sheet_totals():
    entries = parse_budget_xlsx((FIX / "budzet.xlsx").read_bytes(), 2026)
    by_month = {}
    for e in entries:
        by_month[e.month] = by_month.get(e.month, 0) + e.amount_cents
    # Saldo miesiąca z arkusza (bez wiersza „Nadwyżka”, który aplikacja liczy sama)
    assert by_month[10] == 1627000
    assert by_month[11] == 1944000 - 1627000
    assert by_month[12] == 2801000 - 1944000
    assert all(e.year == 2026 for e in entries)
    groups = {(e.name, e.group) for e in entries}
    assert ("swiadczenie", "Inne przychody") in groups
    assert ("swieta", "Wydatki zmienne") in groups
    assert ("Rata za rower", "Wydatki zmienne") in groups
    assert ("czynsz", "Wydatki Stale") in groups
    assert not any(e.name.lower().startswith("nadwy") for e in entries)


def test_mbank_csv():
    r = parse_bank_csv((FIX / "mbank.csv").read_bytes())
    assert r.bank == "mbank"
    assert [x.amount_cents for x in r.rows] == [-12345, -12345, -25000, 800000]
    # dwie identyczne operacje dostają różne odciski
    assert r.rows[0].import_hash != r.rows[1].import_hash


def test_ing_csv_skips_blocks():
    r = parse_bank_csv((FIX / "ing.csv").read_bytes())
    assert r.bank == "ing"
    assert [x.counterparty for x in r.rows] == ["ZALANDO SE BERLIN", "PGE OBRÓT"]


def test_pekao_csv():
    r = parse_bank_csv((FIX / "pekao.csv").read_bytes())
    assert r.bank == "pekao"
    assert r.rows[0].date == "2026-11-02" and r.rows[0].amount_cents == -90000
    assert r.rows[1].amount_cents == 650000


def test_revolut_csv():
    from app.importers.bank_csv import parse_bank_csv
    data = (
        "Rodzaj,Produkt,Data rozpoczęcia,Data zrealizowania,Opis,Kwota,Opłata,Waluta,State,Saldo\n"
        "Płatność kartą,Bieżące,2026-10-17 18:40:29,2026-10-18 03:02:43,Railway,-60.54,0.61,PLN,ZAKOŃCZONO,132.72\n"
        "Płatność kartą,Bieżące,2026-08-11 08:43:32,,Glovo,-1.00,0.00,PLN,COFNIĘTO,\n"
        "Zasilenie,Bieżące,2026-10-29 19:43:43,2026-10-29 19:43:44,Zasilenie {xPay} za pomocą {card},350.00,0.00,PLN,ZAKOŃCZONO,394.75\n"
    ).encode()
    r = parse_bank_csv(data)
    assert r.bank == "revolut" and r.skipped == 1 and len(r.rows) == 2
    assert r.rows[0].date == "2026-10-18" and r.rows[0].amount_cents == -6115 and r.rows[0].counterparty == "Revolut: Railway"
    assert r.rows[1].counterparty == "Revolut" and r.rows[1].amount_cents == 35000



def test_pekao_gateway_address_goes_to_description():
    from app.importers.bank_csv import parse_bank_csv
    data = ("Data księgowania;Data waluty;Nadawca / Odbiorca;Adres nadawcy / odbiorcy;Rachunek źródłowy;Rachunek docelowy;Tytułem;Kwota operacji;Waluta;Numer referencyjny;Typ operacji;Kategoria\n"
            "14.11.2026;13.11.2026;PAYPRO S.A.;HTTPS://WWW.ZAL PASTELOWA 8,POZNAN;11;22;BLIK REF 12345678901;-174,00;PLN;C1;BLIK;\n"
            "18.11.2026;18.11.2026;PIEKARNIA KRAKOW;12345678 87654321 *********0001234;11;22;*********0001234;-29,00;PLN;C2;KARTA;\n").encode()
    r = parse_bank_csv(data)
    assert r.rows[0].description == "BLIK REF 12345678901 · HTTPS://WWW.ZAL PASTELOWA 8,POZNAN"
    assert "·" not in r.rows[1].description


def test_pekao_refund_skips_card_center_address():
    from app.importers.bank_csv import parse_bank_csv
    data = ("Data księgowania;Data waluty;Nadawca / Odbiorca;Adres nadawcy / odbiorcy;Rachunek źródłowy;Rachunek docelowy;Tytułem;Kwota operacji;Waluta;Numer referencyjny;Typ operacji;Kategoria\n"
            "19.03.2026;19.03.2026;BANK PEKAO S.A.;CENTRALA-OŚRODEK OPERACJI KART UL. ŻUBRA 1 01-066 WARSZAWA;11;22;ZWROT TRANSAKCJI PEOPAYWYKONANEJ: /PayPro S.A.///PLZ DNIA 16/03/2026;246,00;PLN;C3;ZWROT;\n").encode()
    r = parse_bank_csv(data)
    assert "·" not in r.rows[0].description
