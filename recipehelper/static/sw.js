/* Recipe Helper: keeps a copy of the app and of the pages you have seen, so it opens with no
   connection. Read only: changes always need the app's server. The name below changes with every
   version or changed file, so devices never stay on an old copy. */
"use strict";
var CACHE = "__CACHE__";
var PREFIX = "rh-";
var WAIT_MS = 4000;          // give the server this long, then show the kept copy
var PAGE_LIMIT = 600;

// Never kept and never answered by this script: downloads, the checklist, undo, imports, backups.
var SKIP = /^\/(healthz|sw\.js|export\/|backups\/|import|history\/undo|checklist|test-checklist\.json|offline\/)|\/share\.(txt|json)$|\/(checked|delete|restore)$/;

function isAsset(url) { return url.pathname.indexOf("/static/") === 0 || url.pathname === "/manifest.webmanifest"; }

function fetchWithin(req, ms) {
  return new Promise(function (resolve, reject) {
    var done = false;
    var t = setTimeout(function () { if (!done) { done = true; reject(new Error("slow")); } }, ms);
    fetch(req).then(function (r) { if (!done) { done = true; clearTimeout(t); resolve(r); } },
                    function (e) { if (!done) { done = true; clearTimeout(t); reject(e); } });
  });
}

// A response is worth keeping only if it is a real page: 200, not redirected, HTML, no one-off notice.
function keepable(resp) {
  if (!resp || resp.status !== 200 || resp.redirected || resp.type !== "basic") { return Promise.resolve(false); }
  var ct = resp.headers.get("Content-Type") || "";
  if (ct.indexOf("text/html") !== 0) { return Promise.resolve(false); }
  return resp.clone().text().then(function (t) { return t.indexOf('class="notice"') < 0; });
}

self.addEventListener("install", function (ev) {
  // Fetch every file or none: a half-kept copy would open broken.
  ev.waitUntil(fetch("/offline/assets.json", { cache: "no-store" }).then(function (r) {
    if (!r.ok) { throw new Error("no asset list"); }
    return r.json();
  }).then(function (list) {
    return Promise.all(list.map(function (u) {
      return fetch(u, { cache: "reload" }).then(function (r) {
        var ct = r.headers.get("Content-Type") || "";
        if (!r.ok || ct.indexOf("text/html") === 0) { throw new Error("bad file " + u); }
        return [u, r];
      });
    }));
  }).then(function (pairs) {
    return caches.open(CACHE).then(function (c) {
      return Promise.all(pairs.map(function (p) { return c.put(p[0], p[1]); }));
    });
  }));
});

self.addEventListener("activate", function (ev) {
  ev.waitUntil(caches.keys().then(function (names) {
    var old = names.filter(function (n) { return n.indexOf(PREFIX) === 0 && n !== CACHE; });
    return caches.open(CACHE).then(function (fresh) {
      // Carry the pages we already had over, so the app still opens before the next refresh.
      return Promise.all(old.map(function (n) {
        return caches.open(n).then(function (oc) {
          return oc.keys().then(function (reqs) {
            return Promise.all(reqs.filter(function (r) { return r.url.indexOf("/static/") < 0; }).map(function (r) {
              return fresh.match(r).then(function (have) {
                return have ? null : oc.match(r).then(function (resp) { return resp && fresh.put(r, resp); });
              });
            }));
          });
        });
      })).then(function () { return Promise.all(old.map(function (n) { return caches.delete(n); })); });
    });
  }).then(function () { return self.clients.claim(); }));
});

function offlinePage(title, text, status) {
  var html = '<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">' +
    "<title>" + title + "</title><body style=\"font:16px system-ui;margin:2rem auto;max-width:32rem;padding:0 1rem\">" +
    "<h1>" + title + "</h1><p>" + text + "</p><p><a href=\"/\">Home</a> · <a href=\"/list\">List</a></p></body>";
  return new Response(html, { status: status, headers: { "Content-Type": "text/html; charset=utf-8" } });
}

self.addEventListener("fetch", function (ev) {
  var req = ev.request;
  var url = new URL(req.url);
  if (url.origin !== self.location.origin) { return; }
  if (req.method !== "GET") {
    // A form sent with no connection must never look saved.
    if (req.mode === "navigate") {
      ev.respondWith(fetch(req).catch(function () {
        return offlinePage("Couldn't save",
          "The app can't be reached, so nothing was changed. Changes need a connection. " +
          "Go back: what you typed is usually still there.", 503);
      }));
    }
    return;
  }
  if (SKIP.test(url.pathname)) { return; }

  if (isAsset(url)) {
    ev.respondWith(caches.open(CACHE).then(function (c) {
      return c.match(req).then(function (hit) { return hit || fetch(req); });
    }));
    return;
  }

  if (req.mode === "navigate" || (req.headers.get("Accept") || "").indexOf("text/html") >= 0) {
    ev.respondWith(fetchWithin(req, WAIT_MS).then(function (resp) {
      return keepable(resp).then(function (ok) {
        if (ok) { var copy = resp.clone(); ev.waitUntil(caches.open(CACHE).then(function (c) { return c.put(req, copy); })); }
        return resp;
      });
    }).catch(function () {
      return caches.open(CACHE).then(function (c) {
        return c.match(req).then(function (hit) {
          return hit || c.match(req, { ignoreSearch: true }).then(function (h2) {
            return h2 || offlinePage("Not kept on this device",
              "This page wasn't opened while you had a connection, so it isn't kept here. " +
              "Open it once with a connection and it will be.", 503);
          });
        });
      });
    }));
  }
});

// The page asks us to refresh the kept pages (after it opens, with a connection).
self.addEventListener("message", function (ev) {
  if (!ev.data || ev.data.type !== "warm") { return; }
  var port = ev.ports && ev.ports[0];
  function say(m) { if (port) { port.postMessage(m); } }
  ev.waitUntil(warm().then(function (n) { say({ ok: true, pages: n, at: Date.now() }); },
                           function (e) { say({ ok: false, error: String(e && e.message || e) }); }));
});

function warm() {
  return fetchWithin("/offline/pages.json", 8000).then(function (r) {
    if (!r.ok) { throw new Error("no page list"); }
    return r.json();
  }).then(function (urls) {
    urls = urls.slice(0, PAGE_LIMIT);
    return caches.open(CACHE).then(function (c) {
      var kept = 0, i = 0;
      function worker() {
        if (i >= urls.length) { return Promise.resolve(); }
        var u = urls[i++];
        return fetchWithin(u, 8000).then(function (resp) {
          return keepable(resp).then(function (ok) { if (ok) { kept++; return c.put(u, resp); } });
        }).catch(function () {}).then(worker);
      }
      return Promise.all([worker(), worker(), worker()]).then(function () { return kept; });
    });
  });
}
