# usb_cdc (emulated): the USB console exists but no host is connected.
from _cp import HW


class Serial:
    def __init__(self):
        self.timeout = 1
        self.write_timeout = None

    @property
    def connected(self):
        return False

    @property
    def in_waiting(self):
        return 0

    @property
    def out_waiting(self):
        return 0

    def read(self, size=1):
        if self.timeout:
            HW.sleep(self.timeout)
        return b""

    def readinto(self, buf):
        if self.timeout:
            HW.sleep(self.timeout)
        return 0

    def readline(self, size=-1):
        if self.timeout:
            HW.sleep(self.timeout)
        return b""

    def readlines(self):
        return []

    def write(self, buf):
        return len(buf)

    def flush(self):
        pass

    def reset_input_buffer(self):
        pass

    def reset_output_buffer(self):
        pass


console = Serial()
data = None


def disable():
    pass


def enable(*, console=True, data=False):
    pass
