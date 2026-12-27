# Emulated DiM card in the SD slot: a Macronix MX25L1606E 16 Mbit SPI flash
# (RDID C2 20 16) whose contents come from a .bin image chosen in the app.
from _cp import HW, js_bytes

_SIZE = 2 * 1024 * 1024
_PAGE = 4096


class Flash:
    def __init__(self):
        self.selected = False
        self._cache = {}
        self._cmd = None
        self._buf = bytearray()
        self._addr = 0
        self._wel = False
        self._sr = 0x00
        self._pp = None  # (addr, bytearray) page program in progress

    # -- storage
    def _page(self, n):
        p = self._cache.get(n)
        if p is None:
            arr = HW.dim_read(n * _PAGE, _PAGE)
            p = bytearray(js_bytes(arr)) if arr is not False else bytearray(b"\xff" * _PAGE)
            if len(p) < _PAGE:
                p += b"\xff" * (_PAGE - len(p))
            self._cache[n] = p
        return p

    def _byte(self, a):
        a %= _SIZE
        return self._page(a // _PAGE)[a % _PAGE]

    # -- chip select
    def cs(self, level):
        if not level and not self.selected:
            self.selected = True
            self._cmd = None
            self._buf = bytearray()
        elif level and self.selected:
            self.selected = False
            self._finish()

    def _finish(self):
        cmd = self._cmd
        b = self._buf
        if cmd == 0x06:
            self._wel = True
        elif cmd == 0x04:
            self._wel = False
        elif cmd == 0x01 and self._wel and len(b) >= 1:
            self._sr = b[0] & 0xBC
            self._wel = False
        elif cmd in (0x20, 0xD8, 0x52) and self._wel and len(b) >= 3:
            size = 4096 if cmd == 0x20 else (65536 if cmd == 0xD8 else 32768)
            a = ((b[0] << 16) | (b[1] << 8) | b[2]) % _SIZE
            a -= a % size
            HW.dim_erase(a, size)
            for off in range(a, a + size, _PAGE):
                self._cache[off // _PAGE] = bytearray(b"\xff" * _PAGE)
            self._wel = False
        elif cmd in (0x60, 0xC7) and self._wel:
            HW.dim_erase(0, _SIZE)
            self._cache = {}
            self._wel = False
        elif cmd == 0x02 and self._wel and len(b) >= 4:
            a = ((b[0] << 16) | (b[1] << 8) | b[2]) % _SIZE
            data = b[3:3 + 256]
            base = a - a % 256
            out = bytearray()
            for i, v in enumerate(data):
                addr = base + ((a - base + i) % 256)
                pg = self._page(addr // _PAGE)
                pg[addr % _PAGE] &= v
            # write back the touched 256-byte page
            pg = self._page(base // _PAGE)
            o = base % _PAGE
            HW.dim_write(base, bytes(pg[o:o + 256]))
            self._wel = False

    # -- full duplex transfer
    def xfer(self, out):
        res = bytearray(len(out))
        for i, v in enumerate(out):
            if self._cmd is None:
                self._cmd = v
                res[i] = 0xFF
                continue
            cmd = self._cmd
            n = len(self._buf)
            if cmd == 0x9F:
                res[i] = (0xC2, 0x20, 0x16)[n % 3]
                self._buf.append(v)
            elif cmd == 0x05:
                res[i] = self._sr | (0x02 if self._wel else 0)
            elif cmd in (0x03, 0x0B):
                hdr = 3 if cmd == 0x03 else 4
                if n < hdr:
                    self._buf.append(v)
                    res[i] = 0xFF
                    if n + 1 == 3:
                        b = self._buf
                        self._addr = (b[0] << 16) | (b[1] << 8) | b[2]
                else:
                    res[i] = self._byte(self._addr)
                    self._addr += 1
            elif cmd == 0x90:
                self._buf.append(v)
                res[i] = (0xC2, 0x14)[(n - 3) % 2] if n >= 3 else 0xFF
            else:
                self._buf.append(v)
                res[i] = 0xFF
        return res


_flash = [None, False]


def get():
    if not _flash[1]:
        _flash[1] = True
        if str(HW.slot()) == "dim":
            _flash[0] = Flash()
    return _flash[0]
