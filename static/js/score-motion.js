// P5-17: when a live score changes on a public page, show it, the way Google's live
// scores do. The live section and the match section replace themselves every few seconds
// (HTMX). Just before a swap this notes every number ([data-score] inside a [data-match]);
// just after, it compares and marks only what changed: the new number fades in over the
// old, a tinted blob behind it morphs into a pill, and a short label above says what
// happened (+1, GOAL, WICKET, SET...). Nothing else moves. Nothing happens on the first
// load, for a match that just appeared, or in the console (which doesn't load this file).
(function () {
  "use strict";

  var before = null;
  // One small icon per sport, beside the label (20 x 20, drawn in the label's colour).
  // The football is the one drawn beside goals on match pages (web/_mark.html).
  function svg(body) {
    return (
      '<svg viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.6" ' +
      'stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">' + body + "</svg>"
    );
  }
  var ICONS = {
    football: svg(
      '<circle cx="10" cy="10" r="8.5"/><path d="m10 6.2 3.6 2.6-1.4 4.2H7.8L6.4 8.8z" fill="currentColor" stroke="none"/>' +
        '<path d="M10 6.2V1.8M13.6 8.8l4.2-1.3M12.2 13l2.6 3.7M7.8 13l-2.6 3.7M6.4 8.8 2.2 7.5" stroke-width="1.4"/>'
    ),
    cricket: svg('<circle cx="10" cy="10" r="8.5"/><path d="M5.5 4.5c2.6 3.2 2.6 7.8 0 11M14.5 4.5c-2.6 3.2-2.6 7.8 0 11"/>'),
    wicket: svg('<path d="M5 4.5h10M6 6.5V18M10 6.5V18M14 6.5V18"/>'),
    kabaddi: svg(
      // a raider lunging forward, one hand reaching out to touch
      '<circle cx="6.5" cy="3.6" r="2" fill="currentColor" stroke="none"/>' +
        '<path d="M7.2 6.4 9.4 11M7.8 7.6l4.4.6 4.4-1.4M9.4 11l-4.6 6.6M9.4 11l4 1.4.8 5.2" stroke-width="1.9"/>'
    ),
    volleyball: svg('<circle cx="10" cy="10" r="8.5"/><path d="M10 1.5c-1.2 4 .2 7.3 4.3 9.3M10 10c-4.3.8-6.6 3.4-7.2 6.6M10 10c3.6-1.6 6.6-.8 8.2 1.4"/>'),
    throwball: svg('<circle cx="10" cy="10" r="8.5"/><path d="M2.3 7.6c4.6 1.6 10.8 1.6 15.4 0M2.3 12.4c4.6-1.6 10.8-1.6 15.4 0"/>'),
    "table-tennis": svg(
      // a solid bat (blade and handle) and the ball beside it
      '<circle cx="8" cy="8" r="6" fill="currentColor" stroke="none"/>' +
        '<path d="m11.6 12.4 4.4 4.4" stroke-width="3.4"/>' +
        '<circle cx="16.4" cy="4.2" r="2" fill="none"/>'
    ),
    "tug-of-war": svg('<path d="M1.5 13c3-2.2 5.2 2.2 8.5 0s5.5-2.2 8.5 0M10 13V5l3.4 1.6L10 8.2"/>'),
    carrom: svg('<rect x="2" y="2" width="16" height="16" rx="2"/><circle cx="10" cy="10" r="3"/><circle cx="4.6" cy="4.6" r=".9" fill="currentColor" stroke="none"/><circle cx="15.4" cy="15.4" r=".9" fill="currentColor" stroke="none"/>'),
    chess: svg('<circle cx="10" cy="5" r="2.2"/><path d="M8 8.2h4l1.2 6.3H6.8zM5.2 17.5h9.6"/>'),
  }; // { matchId: { sport, scoring, scores: { key: number } } }

  function read(root) {
    var seen = {};
    root.querySelectorAll("[data-match]").forEach(function (card) {
      var scores = {};
      card.querySelectorAll("[data-score]").forEach(function (el) {
        scores[el.getAttribute("data-score")] = parseInt(el.textContent, 10);
      });
      seen[card.getAttribute("data-match")] = {
        sport: card.getAttribute("data-sport"),
        scoring: card.getAttribute("data-scoring"),
        scores: scores,
      };
    });
    return seen;
  }

  function label(sport, scoring, key, by) {
    // What the change means, in the words the sport uses.
    if (/wickets$/.test(key)) return "WICKET";
    if (/^set-/.test(key)) return by === 1 ? "POINT" : "+" + by;
    if (scoring === "SET_POINTS") return "SET";
    if (scoring === "SETS") return "PULL";
    if (sport === "football") return by === 1 ? "GOAL" : by + " GOALS";
    return "+" + by;
  }

  function roll(el, from) {
    // The box stays put; the old value leaves upwards, the new one arrives, a blob settles behind.
    var to = el.textContent;
    var fresh = document.createElement("span");
    fresh.className = "sm-new";
    fresh.textContent = to;
    var old = document.createElement("span");
    old.className = "sm-old";
    old.setAttribute("aria-hidden", "true");
    old.textContent = from;
    el.textContent = "";
    var blob = document.createElement("span");
    blob.className = "sm-blob";
    blob.setAttribute("aria-hidden", "true");
    el.classList.add("sm-num");
    el.append(blob, fresh, old);
    setTimeout(function () {
      old.remove();
      fresh.replaceWith(to);
    }, 450);
    setTimeout(function () {
      blob.remove();
    }, 3300);
  }

  function tag(el, text, sport, key) {
    var t = document.createElement("span");
    t.className = "sm-tag";
    t.setAttribute("aria-hidden", "true"); // the score itself is announced; the tag is decoration
    var icon = /wickets$/.test(key) ? ICONS.wicket : ICONS[sport];
    if (icon) t.innerHTML = icon; // a fixed drawing from this file, never page data
    t.appendChild(document.createTextNode(text));
    el.classList.add("sm-num");
    el.appendChild(t);
    setTimeout(function () {
      t.remove();
    }, 3300);
  }

  function animate(root) {
    if (!before) return;
    root.querySelectorAll("[data-match]").forEach(function (card) {
      var was = before[card.getAttribute("data-match")];
      if (!was) return; // a match that just appeared: nothing to compare with
      card.querySelectorAll("[data-score]").forEach(function (el) {
        var key = el.getAttribute("data-score");
        var from = was.scores[key];
        var to = parseInt(el.textContent, 10);
        if (from === undefined || isNaN(from) || isNaN(to) || from === to) return;
        roll(el, from); // under reduce motion the CSS keeps the pill and drops the movement
        if (to > from) tag(el, label(was.sport, was.scoring, key, to - from), was.sport, key); // a correction down: no label
      });
    });
  }

  document.addEventListener("htmx:beforeSwap", function (event) {
    before = read(event.detail.target);
  });
  document.addEventListener("htmx:afterSettle", function (event) {
    animate(event.detail.target.isConnected ? event.detail.target : document);
    before = null;
  });
})();
