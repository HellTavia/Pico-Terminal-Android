# rp2pio (emulated). State machines are accepted and their programs kept;
# a state machine driving the speaker pin (GP2) is executed by a PIO
# interpreter in hw.js to produce sound. Nothing is connected to the
# other pins, so inputs never receive data.
from _cp import HW, Pin, raise_deinited

_SPEAKER = 2


class StateMachine:
    def __init__(self, program, frequency, *, init=None, first_out_pin=None, out_pin_count=1,
                 initial_out_pin_state=0, initial_out_pin_direction=0xFFFFFFFF, first_in_pin=None,
                 in_pin_count=1, pull_in_pin_up=0, pull_in_pin_down=0, first_set_pin=None,
                 set_pin_count=1, initial_set_pin_state=0, initial_set_pin_direction=0x1F,
                 first_sideset_pin=None, sideset_pin_count=1, sideset_pindirs=False,
                 initial_sideset_pin_state=0, initial_sideset_pin_direction=0x1F,
                 sideset_enable=False, jmp_pin=None, jmp_pin_pull=None, exclusive_pin_use=True,
                 auto_pull=False, pull_threshold=32, out_shift_right=True, wait_for_txstall=True,
                 auto_push=False, push_threshold=32, in_shift_right=True, user_interruptible=True,
                 wrap_target=0, wrap=-1, offset=-1, fifo_type="auto", mov_status_type="txfifo",
                 mov_status_n=0, in_count=None, pio_version=0):
        self._prog = list(program)
        if not self._prog:
            raise ValueError("Program must contain at least one 16-bit instruction.")
        self._freq = int(frequency)
        pins = [first_out_pin, first_set_pin, first_sideset_pin]
        self._sound = any(isinstance(p, Pin) and p._num == _SPEAKER for p in pins)
        self._sm = HW.pio_new(self._prog, self._freq, None) if self._sound else None
        self._deinit = False
        self._rxstall = False
        self._txstall = False
        self._writing = False

    def _check(self):
        if self._deinit:
            raise_deinited()

    def deinit(self):
        if self._sm is not None and not self._deinit:
            HW.pio_stop(self._sm)
        self._deinit = True

    def deinited(self):
        return self._deinit

    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.deinit()

    def restart(self):
        self._check()

    def run(self, instructions):
        self._check()

    def stop(self):
        self._check()

    def write(self, buffer, *, start=0, end=None, swap=False):
        self._check()
        if self._sm is not None:
            data = list(buffer)[start:end]
            HW.pio_play(self._sm, data)

    def background_write(self, once=None, *, loop=None, loop2=None, swap=False):
        self._check()
        if self._sm is not None and once is not None:
            HW.pio_play(self._sm, list(once))

    def stop_background_write(self):
        self._check()
        if self._sm is not None:
            HW.pio_stop(self._sm)

    @property
    def writing(self):
        return False

    @property
    def pending(self):
        return 0

    @property
    def pending_write(self):
        return 0

    @property
    def pending_read(self):
        return 0

    @property
    def frequency(self):
        return self._freq

    @frequency.setter
    def frequency(self, f):
        self._freq = int(f)

    @property
    def txstall(self):
        return True

    @property
    def rxstall(self):
        return False

    @property
    def in_waiting(self):
        return 0

    def clear_rxfifo(self):
        pass

    def clear_txstall(self):
        pass

    def readinto(self, buffer, *, start=0, end=None, swap=False):
        # blocks until data arrives; nothing is connected
        self._check()
        while True:
            HW.sleep(0.05)

    def write_readinto(self, buffer_out, buffer_in, *, out_start=0, out_end=None, in_start=0,
                       in_end=None):
        self.write(buffer_out, start=out_start, end=out_end)
        self.readinto(buffer_in, start=in_start, end=in_end)

    @property
    def last_read(self):
        return None

    @property
    def last_write(self):
        return None

    @property
    def offset(self):
        return 0

    @property
    def pc(self):
        return 0


def pins_are_sequential(pins):
    nums = [p._num for p in pins]
    return all(b - a == 1 for a, b in zip(nums, nums[1:]))
