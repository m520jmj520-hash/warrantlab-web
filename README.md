# WarrantLab Web V1

手機／電腦瀏覽器使用的 Streamlit 權證研究介面。

## 本版功能
- 上傳權證基本資料與歷史行情 CSV
- C / B / A 低價分類與候選排行榜
- 單檔權證歷史價格圖
- 有標的股價與 IV 時才計算 Black-Scholes 理論值與 Greeks
- 3 / 5 / 10 個交易日歷史事件研究
- CSV 匯出與資料品質檢查

## CSV 格式

### warrant_master.csv（必要欄位）
`code,underlying,kind,strike,ratio,expiry`

可選欄位：`iv,underlying_price,market`

### warrant_history.csv（必要欄位）
`code,date,close`

可選欄位：`bid,ask,volume,iv`

`kind` 使用 `call` / `put`，也接受 `認購` / `認售`。
`iv` 可用 0.45 或 45 表示 45%。

## 本機啟動
```bash
pip install -r requirements.txt
streamlit run app.py
```

## 部署到 Streamlit Community Cloud
1. 將 `app.py`、`requirements.txt`、`README.md` 上傳到 GitHub repository。
2. 到 https://share.streamlit.io/ 登入並選擇該 repository。
3. Main file path 選 `app.py`。
4. Deploy，取得固定網址。

## 重要限制
此 V1 是網頁分析介面，不會自動取得全市場權證資料。Streamlit Cloud 的本機檔案系統不是可靠的永久資料庫；重新啟動後，使用者需重新上傳 CSV。下一版再接官方行情來源與雲端資料庫。
