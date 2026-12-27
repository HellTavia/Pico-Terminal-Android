# Bootstrap of the emulated CircuitPython environment: patches the
# Brython runtime so it behaves like CircuitPython 9 on a Pico 2 W
# (filesystem, time, gc, console), then runs boot.py / code.py.
import sys
import builtins
from _cp import HW, js_bytes

# ---------------------------------------------------------------- console


class _Out:
    encoding = "utf-8"

    def write(self, s):
        HW.write(s)
        return len(s)

    def flush(self):
        pass


sys.stdout = _Out()
sys.stderr = sys.stdout

# ---------------------------------------------------------------- files

_cwd = ["/"]


def _abspath(p):
    if isinstance(p, bytes):
        p = p.decode()
    if not isinstance(p, str):
        raise TypeError("expected str for path")
    if not p.startswith("/"):
        base = _cwd[0]
        p = base.rstrip("/") + "/" + p
    parts = []
    for seg in p.split("/"):
        if seg == "" or seg == ".":
            continue
        if seg == "..":
            if parts:
                parts.pop()
            continue
        parts.append(seg)
    return "/" + "/".join(parts)


def _stat_raw(path):
    r = HW.fs_stat(path)
    if r is False:
        return None
    t, size, mtime = str(r).split(" ")
    return t, int(size), int(mtime)


def _enoent():
    return OSError(2, "No such file/directory")


class _VFile:
    _CHUNK = 32768

    def __init__(self, path, mode="r"):
        self._path = _abspath(path)
        self.name = path
        self._binary = "b" in mode
        self._readable = "r" in mode or "+" in mode
        self._writable = any(c in mode for c in "wax+")
        self._closed = False
        self._cache = b""
        self._coff = 0
        self._wbuf = []
        self._wstart = 0
        st = _stat_raw(self._path)
        if "r" in mode:
            if st is None:
                raise _enoent()
            if st[0] == "d":
                raise OSError(21, "Is a directory")
            self._size = st[1]
            self._pos = 0
        elif "w" in mode or "x" in mode:
            if st is not None and st[0] == "d":
                raise OSError(21, "Is a directory")
            if "x" in mode and st is not None:
                raise OSError(17, "File exists")
            if HW.fs_write(self._path, 0, [], True) != 200:
                raise _enoent()
            self._size = 0
            self._pos = 0
        elif "a" in mode:
            if st is None:
                if HW.fs_write(self._path, 0, [], True) != 200:
                    raise _enoent()
                self._size = 0
            else:
                self._size = st[1]
            self._pos = self._size
        else:
            raise ValueError("invalid mode")

    # -- helpers
    def _check(self):
        if self._closed:
            raise ValueError("I/O operation on closed file")

    def _fetch(self, off, n):
        if n <= 0 or off >= self._size:
            return b""
        n = min(n, self._size - off)
        arr = HW.fs_read_arr(self._path, off, n)
        if arr is False:
            raise OSError(5, "Input/output error")
        return js_bytes(arr)

    def _read_bytes(self, n):
        self._flushw()
        pos = self._pos
        if n is None or n < 0:
            n = self._size - pos
        n = max(0, min(n, self._size - pos))
        if n == 0:
            return b""
        c0, c = self._coff, self._cache
        if c0 <= pos and pos + n <= c0 + len(c):
            data = c[pos - c0:pos - c0 + n]
        elif n >= self._CHUNK:
            data = self._fetch(pos, n)
        else:
            self._cache = self._fetch(pos, self._CHUNK)
            self._coff = pos
            data = self._cache[:n]
        self._pos = pos + len(data)
        return data

    def _flushw(self):
        if self._wbuf:
            data = b"".join(self._wbuf)
            self._wbuf = []
            st = HW.fs_write(self._path, self._wstart, data, False)
            if st != 200:
                raise OSError(5, "Input/output error")
            end = self._wstart + len(data)
            if end > self._size:
                self._size = end
            self._cache = b""

    # -- API
    def read(self, size=-1):
        self._check()
        if not self._readable:
            raise OSError(1, "Operation not permitted")
        data = self._read_bytes(size)
        if self._binary:
            return data
        return data.decode("utf-8")

    def readinto(self, buf):
        self._check()
        n = len(buf)
        data = self._read_bytes(n)
        m = len(data)
        if m:
            buf[0:m] = data
        return m

    def readline(self, size=-1):
        self._check()
        out = []
        total = 0
        while True:
            self._flushw()
            pos = self._pos
            if pos >= self._size:
                break
            c0, c = self._coff, self._cache
            if not (c0 <= pos < c0 + len(c)):
                self._cache = self._fetch(pos, self._CHUNK)
                self._coff = pos
                c0, c = self._coff, self._cache
            i = pos - c0
            j = c.find(b"\n", i)
            if j < 0:
                piece = c[i:]
            else:
                piece = c[i:j + 1]
            if size is not None and size >= 0 and total + len(piece) > size:
                piece = piece[:size - total]
            out.append(piece)
            total += len(piece)
            self._pos = pos + len(piece)
            if piece.endswith(b"\n") or (size is not None and 0 <= size <= total):
                break
        data = b"".join(out)
        return data if self._binary else data.decode("utf-8")

    def readlines(self):
        lines = []
        while True:
            l = self.readline()
            if not l:
                break
            lines.append(l)
        return lines

    def __iter__(self):
        return self

    def __next__(self):
        l = self.readline()
        if not l:
            raise StopIteration
        return l

    def write(self, data):
        self._check()
        if not self._writable:
            raise OSError(1, "Operation not permitted")
        if isinstance(data, str):
            if self._binary:
                raise TypeError("a bytes-like object is required")
            b = data.encode("utf-8")
        else:
            b = bytes(data)
        if self._wbuf and self._wstart + sum(len(x) for x in self._wbuf) != self._pos:
            self._flushw()
        if not self._wbuf:
            self._wstart = self._pos
        self._wbuf.append(b)
        self._pos += len(b)
        if self._pos > self._size:
            self._size = self._pos
        if sum(len(x) for x in self._wbuf) > 65536:
            self._flushw()
        return len(data)

    def flush(self):
        self._check()
        self._flushw()

    def seek(self, offset, whence=0):
        self._check()
        self._flushw()
        if whence == 0:
            p = offset
        elif whence == 1:
            p = self._pos + offset
        elif whence == 2:
            p = self._size + offset
        else:
            raise OSError(22, "Invalid argument")
        if p < 0:
            raise OSError(22, "Invalid argument")
        self._pos = p
        return p

    def tell(self):
        self._check()
        return self._pos

    def close(self):
        if not self._closed:
            self._flushw()
            self._closed = True

    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.close()

    def __del__(self):
        try:
            self.close()
        except Exception:
            pass


def _open(file, mode="r", buffering=-1, encoding=None, errors=None, newline=None, closefd=True,
          opener=None):
    if isinstance(file, int):
        raise OSError(9, "Bad file descriptor")
    return _VFile(file, mode)


builtins.open = _open

# ---------------------------------------------------------------- os
import os as _os


class _uname(tuple):
    _fields = ("sysname", "nodename", "release", "version", "machine")

    def __new__(cls, *a):
        return tuple.__new__(cls, a)

    sysname = property(lambda s: s[0])
    nodename = property(lambda s: s[1])
    release = property(lambda s: s[2])
    version = property(lambda s: s[3])
    machine = property(lambda s: s[4])

    def __repr__(self):
        return "(sysname=%r, nodename=%r, release=%r, version=%r, machine=%r)" % tuple(self)


def _listdir(path="."):
    p = _abspath(path)
    r = HW.fs_list(p)
    if r is False:
        raise _enoent()
    s = str(r)
    return [x for x in s.split("\n") if x] if s else []


def _stat(path):
    st = _stat_raw(_abspath(path))
    if st is None:
        raise _enoent()
    t, size, mtime = st
    mode = 0x4000 if t == "d" else 0x8000
    return (mode, 0, 0, 0, 0, 0, size, mtime, mtime, mtime)


def _fsop(op, path, path2=None):
    st = HW.fs_op(op, _abspath(path), _abspath(path2) if path2 is not None else None)
    if st == 404:
        raise _enoent()
    if st == 409:
        raise OSError(17, "File exists")
    if st == 400:
        raise OSError(39, "Directory not empty")
    if st != 200:
        raise OSError(5, "Input/output error")


def _remove(path):
    _fsop("remove", path)


def _rename(old, new):
    _fsop("rename", old, new)


def _mkdir(path, mode=0o777):
    _fsop("mkdir", path)


def _rmdir(path):
    _fsop("rmdir", path)


def _getcwd():
    return _cwd[0]


def _chdir(path):
    p = _abspath(path)
    st = _stat_raw(p)
    if st is None or st[0] != "d":
        raise _enoent()
    _cwd[0] = p


def _urandom(n):
    import random
    return bytes(random.getrandbits(8) for _ in range(n))


def _getenv(key, default=None):
    try:
        with _open("/settings.toml", "r") as f:
            for line in f.read().split("\n"):
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                k, v = line.split("=", 1)
                if k.strip() == key:
                    v = v.strip()
                    if v.startswith('"') and v.endswith('"'):
                        return v[1:-1]
                    try:
                        return int(v)
                    except ValueError:
                        return v
    except OSError:
        pass
    return default


_os.listdir = _listdir
_os.stat = _stat
_os.remove = _remove
_os.unlink = _remove
_os.rename = _rename
_os.mkdir = _mkdir
_os.rmdir = _rmdir
_os.getcwd = _getcwd
_os.chdir = _chdir
_os.urandom = _urandom
_os.getenv = _getenv
_os.sync = lambda: None
_os.sep = "/"
_os.uname = lambda: _uname("rp2350", "rp2350", "9.2.8", "9.2.8 on 2025-05-28",
                           "Raspberry Pi Pico 2 W with rp2350a")
_os.statvfs = lambda path: (1024, 1024, 1000, 500, 500, 0, 0, 0, 0, 255)

# ---------------------------------------------------------------- time
import time as _time
import _tm


def _rtc_now():
    return HW.rtc_now()


def _t_time():
    return int(_rtc_now())


def _t_time_ns():
    return int(_rtc_now() * 1000000000)


def _t_localtime(secs=None):
    if secs is None:
        secs = _rtc_now()
    return _time.struct_time(_tm.to_tuple(int(secs)))


def _t_mktime(t):
    return _tm.from_tuple(tuple(t))


def _t_sleep(s):
    if s < 0:
        raise ValueError("sleep length must be non-negative")
    HW.sleep(float(s))


_time.time = _t_time
_time.time_ns = _t_time_ns
_time.localtime = _t_localtime
_time.mktime = _t_mktime
_time.sleep = _t_sleep
_time.monotonic = lambda: float(HW.monotonic())
_time.monotonic_ns = lambda: int(HW.monotonic_ns())

# ---------------------------------------------------------------- gc
import gc as _gc

_gc_state = {"enabled": True}


def _mem_free():
    # a plausible, slowly varying free-heap figure for a Pico 2 W
    return 381952 - (int(HW.monotonic() * 64) % 4096)


_gc.mem_free = _mem_free
_gc.mem_alloc = lambda: 133120
_gc.collect = lambda *a: None
_gc.enable = lambda: _gc_state.update(enabled=True)
_gc.disable = lambda: _gc_state.update(enabled=False)
_gc.isenabled = lambda: _gc_state["enabled"]
_gc.threshold = lambda *a: -1

# ---------------------------------------------------------------- traceback
# CircuitPython's traceback module is tiny; Brython's (CPython's) takes
# more than a second to import, so a light implementation is installed.
import _tb
sys.modules["traceback"] = _tb

# ---------------------------------------------------------------- sys
class _Impl:
    name = "circuitpython"
    version = (9, 2, 8, "")
    _machine = "Raspberry Pi Pico 2 W with rp2350a"
    _mpy = 1286

    def __repr__(self):
        return "(name='circuitpython', version=(9, 2, 8, ''), _machine='%s', _mpy=1286)" % self._machine


try:
    sys.implementation = _Impl()
except Exception:
    pass
try:
    sys.platform = "RP2350"
except Exception:
    pass


# ---------------------------------------------------------------- imports
# Module locator: built-in (emulated native) modules first, then "/" and
# "/lib" like CircuitPython's sys.path. Knowing where every module lives
# avoids Brython probing each sys.path entry over HTTP.
_SHIMS = ("_cp _i2cdev _tb _termfont _tm adafruit_pixelbuf adafruit_sdcard aesio analogio "
          "audiocore audiomp3 audiopwmio bitbangio bitmaptools board busdisplay busio "
          "digitalio displayio fontio fourwire microcontroller micropython neopixel_write "
          "pulseio pwmio rainbowio rp2pio rtc socketpool ssl storage supervisor terminalio _spiflash "
          "usb_cdc usb_hid wifi").split()


class _Locator:
    def __init__(self, prefix, others):
        self._prefix = prefix
        self._vfs, self._static, self._path = others
        self._top = {}
        for n in _SHIMS:
            self._top[n] = prefix + "py"
        for d, url in (("/lib", prefix + "c/lib"), ("/", prefix + "c")):
            try:
                names = _listdir(d)
            except OSError:
                names = []
            for n in names:
                if n.endswith(".py"):
                    m = n[:-3]
                elif "." not in n:
                    m = n  # package directory (or namespace package)
                else:
                    continue
                if m not in _SHIMS:
                    self._top[m] = url

    def find_spec(self, fullname, path=None, target=None):
        if self._vfs is not None:
            spec = self._vfs.find_spec(fullname, path)
            if spec is not None:
                return spec
        if self._static is not None:
            try:
                spec = self._static.find_spec(fullname, path)
            except Exception:
                spec = None
            if spec is not None:
                return spec
        if "." in fullname:
            return None  # submodule: Brython's PathFinder searches the package __path__
        d = self._top.get(fullname)
        if d is None:
            raise ModuleNotFoundError("No module named '%s'" % fullname)
        return self._path.find_spec(fullname, [d])


def _install_locator():
    mp = list(sys.meta_path)
    byname = {}
    for f in mp:
        n = f.__name__ if isinstance(f, type) else type(f).__name__
        byname[n] = f
    loc = _Locator(str(HW.prefix), (byname.get("VFSFinder"), byname.get("StdlibStaticFinder"),
                                    byname.get("PathFinder")))
    if loc._path is not None:
        sys.meta_path.insert(0, loc)

# ---------------------------------------------------------------- run


def _run_file(path):
    try:
        with _open(path, "r") as f:
            src = f.read()
    except OSError:
        return False
    g = {"__name__": "__main__", "__file__": path.lstrip("/")}
    # (Brython's compile() mishandles "import ... as" aliases; exec the
    # source directly)
    exec(src, g)
    return True


def _show_terminal():
    try:
        import busdisplay
        import displayio
        for d in busdisplay._displays:
            d._root = displayio.CIRCUITPYTHON_TERMINAL
            d._render()
    except Exception:
        pass


def _wait_any_button():
    while HW.buttons():
        HW.sleep(0.05)
    while not HW.buttons():
        HW.sleep(0.05)
    while HW.buttons():
        HW.sleep(0.05)


def main(hard):
    P = str(HW.prefix)
    sys.path[:] = [P + "py", P + "c", P + "c/lib"]
    try:
        _install_locator()
    except Exception as e:
        print("locator:", e)
    if hard:
        try:
            _run_file("/boot.py")
        except Exception as e:
            _tb.print_exception(e)
    try:
        ran = _run_file("/code.py")
        if not ran:
            print("No code.py found.")
    except SystemExit:
        pass
    except BaseException as e:
        try:
            _tb.print_exception(e)
        except Exception:
            print(repr(e))
    print("\nCode done running.\n")
    print("Press any key to enter the REPL. Use CTRL-D to reload.")
    _show_terminal()
    _wait_any_button()
    HW.reset(True)
