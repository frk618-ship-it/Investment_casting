# CLAUDE.md

精密鑄造(脫蠟鑄造)產業情報系統:每日新聞、財務儀表板、金屬行情預警、商機雷達與小遊戲,以 GitHub Actions 產生資料並發布成靜態網站。使用者以繁體中文(台灣用語)溝通,回覆與網頁文字都用繁中;程式碼註解與 commit 訊息用英文。模組、設定檔與上線步驟見 `README.md`。

## 開發與測試

```bash
pip install -r requirements-dev.txt
set -o pipefail; python -m pytest -q
```

- 串接 pytest 與 commit 時一定要 `set -o pipefail`。
- `tests/fixtures/lead_radar_engine/` 是商機雷達引擎測試用的凍結設定(靶材業),不是本站設定;本站設定的測試在 `tests/test_lead_radar_casting.py`。
- 改網頁(`*/template.html`、`casting_news_agent/site.py`、`assets/casting/`)後,用 Playwright 在 1200px 與 390px 寬截圖檢查,確認無橫向捲動、無 JS 錯誤。

## Git

- 不要 force push;沒有要求就不開 PR。`casting-news.yml` 執行中不要推 `main`,等它的 `news: 精密鑄造產業新聞 YYYY-MM-DD` 落地。
- GitHub 操作用 `gh api`(REST)。觸發:`gh api -X POST repos/frk618-ship-it/investment_casting/actions/workflows/<file>.yml/dispatches -f ref=main`。
- 不要在 commit、程式碼或文件中寫入金鑰、個資。

## 每日摘要

規則在 `.claude/skills/casting-news-digest/SKILL.md`。只根據標題與片段寫,不補沒有的數字;`market.json` 的數字要在打開的原文裡看到才寫。

## 財務儀表板每月更新

排程任務「精鑄財務儀表板每月更新」每月 16 日台北 09:41 觸發 `fin-report.yml`(月營收 10 日前、季報 5/15、8/14、11/14 前公布)。workflow 的提交不會觸發 `pages.yml`,跑完要另外觸發發布。

## 已知陷阱

- **來源角色**:`watchlist.yaml` 的 role 沿用靶材版代號,意思不同:producer=精鑄廠、distributor=母合金與材料商、equipment=設備與耗材、process=航太與能源客戶、packaging=其他應用客戶。
- **「casting」是常見字**:`research.py` 的 `relevance()` 排除 tape / slip / solution casting 等;改規則後跑 `test_relevance_tiers`。
- **無人機文獻**:`config/watchlist.yaml` 的 `drone_queries` 回溯 5 年(`drone_days`),其他文獻只看 30 天;收錄規則在 `research.py` 的 `_drone_relevance` / `about_drones`(單獨的 turbojet 不算無人機;UAV 也可能是超音波輔助振動)。OpenAlex 每個查詢最多 5 個布林運算子。
- **無人機新聞**:`watchlist.yaml` 的「無人機綜合:…」主題。Google 新聞只給標題,所以鑄件類用 `intitle:` 搭配內文字詞搜尋、本地只檢查無人機;引擎類要求標題同時有無人機與引擎。單一 alias 會原樣當搜尋式(`build_query` 不加括號),不要串多組 OR。
- **鎳價**:行情頁是 `NICK.L`(ETC)代理值;首頁的精煉鎳是 SMM 人民幣/噸,兩者不能直接比較。
- **期貨報價**:Yahoo 的 `ALI=F`、`HRC=F`、`HG=F` 最新價是主力合約、歷史卻是快到期合約,換月時會算出假漲跌(鋁曾顯示 -8.58%,實際 -3.02%)。`casting_news_agent/futures.py` 改讀成交量最大的單一合約(如 `ALIH27`),只用已收盤的日線;每日報告、行情預警與週報都靠它,`reports/market/settlements.json` 逐日記錄收盤價與同一張合約的前一日價,週報用它串接算整週漲跌(缺資料時退回每日報告)。不要改回直接用 `=F` 算漲跌。
- **FinMind** 在雲端常回 402(限流);**MOPS** 金額單位是千元,`mops.py` 已換算。
- **發布網站**:`pages.yml`、`casting-news.yml`、`metal-alert.yml` 都會整站覆蓋,`deploy/intranet/collector/build-site.sh` 也要同步;新增頁面時四處都要加(有測試檢查)。
- **小遊戲**:`assets/casting/game.js` 的模型是程式產生的,沒有外部模型檔;three.js 在 `assets/vendor/`。
- **桌面小工具資料** `reports/widget/latest.json` 的欄位不要改名。
