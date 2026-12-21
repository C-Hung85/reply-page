// 假的 window.claude：只模擬 Artifact 平台實際提供的介面。
// 用法：先 add_init_script("window.__FAKE_CONFIG = {...}")，再 add_init_script(path=本檔)。
// 設定（__FAKE_CONFIG）：
//   useDelay   use() 解析前的延遲毫秒（預設 0）
//   dbNull     use("db") 解析為 null
//   userNull   use("user") 解析為 null
//   userId     user.id() 回傳的值（預設 "u-me"）
//   ackDelay   set()/delete() 確認前的延遲毫秒
//   ackHold    true 時 set()/delete() 一直不確認，直到 __fake.releaseAcks()
//   failSets   true 時 set()/delete() 一律 reject
//   fromCache  true 時每個 snapshot 的 metadata.fromCache 為 true
//   hasPendingWrites  snapshot.metadata.hasPendingWrites（可在測試中改 __fake.cfg）
//   manualSnapshots   true 時不自動送 snapshot，由 __fake.emitCache / emitServer 手動送
//   snapError  true 時 onSnapshot 呼叫錯誤回呼而不是送 snapshot
//   docs       預先放入的文件 { "r1/<docId>": {...} }
// 測試用的控制與紀錄在 window.__fake。
// __fake.idle()：沒有進行中的寫入、也沒有排定但還沒送出的 snapshot（ackHold 擋住的寫入也算進行中）。
//   snapshot 回呼與頁面的處理在同一個工作內完成，所以 idle() 為 true 時頁面已處理完所有已送出的 snapshot。
(function () {
  var cfg = window.__FAKE_CONFIG || {};
  var docs = {};          // "col/id" -> 內容
  var listeners = {};     // col -> [{cb, err}]
  var held = [];
  var busy = {};          // "col/id" -> 進行中的寫入數
  var pending = 0;        // 進行中的寫入數＋排定但還沒送出的 snapshot 數
  var fake = window.__fake = {
    cfg: cfg,
    docs: docs,
    sets: [],             // 每次 set/delete 的紀錄
    violations: 0,        // 同一份文件同時有兩個寫入在進行的次數
    useCalls: [],
    releaseAcks: function () { var h = held; held = []; cfg.ackHold = false; h.forEach(function (f) { f(); }); },
    seed: function (path, obj) { docs[path] = JSON.parse(JSON.stringify(obj)); notify(path.split("/")[0]); },
    snapshots: 0,
    idle: function () { return pending === 0; },
    // 手動送一個 fromCache 的 snapshot；map 是 { "col/id": 內容 }，不改動假資料庫
    emitCache: function (col, map) {
      (listeners[col] || []).forEach(function (l) { l.cb(snapshot(col, map, true)); });
    },
    // 手動送目前資料庫內容的伺服器 snapshot
    emitServer: function (col) {
      (listeners[col] || []).forEach(function (l) { l.cb(snapshot(col)); });
    }
  };
  Object.keys(cfg.docs || {}).forEach(function (p) { docs[p] = JSON.parse(JSON.stringify(cfg.docs[p])); });

  function freeze(o) {
    if (o && typeof o === "object") { Object.keys(o).forEach(function (k) { freeze(o[k]); }); Object.freeze(o); }
    return o;
  }
  function snapshot(col, src, cache) {
    src = src || docs;
    var list = Object.keys(src).filter(function (p) { return p.indexOf(col + "/") === 0; }).map(function (p) {
      var id = p.slice(col.length + 1);
      return { id: id, data: function () { return freeze(JSON.parse(JSON.stringify(src[p]))); } };
    });
    return { docs: list, size: list.length, empty: list.length === 0, metadata: { fromCache: !!(cache || cfg.fromCache), hasPendingWrites: !!cfg.hasPendingWrites } };
  }
  function notify(col) {
    if (cfg.manualSnapshots) return;
    (listeners[col] || []).forEach(function (l) {
      pending++;
      setTimeout(function () { pending--; fake.snapshots++; l.cb(snapshot(col)); }, 0);
    });
  }
  function write(path, apply) {
    return new Promise(function (resolve, reject) {
      busy[path] = (busy[path] || 0) + 1;
      pending++;
      if (busy[path] > 1) fake.violations++;
      function finish() {
        busy[path]--;
        pending--;
        if (cfg.failSets) { reject(new Error("fake write failed")); return; }
        apply();
        notify(path.split("/")[0]);
        resolve();
      }
      if (cfg.ackHold) held.push(finish);
      else setTimeout(finish, cfg.ackDelay || 0);
    });
  }
  var db = Object.freeze({
    collection: function (col) {
      return {
        onSnapshot: function (cb, err) {
          var l = { cb: cb, err: err };
          (listeners[col] = listeners[col] || []).push(l);
          if (cfg.snapError) setTimeout(function () { if (err) err(new Error("fake snapshot error")); }, 0);
          else if (!cfg.manualSnapshots) {
            pending++;
            setTimeout(function () { pending--; fake.snapshots++; cb(snapshot(col)); }, 0);
          }
          return function () { listeners[col] = listeners[col].filter(function (x) { return x !== l; }); };
        }
      };
    },
    doc: function (path) {
      return {
        set: function (obj) {
          var copy = JSON.parse(JSON.stringify(obj));
          fake.sets.push({ op: "set", path: path, data: copy });
          return write(path, function () { docs[path] = copy; });
        },
        delete: function () {
          fake.sets.push({ op: "delete", path: path });
          return write(path, function () { delete docs[path]; });
        }
      };
    }
  });
  var user = Object.freeze({
    id: function () { return Promise.resolve(cfg.userId || "u-me"); },
    me: function () { return Promise.resolve({ id: cfg.userId || "u-me" }); }
  });
  window.claude = Object.freeze({
    use: function (name) {
      fake.useCalls.push(name);
      return new Promise(function (resolve) {
        setTimeout(function () {
          if (name === "db") resolve(cfg.dbNull ? null : db);
          else if (name === "user") resolve(cfg.userNull ? null : user);
          else resolve(null);
        }, cfg.useDelay || 0);
      });
    }
  });
})();
