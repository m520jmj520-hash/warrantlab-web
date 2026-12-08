# WarrantLab Auto Scanner

自動尋找台灣上市／上櫃權證並建立候選排行榜的 Streamlit 專案。

## 檔案
- `app.py`：網頁介面與掃描流程
- `data_sources.py`：TWSE／TPEx 官方資料來源與 MIS 行情
- `normalizer.py`：來源欄位正規化
- `analyzer.py`：C／B／A 分類與研究分數
- `storage.py`：SQLite 每日快照
- `requirements.txt`：套件

## 部署
1. 將所有檔案放在 GitHub repository 根目錄。
2. Streamlit Community Cloud 建立 App。
3. Repository 選擇自己的 `warrantlab-web`。
4. Branch 選 `main`。
5. Main file path 填 `app.py`。
6. Deploy。

## 目前資料流程
- 上市權證基本資料：TWSE OpenAPI `t187ap37_L`
- 上櫃權證基本資料：TPEx OpenAPI `tpex_warrant_issue`
- 上市／上櫃報價：嘗試 TWSE MIS 批次行情
- 上櫃收盤行情備援：TPEx OpenAPI `tpex_warrant_daily_quts`
- 每次掃描將行情快照寫入 SQLite。

## 重要限制
- 欄位名稱可能因官方來源調整而變動；程式有欄位診斷頁。
- MIS 是非正式公開行情介面，可能限流、改版或無法提供所有權證。
- 每日快照從部署啟用後累積；120 個交易日歷史需要時間建立。
- Streamlit Community Cloud 本機 SQLite 不保證永久保存。正式長期運作應接雲端 PostgreSQL／Supabase。
- 第一版先完成自動搜尋與排序；尚未把所有權證 Greeks、IV 反推及 AI 機率預測接入正式排行榜。
