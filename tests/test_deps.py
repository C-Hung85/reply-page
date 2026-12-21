"""測試依賴不在時應該 skip（附原因），而不是整批 error。"""
import pytest

import deps


class _NoEdge:
    def launch(self, **kw):
        raise RuntimeError("Executable doesn't exist\nlong playwright log")


def test_launch_edge_skips_when_edge_missing(monkeypatch, tmp_path):
    monkeypatch.setattr(deps, "EDGE_PATH", tmp_path / "no-msedge.exe")
    with pytest.raises(pytest.skip.Exception) as e:
        deps.launch_edge(_NoEdge())
    msg = str(e.value)
    assert "Edge" in msg and "no-msedge.exe" in msg and "long playwright log" not in msg


def test_launch_edge_falls_back_to_executable_path(monkeypatch, tmp_path):
    exe = tmp_path / "msedge.exe"
    exe.write_bytes(b"")
    monkeypatch.setattr(deps, "EDGE_PATH", exe)
    calls = []

    class _ChannelFails:
        def launch(self, **kw):
            calls.append(kw)
            if "channel" in kw:
                raise RuntimeError("no channel")
            return "browser"

    assert deps.launch_edge(_ChannelFails()) == "browser"
    assert calls[-1] == {"executable_path": str(exe), "headless": True}


def test_need_uv_skips_without_uv(monkeypatch):
    monkeypatch.setattr(deps.shutil, "which", lambda name: None)
    with pytest.raises(pytest.skip.Exception) as e:
        deps.need_uv()
    assert "uv" in str(e.value)


def test_need_uv_passes_with_uv(monkeypatch):
    monkeypatch.setattr(deps.shutil, "which", lambda name: "C:/bin/uv.exe")
    deps.need_uv()


def test_launch_edge_reraises_when_installed_edge_fails(monkeypatch, tmp_path):
    exe = tmp_path / "msedge.exe"
    exe.write_bytes(b"")
    monkeypatch.setattr(deps, "EDGE_PATH", exe)

    class _BothFail:
        def launch(self, **kw):
            raise RuntimeError("broken " + ("channel" if "channel" in kw else "exe"))

    with pytest.raises(RuntimeError, match="broken exe"):
        deps.launch_edge(_BothFail())
