# Shared helpers for the emulated CircuitPython native modules.
from browser import self as _js

HW = _js.HW
D = HW.D
_B = _js.__BRYTHON__


def js_bytes(arr):
    """JS array of ints -> Python bytes (no copy)."""
    return _B.fast_bytes(arr)


def buf_list(b):
    """Readable buffer -> something JS can index quickly."""
    if isinstance(b, (bytes, bytearray)):
        return b
    if isinstance(b, memoryview):
        return bytes(b)
    try:
        return bytes(b)
    except Exception:
        return bytes(list(b))


class Pin:
    """microcontroller.Pin"""
    __slots__ = ("_name", "_num")

    def __init__(self, name, num):
        self._name = name
        self._num = num

    def __repr__(self):
        return "board." + self._name

    def __hash__(self):
        return self._num

    def __eq__(self, other):
        return isinstance(other, Pin) and other._num == self._num


PINS = {}


def pin(name, num):
    p = PINS.get(num)
    if p is None:
        p = Pin(name, num)
        PINS[num] = p
    return p


class DeinitError(ValueError):
    pass


def raise_deinited():
    raise ValueError("Object has been deinitialized and can no longer be used. Create a new object.")
