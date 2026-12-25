"""把 review.html 包成 ChatGPT Sites 的 Worker 專案，並印出 Codex 可以直接執行的步驟。只用標準函式庫。"""
import argparse
import json
import os
import re
import secrets
import shlex
import shutil
import stat
import subprocess
import sys
import tempfile
from pathlib import Path

HOSTING = Path(__file__).resolve().parent.parent / "hosting" / "sites"


class SiteError(Exception):
    pass


def _write(path: Path, text: str) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")


def load_site(page_dir: Path) -> dict:
    """site.json 的內容；還沒建站時是空的 dict。"""
    path = page_dir / "site.json"
    if not path.exists():
        return {}
    try:
        site = json.loads(path.read_text(encoding="utf-8-sig"))
    except ValueError as e:
        raise SiteError(f"讀不了 {path}：{e}")
    # 內容會進到指令裡，而這個檔在共用的 repo 中：只接受固定的樣式
    if not isinstance(site, dict) or not re.fullmatch(r"[A-Za-z0-9_-]+", str(site.get("project_id") or "")):
        raise SiteError(f"{path} 的 project_id 不正確")
    if "url" in site and not re.fullmatch(r"https://[A-Za-z0-9.-]+/?", str(site["url"])):
        raise SiteError(f"{path} 的 url 不正確")
    return site


def _has_history(folder: Path) -> bool:
    """folder 自己是至少有一個 commit 的 git repo。"""
    if not (folder / ".git").exists():
        return False
    try:
        return subprocess.run(["git", "-C", str(folder), "rev-parse", "--verify", "-q", "HEAD"],
                              capture_output=True).returncode == 0
    except FileNotFoundError:
        raise SiteError("需要 git")


def checkout_dir(page_dir: Path) -> Path:
    base = page_dir / ".site" / "checkout"
    reopened = base / ".sites-checkout"  # 官方工具在空資料夾取回專案時放這裡
    return reopened if _has_history(reopened) else base


def _remove(path: Path) -> None:
    def retry(func, name, _error):
        os.chmod(name, stat.S_IWRITE)  # git 物件是唯讀的，Windows 不讓直接刪
        func(name)

    shutil.rmtree(path, onerror=retry)


def pack(page_dir: Path) -> Path:
    """把 page_dir/review.html 包進 .site/checkout，回傳該資料夾。"""
    review = page_dir / "review.html"
    if not review.is_file():
        raise SiteError(f"找不到 {review}，請先執行 build.py")
    page = review.read_bytes().decode("utf-8")
    adapter = (HOSTING / "adapter.js").read_text(encoding="utf-8")
    page = page.replace("<head>", f"<head><script>{adapter}</script>", 1)
    worker = (HOSTING / "worker.js").read_text(encoding="utf-8")
    worker = worker.replace('/*__PAGE__*/""', json.dumps(page), 1)

    out = checkout_dir(page_dir)
    _write(page_dir / ".site" / ".gitignore", "*\n")  # checkout 自己是 git repo，不進專案的 repo
    _write(out / "dist" / "server" / "index.js", worker)
    shutil.copytree(HOSTING / "drizzle", out / "drizzle", dirs_exist_ok=True)
    manifest = {"d1": "DB", "r2": None}
    project_id = load_site(page_dir).get("project_id")
    if project_id:
        manifest = {"project_id": project_id, **manifest}
    _write(out / ".openai" / "hosting.json", json.dumps(manifest, indent=2) + "\n")
    return out


# ---------- 固定步驟（在 Codex 的 exec 工具執行的 JavaScript）----------

def find_plugin(codex_home: Path) -> Path:
    """已安裝的 Sites plugin 中版本最新的一份。"""
    base = codex_home / "plugins" / "cache" / "openai-curated-remote" / "sites"
    found = [p.parent.parent for p in base.glob("*/scripts/site-workflow.mjs")
             if re.fullmatch(r"\d+(\.\d+)*", p.parent.parent.name)]
    if not found:
        raise SiteError("找不到 Codex 的 Sites plugin；請改用本機檔（把 review.html 交給填寫者）")
    return max(found, key=lambda p: [int(n) for n in p.name.split(".")])


def _command(args: list, windows: bool) -> str:
    args = [str(a) for a in args]
    if windows:  # PowerShell：單引號字串，內含的單引號寫兩次
        return " ".join("'" + a.replace("'", "''") + "'" if re.search(r"[^\w.:/\\-]", a) else a for a in args)
    return shlex.join(args)


def _js(value) -> str:
    return json.dumps(value, ensure_ascii=True)


def _self(page_dir: Path) -> list:
    return ["uv", "run", "--no-project", "python", "-I", Path(__file__).resolve(), page_dir.resolve()]


def _page_info(page_dir: Path) -> dict:
    """review.html 內嵌資料的 page 欄位。"""
    found = re.search(r'<script id="rp-data" type="application/json">(.*?)</script>',
                      (page_dir / "review.html").read_text(encoding="utf-8"), re.S)
    if not found:
        raise SiteError("review.html 不是 build.py 產生的頁面")
    return json.loads(found[1])["page"]


def _slug(page_id: str) -> str:
    words = "-".join(re.findall(r"[a-z0-9]+", page_id.lower()))[:40].strip("-")
    if not words[:1].isalpha():
        words = ("reply-" + words).strip("-")
    return f"{words}-{secrets.token_hex(2)}"  # 網址名稱不能和別人的重複


_RUN = """// @exec: {"yield_time_ms":120000}
const run=(cmd,workdir,tty)=>tools.exec_command({cmd,workdir,tty,yield_time_ms:tty?1500:30000,max_output_tokens:2000,sandbox_permissions:"require_escalated",justification:"執行回覆頁的 Sites 步驟（只動這一頁自己的私人網站）？"});
"""

_SAVE = """const keep=async(option)=>{
let r=await run(save+option,work,false),out=r.output;
for(let i=0;r.session_id&&i<12;i++){r=await tools.write_stdin({session_id:r.session_id,chars:"",yield_time_ms:10000,max_output_tokens:2000});out+=r.output;}
return r.exit_code===0?"":"沒有存進 site.json："+out+"\\n先執行這一行，成功後重新執行 site_pack.py 取得新步驟；不要重跑這一段：\\n"+save+option;};
"""

_CREATE = """const made=await tools.mcp__codex_apps__sites_create_site({slug:%(slug)s,title:%(title)s,creation_intent:"user_requested"});
const id=made.structuredContent?.id;
if(!/^[\\w-]+$/.test(id||"")){text("建站失敗："+(made.structuredContent?"沒有 id":JSON.stringify(made.content)));exit();}
const lost=await keep(" --project-id "+id);
if(lost){text("已建站 "+id+"，但"+lost);exit();}
"""

_FLOW = """const credential=(await tools.mcp__codex_apps__sites_create_source_repository_write_credential({project_id:id})).structuredContent;
if(!credential){text("拿不到寫入權限");exit();}
const p=await run(flow,work,true);
if(!p.session_id){text(p.output);exit();}
let o=await tools.write_stdin({session_id:p.session_id,chars:JSON.stringify(%(payload)s)+"\\n",yield_time_ms:30000,max_output_tokens:4000});
let out=o.output;
for(let i=0;o.session_id&&i<20;i++){o=await tools.write_stdin({session_id:p.session_id,chars:"",yield_time_ms:10000,max_output_tokens:4000});out+=o.output;}
const sha=(out.match(/"commit_sha":"([0-9a-f]{40})"/)||[])[1];
if(!sha&&out.includes("requires an empty checkout")){text(await keep(" --pushed")||"遠端已經有網站專案，請再執行一次 site_pack.py 取回");exit();}
if(!sha){text(out.slice(-1500));exit();}
"""

_DEPLOY = """let d=(await tools.mcp__codex_apps__sites_save_version_and_deploy_private({project_id:id,commit_sha:sha,archive:archivePath}));
if(!d.structuredContent){text(JSON.stringify(d.content));exit();}
d=d.structuredContent;
const dep=d.id;
for(let i=0;i<20&&["pending","building","publishing"].includes(d.status);i++){await new Promise(r=>setTimeout(r,3000));d=(await tools.mcp__codex_apps__sites_get_deployment_status({project_id:id,deployment_id:dep})).structuredContent;}
text(JSON.stringify({status:d.status,url:d.url,failure:d.failure_message}));
if(d.status==="succeeded"){const lost=/^https:\\/\\/[A-Za-z0-9.-]+\\/?$/.test(d.url||"")?await keep(" --url "+d.url):"網址格式不符，沒有記錄";if(lost)text("已發布（succeeded），但"+lost);}
"""


def steps(page_dir: Path, plugin_root: Path, windows: bool) -> str:
    """發布這一頁要執行的一格。pack() 之後呼叫。"""
    site = load_site(page_dir)
    work = checkout_dir(page_dir)
    # 換過電腦、刪過 .site 或上次取回中斷：官方工具要先在空資料夾取回原本的 git 歷史
    reopen = bool(site.get("url") or site.get("pushed")) and not _has_history(work)
    if reopen and work.exists():
        _remove(work)
    work.mkdir(parents=True, exist_ok=True)

    flow = _command(["node", plugin_root / "scripts" / "site-workflow.mjs", "--project-id"], windows) + " "
    if windows:  # PATH 上的 GNU tar 會把 C: 當成遠端主機
        flow = "$env:TAR_OPTIONS='--force-local'; " + flow
    code = (_RUN + f"const work={_js(str(work.resolve()))};\nconst save={_js(_command(_self(page_dir), windows))};\n"
            + _SAVE)
    if site:
        code += f"const id={_js(site['project_id'])};\n"
    else:
        page = _page_info(page_dir)
        code += _CREATE % {"slug": _js(_slug(page["id"])), "title": _js(page["title"])}
    code += f"const flow={_js(flow)}+id;\n"
    if reopen:
        return (code + _FLOW % {"payload": "{credential}"}
                + 'text("已取回網站專案，請再執行一次 site_pack.py 取得發布步驟");\n')
    archive = Path(tempfile.gettempdir()).resolve() / f"reply-page-{secrets.token_hex(4)}.tar.gz"
    return (code + f"const archivePath={_js(str(archive))};\n"
            + _FLOW % {"payload": "{credential,commands:[],archivePath}"} + _DEPLOY)


def pull_steps(project_id: str, round_: int, page_dir: Path, windows: bool) -> str:
    """把第 round_ 輪回覆存成 .site/r<n>.jsonl 的一格。權杖只送到平台回報的網址，不用 site.json 的。"""
    folder = (page_dir / ".site").resolve()
    pull = Path(__file__).resolve().parent / "site_pull.cjs"
    node = _command(["node", pull], windows)
    out = _command([folder / f"r{round_}.jsonl"], windows)
    return (_RUN + f"""const s=(await tools.mcp__codex_apps__sites_get_site({{project_id:{_js(project_id)}}})).structuredContent;
if(!s?.siwc_bypass_bearer_token){{text("拿不到讀取權限");exit();}}
const live=(s.current_live_url||"").replace(/\\/$/,"");
if(!/^https:\\/\\/[A-Za-z0-9.-]+$/.test(live)){{text("平台沒有回報可用的網址");exit();}}
const p=await run({_js(node + " ")}+live+{_js(f"/api/r{round_}.jsonl " + out)},{_js(str(folder))},true);
if(!p.session_id){{text(p.output);exit();}}
const r=await tools.write_stdin({{session_id:p.session_id,chars:s.siwc_bypass_bearer_token+"\\n",yield_time_ms:20000,max_output_tokens:1000}});
text(r.output);
""")


def _update(page_dir: Path, project_id: str | None, url: str | None, pushed: bool) -> None:
    site = load_site(page_dir)
    if project_id:
        if site and site["project_id"] != project_id:
            raise SiteError(f"site.json 已經記著另一個網站（{site['project_id']}），沒有改動")
        site["project_id"] = project_id
    if not site:
        raise SiteError("還沒有 project_id")
    if url:
        site["url"] = url
    if pushed:
        site["pushed"] = True
    _write(page_dir / "site.json", json.dumps(site, indent=2) + "\n")
    pack(page_dir)


def main(argv=None) -> int:
    sys.stdout.reconfigure(encoding="utf-8")
    sys.stderr.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser(description="打包回覆頁並印出 Sites 的發布或讀回步驟")
    ap.add_argument("page_dir", type=Path)
    ap.add_argument("--pull", type=int, metavar="N", help="印出讀回第 N 輪的步驟")
    ap.add_argument("--project-id", help="記下網站代號（由步驟自動呼叫）")
    ap.add_argument("--url", help="記下網址（由步驟自動呼叫）")
    ap.add_argument("--pushed", action="store_true", help="記下遠端已有網站專案（由步驟自動呼叫）")
    a = ap.parse_args(argv)
    windows = os.name == "nt"
    try:
        if a.project_id or a.url or a.pushed:
            _update(a.page_dir, a.project_id, a.url, a.pushed)
            return 0
        if a.pull is not None:
            site = load_site(a.page_dir)
            if not site.get("url"):
                raise SiteError("這一頁還沒發布過（site.json 沒有網址）")
            (a.page_dir / ".site").mkdir(exist_ok=True)
            _write(a.page_dir / ".site" / ".gitignore", "*\n")
            print(pull_steps(site["project_id"], a.pull, a.page_dir, windows))
            after = ["uv", "run", "--no-project", "python", "-I", Path(__file__).resolve().parent / "readback.py",
                     a.page_dir, a.page_dir / ".site" / f"r{a.pull}.jsonl", "--round", a.pull]
            print("// 成功後執行：" + _command(after, windows))
            return 0
        plugin = find_plugin(Path(os.environ.get("CODEX_HOME") or Path.home() / ".codex"))
        pack(a.page_dir)
        print(steps(a.page_dir, plugin, windows))
    except (OSError, SiteError) as e:
        print(f"錯誤：{e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
