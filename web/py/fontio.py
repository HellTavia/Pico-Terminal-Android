# fontio (emulated)
from collections import namedtuple

Glyph = namedtuple("Glyph", ["bitmap", "tile_index", "width", "height", "dx", "dy", "shift_x", "shift_y"])


class BuiltinFont:
    def __init__(self, bitmap, width, height, chars):
        self._bitmap = bitmap
        self._w = width
        self._h = height
        self._chars = chars

    @property
    def bitmap(self):
        return self._bitmap

    def get_bounding_box(self):
        return (self._w, self._h)

    def get_glyph(self, codepoint):
        if 0x20 <= codepoint <= 0x7E:
            idx = codepoint - 0x20
        else:
            c = chr(codepoint)
            extra = self._chars[95:]
            if c not in extra:
                return None
            idx = 95 + extra.index(c)
        return Glyph(self._bitmap, idx, self._w, self._h, 0, 0, self._w, 0)
