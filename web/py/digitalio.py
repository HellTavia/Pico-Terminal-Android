# digitalio (emulated). Buttons of the Pico-Terminal are wired to
# GP9 (A = down), GP8 (B = select), GP3 (C = cancel), active low.
from _cp import HW, Pin, raise_deinited
import _spiflash

# bit masks used by the UI thread
_BTN = {9: 2, 8: 16, 3: 32}


class Direction:
    INPUT = "INPUT"
    OUTPUT = "OUTPUT"


class Pull:
    UP = "UP"
    DOWN = "DOWN"


class DriveMode:
    PUSH_PULL = "PUSH_PULL"
    OPEN_DRAIN = "OPEN_DRAIN"


_outputs = {}


class DigitalInOut:
    def __init__(self, pin):
        if not isinstance(pin, Pin):
            raise TypeError("pin must be a Pin")
        self._pin = pin
        self._dir = Direction.INPUT
        self._pull = None
        self._val = False
        self._drive = DriveMode.PUSH_PULL
        self._deinit = False

    def deinit(self):
        self._deinit = True
        _outputs.pop(self._pin._num, None)

    def deinited(self):
        return self._deinit

    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.deinit()

    def _check(self):
        if self._deinit:
            raise_deinited()

    def switch_to_output(self, value=False, drive_mode=DriveMode.PUSH_PULL):
        self._check()
        self._dir = Direction.OUTPUT
        self._val = bool(value)
        self._drive = drive_mode
        self._pull = None
        _outputs[self._pin._num] = self._val
        self._notify()

    def _notify(self):
        if self._pin._num == 1:  # SD slot chip select
            f = _spiflash.get()
            if f is not None:
                f.cs(self._val if self._dir == Direction.OUTPUT else True)

    def switch_to_input(self, pull=None):
        self._check()
        self._dir = Direction.INPUT
        self._pull = pull
        _outputs.pop(self._pin._num, None)
        self._notify()

    @property
    def direction(self):
        self._check()
        return self._dir

    @direction.setter
    def direction(self, d):
        self._check()
        if d == Direction.OUTPUT:
            self.switch_to_output()
        else:
            self.switch_to_input()

    @property
    def value(self):
        self._check()
        if self._dir == Direction.OUTPUT:
            return self._val
        n = self._pin._num
        if n == 1:
            # SD slot chip select: a DiM card pulls the line up
            if _spiflash.get() is not None:
                return True
            return self._pull == Pull.UP
        m = _BTN.get(n)
        if m is not None:
            pressed = (HW.buttons() & m) != 0
            if pressed:
                return False
            return self._pull != Pull.DOWN
        return self._pull == Pull.UP

    @value.setter
    def value(self, v):
        self._check()
        if self._dir != Direction.OUTPUT:
            raise AttributeError("Cannot set value when direction is input.")
        self._val = bool(v)
        _outputs[self._pin._num] = self._val
        self._notify()

    @property
    def pull(self):
        self._check()
        return self._pull

    @pull.setter
    def pull(self, p):
        self._check()
        if self._dir == Direction.OUTPUT:
            raise AttributeError("Pull not used when direction is output.")
        self._pull = p

    @property
    def drive_mode(self):
        return self._drive

    @drive_mode.setter
    def drive_mode(self, m):
        if self._dir == Direction.INPUT:
            raise AttributeError("Drive mode not used when direction is input.")
        self._drive = m
