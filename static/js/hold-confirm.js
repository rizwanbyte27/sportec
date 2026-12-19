// P5-35 (FR-52): hold to confirm. A form with data-hold-confirm="Question?" is sent only
// after its button is pressed and held for about a second (a bar fills across it). A quick
// tap does nothing but say "Hold to confirm", so a thumb slip can't finish a match or delete
// something. Enter or Space on the button (keyboard, screen reader) asks the question instead,
// as before. Without JavaScript the form is sent straight away, as with the old pop-up.
(function () {
  "use strict";

  var HOLD_MS = 900;

  document.querySelectorAll("form[data-hold-confirm]").forEach(function (form) {
    var question = form.getAttribute("data-hold-confirm");
    form.querySelectorAll('button[type="submit"], button:not([type])').forEach(function (button) {
      var timer = null;
      var held = false;

      button.classList.add("hold-btn");
      var fill = document.createElement("span");
      fill.className = "hold-fill";
      fill.setAttribute("aria-hidden", "true");
      button.appendChild(fill);
      var hint = document.createElement("p");
      hint.className = "hold-hint";
      hint.setAttribute("role", "status");
      button.insertAdjacentElement("afterend", hint);

      function stop() {
        clearTimeout(timer);
        timer = null;
        button.classList.remove("is-holding");
      }

      button.addEventListener("pointerdown", function (event) {
        if (event.button !== 0 || button.disabled) return;
        held = false;
        hint.textContent = "";
        button.classList.add("is-holding");
        timer = setTimeout(function () {
          stop();
          held = true;
          if (navigator.vibrate) navigator.vibrate(40);
          form.requestSubmit(button);
        }, HOLD_MS);
      });
      ["pointerup", "pointerleave", "pointercancel"].forEach(function (name) {
        button.addEventListener(name, stop);
      });
      button.addEventListener("contextmenu", function (event) {
        event.preventDefault(); // a long press on a phone must not open a menu
      });

      button.addEventListener("click", function (event) {
        if (event.detail === 0) {
          // Enter or Space: no holding possible, so ask the question.
          if (!window.confirm(question)) event.preventDefault();
          return;
        }
        // A pointer click: the hold already sent the form, or it was too short.
        event.preventDefault();
        if (!held) hint.textContent = "Hold the button for a second to confirm.";
      });
    });
  });
})();
