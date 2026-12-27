# displayio (emulated). Pixel data lives in JS typed arrays (see hw.js)
# so that compositing the display is fast; these classes mirror the
# CircuitPython 9 API and validation rules.
from _cp import HW, D, raise_deinited


class Colorspace:
    RGB888 = "RGB888"
    RGB565 = "RGB565"
    RGB565_SWAPPED = "RGB565_SWAPPED"
    RGB555 = "RGB555"
    RGB555_SWAPPED = "RGB555_SWAPPED"
    BGR565 = "BGR565"
    BGR565_SWAPPED = "BGR565_SWAPPED"
    BGR555 = "BGR555"
    BGR555_SWAPPED = "BGR555_SWAPPED"
    L8 = "L8"


def _range(v, lo, hi, name):
    if not lo <= v <= hi:
        raise ValueError("%s must be %d-%d" % (name, lo, hi))
    return v


class Bitmap:
    def __init__(self, width, height, value_count):
        width = _range(int(width), 0, 32767, "width")
        height = _range(int(height), 0, 32767, "height")
        value_count = _range(int(value_count), 1, 65536, "value_count")
        bits = 1
        while (value_count - 1) >> bits:
            if bits < 8:
                bits <<= 1
            else:
                bits += 8
        self._w = width
        self._h = height
        self._bits = bits
        self._max = (1 << bits) - 1
        self._j = D.bitmap(width, height, bits)
        self._deinit = False

    @property
    def width(self):
        return self._w

    @property
    def height(self):
        return self._h

    @property
    def bits_per_value(self):
        return self._bits

    def _index(self, index):
        if isinstance(index, int):
            n = self._w * self._h
            if index < 0 or index >= n:
                raise IndexError("index must be 0-%d" % (n - 1))
            return index
        if isinstance(index, slice):
            raise NotImplementedError("Slices not supported")
        x, y = index
        if x < 0 or x >= self._w:
            raise IndexError("x must be 0-%d" % (self._w - 1))
        if y < 0 or y >= self._h:
            raise IndexError("y must be 0-%d" % (self._h - 1))
        return y * self._w + x

    def __getitem__(self, index):
        return D.bget(self._j, self._index(index))

    def __setitem__(self, index, value):
        i = self._index(index)
        if value < 0 or value > self._max:
            raise ValueError("value must be 0-%d" % self._max)
        D.bset(self._j, i, value)

    def __delitem__(self, index):
        raise AttributeError("Cannot delete values")

    def fill(self, value):
        value = int(value)
        if value < 0 or value > self._max:
            raise ValueError("value must be 0-%d" % self._max)
        D.bfill(self._j, value)

    def dirty(self, x1=0, y1=0, x2=-1, y2=-1):
        pass

    def deinit(self):
        self._deinit = True

    def __len__(self):
        return self._w * self._h


class Palette:
    def __init__(self, color_count, *, dither=False):
        color_count = _range(int(color_count), 1, 32767, "color_count")
        self._n = color_count
        self._j = D.palette(color_count)
        self._dither = dither

    def __len__(self):
        return self._n

    def __bool__(self):
        return True

    def _idx(self, index):
        if isinstance(index, slice):
            raise TypeError("'Palette' object does not support slicing")
        if not isinstance(index, int):
            raise TypeError("Palette indices must be integers, not %s" % type(index).__name__)
        if index < 0:
            index += self._n
        if not 0 <= index < self._n:
            raise IndexError("Palette index out of range")
        return index

    def __getitem__(self, index):
        return D.pget(self._j, self._idx(index))

    def __setitem__(self, index, value):
        index = self._idx(index)
        if isinstance(value, (tuple, list)):
            value = bytes(value)
        if isinstance(value, (bytes, bytearray, memoryview)):
            b = bytes(value)
            if len(b) not in (3, 4):
                raise ValueError("color buffer must be 3 bytes (RGB) or 4 bytes (RGB + pad byte)")
            color = (b[0] << 16) | (b[1] << 8) | b[2]
        elif isinstance(value, int):
            if value < 0 or value > 0xFFFFFF:
                raise TypeError("color must be between 0x000000 and 0xffffff")
            color = value
        else:
            raise TypeError("color buffer must be a buffer, tuple, list, or int")
        D.pset(self._j, index, color)

    def make_transparent(self, palette_index):
        D.ptr(self._j, self._idx(palette_index), 1)

    def make_opaque(self, palette_index):
        D.ptr(self._j, self._idx(palette_index), 0)

    def is_transparent(self, palette_index):
        return bool(D.ptrget(self._j, self._idx(palette_index)))

    @property
    def dither(self):
        return self._dither

    @dither.setter
    def dither(self, v):
        self._dither = bool(v)


class ColorConverter:
    def __init__(self, *, input_colorspace=Colorspace.RGB888, dither=False):
        self._cs = input_colorspace
        self._dither = dither
        self._j = D.cc(input_colorspace)

    def convert(self, color):
        c = int(D.ccconv(self._j, color))
        r, g, b = (c >> 16) & 0xFF, (c >> 8) & 0xFF, c & 0xFF
        return ((r & 0xF8) << 8) | ((g & 0xFC) << 3) | (b >> 3)

    @property
    def dither(self):
        return self._dither

    @dither.setter
    def dither(self, v):
        self._dither = bool(v)

    def make_transparent(self, color):
        self._j.tc = int(color)

    def make_opaque(self, color):
        self._j.tc = -1


def _validate_shader(sh):
    if not isinstance(sh, (Palette, ColorConverter)):
        raise TypeError("unsupported pixel_shader type")


class OnDiskBitmap:
    def __init__(self, file):
        raise NotImplementedError("OnDiskBitmap")


class TileGrid:
    def __init__(self, bitmap, *, pixel_shader, width=1, height=1, tile_width=0, tile_height=0,
                 default_tile=0, x=0, y=0):
        if not isinstance(bitmap, Bitmap):
            raise TypeError("unsupported bitmap type")
        _validate_shader(pixel_shader)
        if tile_width is None:
            tile_width = 0
        if tile_height is None:
            tile_height = 0
        bw, bh = bitmap._w, bitmap._h
        tw = int(tile_width) & 0xFFFF
        th = int(tile_height) & 0xFFFF
        if tw == 0:
            tw = bw
        if th == 0:
            th = bh
        # ARM integer division by zero yields 0 (no exception)
        if (bw % tw if tw else 0) != 0:
            raise ValueError("Tile width must exactly divide bitmap width")
        if (bh % th if th else 0) != 0:
            raise ValueError("Tile height must exactly divide bitmap height")
        self._bitmap = bitmap
        self._shader = pixel_shader
        self._w = int(width) & 0xFFFF
        self._h = int(height) & 0xFFFF
        self._tw = tw
        self._th = th
        self._tiles_in_bitmap = ((bw // tw) if tw else 0) * ((bh // th) if th else 0)
        self._x = int(x)
        self._y = int(y)
        self._hidden = False
        self._fx = False
        self._fy = False
        self._tr = False
        self._in_group = False
        self._j = D.tilegrid(bitmap._j, pixel_shader._j, self._w, self._h, tw, th, int(default_tile), self._x, self._y)

    # properties
    @property
    def hidden(self):
        return self._hidden

    @hidden.setter
    def hidden(self, v):
        self._hidden = bool(v)
        self._j.hidden = self._hidden

    @property
    def x(self):
        return self._x

    @x.setter
    def x(self, v):
        v = int(v)
        if not -32768 <= v <= 32767:
            raise ValueError("x must be -32768-32767")
        self._x = v
        self._j.x = v

    @property
    def y(self):
        return self._y

    @y.setter
    def y(self, v):
        v = int(v)
        if not -32768 <= v <= 32767:
            raise ValueError("y must be -32768-32767")
        self._y = v
        self._j.y = v

    @property
    def width(self):
        return self._w

    @property
    def height(self):
        return self._h

    @property
    def tile_width(self):
        return self._tw

    @property
    def tile_height(self):
        return self._th

    @property
    def flip_x(self):
        return self._fx

    @flip_x.setter
    def flip_x(self, v):
        self._fx = bool(v)
        self._j.fx = self._fx

    @property
    def flip_y(self):
        return self._fy

    @flip_y.setter
    def flip_y(self, v):
        self._fy = bool(v)
        self._j.fy = self._fy

    @property
    def transpose_xy(self):
        return self._tr

    @transpose_xy.setter
    def transpose_xy(self, v):
        self._tr = bool(v)
        self._j.tr = self._tr

    @property
    def pixel_shader(self):
        return self._shader

    @pixel_shader.setter
    def pixel_shader(self, sh):
        _validate_shader(sh)
        self._shader = sh
        self._j.sh = sh._j

    @property
    def bitmap(self):
        return self._bitmap

    @bitmap.setter
    def bitmap(self, bm):
        if not isinstance(bm, Bitmap):
            raise TypeError("unsupported bitmap type")
        if bm._w != self._bitmap._w or bm._h != self._bitmap._h:
            raise ValueError("New bitmap must be same size as old bitmap")
        self._bitmap = bm
        self._j.bm = bm._j

    def contains(self, touch_tuple):
        x, y = touch_tuple[0], touch_tuple[1]
        return (self._x <= x < self._x + self._w * self._tw) and (self._y <= y < self._y + self._h * self._th)

    def _xy(self, index):
        if isinstance(index, slice):
            raise NotImplementedError("Slices not supported")
        if isinstance(index, int):
            w = self._w
            x = (index % w) & 0xFFFF if w else 0
            y = (index // w) & 0xFFFF if w else 0
        else:
            x, y = int(index[0]) & 0xFFFF, int(index[1]) & 0xFFFF
        if x >= self._w or y >= self._h:
            raise IndexError("Tile index out of bounds")
        return y * self._w + x

    def __getitem__(self, index):
        return D.tget(self._j, self._xy(index))

    def __setitem__(self, index, value):
        i = self._xy(index)
        if value is None:
            raise TypeError("'TileGrid' object doesn't support item deletion")
        value = int(value)
        if not 0 <= value <= 255:
            raise ValueError("tile must be 0-255")
        if value >= self._tiles_in_bitmap:
            raise ValueError("Tile index out of bounds")
        D.tset(self._j, i, value)


_LAYER_TYPES = (TileGrid,)


class Group:
    def __init__(self, *, scale=1, x=0, y=0):
        scale = int(scale)
        if scale < 1:
            raise ValueError("scale must be >= 1")
        self._layers = []
        self._scale = scale
        self._x = int(x)
        self._y = int(y)
        self._hidden = False
        self._in_group = False
        self._j = D.group(scale, self._x, self._y)

    def _check_layer(self, layer):
        if not isinstance(layer, (Group, TileGrid)):
            raise TypeError("Layer must be a Group or TileGrid subclass")
        if getattr(layer, "_in_group", False):
            raise ValueError("Layer already in a group")

    @property
    def hidden(self):
        return self._hidden

    @hidden.setter
    def hidden(self, v):
        self._hidden = bool(v)
        self._j.hidden = self._hidden

    @property
    def scale(self):
        return self._scale

    @scale.setter
    def scale(self, v):
        v = int(v)
        if v < 1:
            raise ValueError("scale must be >= 1")
        self._scale = v
        self._j.scale = v

    @property
    def x(self):
        return self._x

    @x.setter
    def x(self, v):
        v = int(v)
        if not -32768 <= v <= 32767:
            raise ValueError("x must be -32768-32767")
        self._x = v
        self._j.x = v

    @property
    def y(self):
        return self._y

    @y.setter
    def y(self, v):
        v = int(v)
        if not -32768 <= v <= 32767:
            raise ValueError("y must be -32768-32767")
        self._y = v
        self._j.y = v

    def append(self, layer):
        self.insert(len(self._layers), layer)

    def insert(self, index, layer):
        n = len(self._layers)
        if index != n:
            if index < 0:
                index += n
            if not 0 <= index < n:
                raise IndexError("Group index out of range")
        self._check_layer(layer)
        layer._in_group = True
        self._layers.insert(index, layer)
        D.gins(self._j, index, layer._j)

    def index(self, layer):
        for i, l in enumerate(self._layers):
            if l is layer:
                return i
        raise ValueError("object not in sequence")

    def pop(self, i=-1):
        n = len(self._layers)
        if i < 0:
            i += n
        if not 0 <= i < n:
            raise IndexError("Group index out of range")
        layer = self._layers.pop(i)
        D.gdel(self._j, i)
        layer._in_group = False
        return layer

    def remove(self, layer):
        self.pop(self.index(layer))

    def sort(self, key=None, reverse=False):
        self._layers.sort(key=key, reverse=reverse)
        D.gclear(self._j)
        for i, l in enumerate(self._layers):
            D.gins(self._j, i, l._j)

    def __bool__(self):
        return True

    def __len__(self):
        return len(self._layers)

    def __contains__(self, layer):
        return any(l is layer for l in self._layers)

    def __iter__(self):
        return iter(list(self._layers))

    def _i(self, index):
        if isinstance(index, slice):
            raise NotImplementedError("Slices not supported")
        n = len(self._layers)
        if index < 0:
            index += n
        if not 0 <= index < n:
            raise IndexError("Group index out of range")
        return index

    def __getitem__(self, index):
        return self._layers[self._i(index)]

    def __setitem__(self, index, layer):
        index = self._i(index)
        old = self._layers[index]
        old._in_group = False
        try:
            self._check_layer(layer)
        except Exception:
            old._in_group = True
            raise
        layer._in_group = True
        self._layers[index] = layer
        D.gset(self._j, index, layer._j)

    def __delitem__(self, index):
        self.pop(self._i(index))


class _Terminal(Group):
    def __init__(self):
        Group.__init__(self)
        self._j = "TERM"


CIRCUITPYTHON_TERMINAL = _Terminal()


def release_displays():
    import busdisplay
    busdisplay._release_all()
    try:
        import fourwire
        fourwire._release_all()
    except ImportError:
        pass


def __getattr__(name):
    if name == "Display":
        import busdisplay
        return busdisplay.BusDisplay
    if name == "FourWire":
        import fourwire
        return fourwire.FourWire
    raise AttributeError("module 'displayio' has no attribute '%s'" % name)
