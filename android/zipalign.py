#!/usr/bin/env python3
"""Minimal zipalign: rewrites a zip so that the data of every STORED entry
starts on a 4-byte boundary (by padding the local header extra field)."""
import struct
import sys
import zipfile


def align(src, dst, alignment=4):
    zin = zipfile.ZipFile(src)
    raw = open(src, "rb").read()
    out = bytearray()
    central = bytearray()
    count = 0
    for info in zin.infolist():
        lh = info.header_offset
        sig, ver, flag, comp, mtime, mdate, crc, csize, usize, nlen, xlen = struct.unpack(
            "<IHHHHHIIIHH", raw[lh:lh + 30])
        assert sig == 0x04034B50
        name = raw[lh + 30:lh + 30 + nlen]
        extra = raw[lh + 30 + nlen:lh + 30 + nlen + xlen]
        data_start = lh + 30 + nlen + xlen
        data = raw[data_start:data_start + info.compress_size]
        if flag & 0x08:
            raise SystemExit("data descriptors not supported")
        new_off = len(out)
        extra = b""  # drop old extra fields
        if comp == 0:
            pad = (-(new_off + 30 + nlen)) % alignment
            extra = b"\x00" * pad
        out += struct.pack("<IHHHHHIIIHH", 0x04034B50, ver, flag, comp, mtime, mdate, crc,
                           info.compress_size, info.file_size, nlen, len(extra))
        out += name + extra + data
        # central directory record
        cextra = b""
        ccomment = info.comment
        central += struct.pack("<IHHHHHHIIIHHHHHII", 0x02014B50, info.create_version | (info.create_system << 8),
                               info.extract_version, flag, comp, mtime, mdate, crc, info.compress_size,
                               info.file_size, nlen, len(cextra), len(ccomment), 0, info.internal_attr,
                               info.external_attr, new_off)
        central += name + cextra + ccomment
        count += 1
    cd_off = len(out)
    out += central
    out += struct.pack("<IHHHHIIH", 0x06054B50, 0, 0, count, count, len(central), cd_off, 0)
    open(dst, "wb").write(out)


if __name__ == "__main__":
    align(sys.argv[1], sys.argv[2])
