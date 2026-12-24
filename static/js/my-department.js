// P5-15 (FR-43): "My department". The choice lives in this browser only (localStorage): it is
// never sent to the server, so every visitor gets the same cached page and this script labels
// the matching rows. Without it (or with storage blocked) the lists simply have no labels.
(function () {
  "use strict";

  var KEY = "sportec-department";
  var box = document.querySelector("[data-my-department]");
  var picker = box && box.querySelector("select");

  function saved() {
    try { return localStorage.getItem(KEY) || ""; } catch (e) { return ""; }
  }

  function save(code) {
    try {
      if (code) localStorage.setItem(KEY, code);
      else localStorage.removeItem(KEY);
    } catch (e) { /* private mode: the choice lasts until the page is left */ }
  }

  function show(code) {
    document.querySelectorAll("li[data-depts]").forEach(function (row) {
      var mine = code !== "" && row.getAttribute("data-depts").split(" ").indexOf(code) >= 0;
      row.classList.toggle("is-mine", mine);
      row.querySelector("[data-mine]").hidden = !mine;
    });
    if (!box) return;
    var only = box.querySelector("[data-only]");
    // Nothing to offer when the list is already that department's.
    only.hidden = !code || new URLSearchParams(location.search).get("dept") === code;
    box.querySelector("[data-forget]").hidden = !code;
    if (code) {
      only.href = only.getAttribute("data-only") + "?dept=" + encodeURIComponent(code);
      only.textContent = "Show only " + code;
    }
  }

  var code = saved();
  if (picker) {
    picker.value = code;
    // A department that no longer exists: forget it rather than keep a choice nobody can see.
    if (picker.value !== code) {
      picker.value = "";
      code = "";
      save("");
    }
    picker.addEventListener("change", function () {
      save(picker.value);
      show(picker.value);
    });
    box.querySelector("[data-forget]").addEventListener("click", function () {
      picker.value = "";
      save("");
      show("");
      picker.focus(); // the button that had the focus is gone
    });
    box.hidden = false;
  }
  show(code);
})();
