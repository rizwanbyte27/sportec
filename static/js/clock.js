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

  function draw(el) {
    if (!el.dataset.since) return; // paused or between halves: the server's text is right
    // How far the phone's clock is from the server's, measured once per element.
    if (el._skew === undefined) {
      el._skew = el.dataset.now ? Date.now() - Number(el.dataset.now) : 0;
    }
    var now = Date.now() - el._skew;
    var played = Number(el.dataset.banked) +
      Math.max(0, Math.floor((now - Number(el.dataset.since)) / 1000));
    if (el.dataset.down === "1") {
      var left = Math.max(0, Number(el.dataset.limit) - played);
      el.textContent = left === 0 ? "Time up"
        : pad(Math.floor(left / 60)) + ":" + pad(left % 60) + " left";
    } else {
      var total = Number(el.dataset.offset) * 60 + played;
      el.textContent = pad(Math.floor(total / 60)) + ":" + pad(total % 60);
    }
  }

  setInterval(function () {
    document.querySelectorAll("[data-clock]").forEach(draw);
  }, 1000);
})();
