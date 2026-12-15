from tests.conftest import FIX


def cat_id(client, name, group=None):
    for g in client.get("/api/categories").json():
        if group and g["name"] != group:
            continue
        for c in g["children"]:
            if c["name"].lower() == name.lower():
                return c["id"]
    raise KeyError(name)


def test_requires_login(tmp_path, monkeypatch):
    monkeypatch.setenv("BUDZET_DB", str(tmp_path / "x.db"))
    from fastapi.testclient import TestClient
    from app.main import create_app
    with TestClient(create_app()) as c:
        assert c.get("/api/categories").status_code == 401
        assert c.post("/api/admin/update").status_code == 401
        assert c.get("/api/health").json()["version"].startswith("budzet-")
        assert c.post("/api/login", json={"username": "a", "password": "b"}).status_code == 401


def test_excel_import_reproduces_sheet_balance(client):
    with open(FIX / "budzet.xlsx", "rb") as f:
        prev = client.post("/api/import/excel/preview", files={"file": ("b.xlsx", f)}, data={"year": "2026"})
    assert prev.status_code == 200
    entries = prev.json()["entries"]
    r = client.post("/api/import/excel/commit", json={"entries": entries, "actuals_before": "2026-12"})
    assert r.status_code == 200
    assert r.json()["created_categories"] > 0  # grupy i pozycje z arkusza, których nie ma w domyślnych kategoriach
    # Saldo planowane na koniec miesięcy jak w Excelu
    nov = client.get("/api/months/2026/11").json()
    assert nov["opening"]["plan"] == 1627000
    assert nov["closing"]["plan"] == 1944000
    dec = client.get("/api/months/2026/12").json()
    assert dec["closing"]["plan"] == 2801000
    # Wykonanie dla październik–listopad utworzone z Excela
    assert dec["opening"]["actual"] == 1944000
    year = client.get("/api/years/2026").json()
    assert year["totals"]["actual_income"] == 2550000 + 1630000
    # ponowny import nie dubluje
    r2 = client.post("/api/import/excel/commit", json={"entries": entries, "actuals_before": "2026-12"}).json()
    assert r2["created_categories"] == 0
    assert client.get("/api/months/2026/12").json()["closing"]["plan"] == 2801000


def test_csv_import_dedup_and_rules(client):
    with open(FIX / "mbank.csv", "rb") as f:
        prev = client.post("/api/import/csv/preview", files={"file": ("m.csv", f)}, data={"bank": "auto"}).json()
    assert prev["bank"] == "mbank" and len(prev["rows"]) == 4
    food = cat_id(client, "jedzenie")
    rows = prev["rows"]
    rows[0]["category_id"] = food
    rows[0]["learn"] = "biedronka"
    r = client.post("/api/import/csv/commit", json={"bank": "mbank", "rows": rows}).json()
    assert r == {"added": 4, "skipped": 0, "learned": 1, "updated": 0}
    # drugi import: duplikaty oznaczone, reguła podpowiada kategorię
    with open(FIX / "mbank.csv", "rb") as f:
        prev2 = client.post("/api/import/csv/preview", files={"file": ("m.csv", f)}, data={"bank": "auto"}).json()
    assert all(x["duplicate"] for x in prev2["rows"])
    assert prev2["rows"][1]["category_id"] == food
    r2 = client.post("/api/import/csv/commit", json={"bank": "mbank", "rows": prev2["rows"]}).json()
    assert r2["added"] == 0
    # domyślne reguły (biedronka, orlen) przypisały resztę przy imporcie
    assert client.post("/api/rules/apply").json()["categorized"] == 0
    m = client.get("/api/months/2026/11").json()
    assert m["totals"]["actual_expense"] == 12345 * 2 + 25000
    assert m["uncategorized"]["count"] == 1  # wynagrodzenie bez reguły


def test_plan_and_transactions_crud(client):
    fuel = cat_id(client, "paliwo")
    assert client.put("/api/plans/2027/1", json={"category_id": fuel, "amount_cents": 80000}).status_code == 200
    assert client.post("/api/plans/2027/2/copy-previous").json()["copied"] == 1
    t = client.post("/api/transactions", json={"date": "2027-02-03", "amount_cents": -25000, "category_id": fuel,
                                               "description": "Orlen"}).json()
    m = client.get("/api/months/2027/2").json()
    item = next(i for g in m["groups"] for i in g["items"] if i["id"] == fuel)
    assert item["plan"] == 80000 and item["actual"] == 25000
    client.delete(f"/api/transactions/{t['id']}")
    assert client.get("/api/transactions?year=2027&month=2").json() == []


def test_transfers_not_counted(client):
    tr = cat_id(client, "między kontami")
    client.post("/api/transactions", json={"date": "2027-03-01", "amount_cents": -100000, "category_id": tr})
    client.post("/api/transactions", json={"date": "2027-03-01", "amount_cents": 100000, "category_id": tr})
    m = client.get("/api/months/2027/3").json()
    assert m["totals"]["actual_expense"] == 0 and m["totals"]["actual_income"] == 0


def test_backup_roundtrip(client):
    client.post("/api/transactions", json={"date": "2027-03-01", "amount_cents": -1000, "description": "x"})
    exp = client.get("/api/backup/json")
    assert exp.status_code == 200
    db = client.get("/api/backup/db")
    assert db.content[:15] == b"SQLite format 3"
    client.post("/api/transactions", json={"date": "2027-03-02", "amount_cents": -2000})
    r = client.post("/api/backup/restore", files={"file": ("b.json", exp.content)}, data={"confirm": "PRZYWRÓĆ"})
    assert r.status_code == 200
    assert len(client.get("/api/transactions").json()) == 1


def test_clear_excel(client):
    with open(FIX / "budzet.xlsx", "rb") as f:
        entries = client.post("/api/import/excel/preview", files={"file": ("b.xlsx", f)}, data={"year": "2026"}).json()["entries"]
    client.post("/api/import/excel/commit", json={"entries": entries, "actuals_before": "2026-12"})
    client.post("/api/transactions", json={"date": "2026-12-05", "amount_cents": -1000})
    assert client.post("/api/admin/clear", json={"what": "excel", "confirm": "nie"}).status_code == 400
    r = client.post("/api/admin/clear", json={"what": "excel", "confirm": "USUŃ"}).json()
    assert r["plans"] > 0 and r["transactions_excel"] > 0
    assert len(client.get("/api/transactions").json()) == 1


def test_default_rules_mark_own_transfers(client):
    rules = {r["pattern"] for r in client.get("/api/rules").json()}
    assert "przelew własny" in rules and "anulowanie transakcji" in rules
    from app.budget import suggest_category
    from app.db import connect
    conn = connect()
    tr = suggest_category(conn, "KOWALSKI JAN PRZELEW WŁASNY")
    kind = conn.execute("SELECT kind FROM categories WHERE id = ?", (tr,)).fetchone()[0]
    assert kind == "transfer"
    card = suggest_category(conn, "BANK PEKAO S.A. ZWROT NIEROZLICZONEJ TRANSAKCJINA KARTE")
    assert conn.execute("SELECT kind FROM categories WHERE id = ?", (card,)).fetchone()[0] == "expense"
    conn.close()
    # zwrot w kategorii wydatkowej zmniejsza wydatki zamiast zwiększać przychody
    client.post("/api/transactions", json={"date": "2027-05-02", "amount_cents": -10000, "category_id": card})
    client.post("/api/transactions", json={"date": "2027-05-03", "amount_cents": 10000, "category_id": card})
    m = client.get("/api/months/2027/5").json()
    assert m["totals"]["actual_income"] == 0 and m["totals"]["actual_expense"] == 0
    client.post("/api/transactions", json={"date": "2027-05-04", "amount_cents": -500000, "category_id": tr})
    assert client.get("/api/months/2027/5").json()["transfers"]["out"] == 500000


MBANK_DETAILED = """#Data księgowania;#Data operacji;#Opis operacji;#Tytuł;#Nadawca/Odbiorca;#Numer konta;#Kwota;#Saldo po operacji;
2026-11-03;2026-11-02;ZAKUP PRZY UŻYCIU KARTY;LIDL OLAWSKA /SIECHNICE;  ;'';-45,10;1000,00;
"""


def test_mbank_title_fills_description_on_reimport(client):
    from app.importers.bank_csv import parse_bank_csv
    data = MBANK_DETAILED.encode("cp1250")
    r = parse_bank_csv(data)
    assert r.rows[0].description == "ZAKUP PRZY UŻYCIU KARTY · LIDL OLAWSKA /SIECHNICE"
    # stary import (bez tytułu) i ponowny z tytułem: ten sam odcisk, opis uzupełniony, reguła przypisuje kategorię
    row = {"date": "2026-11-02", "amount_cents": -4510, "category_id": None, "description": "ZAKUP PRZY UŻYCIU KARTY",
           "counterparty": "", "account": "", "import_hash": r.rows[0].import_hash}
    client.post("/api/import/csv/commit", json={"bank": "mbank", "rows": [row]})
    row["description"] = r.rows[0].description
    res = client.post("/api/import/csv/commit", json={"bank": "mbank", "rows": [row]}).json()
    assert res["added"] == 0 and res["updated"] == 1
    tx = client.get("/api/transactions").json()[0]
    assert "LIDL" in tx["description"] and tx["category_name"] == "jedzenie"


def test_rule_update_moves_existing(client):
    from app.db import connect
    c = connect()
    cats = {r["name"]: r["id"] for r in c.execute("SELECT id, name FROM categories WHERE parent_id IS NOT NULL AND kind = 'expense'")}
    c.execute("INSERT INTO transactions(date, amount_cents, category_id, description, counterparty, source, import_hash) "
              "VALUES ('2026-11-01', -2500, ?, 'kawa', 'KAWIARNIA POD LIPA KRAKOW', 'manual', 'kawa-test')", (cats["jedzenie na mieście"] if "jedzenie na mieście" in cats else cats["auto"],))
    c.commit()
    r = client.post("/api/rules", json={"pattern": "kawiarnia pod lipa", "category_id": cats["jedzenie"]})
    assert r.status_code == 200 and r.json()["moved"] == 1
    assert c.execute("SELECT category_id FROM transactions WHERE import_hash = 'kawa-test'").fetchone()[0] == cats["jedzenie"]


def test_loan_schedule_and_payment_status(client):
    csv_text = ("lp,termin,rata,kapital,odsetki,pozostaly_kapital\n"
                "1,2020-01-01,1000.00,600.00,400.00,9400.00\n"
                "2,2020-02-01,1000.00,603.00,397.00,8797.00\n"
                "3,2099-03-01,1000.00,606.00,394.00,8191.00\n")
    r = client.post("/api/loan/schedule", files={"file": ("h.csv", csv_text.encode())})
    assert r.status_code == 200 and r.json()["count"] == 3
    assert client.put("/api/loan/meta", json={"amount_cents": 1000000, "rate_pct": 5.85}).status_code == 200
    kid = cat_id(client, "kredyt mieszkanie")
    client.post("/api/transactions", json={"date": "2020-01-01", "amount_cents": -100000, "category_id": kid, "description": "SPŁATA KREDYTU"})
    d = client.get("/api/loan").json()
    assert d["card"]["balance"] == 879700
    assert d["card"]["remaining_count"] == 1
    assert d["card"]["paid_pct"] == 12.0
    st = [x["status"] for x in d["schedule"]]
    assert st == ["paid", "due", "future"]
    assert d["meta"]["rate_pct"] == 5.85
    bad = client.post("/api/loan/schedule", files={"file": ("h.csv", b"a,b\n1,2\n")})
    assert bad.status_code == 400


def test_forecast_items_once_and_apply(client):
    from datetime import date
    from app import forecast
    assert forecast.item_amount({"freq": "quarterly", "month": 3, "amount_cents": 5}, 2027, 6) == 5
    assert forecast.item_amount({"freq": "quarterly", "month": 3, "amount_cents": 5}, 2027, 7) == 0
    assert forecast.item_amount({"freq": "monthly", "end": "2027-04", "amount_cents": 5}, 2027, 5) == 0
    assert forecast.item_amount({"freq": "once", "year": 2027, "month": 8, "amount_cents": 7}, 2027, 8) == 7
    year = date.today().year + 1
    wid, cz, wak = cat_id(client, "wypłata"), cat_id(client, "czynsz"), cat_id(client, "wakacje")
    items = [{"name": "wypłata", "category_id": wid, "amount_cents": 1000000, "freq": "monthly"},
             {"name": "czynsz", "category_id": cz, "amount_cents": 100000, "freq": "monthly"},
             {"name": "wakacje", "category_id": wak, "amount_cents": 800000, "freq": "once", "year": year, "month": 7}]
    assert client.put("/api/forecast", json={"items": items, "include_loan": False, "start_override": 0}).status_code == 200
    d = client.get(f"/api/forecast/{year}").json()
    assert not d["draft"] and all(i.get("id") for i in d["items"])
    jul = d["months"][6]
    assert jul["income"] == 1000000 and jul["once"] == 800000 and jul["fixed"] == 100000
    assert d["months"][-1]["cumulative_novar"] == 12 * 900000 - 800000
    r = client.post(f"/api/forecast/{year}/apply", json={"include_variable": False}).json()
    assert r["written"] > 0
    m7 = client.get(f"/api/months/{year}/7").json()
    plans = {i["id"]: i["plan"] for g in m7["groups"] for i in g["items"]}
    assert plans[wak] == 800000 and plans[cz] == 100000 and plans[wid] == 1000000


def test_forecast_variable_add_remove(client):
    from datetime import date
    year = date.today().year + 1
    kid = cat_id(client, "kino") if any(c["name"] == "kino" for g in client.get("/api/categories").json() for c in g["children"]) else cat_id(client, "wakacje")
    assert client.put("/api/forecast", json={"include": [kid], "variable": {str(kid): 30000}}).status_code == 200
    d = client.get(f"/api/forecast/{year}").json()
    assert any(v["category_id"] == kid and v["amount"] == 30000 for v in d["variable"])
    client.put("/api/forecast", json={"exclude": [kid]})
    d = client.get(f"/api/forecast/{year}").json()
    assert all(v["category_id"] != kid for v in d["variable"]) and kid in d["excluded"]


def test_local_rules_file(client, tmp_path):
    """Reguły osobiste z data/rules_local.json: dodane raz, wczytane ponownie dopiero po zmianie pliku."""
    import json
    from app.db import connect, db_path
    from app.seed import apply_local_rules

    path = db_path().parent / "rules_local.json"
    path.write_text(json.dumps({"_opis": "x", "jan kowalski": ["między kontami", "transfer"], "garaż u sąsiada": "czynsz",
                                "nieznana": "brak takiej kategorii"}), encoding="utf-8")
    c = connect()
    r = apply_local_rules(c)
    assert r["added"] == 2 and r["missing_categories"] == ["brak takiej kategorii"]
    assert apply_local_rules(c) == {}  # bez zmian w pliku nic nie robi
    pats = {row[0] for row in c.execute("SELECT pattern FROM rules")}
    assert {"jan kowalski", "garaż u sąsiada"} <= pats
