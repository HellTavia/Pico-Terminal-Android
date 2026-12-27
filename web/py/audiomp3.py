# audiomp3 (emulated): playback is done by the phone's decoder.
class MP3Decoder:
    def __init__(self, file, buffer=None):
        if isinstance(file, str):
            import os
            os.stat(file)  # raises OSError if missing, like open()
            self._path = file
        else:
            self._path = getattr(file, "_path", None)
        self.sample_rate = 44100
        self.bits_per_sample = 16
        self.channel_count = 2
        self.rms_level = 0.0
        self.samples_decoded = 0

    @property
    def file(self):
        return self._path

    @file.setter
    def file(self, f):
        self._path = f if isinstance(f, str) else getattr(f, "_path", None)

    def open(self, filepath):
        self._path = filepath

    def deinit(self):
        pass

    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.deinit()
