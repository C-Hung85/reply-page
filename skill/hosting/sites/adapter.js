// 在託管頁面上提供回覆頁需要的 db 與 user 介面（和 template.html 使用的 window.claude.use 同形狀），
// 資料走同源的 /api。沒有即時推送，改成定時重讀，寫入後立刻重讀。
(function () {
  var POLL = 5000, TIMEOUT = 30000, RETRY = [1000, 3000];
  function call(method, path, body) {
    return fetch("/api/" + path, {
      method: method, credentials: "same-origin", cache: "no-store",
      signal: window.AbortSignal && AbortSignal.timeout ? AbortSignal.timeout(TIMEOUT) : undefined,
      headers: body ? { "content-type": "application/json" } : {},
      body: body ? JSON.stringify(body) : undefined
    }).then(function (r) {
      if (!r.ok) throw new Error("HTTP " + r.status);
      return r.json();
    });
  }

  // 登入者代號。查不到就重試；最後仍沒有時 resolve 成空字串
  var identity = null;
  function me() {
    function attempt(n) {
      return call("GET", "me").then(function (r) { return r.id || ""; }, function () {
        if (n >= RETRY.length) return "";
        return new Promise(function (res) { setTimeout(res, RETRY[n]); }).then(function () { return attempt(n + 1); });
      });
    }
    return identity || (identity = attempt(0));
  }

  var refreshers = {};
  function refresh(col) { (refreshers[col] || []).forEach(function (f) { f(true); }); }
  var db = {
    collection: function (col) {
      return {
        onSnapshot: function (cb, fail) {
          var busy = false, outdated = false, shown = null, failures = 0;
          // 同時只有一個讀取；written：剛寫入，進行中的讀取可能是舊資料，結束後重讀
          function load(written) {
            if (busy) { outdated = outdated || written === true; return; }
            busy = true;
            call("GET", col).then(function (res) {
              failures = 0;
              if (outdated) return;
              var text = JSON.stringify(res.docs);
              if (text === shown) return;  // 沒有變動就不通知，頁面不用重畫
              shown = text;
              cb({
                docs: res.docs.map(function (d) { return { id: d.id, data: function () { return d.data; } }; }),
                metadata: { fromCache: false, hasPendingWrites: false }
              });
            }, function (e) {
              // 第一次就失敗、或連續兩次失敗才通知；之後恢復時一定再通知一次
              if (shown === null || ++failures >= 2) { shown = null; if (fail) fail(e); }
            }).then(function () {
              busy = false;
              if (outdated) { outdated = false; load(); }
            });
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
      // 不知道是誰就不能存：讓頁面顯示連不上雲端，不要看起來像已經存好
      if (name === "db") return me().then(function (id) { return id ? db : null; });
      if (name === "user") return Promise.resolve({ id: me });
      return Promise.resolve(null);
    }
  };
})();
