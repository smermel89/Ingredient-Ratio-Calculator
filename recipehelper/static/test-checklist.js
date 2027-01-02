/*
 * test-checklist.js - the "Testing checklist" on an app's admin page.
 * Template copy: Homelab-control/templates/test-checklist.js
 * Never edit it inside an app. Change it here, then copy it again with
 *   bash tools/add-test-checklist.sh /path/to/app-repo
 *
 * A PERSON ticks every item (Scott, 2026-12-24). Nothing else may:
 *  - test-checklist.json only says WHAT to test. It has no "done" field,
 *    and validate() rejects a file that tries to carry one.
 *  - A result is saved only from a real tap or key press
 *    (event.isTrusted). A script calling .click() is ignored.
 *  - When a feature changes, raise that item's "rev" in the JSON. The old
 *    tick then shows as "Changed since you checked it" and counts as
 *    not tested until a person checks it again.
 *
 * Apps with the standard auth-gate.js: load this file after it. The gate
 * fires "authgate:settings" when an admin opens Settings, and this adds a
 * "Testing checklist" button there. Results are saved in Firestore at
 * users/{uid}/testing/checklist, which the standard rules already allow,
 * so each admin has their own ticks.
 *
 * Any other app (own sign-in, own backend): put it on the admin page with
 *   TestChecklist.mount(element, { store: { load, save }, by: email })
 *   load()          -> Promise of { itemId: entry }
 *   save(id, entry) -> Promise; entry is null when a tick is taken back
 */
(function () {
  "use strict";

  /* ---------- pure helpers (unit-tested under Node) ---------- */
  var STATE_KEYS = ["done", "passed", "pass", "checked", "verified", "result", "status", "tested"];

  // Returns a list of plain-language problems; empty means the file is fine.
  function validate(data) {
    if (!data || typeof data !== "object" || !Array.isArray(data.groups) || !data.groups.length) {
      return ['needs a "groups" list'];
    }
    var errors = [];
    var seen = {};
    data.groups.forEach(function (group, gi) {
      var where = "group " + (gi + 1);
      if (!group || typeof group.name !== "string" || !group.name.trim()) errors.push(where + ' needs a "name"');
      if (!group || !Array.isArray(group.items) || !group.items.length) {
        errors.push(where + ' needs an "items" list');
        return;
      }
      group.items.forEach(function (item, ii) {
        var at = where + ", item " + (ii + 1);
        if (!item || typeof item !== "object") { errors.push(at + " is not an object"); return; }
        if (typeof item.id !== "string" || !/^[a-z0-9][a-z0-9-]{0,59}$/.test(item.id)) {
          errors.push(at + ' needs an "id" of lowercase letters, digits and hyphens');
        } else if (Object.prototype.hasOwnProperty.call(seen, item.id)) {
          errors.push(at + ' repeats the id "' + item.id + '"');
        } else {
          seen[item.id] = true;
        }
        if (typeof item.test !== "string" || !item.test.trim()) errors.push(at + ' needs a "test" sentence');
        if (item.expect !== undefined && typeof item.expect !== "string") errors.push(at + ': "expect" must be text');
        if (item.rev !== undefined && !(Number.isInteger(item.rev) && item.rev >= 1)) {
          errors.push(at + ': "rev" must be a whole number, 1 or more');
        }
        STATE_KEYS.forEach(function (key) {
          if (key in item) errors.push(at + ' has "' + key + '": only a person can mark an item, in the app');
        });
      });
    });
    return errors;
  }

  // "todo" | "pass" | "problem" | "changed"
  function itemStatus(item, entry) {
    if (!entry || (entry.result !== "pass" && entry.result !== "problem")) return "todo";
    if ((entry.rev || 1) < (item.rev || 1)) return "changed";
    return entry.result;
  }

  function allItems(data) {
    return data.groups.reduce(function (out, group) { return out.concat(group.items); }, []);
  }

  function summarize(data, entries) {
    var out = { total: 0, pass: 0, problem: 0, left: 0 };
    allItems(data).forEach(function (item) {
      var status = itemStatus(item, entries[item.id]);
      out.total++;
      if (status === "pass") out.pass++;
      else if (status === "problem") out.problem++;
      else out.left++;
    });
    return out;
  }

  function problemsText(data, entries) {
    var lines = allItems(data).filter(function (item) {
      return itemStatus(item, entries[item.id]) === "problem";
    }).map(function (item) {
      var entry = entries[item.id];
      return "- " + item.test + (entry.note ? "\n  What happened: " + entry.note : "") +
        (entry.version ? "\n  Version: " + entry.version : "");
    });
    return "Problems found testing " + (data.app || "the app") + ":\n" + lines.join("\n");
  }

  var helpers = {
    validate: validate, itemStatus: itemStatus, summarize: summarize, problemsText: problemsText
  };
  if (typeof module !== "undefined" && module.exports) module.exports = helpers;
  if (typeof window === "undefined" || typeof document === "undefined") return;

  /* ---------- UI ---------- */
  // Colors come from the page (currentColor) so it fits any app's theme.
  var CSS =
    ".tcl{font:16px/1.45 system-ui,-apple-system,'Segoe UI',sans-serif;text-align:left}" +
    ".tcl *{box-sizing:border-box}" +
    ".tcl p{margin:0 0 10px}" +
    ".tcl h3{font-size:16px;margin:20px 0 2px}" +
    ".tcl-bar{height:8px;border-radius:9px;background:rgba(128,140,170,.3);overflow:hidden;margin:0 0 12px}" +
    ".tcl-bar span{display:block;height:100%;background:#22a86b}" +
    ".tcl-tools{display:flex;flex-wrap:wrap;gap:8px}" +
    ".tcl button{min-height:44px;width:auto;margin:0;padding:8px 14px;border-radius:11px;border:1px solid rgba(128,140,170,.6);" +
    "background:transparent;color:inherit;font:600 15px system-ui,-apple-system,sans-serif;cursor:pointer}" +
    ".tcl button[aria-pressed=true]{background:rgba(128,140,170,.28)}" +
    ".tcl button:disabled{opacity:.5}" +
    ".tcl-item{display:flex;gap:12px;padding:12px 0;border-top:1px solid rgba(128,140,170,.3)}" +
    ".tcl .tcl-tick{flex:0 0 44px;width:44px;height:44px;padding:0;font-size:22px;line-height:1}" +
    ".tcl .tcl-tick[aria-checked=true]{background:#22a86b;border-color:#22a86b;color:#fff}" +
    ".tcl-main{flex:1;min-width:0;overflow-wrap:anywhere}" +
    ".tcl-sub{opacity:.78;font-size:14px;margin-top:3px}" +
    ".tcl-flag{font-weight:700}" +
    ".tcl .tcl-problem{min-height:44px;padding:4px 0;border:0;text-decoration:underline;font-size:14px}" +
    ".tcl textarea{display:block;width:100%;min-height:80px;margin:8px 0;padding:10px;border-radius:11px;" +
    "border:1px solid rgba(128,140,170,.6);background:transparent;color:inherit;font:16px/1.4 system-ui,sans-serif}" +
    ".tcl-page{position:fixed;inset:0;z-index:100000;overflow:auto;background:#0f1530;color:#f2f4ff;" +
    "padding:calc(18px + env(safe-area-inset-top)) 18px calc(40px + env(safe-area-inset-bottom))}" +
    ".tcl-page-in{max-width:680px;margin:0 auto}" +
    ".tcl-head{display:flex;justify-content:space-between;align-items:center;gap:12px;margin-bottom:12px}" +
    ".tcl-head h2{font-size:22px;margin:0}";

  function addStyle() {
    if (document.getElementById("tcl-style")) return;
    var style = document.createElement("style");
    style.id = "tcl-style";
    style.textContent = CSS;
    document.head.appendChild(style);
  }
  function el(tag, cls, text) {
    var node = document.createElement(tag);
    if (cls) node.className = cls;
    if (text != null) node.textContent = text;
    return node;
  }
  function button(cls, text, onTap) {
    var node = el("button", cls, text);
    node.type = "button";
    node.addEventListener("click", function (event) {
      if (event.isTrusted) onTap(); // people only, never a script
    });
    return node;
  }
  function errText(err) { return String((err && (err.message || err.code)) || err); }

  function loadList() {
    return fetch("test-checklist.json", { cache: "no-cache" }).then(function (res) {
      if (!res.ok) throw new Error("test-checklist.json is missing (" + res.status + ")");
      return res.json().catch(function () { throw new Error("test-checklist.json is missing or not valid JSON"); });
    }).then(function (data) {
      var errors = validate(data);
      if (errors.length) throw new Error("test-checklist.json: " + errors[0]);
      return data;
    });
  }

  function mount(root, opts) {
    addStyle();
    root.classList.add("tcl");
    root.replaceChildren(el("p", null, "Loading the checklist…"));
    return Promise.all([loadList(), opts.store.load()]).then(function (res) {
      show(root, opts, res[0], res[1] || {});
    }).catch(function (err) {
      root.replaceChildren(el("p", null, "Couldn't load the testing checklist: " + errText(err)));
    });
  }

  function show(root, opts, data, entries) {
    var onlyLeft = true;
    var noteFor = null;   // item whose "problem" box is open
    var draft = "";       // what's typed in that box, kept across redraws
    var busy = null;      // item being saved
    var message = "";

    function save(item, result, note) {
      var before = entries[item.id];
      var entry = result ? {
        result: result, note: note || "", rev: item.rev || 1,
        version: opts.version || data.version || "",
        by: opts.by || "", at: new Date().toISOString()
      } : null;
      busy = item.id;
      message = "";
      if (entry) entries[item.id] = entry; else delete entries[item.id];
      render();
      Promise.resolve().then(function () { return opts.store.save(item.id, entry); }).then(function () {
        if (noteFor === item.id) noteFor = null;
      }, function (err) {
        if (before) entries[item.id] = before; else delete entries[item.id];
        message = "Not saved: " + errText(err);
      }).then(function () { busy = null; render(); });
    }

    function row(item) {
      var entry = entries[item.id];
      var status = itemStatus(item, entry);
      var line = el("div", "tcl-item");
      line.dataset.item = item.id;
      var tick = button("tcl-tick", status === "pass" ? "✓" : "", function () {
        save(item, status === "pass" ? null : "pass");
      });
      tick.setAttribute("role", "checkbox");
      tick.setAttribute("aria-checked", String(status === "pass"));
      tick.setAttribute("aria-label", "I tested this and it works: " + item.test);
      tick.disabled = busy !== null;
      line.appendChild(tick);

      var main = el("div", "tcl-main");
      main.appendChild(el("div", null, item.test));
      if (item.expect) main.appendChild(el("div", "tcl-sub", "Should happen: " + item.expect));
      if (status === "changed") main.appendChild(el("div", "tcl-sub tcl-flag", "Changed since you checked it. Test it again."));
      if (status === "problem") main.appendChild(el("div", "tcl-sub tcl-flag", "Problem" + (entry.note ? ": " + entry.note : "")));
      if (entry && status !== "todo") {
        main.appendChild(el("div", "tcl-sub", (entry.result === "pass" ? "Checked by " : "Reported by ") +
          (entry.by || "you") + ", " + new Date(entry.at).toLocaleDateString() +
          (entry.version ? ", v" + entry.version : "")));
      }
      if (noteFor === item.id) {
        var box = document.createElement("textarea");
        box.maxLength = 1000;
        box.placeholder = "What went wrong?";
        box.setAttribute("aria-label", "What went wrong?");
        box.value = draft;
        box.addEventListener("input", function () { draft = box.value; });
        main.appendChild(box);
        var tools = el("div", "tcl-tools");
        tools.appendChild(button("tcl-save", "Save problem", function () { save(item, "problem", box.value.trim()); }));
        if (status === "problem") tools.appendChild(button("", "Clear", function () { save(item, null); }));
        tools.appendChild(button("", "Cancel", function () { noteFor = null; render(); }));
        tools.querySelectorAll("button").forEach(function (b) { b.disabled = busy !== null; });
        main.appendChild(tools);
      } else {
        main.appendChild(button("tcl-problem", status === "problem" ? "Edit problem" : "Report a problem", function () {
          noteFor = item.id;
          draft = status === "problem" ? entry.note : "";
          render();
          var opened = root.querySelector("textarea");
          if (opened) opened.focus();
        }));
      }
      line.appendChild(main);
      return line;
    }

    function render() {
      var sum = summarize(data, entries);
      var out = document.createDocumentFragment();
      out.appendChild(el("p", "tcl-count", sum.pass + " of " + sum.total + " tested and working" +
        (sum.problem ? ", " + sum.problem + (sum.problem === 1 ? " problem" : " problems") : "") +
        ", " + sum.left + " left."));
      var bar = el("div", "tcl-bar");
      var fill = el("span");
      fill.style.width = (100 * sum.pass / sum.total) + "%";
      bar.appendChild(fill);
      out.appendChild(bar);
      out.appendChild(el("p", "tcl-sub", "Try each one yourself, then tap its box. Nothing here is ever ticked for you."));

      var tools = el("div", "tcl-tools");
      [["Still to do", true], ["Everything", false]].forEach(function (choice) {
        var b = button("", choice[0], function () { onlyLeft = choice[1]; render(); });
        b.setAttribute("aria-pressed", String(onlyLeft === choice[1]));
        tools.appendChild(b);
      });
      if (sum.problem) {
        tools.appendChild(button("", "Copy problems", function () {
          Promise.resolve().then(function () {
            return navigator.clipboard.writeText(problemsText(data, entries));
          }).then(function () { message = "Problems copied. Paste them to Claude."; },
            function () { message = "Couldn't copy on this browser."; }).then(render);
        }));
      }
      out.appendChild(tools);
      var status = el("p", "tcl-sub tcl-flag", busy ? "Saving…" : message);
      status.setAttribute("role", "status");
      out.appendChild(status);

      var shown = 0;
      data.groups.forEach(function (group) {
        var items = group.items.filter(function (item) {
          return !onlyLeft || itemStatus(item, entries[item.id]) !== "pass" || busy === item.id;
        });
        if (!items.length) return;
        shown += items.length;
        out.appendChild(el("h3", null, group.name));
        items.forEach(function (item) { out.appendChild(row(item)); });
      });
      if (!shown) out.appendChild(el("p", null, "All done. You've tested everything on this list."));
      root.replaceChildren(out);
      if (opts.onChange) opts.onChange(sum);
    }
    render();
  }

  /* ---------- apps with the standard auth-gate.js ---------- */
  function firestoreStore(uid) {
    var ref = firebase.firestore().collection("users").doc(uid).collection("testing").doc("checklist");
    return {
      load: function () {
        return ref.get().then(function (snap) { return (snap.exists && snap.data().items) || {}; });
      },
      save: function (id, entry) {
        var items = {};
        items[id] = entry || firebase.firestore.FieldValue.delete();
        return ref.set({ items: items }, { merge: true });
      }
    };
  }

  function openPage() {
    var user = window.firebase && firebase.auth && firebase.auth().currentUser;
    if (!user || document.querySelector(".tcl-page")) return;
    addStyle();
    var page = el("div", "tcl tcl-page");
    page.setAttribute("role", "dialog");
    page.setAttribute("aria-label", "Testing checklist");
    var inner = el("div", "tcl-page-in");
    var head = el("div", "tcl-head");
    head.appendChild(el("h2", null, "Testing checklist"));
    head.appendChild(button("", "Close", function () { page.remove(); }));
    var body = el("div");
    inner.appendChild(head);
    inner.appendChild(body);
    page.appendChild(inner);
    document.body.appendChild(page);
    // Signing out while it's open closes it.
    var stop = firebase.auth().onAuthStateChanged(function (now) {
      if (!now || now.uid !== user.uid) { page.remove(); stop(); }
    });
    mount(body, { store: firestoreStore(user.uid), by: user.email });
  }

  window.addEventListener("authgate:settings", function (event) {
    var panel = event.detail && event.detail.panel;
    if (!panel || panel.querySelector(".tcl-open")) return;
    addStyle();
    var wrap = el("div", "tcl tcl-open");
    wrap.style.marginTop = "14px";
    wrap.appendChild(button("", "✓ Testing checklist", openPage));
    panel.appendChild(wrap);
  });

  window.TestChecklist = { mount: mount, _helpers: helpers };
})();
