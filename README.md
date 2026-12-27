# 精密鑄造產業情報系統

每日彙整全球精密鑄造(脫蠟鑄造)產業新聞,並附財務儀表板、原料金屬行情預警、商機雷達、政府標案與知識小遊戲。
架構比照「靶材產業情報系統」,全部以 GitHub Actions 產生資料、發布成靜態網站(秘密路徑 + 密碼保護)。

## 網站頁面

| 頁面 | 內容 | 程式 |
|---|---|---|
| `/news/` | 每日重點、原料/擴產/客戶投資、全部新聞、技術文獻、公司頁、搜尋、商情預測、週報 | `casting_news_agent/` |
| `/news/quiz.html` | 精鑄產業島(問答)與澆鑄工坊(2D / 3D 接料遊戲) | `casting_news_agent/quiz.py`、`assets/casting/` |
| `/financials/` | 台、日、美、中、港、韓精鑄與合金廠的獲利、成長、財務結構、評價比較 | `fin_analyzer/` |
| `/metals/` | 鎳(ETC)、鋁、銅、熱軋鋼的技術指標預警與一週價格區間 | `metal_alert/` |
| `/leads/` | 商機雷達:七個台灣客群的需求熱點與開發名單 | `lead_radar/` |
| `/tenders/` | 精密鑄造、熱段零件、高溫合金、鈦合金、泵閥的政府標案 | `tender_watch/` |

## 快速開始

```bash
pip install -r requirements-dev.txt
python -m pytest -q                                   # 測試

python -m casting_news_agent -v run                   # 蒐集新聞與文獻 → reports/YYYY-MM-DD.json|md
python -m casting_news_agent pending reports/<日期>.json -o pending.json   # 列出待寫摘要
python -m casting_news_agent apply-digest digest.json reports/<日期>.json  # 併入摘要
python -m casting_news_agent site -i reports -o site/news --root-redirect site

python -m fin_analyzer fetch && python -m fin_analyzer dashboard
python -m metal_alert site --fetch -o site/metals
python -m lead_radar run && python -m lead_radar site -o site/leads
python -m tender_watch fetch && python -m tender_watch site -o site/tenders
```

建好 `site/` 後可用 `python -m http.server -d site` 在本機看。

## 設定檔(`config/`)

| 檔案 | 內容 |
|---|---|
| `watchlist.yaml` | 追蹤的公司與主題、相關字詞、新聞分類、文獻來源與主題、原料報價代號 |
| `casting_makers.yaml` | 財務比較的公司;`focus` 是預設強調的公司(目前是 Howmet) |
| `metal_alert.yaml` | 金屬行情代號、指標門檻、預測天數 |
| `lead_radar.yaml` | 精鑄件產品線、應用產業、客群、目標客戶與產品適配度 |
| `tenders.yaml` | 標案關鍵字 |
| `forecasts.yaml` | 商情預測頁的市場研究摘要(要附出處) |
| `quiz.yaml`、`updates.yaml` | 小遊戲固定題庫、首頁新功能提示 |

首頁「原料、產能與客戶投資」的資料在 `reports/market/market.json`,每個數字都要有日期與來源連結。

## Claude 摘要

沒有 API 金鑰也能運作:網站會先用規則整理,再由 Claude 依 `.claude/skills/casting-news-digest/SKILL.md` 補寫摘要。
設定 `ANTHROPIC_API_KEY` 後,workflow 會自動寫摘要。

## 上線步驟

排程與手動觸發的 workflow **只會讀預設分支(`main`)上的檔案**,所以要先把程式併入 `main`。

1. Settings → Pages → Source 選 **GitHub Actions**。私人 repo 使用 Pages 需要付費方案;否則改成公開 repo,或用內網版(`deploy/intranet/`)。
2. Settings → Secrets and variables → Actions 新增:

| Secret | 用途 | 必要性 |
|---|---|---|
| `SITE_PATH`、`SITE_PASSWORD` | 秘密路徑與網頁密碼;沒設時只發布佔位頁 | 發布網站必填 |
| `ANTHROPIC_API_KEY` | 自動摘要、翻譯與商機判讀 | 選填 |
| `FINMIND_TOKEN` | 提高台股資料的抓取額度 | 選填 |
| `OPENALEX_API_KEY`、`OPENALEX_MAILTO` | 技術文獻來源 | 選填 |
| `SMTP_*`、`ALERT_EMAIL_TO`、`ALERT_EMAIL_FROM` | 行情預警與週報 email | 選填 |
| `NOTION_*` | 同步到 Notion | 選填 |

3. 依序手動觸發:精密鑄造產業新聞 → 精密鑄造廠財務儀表板 → 商機雷達 → 政府標案。

| Workflow | 排程(台北時間) |
|---|---|
| `casting-news.yml` | 每天 05:41 |
| `metal-alert.yml` | 平日每 3 小時 |
| `lead-radar.yml` / `tenders.yml` | 每週一 06:23 / 05:41 |
| `weekly-report.yml` | 每週一 09:47(需 SMTP) |
| 其他 | 手動 |

私人 repo 的免費 Actions 分鐘數有限,行情預警因此沒有像公開 repo 那樣每小時跑。

## 資料限制

- **鎳價**:Yahoo 沒有 LME 鎳期貨,行情頁用倫敦上市的鎳 ETC(`NICK.L`)代替,只適合看漲跌方向,不是每噸鎳價。
- **適配度與精鑄專注度**:`lead_radar.yaml` 的 `fit`、估算比例,以及 `casting_makers.yaml` 的 `casting_focus`,是依公開業務內容推估的初步假設,請依實際接觸修正。
- **Google News** 會限流;連續失敗時 workflow 會換主機重跑,最多 3 次。
- **標案 API** 依 IP 限流,雲端開發環境常被擋(429),請在 Actions 上抓。
- 行情預警與預測只是技術指標,不構成投資或採購建議。
- 不要提交金鑰或個人資料;自行匯入的詢價、名片資料放在 `data/lead_radar/private/`(已被忽略)。
