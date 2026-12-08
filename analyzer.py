"""Warrant classification, scoring and historical position analysis."""
from __future__ import annotations

import numpy as np
import pandas as pd


PRIORITY = {"C": 3, "B": 2, "A": 1, "一般": 0}


def classify(price, history_position, price_min=0.10, price_max=0.50, low_threshold=0.20):
    absolute_low = price_min <= float(price) <= price_max
    historical_low = pd.notna(history_position) and history_position <= low_threshold
    if absolute_low and historical_low:
        return "C"
    if absolute_low:
        return "B"
    if historical_low:
        return "A"
    return "一般"


def spread_percent(bid, ask):
    if pd.isna(bid) or pd.isna(ask) or bid <= 0 or ask <= 0 or ask < bid:
        return np.nan
    mid = (bid + ask) / 2
    return (ask - bid) / mid * 100 if mid else np.nan


def analyze_universe(master, quotes, history, settings):
    if master.empty or quotes.empty:
        return pd.DataFrame()

    latest_history = history.groupby("code").size().to_dict() if not history.empty else {}
    history_groups = {str(k): g.sort_values("date") for k, g in history.groupby("code")} if not history.empty else {}
    merged = master.merge(quotes, on="code", how="inner", suffixes=("", "_quote"))
    results = []

    for row in merged.itertuples(index=False):
        code = str(row.code)
        price = getattr(row, "close", np.nan)
        if pd.isna(price) or price <= 0:
            continue

        hist = history_groups.get(code)
        hist_count = len(hist) if hist is not None else 0
        hist_pos = np.nan

        # Use only historical observations strictly before today's quote.
        if hist is not None and len(hist) >= 20:
            prices = pd.to_numeric(hist["close"], errors="coerce").dropna()
            if len(prices) >= 120:
                window = prices.tail(120)
                low, high = window.min(), window.max()
                hist_pos = (float(prices.iloc[-1]) - low) / (high - low) if high > low else 0.0

        category = classify(
            price, hist_pos,
            settings["price_min"], settings["price_max"],
            settings["low_threshold"],
        )

        days_left = (pd.Timestamp(row.expiry).normalize() - pd.Timestamp.today().normalize()).days
        spread = spread_percent(getattr(row, "bid", np.nan), getattr(row, "ask", np.nan))

        # Score is a research heuristic, not a calibrated return probability.
        price_score = 15 if settings["price_min"] <= price <= settings["price_max"] else 0
        history_score = 20 * (1 - hist_pos) if pd.notna(hist_pos) else 0
        expiry_score = 15 if days_left >= 180 else 12 if days_left >= 120 else 8 if days_left >= 90 else 3 if days_left >= 60 else 0
        liquidity_score = max(0, min(15, 15 - spread * 2)) if pd.notna(spread) else 0

        volume = getattr(row, "volume", np.nan)
        volume_score = 5 if pd.notna(volume) and volume > 0 else 0

        score = price_score + history_score + expiry_score + liquidity_score + volume_score
        results.append({
            "code": code,
            "name": getattr(row, "name", ""),
            "market": getattr(row, "market", ""),
            "underlying": getattr(row, "underlying", ""),
            "kind": getattr(row, "kind", ""),
            "strike": getattr(row, "strike", np.nan),
            "ratio": getattr(row, "ratio", np.nan),
            "expiry": getattr(row, "expiry", pd.NaT),
            "days_left": days_left,
            "price": float(price),
            "bid": getattr(row, "bid", np.nan),
            "ask": getattr(row, "ask", np.nan),
            "spread_pct": spread,
            "volume": volume,
            "history_count": hist_count,
            "history_position_pct": hist_pos * 100 if pd.notna(hist_pos) else np.nan,
            "category": category,
            "priority": PRIORITY[category],
            "score": score,
            "history_ready": hist_count >= 120,
        })

    result = pd.DataFrame(results)
    if result.empty:
        return result
    return result.sort_values(
        ["priority", "score", "history_position_pct"],
        ascending=[False, False, True],
        na_position="last",
    ).reset_index(drop=True).assign(rank=lambda x: np.arange(1, len(x) + 1))


def summarize_history(history):
    if history.empty:
        return {"warrants": 0, "rows": 0, "ready_120": 0}
    counts = history.groupby("code").size()
    return {
        "warrants": int(history["code"].nunique()),
        "rows": int(len(history)),
        "ready_120": int((counts >= 120).sum()),
    }
