import os
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal, Optional

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

APP_NAME = "NAYEEM AI"
BASE_DIR = Path(__file__).resolve().parent
ASSETS_DIR = BASE_DIR / "assets"
HTML_FILE = BASE_DIR / "index.html"
DB_PATH = Path(os.getenv("DB_PATH", str(BASE_DIR / "nayeem_ai.db")))
TIMEFRAMES = (15, 30, 45, 60, 180, 300)
Side = Literal["BIG", "SMALL"]

app = FastAPI(title=APP_NAME, description="NAYEEM AI signal analysis backend", version="1.2.0")
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_credentials=False,
                   allow_methods=["GET", "POST"], allow_headers=["*"])
if ASSETS_DIR.is_dir():
    app.mount("/assets", StaticFiles(directory=str(ASSETS_DIR)), name="assets")


def utc_now():
    return datetime.now(timezone.utc).isoformat()


def connect_db():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(DB_PATH, timeout=20)
    db.row_factory = sqlite3.Row
    return db


def initialize_database():
    with connect_db() as db:
        db.execute("""CREATE TABLE IF NOT EXISTS signals (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            timeframe_seconds INTEGER NOT NULL,
            period TEXT NOT NULL,
            prediction TEXT NOT NULL CHECK(prediction IN ('BIG','SMALL')),
            status TEXT NOT NULL DEFAULT 'PENDING' CHECK(status IN ('PENDING','WIN','LOSS')),
            actual_result TEXT CHECK(actual_result IN ('BIG','SMALL')),
            created_at TEXT NOT NULL,
            settled_at TEXT,
            confidence_percent REAL,
            UNIQUE(timeframe_seconds, period)
        )""")
        cols = {r[1] for r in db.execute("PRAGMA table_info(signals)").fetchall()}
        if "confidence_percent" not in cols:
            db.execute("ALTER TABLE signals ADD COLUMN confidence_percent REAL")
        db.commit()


initialize_database()


class SignalCreate(BaseModel):
    timeframe_seconds: int
    period: str = Field(min_length=1, max_length=100)
    prediction: Side
    confidence_percent: Optional[float] = Field(default=None, ge=0, le=100)


class ResultCreate(BaseModel):
    signal_id: int = Field(gt=0)
    actual_result: Side


def validate_timeframe(value):
    if value not in TIMEFRAMES:
        raise HTTPException(status_code=422, detail={"message": "Invalid timeframe", "allowed_times": list(TIMEFRAMES)})


def calculate_performance(rows):
    wins = sum(1 for r in rows if r["status"] == "WIN")
    losses = sum(1 for r in rows if r["status"] == "LOSS")
    total = wins + losses
    rate = round(wins * 100 / total, 2) if total else None
    return {"settled_signals": total, "wins": wins, "losses": losses,
            "win_rate_percent": rate, "accuracy_percent": rate,
            "performance": "INSUFFICIENT_DATA" if total < 5 else ("BAD" if rate < 80 else "GOOD" if rate <= 94 else "VERY GOOD"),
            "minimum_results_for_rating": 5}


@app.get("/")
def home():
    if not HTML_FILE.is_file():
        raise HTTPException(status_code=500, detail="index.html file not found")
    return FileResponse(str(HTML_FILE), media_type="text/html")


@app.get("/health")
def health():
    return {"status": "ok", "service": APP_NAME, "time_utc": utc_now()}


@app.get("/api/config")
def config():
    return {"name": APP_NAME, "timeframes_seconds": list(TIMEFRAMES),
            "signal_options": ["BIG", "SMALL", "WAIT"], "live_data_connected": False,
            "confidence_bands": {"BAD": "below 70%", "GOOD": "70% through 85%", "VERY GOOD": "above 85%"}}


@app.post("/api/signals", status_code=201)
def create_signal(payload: SignalCreate):
    validate_timeframe(payload.timeframe_seconds)
    period = payload.period.strip()
    if not period:
        raise HTTPException(status_code=422, detail="Period cannot be blank")
    try:
        with connect_db() as db:
            cur = db.execute("""INSERT INTO signals
                (timeframe_seconds, period, prediction, status, created_at, confidence_percent)
                VALUES (?, ?, ?, 'PENDING', ?, ?)""",
                (payload.timeframe_seconds, period, payload.prediction, utc_now(), payload.confidence_percent))
            db.commit()
            signal_id = cur.lastrowid
    except sqlite3.IntegrityError:
        raise HTTPException(status_code=409, detail="Signal already exists for this period.")
    return {"id": signal_id, "timeframe_seconds": payload.timeframe_seconds, "period": period,
            "prediction": payload.prediction, "confidence_percent": payload.confidence_percent, "status": "PENDING"}


@app.get("/api/current-signal")
def current_signal(timeframe_seconds: int = Query(default=60)):
    validate_timeframe(timeframe_seconds)
    with connect_db() as db:
        row = db.execute("""SELECT id, timeframe_seconds, period, prediction, status,
            actual_result, confidence_percent, created_at, settled_at FROM signals
            WHERE timeframe_seconds = ? ORDER BY id DESC LIMIT 1""", (timeframe_seconds,)).fetchone()
    if row is None:
        return {"signal": None, "live_data_connected": False,
                "message": "No verified live Amar Club data source is connected; WAIT is shown until a signal is supplied."}
    return {"signal": dict(row), "live_data_connected": False,
            "message": "This is the latest stored signal. It is not an automatic live Amar Club prediction."}


@app.post("/api/results")
def settle_result(payload: ResultCreate):
    with connect_db() as db:
        row = db.execute("SELECT * FROM signals WHERE id = ?", (payload.signal_id,)).fetchone()
        if row is None:
            raise HTTPException(status_code=404, detail="Signal not found")
        if row["status"] != "PENDING":
            raise HTTPException(status_code=409, detail="Signal already settled")
        status = "WIN" if row["prediction"] == payload.actual_result else "LOSS"
        db.execute("UPDATE signals SET actual_result=?, status=?, settled_at=? WHERE id=? AND status='PENDING'",
                   (payload.actual_result, status, utc_now(), payload.signal_id))
        db.commit()
    return {"signal_id": payload.signal_id, "prediction": row["prediction"],
            "actual_result": payload.actual_result, "status": status}


@app.get("/api/performance")
def performance(timeframe_seconds: Optional[int] = Query(default=None)):
    if timeframe_seconds is not None:
        validate_timeframe(timeframe_seconds)
    with connect_db() as db:
        if timeframe_seconds is None:
            rows = db.execute("SELECT status FROM signals WHERE status IN ('WIN','LOSS')").fetchall()
        else:
            rows = db.execute("SELECT status FROM signals WHERE status IN ('WIN','LOSS') AND timeframe_seconds=?", (timeframe_seconds,)).fetchall()
    result = calculate_performance(rows)
    result["timeframe_seconds"] = timeframe_seconds
    return result


@app.get("/api/history")
def history(limit: int = Query(default=20, ge=1, le=100)):
    with connect_db() as db:
        rows = db.execute("""SELECT id, timeframe_seconds, period, prediction, status,
            actual_result, confidence_percent, created_at, settled_at FROM signals
            ORDER BY id DESC LIMIT ?""", (limit,)).fetchall()
    return {"items": [dict(row) for row in rows], "count": len(rows)}


@app.get("/api")
def api_information():
    return {"name": APP_NAME, "version": "1.2.0", "status": "backend_ready",
            "endpoints": ["/health", "/api/config", "/api/current-signal", "/api/signals",
                          "/api/results", "/api/performance", "/api/history", "/docs"]}
