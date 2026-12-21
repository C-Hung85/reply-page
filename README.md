# reply-page

Claude Code 全域 skill：把一批要人核准、選方向或補資料的事項做成一頁「回覆頁」。頁面可發布成私人 Claude Artifact，也可雙擊離線填寫、匯出；腳本負責讀回、驗證、合併成決定紀錄。

## 結構

```text
skill/               安裝內容
  SKILL.md           給 agent 的使用說明（流程、出題寫法、讀回後的處理）
  template.html      頁面模板（原生 JavaScript，單檔）
  scripts/           build.py、readback.py、merge.py、fingerprint.py 與共用模組（只用標準函式庫）
  examples/          items.example.json 與說明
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

## 截圖

`docs/screenshots/`：範例頁面的手機（375×812）與桌面截圖。
