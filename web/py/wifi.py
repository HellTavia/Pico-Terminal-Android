# wifi (emulated). The radio works but no access point is in range.
from _cp import HW


class AuthMode:
    OPEN = "OPEN"
    WPA2 = "WPA2"


class Radio:
    def __init__(self):
        self._enabled = True
        self.hostname = "cpy-pico2w"
        self.tx_power = 20

    @property
    def enabled(self):
        return self._enabled

    @enabled.setter
    def enabled(self, v):
        self._enabled = bool(v)

    def start_scanning_networks(self, *, start_channel=1, stop_channel=11):
        # like CircuitPython, the scan runs while the iterator is consumed
        def scan():
            HW.sleep(1.2)
            return
            yield
        return scan()

    def stop_scanning_networks(self):
        pass

    def connect(self, ssid, password="", *, channel=0, bssid=None, timeout=None):
        HW.sleep(2.0)
        raise ConnectionError("No network with that ssid")

    @property
    def connected(self):
        return False

    @property
    def ipv4_address(self):
        return None

    @property
    def ipv4_gateway(self):
        return None

    @property
    def ipv4_subnet(self):
        return None

    @property
    def ipv4_dns(self):
        return None

    @property
    def ap_info(self):
        return None

    @property
    def mac_address(self):
        return b"\x28\xcd\xc1\x0a\x0b\x0c"

    def ping(self, ip, *, timeout=0.5):
        return None

    def start_ap(self, *a, **k):
        raise NotImplementedError()

    def stop_ap(self):
        pass

    def stop_station(self):
        pass


radio = Radio()


class Network:
    pass
