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
tools/install.py     安裝到 ~/.claude/skills/reply-page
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

| 放在哪裡 | 作用 |
|---|---|
| 頁面資料夾 | 只用在那一份頁面，優先 |
| 安裝好的 skill 資料夾（預設 `~/.claude/skills/reply-page/DESIGN.md`） | 個人預設，用在沒有自己 `DESIGN.md` 的頁面；更新 skill 時不會被覆寫 |

兩處都沒有時，`build.py` 用內建外觀；由 agent 製作頁面時，agent 會替那一頁設計一份，要內建外觀就直接告訴它。`skill/` 裡不附 `DESIGN.md`，誤放了也不會被安裝。

## 截圖

`docs/screenshots/`：範例頁面的手機（375×812）與桌面截圖。
