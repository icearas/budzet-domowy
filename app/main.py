"""Budżet domowy: API (FastAPI) + statyczny frontend (PWA)."""
from __future__ import annotations

import json
import os
import re
import secrets
import sqlite3
import subprocess
import tempfile
import time
from contextlib import asynccontextmanager
from datetime import date
from pathlib import Path
from typing import Literal

from fastapi import Depends, FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from starlette.middleware.sessions import SessionMiddleware

from app import budget, forecast, loan
from app.auth import check_rate_limit, register_failure, require_user, verify_password
from app.backup import backup_to, export_json, restore_json
from app.db import BASE_DIR, connect, db_path, get_setting, init_db, set_setting
from app.importers.bank_csv import parse_bank_csv
from app.importers.excel import ExcelEntry, parse_budget_xlsx
from app.seed import apply_local_rules, ensure_defaults, seed_categories

STATIC_DIR = BASE_DIR / "static"
STARTED = time.time()


def _app_version() -> str:
    try:
        m = re.search(r'CACHE = "([^"]+)"', (STATIC_DIR / "sw.js").read_text())
        return m.group(1) if m else "?"
    except OSError:
        return "?"


APP_VERSION = _app_version()
MAX_UPLOAD = 10 * 1024 * 1024


def _secret_key() -> str:
    env = os.environ.get("BUDZET_SECRET")
    if env:
        return env
    path = db_path().parent / ".secret"
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        path.write_text(secrets.token_urlsafe(48))
        path.chmod(0o600)
    return path.read_text().strip()


def get_db():
    conn = connect()
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


@asynccontextmanager
async def lifespan(app: FastAPI):
    conn = connect()
    init_db(conn)
    seed_categories(conn)
    ensure_defaults(conn)
    apply_local_rules(conn)
    conn.close()
    yield


def create_app() -> FastAPI:
    app = FastAPI(title="Budżet domowy", docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)
    app.add_middleware(
        SessionMiddleware, secret_key=_secret_key(), session_cookie="budzet_session",
        max_age=60 * 60 * 24 * 30, same_site="strict",
        https_only=os.environ.get("BUDZET_COOKIE_SECURE", "0") == "1",
    )

    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        resp = await call_next(request)
        resp.headers["X-Frame-Options"] = "DENY"
        resp.headers["X-Content-Type-Options"] = "nosniff"
        resp.headers["Referrer-Policy"] = "no-referrer"
        resp.headers["Content-Security-Policy"] = (
            "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; script-src 'self'; "
            "connect-src 'self'; manifest-src 'self'; frame-ancestors 'none'"
        )
        if request.url.path.startswith("/api/"):
            resp.headers["Cache-Control"] = "no-store"
        return resp

    register_routes(app)
    app.mount("/", StaticFiles(directory=STATIC_DIR, html=True), name="static")
    return app


# ---------------- modele ----------------

class LoginIn(BaseModel):
    username: str
    password: str


class CategoryIn(BaseModel):
    name: str = Field(min_length=1, max_length=80)
    kind: Literal["income", "expense", "transfer"] = "expense"
    parent_id: int | None = None
    icon: str = Field(default="•", max_length=8)
    color: str = Field(default="#8a8f98", pattern=r"^#[0-9a-fA-F]{6}$")
    sort: int = 0
    archived: bool = False


class PlanIn(BaseModel):
    category_id: int
    amount_cents: int = Field(ge=0)


class TransactionIn(BaseModel):
    date: date
    amount_cents: int
    category_id: int | None = None
    description: str = ""
    counterparty: str = ""
    account: str = ""
    note: str = ""


class ImportRow(BaseModel):
    date: date
    amount_cents: int
    category_id: int | None = None
    description: str = ""
    counterparty: str = ""
    account: str = ""
    import_hash: str
    learn: str | None = None  # fragment tekstu do zapamiętania jako reguła


class ImportCommitIn(BaseModel):
    bank: str
    rows: list[ImportRow]


class RuleIn(BaseModel):
    pattern: str = Field(min_length=2, max_length=120)
    category_id: int


class SettingsIn(BaseModel):
    opening_balance_cents: int | None = None
    opening_month: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}$")


class ClearIn(BaseModel):
    what: Literal["excel", "plans", "transactions", "all"]
    confirm: str


class ExcelCommitIn(BaseModel):
    entries: list[dict]
    actuals_before: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}$")



class LoanMetaIn(BaseModel):
    name: str | None = Field(default=None, max_length=80)
    amount_cents: int | None = Field(default=None, ge=0)
    start_date: str | None = Field(default=None, pattern=r"^(\d{4}-\d{2}-\d{2})?$")
    rate_pct: float | None = Field(default=None, ge=0, le=30)
    rate_type: str | None = Field(default=None, pattern=r"^(zmienne|stałe|okresowo stałe)$")
    installment_type: str | None = Field(default=None, pattern=r"^(równe|malejące)$")
    property_value_cents: int | None = Field(default=None, ge=0)

class ForecastItemIn(BaseModel):
    id: str | None = Field(default=None, max_length=20)
    name: str = Field(default="", max_length=80)
    category_id: int
    amount_cents: int = Field(ge=0)
    freq: str = Field(default="monthly", pattern=r"^(monthly|quarterly|yearly|once)$")
    month: int | None = Field(default=None, ge=1, le=12)
    year: int | None = Field(default=None, ge=2000, le=2100)
    start: str | None = Field(default=None, pattern=r"^(\d{4}-\d{2})?$")
    end: str | None = Field(default=None, pattern=r"^(\d{4}-\d{2})?$")


class ForecastIn(BaseModel):
    items: list[ForecastItemIn] | None = None
    variable: dict[str, int | None] | None = None
    avg_months: int | None = Field(default=None, ge=1, le=12)
    include_loan: bool | None = None
    start_override: int | None = None
    reset_start: bool = False
    exclude: list[int] | None = None
    include: list[int] | None = None


class ForecastApplyIn(BaseModel):
    include_variable: bool = True


async def _read_upload(f: UploadFile) -> bytes:
    data = await f.read(MAX_UPLOAD + 1)
    if len(data) > MAX_UPLOAD:
        raise HTTPException(413, "Plik jest za duży (limit 10 MB).")
    return data


# ---------------- trasy ----------------

def register_routes(app: FastAPI) -> None:
    U = Depends(require_user)

    @app.get("/api/health")
    def health():
        return {"ok": True, "started": STARTED, "version": APP_VERSION}

    @app.post("/api/admin/update")
    def run_update(user: str = U):
        """Uruchamia scripts/update.sh w tle (pobranie kodu z GitHuba, kopia bazy, restart usługi).
        Osobna sesja procesu, żeby restart aplikacji nie przerwał skryptu."""
        script = BASE_DIR / "scripts" / "update.sh"
        if not script.exists():
            raise HTTPException(404, "Brak scripts/update.sh")
        log = db_path().parent / "update.log"
        env = {**os.environ, "GIT_TERMINAL_PROMPT": "0"}
        with open(log, "w") as f:
            subprocess.Popen(["/bin/bash", str(script)], cwd=BASE_DIR, stdout=f, stderr=subprocess.STDOUT,
                             stdin=subprocess.DEVNULL, start_new_session=True, env=env)
        return {"started": True}

    @app.get("/api/admin/update-log")
    def update_log(user: str = U):
        log = db_path().parent / "update.log"
        text = log.read_text(errors="replace") if log.exists() else ""
        return {"log": "\n".join(text.splitlines()[-40:])}

    @app.post("/api/login")
    def login(body: LoginIn, request: Request, db: sqlite3.Connection = Depends(get_db)):
        key = request.client.host if request.client else "?"
        check_rate_limit(key)
        row = db.execute("SELECT username, pw_hash FROM users WHERE username = ?",
                         (body.username.strip().lower(),)).fetchone()
        if not row or not verify_password(body.password, row["pw_hash"]):
            register_failure(key)
            raise HTTPException(401, "Nieprawidłowy login lub hasło.")
        request.session.clear()
        request.session["user"] = row["username"]
        return {"user": row["username"]}

    @app.post("/api/logout")
    def logout(request: Request):
        request.session.clear()
        return {"ok": True}

    @app.get("/api/me")
    def me(user: str = U, db: sqlite3.Connection = Depends(get_db)):
        return {"user": user}

    # --- kategorie ---
    @app.get("/api/categories")
    def list_categories(all: bool = False, user: str = U, db=Depends(get_db)):
        return budget.category_tree(db, include_archived=all)

    @app.post("/api/categories")
    def create_category(body: CategoryIn, user: str = U, db=Depends(get_db)):
        if body.parent_id is not None:
            parent = db.execute("SELECT kind FROM categories WHERE id = ? AND parent_id IS NULL",
                                (body.parent_id,)).fetchone()
            if not parent:
                raise HTTPException(400, "Kategoria nadrzędna nie istnieje.")
            body.kind = parent["kind"]
        cid = db.execute(
            "INSERT INTO categories(parent_id, name, kind, icon, color, sort, archived) VALUES (?,?,?,?,?,?,?)",
            (body.parent_id, body.name.strip(), body.kind, body.icon, body.color, body.sort, int(body.archived)),
        ).lastrowid
        return {"id": cid}

    @app.put("/api/categories/{cid}")
    def update_category(cid: int, body: CategoryIn, user: str = U, db=Depends(get_db)):
        cur = db.execute("SELECT * FROM categories WHERE id = ?", (cid,)).fetchone()
        if not cur:
            raise HTTPException(404, "Nie ma takiej kategorii.")
        db.execute(
            "UPDATE categories SET name=?, icon=?, color=?, sort=?, archived=?, kind=? WHERE id=?",
            (body.name.strip(), body.icon, body.color, body.sort, int(body.archived),
             cur["kind"] if cur["parent_id"] else body.kind, cid),
        )
        if cur["parent_id"] is None and body.kind != cur["kind"]:
            db.execute("UPDATE categories SET kind = ? WHERE parent_id = ?", (body.kind, cid))
        return {"ok": True}

    @app.delete("/api/categories/{cid}")
    def delete_category(cid: int, user: str = U, db=Depends(get_db)):
        used = db.execute(
            "SELECT COUNT(*) FROM transactions WHERE category_id IN (SELECT id FROM categories WHERE id = ? OR parent_id = ?)",
            (cid, cid)).fetchone()[0]
        if used:
            db.execute("UPDATE categories SET archived = 1 WHERE id = ? OR parent_id = ?", (cid, cid))
            return {"archived": True, "transactions": used}
        db.execute("DELETE FROM categories WHERE id = ?", (cid,))
        return {"deleted": True}

    # --- podsumowania i plan ---
    @app.get("/api/years/{year}")
    def year_view(year: int, user: str = U, db=Depends(get_db)):
        return budget.year_summary(db, year)

    @app.get("/api/months/{year}/{month}")
    def month_view(year: int, month: int, user: str = U, db=Depends(get_db)):
        if not 1 <= month <= 12:
            raise HTTPException(400, "Zły miesiąc.")
        return budget.month_summary(db, year, month)

    @app.put("/api/plans/{year}/{month}")
    def set_plan(year: int, month: int, body: PlanIn, user: str = U, db=Depends(get_db)):
        if body.amount_cents == 0:
            db.execute("DELETE FROM plans WHERE year=? AND month=? AND category_id=?", (year, month, body.category_id))
        else:
            db.execute(
                "INSERT INTO plans VALUES (?,?,?,?) ON CONFLICT(year, month, category_id) DO UPDATE SET amount_cents = excluded.amount_cents",
                (year, month, body.category_id, body.amount_cents))
        return {"ok": True}

    @app.post("/api/plans/{year}/{month}/copy-previous")
    def copy_previous(year: int, month: int, overwrite: bool = False, user: str = U, db=Depends(get_db)):
        return {"copied": budget.copy_plan(db, year, month, overwrite)}

    # --- transakcje ---
    @app.get("/api/transactions")
    def list_transactions(year: int | None = None, month: int | None = None, category_id: int | None = None,
                          uncategorized: bool = False, q: str = "", limit: int = 500, gateway: bool = False,
                          user: str = U, db=Depends(get_db)):
        sql = """SELECT t.*, c.name AS category_name, c.icon AS category_icon, c.color AS category_color, c.kind AS category_kind
                 FROM transactions t LEFT JOIN categories c ON c.id = t.category_id WHERE 1=1"""
        args: list = []
        if year and month:
            s, e = budget.month_range(year, month)
            sql += " AND t.date >= ? AND t.date < ?"
            args += [s, e]
        elif year:
            sql += " AND t.date >= ? AND t.date < ?"
            args += [f"{year}-01-01", f"{year + 1}-01-01"]
        if category_id:
            sql += " AND (t.category_id = ? OR t.category_id IN (SELECT id FROM categories WHERE parent_id = ?))"
            args += [category_id, category_id]
        if uncategorized:
            sql += " AND t.category_id IS NULL"
        if gateway:
            # płatności przez bramki (PayPro, PayU…), przy których bank nie podał sklepu, a nikt go jeszcze nie wpisał
            sql += (" AND (" + " OR ".join(["lower(coalesce(t.counterparty, '')) LIKE ?"] * len(budget.PAYMENT_GATEWAYS)) + ")"
                    " AND ((t.description LIKE 'BLIK REF%' AND t.description NOT LIKE '% · %') OR trim(coalesce(t.description, '')) = '')"
                    " AND trim(coalesce(t.note, '')) = ''")
            args += [f"%{g}%" for g in budget.PAYMENT_GATEWAYS]
        if q:
            sql += " AND (t.description LIKE ? OR t.counterparty LIKE ? OR t.note LIKE ?)"
            args += [f"%{q}%"] * 3
        sql += " ORDER BY t.date DESC, t.id DESC LIMIT ?"
        args.append(min(limit, 5000))
        return [dict(r) for r in db.execute(sql, args)]

    @app.post("/api/transactions")
    def create_transaction(body: TransactionIn, user: str = U, db=Depends(get_db)):
        tid = db.execute(
            "INSERT INTO transactions(date, amount_cents, category_id, description, counterparty, account, note, source) VALUES (?,?,?,?,?,?,?, 'manual')",
            (body.date.isoformat(), body.amount_cents, body.category_id, body.description.strip(),
             body.counterparty.strip(), body.account.strip(), body.note.strip())).lastrowid
        return {"id": tid}

    @app.put("/api/transactions/{tid}")
    def update_transaction(tid: int, body: TransactionIn, user: str = U, db=Depends(get_db)):
        n = db.execute(
            "UPDATE transactions SET date=?, amount_cents=?, category_id=?, description=?, counterparty=?, account=?, note=? WHERE id=?",
            (body.date.isoformat(), body.amount_cents, body.category_id, body.description.strip(),
             body.counterparty.strip(), body.account.strip(), body.note.strip(), tid)).rowcount
        if not n:
            raise HTTPException(404, "Nie ma takiej transakcji.")
        return {"ok": True}

    @app.patch("/api/transactions/{tid}/category")
    def set_tx_category(tid: int, body: dict, user: str = U, db=Depends(get_db)):
        db.execute("UPDATE transactions SET category_id = ? WHERE id = ?", (body.get("category_id"), tid))
        return {"ok": True}

    @app.delete("/api/transactions/{tid}")
    def delete_transaction(tid: int, user: str = U, db=Depends(get_db)):
        db.execute("DELETE FROM transactions WHERE id = ?", (tid,))
        return {"ok": True}

    # --- import CSV ---
    @app.post("/api/import/csv/preview")
    async def csv_preview(file: UploadFile = File(...), bank: str = Form("auto"), user: str = U, db=Depends(get_db)):
        data = await _read_upload(file)
        try:
            result = parse_bank_csv(data, bank)
        except ValueError as e:
            raise HTTPException(400, str(e))
        out = result.to_dict()
        existing = {r[0] for r in db.execute("SELECT import_hash FROM transactions WHERE import_hash IS NOT NULL")}
        for r in out["rows"]:
            r["duplicate"] = r["import_hash"] in existing
            r["category_id"] = budget.suggest_category(db, f"{r['counterparty']} {r['description']}", r['counterparty'])
        return out

    @app.post("/api/import/csv/commit")
    def csv_commit(body: ImportCommitIn, user: str = U, db=Depends(get_db)):
        added = skipped = learned = updated = 0
        for r in body.rows:
            exists = db.execute("SELECT id, description, category_id FROM transactions WHERE import_hash = ?",
                                (r.import_hash,)).fetchone()
            if exists:
                # duplikat: uzupełnij opis, jeśli nowy import ma pełniejszy (np. tytuł z mBanku)
                if len(r.description) > len(exists["description"] or ""):
                    db.execute("UPDATE transactions SET description = ? WHERE id = ?", (r.description, exists["id"]))
                    updated += 1
                    # płatność przez bramkę: z pełniejszym opisem (adres sklepu) kategoria może być trafniejsza
                    if any(g in (r.counterparty or "").lower() for g in budget.PAYMENT_GATEWAYS):
                        cid = budget.suggest_category(db, f"{r.counterparty} {r.description}", r.counterparty)
                        if cid and cid != exists["category_id"]:
                            db.execute("UPDATE transactions SET category_id = ? WHERE id = ?", (cid, exists["id"]))
                skipped += 1
            else:
                db.execute(
                    """INSERT INTO transactions(date, amount_cents, category_id, description, counterparty, account, source, import_hash)
                       VALUES (?,?,?,?,?,?,?,?)""",
                    (r.date.isoformat(), r.amount_cents, r.category_id, r.description, r.counterparty,
                     r.account, f"csv:{body.bank}", r.import_hash))
                added += 1
            if r.learn and r.category_id and len(r.learn.strip()) >= 3:
                db.execute(
                    "INSERT INTO rules(pattern, category_id) VALUES (?, ?) ON CONFLICT(pattern) DO UPDATE SET category_id = excluded.category_id",
                    (r.learn.strip(), r.category_id))
                learned += 1
        # nowe opisy mogą pasować do reguł: przypisz nieprzypisane
        for t in db.execute("SELECT id, description, counterparty FROM transactions WHERE category_id IS NULL").fetchall():
            cid = budget.suggest_category(db, f"{t['counterparty']} {t['description']}", t['counterparty'])
            if cid:
                db.execute("UPDATE transactions SET category_id = ? WHERE id = ?", (cid, t["id"]))
        budget.assign_refunds(db)
        return {"added": added, "skipped": skipped, "learned": learned, "updated": updated}

    # --- import Excel ---
    @app.post("/api/import/excel/preview")
    async def excel_preview(file: UploadFile = File(...), year: int = Form(...), user: str = U):
        data = await _read_upload(file)
        try:
            entries = parse_budget_xlsx(data, default_year=year)
        except ValueError as e:
            raise HTTPException(400, str(e))
        except Exception:
            raise HTTPException(400, "Nie udało się odczytać pliku. Zapisz go jako .xlsx i spróbuj ponownie.")
        return {"entries": [e.__dict__ for e in entries]}

    @app.post("/api/import/excel/commit")
    def excel_commit(body: ExcelCommitIn, user: str = U, db=Depends(get_db)):
        try:
            entries = [ExcelEntry(**e) for e in body.entries]
        except TypeError:
            raise HTTPException(400, "Niepoprawne dane importu.")
        result = budget.apply_excel(db, entries, body.actuals_before)
        if not get_setting(db, "opening_month") and entries:
            first = min((e.year, e.month) for e in entries)
            set_setting(db, "opening_month", f"{first[0]:04d}-{first[1]:02d}")
        return result

    # --- reguły ---
    @app.get("/api/rules")
    def list_rules(user: str = U, db=Depends(get_db)):
        return [dict(r) for r in db.execute(
            "SELECT r.*, c.name AS category_name, c.icon AS category_icon FROM rules r JOIN categories c ON c.id = r.category_id ORDER BY r.pattern")]

    @app.post("/api/rules")
    def create_rule(body: RuleIn, user: str = U, db=Depends(get_db)):
        db.execute(
            "INSERT INTO rules(pattern, category_id) VALUES (?, ?) ON CONFLICT(pattern) DO UPDATE SET category_id = excluded.category_id",
            (body.pattern.strip(), body.category_id))
        # przenieś pasujące transakcje (także te z inną kategorią), dla których ta reguła jest najlepszym dopasowaniem
        p = body.pattern.strip().lower()
        moved = 0
        for t in db.execute("SELECT id, description, counterparty, category_id FROM transactions").fetchall():
            text = f"{t['counterparty']} {t['description']}"
            if p not in text.lower() or t["category_id"] == body.category_id:
                continue
            if budget.suggest_category(db, text, t["counterparty"]) == body.category_id:
                db.execute("UPDATE transactions SET category_id = ? WHERE id = ?", (body.category_id, t["id"]))
                moved += 1
        return {"ok": True, "moved": moved}

    @app.post("/api/rules/apply")
    def apply_rules(user: str = U, db=Depends(get_db)):
        n = 0
        for t in db.execute("SELECT id, description, counterparty FROM transactions WHERE category_id IS NULL").fetchall():
            cid = budget.suggest_category(db, f"{t['counterparty']} {t['description']}", t['counterparty'])
            if cid:
                db.execute("UPDATE transactions SET category_id = ? WHERE id = ?", (cid, t["id"]))
                n += 1
        return {"categorized": n}

    @app.delete("/api/rules/{rid}")
    def delete_rule(rid: int, user: str = U, db=Depends(get_db)):
        db.execute("DELETE FROM rules WHERE id = ?", (rid,))
        return {"ok": True}

    # --- kredyt hipoteczny ---
    @app.get("/api/loan")
    def get_loan(user: str = U, db=Depends(get_db)):
        return loan.summary(db)

    @app.put("/api/loan/meta")
    def put_loan_meta(body: LoanMetaIn, user: str = U, db=Depends(get_db)):
        data = loan.load(db)
        data["meta"] = {**data.get("meta", {}), **body.model_dump(exclude_none=True)}
        loan.save(db, data)
        return {"ok": True}

    @app.post("/api/loan/schedule")
    async def upload_loan_schedule(file: UploadFile = File(...), user: str = U, db=Depends(get_db)):
        try:
            rows = loan.parse_schedule_csv(await _read_upload(file))
        except (ValueError, KeyError) as e:
            raise HTTPException(400, f"Nie udało się odczytać harmonogramu: {e}")
        data = loan.load(db)
        data["schedule"] = rows
        loan.save(db, data)
        return {"ok": True, "count": len(rows), "first": rows[0]["due"], "last": rows[-1]["due"]}

    # --- plan roczny (prognoza) ---
    @app.get("/api/forecast/{year}")
    def get_forecast(year: int, user: str = U, db=Depends(get_db)):
        return forecast.build(db, year)

    @app.put("/api/forecast")
    def put_forecast(body: ForecastIn, user: str = U, db=Depends(get_db)):
        data = forecast.load(db)
        if not data.get("saved") and body.items is None:
            data["items"] = forecast.starter_items(db, date.today())
        if body.items is not None:
            data["items"] = [{k: v for k, v in it.model_dump().items() if v not in (None, "")} for it in body.items]
        if body.variable is not None:
            for k, v in body.variable.items():
                if v is None:
                    data["variable"].pop(k, None)
                else:
                    data["variable"][k] = max(0, v)
        if body.avg_months is not None:
            data["avg_months"] = body.avg_months
            data["variable"] = {}
        for cid in body.exclude or []:
            data["variable"].pop(str(cid), None)
            if cid not in data["excluded"]:
                data["excluded"].append(cid)
        if body.include:
            data["excluded"] = [c for c in data["excluded"] if c not in body.include]
        if body.include_loan is not None:
            data["include_loan"] = body.include_loan
        if body.start_override is not None:
            data["start_override"] = body.start_override
        if body.reset_start:
            data["start_override"] = None
        forecast.save(db, data)
        return {"ok": True}

    @app.post("/api/forecast/{year}/apply")
    def apply_forecast(year: int, body: ForecastApplyIn, user: str = U, db=Depends(get_db)):
        return forecast.apply_to_plans(db, year, body.include_variable)

    # --- ustawienia ---
    @app.get("/api/settings")
    def get_settings(user: str = U, db=Depends(get_db)):
        bal, om = budget._opening(db)
        return {"opening_balance_cents": bal, "opening_month": get_setting(db, "opening_month"), "effective_opening_month": om}

    @app.put("/api/settings")
    def put_settings(body: SettingsIn, user: str = U, db=Depends(get_db)):
        if body.opening_balance_cents is not None:
            set_setting(db, "opening_balance_cents", str(body.opening_balance_cents))
        if body.opening_month is not None:
            set_setting(db, "opening_month", body.opening_month)
        return {"ok": True}

    # --- kopie zapasowe ---
    @app.get("/api/backup/db")
    def download_db(user: str = U):
        tmp = Path(tempfile.mkdtemp()) / f"budzet-{date.today().isoformat()}.db"
        backup_to(tmp)
        return FileResponse(tmp, filename=tmp.name, media_type="application/octet-stream")

    @app.get("/api/backup/json")
    def download_json(user: str = U, db=Depends(get_db)):
        payload = json.dumps(export_json(db), ensure_ascii=False, indent=1)
        return Response(payload, media_type="application/json", headers={
            "Content-Disposition": f'attachment; filename="budzet-{date.today().isoformat()}.json"'})

    @app.post("/api/admin/clear")
    def clear_data(body: ClearIn, user: str = U, db=Depends(get_db)):
        if body.confirm != "USUŃ":
            raise HTTPException(400, "Wpisz USUŃ, aby potwierdzić.")
        from app.backup import rotate_backup
        rotate_backup(db_path().parent / "backups", keep=60)  # kopia przed czyszczeniem
        counts = {}
        if body.what in ("excel", "all"):
            counts["transactions_excel"] = db.execute("DELETE FROM transactions WHERE source = 'excel'").rowcount
        if body.what in ("excel", "plans", "all"):
            counts["plans"] = db.execute("DELETE FROM plans").rowcount
        if body.what in ("transactions", "all"):
            counts["transactions"] = db.execute("DELETE FROM transactions").rowcount
        if body.what == "all":
            db.execute("DELETE FROM settings WHERE key IN ('opening_month', 'opening_balance_cents')")
        return counts

    @app.post("/api/backup/restore")
    async def restore(file: UploadFile = File(...), confirm: str = Form(...), user: str = U, db=Depends(get_db)):
        if confirm != "PRZYWRÓĆ":
            raise HTTPException(400, "Wpisz PRZYWRÓĆ, aby potwierdzić.")
        try:
            data = json.loads(await _read_upload(file))
            return restore_json(db, data)
        except (ValueError, json.JSONDecodeError) as e:
            raise HTTPException(400, str(e))


app = create_app()
