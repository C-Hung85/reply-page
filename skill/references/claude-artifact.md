# 在 Claude 發布成私人 Artifact 與讀回

適合填寫者有 Claude 帳號、要在手機上填。`build.py` 印「只能用本機檔案」時不能用。

## 發布

1. `review.html` 發布成**私人** Artifact（新頁面第一次發布）。
2. 發布之後再呼叫 `declare_capabilities`，宣告 `{db: {}, user: {}}`。順序是先發布、再宣告。
3. 對 collection `r<輪次>` 呼叫 `db_list` 一次，確認資料庫讀得到（剛發布時是空的，不報錯即可）。
4. 下一輪：同一頁面（同一個 `page.id`）重新發布同一個 Artifact，網址不變，資料存在新的 collection `r<n>`。不同的頁面用新的 Artifact。

## 讀回

1. 對 collection `r<輪次>` 呼叫 `db_list`，用 `as_file` 存成檔案；有 `nextCursor` 就一直往下讀，每一頁都存檔。
2. 所有頁的檔案**一起**交給 `readback.py`（一次呼叫，加 `--round <輪次>`），它會依填寫者拆成每人一個回覆檔。

## 框架限制

頁面已處理好（改 `template.html` 時不要破壞）：`confirm()`／`alert()`／`prompt()` 在 Artifact 框架中無效，批次核准的確認做在頁面內；所有資料一律以 `textContent` 顯示；剪貼簿只在點擊處理函式內呼叫、可能被拒，所以「顯示全文」一直提供；資料庫可能很晚才連上，頁面先存在瀏覽器再同步。

`https://` 外部圖片在發布後的 Artifact 不會顯示（2026-12-24 實測：Android 手機開私人 Artifact 看不到，同一頁用本機檔案開看得到），改用頁面資料夾內的本機檔案。
