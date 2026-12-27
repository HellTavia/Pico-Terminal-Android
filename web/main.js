// main.js - UI thread: screen, buttons, audio, worker lifecycle
"use strict";
(function () {
  const canvas = document.getElementById("screen");
  const ctx = canvas.getContext("2d");
  const wrap = document.getElementById("screenwrap");
  function fit() {
    const cs = getComputedStyle(wrap);
    const w = wrap.clientWidth - parseFloat(cs.paddingLeft) - parseFloat(cs.paddingRight);
    const h = wrap.clientHeight - parseFloat(cs.paddingTop) - parseFloat(cs.paddingBottom);
    let cw = Math.max(1, w), ch = cw * 3 / 4;
    if (ch > h) { ch = Math.max(1, h); cw = ch * 4 / 3; }
    // integer multiples of the panel resolution look sharpest
    const dpr = window.devicePixelRatio || 1;
    const k = Math.floor(cw * dpr / 320);
    if (k >= 1 && (k * 320) / dpr >= cw * 0.9) { cw = (k * 320) / dpr; ch = (k * 240) / dpr; }
    canvas.style.width = cw + "px";
    canvas.style.height = ch + "px";
  }
  window.addEventListener("resize", fit);
  fit();
  ctx.fillStyle = "#000";
  ctx.fillRect(0, 0, 320, 240);

  // ------------------------------------------------------------ state
  const DEBUG = /[?&]debug/.test(location.search);
  const useSAB = !/[?&]nosab/.test(location.search) &&
    typeof SharedArrayBuffer !== "undefined" && self.crossOriginIsolated === true;
  if (DEBUG) console.log("MSG sab=" + useSAB + " isolated=" + self.crossOriginIsolated);
  const sab = useSAB ? new SharedArrayBuffer(32) : null;
  const S = useSAB ? new Int32Array(sab) : new Int32Array(8);
  // [0]=buttons [1]=mp3 playing [2]=battery % [3]=charging [4]=paused
  S[2] = 100; S[3] = 1;

  let pushSeq = 0;
  function pushState() {
    if (useSAB) return;
    const q = "b=" + S[0] + "&a=" + S[1] + "&bat=" + S[2] + "&chg=" + S[3] + "&p=" + S[4] + "&s=" + (++pushSeq) + "&e=" + EPOCH;
    fetch("api/set?" + q, { cache: "no-store" }).catch(() => { });
  }

  const EPOCH = Date.now();  // identifies this page instance for /api/set ordering
  function lsGet(k, d) { try { const v = localStorage.getItem(k); return v === null ? d : v; } catch (e) { return d; } }
  function lsSet(k, v) { try { localStorage.setItem(k, v); } catch (e) { } }

  // RTC: after a hard reset the RP2350 RTC restarts at 2000-01-01 00:00:00
  const Y2K = 946684800;
  let rtcOff = Y2K - Date.now() / 1000;
  let bootTime = performance.now();
  let ds3231Off = parseInt(lsGet("ds3231_off", "0"), 10) || 0;

  // ------------------------------------------------------------ buttons
  const keys = Array.from(document.querySelectorAll(".key"));
  const held = new Map(); // pointerId -> mask
  let kbMask = 0;
  function recompute() {
    let m = kbMask;
    for (const v of held.values()) m |= v;
    if (m !== S[0]) {
      S[0] = m;
      for (const k of keys) k.classList.toggle("on", (m & parseInt(k.dataset.b, 10)) !== 0);
      pushState();
    }
  }
  for (const k of keys) {
    const mask = parseInt(k.dataset.b, 10);
    k.addEventListener("pointerdown", (e) => {
      e.preventDefault();
      try { k.setPointerCapture(e.pointerId); } catch (x) { }
      held.set(e.pointerId, mask);
      recompute();
      unlockAudio();
    });
    const up = (e) => { held.delete(e.pointerId); recompute(); };
    k.addEventListener("pointerup", up);
    k.addEventListener("pointercancel", up);
    k.addEventListener("lostpointercapture", up);
    k.addEventListener("contextmenu", (e) => e.preventDefault());
  }
  const KEYMAP = {
    ArrowUp: 1, ArrowDown: 2, ArrowLeft: 4, ArrowRight: 8,
    Enter: 16, " ": 16, b: 16, B: 16, Escape: 32, Backspace: 32, c: 32, C: 32
  };
  window.addEventListener("keydown", (e) => {
    const m = KEYMAP[e.key];
    if (m) { e.preventDefault(); kbMask |= m; recompute(); unlockAudio(); }
  });
  window.addEventListener("keyup", (e) => {
    const m = KEYMAP[e.key];
    if (m) { e.preventDefault(); kbMask &= ~m; recompute(); }
  });
  window.addEventListener("blur", () => { kbMask = 0; held.clear(); recompute(); });
  // native host (Android) can inject presses: window.hwPress(mask, down)
  window.hwPress = function (mask, down) { if (down) kbMask |= mask; else kbMask &= ~mask; recompute(); };

  // ------------------------------------------------------------ backlight
  let backlight = 1.0;
  function applyBacklight(b) {
    backlight = b;
    // perceived brightness of a PWM-dimmed LCD backlight
    const p = Math.max(0, Math.min(1, b));
    const v = p <= 0 ? 0 : 0.25 + 0.75 * Math.sqrt(p);
    canvas.style.filter = "brightness(" + v.toFixed(3) + ")";
  }

  // ------------------------------------------------------------ audio
  let actx = null, master = null;
  let gain = 1.0;
  function unlockAudio() {
    if (!actx) {
      try {
        actx = new (window.AudioContext || window.webkitAudioContext)();
        master = actx.createGain();
        master.gain.value = gain * 0.6;
        master.connect(actx.destination);
      } catch (e) { actx = null; }
    }
    if (actx && actx.state === "suspended") actx.resume();
  }
  const pcmQueues = new Map(); // id -> {nodes:[], end: time}
  function playPCM(id, rate, data) {
    unlockAudio();
    if (!actx) return;
    if (!data.length) return;
    const buf = actx.createBuffer(1, data.length, rate);
    buf.copyToChannel(data, 0);
    let q = pcmQueues.get(id);
    if (!q) { q = { nodes: [], end: 0 }; pcmQueues.set(id, q); }
    const src = actx.createBufferSource();
    src.buffer = buf;
    src.connect(master);
    const t = Math.max(actx.currentTime + 0.005, q.end);
    src.start(t);
    q.end = t + buf.duration;
    q.nodes.push(src);
    src.onended = () => { const i = q.nodes.indexOf(src); if (i >= 0) q.nodes.splice(i, 1); };
  }
  function stopPCM(id) {
    const q = pcmQueues.get(id);
    if (!q) return;
    for (const n of q.nodes) { try { n.stop(); } catch (e) { } }
    pcmQueues.delete(id);
  }
  let mp3 = null;
  function setGain(g) {
    gain = Math.max(0, Math.min(1, g));
    if (master) master.gain.setTargetAtTime(gain * 0.6, actx.currentTime, 0.01);
    if (mp3) mp3.volume = gain;
  }
  function playMP3(path) {
    stopMP3();
    unlockAudio();
    const a = new Audio("vfs/raw?p=" + encodeURIComponent(path));
    a.volume = gain;
    mp3 = a;
    S[1] = 1; pushState();
    a.onended = () => { if (mp3 === a) { mp3 = null; S[1] = 0; pushState(); } };
    a.onerror = () => { if (mp3 === a) { mp3 = null; S[1] = 0; pushState(); } };
    a.play().catch(() => { if (mp3 === a) { mp3 = null; S[1] = 0; pushState(); } });
  }
  function stopMP3() {
    if (mp3) { try { mp3.pause(); } catch (e) { } mp3 = null; }
    S[1] = 0; pushState();
  }

  // ------------------------------------------------------------ battery
  function pollBattery() {
    fetch("api/battery", { cache: "no-store" }).then(r => r.ok ? r.json() : null).then(j => {
      if (j) { S[2] = j.pct | 0; S[3] = j.chg ? 1 : 0; pushState(); }
    }).catch(() => { });
  }
  pollBattery();
  setInterval(pollBattery, 30000);

  // ------------------------------------------------------------ worker
  let worker = null;
  function start(hard) {
    if (worker) { worker.terminate(); worker = null; }
    for (const id of Array.from(pcmQueues.keys())) stopPCM(id);
    stopMP3();
    if (hard) {
      rtcOff = Y2K - Date.now() / 1000;
      bootTime = performance.now();
      applyBacklight(1.0);
    }
    fetch("api/boot", { cache: "no-store" }).catch(() => { }).finally(() => {
      const w = new Worker("worker.js");
      worker = w;
      w.onmessage = (e) => onMsg(w, e.data);
      w.onerror = (e) => { console.error("worker error", e.message); };
      w.postMessage({
        t: "init", hard: hard, sab: sab, rtc_off: rtcOff, ds3231_off: ds3231Off,
        mono: (performance.now() - bootTime) / 1000
      });
    });
  }
  function onMsg(w, m) {
    if (w !== worker) return;
    if (DEBUG && m.t !== "frame" && m.t !== "log") {
      console.log("MSG " + m.t + " " + (m.t === "pcm" ? (m.d.length / m.rate).toFixed(3) + "s" : JSON.stringify(m).slice(0, 80)));
    }
    switch (m.t) {
      case "frame": {
        const img = new ImageData(m.d, m.w, m.h);
        ctx.putImageData(img, 0, 0);
        if (typeof m.br === "number" && m.br !== backlight) applyBacklight(m.br);
        break;
      }
      case "bl": applyBacklight(m.br); break;
      case "log": if (window.HostLog) { try { window.HostLog.log(m.s); } catch (e) { } } else console.log(m.s); break;
      case "vol": setGain(m.g); break;
      case "pcm": playPCM(m.id, m.rate, m.d); break;
      case "pcmstop": stopPCM(m.id); break;
      case "mp3": playMP3(m.p); break;
      case "mp3stop": stopMP3(); break;
      case "rtc": rtcOff = m.off; break;
      case "ds3231": ds3231Off = m.off | 0; lsSet("ds3231_off", String(ds3231Off)); break;
      case "reset": setTimeout(() => start(!!m.hard), m.hard ? 300 : 30); break;
      case "fatal": console.error(m.s); break;
      case "led": break;
    }
  }
  window.hwReset = function () { start(true); };

  // ------------------------------------------------------------ card slot sheet
  // (long press on the screen)
  const sheet = document.getElementById("sheet");
  const dimfile = document.getElementById("dimfile");
  async function txt(u) { try { const r = await fetch(u, { cache: "no-store" }); return r.ok ? r.text() : ""; } catch (e) { return ""; } }
  async function openSheet() {
    const slot = (await txt("api/slot")) || "sd";
    const dimSize = parseInt(await txt("api/dim/info"), 10) || 0;
    const nfc = (await txt("api/nfc/info")) === "1";
    for (const b of sheet.querySelectorAll("[data-slot]")) {
      b.querySelector(".mark").textContent = b.dataset.slot === slot ? "\u2713" : "";
      if (b.dataset.slot === "dim") b.disabled = dimSize === 0;
    }
    document.getElementById("dimsub").textContent = dimSize ? ("image chargée, " + Math.round(dimSize / 1024) + " Ko") : "aucune image chargée";
    document.getElementById("nfcnote").textContent = nfc
      ? "Module NFC PN532 : relié au NFC du téléphone."
      : "Module NFC PN532 : absent (ce téléphone n'a pas de NFC).";
    sheet.classList.add("open");
  }
  function closeSheet() { sheet.classList.remove("open"); }
  async function setSlot(m) {
    await txt("api/slot/set?m=" + m);
    closeSheet();
    start(true);
  }
  function b64url(u8) {
    let bin = "";
    for (let i = 0; i < u8.length; i += 0x8000) bin += String.fromCharCode.apply(null, u8.subarray(i, i + 0x8000));
    return btoa(bin).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
  }
  dimfile.addEventListener("change", async () => {
    const f = dimfile.files && dimfile.files[0];
    dimfile.value = "";
    if (!f) return;
    const buf = new Uint8Array(await f.arrayBuffer());
    const note = document.getElementById("dimsub");
    const CH = 24576;
    for (let i = 0; i < buf.length; i += CH) {
      note.textContent = "chargement… " + Math.round(100 * i / buf.length) + " %";
      const ok = await txt("api/dim/upload?o=" + i + (i === 0 ? "&t=1" : "") + "&d=" + b64url(buf.subarray(i, i + CH)));
      if (ok === null) break;
    }
    await txt("api/dim/commit");
    await setSlot("dim");
  });
  sheet.addEventListener("click", (e) => {
    if (e.target === sheet) { closeSheet(); return; }
    const b = e.target.closest("button");
    if (!b) return;
    if (b.dataset.slot) setSlot(b.dataset.slot);
    else if (b.dataset.act === "dimload") dimfile.click();
    else if (b.dataset.act === "reset") { closeSheet(); start(true); }
    else if (b.dataset.act === "close") closeSheet();
  });
  let lpTimer = null;
  canvas.addEventListener("pointerdown", () => {
    clearTimeout(lpTimer);
    lpTimer = setTimeout(openSheet, 700);
  });
  for (const ev of ["pointerup", "pointercancel", "pointerleave"]) {
    canvas.addEventListener(ev, () => clearTimeout(lpTimer));
  }
  canvas.addEventListener("contextmenu", (e) => e.preventDefault());
  // suspend the emulated CPU while the app is in the background
  document.addEventListener("visibilitychange", () => {
    S[4] = document.hidden ? 1 : 0;
    pushState();
    if (actx) { if (document.hidden) actx.suspend(); else actx.resume(); }
    if (mp3) { if (document.hidden) mp3.pause(); else mp3.play().catch(() => { }); }
  });
  start(true);
})();
