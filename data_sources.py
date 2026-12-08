"""Official Taiwan warrant data adapters.

The adapters intentionally preserve raw source rows and report schema mismatches.
Endpoints:
- TWSE OpenAPI listed warrant master: /opendata/t187ap37_L
- TPEx OpenAPI warrant issue and daily quote endpoints.
- TWSE MIS quote endpoint for listed/OTC live quote attempts.
"""
from __future__ import annotations

import time
from typing import Any

import pandas as pd
import requests

TWSE_MASTER_URL = "https://openapi.twse.com.tw/v1/opendata/t187ap37_L"
TPEX_MASTER_URL = "https://www.tpex.org.tw/openapi/v1/tpex_warrant_issue"
TPEX_DAILY_URL = "https://www.tpex.org.tw/openapi/v1/tpex_warrant_daily_quts"
MIS_URL = "https://mis.twse.com.tw/stock/api/getStockInfo.jsp"

SESSION = requests.Session()
SESSION.headers.update({
    "User-Agent": "Mozilla/5.0 WarrantLab/1.0",
    "Accept": "application/json,text/plain,*/*",
})


def _json_get(url: str, params: dict | None = None, timeout: int = 25):
    response = SESSION.get(url, params=params, timeout=timeout)
    response.raise_for_status()
    try:
        return response.json()
    except ValueError as exc:
        raise RuntimeError(f"資料來源未回傳 JSON：{url}") from exc


def _records(payload: Any) -> list[dict]:
    if isinstance(payload, list):
        return [x for x in payload if isinstance(x, dict)]
    if isinstance(payload, dict):
        for key in ("data", "result", "aaData", "items", "records"):
            value = payload.get(key)
            if isinstance(value, list):
                return [x for x in value if isinstance(x, dict)]
    return []


def fetch_master_raw() -> tuple[pd.DataFrame, dict]:
    """Fetch listed and OTC warrant issue masters."""
    status = {}
    frames = []

    try:
        rows = _records(_json_get(TWSE_MASTER_URL))
        status["TWSE_master"] = {"ok": bool(rows), "rows": len(rows), "url": TWSE_MASTER_URL}
        if rows:
            df = pd.DataFrame(rows)
            df["_market"] = "上市"
            frames.append(df)
    except Exception as exc:
        status["TWSE_master"] = {"ok": False, "error": str(exc)}

    try:
        rows = _records(_json_get(TPEX_MASTER_URL))
        status["TPEX_master"] = {"ok": bool(rows), "rows": len(rows), "url": TPEX_MASTER_URL}
        if rows:
            df = pd.DataFrame(rows)
            df["_market"] = "上櫃"
            frames.append(df)
    except Exception as exc:
        status["TPEX_master"] = {"ok": False, "error": str(exc)}

    if not frames:
        raise RuntimeError(
            "上市與上櫃權證基本資料都無法取得。請稍後重試，或查看「資料來源狀態」。"
        )

    return pd.concat(frames, ignore_index=True, sort=False), status


def _first_price(value):
    if value is None:
        return None
    text = str(value).strip()
    if not text or text in ("-", "--", "0", "0.0", "N/A"):
        return None
    # MIS five-level quote values are underscore-separated.
    text = text.split("_")[0]
    try:
        number = float(text.replace(",", ""))
        return number if number > 0 else None
    except ValueError:
        return None


def fetch_mis_quotes(codes: list[str], market: str, batch_size: int = 30) -> pd.DataFrame:
    """Fetch MIS quotes in batches. market is tse or otc."""
    rows = []
    prefix = "tse" if market == "上市" else "otc"

    for start in range(0, len(codes), batch_size):
        batch = codes[start:start + batch_size]
        ex_ch = "|".join(f"{prefix}_{code}.tw" for code in batch)
        payload = _json_get(
            MIS_URL,
            params={"ex_ch": ex_ch, "json": "1", "delay": "0"},
            timeout=25,
        )
        for item in payload.get("msgArray", []):
            code = str(item.get("c", "")).strip()
            last = _first_price(item.get("z"))
            if last is None:
                last = _first_price(item.get("y"))
            rows.append({
                "code": code,
                "last_price": last,
                "bid": _first_price(item.get("b")),
                "ask": _first_price(item.get("a")),
                "volume": _first_price(item.get("v")),
                "quote_date": item.get("d"),
                "quote_time": item.get("t"),
                "quote_name": item.get("n"),
                "quote_market": market,
                "raw_source": "TWSE_MIS",
            })
        time.sleep(0.15)

    return pd.DataFrame(rows)


def fetch_tpex_daily_raw() -> tuple[pd.DataFrame, dict]:
    """Fetch TPEx daily warrant closing quote table."""
    payload = _json_get(TPEX_DAILY_URL)
    rows = _records(payload)
    return pd.DataFrame(rows), {
        "TPEX_daily": {
            "ok": bool(rows),
            "rows": len(rows),
            "url": TPEX_DAILY_URL,
        }
    }
