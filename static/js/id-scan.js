// P5-34 (FR-51): scan Terna ID cards with the phone camera, one after another.
//
// Every few hundred ms a video frame goes to the barcode reader (ZXing). When it finds
// a new barcode, the same frame goes to the text reader (Tesseract), and only the lines
// the server needs (Name, Student Id, Class, Year) are kept: the date of birth and the
// photo never leave the phone. The cards so far are kept as JSON in the form's hidden
// "cards" field and sent to the server, which checks them and returns the list
// (apps/meet/id_card.py decides what each card proves). Saving is a normal form post.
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

  var KEEP = /^\W*(name|student|class|year)\b/i; // the four lines the server reads
  var ROLL = /^[A-Z0-9/-]{3,20}$/;
  var stream = null;
  var timer = null;
  var busy = false;
  var reader = null; // the Tesseract worker, made once
  var lastBarcode = ""; // the card still in front of the camera is not read twice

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
    });
  }

  // Re-check every card so far; the server returns the list as HTML.
  function check() {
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
        list.innerHTML = html;
      })
      .catch(function () {
        say("Couldn't check the cards. Is the phone online? Scan the next card to try again.");
      });
  }

  function addCard(barcode, text) {
    var all = cards();
    all.push({ barcode: barcode, text: text });
    cardsInput.value = JSON.stringify(all);
    if (navigator.vibrate) navigator.vibrate(80);
    return check();
  }

  function frame() {
    var canvas = document.createElement("canvas");
    canvas.width = video.videoWidth;
    canvas.height = video.videoHeight;
    canvas.getContext("2d").drawImage(video, 0, 0);
    return canvas;
  }

  function tick() {
    if (busy || !video.videoWidth) return;
    busy = true;
    var canvas = frame();
    var image = canvas.getContext("2d").getImageData(0, 0, canvas.width, canvas.height);
    window.ZXingWASM.readBarcodes(image, { formats: ["Linear-Codes"], tryHarder: true })
      .then(function (found) {
        var code = found.filter(function (r) {
          return r.isValid && ROLL.test(r.text.trim().toUpperCase());
        })[0];
        if (!code) {
          lastBarcode = "";
          return;
        }
        var barcode = code.text.trim().toUpperCase();
        if (barcode === lastBarcode) return; // same card still in the frame
        var seen = cards().some(function (c) {
          return c.barcode === barcode;
        });
        lastBarcode = barcode;
        if (seen) {
          say(barcode + " is already in the list. Show the next card.");
          return;
        }
        say("Barcode " + barcode + " read. Reading the card…");
        return reader.recognize(canvas).then(function (result) {
          var lines = result.data.text.split("\n").filter(function (line) {
            return KEEP.test(line);
          });
          return addCard(barcode, lines.join("\n")).then(function () {
            say("Card " + cards().length + " read. Show the next card.");
          });
        });
      })
      .catch(function () {
        say("That frame couldn't be read. Hold the card steady inside the frame.");
      })
      .then(function () {
        busy = false;
      });
  }

  function stop() {
    if (timer) clearInterval(timer);
    timer = null;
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
          video: { facingMode: { ideal: "environment" }, width: { ideal: 1920 }, height: { ideal: 1080 } },
        });
      })
      .then(function (media) {
        stream = media;
        video.srcObject = media;
        camera.classList.remove("hidden");
        startButton.classList.add("hidden");
        stopButton.classList.remove("hidden");
        return video.play();
      })
      .then(function () {
        say("Hold a card inside the frame, barcode visible.");
        timer = setInterval(tick, 400);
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
    cardsInput.value = JSON.stringify(all);
    lastBarcode = "";
    check();
  });
  form.addEventListener("submit", stop);
  window.addEventListener("pagehide", stop);
  if (cards().length) check(); // back on the page after a refused save: show the list again
})();
