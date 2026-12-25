# 範例

`items.example.json`：一份虛構的「新人手冊改版」確認頁，三種類型（`approve`、`choose`、`supply`）都有，並示範截圖比較（`a-banner`，手機與桌面兩個視角）、`no_bulk`、`evidence`、`recommend`、`effect`、`refs`，以及三人的 `respondents` 名單。

試做一次（在 skill 資料夾以外的地方，避免把 `rounds/`、`review.html` 留在這裡）：

```bash
mkdir -p /path/to/work/handbook-check
cp <skill>/examples/items.example.json /path/to/work/handbook-check/items.json
cp -r <skill>/examples/shots <skill>/examples/proposals /path/to/work/handbook-check/
uv run --no-project python -I <skill>/scripts/build.py /path/to/work/handbook-check --preview  # 只產生 preview.html
uv run --no-project python -I <skill>/scripts/build.py /path/to/work/handbook-check            # 產生 review.html，固定這一輪
# 雙擊 review.html 填寫、按「下載回覆檔」
uv run --no-project python -I <skill>/scripts/readback.py /path/to/work/handbook-check <匯出檔…>
uv run --no-project python -I <skill>/scripts/merge.py /path/to/work/handbook-check
```

`shots/` 是示意截圖，`proposals/` 是對應的修改檔，兩個資料夾要和 `items.json` 一起複製，缺了 `build.py` 會擋下。修改檔的原始專案沒有附上，所以這個範例可以建置、填寫、合併，但不能執行 `source.py` 的 `stamp`／`check`／`apply`。

要換外觀，在正式建置前把 `DESIGN.md` 放進同一個資料夾，可以先用 `<skill>/references/design.md` 裡的完整範例。

欄位說明見 `SKILL.md` 的「出題寫法」與 `references/shots.md`。
