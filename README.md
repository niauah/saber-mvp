# CPBL 投手進階數據 API

這個專案抓取中華職棒官網的投手成績、計算 FIP 與 xFIP，再以 REST API 提供。目前收錄 **2026 年一軍例行賽**的 181 位投手。

線上服務範例（投球局數 50 以上、FIP 最低的 5 位投手）：<https://cpbl-api-585992457805.asia-east1.run.app/seasons/2026/pitchers?min_ip=50&limit=5>

## API

```bash
curl "https://cpbl-api-585992457805.asia-east1.run.app/seasons/2026/pitchers?min_ip=50&limit=1"
```

回應（數值取到小數第三位）：

```json
[{"player_id":"0000006227","name":"曾峻岳","team_no":"AEO011","team_name":"富邦悍將","ip":51.667,"era":1.568,"fip":1.862,"xfip":1.525}]
```

| 端點 | 回傳 |
|---|---|
| `GET /health` | 服務能否連到資料庫（200／503） |
| `GET /seasons/:season/constants` | 該球季的聯盟 ERA 與 FIP 常數 |
| `GET /seasons/:season/pitchers` | 該球季投手的 IP、ERA、FIP、xFIP |
| `GET /pitchers/:id` | 單一投手的各球季數據（`id` 即上一個端點回傳的 `player_id`） |

`/seasons/:season/pitchers` 的查詢參數：

| 參數 | 預設 | 說明 |
|---|---|---|
| `sort` | `fip` | `fip` 或 `era`，由小到大 |
| `min_ip` | `0` | 最少投球局數 |
| `limit` | `20` | 回傳筆數，最大 10000 |
| `name` | 無 | 姓名包含的文字 |

`player_id` 是官網的球員編號。`ip` 是十進位局數（51.667 代表 51⅔ 局）。

```bash
# 用名字找投手
curl -G "https://cpbl-api-585992457805.asia-east1.run.app/seasons/2026/pitchers" --data-urlencode "name=蔣"
```

## 架構

```
cpbl.com.tw ──► Python 腳本（本機手動執行）──► Cloud SQL (PostgreSQL) ◄── Fastify API (Cloud Run) ◄── 使用者
```

| 目錄／檔案 | 內容 |
|---|---|
| `fetch_pitchers.py` | 抓取投手名單 |
| `fetch_pitch_scores.py` | 依名單抓取每位投手的詳細成績，原始回應存在 `data/raw/`（不納入版本控制） |
| `etl/` | 解析原始回應並寫入資料庫 |
| `db/` | 資料表（`schema.sql`）與計算指標的 view（`views.sql`） |
| `api/` | TypeScript 寫的 Fastify API |
| `tests/` | 檢查資料庫算出的指標 |

資料抓取分成兩步：

- **投手名單**取自官網的[成績總表](https://www.cpbl.com.tw/stats/recordall)（`POST /stats/recordallaction`），包含球季中離隊的球員。
- **詳細成績**取自各球員頁面（例如[蔣銲](https://www.cpbl.com.tw/team/person?acnt=0000007779)）的 `POST /team/getpitchscore`。取得滾地、平飛、飛球的百分比，以及滾地出局、飛球出局數，供後續推算擊球結果數及滾地、平飛、飛球次數。

設計上的考量：

- **資料表只存官網的原始數字和換算出的球數，指標在 view 計算**，因此修改公式後不需要重新匯入資料。
- **匯入可重複執行**。資料以 upsert 寫入，任何一個檔案解析失敗就整批不寫入。
- **部署在 Cloud Run 搭配 Cloud SQL**。沒有 Linux 主機要設定和維護，`gcloud run deploy` 一個指令完成映像建置和部署。服務經 Cloud Run 內建的加密通道連到資料庫，資料庫不必開放任何來源 IP。服務網址自帶 HTTPS。
- **API 只開放必要的權限**。資料庫帳號只有 `SELECT`。服務不使用權限範圍較大的 GCP 預設服務帳戶，改用自建帳戶，只授予連線 Cloud SQL 和讀取連線字串兩項權限。

## 數據處理

### 指標定義

```
FIP  = (13×HR + 3×(BB+HBP) − 2×K) / IP + C
C    = 聯盟ERA − (13×聯盟HR + 3×(聯盟BB+聯盟HBP) − 2×聯盟K) / 聯盟IP
xFIP = (13×FB×(聯盟HR/聯盟FB) + 3×(BB+HBP) − 2×K) / IP + C
```

- BB 採用官網的四壞欄位（包含故意四壞），算出的 FIP 常數和每位投手的 FIP 與公開值相符。
- xFIP 只用飛球推估全壘打，平飛球不列入（FanGraphs 的作法）。

#### 滾地、平飛、飛球數的換算

xFIP 使用的飛球數，由官網提供的滾地、平飛、飛球**百分比**換算而來（`etl/parse.py`）。換算的時需要知道此百分比的分母，即擊球結果數。可以用兩種方式估計：

| 候選 | 算法 |
|---|---|
| L | 安打＋滾地出局＋飛球出局 |
| N | 打席−三振−四壞−死球 |

沒有擊球型態的打席（推測例如妨礙打擊）會算進 N，但不算進 L 和實際分母，因此另外加入 N−1、N−2、N−3 作為候選。2026 年有 4 位投手屬於這種情況，分母等於 L，也等於 N−1。

一個候選數字要讓三個百分比都能換算成整數，而且三者相加等於它本身，才算符合。有多個候選符合時取最大值。

### 驗證

`tests/test_views.py` 對匯入資料後的資料庫做以下檢查：

- 2026 年的聯盟 ERA 3.243 和 FIP 常數 2.869 與野球革命公布值一致。
- 投球 3 局以上的投手，算出的 FIP 與聯盟官網的差距小於 0.001。
- xFIP 沒有公開值可以比對，只檢查聯盟整體的 xFIP 是否等於聯盟 ERA。

百分比換算的邏輯另有單元測試（`etl/test_parse.py`）。

API 測試在 `api/test/app.test.ts`，涵蓋參數驗證、錯誤回應和各端點的查詢結果。

### 已知限制

- 資料只有 2026 一個球季，是抓取當下的快照，沒有排程更新。
- 球員所屬球隊和註冊狀態（官網標在姓名前，例如註銷註冊）同樣是抓取當下的值，不保留球季中的異動紀錄。
- 擊球數很少的投手，換算結果可能不唯一。例如百分比是 50／0／50 時，分母是 2 或 4 都能換算成整數。2026 年有 7 人屬於這種情況，在資料表以 `bip_ambiguous` 欄位標記。
- 有 1 位投手的 L 和 N 相等，分母卻是 N−1。上述規則無法解釋這個差異，可能是官網數據有誤，以 `bip_gap` 欄位標記。
- 有 5 位投球局數極少的投手，FIP 與官網最多差 0.066，推測來自官網對局數的四捨五入。
- API 沒有身分驗證與流量限制。

### 後續改進

- 抓取逐球（play-by-play）資料以區分內野飛球，用來計算 tRA，或在 xFIP 中排除內野飛球。

### 參考資料

- [FanGraphs Library：xFIP](https://library.fangraphs.com/pitching/xfip)
- [The Hardball Times 術語表：xFIP](https://tht.fangraphs.com/tools/glossary/#xfip)：只計外野飛球的原始定義
- [Infield Fly Balls and xFIP](https://blogs.fangraphs.com/infield-fly-balls-and-xfip/)（David Appelman，2010）：比較是否排除內野飛球
- [Fixing xFIP, Pt. 1: Line Drives and Pop-Ups](https://fantasy.fangraphs.com/fixing-xfip/)（Alex Chamberlain，2019）：以外野飛球加平飛球作分母的修正版

## 本機執行

需要 Docker 和 Python 3.12。以下指令都在專案根目錄執行。

```bash
cp .env.example .env              # 修改密碼，POSTGRES_PASSWORD 和 DATABASE_URL 內的密碼要一致
pip install -r requirements.txt
docker compose up -d --build      # 啟動資料庫和 API，第一次啟動時自動建立資料表和 view

python3 fetch_pitchers.py         # 投手名單
python3 fetch_pitch_scores.py     # 各投手的詳細成績（略過已下載的檔案）

set -a; source .env; set +a       # 讓以下指令讀到 DATABASE_URL
python3 -m etl.load --season 2026
python3 -m pytest                 # 未設定 DATABASE_URL 時略過資料庫測試

curl "http://127.0.0.1:3000/seasons/2026/pitchers?limit=3"

cd api && npm ci && npm test      # API 測試（需要 Node.js 22）
```

## 部署（GCP）

事前準備：

1. 建立 Cloud SQL（PostgreSQL）執行個體和資料庫 `cpbl`。
2. 透過 [Cloud SQL Auth Proxy](https://cloud.google.com/sql/docs/postgres/sql-proxy) 連線，以管理帳號執行 `db/schema.sql`、`db/views.sql` 和 `etl.load`。
3. 建立 API 使用的唯讀帳號：
   ```sql
   CREATE ROLE api_reader LOGIN PASSWORD '...';
   GRANT SELECT ON ALL TABLES IN SCHEMA public TO api_reader;
   ```
4. 將唯讀帳號的連線字串存入 Secret Manager：
   `postgresql://api_reader:PASSWORD@/cpbl?host=/cloudsql/PROJECT:REGION:INSTANCE`
   密碼若含有 `#`、`/`、`?` 等符號，需要先做 URL 編碼。
5. 建立服務帳戶，授予 Cloud SQL 用戶端角色和該 secret 的存取權。

部署：

```bash
gcloud run deploy cpbl-api --source api \
  --project PROJECT --region asia-east1 \
  --service-account SERVICE_ACCOUNT \
  --add-cloudsql-instances PROJECT:REGION:INSTANCE \
  --set-secrets DATABASE_URL=SECRET_NAME:latest \
  --allow-unauthenticated --max-instances 2
```
