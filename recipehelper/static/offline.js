/* Offline use (read only): registers the service worker, keeps the pages fresh, and says so when
   the app's own server can't be reached. Nothing here stores or sends changes. */
(function () {
  "use strict";
  var reachable = true, bar = null, timer = null;

  function ping() {
    var ctl = "AbortController" in window ? new AbortController() : null;
    var t = setTimeout(function () { if (ctl) { ctl.abort(); } }, 5000);
    return fetch("/healthz", { cache: "no-store", credentials: "same-origin", signal: ctl ? ctl.signal : undefined })
      .then(function (r) { clearTimeout(t); return r.status < 500 || r.status === 503; },
            function () { clearTimeout(t); return false; });
  }

  function showBar(on) {
    if (on && !bar) {
      bar = document.createElement("div");
      bar.className = "offline-bar";
      bar.setAttribute("role", "status");
      bar.textContent = "Can't reach the app right now. You're seeing what this device last kept. Changes need a connection.";
      document.body.insertBefore(bar, document.body.firstChild);
    } else if (!on && bar) {
      bar.remove(); bar = null;
    }
  }

  function check() {
    return ping().then(function (ok) {
      var was = reachable;
      reachable = ok;
      showBar(!ok);
      if (timer) { clearInterval(timer); timer = null; }
      if (!ok) { timer = setInterval(check, 30000); }
      if (ok && !was) { warm(); }
      return ok;
    });
  }

  // Forms: while the app can't be reached nothing is sent, and nothing claims to be saved.
  document.addEventListener("submit", function (ev) {
    if (!reachable || navigator.onLine === false) {
      ev.preventDefault();
      showBar(true);
      window.alert("You're offline, so this can't be saved. Your changes need a connection. What you typed is still on the page.");
    }
  }, true);

  var status = null;
  function say(text, cls) {
    if (!status) { return; }
    status.textContent = text;
    status.className = "offline-state " + (cls || "");
  }

  function warm() {
    if (!("serviceWorker" in navigator) || !window.isSecureContext) { return Promise.resolve(); }
    return navigator.serviceWorker.ready.then(function (reg) {
      var sw = navigator.serviceWorker.controller || reg.active;
      if (!sw) { return; }
      say("Offline: getting ready…", "busy");
      return new Promise(function (resolve) {
        var ch = new MessageChannel();
        ch.port1.onmessage = function (e) {
          var m = e.data || {};
          if (m.ok) {
            var when = new Date(m.at).toLocaleTimeString([], { hour: "numeric", minute: "2-digit" });
            say("Offline: Ready. " + m.pages + " pages kept on this device (refreshed " + when + ").", "ready");
          } else {
            say("Offline: not ready yet (" + (m.error || "unknown problem") + "). It tries again next time you open the app.", "bad");
          }
          resolve();
        };
        sw.postMessage({ type: "warm" }, [ch.port2]);
      });
    });
  }

  function start() {
    status = document.getElementById("offline-status");
    if (!("serviceWorker" in navigator)) {
      say("Offline: not available in this browser.", "bad");
    } else if (!window.isSecureContext) {
      say("Offline: needs the https address. This page was opened over plain http, which the phone won't keep for offline use. See the README.", "bad");
    } else {
      navigator.serviceWorker.register("/sw.js", { scope: "/" }).then(function () {
        return check().then(function (ok) { if (ok) { return warm(); } });
      }).catch(function () { say("Offline: couldn't be set up on this device.", "bad"); });
    }
    window.addEventListener("online", check);
    window.addEventListener("offline", check);
    document.addEventListener("visibilitychange", function () { if (!document.hidden) { check(); } });
  }

  if (document.readyState === "loading") { document.addEventListener("DOMContentLoaded", start); } else { start(); }
})();
