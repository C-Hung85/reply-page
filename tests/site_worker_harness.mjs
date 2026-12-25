// 在本機執行打包好的 Worker：node:sqlite 當 D1，x-test-* 標頭轉成託管平台的登入標頭。
// 用法：node site_worker_harness.mjs <checkout>；聽在隨機的 port，印出一行 port。
import fs from "node:fs";
import http from "node:http";
import path from "node:path";
import { DatabaseSync } from "node:sqlite";

const checkout = process.argv[2];
const sql = new DatabaseSync(":memory:");
for (const f of fs.readdirSync(path.join(checkout, "drizzle")).filter((f) => f.endsWith(".sql")).sort()) {
  sql.exec(fs.readFileSync(path.join(checkout, "drizzle", f), "utf8"));
}
const DB = {
  prepare: (q) => ({
    bind: (...a) => ({
      all: async () => ({ results: sql.prepare(q).all(...a) }),
      run: async () => sql.prepare(q).run(...a),
    }),
  }),
};
const source = fs.readFileSync(path.join(checkout, "dist/server/index.js"), "utf8");
const worker = (await import("data:text/javascript;base64," + Buffer.from(source).toString("base64"))).default;

const PLATFORM = {
  "x-test-user": "oai-authenticated-user-id",
  "x-test-email": "oai-authenticated-user-email",
  "x-test-name": "oai-authenticated-user-full-name",
};
const server = http.createServer(async (req, res) => {
  const body = [];
  for await (const c of req) body.push(c);
  const headers = new Headers(req.headers);
  for (const [from, to] of Object.entries(PLATFORM)) if (req.headers[from]) headers.set(to, req.headers[from]);
  if (req.headers["x-test-name"]) headers.set("oai-authenticated-user-full-name-encoding", "percent-encoded-utf-8");
  const url = `http://127.0.0.1:${server.address().port}${req.url}`;
  const r = await worker.fetch(new Request(url, { method: req.method, headers, body: body.length ? Buffer.concat(body) : undefined }), { DB });
  res.writeHead(r.status, Object.fromEntries(r.headers));
  res.end(Buffer.from(await r.arrayBuffer()));
});
server.listen(0, "127.0.0.1", () => console.log(server.address().port));
