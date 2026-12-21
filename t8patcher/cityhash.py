"""CityHash64, which Unreal uses for package ids, object ids and name tables."""
import struct

M = (1 << 64) - 1
K0, K1, K2 = 0xC3A5C85C97CB3127, 0xB492B66FBE98F273, 0x9AE16A3B2F90404F


def _r(v, s):
    return ((v >> s) | (v << (64 - s))) & M if s else v


def _mix(v):
    return v ^ (v >> 47)


def _len16(u, v, mul=0x9DDFEA08EB382D69):
    a = _mix(((u ^ v) * mul) & M)
    return (_mix(((v ^ a) * mul) & M) * mul) & M


def _swap(v):
    return int.from_bytes(v.to_bytes(8, "little"), "big")


def city64(s):
    n = len(s)

    def f(i):
        return int.from_bytes(s[i:i + 8], "little")

    def f4(i):
        return int.from_bytes(s[i:i + 4], "little")

    if n <= 16:
        if n >= 8:
            mul = K2 + n * 2
            a, b = (f(0) + K2) & M, f(n - 8)
            return _len16((_r(b, 37) * mul + a) & M, ((_r(a, 25) + b) * mul) & M, mul)
        if n >= 4:
            return _len16(n + (f4(0) << 3), f4(n - 4), K2 + n * 2)
        if n:
            y, z = s[0] + (s[n >> 1] << 8), n + (s[n - 1] << 2)
            return (_mix((y * K2 ^ z * K0) & M) * K2) & M
        return K2
    if n <= 32:
        mul = K2 + n * 2
        a, b, c, d = f(0) * K1 & M, f(8), f(n - 8) * mul & M, f(n - 16) * K2 & M
        return _len16((_r((a + b) & M, 43) + _r(c, 30) + d) & M,
                      (a + _r((b + K2) & M, 18) + c) & M, mul)
    if n <= 64:
        mul = K2 + n * 2
        a, b, c, d = f(0) * K2 & M, f(8), f(n - 24), f(n - 32)
        e, g, h, i = f(16) * K2 & M, f(24) * 9 & M, f(n - 8), f(n - 16) * mul & M
        u = (_r((a + h) & M, 43) + (_r(b, 30) + c) * 9) & M
        v = (((a + h) & M ^ d) + g + 1) & M
        w = (_swap((u + v) * mul & M) + i) & M
        x = (_r((e + g) & M, 42) + c) & M
        y = (_swap((v + w) * mul & M) + h) * mul & M
        z = (e + g + c) & M
        a = (_swap(((x + z) * mul + y) & M) + b) & M
        return (_mix(((z + a) * mul + d + i) & M) * mul + x) & M

    def weak(i, a, b):
        w, x, y, z = f(i), f(i + 8), f(i + 16), f(i + 24)
        a = (a + w) & M
        b = _r((b + a + z) & M, 21)
        c = a
        a = (a + x + y) & M
        return (a + z) & M, (b + _r(a, 44) + c) & M

    x, y = f(n - 40), (f(n - 16) + f(n - 56)) & M
    z = _len16((f(n - 48) + n) & M, f(n - 24))
    v = weak(n - 64, n, z)
    w = weak(n - 32, (y + K1) & M, x)
    x = (x * K1 + f(0)) & M
    for p in range(0, (n - 1) & ~63, 64):
        x = _r((x + y + v[0] + f(p + 8)) & M, 37) * K1 & M
        y = _r((y + v[1] + f(p + 48)) & M, 42) * K1 & M
        x ^= w[1]
        y = (y + v[0] + f(p + 40)) & M
        z = _r((z + w[0]) & M, 33) * K1 & M
        v = weak(p, v[1] * K1 & M, (x + w[0]) & M)
        w = weak(p + 32, (z + w[1]) & M, (y + f(p + 16)) & M)
        z, x = x, z
    return _len16((_len16(v[0], w[0]) + _mix(y) * K1 + z) & M, (_len16(v[1], w[1]) + x) & M)


def name_hash(text):
    """Hash stored for one entry of a package's name table."""
    low = text.lower()
    return city64(low.encode("latin1") if low.isascii() else low.encode("utf-16le"))


def path_hash(text):
    """Hash of a package name (its id) or of an object's path inside a package."""
    return city64(text.lower().encode("utf-16le"))


def package_id(name):
    return struct.pack("<Q", path_hash(name))
