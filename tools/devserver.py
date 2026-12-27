#!/usr/bin/env python3
"""Development host for the Pico-Terminal web runtime (mirrors the
Android WebView request interceptor)."""
import base64
import http.server
import json
import mimetypes
import os
import shutil
import sys
import threading
import urllib.parse

REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
WEB = os.path.join(REPO, "web")
C_BASE = os.environ.get("CIRCUITPY", os.path.join(REPO, "fs", "CIRCUITPY"))
SD_BASE = os.environ.get("SD", os.path.join(REPO, "fs", "sd"))
DATA = sys.argv[2] if len(sys.argv) > 2 else os.path.join(REPO, "devdata")
PORT = int(sys.argv[1]) if len(sys.argv) > 1 else 8800


class Root:
    def __init__(self, base, overlay):
        self.base = base
        self.ov = overlay
        os.makedirs(overlay, exist_ok=True)
        self.tfile = os.path.join(overlay, ".tombstones")
        try:
            self.tomb = set(json.load(open(self.tfile)))
        except Exception:
            self.tomb = set()

    def _save(self):
        json.dump(sorted(self.tomb), open(self.tfile, "w"))

    def _tombed(self, rel):
        parts = rel.split("/")
        for i in range(1, len(parts) + 1):
            if "/".join(parts[:i]) in self.tomb:
                return True
        return False

    def locate(self, rel):
        """-> real path or None"""
        if rel == "":
            return self.ov
        o = os.path.join(self.ov, rel)
        if os.path.exists(o):
            return o
        if self._tombed(rel):
            return None
        b = os.path.join(self.base, rel)
        if os.path.exists(b):
            return b
        return None

    def isdir(self, rel):
        if rel == "":
            return True
        p = self.locate(rel)
        return p is not None and os.path.isdir(p)

    def stat(self, rel):
        if rel == "":
            return ("d", 0, 946684800)
        p = self.locate(rel)
        if p is None:
            return None
        if os.path.isdir(p):
            return ("d", 0, int(os.path.getmtime(p)))
        return ("f", os.path.getsize(p), int(os.path.getmtime(p)))

    def listdir(self, rel):
        if not self.isdir(rel):
            return None
        names = set()
        o = os.path.join(self.ov, rel) if rel else self.ov
        if os.path.isdir(o):
            names.update(n for n in os.listdir(o) if n != ".tombstones")
        if not self._tombed(rel) if rel else True:
            b = os.path.join(self.base, rel) if rel else self.base
            if os.path.isdir(b):
                for n in os.listdir(b):
                    r = (rel + "/" + n) if rel else n
                    if not self._tombed(r):
                        names.add(n)
        return sorted(names)

    def read(self, rel, off, n):
        p = self.locate(rel)
        if p is None or os.path.isdir(p):
            return None
        with open(p, "rb") as f:
            f.seek(off)
            return f.read(n)

    def _ensure_ov_parent(self, rel):
        parent = os.path.dirname(rel)
        if parent and not self.isdir(parent):
            return False
        os.makedirs(os.path.join(self.ov, parent), exist_ok=True)
        return True

    def write(self, rel, off, data, trunc):
        if not self._ensure_ov_parent(rel):
            return 404
        o = os.path.join(self.ov, rel)
        if os.path.isdir(o):
            return 409
        if not os.path.exists(o):
            src = self.locate(rel)
            if src is not None and not trunc and os.path.isfile(src):
                shutil.copyfile(src, o)
            else:
                open(o, "wb").close()
        self.tomb.discard(rel)
        self._save()
        with open(o, "r+b") as f:
            if trunc:
                f.truncate(0)
            f.seek(off)
            f.write(data)
        return 200

    def remove(self, rel):
        p = self.locate(rel)
        if p is None:
            return 404
        if os.path.isdir(p):
            return 409
        o = os.path.join(self.ov, rel)
        if os.path.exists(o):
            os.remove(o)
        if os.path.exists(os.path.join(self.base, rel)):
            self.tomb.add(rel)
            self._save()
        return 200

    def mkdir(self, rel):
        if self.locate(rel) is not None:
            return 409
        if not self._ensure_ov_parent(rel):
            return 404
        os.makedirs(os.path.join(self.ov, rel), exist_ok=True)
        self.tomb.discard(rel)
        self._save()
        return 200

    def rmdir(self, rel):
        if not self.isdir(rel):
            return 404
        if self.listdir(rel):
            return 400
        o = os.path.join(self.ov, rel)
        if os.path.isdir(o):
            os.rmdir(o)
        if os.path.isdir(os.path.join(self.base, rel)):
            self.tomb.add(rel)
            self._save()
        return 200


C = Root(C_BASE, os.path.join(DATA, "circuitpy"))
SD = Root(SD_BASE, os.path.join(DATA, "sd"))
STATE = {"b": 0, "a": 0, "bat": 100, "chg": 1, "p": 0}
SEQ = [(0, 0)]
LOCK = threading.Lock()
MOUNT = {"sd": False}
NVM_FILE = os.path.join(DATA, "nvm.bin")


def resolve(path):
    """absolute emulated path -> (root, rel)"""
    path = "/" + path.strip("/")
    if MOUNT["sd"] and (path == "/sd" or path.startswith("/sd/")):
        return SD, path[4:]
    return C, path[1:]


# ---------------------------------------------------------------- card slot
SLOT_FILE = os.path.join(DATA, "slot.txt")
DIM_FILE = os.path.join(DATA, "dim.bin")


def slot_get():
    try:
        return open(SLOT_FILE).read().strip() or "sd"
    except OSError:
        return "sd"


# ---------------------------------------------------------------- fake NFC tag
# A simulated Vital Bracelet (NTAG-like, PWD_AUTH, AES-CTR encrypted role
# data) so the PN532 path can be exercised without a phone.
import hmac, hashlib

NFC = {"present": False, "auth": False, "started": False}
VB_UID = bytes.fromhex("04A1B2C3D4E5F6")
# The two bracelet secrets are not part of this repository: provide your own.
VB_KEYS = (os.environ.get("VB_KEY1", ""), os.environ.get("VB_KEY2", ""))


def _perm(data):
    T0 = [9, 14, 4, 8, 0, 10, 15, 6, 7, 13, 1, 12, 5, 11, 3, 2]
    return bytes((T0[b & 15] & 15) | ((T0[b >> 4] & 15) << 4) for b in data)


def _vb_derive():
    d1 = _perm(hmac.new(VB_KEYS[0].encode(), VB_UID, hashlib.sha256).digest())
    return hmac.new(VB_KEYS[1].encode(), d1, hashlib.sha256).digest()


def _vb_pages():
    from cryptography.hazmat.primitives.ciphers import Cipher, algorithms, modes
    d2 = _vb_derive()
    key = d2[:16]
    partA = d2[24:32] + VB_UID[:7]
    partB = d2[:15]
    iv = bytes(a ^ b for a, b in zip(partA, partB)) + b"\x00"
    plain = bytearray(0xA0)
    plain[75] = int(os.environ.get("VB_DIM", "12"))   # dim card id (AGUMON)
    plain[73] = 3                                        # digimon index
    plain[129] = 80                                      # mood
    plain[132], plain[133] = 0x01, 0x2C                  # vp 300
    enc = Cipher(algorithms.AES(key), modes.CTR(iv)).encryptor().update(bytes(plain))
    pages = bytearray(0x60 * 4)
    pages[0:7] = VB_UID
    hdr = bytearray(16)
    hdr[5] = 2  # productId: Digimon
    pages[16:32] = hdr
    pages[0x08 * 4:0x08 * 4 + len(enc)] = enc
    return pages


def nfc_tx(data):
    if not NFC["present"]:
        return None
    if data[0] == 0x30 and len(data) >= 2:          # READ 4 pages
        pg = data[1]
        if pg >= 0x08 and not NFC["auth"]:
            return None
        pages = _vb_pages()
        return bytes(pages[pg * 4:pg * 4 + 16]).ljust(16, b"\x00")
    if data[0] == 0x1B and len(data) == 5:          # PWD_AUTH
        if bytes(data[1:5]) == _vb_derive()[28:32]:
            NFC["auth"] = True
            return b"\x80\x80"
        return None
    return None


class H(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    disable_nagle_algorithm = True

    def log_message(self, fmt, *a):
        if os.environ.get("DEVLOG"):
            sys.stderr.write("%s\n" % (fmt % a))

    def _send(self, code, body=b"", ctype="text/plain; charset=utf-8", extra=None):
        if isinstance(body, str):
            body = body.encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cross-Origin-Opener-Policy", "same-origin")
        self.send_header("Cross-Origin-Embedder-Policy", "require-corp")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header("Cache-Control", "no-store")
        for k, v in (extra or {}).items():
            self.send_header(k, v)
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def do_GET(self):
        u = urllib.parse.urlsplit(self.path)
        q = dict(urllib.parse.parse_qsl(u.query, keep_blank_values=True))
        path = urllib.parse.unquote(u.path)
        if path in ("/", "/index.html"):
            return self._file(os.path.join(WEB, "index.html"))
        if path.startswith("/brython/") or path.startswith("/py/") or path in ("/main.js", "/worker.js", "/hw.js"):
            return self._file(os.path.join(WEB, path.lstrip("/")))
        if path.startswith("/c/"):
            root, rel = resolve(path[2:])
            data = root.read(rel, 0, 1 << 30)
            if data is None:
                return self._send(404, "not found")
            return self._send(200, data, "text/x-python; charset=utf-8")
        if path.startswith("/vfs/"):
            return self._vfs(path[5:], q)
        if path.startswith("/api/"):
            return self._api(path[5:], q)
        return self._send(404, "not found")

    def _file(self, p):
        if not os.path.isfile(p):
            return self._send(404, "not found")
        ctype = mimetypes.guess_type(p)[0] or "application/octet-stream"
        if p.endswith(".js"):
            ctype = "text/javascript; charset=utf-8"
        if p.endswith(".py"):
            ctype = "text/x-python; charset=utf-8"
        with open(p, "rb") as f:
            self._send(200, f.read(), ctype)

    def _vfs(self, op, q):
        p = q.get("p", "/")
        if op == "stat":
            root, rel = resolve(p)
            st = root.stat(rel)
            if st is None:
                return self._send(404, "")
            return self._send(200, "%s %d %d" % st)
        if op == "list":
            root, rel = resolve(p)
            names = root.listdir(rel)
            if names is None:
                return self._send(404, "")
            return self._send(200, "\n".join(names))
        if op == "read":
            root, rel = resolve(p)
            data = root.read(rel, int(q.get("o", 0)), int(q.get("n", 0)))
            if data is None:
                return self._send(404, b"")
            return self._send(200, data, "application/octet-stream")
        if op == "raw":
            root, rel = resolve(p)
            data = root.read(rel, 0, 1 << 30)
            if data is None:
                return self._send(404, b"")
            ctype = mimetypes.guess_type(rel)[0] or "application/octet-stream"
            rng = self.headers.get("Range")
            if rng and rng.startswith("bytes="):
                a, _, b = rng[6:].partition("-")
                a = int(a or 0)
                b = int(b) if b else len(data) - 1
                part = data[a:b + 1]
                return self._send(206, part, ctype, {"Content-Range": "bytes %d-%d/%d" % (a, a + len(part) - 1, len(data)),
                                                     "Accept-Ranges": "bytes"})
            return self._send(200, data, ctype, {"Accept-Ranges": "bytes"})
        if op == "write":
            root, rel = resolve(p)
            d = q.get("d", "")
            data = base64.urlsafe_b64decode(d + "=" * (-len(d) % 4)) if d else b""
            return self._send(root.write(rel, int(q.get("o", 0)), data, q.get("t") == "1"), "")
        if op == "remove":
            root, rel = resolve(p)
            return self._send(root.remove(rel), "")
        if op == "mkdir":
            root, rel = resolve(p)
            return self._send(root.mkdir(rel), "")
        if op == "rmdir":
            root, rel = resolve(p)
            return self._send(root.rmdir(rel), "")
        if op == "rename":
            r1, a = resolve(p)
            r2, b = resolve(q.get("q", ""))
            data = r1.read(a, 0, 1 << 30)
            if data is None:
                return self._send(404, "")
            if r2.locate(b) is not None:
                r2.remove(b)
            st = r2.write(b, 0, data, True)
            if st == 200:
                r1.remove(a)
            return self._send(st, "")
        if op == "mount":
            if p == "/sd":
                MOUNT["sd"] = True
            return self._send(200, "")
        return self._send(404, "")

    def _api(self, op, q):
        if op == "state":
            return self._send(200, json.dumps(STATE), "application/json")
        if op == "set":
            with LOCK:
                seq = (int(q.get("e", 0)), int(q.get("s", 0)))
                if seq < SEQ[0]:
                    return self._send(200, "stale")
                SEQ[0] = seq
                for k in ("b", "a", "bat", "chg", "p"):
                    if k in q:
                        STATE[k] = int(q[k])
            return self._send(200, "")
        if op == "boot":
            MOUNT["sd"] = False
            return self._send(200, "")
        if op == "slot":
            return self._send(200, slot_get())
        if op == "slot/set":
            open(SLOT_FILE, "w").write(q.get("m", "sd"))
            return self._send(200, "")
        if op == "dim/info":
            return self._send(200, str(os.path.getsize(DIM_FILE)) if os.path.exists(DIM_FILE) else "0")
        if op == "dim/upload":
            d = q.get("d", "")
            data = base64.urlsafe_b64decode(d + "=" * (-len(d) % 4)) if d else b""
            mode = "wb" if q.get("t") == "1" else "r+b"
            with open(DIM_FILE + ".tmp", mode) as f:
                f.seek(int(q.get("o", 0)))
                f.write(data)
            return self._send(200, "")
        if op == "dim/commit":
            if not os.path.exists(DIM_FILE + ".tmp"):
                return self._send(404, "")
            os.replace(DIM_FILE + ".tmp", DIM_FILE)
            return self._send(200, "")
        if op == "dim/read":
            if not os.path.exists(DIM_FILE):
                return self._send(404, b"")
            with open(DIM_FILE, "rb") as f:
                f.seek(int(q.get("o", 0)))
                return self._send(200, f.read(int(q.get("n", 0))), "application/octet-stream")
        if op == "dim/write":
            d = q.get("d", "")
            data = base64.urlsafe_b64decode(d + "=" * (-len(d) % 4)) if d else b""
            with open(DIM_FILE, "r+b") as f:
                f.seek(int(q.get("o", 0)))
                f.write(data)
            return self._send(200, "")
        if op == "dim/erase":
            o, n = int(q.get("o", 0)), int(q.get("n", 0))
            with open(DIM_FILE, "r+b") as f:
                f.seek(o)
                f.write(b"\xff" * n)
            return self._send(200, "")
        if op == "nfc/info":
            return self._send(200, "1")
        if op == "nfc/start":
            NFC["started"] = True
            return self._send(200, "")
        if op == "nfc/stop":
            NFC["started"] = False
            return self._send(200, "")
        if op == "nfc/simtag":
            NFC["present"] = q.get("on") == "1"
            NFC["auth"] = False
            return self._send(200, "")
        if op == "nfc/poll":
            if NFC["present"] and NFC["started"]:
                if q.get("fresh") == "1":
                    NFC["auth"] = False
                return self._send(200, "%s 4400 0" % VB_UID.hex())
            return self._send(404, "")
        if op == "nfc/tx":
            d = q.get("d", "")
            data = base64.urlsafe_b64decode(d + "=" * (-len(d) % 4)) if d else b""
            r = nfc_tx(data)
            if r is None:
                return self._send(500, b"")
            return self._send(200, r, "application/octet-stream")
        if op == "battery":
            return self._send(200, json.dumps({"pct": 100, "chg": 1}), "application/json")
        if op == "nvm":
            try:
                data = open(NVM_FILE, "rb").read()
            except OSError:
                data = b""
            return self._send(200, data, "application/octet-stream")
        if op == "nvmset":
            d = q.get("d", "")
            data = base64.urlsafe_b64decode(d + "=" * (-len(d) % 4))
            os.makedirs(DATA, exist_ok=True)
            open(NVM_FILE, "wb").write(data)
            return self._send(200, "")
        return self._send(404, "")


if __name__ == "__main__":
    os.makedirs(DATA, exist_ok=True)
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", PORT), H)
    srv.serve_forever()
