// P5-34 (FR-51): scan Terna ID cards with the phone camera, one after another.
//
// Several times a second a video frame goes to the barcode reader (ZXing). The printed
// lines sit right above the barcode on every Terna card, so once it is found only that
// strip is cut out and goes to the text reader (Tesseract): no background, no photo. One
// read can garble a line, so a card is read until every line is there and two reads
// agree on the name, and only then added. The lines the server needs (Name, Student Id,
// Class, Year) are all that leaves the phone. The cards so far are kept as JSON in the
// form's hidden "cards" field and sent to the server, which checks them and returns the
// list (apps/meet/id_card.py decides what each card proves). Saving is a normal form post.
(function () {
  "use strict";

  var form = document.getElementById("scan-form");
  if (!form) return;
  var cardsInput = form.querySelector('input[name="cards"]');
  var video = document.getElementById("scan-video");
  var camera = document.getElementById("scan-camera");
  var status = document.getElementById("scan-status");
  var startButton = document.getElementById("scan-start");
  var stopButton = document.getElementById("scan-stop");
  var list = document.getElementById("scan-list");

  // The four lines the server reads: by label, or by the shape of the value when the
  // label was garbled. The date of birth matches neither.
  var KEEP = /\b(name|student|class|year)\b|\b[FSTB]E\s*[-–—]\s*[A-Z]?\s*[(\[{]|20\d{2}\s*\W\s*20\d{2}/i;
  var ROLL = /^[A-Z0-9/-]{3,20}$/;
  var stream = null;
  var running = false;
  var reader = null; // the Tesseract worker, made once
  var lastBarcode = ""; // the card still in front of the camera is not read twice
  var pending = null; // the card being read: { barcode, lines, reads }
  var MAX_READS = 8; // then the server says what is missing
  // The barcode reader copes with about 5 degrees of tilt, so frames take turns.
  var TILTS = [0, 7, -7];
  var tilt = 0;
  var misses = 0;
  var checks = 0;
  var typing = null;

  function say(text) {
    status.textContent = text;
  }

  function cards() {
    try {
      return JSON.parse(cardsInput.value || "[]");
    } catch (e) {
      return [];
    }
  }

  function gender() {
    var picked = form.querySelector('input[name="gender"]:checked');
    return picked ? picked.value : "";
  }

  function loadScript(src) {
    return new Promise(function (resolve, reject) {
      var tag = document.createElement("script");
      tag.src = src;
      tag.onload = resolve;
      tag.onerror = function () {
        reject(new Error("Couldn't load " + src));
      };
      document.head.appendChild(tag);
    });
  }

  function prepareReaders() {
    var d = form.dataset;
    return Promise.all([loadScript(d.tesseract), loadScript(d.zxing)]).then(function () {
      window.ZXingWASM.prepareZXingModule({
        overrides: {
          locateFile: function (path, prefix) {
            return path.endsWith(".wasm") ? d.zxingWasm : prefix + path;
          },
        },
      });
      return window.Tesseract.createWorker("eng", 1, {
        workerPath: d.tesseractWorker,
        corePath: d.tesseractCore,
        langPath: d.tesseractLang.replace(/\/$/, ""),
        gzip: true,
        workerBlobURL: false,
      });
    }).then(function (worker) {
      // One block of lines: the strip holds nothing else.
      return worker.setParameters({ tessedit_pageseg_mode: "6" }).then(function () {
        return worker;
      });
    });
  }

  // Re-check every card so far; the server returns the list as HTML.
  function check() {
    var turn = ++checks;
    var body = new FormData(form);
    return fetch(form.dataset.checkUrl, {
      method: "POST",
      body: body,
      headers: { "X-CSRFToken": body.get("csrfmiddlewaretoken") },
      credentials: "same-origin",
    })
      .then(function (response) {
        if (!response.ok) throw new Error("check failed");
        return response.text();
      })
      .then(function (html) {
        if (turn === checks) show(html); // else a newer check is on its way
      })
      .catch(function () {
        say("Couldn't check the cards. Is the phone online? Scan the next card to try again.");
      });
  }

  // Put the new list in place without losing what the admin is typing in it.
  function show(html) {
    var at = document.activeElement;
    var focus = at && list.contains(at) && at.id ? { id: at.id, caret: at.selectionStart } : null;
    list.innerHTML = html;
    cards().forEach(function (card, i) {
      var box = document.getElementById("scan-name-" + i);
      if (box && card.name) box.value = card.name;
    });
    var again = focus && document.getElementById(focus.id);
    if (!again) return;
    again.focus({ preventScroll: true });
    if (typeof focus.caret === "number") again.setSelectionRange(focus.caret, focus.caret);
  }

  function save(all) {
    cardsInput.value = JSON.stringify(all);
  }

  function position(barcode) {
    return cards().findIndex(function (card) {
      return card.barcode === barcode;
    });
  }

  function hasProblem(index) {
    return Boolean(list.querySelector('[data-card="' + index + '"][data-status="problem"]'));
  }

  function addCard(card) {
    var all = cards();
    var at = position(card.barcode); // a problem card scanned again replaces the old read
    if (at < 0) all.push(card);
    else all[at] = card;
    save(all);
    if (navigator.vibrate) navigator.vibrate(80);
    return check();
  }

  // The part of the frame inside the guide, with a margin, turned by `degrees`.
  function view(degrees) {
    var box = video.getBoundingClientRect();
    var scale = Math.max(box.width / video.videoWidth, box.height / video.videoHeight);
    var height = Math.min(video.videoHeight, box.height / scale);
    var width = Math.min(video.videoWidth, box.width / scale, height * 0.75);
    var canvas = document.createElement("canvas");
    canvas.width = Math.round(width);
    canvas.height = Math.round(height);
    var ink = canvas.getContext("2d", { willReadFrequently: true });
    ink.translate(width / 2, height / 2);
    ink.rotate((degrees * Math.PI) / 180);
    ink.drawImage(video, -video.videoWidth / 2, -video.videoHeight / 2);
    return canvas;
  }

  // How far the card is turned, in radians: along the true direction of the bars, whole
  // columns are dark or light, so the brightness changes most from column to column.
  function slant(canvas, left, top, wide, tall) {
    var pixels = canvas.getContext("2d").getImageData(left, top, wide, tall);
    var best = { change: -1, angle: 0 };
    for (var degrees = -10; degrees <= 10; degrees += 0.5) {
      var lean = Math.tan((degrees * Math.PI) / 180);
      var columns = new Float64Array(wide);
      for (var y = 0; y < tall; y += 2) {
        for (var x = 0; x < wide; x++) {
          var from = Math.round(x - lean * (y - tall / 2));
          if (from >= 0 && from < wide) columns[x] += pixels.data[(y * wide + from) * 4 + 1];
        }
      }
      var change = 0;
      for (var i = 25; i < wide - 24; i++) change += Math.pow(columns[i] - columns[i - 1], 2);
      if (change > best.change) best = { change: change, angle: (degrees * Math.PI) / 180 };
    }
    return best.angle;
  }

  // The printed lines, measured from the barcode (they start left of it and end above
  // it) and turned level: the text reader garbles lines that slope.
  function strip(canvas, corners) {
    var left = Math.min(corners.topLeft.x, corners.bottomLeft.x);
    var right = Math.max(corners.topRight.x, corners.bottomRight.x);
    var top = Math.min(corners.topLeft.y, corners.topRight.y);
    var bottom = Math.max(corners.bottomLeft.y, corners.bottomRight.y);
    var wide = right - left;
    var middle = { x: (left + right) / 2, y: (top + bottom) / 2 };
    // The middle of the bars, about as tall as they are printed.
    var tall = Math.max(8, Math.round(wide * 0.09));
    var angle = slant(canvas, Math.round(left), Math.round(middle.y - tall / 2), Math.round(wide), tall);
    var scale = 600 / wide; // the letter size the text reader likes
    var out = document.createElement("canvas");
    out.width = Math.round(wide * 1.45 * scale);
    out.height = Math.round(wide * 0.86 * scale);
    var ink = out.getContext("2d");
    ink.fillStyle = "#fff";
    ink.fillRect(0, 0, out.width, out.height);
    ink.imageSmoothingQuality = "high";
    ink.scale(scale, scale);
    // The middle of the barcode goes to a fixed place, just below the strip's lower edge.
    ink.translate(wide * 0.75, wide * 0.89);
    ink.rotate(-angle);
    ink.drawImage(canvas, -middle.x, -middle.y);
    return out;
  }

  // Letters and digits the text reader mixes up count as the same (as on the server).
  function alike(text) {
    var same = { O: "0", Q: "0", D: "0", I: "1", L: "1", S: "5", B: "8", Z: "2" };
    return text.toUpperCase().replace(/[^A-Z0-9]/g, "").replace(/[OQDILSBZ]/g, function (c) { return same[c]; });
  }

  // What these lines still lack. A light check: the server reads them properly.
  function missing(card) {
    var codes = form.dataset.classCodes.split(",");
    var names = {};
    var name = "";
    var agreed = false;
    var got = {};
    card.lines.forEach(function (line) {
      var m;
      if ((m = /\bname\b[^A-Z0-9]*(?:[1il]\s+)?([A-Z].*)$/i.exec(line))) {
        name = m[1].toUpperCase().replace(/[^A-Z]+/g, " ").trim();
        names[name] = (names[name] || 0) + 1;
        if (name.length > 1) got.Name = true;
        if (name.length > 1 && names[name] > 1) agreed = true;
      }
      if (/\bstudent/i.test(line) && alike(line).indexOf(alike(card.barcode)) >= 0) got["Student Id"] = true;
      if ((m = /(20\d{2})\s*\W\s*(20\d{2})/.exec(line)) && Number(m[2]) === Number(m[1]) + 1) got.Year = true;
      if ((m = /\b[FSTB]E\b(.*)$/i.exec(line))) {
        var letters = m[1].toUpperCase().replace(/[^A-Z]/g, "");
        if (codes.some(function (code) { return letters.endsWith(code); })) got.Class = true;
      }
    });
    var lacks = ["Name", "Student Id", "Class", "Year"].filter(function (part) {
      return !got[part];
    });
    if (!lacks.length && !agreed) lacks.push("Name");
    return lacks;
  }

  function readLines(canvas, code) {
    if (!pending || pending.barcode !== code.barcode) {
      pending = { barcode: code.barcode, lines: [], reads: 0 };
      say("Card found. Hold it still…");
    }
    var card = pending;
    return reader.recognize(strip(canvas, code.position)).then(function (result) {
      result.data.text.split("\n").forEach(function (line) {
        if (KEEP.test(line)) card.lines.push(line.trim().slice(0, 60));
      });
      card.reads += 1;
      var lacks = missing(card);
      if (lacks.length && card.reads < MAX_READS) {
        if (card.reads > 1) say("Hold it still, away from glare. Still reading: " + lacks.join(", ") + ".");
        return;
      }
      pending = null;
      lastBarcode = card.barcode;
      return addCard({ barcode: card.barcode, text: card.lines.join("\n").slice(0, 2000) }).then(function () {
        say(
          hasProblem(position(card.barcode))
            ? "That card has a problem, see the list. Take it away, then show it again."
            : "Card " + cards().length + " read. Show the next card."
        );
      });
    });
  }

  function look() {
    if (!video.videoWidth) return Promise.resolve();
    var canvas = view(TILTS[tilt]);
    var image = canvas.getContext("2d").getImageData(0, 0, canvas.width, canvas.height);
    return window.ZXingWASM.readBarcodes(image, { formats: ["Linear-Codes"], tryHarder: true }).then(function (found) {
      var code = found.filter(function (r) {
        return r.isValid && ROLL.test(r.text.trim().toUpperCase());
      })[0];
      if (!code) {
        tilt = (tilt + 1) % TILTS.length;
        misses += 1;
        if (misses > 4) lastBarcode = ""; // the last card has left the frame
        if (misses === 25) say("Looking for the barcode. Fill the frame with the card, flat and in good light.");
        return;
      }
      misses = 0;
      var barcode = code.text.trim().toUpperCase();
      if (barcode === lastBarcode) return; // same card still in the frame
      var at = position(barcode);
      if (at >= 0 && !hasProblem(at)) {
        lastBarcode = barcode;
        pending = null;
        say(barcode + " is already in the list. Show the next card.");
        return;
      }
      return readLines(canvas, { barcode: barcode, position: code.position });
    });
  }

  // One look after another, never two at once, with a short rest for the phone.
  function loop() {
    if (!running) return;
    look()
      .catch(function () {
        say("That frame couldn't be read. Hold the card steady inside the frame.");
      })
      .then(function () {
        setTimeout(loop, 120);
      });
  }

  // Keep refocusing on close-up cards, where the phone allows setting it.
  function focusClose(media) {
    var track = media.getVideoTracks()[0];
    var can = track && track.getCapabilities ? track.getCapabilities() : {};
    if ((can.focusMode || []).indexOf("continuous") < 0) return;
    track.applyConstraints({ advanced: [{ focusMode: "continuous" }] }).catch(function () {});
  }

  function stop() {
    running = false;
    pending = null;
    if (stream) stream.getTracks().forEach(function (t) {
      t.stop();
    });
    stream = null;
    camera.classList.add("hidden");
    stopButton.classList.add("hidden");
    startButton.classList.remove("hidden");
  }

  function start() {
    if (!gender()) {
      say("Pick Men or Women first.");
      return;
    }
    if (!window.isSecureContext || !navigator.mediaDevices || !window.WebAssembly) {
      say("This phone or browser can't scan here. Add players by hand instead.");
      return;
    }
    startButton.disabled = true;
    say(reader ? "Starting the camera…" : "Getting the card reader ready (about 8 MB the first time)…");
    var ready = reader ? Promise.resolve(reader) : prepareReaders();
    ready
      .then(function (worker) {
        reader = worker;
        return navigator.mediaDevices.getUserMedia({
          audio: false,
          video: { facingMode: { ideal: "environment" }, width: { ideal: 2560 }, height: { ideal: 1440 } },
        });
      })
      .then(function (media) {
        stream = media;
        video.srcObject = media;
        focusClose(media);
        camera.classList.remove("hidden");
        startButton.classList.add("hidden");
        stopButton.classList.remove("hidden");
        return video.play();
      })
      .then(function () {
        say("Hold a card inside the frame, barcode visible.");
        misses = 0;
        if (running) return;
        running = true;
        loop();
      })
      .catch(function (error) {
        stop();
        say(
          error && error.name === "NotAllowedError"
            ? "Camera permission was refused. Allow the camera for this site, then try again."
            : "The scanner couldn't start on this phone. Add players by hand instead."
        );
      })
      .then(function () {
        startButton.disabled = false;
      });
  }

  startButton.addEventListener("click", start);
  stopButton.addEventListener("click", stop);
  form.addEventListener("change", function (event) {
    if (event.target.name === "gender" && cards().length) check();
  });
  list.addEventListener("click", function (event) {
    var button = event.target.closest("[data-remove]");
    if (!button) return;
    var all = cards();
    all.splice(Number(button.getAttribute("data-remove")), 1);
    save(all);
    lastBarcode = "";
    check();
  });
  // BR-57: a name put right, or a first-year card's department, is kept with its card.
  list.addEventListener("input", function (event) {
    var field = event.target.getAttribute("data-fill");
    if (!field) return;
    var all = cards();
    all[Number(event.target.closest("[data-card]").getAttribute("data-card"))][field] = event.target.value;
    save(all);
    clearTimeout(typing);
    typing = setTimeout(check, field === "department" ? 0 : 700);
  });
  form.addEventListener("submit", stop);
  window.addEventListener("pagehide", stop);
  if (cards().length) check(); // back on the page after a refused save: show the list again
})();
