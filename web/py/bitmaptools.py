# bitmaptools (emulated, JS accelerated)
import displayio
from _cp import HW, D


def _rect(x1, y1, x2, y2, w, h):
    if x1 is None:
        x1 = 0
    if y1 is None:
        y1 = 0
    if x2 is None or x2 == -1:
        x2 = w
    if y2 is None or y2 == -1:
        y2 = h
    if not 0 <= x1 <= w:
        raise ValueError("x1 must be 0-%d" % w)
    if not 0 <= x2 <= w:
        raise ValueError("x2 must be 0-%d" % w)
    if not 0 <= y1 <= h:
        raise ValueError("y1 must be 0-%d" % h)
    if not 0 <= y2 <= h:
        raise ValueError("y2 must be 0-%d" % h)
    if x1 > x2:
        x1, x2 = x2, x1
    if y1 > y2:
        y1, y2 = y2, y1
    return x1, y1, x2, y2


def _esize(data):
    try:
        import array
        if isinstance(data, array.array):
            return data.itemsize
    except ImportError:
        pass
    return 1


def arrayblit(bitmap, data, x1=0, y1=0, x2=None, y2=None, skip_index=None):
    if not isinstance(bitmap, displayio.Bitmap):
        raise TypeError("bitmap must be of type Bitmap")
    x1, y1, x2, y2 = _rect(x1, y1, x2, y2, bitmap.width, bitmap.height)
    es = _esize(data)
    if es != 1:
        src = bytes(data.tobytes() if hasattr(data, "tobytes") else data)
    elif isinstance(data, (bytes, bytearray)):
        src = data
    else:
        src = bytes(data)
    if len(src) // es < (x2 - x1) * (y2 - y1):
        raise IndexError("index out of range")
    D.arrayblit(bitmap._j, src, es, x1, y1, x2, y2, skip_index is not None,
                0 if skip_index is None else int(skip_index))


def readinto(bitmap, file, bits_per_pixel, element_size=1, reverse_pixels_in_element=False,
             swap_bytes_in_element=False, reverse_rows=False):
    if not isinstance(bitmap, displayio.Bitmap):
        raise TypeError("bitmap must be of type Bitmap")
    if element_size not in (1, 2, 4):
        raise ValueError("invalid element_size %d, must be, 1, 2, or 4" % element_size)
    if bits_per_pixel not in (1, 2, 4, 8, 16, 24, 32):
        raise ValueError("invalid bits_per_pixel %d, must be, 1, 2, 4, 8, 16, 24, or 32" % bits_per_pixel)
    if bits_per_pixel == 24 and element_size != 1:
        raise ValueError("invalid element size %d for bits_per_pixel %d\n" % (element_size, bits_per_pixel))
    w, h = bitmap.width, bitmap.height
    epr = (w * bits_per_pixel + element_size * 8 - 1) // (element_size * 8)
    rowsize = element_size * epr
    data = file.read(rowsize * h)
    if data is None or len(data) != rowsize * h:
        raise EOFError()
    D.readinto(bitmap._j, data, bits_per_pixel, element_size, bool(reverse_pixels_in_element),
               bool(swap_bytes_in_element), bool(reverse_rows))


def blit(dest_bitmap, source_bitmap, x, y, *, x1=0, y1=0, x2=None, y2=None,
         skip_source_index=None, skip_dest_index=None):
    if not isinstance(dest_bitmap, displayio.Bitmap):
        raise TypeError("dest_bitmap must be of type Bitmap")
    if not isinstance(source_bitmap, displayio.Bitmap):
        raise TypeError("source_bitmap must be of type Bitmap")
    if not 0 <= x <= dest_bitmap.width:
        raise ValueError("x must be 0-%d" % dest_bitmap.width)
    if not 0 <= y <= dest_bitmap.height:
        raise ValueError("y must be 0-%d" % dest_bitmap.height)
    x1, y1, x2, y2 = _rect(x1, y1, x2, y2, source_bitmap.width, source_bitmap.height)
    if dest_bitmap.bits_per_value < source_bitmap.bits_per_value:
        raise ValueError("source palette too large")
    D.blit(dest_bitmap._j, source_bitmap._j, x, y, x1, y1, x2, y2,
           skip_source_index is not None, 0 if skip_source_index is None else int(skip_source_index),
           skip_dest_index is not None, 0 if skip_dest_index is None else int(skip_dest_index))


def fill_region(dest_bitmap, x1, y1, x2, y2, value):
    w, h = dest_bitmap.width, dest_bitmap.height
    if value < 0 or value > (1 << dest_bitmap.bits_per_value) - 1:
        raise ValueError("out of range of target")
    x1, y1, x2, y2 = _rect(x1, y1, x2, y2, w, h)
    D.fill_region(dest_bitmap._j, x1, y1, x2, y2, value)


def draw_line(dest_bitmap, x1, y1, x2, y2, value):
    if value < 0 or value > (1 << dest_bitmap.bits_per_value) - 1:
        raise ValueError("out of range of target")
    D.draw_line(dest_bitmap._j, x1, y1, x2, y2, value)


def boundary_fill(dest_bitmap, x, y, fill_color_value, replaced_color_value=None):
    w, h = dest_bitmap.width, dest_bitmap.height
    if replaced_color_value is None:
        replaced_color_value = dest_bitmap[x, y]
    if replaced_color_value == fill_color_value:
        return
    stack = [(x, y)]
    while stack:
        px, py = stack.pop()
        if 0 <= px < w and 0 <= py < h and dest_bitmap[px, py] == replaced_color_value:
            dest_bitmap[px, py] = fill_color_value
            stack.extend([(px + 1, py), (px - 1, py), (px, py + 1), (px, py - 1)])


def draw_circle(dest_bitmap, x, y, radius, value):
    import math
    for a in range(0, 360 * 4):
        t = a * math.pi / 720
        px = int(round(x + radius * math.cos(t)))
        py = int(round(y + radius * math.sin(t)))
        if 0 <= px < dest_bitmap.width and 0 <= py < dest_bitmap.height:
            dest_bitmap[px, py] = value


class DitherAlgorithm:
    Atkinson = "Atkinson"
    FloydStenberg = "FloydStenberg"


class BlendMode:
    Normal = "Normal"
    Screen = "Screen"
