"""外觀測試用的頁面：包含各種題型、狀態、截圖與長文字。"""
import json
from pathlib import Path

from shots_helpers import add_shots, png

LONG_WORD = "Pneumonoultramicroscopicsilicovolcanoconiosis" * 2
LONG_LABEL = "先保留目前的寫法，等下一次會議看過完整的比較表與各組回饋之後，再決定要不要改成新的版本"
SHOT_FILES = {  # 項目: {檔名: 尺寸}
    "side": {"0.before": (390, 844), "0.after": (390, 700), "1.before": (1280, 800), "1.after": (1280, 720)},
    "stack": {"0.before": (600, 500), "0.a": (600, 400), "0.b": (600, 440)},
    "long": {"0.before": (1280, 3600), "0.after": (1280, 1400)},
}


def _approve(iid, group="G1", **extra):
    return {"id": iid, "type": "approve", "group": group, "where": "第 1 節", "question": f"題目 {iid} 可以嗎？",
            **extra}


def look_items() -> dict:
    text = {"before": "活動十點開始。", "after": "活動 10:30 開始，請提早到場。"}
    options = [{"id": "a", "label": LONG_LABEL, "effect": "少一頁"}, {"id": "b", "label": "拆成兩頁", "effect": "多一頁"}]
    return {
        "format": "reply-page/2",
        "page": {"id": "look", "title": "社區圖書館活動頁：文字與版面確認", "round": 12, "decider": "林小姐",
                 "intro": "請逐項看過，選一個答案。", "contact": "填完請傳回匯出檔"},
        "groups": [{"id": "G1", "title": "第一部分：活動介紹與報名方式的文字"}, {"id": "G2", "title": "第二部分"}],
        "items": [
            _approve("plain-1", **text), _approve("plain-2", **text), _approve("answered", **text),
            _approve("stale", **text),
            _approve("words", question=f"這個詞 {LONG_WORD} 要保留嗎？", where=LONG_WORD, no_bulk=True,
                     before=f"舊 {LONG_WORD}", after=f"新 {LONG_WORD[::-1]}", handled=f"已改 {LONG_WORD}",
                     effect={"approve": LONG_WORD, "keep": "維持"},
                     recommend={"choice": "approve", "why": LONG_WORD},
                     evidence=[{"text": LONG_WORD, "url": "https://example.com/" + "a" * 90, "read": "全文"}]),
            {"id": "pick", "type": "choose", "group": "G1", "where": "第 2 節", "question": "這一段要怎麼處理？",
             "options": options, "recommend": {"choice": "opt:a", "why": "內容很少"}},
            {"id": "fill", "type": "supply", "group": "G2", "where": "第 3 節", "question": "請提供照片。",
             "asks": [{"id": "img", "label": "照片連結（一行一個）", "kind": "links", "required": True},
                      {"id": "credit", "label": LONG_WORD, "kind": "text"}],
             "images": [{"src": "img.png", "caption": f"目前的照片 {LONG_WORD}"}]},
            _approve("side", "G2"),
            {"id": "stack", "type": "choose", "group": "G2", "where": "第 5 節", "question": "哪一個比較好？",
             "options": options},
            _approve("long", "G2", **text),
        ],
    }


def write_look_page(page_dir: Path) -> Path:
    """寫入 items.json 與所有圖檔。"""
    page_dir.mkdir(parents=True, exist_ok=True)
    (page_dir / "items.json").write_text(json.dumps(look_items(), ensure_ascii=False), encoding="utf-8")
    (page_dir / "img.png").write_bytes(png("photo", 900, 300))
    for iid in SHOT_FILES:
        add_shots(page_dir, iid, labels=("手機", "桌面") if iid == "side" else ("整頁",))
        for name, size in SHOT_FILES[iid].items():
            (page_dir / f"shots/r1/{iid}/{name}.png").write_bytes(png(f"{iid}/{name}", *size))
    return page_dir


PREPARE = """() => {
  RP.setReply("answered", { choice: "approve" });
  RP.setReply("stale", { choice: "keep" });
  RP.state.stale.hash = "0".repeat(16);
  RP.refresh();
  document.querySelector("[data-bulk-group=G1]").click();
  document.querySelectorAll("details").forEach(d => { d.open = true; });
}"""


def prepare_page(p):
    """放入已回覆、需重新回覆、連結警告、匯入結果，開啟批次確認與說明，並載入全部圖片。

    看得到的提示還有姓名提示框。
    """
    p.evaluate(PREPARE)
    p.locator('[data-id="answered"] [data-action="toggle"]').click()
    p.locator('[data-id="fill"] textarea[data-ask="img"]').fill("http://example.com/a.jpg")
    reply = {"format": "reply-page/1", "page": "look", "round": 12, "by": "", "respondent_id": "", "source": "file",
             "replies": {"missing": {"choice": "approve"}, "x" * 90: {"choice": "approve"}}}
    p.set_input_files("#rp-import", {"name": "r.json", "mimeType": "application/json",
                                     "buffer": json.dumps(reply).encode()})
    p.locator("#rp-import-report li").first.wait_for()
    load_images(p)


def load_images(p):
    p.evaluate("""() => { document.querySelectorAll(".rp-shots").forEach(r => r.rpLoad());
      document.querySelectorAll(".rp-images img").forEach(i => { i.loading = "eager"; }); }""")
    p.wait_for_function("""() => [...document.querySelectorAll(".card img")].every(
      i => i.complete && i.naturalWidth > 0)""")
    settle(p)


def settle(p):
    """等版面與 ResizeObserver 的結果畫出來。"""
    p.evaluate("() => new Promise(r => requestAnimationFrame(() => requestAnimationFrame(r)))")
