// A "Show password" button inside every password box on the login and password pages.
// Phone keyboards can swap a symbol as it is typed (a curly quote for ', a long dash for -),
// which a row of dots hides; showing the password lets the admin see and fix it. Hidden by
// default, and hidden again when the form is sent. Without JavaScript the box works as before.
(function () {
  "use strict";

  var EYE =
    '<svg viewBox="0 0 24 24" width="20" height="20" fill="none" stroke="currentColor" stroke-width="1.8" ' +
    'stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' +
    '<path d="M2 12s3.6-7 10-7 10 7 10 7-3.6 7-10 7S2 12 2 12z"/><circle cx="12" cy="12" r="3"/>' +
    '<path class="pw-slash" d="M4 4l16 16"/></svg>';

  document.querySelectorAll('input[type="password"]').forEach(function (input) {
    // While shown as text, the keyboard must not "correct" it either.
    input.setAttribute("autocapitalize", "none");
    input.setAttribute("autocorrect", "off");
    input.setAttribute("spellcheck", "false");

    var box = document.createElement("div");
    box.className = "pw-box";
    input.parentNode.insertBefore(box, input);
    box.appendChild(input);

    var button = document.createElement("button");
    button.type = "button";
    button.className = "pw-toggle";
    button.setAttribute("aria-label", "Show password");
    button.setAttribute("aria-pressed", "false");
    button.innerHTML = EYE;
    box.appendChild(button);

    function show(visible) {
      input.type = visible ? "text" : "password";
      button.setAttribute("aria-pressed", String(visible));
      button.setAttribute("aria-label", visible ? "Hide password" : "Show password");
    }

    button.addEventListener("click", function () {
      show(input.type === "password");
      input.focus();
    });
    if (input.form) {
      input.form.addEventListener("submit", function () {
        show(false);
      });
    }
  });
})();
