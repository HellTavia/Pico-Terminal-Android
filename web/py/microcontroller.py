# microcontroller module (emulated RP2350)
from _cp import HW, Pin
import _cp


class _NVM:
    def __len__(self):
        return 4096

    def __getitem__(self, idx):
        if isinstance(idx, slice):
            start, stop, step = idx.indices(4096)
            return bytearray([HW.nvm_get(i) for i in range(start, stop, step)])
        if idx < 0:
            idx += 4096
        if not 0 <= idx < 4096:
            raise IndexError("index out of range")
        return HW.nvm_get(idx)

    def __setitem__(self, idx, value):
        if isinstance(idx, slice):
            start, stop, step = idx.indices(4096)
            rng = range(start, stop, step)
            value = bytes(value)
            if len(value) != len(rng):
                raise ValueError("Slice and value different lengths.")
            for i, v in zip(rng, value):
                HW.nvm_set(i, v)
        else:
            if idx < 0:
                idx += 4096
            HW.nvm_set(idx, value)
        HW.nvm_flush()


nvm = _NVM()


class Processor:
    def __init__(self):
        self._freq = 150000000

    @property
    def frequency(self):
        return self._freq

    @frequency.setter
    def frequency(self, value):
        self._freq = int(value)

    @property
    def temperature(self):
        return 27.0 + (HW.monotonic() % 7) * 0.1

    @property
    def voltage(self):
        return 3.3

    @property
    def uid(self):
        return bytearray(b"\xe6\x61\x41\x04\x03\x52\x2a\x2b")

    @property
    def reset_reason(self):
        return ResetReason.POWER_ON if HW.hard else ResetReason.SOFTWARE


cpu = Processor()
cpus = (cpu, Processor())


class ResetReason:
    POWER_ON = "POWER_ON"
    BROWNOUT = "BROWNOUT"
    SOFTWARE = "SOFTWARE"
    DEEP_SLEEP_ALARM = "DEEP_SLEEP_ALARM"
    RESET_PIN = "RESET_PIN"
    WATCHDOG = "WATCHDOG"
    UNKNOWN = "UNKNOWN"
    RESCUE_DEBUG = "RESCUE_DEBUG"


class RunMode:
    NORMAL = "NORMAL"
    SAFE_MODE = "SAFE_MODE"
    BOOTLOADER = "BOOTLOADER"
    UF2 = "UF2"


_next_mode = RunMode.NORMAL


def on_next_reset(run_mode):
    global _next_mode
    _next_mode = run_mode


def reset():
    HW.reset(True)
    while True:
        HW.sleep(1000)


def delay_us(delay):
    HW.sleep(delay / 1000000)


def disable_interrupts():
    pass


def enable_interrupts():
    pass


class _PinNS:
    pass


pin = _PinNS()
for _num, _p in list(_cp.PINS.items()):
    setattr(pin, "GPIO%d" % _num, _p)
