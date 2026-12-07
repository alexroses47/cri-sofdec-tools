"""Decrypt sector-scrambled CRI Sofdec movies (.SFC on PS2) into plain .sfd files.

Python port of the "Sakura 5 PS2 Movie Decrypter" from PS2Tools by punk7890
(https://github.com/punk7890/PS2Tools, src/Main.gd, MIT License, (c) 2024 punk7890).

The scheme is CRI's: the key comes from a plain-text password hashed through CRI's prime table.
Only one game is confirmed so far (see --list-passwords). For another game, you need its password:
  * --find-password EXE tries every text string in the game's executable (on PS2 the SLUS_/SLPM_
    file) against the first sectors of one movie, and prints the strings that decrypt it.
    On Sakura Wars it finds "hantosikurai" among the 3953 strings of SLUS_219.30 in 0.1 s.
  * Every decryption is checked: if the result is not a Sofdec stream, nothing is kept.
If you confirm a password for another game, please add it to PASSWORDS (pull requests welcome).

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
  python3 -I sfc_decrypt.py <in.sfc> <out.sfd> [--password STRING | --game NAME]
  python3 -I sfc_decrypt.py <disc.iso> <out.sfd> --offset BYTES --size BYTES ...
  python3 -I sfc_decrypt.py <in.sfc> --find-password <executable>
  python3 -I sfc_decrypt.py --list-passwords
The default password is Sakura Wars' one. --key is an old name for --password.
"""
import argparse
import os
import re
import struct
import sys

SECTOR = 0x800
# Confirmed passwords: game id -> (title, password). Only add entries checked on real files.
PASSWORDS = {
    "sakura5": ("Sakura Wars: So Long, My Love (PS2, USA, SLUS-21930, disc 2 Japanese voice)",
                "hantosikurai"),
}
DEFAULT_KEY = PASSWORDS["sakura5"][1]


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


def looks_decrypted(data, sectors=4):
    """True when the first sectors start with an MPEG pack header, as every Sofdec sector does."""
    n = min(sectors, len(data) // SECTOR)
    return n > 0 and all(data[i * SECTOR:i * SECTOR + 4] == b"\x00\x00\x01\xba" for i in range(n))


def candidate_strings(blob, shortest=4, longest=32):
    """Printable ASCII runs that could be a password: letters, digits and _ only."""
    seen = set()
    for m in re.finditer(rb"[A-Za-z0-9_]{%d,%d}" % (shortest, longest), blob):
        t = m.group().decode("ascii")
        if t not in seen:
            seen.add(t)
            yield t


def find_passwords(sector0, candidates):
    """Passwords that turn the first scrambled sector into a pack header (00 00 01 BA).

    Only the first two words are checked, so each candidate costs a few table lookups. After step 1
    they are W[0] ^ W[32] ^ K[0] and W[1] ^ W[33] ^ K[1]; if that is not yet a header, step 2 also
    XORs them with U[0] ^ U[16] and U[0] ^ U[17]. Matches are then confirmed on whole sectors."""
    w = struct.unpack_from("<34H", sector0)
    want0, want1 = w[0] ^ w[32], w[1] ^ w[33] ^ 0xBA01
    for t in candidates:
        k, u = key_tables(t)
        if (k[0], k[1]) == (want0, want1) or (k[0] ^ u[0] ^ u[16], k[1] ^ u[0] ^ u[17]) == (want0, want1):
            yield t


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
    ap = argparse.ArgumentParser(description="Decrypt sector-scrambled CRI Sofdec movies (.SFC) to .sfd")
    ap.add_argument("input", nargs="?")
    ap.add_argument("output", nargs="?")
    ap.add_argument("--offset", type=int, default=0, help="byte offset of the movie inside INPUT")
    ap.add_argument("--size", type=int, help="movie size in bytes (default: rest of INPUT)")
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--password", "--key", dest="password", help=f"password string (default: {DEFAULT_KEY})")
    g.add_argument("--game", choices=sorted(PASSWORDS), help="use a confirmed password")
    ap.add_argument("--find-password", metavar="EXECUTABLE",
                    help="try every string of the game's executable on INPUT and print the ones that work")
    ap.add_argument("--list-passwords", action="store_true")
    a = ap.parse_args()

    if a.list_passwords:
        for gid, (title, pw) in sorted(PASSWORDS.items()):
            print(f"{gid}\t{pw}\t{title}")
        return
    if not a.input:
        ap.error("INPUT is required")
    with open(a.input, "rb") as f:
        f.seek(a.offset)
        head = f.read(4 * SECTOR)
    if looks_decrypted(head):
        sys.exit("INPUT is already a plain Sofdec stream: nothing to decrypt")
    if a.find_password:
        cands = list(candidate_strings(open(a.find_password, "rb").read()))
        found = list(find_passwords(head, cands))
        for t in found:
            ok = looks_decrypted(b"".join(Decryptor(t).sector(head[i:i + SECTOR]) for i in range(0, len(head), SECTOR)))
            print(f"{t}\t{'confirmed on 4 sectors' if ok else 'first sector only'}")
        print(f"{len(cands)} strings tried, {len(found)} match", file=sys.stderr)
        sys.exit(0 if found else 1)
    if not a.output:
        ap.error("OUTPUT is required")
    pw = PASSWORDS[a.game][1] if a.game else (a.password or DEFAULT_KEY)
    d = Decryptor(pw)
    if not looks_decrypted(b"".join(d.sector(head[i:i + SECTOR]) for i in range(0, len(head), SECTOR))):
        sys.exit(f"password {pw!r} does not decrypt this file (try --find-password with the game's executable)")
    d.file(a.input, a.output, a.offset, a.size)


if __name__ == "__main__":
    main()
