# Emulated I2C bus. The Pico-Terminal has a DS3231 real-time clock on
# GP26 (SCL) / GP10 (SDA); it is emulated here and follows the phone's
# local time.  Any other address does not answer.
from _cp import HW, raise_deinited


def _bcd(v):
    return ((v // 10) << 4) | (v % 10)


def _unbcd(b):
    return (b >> 4) * 10 + (b & 0x0F)


class _DS3231:
    addr = 0x68

    def __init__(self):
        self.ptr = 0
        self.regs = bytearray(0x13)
        self.regs[0x0E] = 0x1C
        self.regs[0x0F] = 0x00
        self.offset = 0  # seconds added to phone local time

    def _now(self):
        return int(HW.local_epoch()) + self.offset

    def _sync(self):
        import _tm
        t = _tm.to_tuple(self._now())
        r = self.regs
        r[0] = _bcd(t[5])
        r[1] = _bcd(t[4])
        r[2] = _bcd(t[3])
        r[3] = t[6] + 1
        r[4] = _bcd(t[2])
        r[5] = _bcd(t[1])
        r[6] = _bcd(t[0] % 100)
        r[0x11] = 25
        r[0x12] = 0x40

    def write(self, data):
        if not data:
            return
        self.ptr = data[0]
        if len(data) > 1:
            self._sync()
            for b in data[1:]:
                if self.ptr < len(self.regs):
                    self.regs[self.ptr] = b
                self.ptr += 1
            if data[0] <= 6:
                self._settime()

    def _settime(self):
        import _tm
        r = self.regs
        try:
            y = 2000 + _unbcd(r[6])
            mo = _unbcd(r[5] & 0x1F)
            d = _unbcd(r[4])
            h = _unbcd(r[2] & 0x3F)
            mi = _unbcd(r[1])
            s = _unbcd(r[0] & 0x7F)
            want = _tm.from_tuple((y, mo, d, h, mi, s, 0, -1, -1))
            self.offset = int(want) - int(HW.local_epoch())
            HW.post({"t": "ds3231", "off": self.offset})
        except Exception:
            pass

    def read(self, n):
        self._sync()
        out = bytearray(n)
        for i in range(n):
            out[i] = self.regs[self.ptr % len(self.regs)]
            self.ptr += 1
        return out


class _PN532:
    """PN532 NFC controller (I2C mode, address 0x24) whose RF side is the
    phone's NFC reader."""
    addr = 0x24
    _ACK = b"\x00\x00\xff\x00\xff\x00"

    def __init__(self):
        self._queue = []         # messages waiting to be read
        self._pending = None     # asynchronous command waiting for a tag
        self._last_poll = -1.0
        self._started = False
        self._fresh = False

    @staticmethod
    def _frame(cmd, data):
        body = bytes([0xD5, (cmd + 1) & 0xFF]) + bytes(data)
        n = len(body)
        dcs = (-sum(body)) & 0xFF
        return b"\x00\x00\xff" + bytes([n, (-n) & 0xFF]) + body + bytes([dcs, 0x00])

    def _ready(self):
        if self._queue:
            return True
        if self._pending is not None:
            now = HW.monotonic()
            if now - self._last_poll >= 0.05:
                self._last_poll = now
                r = HW.nfc_poll(self._fresh)
                self._fresh = False
                if r is not False:
                    uid, atqa, sak = str(r).split(" ")
                    uid = bytes.fromhex(uid)
                    atqa = bytes.fromhex(atqa)
                    sens = bytes([atqa[1], atqa[0]]) if len(atqa) == 2 else b"\x00\x44"
                    data = bytes([1, 1]) + sens + bytes([int(sak) & 0xFF, len(uid)]) + uid
                    self._queue.append(self._frame(0x4A, data))
                    self._pending = None
                    return True
        return False

    def read(self, n):
        out = bytearray(n)
        if not self._ready():
            return out  # status 0x00: busy
        out[0] = 0x01
        if n > 1:
            msg = self._queue.pop(0)
            for i in range(min(n - 1, len(msg))):
                out[1 + i] = msg[i]
        return out

    def _start(self):
        if not self._started:
            HW.nfc_cmd("start")
            self._started = True

    def _tx(self, payload, timeout_ms=1000):
        self._start()
        r = HW.nfc_tx(bytes(payload), timeout_ms)
        if isinstance(r, int):
            return bytes([0x01])  # timeout / no answer from the target
        return bytes([0x00]) + bytes(r)

    def write(self, data):
        data = bytes(data)
        i = data.find(b"\x00\xff")
        if i < 0 or len(data) < i + 5:
            return
        n = data[i + 2]
        body = data[i + 4:i + 4 + n]
        if len(body) < 2 or body[0] != 0xD4:
            return
        cmd, p = body[1], body[2:]
        self._pending = None  # a new command aborts a pending one
        self._queue = [self._ACK]
        if cmd == 0x02:      # GetFirmwareVersion
            resp = b"\x32\x01\x06\x07"
        elif cmd == 0x14:    # SAMConfiguration
            resp = b""
        elif cmd == 0x16:    # PowerDown
            if self._started:
                HW.nfc_cmd("stop")
                self._started = False
            resp = b"\x00"
        elif cmd == 0x4A:    # InListPassiveTarget
            self._start()
            self._pending = cmd
            self._last_poll = -1.0
            self._fresh = True
            return
        elif cmd == 0x40:    # InDataExchange (Tg, data)
            resp = self._tx(p[1:])
        elif cmd == 0x42:    # InCommunicateThru
            resp = self._tx(p)
        elif cmd in (0x44, 0x52, 0x4E):  # InDeselect / InRelease / InSelect
            resp = b"\x00"
        elif cmd == 0x00:    # Diagnose
            resp = bytes(p)
        else:                # RFConfiguration, SetParameters, ...
            resp = b""
        self._queue.append(self._frame(cmd, resp))


_devices = {}


def _bus_devices(scl, sda):
    key = (scl._num, sda._num)
    if key not in _devices:
        lst = []
        if key == (26, 10):
            dev = _DS3231()
            try:
                dev.offset = int(HW.ds3231_offset or 0)
            except Exception:
                dev.offset = 0
            lst.append(dev)
        elif key == (18, 13):
            # PN532 module: present when the phone has an NFC reader
            if str(HW.nfc_info()) == "1":
                lst.append(_PN532())
        _devices[key] = lst
    return _devices[key]


class I2CBus:
    def __init__(self, scl, sda, frequency):
        self._scl = scl
        self._sda = sda
        self._devs = _bus_devices(scl, sda)
        if not self._devs:
            # No pull-ups and nothing connected on this bus.
            raise RuntimeError("No pull up found on SDA or SCL; check your wiring")
        self._locked = False
        self._deinit = False
        self.frequency = frequency

    def deinit(self):
        self._deinit = True

    def deinited(self):
        return self._deinit

    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.deinit()

    def _check(self):
        if self._deinit:
            raise_deinited()

    def try_lock(self):
        self._check()
        if self._locked:
            return False
        self._locked = True
        return True

    def unlock(self):
        self._locked = False

    def scan(self):
        self._check()
        return [d.addr for d in self._devs]

    def probe(self, address):
        return any(d.addr == address for d in self._devs)

    def _dev(self, address):
        for d in self._devs:
            if d.addr == address:
                return d
        raise OSError(19)  # ENODEV

    def readfrom_into(self, address, buffer, *, start=0, end=None):
        self._check()
        if end is None:
            end = len(buffer)
        data = self._dev(address).read(end - start)
        for i in range(end - start):
            buffer[start + i] = data[i]

    def writeto(self, address, buffer, *, start=0, end=None, stop=True):
        self._check()
        if end is None:
            end = len(buffer)
        self._dev(address).write(bytes(buffer[start:end]))

    def writeto_then_readfrom(self, address, out_buffer, in_buffer, *, out_start=0, out_end=None,
                              in_start=0, in_end=None):
        self.writeto(address, out_buffer, start=out_start, end=out_end)
        self.readfrom_into(address, in_buffer, start=in_start, end=in_end)
