# reply-page

給 Claude Code、Codex、Antigravity 用的 skill：把一批要人核准、選方向或補資料的事項做成一頁「回覆頁」。頁面可雙擊離線填寫、匯出，也可依平台發布到線上；腳本負責讀回、驗證、合併成決定紀錄。網頁的版面改動可以附原版／新版（或多方案）截圖供比較，套用前會核對原始碼沒有變過。

## 為什麼做這個

和 agent 一起工作時，常常是它很快列出一長串提案，然後卡在等人決定。只有一兩個問題時，在對話裡回答就好；一次要做幾十個決定時，常見的做法都很費時：

- **在對話框打字**：要自己對照編號，一項一項說明是在回答哪一題。
- **修改檔案再讓 agent 讀回**：要在長長的文件裡找到每個該填的位置，還要顧好格式。
- **用語音描述**：看著提案文件，很難一口氣把 50 個決定講完，也很難中途停下來想。

回覆頁把每個決定做成一張卡片，說明、圖片和選項放在一起。大多數項目點一下就完成，需要時再補一句備註。

它也保留了「修改檔案再讀回」的好處：

- **可以分批填**：先答有把握的，其他的晚點再回來，進度會保留。
- **不阻塞對話**：填寫期間，可以繼續和 agent 做別的事。
- **不提前占用 context**：填寫過程不會進到對話裡，填完後 agent 才一次讀回結果。

### 重點特色

- **預設不用開 server**：回覆頁是一個 HTML 檔，雙擊就能離線填。不占電腦資源，也不必擔心 server 當掉。想省掉下載或貼回時，可以請 agent 開一個接收程式：收到一份回覆就關閉，預設不開。
- **一題一張卡片**：核准、選方案或補資料，都附上背景說明與圖片，需要時加備註。
- **慢慢填也不會丟**：每答一題就暫存，隔天再回來繼續。
- **看圖比較**：網頁改動可以附原版／新版或多個方案的截圖。
- **多人一起回覆**：各填各的，合併時標出意見不一致、還沒填的人，以及由誰決定。
- **重要的事逐項確認**：高風險項目可以設成不能批次核准。
- **套用前再核對**：題目文字或網頁原始碼在核准後變過，就不會直接套用。
- **留下決定紀錄**：每一輪問了什麼、誰怎麼回答，都存成檔案，可以跟著 repo 一起保存。
- **手機也能填**：需要時再發布到 Claude Artifact 或 ChatGPT Sites，自動存檔。

## 安裝

### 貼給 agent 安裝

把這段貼給你要用的 agent（Claude Code、Codex 或 Antigravity），由它替自己安裝：

```text
請幫我安裝 reply-page skill。把 https://github.com/C-Hung85/reply-page clone 到一個我之後找得到的資料夾，照 repo 裡 AGENTS.md 的「使用者要你安裝時」安裝給你自己這個 agent 用。如果電腦沒有 git 或 uv，或已經裝過，先告訴我，不要自行安裝或覆寫。完成後告訴我 repo 放在哪裡、skill 裝在哪裡，以及怎麼開始用。
```

想用在幾個 agent，就各貼一次。Codex 與 Antigravity 共用同一份，貼給其中一個就好。

### 自己執行

需要先裝好 [git](https://git-scm.com/downloads) 和 [uv](https://docs.astral.sh/uv/getting-started/installation/)。取得 repo：

```bash
git clone https://github.com/C-Hung85/reply-page.git
cd reply-page
```

再依你用的 agent 選一行，在 repo 根目錄執行：

```bash
uv run --no-project python -I tools/install.py --target agents # Codex 與 Antigravity 共用：~/.agents/skills/reply-page
uv run --no-project python -I tools/install.py                 # Claude Code：~/.claude/skills/reply-page
uv run --no-project python -I tools/install.py --dest DIR      # 安裝到別處
```

### 開始用

裝完**開一個新對話**，再叫用 skill：

| Agent | 怎麼叫用 |
|---|---|
| Claude Code | `/reply-page` |
| Codex | `$reply-page` |
| Antigravity | 直接說「用 reply-page skill」 |

後面接著說要處理什麼，例如「把這 8 個改寫句子做成回覆頁讓我核准」。

### 更新

安裝是把檔案複製過去，repo 更新後要再裝一次。在 repo 根目錄執行 `git pull`，再執行原本那一行並加上 `--force`。

沒有 `--force` 時，目標中若有會被覆寫的檔案，只列出並停止。目標中多出的檔案不會刪除，只列出。

### 讓 agent 記得用

Codex CLI 0.176 起，預設不把 skill 的說明列給模型看，所以不容易自動想到用它。可以每次輸入 `$reply-page`，或把下面這段加進你的 `AGENTS.md`（Codex 的全域檔是 `~/.codex/AGENTS.md`，Antigravity 是 `~/.gemini/AGENTS.md`）：

```markdown
## 回覆頁
有 5 項以上的事要我核准、選擇或補資料，或需要看圖比較時，用 `reply-page` skill 做成一頁，不要在對話裡逐項問。1 到 4 個簡單問題直接問我。
```

## 交付方式

| 平台 | 預設 | 要在手機填時 | 怎麼收回 |
|---|---|---|---|
| Claude | 本機檔或私人 Artifact | 私人 Artifact | 自動存檔，agent 讀回 |
| Codex | 本機檔 | ChatGPT Sites（Plus 以上方案，只有本人看得到） | 自動存檔，agent 讀回 |
| Antigravity | 本機檔 | HTML Artifact | 按「複製全文」貼回對話 |

本機檔不需要任何帳號：雙擊 `review.html` 填寫，再下載或複製回覆交給 agent。

## 外觀（DESIGN.md）

放一份 `DESIGN.md`，就能換掉回覆頁的顏色、字體、圓角、間距，以及卡片、按鈕等元件的樣式。操作位置與內容順序不變。格式沿用開放的 [DESIGN.md](https://github.com/google-labs-code/design.md)，只支援其中一部分；可用的名稱與範例見 `skill/references/design.md`。

| 想要 | 怎麼做 |
|---|---|
| 用內建外觀 | 什麼都不用做 |
| 只有這一頁換外觀 | 告訴 agent 要用哪一份，例如「這頁用 `presets/mist/DESIGN.md`」 |
| 以後每一頁都用同一份 | 複製到安裝位置的 `DESIGN.md`，例如 `~/.claude/skills/reply-page/DESIGN.md`（個人預設；更新 skill 時不會被覆寫） |
| 替這一頁設計新的風格 | 請 agent 設計 |

某一頁自己的 `DESIGN.md` 由 agent 存在那一頁的資料夾，優先於個人預設；之後想微調就改那一份，下一輪生效。`skill/` 裡不附 `DESIGN.md`，誤放了也不會被安裝。

### 現成的設計

`presets/` 有三份可以直接用的 `DESIGN.md`。它們**預設不啟用，也不會跟著 skill 安裝**；要用哪一份，就照上表告訴 agent，或設成個人預設：

```bash
cp presets/mist/DESIGN.md ~/.claude/skills/reply-page/DESIGN.md
```

刪掉那一份就恢復原狀。下面四種外觀用的是同一份範例題目（`skill/examples/`），只差 `DESIGN.md`：

| 外觀 | 電腦 | 手機 |
|---|---|---|
| **內建外觀**<br>沒有 `DESIGN.md`<br>跟著系統切換深淺 | <img src="docs/screenshots/plain-desktop.webp" width="420" alt="內建外觀，電腦寬度"> | <img src="docs/screenshots/plain-phone.webp" width="150" alt="內建外觀，手機寬度，淺色"> <img src="docs/screenshots/plain-dark-phone.webp" width="150" alt="內建外觀，手機寬度，深色"> |
| **晨霧** `mist`<br>沒有框線、柔和陰影<br>跟著系統切換深淺 | <img src="docs/screenshots/mist-desktop.webp" width="420" alt="晨霧，電腦寬度"> | <img src="docs/screenshots/mist-phone.webp" width="150" alt="晨霧，手機寬度，淺色"> <img src="docs/screenshots/mist-dark-phone.webp" width="150" alt="晨霧，手機寬度，深色"> |
| **植物標本館** `herbarium`<br>米白底、直角細線、苔綠<br>固定淺色 | <img src="docs/screenshots/herbarium-desktop.webp" width="420" alt="植物標本館，電腦寬度"> | <img src="docs/screenshots/herbarium-phone.webp" width="150" alt="植物標本館，手機寬度"> |
| **夜航儀表** `night-flight`<br>深藍黑底、膠囊按鈕、琥珀色<br>固定深色 | <img src="docs/screenshots/night-flight-desktop.webp" width="420" alt="夜航儀表，電腦寬度"> | <img src="docs/screenshots/night-flight-phone.webp" width="150" alt="夜航儀表，手機寬度"> |

改了模板或設計之後，重拍對照圖：

```bash
uv run --with pillow python tools/preset_shots.py
```

## 結構

```text
skill/               安裝內容
  SKILL.md           給 agent 的使用說明（流程、出題寫法、讀回後的處理）
  template.html      頁面模板（原生 JavaScript，單檔）
  references/        需要時才讀的說明：各平台的交付方式、截圖比較、DESIGN.md、自架網站
  hosting/sites/     發布到 ChatGPT Sites 用的後端
  scripts/           build.py、readback.py、merge.py、fingerprint.py、source.py（修改檔核對與套用，需要 git）
                     與共用模組（只用標準函式庫）；shoot.py（截圖，需要 Playwright 與 Edge 或 Chrome）；
                     site_pack.py、site_pull.cjs（ChatGPT Sites 的發布與讀回）；receive.py（選用的一次性接收）
  examples/          items.example.json、示意截圖與說明
presets/             三份現成的 DESIGN.md，不會跟著 skill 安裝
tools/install.py     安裝到 ~/.claude/skills 或 ~/.agents/skills
tools/preset_shots.py 重拍 docs/screenshots/ 的外觀對照圖
tests/               pytest；頁面測試用 Playwright 開已安裝的 Edge
docs/                設計規格、實作計畫、截圖
```

## 開發

```bash
uv run pytest                 # 全部測試（含 Edge 頁面測試）
uv run pytest -m "not page"   # 只跑腳本測試
```
