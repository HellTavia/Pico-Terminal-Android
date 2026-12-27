// worker.js - runs the CircuitPython program with Brython
"use strict";
const T_START = performance.now();
importScripts("brython/brython.js", "brython/brython_stdlib.js", "hw.js");
const T_LOADED = performance.now();

self.onmessage = function (e) {
  const m = e.data;
  if (m.t !== "init") return;
  self.onmessage = null;
  HW.init(m);
  console.log("TIMING scripts loaded in " + (T_LOADED - T_START).toFixed(0) + " ms");
  const P = HW.prefix;
  try {
    __BRYTHON__.runPythonSource(
      "import sys\nsys.path[:] = ['" + P + "py', '" + P + "c', '" + P + "c/lib']\nimport _boot\n_boot.main(" + (m.hard ? "True" : "False") + ")\n",
      { pythonpath: [P + "py", P + "c", P + "c/lib"], debug: 1 }
    );
  } catch (err) {
    let msg = String(err);
    try {
      if (err.__class__ || err.ob_type) msg = __BRYTHON__.builtins.repr(err);
    } catch (e2) { }
    HW.write("\n[runtime error] " + msg + "\n");
    self.postMessage({ t: "fatal", s: msg + "\n" + (err.stack || "") });
  }
};
self.postMessage({ t: "ready" });
