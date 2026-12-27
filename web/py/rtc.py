# rtc (emulated). The RP2350 RTC keeps time across soft reloads; after a
# hard reset it starts at 2000-01-01 00:00:00.
import time
from _cp import HW


class RTC:
    def __init__(self):
        self.calibration = 0

    @property
    def datetime(self):
        return time.localtime()

    @datetime.setter
    def datetime(self, value):
        import _tm
        t = _tm.from_tuple(tuple(value))
        HW.rtc_set(t)


def set_time_source(rtc):
    pass
