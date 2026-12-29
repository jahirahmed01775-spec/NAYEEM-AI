import os
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal, Optional

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

# ==========================================
# NAYEEM AI - MAIN BACKEND
# ==========================================

APP_NAME = "NAYEEM AI"

BASE_DIR = Path(__file__).resolve().parent
HTML_FILE = BASE_DIR / "index.html"

DB_PATH = Path(
    os.getenv("DB_PATH", str(BASE_DIR / "nayeem_ai.db"))
)

TIMEFRAMES = (15, 30, 45, 60, 180, 300)

Side = Literal["BIG", "SMALL"]

app = FastAPI(
    title=APP_NAME,
    description="NAYEEM AI BIG/SMALL Signal Analysis Backend",
    version="1.1.0",
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=False,
    allow_methods=["GET", "POST"],
    allow_headers=["*"],
)


# ==========================================
# DATABASE
# ==========================================

def utc_now():
    return datetime.now(timezone.utc).isoformat()


def connect_db():
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)

    db = sqlite3.connect(
        DB_PATH,
        timeout=20
    )

    db.row_factory = sqlite3.Row
    return db


def initialize_database():

    with connect_db() as db:

        db.execute("""
            CREATE TABLE IF NOT EXISTS signals (
                id INTEGER PRIMARY KEY AUTOINCREMENT,

                timeframe_seconds INTEGER NOT NULL,

                period TEXT NOT NULL,

                prediction TEXT NOT NULL
                    CHECK(prediction IN ('BIG','SMALL')),

                status TEXT NOT NULL DEFAULT 'PENDING'
                    CHECK(status IN ('PENDING','WIN','LOSS')),

                actual_result TEXT
                    CHECK(actual_result IN ('BIG','SMALL')),

                created_at TEXT NOT NULL,

                settled_at TEXT,

                UNIQUE(timeframe_seconds, period)
            )
        """)

        db.commit()


initialize_database()


# ==========================================
# REQUEST MODELS
# ==========================================

class SignalCreate(BaseModel):

    timeframe_seconds: int

    period: str = Field(
        min_length=1,
        max_length=100
    )

    prediction: Side


class ResultCreate(BaseModel):

    signal_id: int = Field(gt=0)

    actual_result: Side


# ==========================================
# VALIDATION
# ==========================================

def validate_timeframe(value):

    if value not in TIMEFRAMES:

        raise HTTPException(
            status_code=422,
            detail={
                "message": "Invalid timeframe",
                "allowed_times": list(TIMEFRAMES)
            }
        )


# ==========================================
# PERFORMANCE CALCULATION
# ==========================================

def calculate_performance(rows):

    wins = sum(
        1 for row in rows
        if row["status"] == "WIN"
    )

    losses = sum(
        1 for row in rows
        if row["status"] == "LOSS"
    )

    total = wins + losses

    rate = (
        round(wins * 100 / total, 2)
        if total > 0
        else None
    )

    if total < 5:

        rating = "INSUFFICIENT_DATA"

    elif rate < 80:

        rating = "BAD"

    elif rate < 95:

        rating = "GOOD"

    else:

        rating = "VERY GOOD"

    return {
        "settled_signals": total,
        "wins": wins,
        "losses": losses,
        "win_rate_percent": rate,
        "accuracy_percent": rate,
        "performance": rating,
        "minimum_results_for_rating": 5
    }


# ==========================================
# WEBSITE HOME
# ==========================================

@app.get("/")
def home():

    if not HTML_FILE.is_file():

        raise HTTPException(
            status_code=500,
            detail="index.html file not found"
        )

    return FileResponse(
        path=str(HTML_FILE),
        media_type="text/html"
    )


# ==========================================
# HEALTH CHECK
# ==========================================

@app.get("/health")
def health():

    return {
        "status": "ok",
        "service": APP_NAME,
        "time_utc": utc_now()
    }


# ==========================================
# APP CONFIGURATION
# ==========================================

@app.get("/api/config")
def config():

    return {
        "name": APP_NAME,

        "timeframes_seconds": list(TIMEFRAMES),

        "signal_options": [
            "BIG",
            "SMALL",
            "WAIT"
        ],

        "live_data_connected": False,

        "message": (
            "No verified Amar Club live data source "
            "is connected yet."
        )
    }


# ==========================================
# CREATE SIGNAL
# ==========================================

@app.post("/api/signals", status_code=201)
def create_signal(payload: SignalCreate):

    validate_timeframe(
        payload.timeframe_seconds
    )

    period = payload.period.strip()

    if not period:

        raise HTTPException(
            status_code=422,
            detail="Period cannot be blank"
        )

    try:

        with connect_db() as db:

            cursor = db.execute(
                """
                INSERT INTO signals (
                    timeframe_seconds,
                    period,
                    prediction,
                    status,
                    created_at
                )
                VALUES (?, ?, ?, 'PENDING', ?)
                """,
                (
                    payload.timeframe_seconds,
                    period,
                    payload.prediction,
                    utc_now()
                )
            )

            db.commit()

            signal_id = cursor.lastrowid

    except sqlite3.IntegrityError:

        raise HTTPException(
            status_code=409,
            detail="Signal already exists for this period."
        )

    return {
        "id": signal_id,
        "timeframe_seconds": payload.timeframe_seconds,
        "period": period,
        "prediction": payload.prediction,
        "status": "PENDING"
    }


# ==========================================
# SETTLE SIGNAL RESULT
# ==========================================

@app.post("/api/results")
def settle_result(payload: ResultCreate):

    with connect_db() as db:

        row = db.execute(
            """
            SELECT *
            FROM signals
            WHERE id = ?
            """,
            (payload.signal_id,)
        ).fetchone()

        if row is None:

            raise HTTPException(
                status_code=404,
                detail="Signal not found"
            )

        if row["status"] != "PENDING":

            raise HTTPException(
                status_code=409,
                detail="Signal already settled"
            )

        status = (
            "WIN"
            if row["prediction"] == payload.actual_result
            else "LOSS"
        )

        db.execute(
            """
            UPDATE signals

            SET actual_result = ?,
                status = ?,
                settled_at = ?

            WHERE id = ?
            AND status = 'PENDING'
            """,
            (
                payload.actual_result,
                status,
                utc_now(),
                payload.signal_id
            )
        )

        db.commit()

    return {
        "signal_id": payload.signal_id,
        "prediction": row["prediction"],
        "actual_result": payload.actual_result,
        "status": status
    }


# ==========================================
# PERFORMANCE API
# ==========================================

@app.get("/api/performance")
def performance(
    timeframe_seconds: Optional[int] = Query(
        default=None
    )
):

    if timeframe_seconds is not None:

        validate_timeframe(timeframe_seconds)

    with connect_db() as db:

        if timeframe_seconds is None:

            rows = db.execute(
                """
                SELECT status
                FROM signals
                WHERE status IN ('WIN', 'LOSS')
                """
            ).fetchall()

        else:

            rows = db.execute(
                """
                SELECT status
                FROM signals

                WHERE status IN ('WIN', 'LOSS')
                AND timeframe_seconds = ?
                """,
                (timeframe_seconds,)
            ).fetchall()

    result = calculate_performance(rows)

    result["timeframe_seconds"] = timeframe_seconds

    return result


# ==========================================
# SIGNAL HISTORY API
# ==========================================

@app.get("/api/history")
def history(
    limit: int = Query(
        default=20,
        ge=1,
        le=100
    )
):

    with connect_db() as db:

        rows = db.execute(
            """
            SELECT
                id,
                timeframe_seconds,
                period,
                prediction,
                status,
                actual_result,
                created_at,
                settled_at

            FROM signals

            ORDER BY id DESC

            LIMIT ?
            """,
            (limit,)
        ).fetchall()

    return {
        "items": [
            dict(row)
            for row in rows
        ],

        "count": len(rows)
    }


# ==========================================
# API INFORMATION
# ==========================================

@app.get("/api")
def api_information():

    return {
        "name": APP_NAME,
        "version": "1.1.0",
        "status": "backend_ready",
        "endpoints": [
            "/health",
            "/api/config",
            "/api/signals",
            "/api/results",
            "/api/performance",
            "/api/history",
            "/docs"
        ]
    }
