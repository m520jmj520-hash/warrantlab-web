"""WarrantLab Auto Scanner - Streamlit entry point."""
from __future__ import annotations

from datetime import datetime
import pandas as pd
import streamlit as st

from data_sources import (
    fetch_master_raw,
    fetch_mis_quotes,
    fetch_tpex_daily_raw,
)
from normalizer import normalize_master, normalize_daily
from storage import save_quotes, load_history, log_scan, load_scan_log
from analyzer import analyze_universe, summarize_history

st.set_page_config(
    page_title="WarrantLab Auto Scanner",
    page_icon="📈",
    layout="wide",
)

st.markdown("""
<style>
.block-container {padding-top: 1.2rem; max-width: 1500px;}
[data-testid="stMetric"] {background: rgba(128,128,128,.08); padding: 13px; border-radius: 12px;}
</style>
""", unsafe_allow_html=True)

st.title("📈 WarrantLab Auto Scanner")
st.caption("自動尋找台灣上市／上櫃權證，分類、分析並排序候選標的")

with st.sidebar:
    st.header("掃描條件")
    price_min = st.number_input("最低權證價格", 0.01, 20.0, 0.10, 0.01)
    price_max = st.number_input("最高權證價格", 0.01, 100.0, 0.50, 0.05)
    low_threshold = st.slider("歷史低位門檻", 0.05, 0.50, 0.20, 0.05)
    markets = st.multiselect("市場", ["上市", "上櫃"], default=["上市", "上櫃"])
    st.caption("排序固定為 C → B → A → 一般")

settings = {
    "price_min": price_min,
    "price_max": price_max,
    "low_threshold": low_threshold,
}

if price_min > price_max:
    st.error("最低價格不能高於最高價格。")
    st.stop()

@st.cache_data(ttl=900, show_spinner=False)
def cached_master():
    return fetch_master_raw()

@st.cache_data(ttl=300, show_spinner=False)
def cached_tpex_daily():
    return fetch_tpex_daily_raw()

def run_scan():
    raw_master, source_status = cached_master()
    normalized_frames = []
    schema_reports = []

    if "上市" in markets and "_market" in raw_master.columns:
        listed_raw = raw_master[raw_master["_market"] == "上市"].copy()
        listed, report = normalize_master(listed_raw, "上市")
        schema_reports.append(("上市基本資料", report))
        if not listed.empty:
            normalized_frames.append(listed)

    if "上櫃" in markets:
        # Re-fetch OTC master separately because combined adapter annotates source market.
        otc_raw = raw_master[raw_master["_market"] == "上櫃"].copy() if "_market" in raw_master.columns else pd.DataFrame()
        otc, report = normalize_master(otc_raw, "上櫃")
        schema_reports.append(("上櫃基本資料", report))
        if not otc.empty:
            normalized_frames.append(otc)

    if not normalized_frames:
        raise RuntimeError("基本資料已取得，但欄位對應失敗。請查看資料來源狀態中的欄位診斷。")

    master = pd.concat(normalized_frames, ignore_index=True).drop_duplicates("code", keep="last")
    quotes_frames = []
    quote_status = {}

    for market, group in master.groupby("market"):
        try:
            q = fetch_mis_quotes(
                group["code"].astype(str).tolist(),
                market,
            )
            if not q.empty:
                quotes_frames.append(q)
            quote_status[f"{market}_MIS"] = {"ok": not q.empty, "rows": len(q)}
        except Exception as exc:
            quote_status[f"{market}_MIS"] = {"ok": False, "error": str(exc)}

    # TPEx daily quote endpoint is a fallback for OTC close prices.
    try:
        tpex_raw, tpex_status = cached_tpex_daily()
        tpex_quotes, tpex_report = normalize_daily(tpex_raw)
        if not tpex_quotes.empty:
            tpex_quotes["market"] = "上櫃"
            quotes_frames.append(tpex_quotes)
        quote_status.update(tpex_status)
        quote_status["TPEX_daily_schema"] = tpex_report
    except Exception as exc:
        quote_status["TPEX_daily"] = {"ok": False, "error": str(exc)}

    if not quotes_frames:
        raise RuntimeError("權證清單已取得，但目前沒有可用行情。請檢查資料來源狀態。")

    quotes = pd.concat(quotes_frames, ignore_index=True, sort=False)
    quotes["code"] = quotes["code"].astype(str)
    quotes = quotes.drop_duplicates("code", keep="last")
    quotes = quotes.merge(
        master[["code", "market"]],
        on="code",
        how="left",
        suffixes=("", "_master"),
    )
    if "market_master" in quotes:
        quotes["market"] = quotes["market"].fillna(quotes["market_master"])
        quotes = quotes.drop(columns=["market_master"])

    # MIS field names are already normalized by data_sources.
    if "last_price" in quotes:
        quotes["close"] = quotes["last_price"].combine_first(quotes.get("close", pd.Series(index=quotes.index, dtype=float)))
    if "last_price" not in quotes and "close" not in quotes:
        raise RuntimeError("行情回傳中沒有辨識到成交價／收盤價欄位。")

    quotes["date"] = pd.Timestamp.today().strftime("%Y-%m-%d")
    if "iv" not in quotes:
        quotes["iv"] = float("nan")

    saved = save_quotes(
        quotes.rename(columns={"close": "close"}),
        pd.Timestamp.today().strftime("%Y-%m-%d"),
    )
    history = load_history()
    ranking = analyze_universe(master, quotes, history, settings)
    log_scan(len(master), len(quotes), f"saved={saved}")
    return master, quotes, history, ranking, source_status, quote_status, schema_reports


top1, top2 = st.columns([1, 3])
with top1:
    scan_clicked = st.button("🔎 開始全市場掃描", type="primary", use_container_width=True)
with top2:
    st.caption("每次掃描會更新目前行情並保存每日快照；首次使用時，歷史低位需要逐日累積資料。")

if scan_clicked:
    try:
        with st.spinner("正在取得上市／上櫃權證清單與行情…"):
            result = run_scan()
        (
            st.session_state["master"], st.session_state["quotes"],
            st.session_state["history"], st.session_state["ranking"],
            st.session_state["source_status"], st.session_state["quote_status"],
            st.session_state["schema_reports"],
        ) = result
        st.success("掃描完成。")
    except Exception as exc:
        st.error(f"掃描失敗：{exc}")
        st.info("可以到「資料來源診斷」查看官方來源回傳狀況。")

if "ranking" not in st.session_state:
    st.info("按「開始全市場掃描」即可自動尋找權證，不需要上傳 CSV。")
    st.stop()

ranking = st.session_state["ranking"]
history = st.session_state["history"]
summary = summarize_history(history)

st.subheader("全市場掃描結果")
a, b, c, d, e = st.columns(5)
a.metric("候選權證", f"{len(ranking):,}")
b.metric("C 類", f"{(ranking.category == 'C').sum():,}")
c.metric("B 類", f"{(ranking.category == 'B').sum():,}")
d.metric("A 類", f"{(ranking.category == 'A').sum():,}")
e.metric("已累積120筆歷史", f"{summary['ready_120']:,}")

tabs = st.tabs(["自動排序", "單檔分析", "歷史資料", "資料來源診斷"])

with tabs[0]:
    filters = st.multiselect("顯示分類", ["C", "B", "A", "一般"], default=["C", "B", "A"])
    view = ranking[ranking["category"].isin(filters)].copy()
    st.dataframe(view, use_container_width=True, hide_index=True)
    st.download_button(
        "下載目前排行榜",
        view.to_csv(index=False, encoding="utf-8-sig").encode("utf-8-sig"),
        "warrantlab_ranking.csv",
        "text/csv",
    )

with tabs[1]:
    codes = ranking["code"].astype(str).tolist()
    selected_code = st.selectbox("選擇權證代碼", codes)
    selected = ranking[ranking["code"].astype(str) == selected_code].iloc[0]
    x1, x2, x3, x4 = st.columns(4)
    x1.metric("分類", selected["category"])
    x2.metric("價格", f'{selected["price"]:.3f} 元')
    x3.metric("研究分數", f'{selected["score"]:.1f}')
    x4.metric("剩餘天數", f'{selected["days_left"]} 天')
    st.dataframe(pd.DataFrame([selected]), use_container_width=True, hide_index=True)
    one = history[history["code"].astype(str) == selected_code].sort_values("date")
    if not one.empty:
        st.line_chart(one.set_index("date")["close"])

with tabs[2]:
    st.write(f"歷史快照共 {summary['rows']:,} 筆，涵蓋 {summary['warrants']:,} 檔權證。")
    st.write(f"已累積至少 120 筆資料的權證：{summary['ready_120']:,} 檔。")
    st.caption("本程式從部署後開始逐日累積，不會憑空補出過去 120 個交易日的權證價格。")
    st.dataframe(load_scan_log(), use_container_width=True, hide_index=True)

with tabs[3]:
    st.markdown("**基本資料來源狀態**")
    st.json(st.session_state.get("source_status", {}))
    st.markdown("**行情來源狀態**")
    st.json(st.session_state.get("quote_status", {}))
    st.markdown("**欄位對應診斷**")
    st.json(st.session_state.get("schema_reports", []))
    st.warning(
        "官方 OpenAPI 欄位若改名或回傳結構不同，系統會顯示診斷而不是默默產生錯誤排行榜。"
    )

st.divider()
st.caption(
    "WarrantLab Auto Scanner｜研究用途，不構成投資建議。權證具有槓桿、流動性及到期風險。"
)
