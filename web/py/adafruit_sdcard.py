# adafruit_sdcard replacement: the SD card is the image bundled with the app.
from _cp import HW


class SDCard:
    def __init__(self, spi, cs, baudrate=1320000):
        if str(HW.slot()) != "sd" or HW.fs_stat("/sd") is False:
            raise OSError("no SD card")
        self._spi = spi
        self._cs = cs

    def count(self):
        return 62333952

    def readblocks(self, start_block, buf):
        for i in range(len(buf)):
            buf[i] = 0

    def writeblocks(self, start_block, buf):
        pass
