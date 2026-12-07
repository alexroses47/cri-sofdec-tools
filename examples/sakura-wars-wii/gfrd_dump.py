"""Inspect the GFRD containers of Sakura Wars: So Long, My Love (files/DISK1/firstread.bin).

This is how the official subtitles were found. firstread.bin is a GFRD container (little-endian on
both PS2 and Wii): entry count at 0x10, offset table at 0x1C, and each entry starts with a 4-byte
tag and its size. Entry GSTR holds 437 text records; each record carries a position, a size, the
text colour (d8d8d8ff) and the box colour (181818b3), and the text starts 20 bytes after the box
colour. On the PS2 Japanese-voice disc the records hold the English subtitles; on Wii the same
records are there with empty text.

Only GSTR may be taken from PS2. Entry MGRT also differs between the two versions, but the Wii engine
needs its own: with the PS2 MGRT, the first in-game dialogue after mv1000 shows no portrait
("(MFCR)/Not Face File" in the game's log) and the game freezes. Use "splice" to move one entry.

Only the parts needed for that are understood: the timing data around the records is not decoded.

Usage:
  python3 -I gfrd_dump.py list FILE            entries: tag, offset, size
  python3 -I gfrd_dump.py diff FILE_A FILE_B   which entries differ
  python3 -I gfrd_dump.py strings FILE         GSTR texts as TSV (offset in GSTR, text)
  python3 -I gfrd_dump.py splice TARGET SOURCE TAG OUT
                                               TARGET with its TAG entry taken from SOURCE
"""
import struct
import sys

BOX = bytes.fromhex("181818b3000000400200000000")


def entries(d):
    if d[:4] != b"GFRD":
        sys.exit("not a GFRD container")
    n = struct.unpack_from("<I", d, 0x10)[0]
    offs = list(struct.unpack_from(f"<{n}I", d, 0x1C))
    ends = offs[1:] + [len(d)]
    return [(d[o:o + 4].decode("ascii", "replace"), o, e - o) for o, e in zip(offs, ends)]


def splice(target, source, tag):
    """Return TARGET with the entry TAG replaced by SOURCE's, offsets and total size updated."""
    te, se = entries(target), entries(source)
    tt, st = [e[0] for e in te], [e[0] for e in se]
    if tt != st or tt.count(tag) != 1:
        raise ValueError(f"both containers need the same entries and exactly one {tag}")
    i = tt.index(tag)
    blocks = [target[o:o + n] for _, o, n in te]
    blocks[i] = source[se[i][1]:se[i][1] + se[i][2]]
    out = bytearray(target[:te[0][1]])
    offs = []
    for b in blocks:
        offs.append(len(out))
        out += b
    struct.pack_into(f"<{len(offs)}I", out, 0x1C, *offs)
    delta = len(out) - len(target)
    struct.pack_into("<I", out, 4, struct.unpack_from("<I", target, 4)[0] + delta)  # size field
    return bytes(out)


def gstr_texts(d):
    tag, o, size = next(e for e in entries(d) if e[0] == "GSTR")
    blob, out, i = d[o:o + size], [], 0
    while (i := blob.find(BOX, i)) >= 0:
        t = blob[i + 20:].split(b"\0", 1)[0]
        out.append((i + 20, t.decode("cp932", "replace")))
        i += len(BOX)
    return out


def main():
    a = sys.argv[1:]
    if len(a) == 2 and a[0] == "list":
        for tag, o, size in entries(open(a[1], "rb").read()):
            print(f"{tag}\t0x{o:x}\t{size}")
    elif len(a) == 3 and a[0] == "diff":
        da, db = open(a[1], "rb").read(), open(a[2], "rb").read()
        for (ta, oa, sa), (tb, ob, sb) in zip(entries(da), entries(db)):
            same = da[oa:oa + sa] == db[ob:ob + sb]
            print(f"{ta}\t{'identical' if same else 'differs'}\t{sa}\t{sb}\t{sb - sa:+d}")
    elif len(a) == 2 and a[0] == "strings":
        texts = gstr_texts(open(a[1], "rb").read())
        for off, t in texts:
            print(f"0x{off:05x}\t{t!r}")
        print(f"{len(texts)} records, {sum(1 for _, t in texts if t)} with text", file=sys.stderr)
    elif len(a) == 5 and a[0] == "splice":
        out = splice(open(a[1], "rb").read(), open(a[2], "rb").read(), a[3])
        open(a[4], "wb").write(out)
        print(f"{a[4]}: {len(out)} bytes")
    else:
        sys.exit(__doc__)


if __name__ == "__main__":
    main()
