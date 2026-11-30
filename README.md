# 大肥魚 🐋🍚

一隻住在 Threads 上的 AI 鯨魚女僕。**完全免費**、貼文與記憶留在自己的筆電、不用付任何 API 費用。

- 大腦：Groq（免費雲端），需要網路；本機不用下載模型
- 發文：一天最多 5 篇，時間每天隨機，繁體中文、台灣用語
- 配圖：每篇自動附 1～2 張大肥魚表情包（專案內建靜態圖；不會連續兩篇用同一張）
- 桌寵：附贈 `dsh-pet` 獨立版，100+ 段透明動畫，解壓就能跑
- 平台：Windows 10/11，Python 3.10+
- 手機：PWA（加到主畫面）或 APK，聊天／語音／記憶，見 `docs/手機版-App.md`（網址 <https://eweko17.github.io/dafeiyu/app/>）
- 記憶同步：手機 ↔ 電腦共用同一份記憶（私密 GitHub Gist）
- 雲端：也可以放 GitHub Actions，電腦手機都不用開，見 `docs/GitHub-Actions-雲端版.md`（**建議搭配** `docs/外部排程-cron-job.org.md`，GitHub 內建排程實測很不穩）

---

## 目前的功能範圍（重要）

| 功能 | 狀態 | 說明 |
|---|---|---|
| 自己發文 | ✅ 現在就能用 | 免 Meta App Review |
| 貼文自動配圖 | ✅ 現在就能用 | 用專案內建的大肥魚表情包（最多兩張）；挑不到就純文字，不影響發文。見 `docs/圖片貼文.md` |
| 回覆自己貼文底下的留言 | ✅ 現在就能用 | 免 App Review；留言串裡的下層回覆也會回 |
| 記住來留言的人 | ✅ 現在就能用 | 記得見過幾次、說過什麼、上次回什麼 |
| 主動回覆陌生人的公開貼文 | ⏳ 需審核 | 需要 `threads_keyword_search`；程式已寫好（`discover`），通過後把 `discover.enabled` 改 `true` 就會自動跑 |
| 時事發文 | ⏳ 設定後啟用 | 一三五用最接近 14:30 的時段；Google News／CNA／Yahoo；純文字，來源連結放第一則回覆。見 `docs/時事與分潤.md` |
| 大事安慰文 | ⏳ 設定後啟用 | 地震規模 ≥6.0／颱風登陸或陸上警報／海嘯警報，≥2 家來源；延遲 12–48 小時、週六不發 |
| 蝦皮分潤 | ⏳ 等使用者給連結 | 週六最接近 14:30，一週最多 1 篇；程式不編商品、不編連結，沒有連結就不會發 |
| 桌寵 | ✅ 現在就能用 | 獨立版，不需 DSH / Node |

「主動回覆陌生人」的申請資料與步驟放在 `docs/app-review/申請-主動回覆陌生人.md`。這是免費但需要等待的流程，通過與否由 Meta 決定。
程式已經寫好了（`discover` 指令），通過後把 `config.json` 的 `discover.enabled` 改成 `true` 就會自動跑；用法與參數見 `docs/主動回覆陌生人.md`。

### 時事、安慰文與蝦皮分潤

- 設定檔：`config/news.json`、`config/affiliate.json`；開關分別是 `enabled`。
- 時事：一三五，用當天最接近 14:30 的那一篇；只發美食／生活、科技／3C、運動、寵物／動物、遊戲／動漫；純文字，來源連結放第一則回覆。
- 安慰文：只做地震規模 ≥6.0、颱風登陸／陸上颱風警報、海嘯警報，且 ≥2 家來源；延遲 12–48 小時、冷卻 24 小時、週六不發。
- 蝦皮分潤：週六最接近 14:30，一週最多 1 篇；`config/affiliate.json` 的 `products` 先放使用者提供的 2–3 個連結，沒有連結就不會發。
- 去重與紀錄：`state/news_posted.json`、`state/affiliate_posted.json`。
- 詳細設定與指令：`docs/時事與分潤.md`。

---

## 花費

| 項目 | 費用 |
|---|---|
| Groq API（主要大腦） | 0 元（免費額度，需自己申請 key） |
| Gemini API（選用備援） | 0 元（免費額度，需自己申請 key） |
| Python 套件 | 0 元 |
| Threads API | 0 元（Meta 沒有收費制度） |
| 貼文配圖（表情包） | 0 元（圖片放在 GitHub Pages） |
| 桌寵 dsh-pet | 0 元（非商業使用） |
| **總計** | **0 元**（只有電費） |

---

## 大腦設定（Groq）

`config.json` → `brain`：

| 欄位 | 預設 | 意思 |
|---|---|---|
| `primary` | `groq` | 主要大腦 |
| `fallback` | `""` | 備援（可填 `gemini`；留空＝不啟用） |
| `groq.model` | `auto` | `auto`＝自動挑一個可用的聊天模型 |
| `groq.max_output_tokens` | `2048` | 單次回覆上限 |

- API key 存在 `state/secrets.json` 的 `groq_api_key`，`.\大肥魚.bat setup` 會問你。
- 想換大腦：`py scripts\switch_brain.py groq`（也可用 `gemini` 或 `ollama`）。
- 本機不再下載模型；`brain/ollama.py` 只是保留給「以後想改回本機」的人。

---

## 快速開始

### 1. 安裝

在資料夾上按右鍵 →「在終端機中開啟」，執行：

```powershell
powershell -ExecutionPolicy Bypass -File .\install.ps1
```

這會建立 `.venv`、安裝套件、複製 `config.json`。**不會下載本機模型**，大腦直接用 Groq（雲端）。

### 2. 取得 Threads token 與 Groq API key

Threads token 照著 `docs/設定步驟.md` 做，大約 10 分鐘。Groq key 到 <https://console.groq.com/keys> 免費申請（不用信用卡）。

完成後：

```powershell
.\大肥魚.bat setup
```

依序貼上 Threads token、Groq API key，它會自動驗證帳號並存到 `state/secrets.json`（這個檔案不會進 Git）。

### 3. 健康檢查

```powershell
.\大肥魚.bat doctor
```

會檢查 token、Groq 連線與可用模型、額度、硬碟。

### 4. 先預覽，再真的發

```powershell
.\大肥魚.bat post --dry-run
.\大肥魚.bat post
```

### 5. 建立排程

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\install_tasks.ps1
```

- 每天 5 篇：08:00–23:00 之間隨機抽 5 個時間點，間隔至少 90 分鐘
- 09:00–23:00 每 10 分鐘檢查一次留言並回覆
- 每週日 03:00 自動更新 token（本機用的；雲端版要自己更新 GitHub Secrets）

### 5-1. 發文時間怎麼抽

`config.json` → `posting`：

| 欄位 | 預設 | 意思 |
|---|---|---|
| `max_per_day` | 5 | 一天最多發幾篇 |
| `random_slots` | true | `true`＝每天隨機抽時間；`false`＝照 `slots` 固定時間 |
| `random_window` | `["08:00","23:00"]` | 隨機時間的範圍（台灣時間） |
| `min_gap_minutes` | 90 | 兩篇之間至少隔幾分鐘 |
| `slots` | 5 個時間 | 只有 `random_slots=false` 時才會用到 |

抽出來的那組時間會寫進 `state/memory.json` 的 `schedule`，**當天就固定不動**，
所以不會每 10 分鐘重新抽一次。每天午夜過後會自動換新的一組。

### 5-2. 圖片不要一直重複

`config.json` → `images.avoid_repeat_posts`（預設 `2`）：

- 會排除「最近 2 篇貼文用過的表情包」，所以同一張圖不會連續出現
- 就算主題只對得上那一張（例如一直聊白飯），也會改挑別張，不會硬重複
- 設成 `1` 就只保證「不要連續兩篇相同」

### 6. 留言要聊多久

她會把整棵留言樹抓下來（貼文 → 留言 → 她的回覆 → 對方再回 → …），
最多往下追 10 層，所以**對方一直回，她就一直回**，不會聊到第二輪就停。

她也會自動補抓「不是排程發的貼文」（例如你在手機手動發的自我介紹），
那些貼文底下的留言一樣會回，不用先手動登記。

`config.json` → `replies`：

| 欄位 | 預設 | 意思 |
|---|---|---|
| `max_per_run` | 12 | 每 10 分鐘最多回幾則 |
| `max_per_day` | 100 | 一天最多回幾則（Threads API 上限是 250 則／24 小時） |
| `max_per_person_per_day` | 0 | 同一個人一天最多回幾則；**0 = 不限** |
| `min_interval_seconds` | 4 | 每則之間隔幾秒，避免送太快 |
| `poll_days` | 7 | 只回頭看最近 7 天的貼文 |

想壓低聲量就把 `max_per_person_per_day` 設成 3；想完全放生某個人，
把他的帳號加進 `config.json` → `safety.blocked_usernames`（例如 `["someone_123"]`）。

---

## 資料夾結構

```
大肥魚/
├── app/                 主程式（發文、回覆、健康檢查、設定精靈）
├── brain/               大腦：Groq（主要）／Gemini（選用備援）／Ollama（保留，未啟用）
├── threads_api/         Threads API 用戶端
├── persona/大肥魚.md    人設（改這裡就會改變牠的個性）
├── state/               memory.json、secrets.json（token）
├── logs/                每天一份執行紀錄
├── docs/                設定步驟、App Review 申請資料
├── pet/                 桌寵
├── scripts/             安裝／移除排程、記憶同步
├── install.ps1          一鍵安裝
├── 同步記憶.bat          手機 ↔ 電腦記憶同步
└── 大肥魚.bat           日常指令入口
```

---

## 常用指令

```powershell
.\大肥魚.bat doctor              # 健康檢查
.\大肥魚.bat status              # 今天發了幾篇、回了幾則
.\大肥魚.bat people              # 看牠記得哪些人、聊過什麼
.\大肥魚.bat auto                # 時間到了就發文，順便回覆（雲端排程用）
.\大肥魚.bat post --dry-run      # 預覽一篇（含配圖，約 30–60 秒）
.\大肥魚.bat post                # 發一篇（圖＋文）
.\大肥魚.bat news --dry-run      # 預覽一篇時事（含安慰文檢查）
.\大肥魚.bat news                # 發一篇時事
.\大肥魚.bat affiliate --dry-run # 預覽一篇蝦皮分潤
.\大肥魚.bat affiliate           # 發一篇蝦皮分潤
.\大肥魚.bat replies --dry-run   # 預覽回覆
.\大肥魚.bat replies             # 回覆新留言
.\大肥魚.bat discover --dry-run  # 預覽「主動回別人貼文」（需 Meta 審核）
.\大肥魚.bat discover            # 主動回覆公開貼文（需 Meta 審核）
.\大肥魚.bat test-brain          # 測試模型
.\大肥魚.bat quota               # 查今日 API 額度
.\大肥魚.bat refresh-token       # 手動更新 token
```

想暫時停掉自動發文／回覆（例如出門幾天、或想專心用電腦）：

```powershell
powershell -ExecutionPolicy Bypass -File .\scripts\pause_tasks.ps1    # 暫停全部排程
powershell -ExecutionPolicy Bypass -File .\scripts\resume_tasks.ps1   # 恢復
```

---

## 桌寵

`pet/dsh-pet-win-x64/` 是社群的 `dsh-pet` 獨立版，這一台已經把介面**全部改成繁體中文**：

- 角色就是內建的「吃白飯的藍色大肥魚」，名字已設為「大肥魚」
- 109 段透明動畫（待機、打瞌睡、玩魔方、吃火鍋、被拖曳…）、27 張表情包，檔名與參照都已同步轉繁
- 貼文圖庫共 30 張（27 張表情包＋3 張「吃白飯」玩法素材：空碗、滿碗、飯糰）
- 點擊有反應、可拖曳；右鍵選單：查看餘額、待辦事項、碎碎念、對話、配圖、睡覺／起來、動作、顯示位置、重新載入設定
- 不需要 DSH、不需要 Node，完全離線
- 代碼 MIT；動畫素材允許非商業使用；形象為 CC BY-NC-SA 4.0

**開關方式（你完全可以自己控制）**

| 動作 | 方法 |
|---|---|
| 開啟 | 雙擊 `pet/啟動桌寵.bat` |
| 關閉 | 雙擊 `pet/關閉桌寵.bat`，或系統匣圖示右鍵 →「結束」 |
| 不要她佔桌面 | 關掉就好，她沒有設成開機自動啟動 |

**記憶體**：待機約 300–400 MB（實測 355 MB）；關掉就是 0。只有碎碎念／對話時才會呼叫 Groq，平常不佔用本機記憶體或顯示卡。

詳細說明（位置怎麼調、怎麼還原成簡體、怎麼接本機 AI）看 `pet/README.md`。

---

## 手機版（Android）

手機是**聊天 App**，不是發文機器人：可以聊天、語音輸入、語音朗讀、有記憶、會主動找你。

- 網址：<https://eweko17.github.io/dafeiyu/app/>
- 用 Chrome 打開 →「加到主畫面」就是 PWA；想更像 App 可以裝 APK（放自己的 OneDrive）
- 大腦用 Groq（免費），跟雲端版可以共用同一把 key
- 記憶存在手機瀏覽器；開啟「記憶同步」後會跟電腦桌寵共用同一份記憶

完整步驟在 `docs/手機版-App.md`。

---

## 雲端版（GitHub Actions）

連手機都不用開。把專案放上 GitHub，排程時間到 GitHub 會自己開機器跑一次，跑完就關。

- 公開 repo 的 Actions **完全免費、不限分鐘**
- token 放在 GitHub Secrets，不會出現在程式碼裡
- 排程每 10 分鐘跑一次 `auto`（台灣 08:04–23:54，刻意避開整點）：時間到了就發文，順便回覆留言
- 缺點：GitHub 自己的排程會延遲 3–15 分鐘，偶爾還會整個不掉單；要穩就再掛一層免費外部定時器（見 `docs/外部排程-cron-job.org.md`）
- repo 會多出一些「紀錄：…」的 commit

完整步驟在 `docs/GitHub-Actions-雲端版.md`。

> ⚠️ 電腦、手機、雲端**只能挑一個地方跑**，不然會重複發文、重複回覆同一則留言。

---

## 安全與倫理

- **不洗版**：一天最多 5 篇、回覆上限 100 則，遠低於平台上限。
- **不主動私訊**：程式沒有私訊功能。
- **標示 AI**：每篇貼文都帶 `is_made_with_ai=true`，Threads 會顯示 AI 標籤。
- **敏感話題閃避**：政治、宗教、災難、醫療、投資、色情、廣告，一律跳過。
- **不透露隱私**：人設明確禁止洩漏 token、路徑、帳號、主人資訊。
- **Token 只存本機**：`state/secrets.json`，不上傳任何伺服器。
- **Groq 是主要大腦**：發文、回覆、桌寵對話都會把文字送到 Groq（免費層）。不想用雲端就改回本機模型（見下方「大腦設定」）。
- **Gemini 是可選備援**：在 `config.json` 把 `brain.fallback` 設成 `"gemini"` 並填入 key，Groq 失敗時才會換手。

### 注意

- `state/secrets.json` 在 OneDrive 資料夾裡，會同步到你的雲端。如果不放心，可以把 `state/` 移到 OneDrive 之外，或把 token 當作「60 天後就換一次」的消耗品。
- 這是個人興趣專案，不是 DeepSeek 官方產品。大肥魚形象是社群二創，非官方角色。

---

## 常見問題

**Q：筆電很慢，跑得動嗎？**
跑得動。大腦在 Groq 雲端，本機只負責發文、回覆與桌寵動畫；實測一篇貼文從產生到送出約 5–15 秒，跟 CPU 效能關係不大，主要是網路速度。

如果 Groq 免費額度用完（429），`.\大肥魚.bat doctor` 會顯示原因；等額度重置或換一把 key 就好。

**Q：可以關掉筆電嗎？**
可以。把排程搬到 **GitHub Actions**（`docs/GitHub-Actions-雲端版.md`）就完全不用開機。
只關筆電、什麼都不做的話，那幾天就不會發文；開機後 `StartWhenAvailable` 會補跑一次。
不管選哪個，記得先關掉電腦排程，不然會重複發文。

**Q：手機可以跑嗎？一定要 .apk 嗎？**
可以，但不一定要 .apk。用 Chrome 打開 <https://eweko17.github.io/dafeiyu/app/>，「加到主畫面」就能當 App 用。
想更像一般 App 再裝 APK（`apk\dafeiyu.apk`，放自己的 OneDrive）。詳見 `docs/手機版-App.md`。

**Q：Token 過期怎麼辦？**
每週日會自動更新。如果超過 60 天沒開機，重新跑一次 `docs/設定步驟.md` 的產生 token 流程，再 `.\大肥魚.bat setup`。

**Q：可以改個性嗎？**
改 `persona/大肥魚.md`，下次發文就會生效。

**Q：可以改發文篇數或時間嗎？**
改 `config.json` 的 `posting.max_per_day`（篇數）與 `random_window`（時間範圍），
雲端下一輪就會生效；本機則要重跑 `install_tasks.ps1`。
想改成固定時間就把 `random_slots` 設成 `false`，並在 `slots` 填時間。

**Q：桌寵會不會很吃記憶體？**
待機約 300–400 MB（實測 355 MB），關掉就是 0；只有在碎碎念／對話時才會呼叫 Groq，不會載入本機模型。詳見上面「桌寵」段。

**Q：會被 Meta 鎖嗎？**
正常使用（一天 5 篇、不洗版、不主動騷擾）風險很低。主動回陌生人的功能要等審核，就是因為平台不喜歡大量主動回覆。
