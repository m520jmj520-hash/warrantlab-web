"""Local SQLite persistence for daily warrant snapshots."""
from __future__ import annotations

import sqlite3
from pathlib import Path
import pandas as pd

DB_PATH = Path("warrantlab.db")


def connect():
    conn = sqlite3.connect(DB_PATH, check_same_thread=False)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS daily_quotes (
            code TEXT NOT NULL,
            date TEXT NOT NULL,
            close REAL,
            bid REAL,
            ask REAL,
            volume REAL,
            iv REAL,
            market TEXT,
            PRIMARY KEY(code, date)
        )
    """)
    conn.execute("""
        CREATE TABLE IF NOT EXISTS scan_log (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            scan_time TEXT NOT NULL,
            master_count INTEGER,
            quote_count INTEGER,
            message TEXT
        )
    """)
    conn.commit()
    return conn


def save_quotes(quotes: pd.DataFrame, date_value: str):
    if quotes.empty:
        return 0
    frame = quotes.copy()
    frame["date"] = date_value
    for col in ("code", "date", "close", "bid", "ask", "volume", "iv", "market"):
        if col not in frame:
            frame[col] = None
    rows = []
    for r in frame.itertuples(index=False):
        rows.append((
            str(getattr(r, "code")),
            str(date_value),
            _float(getattr(r, "close", None)),
            _float(getattr(r, "bid", None)),
            _float(getattr(r, "ask", None)),
            _float(getattr(r, "volume", None)),
            _float(getattr(r, "iv", None)),
            str(getattr(r, "market", "")),
        ))
    conn = connect()
    conn.executemany("""
        INSERT OR REPLACE INTO daily_quotes
        (code, date, close, bid, ask, volume, iv, market)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
    """, rows)
    conn.commit()
    conn.close()
    return len(rows)


def _float(value):
    try:
        if pd.isna(value):
            return None
        return float(value)
    except (TypeError, ValueError):
        return None


def load_history():
    conn = connect()
    frame = pd.read_sql_query(
        "SELECT code, date, close, bid, ask, volume, iv, market FROM daily_quotes ORDER BY code, date",
        conn,
    )
    conn.close()
    if not frame.empty:
        frame["date"] = pd.to_datetime(frame["date"], errors="coerce")
    return frame


def log_scan(master_count, quote_count, message):
    conn = connect()
    conn.execute(
        "INSERT INTO scan_log(scan_time, master_count, quote_count, message) VALUES(datetime('now'), ?, ?, ?)",
        (int(master_count), int(quote_count), str(message)),
    )
    conn.commit()
    conn.close()


def load_scan_log(limit=20):
    conn = connect()
    frame = pd.read_sql_query(
        "SELECT scan_time, master_count, quote_count, message FROM scan_log ORDER BY id DESC LIMIT ?",
        conn, params=(int(limit),),
    )
    conn.close()
    return frame
