# aesio (emulated): AES-128/192/256 in ECB, CBC and CTR modes, with the
# CircuitPython API (AES(key, mode=MODE_ECB, IV=None, segment_size=8)).
MODE_ECB = 1
MODE_CBC = 2
MODE_CTR = 6

_SBOX = bytes.fromhex(
    "637c777bf26b6fc53001672bfed7ab76ca82c97dfa5947f0add4a2af9ca472c0"
    "b7fd9326363ff7cc34a5e5f171d8311504c723c31896059a071280e2eb27b275"
    "09832c1a1b6e5aa0523bd6b329e32f8453d100ed20fcb15b6acbbe394a4c58cf"
    "d0efaafb434d338545f9027f503c9fa851a3408f929d38f5bcb6da2110fff3d2"
    "cd0c13ec5f974417c4a77e3d645d197360814fdc222a908846eeb814de5e0bdb"
    "e0323a0a4906245cc2d3ac629195e479e7c8376d8dd54ea96c56f4ea657aae08"
    "ba78252e1ca6b4c6e8dd741f4bbd8b8a703eb5664803f60e613557b986c11d9e"
    "e1f8981169d98e949b1e87e9ce5528df8ca1890dbfe6426841992d0fb054bb16")
_INV = bytearray(256)
for _i, _v in enumerate(_SBOX):
    _INV[_v] = _i
_INV = bytes(_INV)
_RCON = (0x01, 0x02, 0x04, 0x08, 0x10, 0x20, 0x40, 0x80, 0x1B, 0x36, 0x6C, 0xD8, 0xAB, 0x4D)


def _xt(a):
    a <<= 1
    return (a ^ 0x1B) & 0xFF if a & 0x100 else a


def _mul(a, b):
    r = 0
    while b:
        if b & 1:
            r ^= a
        a = _xt(a)
        b >>= 1
    return r


def _expand(key):
    nk = len(key) // 4
    nr = nk + 6
    w = [list(key[4 * i:4 * i + 4]) for i in range(nk)]
    for i in range(nk, 4 * (nr + 1)):
        t = list(w[i - 1])
        if i % nk == 0:
            t = t[1:] + t[:1]
            t = [_SBOX[b] for b in t]
            t[0] ^= _RCON[i // nk - 1]
        elif nk > 6 and i % nk == 4:
            t = [_SBOX[b] for b in t]
        w.append([w[i - nk][j] ^ t[j] for j in range(4)])
    return [sum(w[4 * r:4 * r + 4], []) for r in range(nr + 1)], nr


def _enc_block(rk, nr, blk):
    s = [blk[i] ^ rk[0][i] for i in range(16)]
    for rnd in range(1, nr + 1):
        s = [_SBOX[b] for b in s]
        # shift rows (column-major state)
        s = [s[0], s[5], s[10], s[15], s[4], s[9], s[14], s[3],
             s[8], s[13], s[2], s[7], s[12], s[1], s[6], s[11]]
        if rnd != nr:
            m = []
            for c in range(4):
                a0, a1, a2, a3 = s[4 * c:4 * c + 4]
                m += [_xt(a0) ^ _xt(a1) ^ a1 ^ a2 ^ a3,
                      a0 ^ _xt(a1) ^ _xt(a2) ^ a2 ^ a3,
                      a0 ^ a1 ^ _xt(a2) ^ _xt(a3) ^ a3,
                      _xt(a0) ^ a0 ^ a1 ^ a2 ^ _xt(a3)]
            s = m
        k = rk[rnd]
        s = [s[i] ^ k[i] for i in range(16)]
    return bytes(s)


def _dec_block(rk, nr, blk):
    s = [blk[i] ^ rk[nr][i] for i in range(16)]
    for rnd in range(nr - 1, -1, -1):
        s = [s[0], s[13], s[10], s[7], s[4], s[1], s[14], s[11],
             s[8], s[5], s[2], s[15], s[12], s[9], s[6], s[3]]
        s = [_INV[b] for b in s]
        k = rk[rnd]
        s = [s[i] ^ k[i] for i in range(16)]
        if rnd != 0:
            m = []
            for c in range(4):
                a0, a1, a2, a3 = s[4 * c:4 * c + 4]
                m += [_mul(a0, 14) ^ _mul(a1, 11) ^ _mul(a2, 13) ^ _mul(a3, 9),
                      _mul(a0, 9) ^ _mul(a1, 14) ^ _mul(a2, 11) ^ _mul(a3, 13),
                      _mul(a0, 13) ^ _mul(a1, 9) ^ _mul(a2, 14) ^ _mul(a3, 11),
                      _mul(a0, 11) ^ _mul(a1, 13) ^ _mul(a2, 9) ^ _mul(a3, 14)]
            s = m
    return bytes(s)


class AES:
    def __init__(self, key, mode=MODE_ECB, IV=None, segment_size=8):
        self._mode = mode
        self.rekey(key, IV)

    def rekey(self, key, IV=None):
        key = bytes(key)
        if len(key) not in (16, 24, 32):
            raise ValueError("Key length must be 16, 24, or 32 bytes")
        self._rk, self._nr = _expand(key)
        if IV is not None:
            IV = bytes(IV)
            if len(IV) != 16:
                raise ValueError("IV must be 16 bytes")
        self._iv = bytearray(IV) if IV is not None else bytearray(16)
        self._ks = b""

    @property
    def mode(self):
        return self._mode

    @mode.setter
    def mode(self, m):
        if m not in (MODE_ECB, MODE_CBC, MODE_CTR):
            raise NotImplementedError("Requested AES mode is unsupported")
        self._mode = m

    def _check(self, src, dest):
        if len(dest) < len(src):
            raise ValueError("Destination buffer must be at least as large as source")
        if self._mode == MODE_ECB and len(src) != 16:
            raise ValueError("ECB only operates on 16 bytes at a time")
        if self._mode == MODE_CBC and len(src) % 16:
            raise ValueError("CBC blocks must be multiples of 16 bytes")

    def _ctr(self, src, dest):
        src = bytes(src)
        out = bytearray(len(src))
        ks = self._ks
        pos = 0
        for i in range(len(src)):
            if pos >= len(ks):
                ks = _enc_block(self._rk, self._nr, bytes(self._iv))
                pos = 0
                for k in range(15, -1, -1):
                    self._iv[k] = (self._iv[k] + 1) & 0xFF
                    if self._iv[k]:
                        break
            out[i] = src[i] ^ ks[pos]
            pos += 1
        self._ks = ks[pos:]
        dest[0:len(out)] = out

    def encrypt_into(self, src, dest):
        self._check(src, dest)
        src = bytes(src)
        if self._mode == MODE_ECB:
            dest[0:16] = _enc_block(self._rk, self._nr, src)
        elif self._mode == MODE_CBC:
            out = bytearray()
            for i in range(0, len(src), 16):
                blk = bytes(a ^ b for a, b in zip(src[i:i + 16], self._iv))
                c = _enc_block(self._rk, self._nr, blk)
                self._iv = bytearray(c)
                out += c
            dest[0:len(out)] = out
        else:
            self._ctr(src, dest)

    def decrypt_into(self, src, dest):
        self._check(src, dest)
        src = bytes(src)
        if self._mode == MODE_ECB:
            dest[0:16] = _dec_block(self._rk, self._nr, src)
        elif self._mode == MODE_CBC:
            out = bytearray()
            for i in range(0, len(src), 16):
                c = src[i:i + 16]
                p = _dec_block(self._rk, self._nr, c)
                out += bytes(a ^ b for a, b in zip(p, self._iv))
                self._iv = bytearray(c)
            dest[0:len(out)] = out
        else:
            self._ctr(src, dest)
