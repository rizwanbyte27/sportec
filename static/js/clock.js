// P5-22: make match clocks tick on screen. The server stores only facts (when the
// clock last started, the seconds already played); this redraws the time from them
// once a second. Elements are found afresh each tick, so clocks swapped in by HTMX
// (the live section) tick too. Without JavaScript the server's text stays.
//
// <span data-clock data-since="<ms or empty>" data-banked="<s>" data-down="1|0"
//       data-limit="<s>" data-offset="<min>" [data-now="<server ms at render>"]>
// data-now is only on pages never cached (the console); public pages, which the edge
// may serve up to 30 s old, use the phone's own network-set clock.
(function () {
  "use strict";
  var pad = function (n) { return (n < 10 ? "0" : "") + n; };

  function seconds(el) { // played in this half
    if (!el.dataset.since) return Number(el.dataset.banked);
    // How far the phone's clock is from the server's, measured once per element.
    if (el._skew === undefined) {
      el._skew = el.dataset.now ? Date.now() - Number(el.dataset.now) : 0;
    }
    var now = Date.now() - el._skew;
    return Number(el.dataset.banked) +
      Math.max(0, Math.floor((now - Number(el.dataset.since)) / 1000));
  }

  function draw(el) {
    if (!el.dataset.since) return; // paused or between halves: the server's text is right
    var played = seconds(el), limit = Number(el.dataset.limit);
    if (el.dataset.down === "1") {
      var left = Math.max(0, limit - played);
      el.textContent = left === 0 ? "Time up"
        : pad(Math.floor(left / 60)) + ":" + pad(left % 60) + " left";
    } else {
      // P5-43: past a set half length, 15:00 +2:10. clock.face writes the same text.
      var extra = limit ? Math.max(0, played - limit) : 0;
      var total = Number(el.dataset.offset) * 60 + played - extra;
      el.textContent = pad(Math.floor(total / 60)) + ":" + pad(total % 60) +
        (limit && played >= limit ? " +" + Math.floor(extra / 60) + ":" + pad(extra % 60) : "");
    }
  }

  // P5-43: on a scoring page, opening Goal, a card or Substitution fills in the minute as it
  // is now, not as it was when the page loaded. A minute the admin has typed is left alone.
  // Left empty by the server (a break, a forgotten half), it stays empty. Same sum as clock.moment.
  document.addEventListener("toggle", function (e) {
    var el = document.querySelector("[data-clock][data-now]");
    var box = e.target.open && el && e.target.querySelector("input[name=minute]");
    if (!box || !box.defaultValue || box.value !== box.defaultValue) return;
    var plus = e.target.querySelector("input[name=added_minute]");
    if (plus && plus.value !== plus.defaultValue) return;
    var played = seconds(el), limit = Number(el.dataset.limit), offset = Number(el.dataset.offset);
    var minute = offset + Math.floor(played / 60) + 1, added = 0;
    if (plus && limit && played >= limit) {
      minute = offset + limit / 60;
      added = Math.floor((played - limit) / 60) + 1;
    }
    var fits = minute <= 200 && added <= 60;
    box.value = box.defaultValue = fits ? minute : "";
    if (plus) plus.value = plus.defaultValue = fits && added ? added : "";
  }, true);

  setInterval(function () {
    document.querySelectorAll("[data-clock]").forEach(draw);
  }, 1000);
})();
