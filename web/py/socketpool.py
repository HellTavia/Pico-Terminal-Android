class SocketPool:
    AF_INET = 2
    SOCK_STREAM = 1
    SOCK_DGRAM = 2
    SOL_SOCKET = 0xfff
    SO_REUSEADDR = 4
    TCP_NODELAY = 1
    IPPROTO_TCP = 6
    EAI_NONAME = -2

    class gaierror(OSError):
        pass

    def __init__(self, radio):
        self._radio = radio

    def getaddrinfo(self, host, port, family=0, type=0, proto=0, flags=0):
        raise SocketPool.gaierror(-2, "Name or service not known")

    def socket(self, family=2, type=1, proto=0):
        raise OSError(113)
