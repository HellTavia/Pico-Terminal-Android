// hw.js - emulated Raspberry Pi Pico 2 W hardware for CircuitPython code
// Runs inside the Web Worker, next to Brython. Python shims (py/*.py) call
// into self.HW.
"use strict";

(function () {
  const HW = {};
  self.HW = HW;

  // ------------------------------------------------------------------
  // Host bridge: synchronous XHR to the host (Android WebView interceptor
  // or the dev server).
  // ------------------------------------------------------------------
  // directory of worker.js, e.g. "http://127.0.0.1:1234/<token>/"
  const BASE = self.location.href.replace(/[^\/]*$/, "");
  HW.prefix = new URL(BASE).pathname;

  function xhr(method, url, body, binary) {
    const r = new XMLHttpRequest();
    r.open(method, BASE + url, false);
    if (binary) r.responseType = "arraybuffer";
    try {
      r.send(body === undefined ? null : body);
    } catch (e) {
      return { status: 0, data: null };
    }
    return { status: r.status, data: binary ? r.response : r.responseText };
  }
  HW.xhr = xhr;
  const enc = encodeURIComponent;

  // ------------------------------------------------------------------
  // Time
  // ------------------------------------------------------------------
  const T0 = performance.now();
  HW.monotonic = function () {
    return (performance.now() - T0) / 1000 + HW._mono_offset;
  };
  HW._mono_offset = 0;
  HW.monotonic_ns = function () {
    return Math.floor(((performance.now() - T0) / 1000 + HW._mono_offset) * 1e9);
  };
  HW.ticks_ms = function () {
    return Math.floor(performance.now() - T0 + HW._mono_offset * 1000) & 0x3fffffff;
  };
  // wall clock (phone local time) in seconds since epoch, local
  HW.local_epoch = function () {
    const d = new Date();
    return Math.floor(d.getTime() / 1000) - d.getTimezoneOffset() * 60;
  };

  let sleepArr = null;
  HW.sleep = function (sec) {
    if (!(sec > 0)) { HW.idle(); return; }
    const end = performance.now() + sec * 1000;
    while (true) {
      HW.idle();
      const left = end - performance.now();
      if (left <= 0) break;
      const chunk = Math.min(left, 20);
      if (sleepArr) {
        Atomics.wait(sleepArr, 0, 0, chunk);
      } else {
        const e2 = performance.now() + chunk;
        while (performance.now() < e2) { /* busy */ }
      }
    }
  };

  // ------------------------------------------------------------------
  // Input / state shared with the UI thread
  //   SAB layout (Int32): [0]=buttons, [1]=mp3 playing, [2]=battery pct,
  //                       [3]=charging, [4]=sleep dummy
  // ------------------------------------------------------------------
  let shared = null;
  let lastPoll = 0, cached = { b: 0, a: 0, bat: 100, chg: 1 };
  HW.state = function () {
    if (shared) {
      return { b: shared[0], a: shared[1], bat: shared[2], chg: shared[3], p: shared[4] };
    }
    const now = performance.now();
    if (now - lastPoll > 8) {
      lastPoll = now;
      const r = xhr("GET", "api/state");
      if (r.status === 200) {
        try { cached = JSON.parse(r.data); } catch (e) { }
      }
    }
    return cached;
  };
  HW.buttons = function () { HW.idle(); return HW.state().b | 0; };

  // ------------------------------------------------------------------
  // Messages to UI thread
  // ------------------------------------------------------------------
  function post(msg, transfer) { self.postMessage(msg, transfer || []); }
  HW.post = post;

  // periodic housekeeping while Python is busy (auto refresh etc)
  let lastIdle = 0;
  HW.idleHooks = [];
  HW.idle = function () {
    const now = performance.now();
    if (now - lastIdle < 15) return;
    lastIdle = now;
    // app in background: hold the emulated CPU
    let st = HW.state();
    while (st.p) {
      if (sleepArr) Atomics.wait(sleepArr, 0, 0, 250);
      else { const e2 = performance.now() + 250; while (performance.now() < e2) { } }
      lastPoll = 0;
      st = HW.state();
    }
    for (const h of HW.idleHooks) {
      try { h(now); } catch (e) { console.error(e); }
    }
  };

  // ------------------------------------------------------------------
  // Console (stdout)
  // ------------------------------------------------------------------
  const CON_COLS = 53, CON_ROWS = 20;
  HW.con = { lines: [""], dirty: true };
  HW.write = function (s) {
    s = String(s);
    post({ t: "log", s: s });
    const L = HW.con.lines;
    for (const ch of s) {
      if (ch === "\n") { L.push(""); continue; }
      if (ch === "\r") { L[L.length - 1] = ""; continue; }
      if (L[L.length - 1].length >= CON_COLS) L.push("");
      L[L.length - 1] += ch;
    }
    while (L.length > CON_ROWS) L.shift();
    HW.con.dirty = true;
  };

  // ------------------------------------------------------------------
  // Filesystem (virtual CIRCUITPY at "/" and SD card at "/sd")
  // ------------------------------------------------------------------
  HW.fs_stat = function (p) {
    const r = xhr("GET", "vfs/stat?p=" + enc(p));
    if (r.status !== 200) return false;
    return r.data; // "f size mtime" or "d 0 mtime"
  };
  HW.fs_list = function (p) {
    const r = xhr("GET", "vfs/list?p=" + enc(p));
    if (r.status !== 200) return false;
    return r.data; // newline separated
  };
  HW.fs_read = function (p, off, n) {
    const r = xhr("GET", "vfs/read?p=" + enc(p) + "&o=" + off + "&n=" + n, undefined, true);
    if (r.status !== 200) return false;
    return new Uint8Array(r.data);
  };
  // returns a plain JS array of numbers (what Brython bytes use internally)
  HW.fs_read_arr = function (p, off, n) {
    const u = HW.fs_read(p, off, n);
    if (u === false) return false;
    return Array.from(u);
  };
  function b64(u8, a, b) {
    let bin = "";
    for (let i = a; i < b; i += 0x8000) {
      bin += String.fromCharCode.apply(null, u8.subarray(i, Math.min(b, i + 0x8000)));
    }
    return btoa(bin).replace(/\+/g, "-").replace(/\//g, "_").replace(/=+$/, "");
  }
  HW.b64 = b64;
  // WebView request interception cannot see request bodies, so data is
  // sent in the query string, in chunks.
  HW.fs_write = function (p, off, arr, trunc) {
    const src = src_of(arr) || [];
    const u = src instanceof Uint8Array ? src : Uint8Array.from(src);
    const CH = 24576;
    let status = 200;
    let i = 0;
    do {
      const j = Math.min(u.length, i + CH);
      const r = xhr("GET", "vfs/write?p=" + enc(p) + "&o=" + (off + i) + ((trunc && i === 0) ? "&t=1" : "") + "&d=" + b64(u, i, j));
      status = r.status;
      if (status !== 200) break;
      i = j;
    } while (i < u.length);
    return status;
  };
  HW.fs_op = function (op, p, q) {
    const r = xhr("GET", "vfs/" + op + "?p=" + enc(p) + (q ? "&q=" + enc(q) : ""));
    return r.status;
  };

  // ------------------------------------------------------------------
  // Phone NFC (backs the emulated PN532) and card slot (SD / DiM card)
  // ------------------------------------------------------------------
  HW.nfc_info = function () {
    const r = xhr("GET", "api/nfc/info");
    if (r.status !== 200) return "0";
    return r.data;  // "1" when the phone has NFC
  };
  HW.nfc_cmd = function (op) { return xhr("GET", "api/nfc/" + op).status; };
  HW.nfc_poll = function (fresh) {
    const r = xhr("GET", "api/nfc/poll" + (fresh ? "?fresh=1" : ""));
    if (r.status !== 200) return false;
    return r.data;  // "uidhex atqahex sak"
  };
  // returns JS array of response bytes, or a negative status
  HW.nfc_tx = function (arr, timeoutMs) {
    const u = Uint8Array.from(src_of(arr) || []);
    const r = xhr("GET", "api/nfc/tx?t=" + (timeoutMs | 0) + "&d=" + b64(u, 0, u.length), undefined, true);
    if (r.status !== 200) return -r.status;
    return Array.from(new Uint8Array(r.data));
  };
  HW.slot = function () {
    const r = xhr("GET", "api/slot");
    return r.status === 200 ? r.data : "sd";
  };
  HW.dim_read = function (off, n) {
    const r = xhr("GET", "api/dim/read?o=" + off + "&n=" + n, undefined, true);
    if (r.status !== 200) return false;
    return Array.from(new Uint8Array(r.data));
  };
  HW.dim_write = function (off, arr) {
    const u = Uint8Array.from(src_of(arr) || []);
    return xhr("GET", "api/dim/write?o=" + off + "&d=" + b64(u, 0, u.length)).status;
  };
  HW.dim_erase = function (off, n) {
    return xhr("GET", "api/dim/erase?o=" + off + "&n=" + n).status;
  };

  // ------------------------------------------------------------------
  // Non-volatile memory (microcontroller.nvm), 4096 bytes
  // ------------------------------------------------------------------
  let nvm = null;
  HW.nvm_load = function () {
    if (nvm) return;
    nvm = new Uint8Array(4096).fill(0xff);
    const r = xhr("GET", "api/nvm", undefined, true);
    if (r.status === 200 && r.data && r.data.byteLength) {
      const u = new Uint8Array(r.data);
      nvm.set(u.subarray(0, 4096));
    }
  };
  HW.nvm_get = function (i) { HW.nvm_load(); return nvm[i]; };
  HW.nvm_set = function (i, v) {
    HW.nvm_load();
    nvm[i] = v & 0xff;
    HW._nvm_dirty = true;
  };
  HW.nvm_flush = function () {
    if (!HW._nvm_dirty) return;
    HW._nvm_dirty = false;
    xhr("GET", "api/nvmset?d=" + b64(nvm, 0, nvm.length));
  };

  // ------------------------------------------------------------------
  // Resets
  // ------------------------------------------------------------------
  HW.reset = function (hard) {
    HW.nvm_flush();
    post({ t: "reset", hard: !!hard });
  };

  // ------------------------------------------------------------------
  // Audio: PIO tone program emulation + MP3 playback + volume PWM
  // ------------------------------------------------------------------
  HW.volume = function (gain) { post({ t: "vol", g: gain }); };
  HW.mp3_play = function (path) { if (shared) shared[1] = 1; else cached.a = 1; post({ t: "mp3", p: path }); };
  HW.mp3_stop = function () { if (shared) shared[1] = 0; else cached.a = 0; post({ t: "mp3stop" }); };
  HW.mp3_playing = function () { HW.idle(); return HW.state().a ? true : false; };

  // A small RP2040/RP2350 PIO interpreter, used to turn what the
  // firmware writes to a state machine into an audio waveform for the
  // pin the state machine drives (first_set_pin / first_out_pin ...).
  HW.pio_new = function (prog, freq, opts) {
    return { prog: Array.from(prog), freq: freq, id: Math.random() };
  };
  HW.pio_sound = function (sm, words, sampleRate) {
    // Executes the program with the given TX words; records the pin level
    // (set pins bit0) over time and resamples to sampleRate.
    const prog = sm.prog;
    const freq = sm.freq;
    const out = [];
    let x = 0, y = 0, osr = 0, osrCount = 32, pc = 0, pin = 0;
    let wi = 0;
    let cycles = 0;
    const maxCycles = freq * 30; // safety: 30 s
    const step = freq / sampleRate;
    let acc = 0, accN = 0, nextSample = step;
    function tick(n) {
      for (let i = 0; i < n; i++) {
        acc += pin; accN++;
        cycles++;
        if (cycles >= nextSample) {
          out.push(accN ? acc / accN : 0);
          acc = 0; accN = 0; nextSample += step;
        }
      }
    }
    let guard = 0;
    while (cycles < maxCycles) {
      const ins = prog[pc];
      const op = (ins >> 13) & 7;
      const delay = (ins >> 8) & 0x1f; // assume no side-set
      let nextPc = (pc + 1) % prog.length;
      let stalled = false;
      switch (op) {
        case 0: { // JMP
          const cond = (ins >> 5) & 7, addr = ins & 0x1f;
          let take = false;
          switch (cond) {
            case 0: take = true; break;
            case 1: take = (x === 0); break;
            case 2: take = (x !== 0); x = (x - 1) >>> 0; break;
            case 3: take = (y === 0); break;
            case 4: take = (y !== 0); y = (y - 1) >>> 0; break;
            case 5: take = (x !== y); break;
            case 6: take = true; break; // PIN: not wired
            case 7: take = (osrCount < 32); break;
          }
          if (take) nextPc = addr;
          break;
        }
        case 4: { // PUSH/PULL
          if (ins & 0x80) { // PULL
            if (wi < words.length) { osr = words[wi++] >>> 0; osrCount = 0; }
            else { stalled = true; }
          }
          break;
        }
        case 3: { // OUT
          const dst = (ins >> 5) & 7; let bc = ins & 0x1f; if (bc === 0) bc = 32;
          const v = bc === 32 ? osr : (osr & ((1 << bc) - 1)) >>> 0; // shift right (default)
          osr = bc === 32 ? 0 : (osr >>> bc); osrCount += bc;
          if (dst === 1) x = v; else if (dst === 2) y = v; else if (dst === 0) pin = v & 1;
          break;
        }
        case 5: { // MOV
          const dst = (ins >> 5) & 7, opn = (ins >> 3) & 3, src = ins & 7;
          let v = 0;
          if (src === 1) v = x; else if (src === 2) v = y; else if (src === 7) v = osr; else if (src === 3) v = 0;
          if (opn === 1) v = (~v) >>> 0;
          if (dst === 1) x = v >>> 0; else if (dst === 2) y = v >>> 0; else if (dst === 7) { osr = v >>> 0; osrCount = 0; }
          else if (dst === 0) pin = v & 1;
          break;
        }
        case 7: { // SET
          const dst = (ins >> 5) & 7, data = ins & 0x1f;
          if (dst === 0) pin = data & 1; else if (dst === 1) x = data; else if (dst === 2) y = data;
          break;
        }
        default: break; // WAIT/IN/IRQ ignored
      }
      if (stalled) break;
      tick(1 + delay);
      pc = nextPc;
      if (++guard > 200000000) break;
    }
    if (accN) out.push(acc / accN);
    return out;
  };
  HW.pio_play = function (sm, wordsArr) {
    const words = Array.from(wordsArr);
    const rate = 44100;
    const lv = HW.pio_sound(sm, words, rate);
    const f = new Float32Array(lv.length);
    // pin level 0..1 -> AC coupled speaker signal (DC blocking filter)
    let px = 0, py = 0;
    for (let i = 0; i < lv.length; i++) {
      const x = lv[i];
      const y = x - px + 0.995 * py;
      px = x; py = y;
      f[i] = y;
    }
    post({ t: "pcm", id: sm.id, rate: rate, d: f }, [f.buffer]);
  };
  HW.pio_stop = function (sm) { post({ t: "pcmstop", id: sm.id }); };

  // ------------------------------------------------------------------
  // displayio core: bitmaps, palettes, tilegrids, groups, rendering
  // ------------------------------------------------------------------
  const D = {};
  HW.D = D;

  D.bitmap = function (w, h, bits) {
    const n = w * h;
    let data;
    if (bits <= 8) data = new Uint8Array(n);
    else if (bits <= 16) data = new Uint16Array(n);
    else data = new Uint32Array(n);
    const mask = bits >= 32 ? 0xffffffff : ((1 << bits) - 1) >>> 0;
    return { k: "bm", w: w, h: h, bits: bits, mask: mask, data: data };
  };
  D.bset = function (b, i, v) { b.data[i] = v; };
  D.bget = function (b, i) { return b.data[i]; };
  D.bfill = function (b, v) { b.data.fill(v); };
  D.palette = function (n) {
    return { k: "pal", n: n, c: new Uint32Array(n), tr: new Uint8Array(n) };
  };
  D.pset = function (p, i, c) { p.c[i] = c; };
  D.pget = function (p, i) { return p.c[i]; };
  D.ptr = function (p, i, f) { p.tr[i] = f; };
  D.ptrget = function (p, i) { return p.tr[i]; };
  D.cc = function (cs) { return { k: "cc", cs: cs, tc: -1 }; };
  D.ccconv = function (cc, v) { const c = shade({ k: "cc", cs: cc.cs, tc: -1 }, v); return c < 0 ? 0 : c; };
  D.tget = function (t, i) { return t.tiles[i]; };
  D.tset = function (t, i, v) { t.tiles[i] = v; };
  function src_of(x) { return (x && x.source) ? x.source : x; }
  HW.src_of = src_of;
  D.tilegrid = function (bm, sh, w, h, tw, th, deftile, x, y) {
    const t = new Uint8Array(w * h).fill(deftile & 0xff);
    const bwt = tw ? Math.floor(bm.w / tw) : 0;
    return {
      k: "tg", bm: bm, sh: sh, w: w, h: h, tw: tw, th: th, tiles: t, bwt: bwt,
      x: x, y: y, hidden: false, fx: false, fy: false, tr: false
    };
  };
  D.group = function (scale, x, y) {
    return { k: "g", ch: [], scale: scale, x: x, y: y, hidden: false };
  };
  D.gins = function (g, i, c) { g.ch.splice(i, 0, c); };
  D.gdel = function (g, i) { g.ch.splice(i, 1); };
  D.gset = function (g, i, c) { g.ch[i] = c; };
  D.gclear = function (g) { g.ch.length = 0; };

  // -------- bitmaptools --------
  D.arrayblit = function (bm, src, esize, x1, y1, x2, y2, skip, skipv) {
    src = src_of(src);
    let p = 0;
    const W = bm.w, data = bm.data, mask = bm.mask;
    for (let y = y1; y < y2; y++) {
      let o = y * W + x1;
      for (let x = x1; x < x2; x++, o++) {
        let v;
        if (esize === 1) { v = src[p]; p++; }
        else if (esize === 2) { v = src[p] | (src[p + 1] << 8); p += 2; }
        else { v = (src[p] | (src[p + 1] << 8) | (src[p + 2] << 16) | (src[p + 3] << 24)) >>> 0; p += 4; }
        if (!skip || v !== skipv) data[o] = (v & mask) >>> 0;
      }
    }
  };
  D.readinto = function (bm, src, bpp, esize, revpix, swap, revrows) {
    src = src_of(src);
    const W = bm.w, H = bm.h, data = bm.data, mask = bm.mask;
    const epr = Math.floor((W * bpp + esize * 8 - 1) / (esize * 8));
    const rowsize = esize * epr;
    const row = new Uint8Array(rowsize + 4);
    for (let y = 0; y < H; y++) {
      const base = y * rowsize;
      for (let i = 0; i < rowsize; i++) row[i] = src[base + i];
      if (swap) {
        if (esize === 2) for (let i = 0; i + 1 < rowsize; i += 2) { const t = row[i]; row[i] = row[i + 1]; row[i + 1] = t; }
        else if (esize === 4) for (let i = 0; i + 3 < rowsize; i += 4) {
          let t = row[i]; row[i] = row[i + 3]; row[i + 3] = t; t = row[i + 1]; row[i + 1] = row[i + 2]; row[i + 2] = t;
        }
      }
      const yd = revrows ? H - 1 - y : y;
      let o = yd * W;
      for (let x = 0; x < W; x++) {
        let v = 0;
        switch (bpp) {
          case 1: v = (row[x >> 3] >> (revpix ? (7 - (x & 7)) : (x & 7))) & 1; break;
          case 2: v = (row[x >> 2] >> (2 * (revpix ? (3 - (x & 3)) : (x & 3)))) & 3; break;
          case 4: v = (row[x >> 1] >> (4 * (revpix ? (1 - (x & 1)) : (x & 1)))) & 15; break;
          case 8: v = row[x]; break;
          case 16: v = row[2 * x] | (row[2 * x + 1] << 8); break;
          case 24: v = (row[3 * x] << 16) | (row[3 * x + 1] << 8) | row[3 * x + 2]; break;
          case 32: v = (row[4 * x] | (row[4 * x + 1] << 8) | (row[4 * x + 2] << 16) | (row[4 * x + 3] << 24)) >>> 0; break;
        }
        data[o + x] = (v & mask) >>> 0;
      }
    }
  };
  D.blit = function (dst, src, x, y, x1, y1, x2, y2, sks, skv, skd, skdv) {
    // mirrors shared-module/bitmaptools common_hal_bitmaptools_blit
    const xs = x, ys = y;
    for (let yy = y1; yy < y2; yy++) {
      const yd = ys + (yy - y1);
      if (yd < 0 || yd >= dst.h) continue;
      for (let xx = x1; xx < x2; xx++) {
        const xd = xs + (xx - x1);
        if (xd < 0 || xd >= dst.w) continue;
        const v = src.data[yy * src.w + xx];
        if (sks && v === skv) continue;
        const di = yd * dst.w + xd;
        if (skd && dst.data[di] === skdv) continue;
        dst.data[di] = v;
      }
    }
  };
  D.bits_load = function (bm, packed) {
    packed = src_of(packed);
    const W = bm.w, H = bm.h, bpr = (W + 7) >> 3;
    for (let y = 0; y < H; y++) for (let x = 0; x < W; x++)
      bm.data[y * W + x] = (packed[y * bpr + (x >> 3)] >> (7 - (x & 7))) & 1;
  };
  D.fill_region = function (bm, x1, y1, x2, y2, v) {
    for (let y = y1; y < y2; y++) for (let x = x1; x < x2; x++) bm.data[y * bm.w + x] = v;
  };
  D.draw_line = function (bm, x0, y0, x1, y1, v) {
    let dx = Math.abs(x1 - x0), sx = x0 < x1 ? 1 : -1;
    let dy = -Math.abs(y1 - y0), sy = y0 < y1 ? 1 : -1;
    let err = dx + dy;
    for (; ;) {
      if (x0 >= 0 && y0 >= 0 && x0 < bm.w && y0 < bm.h) bm.data[y0 * bm.w + x0] = v;
      if (x0 === x1 && y0 === y1) break;
      const e2 = 2 * err;
      if (e2 >= dy) { err += dy; x0 += sx; }
      if (e2 <= dx) { err += dx; y0 += sy; }
    }
  };

  // -------- renderer --------
  const FBW = 320, FBH = 240;
  let fb = new Uint32Array(FBW * FBH); // 0x00RRGGBB

  function shade(sh, v, out) {
    // returns color or -1 when transparent
    if (sh === null) return v & 0xffffff;
    if (sh.k === "pal") {
      if (v >= sh.n) return -1; // out of range: treated as transparent
      if (sh.tr[v]) return -1;
      return sh.c[v];
    }
    if (sh.k === "cc") {
      if (sh.tc >= 0 && v === sh.tc) return -1;
      if (sh.cs === "RGB565") {
        const r = (v >> 11) & 0x1f, g = (v >> 5) & 0x3f, b = v & 0x1f;
        return ((r << 3 | r >> 2) << 16) | ((g << 2 | g >> 4) << 8) | (b << 3 | b >> 2);
      }
      if (sh.cs === "RGB565_SWAPPED") {
        v = ((v & 0xff) << 8) | ((v >> 8) & 0xff);
        const r = (v >> 11) & 0x1f, g = (v >> 5) & 0x3f, b = v & 0x1f;
        return ((r << 3 | r >> 2) << 16) | ((g << 2 | g >> 4) << 8) | (b << 3 | b >> 2);
      }
      if (sh.cs === "L8") return (v & 0xff) * 0x010101;
      return v & 0xffffff;
    }
    return v & 0xffffff;
  }

  function drawTileGrid(tg, ox, oy, scale) {
    if (!tg.tw || !tg.th || !tg.bwt) return;
    const gw = tg.w * tg.tw, gh = tg.h * tg.th; // in tile pixels
    const W = (tg.tr ? gh : gw) * scale, H = (tg.tr ? gw : gh) * scale;
    const x0 = ox + tg.x * scale, y0 = oy + tg.y * scale;
    const sx0 = Math.max(0, x0), sy0 = Math.max(0, y0);
    const sx1 = Math.min(FBW, x0 + W), sy1 = Math.min(FBH, y0 + H);
    if (sx0 >= sx1 || sy0 >= sy1) return;
    const bm = tg.bm, bdata = bm.data, bw = bm.w;
    const sh = tg.sh, tw = tg.tw, th = tg.th, tiles = tg.tiles, gtw = tg.w, bwt = tg.bwt;
    let fx = tg.fx, fy = tg.fy;
    if (tg.tr) { const t = fx; fx = fy; fy = t; }
    for (let py = sy0; py < sy1; py++) {
      let v = py - y0;
      if (fy) v = H - 1 - v;
      for (let px = sx0; px < sx1; px++) {
        let u = px - x0;
        if (fx) u = W - 1 - u;
        let ix, iy;
        if (tg.tr) { ix = v; iy = u; } else { ix = u; iy = v; }
        const lx = (ix / scale) | 0, ly = (iy / scale) | 0;
        const tx = (lx / tw) | 0, ty = (ly / th) | 0;
        const tile = tiles[ty * gtw + tx];
        const bx = (tile % bwt) * tw + (lx % tw);
        const by = ((tile / bwt) | 0) * th + (ly % th);
        let pv = 0;
        if (bx < bw && by < bm.h) pv = bdata[by * bw + bx];
        const c = shade(sh, pv);
        if (c >= 0) fb[py * FBW + px] = c;
      }
    }
  }

  function drawGroup(g, ox, oy, scale) {
    if (g.hidden) return;
    const ch = g.ch;
    for (let i = 0; i < ch.length; i++) {
      const c = ch[i];
      if (c.hidden) continue;
      if (c.k === "g") drawGroup(c, ox + c.x * scale, oy + c.y * scale, scale * c.scale);
      else if (c.k === "tg") drawTileGrid(c, ox, oy, scale);
    }
  }

  // terminal font (filled by py side from the BuiltinFont data)
  HW.termfont = null;
  function drawConsole() {
    const f = HW.termfont;
    if (!f) return;
    const L = HW.con.lines;
    for (let r = 0; r < L.length; r++) {
      const s = L[r];
      for (let c = 0; c < s.length; c++) {
        const cp = s.charCodeAt(c);
        let gi = (cp >= 0x20 && cp <= 0x7e) ? cp - 0x20 : -1;
        if (gi < 0) continue;
        for (let yy = 0; yy < f.th; yy++) {
          for (let xx = 0; xx < f.tw; xx++) {
            const bit = f.bm.data[yy * f.bm.w + gi * f.tw + xx];
            if (bit) {
              const X = c * f.tw + xx, Y = r * f.th + yy;
              if (X < FBW && Y < FBH) fb[Y * FBW + X] = 0xffffff;
            }
          }
        }
      }
    }
  }

  // root: JS group, "TERM" for the CircuitPython terminal, or null
  HW.render = function (root, brightness) {
    fb.fill(0);
    if (root === "TERM") drawConsole();
    else if (root) drawGroup(root, root.x, root.y, root.scale);
    // to RGBA with RGB565 quantisation of the ST7789
    const rgba = new Uint8ClampedArray(FBW * FBH * 4);
    for (let i = 0, j = 0; i < fb.length; i++, j += 4) {
      const c = fb[i];
      let r = (c >> 16) & 0xff, g = (c >> 8) & 0xff, b = c & 0xff;
      r = r & 0xf8; r |= r >> 5;
      g = g & 0xfc; g |= g >> 6;
      b = b & 0xf8; b |= b >> 5;
      rgba[j] = r; rgba[j + 1] = g; rgba[j + 2] = b; rgba[j + 3] = 255;
    }
    post({ t: "frame", w: FBW, h: FBH, d: rgba, br: brightness }, [rgba.buffer]);
  };
  HW.backlight = function (b) { post({ t: "bl", br: b }); };

  // ------------------------------------------------------------------
  // init
  // ------------------------------------------------------------------
  // RTC: seconds (naive local) = wall clock + offset, kept by the UI
  // thread across soft reloads.
  HW.rtc_off = 0;
  HW.rtc_now = function () { return Date.now() / 1000 + HW.rtc_off; };
  HW.rtc_set = function (t) { HW.rtc_off = t - Date.now() / 1000; post({ t: "rtc", off: HW.rtc_off }); };
  HW.ds3231_offset = 0;

  HW.init = function (opts) {
    HW.rtc_off = opts.rtc_off;
    HW.ds3231_offset = opts.ds3231_off || 0;
    HW._mono_offset = opts.mono || 0;
    if (opts.sab) {
      shared = new Int32Array(opts.sab);
    }
    try {
      if (typeof SharedArrayBuffer !== "undefined" && self.crossOriginIsolated) {
        sleepArr = new Int32Array(new SharedArrayBuffer(4));
      }
    } catch (e) { sleepArr = null; }
    HW.hard = !!opts.hard;
  };
})();
