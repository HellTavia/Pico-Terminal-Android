# terminalio (emulated)
import displayio
import fontio
import _termfont
from _cp import HW, D

_bm = displayio.Bitmap(_termfont.WIDTH, _termfont.TILE_H, 2)
D.bits_load(_bm._j, _termfont.DATA)
FONT = fontio.BuiltinFont(_bm, _termfont.TILE_W, _termfont.TILE_H, _termfont.CHARS)
HW.termfont = {"bm": _bm._j, "tw": _termfont.TILE_W, "th": _termfont.TILE_H}


class Terminal:
    def __init__(self, scroll_area, font, *, status_bar=None):
        self._sa = scroll_area
        self._font = font

    def write(self, buf):
        if isinstance(buf, (bytes, bytearray)):
            buf = bytes(buf).decode("utf-8", "replace")
        HW.write(buf)
        return len(buf)

    @property
    def cursor_x(self):
        return 0

    @property
    def cursor_y(self):
        return 0
