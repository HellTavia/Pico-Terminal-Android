# board module for raspberry_pi_pico2_w (emulated)
from _cp import pin as _pin

board_id = "raspberry_pi_pico2_w"

for _i in range(23):
    globals()["GP%d" % _i] = _pin("GP%d" % _i, _i)
GP26 = _pin("GP26", 26)
GP27 = _pin("GP27", 27)
GP28 = _pin("GP28", 28)
GP26_A0 = GP26
GP27_A1 = GP27
GP28_A2 = GP28
A0 = GP26
A1 = GP27
A2 = GP28
A3 = _pin("VOLTAGE_MONITOR", 29)
VOLTAGE_MONITOR = A3
LED = _pin("LED", 100)
SMPS_MODE = _pin("SMPS_MODE", 101)
VBUS_SENSE = _pin("VBUS_SENSE", 102)
del _i
