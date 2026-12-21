# 範例

`items.example.json`：一份虛構的「新人手冊改版」確認頁，三種類型（`approve`、`choose`、`supply`）都有，並示範 `no_bulk`、`evidence`、`recommend`、`effect`、`refs`，以及三人的 `respondents` 名單。

試做一次（在 skill 資料夾以外的地方，避免把 `rounds/`、`review.html` 留在這裡）：

```bash
mkdir -p /path/to/work/handbook-check
cp <skill>/examples/items.example.json /path/to/work/handbook-check/items.json
uv run --no-project python -I <skill>/scripts/build.py /path/to/work/handbook-check
# 雙擊 review.html 填寫、按「下載回覆檔」
uv run --no-project python -I <skill>/scripts/readback.py /path/to/work/handbook-check <匯出檔…>
uv run --no-project python -I <skill>/scripts/merge.py /path/to/work/handbook-check
```

欄位說明見 `SKILL.md` 的「出題寫法」。
