class RawSample:
    def __init__(self, buffer, *, channel_count=1, sample_rate=8000, single_buffer=True):
        self.sample_rate = sample_rate
        self._buf = buffer

    def deinit(self):
        pass


class WaveFile:
    def __init__(self, file, buffer=None):
        self.file = file
        self.sample_rate = 22050
        self.channel_count = 1
        self.bits_per_sample = 16

    def deinit(self):
        pass
