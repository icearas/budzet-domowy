import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
FIX = Path(__file__).parent / "fixtures"


@pytest.fixture(scope="session", autouse=True)
def fixtures_built():
    from tests.make_fixtures import build, MBANK, ING, PEKAO
    FIX.mkdir(exist_ok=True)
    build(FIX / "budzet.xlsx")
    (FIX / "mbank.csv").write_bytes(MBANK.encode("cp1250"))
    (FIX / "ing.csv").write_bytes(ING.encode("cp1250"))
    (FIX / "pekao.csv").write_bytes(PEKAO.encode("utf-8"))


@pytest.fixture()
def client(tmp_path, monkeypatch):
    monkeypatch.setenv("BUDZET_DB", str(tmp_path / "test.db"))
    monkeypatch.setenv("BUDZET_SECRET", "test-secret")
    from fastapi.testclient import TestClient
    from app.auth import create_user
    from app.db import connect, init_db
    from app.main import create_app

    conn = connect()
    init_db(conn)
    create_user(conn, "ola", "bardzo-tajne-haslo")
    conn.close()
    with TestClient(create_app()) as c:
        r = c.post("/api/login", json={"username": "Ola", "password": "bardzo-tajne-haslo"})
        assert r.status_code == 200
        yield c
