// P5-35 (FR-52): toasts. The fade-out is pure CSS (it happens even without JavaScript);
// this adds the close button, holds a toast while it is hovered or focused, and removes
// it from the page once it has faded, so nothing invisible is left to tab into.
(function () {
  "use strict";

  document.querySelectorAll("[data-toast]").forEach(function (toast) {
    function hold(on) {
      toast.classList.toggle("is-held", on);
    }
    function close() {
      toast.classList.add("is-leaving");
    }
    toast.addEventListener("pointerenter", function () { hold(true); });
    toast.addEventListener("pointerleave", function () { hold(false); });
    toast.addEventListener("focusin", function () { hold(true); });
    toast.addEventListener("focusout", function () { hold(false); });
    toast.querySelector("[data-toast-close]").addEventListener("click", close);
    toast.addEventListener("animationend", function (event) {
      if (event.animationName === "toast-out" || event.animationName === "toast-leave") toast.remove();
    });
  });
})();
