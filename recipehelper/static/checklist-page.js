(function () {
  "use strict";
  var root = document.getElementById("checklist");
  if (!root || !window.TestChecklist) { return; }
  var csrf = root.getAttribute("data-csrf");
  TestChecklist.mount(root, {
    version: root.getAttribute("data-version"),
    store: {
      load: function () {
        return fetch("/checklist/results", { credentials: "same-origin" }).then(function (r) { return r.json(); });
      },
      save: function (id, entry) {
        return fetch("/checklist/save", {
          method: "POST", credentials: "same-origin",
          headers: { "Content-Type": "application/json", "X-CSRF-Token": csrf },
          body: JSON.stringify({ id: id, entry: entry })
        }).then(function (r) { if (!r.ok) { throw new Error("not saved (" + r.status + ")"); } });
      }
    }
  });
})();
