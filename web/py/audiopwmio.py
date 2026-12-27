# audiopwmio (emulated)
from _cp import HW, raise_deinited


class PWMAudioOut:
    def __init__(self, left_channel, *, right_channel=None, quiescent_value=0x8000):
        self._deinit = False
        self._paused = False
        self._src = None

    def deinit(self):
        if not self._deinit:
            HW.mp3_stop()
        self._deinit = True

    def deinited(self):
        return self._deinit

    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.deinit()

    def play(self, sample, *, loop=False):
        if self._deinit:
            raise_deinited()
        self._src = sample
        path = getattr(sample, "_path", None)
        if path:
            HW.mp3_play(path)

    def stop(self):
        HW.mp3_stop()

    @property
    def playing(self):
        if self._deinit:
            raise_deinited()
        return bool(HW.mp3_playing())

    def pause(self):
        self._paused = True

    def resume(self):
        self._paused = False

    @property
    def paused(self):
        return self._paused
