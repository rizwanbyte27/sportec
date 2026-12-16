// The public menu's sliding pill (templates/partials/_nav.html).
// Tap a menu item: the pill glides there on this page, then the page opens.
// Or press on the pill and drag it along the menu: it follows the finger, takes the size
// of the item under it, and opens that page when let go.
// Without this script the menu is plain links, and the server draws the pill where it belongs.
(function () {
  "use strict";

  var row = document.querySelector("[data-menu]");
  var current = row && row.querySelector('a[aria-current="page"]');
  if (!row) return;

  var links = Array.prototype.slice.call(row.querySelectorAll("a"));
  var calm = window.matchMedia("(prefers-reduced-motion: reduce)");
  var EASE = "cubic-bezier(0.22, 1, 0.36, 1)";
  var GLIDE_MS = 300; // the same speed and curve as the page slide in frontend/input.css
  var glider = null;
  var at = { left: 0, width: 0 }; // where the moving pill is now
  var drag = null; // {id, x0, left0, moved}
  var swallowClick = false;

  links.forEach(function (a) {
    a.setAttribute("draggable", "false"); // no browser link-dragging on desktop
  });

  // On a phone the row scrolls: start with the current item (and its pill) in view.
  if (current && row.scrollWidth > row.clientWidth) {
    row.scrollLeft = current.offsetLeft - (row.clientWidth - current.offsetWidth) / 2;
  }

  function box(a) {
    return { left: a.offsetLeft, top: a.offsetTop, width: a.offsetWidth, height: a.offsetHeight };
  }

  function show(a) {
    links.forEach(function (link) {
      link.toggleAttribute("data-active", link === a);
    });
  }

  function ensureGlider(from) {
    if (glider) return;
    glider = document.createElement("li");
    glider.className = "nav-glider";
    glider.setAttribute("aria-hidden", "true");
    row.insertBefore(glider, row.firstChild);
    var b = box(from);
    place(b.left, b.width, b);
    row.classList.add("is-moving");
    var pill = current && current.querySelector(".nav-pill");
    if (pill) pill.hidden = true;
  }

  function place(left, width, b) {
    at = { left: left, width: width };
    glider.style.transform = "translate(" + left + "px, " + b.top + "px)";
    glider.style.width = width + "px";
    glider.style.height = b.height + "px";
  }

  function animate(on) {
    glider.style.transition =
      on && !calm.matches
        ? "transform " + GLIDE_MS + "ms " + EASE + ", width " + GLIDE_MS + "ms " + EASE
        : "none";
  }

  function nearest(centre) {
    var best = links[0];
    links.forEach(function (a) {
      var b = box(a);
      if (Math.abs(b.left + b.width / 2 - centre) < Math.abs(box(best).left + box(best).width / 2 - centre)) {
        best = a;
      }
    });
    return best;
  }

  function settle(a) {
    var b = box(a);
    animate(true);
    show(a);
    place(b.left, b.width, b);
    if (a === current) return;
    // Open the page once the pill has arrived; it was already fetched on press.
    setTimeout(function () {
      window.location.href = a.href;
    }, calm.matches ? 0 : GLIDE_MS - 20);
  }

  // Tap or click a menu item.
  row.addEventListener("click", function (event) {
    var a = event.target.closest("a");
    if (!a || !row.contains(a)) return;
    if (swallowClick) {
      event.preventDefault();
      return;
    }
    if (event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    if (a === current || !current) return; // a deeper page (no current item): a plain link
    event.preventDefault();
    ensureGlider(current);
    settle(a);
  });

  // Press on the pill and drag it.
  row.addEventListener("pointerdown", function (event) {
    if (!current || event.button !== 0 || event.target.closest("a") !== current) return;
    drag = { id: event.pointerId, x0: event.clientX, left0: box(current).left, moved: false };
  });

  row.addEventListener("pointermove", function (event) {
    if (!drag || event.pointerId !== drag.id) return;
    var dx = event.clientX - drag.x0;
    if (!drag.moved) {
      if (Math.abs(dx) < 6) return;
      drag.moved = true;
      row.setPointerCapture(drag.id);
      ensureGlider(current);
    }
    var first = box(links[0]);
    var last = box(links[links.length - 1]);
    var under = nearest(drag.left0 + box(current).width / 2 + dx);
    var width = box(under).width;
    var left = Math.min(Math.max(drag.left0 + dx, first.left), last.left + last.width - width);
    glider.style.transition = calm.matches ? "none" : "width 150ms " + EASE;
    show(under);
    place(left, width, first);
    // On a phone the row scrolls: keep the pill in view while dragging to the far end.
    if (left + width > row.scrollLeft + row.clientWidth - 24) row.scrollLeft += 8;
    if (left < row.scrollLeft + 24) row.scrollLeft -= 8;
  });

  function endDrag(event) {
    if (!drag || event.pointerId !== drag.id) return;
    var moved = drag.moved;
    drag = null;
    if (!moved) return;
    swallowClick = true; // the click that follows a drag is not a tap
    setTimeout(function () {
      swallowClick = false;
    }, 0);
    settle(event.type === "pointercancel" ? current : nearest(at.left + at.width / 2));
  }
  row.addEventListener("pointerup", endDrag);
  row.addEventListener("pointercancel", endDrag);

  // Back button: the browser may restore this page as it was left, pill mid-move.
  window.addEventListener("pageshow", function (event) {
    if (!event.persisted || !glider) return;
    glider.remove();
    glider = null;
    row.classList.remove("is-moving");
    links.forEach(function (a) {
      a.removeAttribute("data-active");
    });
    var pill = current && current.querySelector(".nav-pill");
    if (pill) pill.hidden = false;
  });
})();
