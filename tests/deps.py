"""測試依賴（Edge、uv）不在時改成 skip 並說明原因。"""
import shutil
from pathlib import Path

import pytest

EDGE_PATH = Path("C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe")


def _first_line(e: Exception) -> str:
    return (str(e).strip().splitlines() or [type(e).__name__])[0][:200]


def launch_edge(chromium):
    """先用 channel="msedge"，不行再用 EDGE_PATH。

    只有「channel 啟動失敗而且 EDGE_PATH 不存在」才 skip；Edge 有裝卻啟動失敗是真的問題，照樣丟出錯誤。
    """
    try:
        return chromium.launch(channel="msedge", headless=True)
    except Exception as e:
        reason = f'channel="msedge" 無法啟動（{_first_line(e)}）'
    if EDGE_PATH.exists():
        return chromium.launch(executable_path=str(EDGE_PATH), headless=True)
    pytest.skip(f"找不到 Edge，略過頁面測試：{reason}；{EDGE_PATH} 不存在")


def need_uv() -> None:
    """要以 subprocess 執行 uv 的測試：找不到 uv 時 skip。"""
    if shutil.which("uv") is None:
        pytest.skip("找不到 uv（PATH 上沒有），略過需要以 uv 執行腳本的測試")
