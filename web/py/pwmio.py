# pwmio (emulated). GP15 drives the speaker volume (duty high = quiet).
from _cp import HW, Pin, raise_deinited

_last_sent = [None, 0.0]


def _send_volume(duty, force=False):
    g = 1.0 - duty / 65535.0
    now = HW.monotonic()
    if force or _last_sent[0] is None or (abs(g - _last_sent[0]) > 0.0005 and now - _last_sent[1] > 0.02):
        _last_sent[0] = g
        _last_sent[1] = now
        HW.volume(g)


class PWMOut:
    def __init__(self, pin, *, duty_cycle=0, frequency=500, variable_frequency=False):
        if not isinstance(pin, Pin):
            raise TypeError("pin must be a Pin")
        if frequency <= 0:
            raise ValueError("Invalid PWM frequency")
        self._pin = pin
        self._duty = int(duty_cycle)
        self._freq = int(frequency)
        self._var = variable_frequency
        self._deinit = False
        self._apply(True)

    def _apply(self, force=False):
        if self._pin._num == 15:
            _send_volume(self._duty, force)

    def deinit(self):
        self._deinit = True

    def deinited(self):
        return self._deinit

    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.deinit()

    @property
    def duty_cycle(self):
        if self._deinit:
            raise_deinited()
        return self._duty

    @duty_cycle.setter
    def duty_cycle(self, v):
        if self._deinit:
            raise_deinited()
        v = int(v)
        if not 0 <= v <= 65535:
            raise ValueError("duty_cycle must be 0-65535")
        self._duty = v
        self._apply(v in (0, 65535))

    @property
    def frequency(self):
        return self._freq

    @frequency.setter
    def frequency(self, f):
        if not self._var:
            raise AttributeError("PWM frequency not writable when variable_frequency is False on construction.")
        self._freq = int(f)


# flush pending volume changes from the idle loop
def _flush():
    pass
