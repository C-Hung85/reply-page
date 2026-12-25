// 在託管頁面上提供回覆頁需要的 db 與 user 介面（和 template.html 使用的 window.claude.use 同形狀），
// 資料走同源的 /api。沒有即時推送，改成定時重讀，寫入後立刻重讀。
(function () {
  var POLL = 5000;
  function call(method, path, body) {
    return fetch("/api/" + path, {
      method: method, credentials: "same-origin", cache: "no-store",
      headers: body ? { "content-type": "application/json" } : {},
      body: body ? JSON.stringify(body) : undefined
    }).then(function (r) {
      if (!r.ok) throw new Error("HTTP " + r.status);
      return r.json();
    });
  }
  var refreshers = {};
  function refresh(col) { (refreshers[col] || []).forEach(function (f) { f(); }); }
  var db = {
    collection: function (col) {
      return {
        onSnapshot: function (cb, fail) {
          var latest = 0, delivered = false;
          function load() {
            var n = ++latest;
            call("GET", col).then(function (res) {
              if (n !== latest) return;  // 較舊的回應不蓋掉較新的
              delivered = true;
              cb({
                docs: res.docs.map(function (d) { return { id: d.id, data: function () { return d.data; } }; }),
                metadata: { fromCache: false, hasPendingWrites: false }
              });
            }, function (e) { if (n === latest && !delivered && fail) fail(e); });
          }
          (refreshers[col] = refreshers[col] || []).push(load);
          load();
          setInterval(function () { if (!document.hidden) load(); }, POLL);
          document.addEventListener("visibilitychange", function () { if (!document.hidden) load(); });
        }
      };
    },
    doc: function (path) {
      var col = path.split("/")[0], id = path.slice(col.length + 1);
      return {
        set: function (body) {
          return call("PUT", col + "/" + encodeURIComponent(id), body).then(function () { refresh(col); });
        }
      };
    }
  };
  window.claude = {
    use: function (name) {
      if (name === "db") return Promise.resolve(db);
      if (name === "user") return Promise.resolve({ id: function () { return call("GET", "me").then(function (r) { return r.id; }); } });
      return Promise.resolve(null);
    }
  };
})();
