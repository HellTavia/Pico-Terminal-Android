# bitbangio (emulated)
import _i2cdev
from busio import SPI as _SPI


class I2C(_i2cdev.I2CBus):
    def __init__(self, scl, sda, *, frequency=400000, timeout=255):
        _i2cdev.I2CBus.__init__(self, scl, sda, frequency)


class SPI(_SPI):
    pass
