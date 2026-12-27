# fourwire (emulated SPI display bus)
_buses = []


class FourWire:
    def __init__(self, spi_bus, *, command=None, chip_select=None, reset=None, baudrate=24000000,
                 polarity=0, phase=0):
        self._spi = spi_bus
        self._command = command
        self._cs = chip_select
        self._reset = reset
        self._baud = baudrate
        _buses.append(self)

    def reset(self):
        pass

    def send(self, command, data, *, toggle_every_byte=False):
        pass

    def deinit(self):
        if self in _buses:
            _buses.remove(self)


def _release_all():
    del _buses[:]
