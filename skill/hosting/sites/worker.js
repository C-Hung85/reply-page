// 回覆頁的最小後端：給頁面、存回覆、讓 agent 讀回。站台必須保持私人，存取控制由託管平台負責。
const PAGE = /*__PAGE__*/"";
const MAX_BODY = 64 * 1024;

const json = (body, status = 200) => new Response(JSON.stringify(body), {
  status, headers: { "content-type": "application/json; charset=utf-8", "cache-control": "no-store" },
});

// 頁面只看得到雜湊後的代號，不會拿到平台的使用者 ID
async function viewer(request) {
  const id = request.headers.get("oai-authenticated-user-id");
  if (!id) return "";
  const sum = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(id));
  return [...new Uint8Array(sum)].slice(0, 8).map((b) => b.toString(16).padStart(2, "0")).join("");
}

// 登入者的全名；沒有就空字串。不用 email：回覆會存進 repo
function viewerName(request) {
  const raw = request.headers.get("oai-authenticated-user-full-name") || "";
  if (request.headers.get("oai-authenticated-user-full-name-encoding") !== "percent-encoded-utf-8") return raw;
  try { return decodeURIComponent(raw); } catch { return ""; }
}

async function list(env, round) {
  const { results } = await env.DB.prepare("SELECT id, data FROM replies WHERE round = ? ORDER BY id").bind(round).all();
  return results.map((r) => ({ id: r.id, data: JSON.parse(r.data) }));
}

export default {
  async fetch(request, env) {
    const url = new URL(request.url);
    if (request.method === "GET" && url.pathname === "/") {
      return new Response(PAGE, { headers: { "content-type": "text/html; charset=utf-8", "cache-control": "no-store" } });
    }
    if (request.method === "GET" && url.pathname === "/api/me") return json({ id: await viewer(request) });

    const m = url.pathname.match(/^\/api\/(r[1-9][0-9]{0,5})(?:\/([^/]+)|(\.jsonl))?$/);
    if (!m) return json({ error: "not found" }, 404);
    const [, round, rawId, jsonl] = m;

    if (request.method === "GET" && !rawId) {
      const docs = await list(env, round);
      // 一行一份文件，和 readback.py 讀的 db 匯出同格式
      if (jsonl) return new Response(docs.map((d) => JSON.stringify({ ...d, source: "server" }) + "\n").join(""), { headers: { "content-type": "application/x-ndjson; charset=utf-8", "cache-control": "no-store" } });
      return json({ docs });
    }
    if (request.method === "PUT" && rawId) {
      if (request.headers.get("origin") !== url.origin) return json({ error: "bad origin" }, 403);
      const me = await viewer(request);
      let id;
      try { id = decodeURIComponent(rawId); } catch { return json({ error: "bad id" }, 400); }
      // 只能寫自己的文件
      if (!me || id.length > 300 || !id.endsWith("~" + me)) return json({ error: "not yours" }, 403);
      const raw = await request.arrayBuffer();
      if (raw.byteLength > MAX_BODY) return json({ error: "too large" }, 413);
      let data;
      try { data = JSON.parse(new TextDecoder().decode(raw)); } catch { return json({ error: "bad json" }, 400); }
      if (!data || typeof data !== "object" || Array.isArray(data)) return json({ error: "bad data" }, 400);
      data.respondent_id = me;
      if (typeof data.by !== "string" || !data.by.trim()) data.by = viewerName(request);
      await env.DB.prepare(
        "INSERT INTO replies (round, id, data, updated_at) VALUES (?, ?, ?, ?) " +
        "ON CONFLICT(round, id) DO UPDATE SET data = excluded.data, updated_at = excluded.updated_at"
      ).bind(round, id, JSON.stringify(data), new Date().toISOString()).run();
      return json({ ok: true });
    }
    return json({ error: "method not allowed" }, 405);
  },
};
