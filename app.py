import io
import math
import hashlib
from datetime import date

import numpy as np
import pandas as pd
import streamlit as st
import plotly.express as px
from scipy.stats import norm

st.set_page_config(
    page_title="WarrantLab",
    page_icon="📈",
    layout="wide",
    initial_sidebar_state="expanded",
)

st.markdown("""
<style>
.block-container {padding-top: 1.4rem; padding-bottom: 2rem; max-width: 1500px;}
[data-testid="stMetric"] {background: rgba(128,128,128,.08); padding: 14px; border-radius: 12px;}
.small-muted {color: #8b8b8b; font-size: .86rem;}
</style>
""", unsafe_allow_html=True)

st.title("📈 WarrantLab")
st.caption("台股權證量化研究平台｜低價篩選・歷史低位・定價分析・反彈研究")

with st.sidebar:
    st.header("分析設定")
    price_min = st.number_input("權證最低價格（元）", min_value=0.01, max_value=10.0, value=0.10, step=0.01)
    price_max = st.number_input("權證最高價格（元）", min_value=0.01, max_value=100.0, value=0.50, step=0.05)
    low_threshold = st.slider("歷史低位門檻（區間位置）", 0.05, 0.50, 0.20, 0.05)
    risk_free = st.number_input("無風險利率", min_value=0.0, max_value=0.2, value=0.015, step=0.005, format="%.3f")
    buy_fee = st.number_input("買進手續費率", min_value=0.0, max_value=0.02, value=0.001, step=0.0005, format="%.4f")
    sell_fee = st.number_input("賣出手續費率", min_value=0.0, max_value=0.02, value=0.001, step=0.0005, format="%.4f")
    slippage = st.number_input("單邊滑價率", min_value=0.0, max_value=0.05, value=0.0005, step=0.0005, format="%.4f")
    st.divider()
    st.caption("分類優先順序固定：C → B → A")

st.subheader("1. 匯入權證資料")
c1, c2 = st.columns(2)
with c1:
    master_file = st.file_uploader("權證基本資料 CSV（warrant_master.csv）", type=["csv"], key="master")
with c2:
    history_file = st.file_uploader("權證歷史行情 CSV（warrant_history.csv）", type=["csv"], key="history")

with st.expander("CSV 欄位格式說明", expanded=False):
    st.markdown("""
**基本資料 `warrant_master.csv` 必要欄位**

`code, underlying, kind, strike, ratio, expiry`

可選欄位：`iv, underlying_price, market`

**歷史行情 `warrant_history.csv` 必要欄位**

`code, date, close`

可選欄位：`bid, ask, volume, iv`

`kind` 請使用 `call` / `put`（也接受 `認購` / `認售`）；`iv` 可用 0.45 或 45 表示 45%。
""")

def read_csv_upload(upload):
    raw = upload.getvalue()
    digest = hashlib.md5(raw).hexdigest()
    try:
        frame = pd.read_csv(io.BytesIO(raw), dtype={"code": str})
    except UnicodeDecodeError:
        frame = pd.read_csv(io.BytesIO(raw), dtype={"code": str}, encoding="big5")
    return frame, digest

def normalize_iv(x):
    if pd.isna(x):
        return np.nan
    x = float(x)
    return x / 100 if x > 1 else x

def rsi_value(series, period=14):
    s = pd.Series(series, dtype=float)
    delta = s.diff()
    gain = delta.clip(lower=0).ewm(alpha=1/period, adjust=False).mean()
    loss = -delta.clip(upper=0).ewm(alpha=1/period, adjust=False).mean()
    rs = gain / loss.replace(0, np.nan)
    val = 100 - 100/(1+rs)
    return float(val.iloc[-1]) if len(val) and pd.notna(val.iloc[-1]) else np.nan

def bs_values(S, K, T, r, sigma, kind, ratio):
    if any(pd.isna(x) for x in [S, K, T, sigma, ratio]) or min(S, K, T, sigma, ratio) <= 0:
        return [np.nan] * 5
    d1 = (np.log(S/K) + (r + sigma*sigma/2)*T) / (sigma*np.sqrt(T))
    d2 = d1 - sigma*np.sqrt(T)
    k = str(kind).lower()
    if k in ("call", "c", "認購"):
        p = S*norm.cdf(d1) - K*np.exp(-r*T)*norm.cdf(d2)
        delta = norm.cdf(d1)
        theta = -S*norm.pdf(d1)*sigma/(2*np.sqrt(T)) - r*K*np.exp(-r*T)*norm.cdf(d2)
    elif k in ("put", "p", "認售"):
        p = K*np.exp(-r*T)*norm.cdf(-d2) - S*norm.cdf(-d1)
        delta = norm.cdf(d1)-1
        theta = -S*norm.pdf(d1)*sigma/(2*np.sqrt(T)) + r*K*np.exp(-r*T)*norm.cdf(-d2)
    else:
        return [np.nan] * 5
    gamma = norm.pdf(d1)/(S*sigma*np.sqrt(T))
    vega = S*norm.pdf(d1)*np.sqrt(T)/100
    return [p*ratio, delta*ratio, gamma*ratio, theta*ratio/365, vega*ratio]

def spread_pct(bid, ask):
    if pd.isna(bid) or pd.isna(ask) or bid <= 0 or ask <= 0 or ask < bid:
        return np.nan
    mid = (bid+ask)/2
    return (ask-bid)/mid*100 if mid else np.nan

def prepare_data(master, history):
    m = master.copy()
    h = history.copy()
    required_m = ["code", "underlying", "kind", "strike", "ratio", "expiry"]
    required_h = ["code", "date", "close"]
    missing_m = [x for x in required_m if x not in m.columns]
    missing_h = [x for x in required_h if x not in h.columns]
    if missing_m or missing_h:
        raise ValueError(f"欄位缺少：基本資料 {missing_m}；歷史行情 {missing_h}")
    for col in ["iv", "underlying_price", "market"]:
        if col not in m.columns:
            m[col] = np.nan
    for col in ["bid", "ask", "volume", "iv"]:
        if col not in h.columns:
            h[col] = np.nan
    m["code"] = m["code"].astype(str).str.strip()
    h["code"] = h["code"].astype(str).str.strip()
    m["underlying"] = m["underlying"].astype(str).str.strip()
    m["kind"] = m["kind"].astype(str).str.lower().str.strip()
    m["expiry"] = pd.to_datetime(m["expiry"], errors="coerce")
    h["date"] = pd.to_datetime(h["date"], errors="coerce")
    for col in ["strike", "ratio", "iv", "underlying_price"]:
        m[col] = pd.to_numeric(m[col], errors="coerce")
    for col in ["close", "bid", "ask", "volume", "iv"]:
        h[col] = pd.to_numeric(h[col], errors="coerce")
    m = m.dropna(subset=["code", "strike", "ratio", "expiry"])
    h = h.dropna(subset=["code", "date", "close"])
    h = h[h["close"] > 0].copy()
    h = h.sort_values(["code", "date"]).drop_duplicates(["code", "date"], keep="last")
    m = m.drop_duplicates("code", keep="last")
    h = h[h["code"].isin(m["code"])]
    return m, h

def build_ranking(master, history, params):
    out = []
    today = pd.Timestamp.today().normalize()
    for row in master.itertuples(index=False):
        code = str(row.code)
        g = history[history["code"] == code].sort_values("date")
        if len(g) < 20:
            continue
        last = g.iloc[-1]
        price = float(last["close"])
        prices = g["close"].astype(float)
        p5 = prices.iloc[-6] if len(prices) >= 6 else np.nan
        p20 = prices.iloc[-21] if len(prices) >= 21 else np.nan
        drop5 = (price/p5-1)*100 if pd.notna(p5) and p5 else np.nan
        drop20 = (price/p20-1)*100 if pd.notna(p20) and p20 else np.nan
        hist_pos = np.nan
        if len(prices) >= 120:
            win = prices.tail(120)
            lo, hi = win.min(), win.max()
            hist_pos = (price-lo)/(hi-lo) if hi > lo else 0.0
        absolute_low = params["price_min"] <= price <= params["price_max"]
        historical_low = pd.notna(hist_pos) and hist_pos <= params["low_threshold"]
        category = "C" if absolute_low and historical_low else "B" if absolute_low else "A" if historical_low else "一般"
        days_left = (pd.Timestamp(row.expiry).normalize()-today).days
        iv = normalize_iv(last["iv"] if pd.notna(last["iv"]) else row.iv)
        S = getattr(row, "underlying_price", np.nan)
        theoretical = delta = gamma = theta = vega = discount = np.nan
        if pd.notna(S) and pd.notna(iv) and 0 < iv <= 3 and days_left > 0:
            theoretical, delta, gamma, theta, vega = bs_values(
                float(S), float(row.strike), days_left/365, params["risk_free"],
                iv, row.kind, float(row.ratio)
            )
            if pd.notna(theoretical) and theoretical > 0:
                discount = (theoretical-price)/theoretical*100
        spr = spread_pct(last["bid"], last["ask"])
        # 不以缺失值假裝有流動性或估值優勢
        oversold_score = min(15, max(0, -drop20*0.5)) if pd.notna(drop20) else 0
        history_score = 20*(1-hist_pos) if pd.notna(hist_pos) else 0
        expiry_score = 15 if days_left >= 180 else 12 if days_left >= 120 else 9 if days_left >= 90 else 5 if days_left >= 60 else 0
        liquidity_score = max(0, min(15, 15-spr*2)) if pd.notna(spr) else 0
        valuation_score = max(0, min(10, discount*0.2)) if pd.notna(discount) else 0
        iv_score = 0
        iv_values = g["iv"].dropna().map(normalize_iv)
        if len(iv_values) >= 20 and pd.notna(iv):
            iv_pct = float((iv_values <= iv).mean()*100)
            iv_score = 5*(1-iv_pct/100)
        else:
            iv_pct = np.nan
        # 標的股票動能未接入前不虛構分數
        stock_score = 0
        score = oversold_score + history_score + expiry_score + liquidity_score + valuation_score + iv_score + stock_score
        priority = {"C": 3, "B": 2, "A": 1, "一般": 0}[category]
        out.append({
            "code": code, "underlying": row.underlying, "kind": row.kind,
            "category": category, "priority": priority, "price": price,
            "drop5_pct": drop5, "drop20_pct": drop20,
            "history_position_pct": hist_pos*100 if pd.notna(hist_pos) else np.nan,
            "history_observations": len(g), "days_left": days_left,
            "iv_pct": iv*100 if pd.notna(iv) else np.nan,
            "spread_pct": spr, "theoretical_price": theoretical,
            "discount_pct": discount, "delta": delta, "gamma": gamma,
            "theta_daily": theta, "vega_per_iv_point": vega,
            "score": score, "last_date": last["date"]
        })
    result = pd.DataFrame(out)
    if result.empty:
        return result
    result = result.sort_values(["priority", "score"], ascending=[False, False]).reset_index(drop=True)
    result.insert(0, "rank", np.arange(1, len(result)+1))
    return result

def event_study(history, low_min, low_max, low_threshold, cooldown=10):
    rows = []
    for code, g in history.groupby("code"):
        g = g.sort_values("date").reset_index(drop=True)
        p = g["close"].astype(float).values
        if len(p) < 126:
            continue
        last_signal = -999
        for i in range(120, len(g)-10):
            past = p[i-120:i]
            lo, hi = past.min(), past.max()
            if hi <= lo:
                continue
            pos = (p[i]-lo)/(hi-lo)
            abs_low = low_min <= p[i] <= low_max
            hist_low = pos <= low_threshold
            cat = "C" if abs_low and hist_low else "B" if abs_low else "A" if hist_low else None
            if cat is None or i-last_signal <= cooldown:
                continue
            last_signal = i
            rec = {"code": str(code), "date": g.loc[i, "date"], "category": cat, "entry_close": p[i]}
            for horizon in (3, 5, 10):
                j = i+horizon
                if j >= len(g):
                    rec[f"gross_{horizon}d_pct"] = np.nan
                else:
                    rec[f"gross_{horizon}d_pct"] = (p[j]/p[i]-1)*100
            rows.append(rec)
    return pd.DataFrame(rows)

def net_returns(events, history, buy_fee, sell_fee, slippage):
    if events.empty:
        return events
    h = history.copy()
    h["code"] = h["code"].astype(str)
    result = events.copy()
    for horizon in (3, 5, 10):
        vals = []
        for r in result.itertuples(index=False):
            g = h[(h["code"] == str(r.code)) & (h["date"] >= r.date)].sort_values("date")
            if len(g) <= horizon:
                vals.append(np.nan)
                continue
            entry = g.iloc[0]
            exitrow = g.iloc[horizon]
            buy = float(entry["ask"]) if pd.notna(entry["ask"]) and entry["ask"] >= entry["close"] else float(entry["close"])*(1+0.0075)
            sell = float(exitrow["bid"]) if pd.notna(exitrow["bid"]) and 0 < exitrow["bid"] <= exitrow["close"] else float(exitrow["close"])*(1-0.0075)
            buy *= (1+slippage)
            sell *= (1-slippage)
            vals.append(((sell*(1-sell_fee))/(buy*(1+buy_fee))-1)*100)
        result[f"net_{horizon}d_pct"] = vals
    return result

if master_file and history_file:
    try:
        master_df, history_df = prepare_data(*[read_csv_upload(master_file)[0], read_csv_upload(history_file)[0]])
        st.session_state["master_df"] = master_df
        st.session_state["history_df"] = history_df
        st.session_state["data_fingerprint"] = read_csv_upload(master_file)[1] + read_csv_upload(history_file)[1]
        st.success(f"資料載入完成：{len(master_df):,} 檔權證基本資料，{len(history_df):,} 筆歷史行情。")
    except Exception as e:
        st.error(f"資料讀取失敗：{e}")

if "master_df" not in st.session_state or "history_df" not in st.session_state:
    st.info("請先上傳兩份 CSV。尚未匯入資料前，排行榜與回測不會啟動。")
    st.stop()

master_df = st.session_state["master_df"]
history_df = st.session_state["history_df"]

st.subheader("2. 執行分析")
params = {
    "price_min": price_min,
    "price_max": price_max,
    "low_threshold": low_threshold,
    "risk_free": risk_free,
}
if price_min > price_max:
    st.error("最低價格不能高於最高價格。")
    st.stop()

run_col1, run_col2 = st.columns([1, 3])
with run_col1:
    run_analysis = st.button("🚀 開始分析", type="primary", use_container_width=True)
with run_col2:
    st.caption("分析使用已上傳的資料，不會對每檔標的逐一呼叫外部行情 API，避免長時間等待。")

if run_analysis:
    with st.spinner("正在計算低價分類、歷史位置與 Greeks…"):
        ranking = build_ranking(master_df, history_df, params)
    st.session_state["ranking"] = ranking
    st.session_state["analysis_params"] = params
    st.success(f"分析完成：共產生 {len(ranking):,} 檔候選結果。")

if "ranking" not in st.session_state:
    st.warning("尚未執行分析。")
    st.stop()

ranking = st.session_state["ranking"]
if ranking.empty:
    st.error("沒有符合基本分析條件的權證，請檢查資料內容。")
    st.stop()

st.subheader("3. 全市場候選總覽")
m1, m2, m3, m4 = st.columns(4)
m1.metric("分析權證數", f"{len(ranking):,}")
m2.metric("C 類雙重低價", f"{(ranking.category == 'C').sum():,}")
m3.metric("B 類絕對低價", f"{(ranking.category == 'B').sum():,}")
m4.metric("A 類歷史低位", f"{(ranking.category == 'A').sum():,}")

tabs = st.tabs(["候選排行榜", "單檔深入分析", "歷史反彈研究", "資料品質"])

with tabs[0]:
    f1, f2 = st.columns([1, 2])
    with f1:
        categories = st.multiselect("分類篩選", ["C", "B", "A", "一般"], default=["C", "B", "A"])
    with f2:
        search_code = st.text_input("搜尋權證代碼／標的代碼", "")
    view = ranking[ranking["category"].isin(categories)].copy()
    if search_code:
        view = view[
            view["code"].str.contains(search_code, case=False, na=False)
            | view["underlying"].astype(str).str.contains(search_code, case=False, na=False)
        ]
    st.dataframe(view, use_container_width=True, hide_index=True)
    st.download_button(
        "下載排行榜 CSV",
        data=view.to_csv(index=False, encoding="utf-8-sig").encode("utf-8-sig"),
        file_name="WarrantLab_ranking.csv",
        mime="text/csv"
    )
    chart_data = view[view["category"].isin(["C", "B", "A"])].head(30)
    if not chart_data.empty:
        fig = px.bar(chart_data, x="score", y="code", color="category", orientation="h",
                     title="候選權證研究分數（前 30 名）")
        fig.update_layout(yaxis={"categoryorder": "total ascending"})
        st.plotly_chart(fig, use_container_width=True)

with tabs[1]:
    selected_code = st.selectbox("選擇權證", ranking["code"].astype(str).tolist())
    selected = ranking[ranking["code"].astype(str) == selected_code].iloc[0]
    a, b, c, d = st.columns(4)
    a.metric("分類", selected["category"])
    b.metric("最新收盤價", f'{selected["price"]:.3f} 元')
    c.metric("研究分數", f'{selected["score"]:.1f}')
    d.metric("剩餘天數", f'{int(selected["days_left"])} 天' if pd.notna(selected["days_left"]) else "未知")
    st.write("**分析指標**")
    st.dataframe(pd.DataFrame({
        "指標": ["歷史120日區間位置", "近5日變化", "近20日變化", "IV", "買賣價差", "理論價格", "理論折溢價", "Delta", "Gamma", "每日Theta", "Vega（IV變動1個百分點）"],
        "數值": [
            selected["history_position_pct"], selected["drop5_pct"], selected["drop20_pct"],
            selected["iv_pct"], selected["spread_pct"], selected["theoretical_price"],
            selected["discount_pct"], selected["delta"], selected["gamma"],
            selected["theta_daily"], selected["vega_per_iv_point"]
        ]
    }), use_container_width=True, hide_index=True)
    hist = history_df[history_df["code"].astype(str) == selected_code].sort_values("date")
    if not hist.empty:
        fig = px.line(hist, x="date", y="close", title=f"{selected_code} 歷史權證價格")
        st.plotly_chart(fig, use_container_width=True)
    st.caption("若基本資料沒有 underlying_price，系統不會假裝算出理論價格或 Greeks。")

with tabs[2]:
    st.markdown("事件研究會以當時以前的 120 筆歷史價格判斷低位，觀察之後 3／5／10 個交易日的報酬。")
    if st.button("執行歷史事件研究"):
        with st.spinner("正在逐檔建立歷史事件…"):
            ev = event_study(history_df, price_min, price_max, low_threshold)
            ev = net_returns(ev, history_df, buy_fee, sell_fee, slippage)
        st.session_state["events"] = ev
    if "events" in st.session_state:
        ev = st.session_state["events"]
        if ev.empty:
            st.info("目前沒有足夠的歷史事件樣本。")
        else:
            st.dataframe(ev, use_container_width=True, hide_index=True)
            summary = []
            for cat in ["C", "B", "A"]:
                sub = ev[ev["category"] == cat]
                for h in (3, 5, 10):
                    col = f"net_{h}d_pct"
                    vals = sub[col].dropna()
                    if len(vals):
                        summary.append({
                            "分類": cat, "持有交易日": h, "樣本數": len(vals),
                            "平均淨報酬%": vals.mean(),
                            "中位數淨報酬%": vals.median(),
                            "勝率%": (vals > 0).mean()*100,
                            "虧損10%以上比例%": (vals <= -10).mean()*100
                        })
            summary_df = pd.DataFrame(summary)
            st.markdown("**C／B／A 歷史表現比較**")
            st.dataframe(summary_df.round(3), use_container_width=True, hide_index=True)
            st.download_button(
                "下載事件研究 CSV",
                data=ev.to_csv(index=False, encoding="utf-8-sig").encode("utf-8-sig"),
                file_name="WarrantLab_event_study.csv",
                mime="text/csv"
            )

with tabs[3]:
    st.markdown("**資料品質檢查**")
    quality = pd.DataFrame([
        {"檢查項目": "基本資料筆數", "結果": len(master_df)},
        {"檢查項目": "歷史行情筆數", "結果": len(history_df)},
        {"檢查項目": "涵蓋權證數", "結果": history_df["code"].nunique()},
        {"檢查項目": "有至少120筆歷史行情的權證", "結果": int((history_df.groupby("code").size() >= 120).sum())},
        {"檢查項目": "缺少 IV 的行情筆數", "結果": int(history_df["iv"].isna().sum())},
        {"檢查項目": "缺少買賣報價的行情筆數", "結果": int((history_df["bid"].isna() | history_df["ask"].isna()).sum())},
        {"檢查項目": "缺少標的股價的權證基本資料", "結果": int(master_df["underlying_price"].isna().sum())},
    ])
    st.dataframe(quality, use_container_width=True, hide_index=True)
    st.warning("此版本不會自動抓取全市場權證清單或即時行情；它先把網頁分析流程、快取於當次工作階段的結果、排行榜及事件研究做好。資料來源與雲端持久化將在下一階段接上。")

st.divider()
st.caption("WarrantLab V1 Web｜研究工具，不構成投資建議。權證具槓桿與流動性風險，模型結果不保證未來績效。")
