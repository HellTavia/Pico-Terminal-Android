# pulseio (emulated): nothing ever pulses on the inputs.
from _cp import HW


class PulseIn:
    def __init__(self, pin, maxlen=2, *, idle_state=False):
        self._maxlen = maxlen
        self._idle = idle_state
        self._paused = False
        self._q = []

    def deinit(self):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.deinit()

    def pause(self):
        self._paused = True

    def resume(self, trigger_duration=0):
        self._paused = False

    def clear(self):
        self._q = []

    def popleft(self):
        if not self._q:
            raise IndexError("pop from empty PulseIn")
        return self._q.pop(0)

    @property
    def maxlen(self):
        return self._maxlen

    @property
    def paused(self):
        return self._paused

    def __len__(self):
        return 0

    def __bool__(self):
        return False

    def __getitem__(self, i):
        raise IndexError("index out of range")


class PulseOut:
    def __init__(self, pin, *, frequency=38000, duty_cycle=1 << 15):
        pass

    def deinit(self):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.deinit()

    def send(self, pulses):
        total = 0
        for p in pulses:
            total += p
        HW.sleep(total / 1000000)
