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

  function apply() {
    root.classList.toggle("dark");
    try {
      localStorage.setItem(KEY, isDark() ? "dark" : "light");
    } catch (e) {
      // Private mode or blocked storage: the theme still switches for this page.
    }
    syncButtons();
  }

  // P5-35 (FR-52): the new theme spreads out in a circle from the button that was pressed
  // until it covers the screen (a same-page view transition of type "theme"; its default
  // fade is switched off in frontend/input.css). Instant under reduce motion or where the
  // browser has no view transitions.
  function toggle(event) {
    var calm = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    if (calm || !document.startViewTransition) return apply();
    var box = event.currentTarget.getBoundingClientRect();
    var x = box.left + box.width / 2;
    var y = box.top + box.height / 2;
    var reach = Math.hypot(Math.max(x, innerWidth - x), Math.max(y, innerHeight - y));
    var t;
    // The header normally has its own snapshot (it stands still while pages slide); for a
    // theme switch it must be swept by the circle with the rest of the page.
    root.classList.add("theme-switching");
    try {
      t = document.startViewTransition({ update: apply, types: ["theme"] });
    } catch (e) {
      t = document.startViewTransition(apply); // browsers without transition types
    }
    t.ready
      .then(function () {
        root.animate(
          { clipPath: ["circle(0px at " + x + "px " + y + "px)", "circle(" + reach + "px at " + x + "px " + y + "px)"] },
          { duration: 650, easing: "cubic-bezier(0.65, 0, 0.35, 1)", pseudoElement: "::view-transition-new(root)" }
        );
      })
      .catch(function () {}); // a transition cut short is not an error worth logging
    t.finished
      .catch(function () {})
      .then(function () {
        root.classList.remove("theme-switching");
      });
  }

  document.addEventListener("DOMContentLoaded", function () {
    document.querySelectorAll("[data-theme-toggle]").forEach(function (btn) {
      btn.addEventListener("click", toggle);
    });
    syncButtons();
  });
})();
