// 從 stdin 收存取權杖，把 Site 的回覆原樣存檔；權杖不印出、不寫檔。
// 用法：node site_pull.cjs <網址> <輸出檔>（印出 READY 後再送權杖）
const fs = require("fs");
const [url, out] = process.argv.slice(2);

if (process.stdin.isTTY) process.stdin.setRawMode(true);  // 終端機不回顯，也不受單行長度限制
process.stdout.write("READY\n");
process.stdin.once("data", async (chunk) => {
  process.stdin.pause();
  try {
    const token = chunk.toString("utf8").trim();
    const r = await fetch(url, { headers: { "OAI-Sites-Authorization": "Bearer " + token }, redirect: "error" });
    const body = Buffer.from(await r.arrayBuffer());
    if (r.ok) fs.writeFileSync(out, body);
    else process.exitCode = 1;
    console.log(JSON.stringify({ status: r.status, bytes: body.length, lines: body.toString("utf8").split("\n").filter(Boolean).length }));
  } catch (e) {
    process.exitCode = 1;
    console.log(JSON.stringify({ error: e.cause ? String(e.cause.code || e.cause.message) : e.name }));
  }
});
