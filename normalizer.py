"""Normalize source-specific TWSE/TPEx field names to WarrantLab schema."""
from __future__ import annotations

import re
import pandas as pd


ALIASES = {
    "code": [
        "證券代號", "權證代號", "代號", "證券代碼", "權證代碼",
        "Code", "code", "SecuritiesCode", "WarrantCode", "代碼",
    ],
    "name": [
        "證券名稱", "權證名稱", "名稱", "證券簡稱", "權證簡稱",
        "Name", "name", "WarrantName",
    ],
    "underlying": [
        "標的證券代號", "標的證券", "標的代號", "標的股票代號",
        "連結標的", "標的", "Underlying", "underlying", "標的證券代碼",
    ],
    "kind": [
        "認購售別", "認購(售)別", "權證類型", "認購售", "權證種類",
        "CallPut", "Type", "kind", "認購/認售",
    ],
    "strike": [
        "履約價格", "履約價", "行使價格", "StrikePrice", "strike",
        "履約價格(元)",
    ],
    "ratio": [
        "行使比例", "履約比例", "行使比例(%)", "行使比例(單位)",
        "最新標的履約配發數量", "比例", "Ratio", "ratio",
    ],
    "expiry": [
        "到期日", "最後交易日", "最後交易日期", "到期日期",
        "ExpirationDate", "expiry", "MaturityDate",
    ],
    "iv": [
        "隱含波動率", "隱含波動率(%)", "IV", "iv",
        "ImpliedVolatility",
    ],
    "close": [
        "收盤價", "成交價", "最後成交價", "權證收盤價",
        "Close", "close", "成交價格",
    ],
    "bid": ["買進價", "買價", "最佳買價", "委買價", "Bid", "bid"],
    "ask": ["賣出價", "賣價", "最佳賣價", "委賣價", "Ask", "ask"],
    "volume": ["成交量", "成交股數", "成交張數", "Volume", "volume"],
}


def _clean_key(value):
    return re.sub(r"[\s_\-（）()％%]", "", str(value)).lower()


def _find_column(columns, aliases):
    normalized = {_clean_key(c): c for c in columns}
    for alias in aliases:
        key = _clean_key(alias)
        if key in normalized:
            return normalized[key]
    # Conservative partial matching for localized field variants.
    for alias in aliases:
        key = _clean_key(alias)
        if len(key) >= 3:
            for normalized_key, original in normalized.items():
                if key in normalized_key or normalized_key in key:
                    return original
    return None


def map_columns(frame: pd.DataFrame, required: list[str]) -> tuple[pd.DataFrame, dict]:
    mapping = {}
    for canonical, aliases in ALIASES.items():
        found = _find_column(frame.columns, aliases)
        if found is not None:
            mapping[canonical] = found

    result = pd.DataFrame(index=frame.index)
    for canonical, source in mapping.items():
        result[canonical] = frame[source]

    result["_source_columns"] = ", ".join(map(str, frame.columns))
    missing = [col for col in required if col not in result.columns]
    return result, {
        "mapping": mapping,
        "missing_required": missing,
        "source_columns": list(map(str, frame.columns)),
    }


def _number(series):
    return pd.to_numeric(
        series.astype(str).str.replace(",", "", regex=False).str.replace("%", "", regex=False),
        errors="coerce",
    )


def normalize_master(raw: pd.DataFrame, market: str | None = None):
    data, report = map_columns(raw, ["code", "underlying", "kind", "strike", "ratio", "expiry"])
    if data.empty or report["missing_required"]:
        return pd.DataFrame(), report

    data["code"] = data["code"].astype(str).str.extract(r"(\d{5,6})", expand=False)
    data["underlying"] = data["underlying"].astype(str).str.extract(r"(\d{4,6})", expand=False)
    data["strike"] = _number(data["strike"])
    data["ratio"] = _number(data["ratio"])
    data["expiry"] = pd.to_datetime(data["expiry"], errors="coerce")
    if "iv" in data:
        data["iv"] = _number(data["iv"])
        data.loc[data["iv"] > 3, "iv"] = data.loc[data["iv"] > 3, "iv"] / 100
    else:
        data["iv"] = float("nan")

    kind = data["kind"].astype(str).str.lower()
    data["kind"] = kind.map(
        lambda x: "call" if ("購" in x or "call" in x or x.strip() == "c")
        else "put" if ("售" in x or "put" in x or x.strip() == "p")
        else None
    )
    if market:
        data["market"] = market
    elif "_market" in raw:
        data["market"] = raw["_market"].values
    else:
        data["market"] = "未知"

    if "name" not in data:
        data["name"] = ""
    data = data.dropna(subset=["code", "underlying", "strike", "ratio", "expiry", "kind"])
    data = data[(data["strike"] > 0) & (data["ratio"] > 0)]
    data = data.drop_duplicates("code", keep="last").reset_index(drop=True)
    return data, report


def normalize_daily(raw: pd.DataFrame):
    data, report = map_columns(raw, ["code", "close"])
    if data.empty or report["missing_required"]:
        return pd.DataFrame(), report
    data["code"] = data["code"].astype(str).str.extract(r"(\d{5,6})", expand=False)
    data["close"] = _number(data["close"])
    for col in ("bid", "ask", "volume", "iv"):
        if col in data:
            data[col] = _number(data[col])
    if "iv" not in data:
        data["iv"] = float("nan")
    if "bid" not in data:
        data["bid"] = float("nan")
    if "ask" not in data:
        data["ask"] = float("nan")
    if "volume" not in data:
        data["volume"] = float("nan")
    data = data.dropna(subset=["code", "close"])
    data = data[data["close"] > 0].drop_duplicates("code", keep="last")
    return data, report
