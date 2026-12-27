# analogio (emulated)
#  GP28: resistor-ladder buttons (UP < 10000, LEFT < 30000, RIGHT < 50000)
#  GP27: TP4057 STDBY pin (low = charge complete)
#  GP29 (VOLTAGE_MONITOR): VSYS / 3
from _cp import HW, Pin, raise_deinited


def _vsys_raw():
    st = HW.state()
    pct = st.bat if st.bat is not None else 100
    if st.chg:
        v = 5.0
    else:
        v = 3.45 + 0.70 * max(0, min(100, pct)) / 100.0
    return int(65535 * v / 9.9)


class AnalogIn:
    def __init__(self, pin):
        if not isinstance(pin, Pin):
            raise TypeError("pin must be a Pin")
        if pin._num not in (26, 27, 28, 29):
            raise ValueError("%r does not have ADC capabilities" % pin)
        self._pin = pin
        self._deinit = False

    def deinit(self):
        self._deinit = True

    def deinited(self):
        return self._deinit

    def __enter__(self):
        return self

    def __exit__(self, *a):
        self.deinit()

    @property
    def reference_voltage(self):
        return 3.3

    @property
    def value(self):
        if self._deinit:
            raise_deinited()
        n = self._pin._num
        if n == 28:
            b = HW.buttons()
            if b & 1:
                return 4200
            if b & 4:
                return 21000
            if b & 8:
                return 41000
            return 65520
        if n == 27:
            st = HW.state()
            if st.chg and (st.bat or 0) >= 100:
                return 96
            return 65520
        if n == 29:
            return _vsys_raw()
        return 0
