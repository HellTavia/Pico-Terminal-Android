# busdisplay (emulated ST7789 panel). Renders the root group into the
# 320x240 frame shown by the app, on refresh() or automatically.
import displayio
from _cp import HW

_displays = []


class BusDisplay:
    def __init__(self, display_bus, init_sequence, *, width, height, colstart=0, rowstart=0,
                 rotation=0, color_depth=16, grayscale=False, pixels_in_byte_share_row=True,
                 bytes_per_cell=1, reverse_pixels_in_byte=False, reverse_bytes_in_word=True,
                 set_column_command=0x2A, set_row_command=0x2B, write_ram_command=0x2C,
                 backlight_pin=None, brightness_command=None, brightness=1.0,
                 single_byte_bounds=False, data_as_commands=False, auto_refresh=True,
                 native_frames_per_second=60, backlight_on_high=True, SH1107_addressing=False,
                 backlight_pwm_frequency=50000):
        if rotation % 90 != 0:
            raise ValueError("Display rotation must be in 90 degree increments")
        self._bus = display_bus
        self._width = width
        self._height = height
        self._rotation = rotation % 360
        self._auto = bool(auto_refresh)
        self._brightness = float(brightness)
        self._backlight_pin = backlight_pin
        self._root = displayio.CIRCUITPYTHON_TERMINAL
        self._last = 0.0
        self._fps = native_frames_per_second
        _displays.append(self)
        HW.backlight(self._brightness)
        self._hook = self._auto_tick
        _register_hook()
        self._render()

    # --- rendering ---
    def _render(self):
        root = self._root
        if root is None:
            j = None
        else:
            j = root._j
        HW.render(j, self._brightness)
        self._last = HW.monotonic()

    def _auto_tick(self):
        if self._auto and self in _displays:
            if HW.monotonic() - self._last >= 1.0 / 30:
                self._render()

    # --- API ---
    def refresh(self, *, target_frames_per_second=None, minimum_frames_per_second=0):
        self._render()
        return True

    @property
    def root_group(self):
        return self._root

    @root_group.setter
    def root_group(self, group):
        if group is not None and not isinstance(group, displayio.Group):
            raise TypeError("root_group must be a Group")
        old = self._root
        if group is not None and group is not old and group is not displayio.CIRCUITPYTHON_TERMINAL:
            if group._in_group:
                raise ValueError("Group already used")
            group._in_group = True
        if old is not None and old is not group and old is not displayio.CIRCUITPYTHON_TERMINAL:
            old._in_group = False
        self._root = group
        if self._auto:
            self._render()

    def show(self, group):
        raise AttributeError("'BusDisplay' object has no attribute 'show'")

    @property
    def auto_refresh(self):
        return self._auto

    @auto_refresh.setter
    def auto_refresh(self, v):
        self._auto = bool(v)

    @property
    def brightness(self):
        return self._brightness

    @brightness.setter
    def brightness(self, v):
        v = float(v)
        if not 0.0 <= v <= 1.0:
            raise ValueError("Brightness must be 0-1.0")
        self._brightness = v
        HW.backlight(v)

    @property
    def width(self):
        return self._width

    @property
    def height(self):
        return self._height

    @property
    def rotation(self):
        return self._rotation

    @rotation.setter
    def rotation(self, v):
        self._rotation = v % 360

    @property
    def bus(self):
        return self._bus

    def fill_row(self, y, buffer):
        return buffer


_hook_registered = [False]


def _tick(now=None):
    for d in list(_displays):
        d._auto_tick()


def _register_hook():
    if not _hook_registered[0]:
        _hook_registered[0] = True
        HW.idleHooks.append(_tick)


def _release_all():
    for d in list(_displays):
        if d._root is not None and d._root is not displayio.CIRCUITPYTHON_TERMINAL:
            d._root._in_group = False
    del _displays[:]
