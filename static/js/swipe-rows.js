// P5-35 (FR-52): on the Players list, swipe a row right to confirm that player's
// eligibility (it sends the row's own Confirm form) or left to open Edit. The row
// follows the finger and the gap it opens says what letting go will do ("✓ Confirm
// eligibility" on the left, "Edit ✎" on the right: drawn by CSS on the row's first and
// last cells), turning bold past the line. Let go before the line to snap back. Up-and-down movement is left to scrolling.
// The Confirm and Edit buttons stay for everyone else.
(function () {
  "use strict";

  var ACT = 96; // px to go past before letting go acts
  var START = 12; // px before a sideways move counts as a swipe

  document.querySelectorAll("tr[data-swipe-edit]").forEach(function (row) {
    var x0 = 0, y0 = 0, dx = 0, tracking = false, swiping = false;
    var confirmForm = row.dataset.swipeConfirm ? document.getElementById(row.dataset.swipeConfirm) : null;
    function show(px) {
      dx = px;
      row.style.setProperty("--swipe-x", px + "px");
      row.classList.toggle("swipe-right", px > 0 && !!confirmForm);
      row.classList.toggle("swipe-left", px < 0);
      row.classList.toggle("swipe-ready", Math.abs(px) >= ACT);
    }

    function reset() {
      tracking = swiping = false;
      row.classList.remove("is-swiping");
      show(0);
    }

    row.addEventListener("pointerdown", function (event) {
      if (event.button !== 0 || event.target.closest("a, button, input, select, label")) return;
      tracking = true;
      swiping = false;
      x0 = event.clientX;
      y0 = event.clientY;
    });

    row.addEventListener("pointermove", function (event) {
      if (!tracking) return;
      var moveX = event.clientX - x0, moveY = event.clientY - y0;
      if (!swiping) {
        if (Math.abs(moveY) > START && Math.abs(moveY) > Math.abs(moveX)) return reset(); // scrolling
        if (Math.abs(moveX) < START) return;
        swiping = true;
        row.classList.add("is-swiping");
        try {
          row.setPointerCapture(event.pointerId); // keep the swipe if the finger leaves the row
        } catch (e) {
          // Not capturable (an unusual pointer): the swipe still works while over the row.
        }
      }
      if (moveX > 0 && !confirmForm) moveX = Math.min(moveX, 24); // already confirmed: a small nudge only
      show(Math.max(-160, Math.min(160, moveX)));
    });

    row.addEventListener("pointerup", function () {
      if (!swiping) return reset();
      var go = dx;
      var acts = (go >= ACT && confirmForm) || go <= -ACT;
      if (!acts) return reset(); // springs back (the CSS transition)
      // Past the line: the row glides the rest of the way out, then acts.
      tracking = swiping = false;
      row.classList.remove("is-swiping");
      row.classList.add("swipe-commit");
      show(go > 0 ? row.offsetWidth : -row.offsetWidth);
      if (navigator.vibrate) navigator.vibrate(30);
      setTimeout(function () {
        if (go > 0) confirmForm.requestSubmit();
        else window.location.href = row.dataset.swipeEdit;
      }, 240);
    });
    row.addEventListener("pointercancel", reset);
  });
})();
