"""Decrypt the .SFC movies of Sakura Wars: So Long, My Love (PS2) into plain Sofdec .sfd files.

Python port of the "Sakura 5 PS2 Movie Decrypter" from PS2Tools by punk7890
(https://github.com/punk7890/PS2Tools, src/Main.gd, MIT License, (c) 2024 punk7890).

Only tested on this game. Other games built on the same CRI libraries may scramble their movies the
same way with another key string (--key); finding that string means looking at the game's code.

Differences from the original:
  * No PRIMES.TBL needed. The table that tool asks for is the 1024 consecutive primes starting
    at 16411 (CRI's table), stored as little-endian int16; it is generated here.
  * Command line and batch friendly; it can read a movie straight out of a disc image by offset.

Each 0x800-byte sector is processed as 1024 little-endian u16 words W[0..1023]:
  1) W[i] ^= W[32+i] ^ K[i]                          for i = 0..31
  2) unless the sector now starts with 00 00 01 B9/BA (a pack header or end code):
     W[i] ^= U[i >> 5] ^ U[(i + 16) & 31]            for i = 0..1023
K = x_0..x_31 and U = x_32..x_63, with x_0 = key1 and x_{n+1} = (key2 * x_n + key3) & 0xFFFF.
key1..3 come from the key string ("hantosikurai" for this game) hashed through the table,
starting from table[256], table[512] and table[768].

Usage:
  python3 -I sfc_decrypt.py <in.sfc> <out.sfd>
  python3 -I sfc_decrypt.py <disc.iso> <out.sfd> --offset BYTES --size BYTES
  python3 -I sfc_decrypt.py ... --key STRING         (default: hantosikurai)
"""
import argparse
import os
import struct

SECTOR = 0x800
DEFAULT_KEY = "hantosikurai"


def prime_table(first=16411, count=1024):
    out, x = [], first
    while len(out) < count:
        if all(x % d for d in range(2, int(x ** 0.5) + 1)):
            out.append(x)
        x += 1
    return out


TABLE = prime_table()


def key_from_string(seed, text):
    """get_keys_from_string() in PS2Tools: one table lookup per character."""
    key = seed
    for b in text.encode("ascii"):
        signed = b - 256 if b >= 128 else b
        key = TABLE[(TABLE[128 + signed] * key) & 0x3FF]
    return key


def key_tables(text):
    k1, k2, k3 = (key_from_string(TABLE[i], text) for i in (256, 512, 768))
    xs, x = [], k1
    for _ in range(64):
        xs.append(x)
        x = (k2 * x + k3) & 0xFFFF
    return xs[:32], xs[32:]


class Decryptor:
    def __init__(self, text=DEFAULT_KEY):
        k, u = key_tables(text)
        self.key64 = int.from_bytes(struct.pack("<32H", *k), "little")
        self.mask = int.from_bytes(struct.pack("<1024H", *[u[i >> 5] ^ u[(i + 16) & 31] for i in range(1024)]), "little")

    def sector(self, s):
        m512 = (1 << 512) - 1
        v = int.from_bytes(s, "little")
        v = (v & ~m512) | ((v & m512) ^ ((v >> 512) & m512) ^ self.key64)
        b = v.to_bytes(SECTOR, "little")
        if b[0:3] == b"\x00\x00\x01" and b[3] in (0xB9, 0xBA):
            return b
        return (v ^ self.mask).to_bytes(SECTOR, "little")

    def file(self, src, dst, offset=0, size=None):
        with open(src, "rb") as f, open(dst, "wb") as o:
            if size is None:
                size = os.path.getsize(src) - offset
            f.seek(offset)
            left = size
            while left > 0:
                blk = f.read(min(left, SECTOR * 4096))
                if not blk:
                    raise IOError("short read")
                left -= len(blk)
                n = len(blk) // SECTOR
                o.write(b"".join(self.sector(blk[i * SECTOR:(i + 1) * SECTOR]) for i in range(n)))
                o.write(blk[n * SECTOR:])  # a trailing partial sector is left as is, like the original


def main():
    ap = argparse.ArgumentParser(description="Decrypt Sakura Wars: So Long, My Love (PS2) .SFC movies to .sfd")
    ap.add_argument("input")
    ap.add_argument("output")
    ap.add_argument("--offset", type=int, default=0, help="byte offset of the movie inside INPUT")
    ap.add_argument("--size", type=int, help="movie size in bytes (default: rest of INPUT)")
    ap.add_argument("--key", default=DEFAULT_KEY, help="key string (default: %(default)s)")
    a = ap.parse_args()
    Decryptor(a.key).file(a.input, a.output, a.offset, a.size)


if __name__ == "__main__":
    main()
