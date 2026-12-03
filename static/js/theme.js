// Light/dark theme toggle. The initial theme is applied by an inline script in
// base.html <head> (before first paint); this file only handles the button.
(function () {
  "use strict";

  var KEY = "sportec-theme";
  var root = document.documentElement;

  function isDark() {
    return root.classList.contains("dark");
  }

  function syncButtons() {
    var dark = isDark();
    document.querySelectorAll("[data-theme-toggle]").forEach(function (btn) {
      btn.setAttribute("aria-pressed", String(dark));
      btn.setAttribute("aria-label", dark ? "Switch to light mode" : "Switch to dark mode");
    });
  }

  function toggle() {
    root.classList.toggle("dark");
    try {
      localStorage.setItem(KEY, isDark() ? "dark" : "light");
    } catch (e) {
      // Private mode or blocked storage: the theme still switches for this page.
    }
    syncButtons();
  }

  document.addEventListener("DOMContentLoaded", function () {
    document.querySelectorAll("[data-theme-toggle]").forEach(function (btn) {
      btn.addEventListener("click", toggle);
    });
    syncButtons();
  });
})();
