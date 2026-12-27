# busio (emulated). Nothing is attached to the UART / I2C busses except
# what the Pico-Terminal wires to SPI (display + SD card), which is
# emulated at a higher level (busdisplay / adafruit_sdcard / storage).
from _cp import HW, Pin, raise_deinited
import _i2cdev
import _spiflash


class SPI:
    def __init__(self, clock, MOSI=None, MISO=None, half_duplex=False):
        self._clock = clock
        self._mosi = MOSI
        self._miso = MISO
        self._locked = False
        self._baud = 100000
        self._pol = 0
        self._pha = 0
        self._bits = 8
        self._deinit = False

    def deinit(self):
        self._deinit = True

    def deinited(self):
        return self._deinit

    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.deinit()

    def try_lock(self):
        if self._locked:
            return False
        self._locked = True
        return True

    def unlock(self):
        self._locked = False

    def configure(self, *, baudrate=100000, polarity=0, phase=0, bits=8):
        # RP2 rounds to an achievable rate (clk_peri / even divider)
        div = max(2, int(150000000 / max(1, baudrate)))
        if div % 2:
            div += 1
        self._baud = int(150000000 / div)
        self._pol = polarity
        self._pha = phase
        self._bits = bits

    @property
    def frequency(self):
        return self._baud

    # Only the SD slot is a real SPI peripheral here: when it holds a DiM
    # card (emulated SPI flash) transfers go to it while its CS is low.
    def _dev(self):
        f = _spiflash.get()
        return f if (f is not None and f.selected) else None

    def write(self, buf, *, start=0, end=None):
        d = self._dev()
        if d is not None:
            if end is None:
                end = len(buf)
            d.xfer(bytes(buf[start:end]))

    def readinto(self, buf, *, start=0, end=None, write_value=0):
        if end is None:
            end = len(buf)
        d = self._dev()
        if d is not None:
            data = d.xfer(bytes([write_value]) * (end - start))
            buf[start:end] = data
            return
        for i in range(start, end):
            buf[i] = 0xFF

    def write_readinto(self, out_buf, in_buf, *, out_start=0, out_end=None, in_start=0, in_end=None):
        if in_end is None:
            in_end = len(in_buf)
        if out_end is None:
            out_end = len(out_buf)
        d = self._dev()
        if d is not None:
            data = d.xfer(bytes(out_buf[out_start:out_end]))
            n = in_end - in_start
            in_buf[in_start:in_end] = data[:n]
            return
        for i in range(in_start, in_end):
            in_buf[i] = 0xFF


class I2C(_i2cdev.I2CBus):
    def __init__(self, scl, sda, *, frequency=100000, timeout=255):
        _i2cdev.I2CBus.__init__(self, scl, sda, frequency)


class UART:
    class Parity:
        ODD = "ODD"
        EVEN = "EVEN"

    def __init__(self, tx=None, rx=None, *, rts=None, cts=None, rs485_dir=None, rs485_invert=False,
                 baudrate=9600, bits=8, parity=None, stop=1, timeout=1, receiver_buffer_size=64):
        self.baudrate = baudrate
        self.timeout = timeout
        self._deinit = False

    def deinit(self):
        self._deinit = True

    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.deinit()

    def read(self, nbytes=None):
        HW.sleep(self.timeout)
        return None

    def readinto(self, buf):
        HW.sleep(self.timeout)
        return None

    def readline(self):
        HW.sleep(self.timeout)
        return None

    def write(self, buf):
        return len(buf)

    @property
    def in_waiting(self):
        return 0

    def reset_input_buffer(self):
        pass
