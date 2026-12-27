from _cp import HW


def neopixel_write(digitalinout, buf):
    b = bytes(buf)
    if len(b) >= 3:
        HW.post({"t": "led", "c": [b[0], b[1], b[2]]})
