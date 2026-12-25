# reply-page

Claude Code 全域 skill：把一批要人核准、選方向或補資料的事項做成一頁「回覆頁」。頁面可發布成私人 Claude Artifact，也可雙擊離線填寫、匯出；腳本負責讀回、驗證、合併成決定紀錄。網頁的版面改動可以附原版／新版（或多方案）截圖供比較，套用前會核對原始碼沒有變過。

## 結構

```text
skill/               安裝內容
  SKILL.md           給 agent 的使用說明（流程、出題寫法、讀回後的處理）
  template.html      頁面模板（原生 JavaScript，單檔）
  references/        design.md（DESIGN.md 可用的名稱、範圍與完整範例）
  scripts/           build.py、readback.py、merge.py、fingerprint.py、source.py（修改檔核對與套用，需要 git）
                     與共用模組（只用標準函式庫）；shoot.py（截圖，需要 Playwright 與 Edge 或 Chrome）
  examples/          items.example.json、示意截圖與說明
presets/             三份現成的 DESIGN.md，不會跟著 skill 安裝
tools/install.py     安裝到 ~/.claude/skills/reply-page
tools/preset_shots.py 重拍 docs/screenshots/ 的外觀對照圖
tests/               pytest；頁面測試用 Playwright 開已安裝的 Edge
docs/                設計規格、實作計畫、截圖
```

## 開發

```bash
uv run pytest                 # 全部測試（含 Edge 頁面測試）
uv run pytest -m "not page"   # 只跑腳本測試
```

## 安裝

```bash
uv run --no-project python -I tools/install.py            # 安裝到 ~/.claude/skills/reply-page
uv run --no-project python -I tools/install.py --dest DIR # 安裝到別處
```

目標已存在、而且其中有會被覆寫的檔案時，列出這些檔案並停止，確認後加 `--force`；目標存在但沒有重疊的檔案時直接安裝。目標中多出的檔案不會刪除，只列出。

## 外觀（DESIGN.md）

放一份 `DESIGN.md`，就能換掉回覆頁的顏色、字體、圓角、間距，以及卡片、按鈕等元件的樣式。操作位置與內容順序不變。格式沿用開放的 [DESIGN.md](https://github.com/google-labs-code/design.md)，只支援其中一部分；可用的名稱與範例見 `skill/references/design.md`。

| 想要 | 怎麼做 |
|---|---|
| 用內建外觀 | 什麼都不用做 |
| 只有這一頁換外觀 | 告訴 agent 要用哪一份，例如「這頁用 `presets/mist/DESIGN.md`」 |
| 以後每一頁都用同一份 | 複製到 `~/.claude/skills/reply-page/DESIGN.md`（個人預設；更新 skill 時不會被覆寫） |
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
