# reply-page

給 AI agent 用的 skill：把一批要人核准或選擇的事項做成一頁回覆頁。安裝內容在 `skill/`，用法在 `skill/SKILL.md`。

## 使用者要你安裝時

依你自己是哪個 agent 選一行，在 repo 根目錄執行：

```bash
uv run --no-project python -I tools/install.py --target agents   # Codex、Antigravity：~/.agents/skills/reply-page
uv run --no-project python -I tools/install.py                   # Claude Code：~/.claude/skills/reply-page
```

已經裝過時會列出要覆寫的檔案並停下；使用者同意後才加 `--force`。使用者沒要求就不要安裝。

這個 repo 裡的 `skill/` 不會自動被載入。只想在這裡試用，就直接讀 `skill/SKILL.md`。

## 修改這個 repo 時

- 測試：`uv run pytest -m "not page"`（腳本），`uv run pytest`（含瀏覽器）。
- `skill/scripts/` 的 Python 只用標準函式庫，`shoot.py` 除外。
- `skill/SKILL.md` 保持在 24,000 bytes 以內；只有某個平台或情況才需要的內容放 `skill/references/`，並從 `SKILL.md` 連過去。
- 頁面文字一律由 `build.py` 產生，不要讓模型重抄。
- 文件、註解、範例用一般化描述，不寫個人資料、本機路徑或真實的網站代號。
- 不自行 push。
