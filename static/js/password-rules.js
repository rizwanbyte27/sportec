// P5-35 (FR-52): the change-password page ticks off each rule as the new password is
// typed, so an admin sees why it would be refused before pressing the button. Django
// checks every rule again when the form is sent; this only shows progress.
(function () {
  "use strict";

  var list = document.getElementById("pw-rules");
  var first = document.getElementById("id_new_password1");
  var second = document.getElementById("id_new_password2");
  if (!list || !first || !second) return;

  var help = document.getElementById("id_new_password1_helptext");
  if (help) help.hidden = true; // the same rules, now shown as a live list

  var rules = {
    length: function (p) { return p.length >= 8; },
    letters: function (p) { return p.length > 0 && !/^\d+$/.test(p); },
    match: function (p) { return p.length > 0 && p === second.value; },
  };

  function update() {
    var p = first.value;
    list.querySelectorAll("li[data-rule]").forEach(function (item) {
      var ok = rules[item.getAttribute("data-rule")](p);
      item.classList.toggle("is-met", ok);
    });
  }

  list.classList.add("is-live");
  first.addEventListener("input", update);
  second.addEventListener("input", update);
  update();
})();
