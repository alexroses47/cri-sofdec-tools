"""Make the Wii Sakura Wars: So Long, My Love (SAKENS) draw the subtitles of its cutscenes.

Putting the PS2 subtitles into firstread.bin is not enough: the Wii game reads them but never
shows them. Its movie subtitle object (vtable at 0x803ec7c0) is all there. It registers each
movie, follows the frame counter through the GSTR table (fields movieId, Frame, Text) and builds the
text. Only its draw method is missing: vtable slot 7 points to 0x800bd298, a bare `blr`. In the PS2
executable (SLUS_219.30) the same slot points to a routine (0x219630) that, while a subtitle is up
(flag 0x2000), draws the text object at +0x108 on the top layer with priority 0xffff.

This script writes that routine back, built only from the Wii's own functions. The sequence is the
one the Wii already uses at 0x8006afc8 to draw an overlay on the top layer:

  layer = 0x8000fd20()                     top layer               (PS2 0x1b1730)
  0x800aed0c(&ctx, layer, 0xffff, 1, 1)    begin draw context      (PS2 0x207d10)
  0x80362980(*(r13 - 0x6220)); 0x8039e28c()  Wii graphics setup done before every text draw
  0x800ba014(this->text)                   draw the text object    (PS2 0x20e740)
  0x800aede4(&ctx, -1)                     end draw context        (PS2 0x207e10)

The 29 instructions go into zero padding of the .init section, the empty MetroTRK vector slots
0x1800-0x1b00, which are never executed. Then the vtable slot is pointed at them. 120 bytes
change and the DOL keeps its size. Tested on a real Wii: the cutscenes show the subtitles.

The PS2 and Wii functions were paired by their call counts and call order, and by the code around
each call. The disassembly was done with capstone.

Usage: python3 -I patch_dol.py IN_main.dol OUT_main.dol
"""
import hashlib
import struct
import sys

SHA_ORIGINAL = "bcac2ab28662d7cb7460a520d5e90cf8e5d4aa60"  # SAKENS sys/main.dol
SHA_PATCHED = "7001edcd64b966e07b62fa9cc81bcba21421bc7a"
CAVE = 0x80005B00
VTABLE_SLOT = 0x803EC7DC  # vtable 0x803ec7c0, slot 7 (draw)
EMPTY_DRAW = 0x800BD298
BLR = 0x4E800020


def li(rd, v): return (14 << 26) | (rd << 21) | (v & 0xFFFF)
def addi(rd, ra, v): return (14 << 26) | (rd << 21) | (ra << 16) | (v & 0xFFFF)
def lis(rd, v): return (15 << 26) | (rd << 21) | (v & 0xFFFF)
def lwz(rd, off, ra): return (32 << 26) | (rd << 21) | (ra << 16) | (off & 0xFFFF)
def stw(rs, off, ra): return (36 << 26) | (rs << 21) | (ra << 16) | (off & 0xFFFF)
def stwu(rs, off, ra): return (37 << 26) | (rs << 21) | (ra << 16) | (off & 0xFFFF)
def mr(ra, rs): return (31 << 26) | (rs << 21) | (ra << 16) | (rs << 11) | (444 << 1)
def mflr(rd): return 0x7C0802A6 | (rd << 21)
def mtlr(rs): return 0x7C0803A6 | (rs << 21)
def rlwinm_(ra, rs, sh, mb, me): return (21 << 26) | (rs << 21) | (ra << 16) | (sh << 11) | (mb << 6) | (me << 1) | 1


def draw_routine(base):
    code = []

    def bl(target):
        code.append(0x48000001 | ((target - (base + 4 * len(code))) & 0x3FFFFFC))

    code += [stwu(1, -0x30, 1), mflr(0), stw(0, 0x34, 1), stw(31, 0x2C, 1), mr(31, 3),
             lwz(0, 4, 31), rlwinm_(0, 0, 0, 18, 18)]  # flags & 0x2000: a subtitle is up
    beq = len(code)
    code.append(0)
    bl(0x8000FD20)
    code += [mr(4, 3), addi(3, 1, 8), lis(5, 1), addi(5, 5, -1), li(6, 1), li(7, 1)]
    bl(0x800AED0C)
    code.append(lwz(3, -0x6220, 13))
    bl(0x80362980)
    bl(0x8039E28C)
    code.append(lwz(3, 0x108, 31))
    bl(0x800BA014)
    code += [addi(3, 1, 8), li(4, -1)]
    bl(0x800AEDE4)
    end = len(code)
    code += [lwz(0, 0x34, 1), lwz(31, 0x2C, 1), mtlr(0), addi(1, 1, 0x30), BLR]
    code[beq] = 0x41820000 | ((end - beq) * 4)  # beq end
    return code


def file_offset(d, va):
    offs = struct.unpack_from(">18I", d, 0)
    addrs = struct.unpack_from(">18I", d, 0x48)
    sizes = struct.unpack_from(">18I", d, 0x90)
    for o, a, s in zip(offs, addrs, sizes):
        if s and a <= va < a + s:
            return o + va - a
    raise ValueError(f"0x{va:08x} is not in the DOL")


def patch(data):
    """Return the patched DOL. Refuses anything but the original SAKENS main.dol."""
    if hashlib.sha1(data).hexdigest() != SHA_ORIGINAL:
        raise ValueError("not the original SAKENS main.dol (already patched, or another version)")
    d = bytearray(data)
    code = draw_routine(CAVE)
    cave, slot = file_offset(d, CAVE), file_offset(d, VTABLE_SLOT)
    if d[cave:cave + 4 * len(code)] != bytes(4 * len(code)):
        raise ValueError("the padding at 0x80005b00 is not empty")
    if struct.unpack_from(">I", d, slot)[0] != EMPTY_DRAW:
        raise ValueError("vtable slot 7 does not hold the empty draw method")
    if struct.unpack_from(">I", d, file_offset(d, EMPTY_DRAW))[0] != BLR:
        raise ValueError("0x800bd298 is not a bare blr")
    struct.pack_into(f">{len(code)}I", d, cave, *code)
    struct.pack_into(">I", d, slot, CAVE)
    assert hashlib.sha1(d).hexdigest() == SHA_PATCHED
    return bytes(d)


def main():
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    data = open(sys.argv[1], "rb").read()
    if hashlib.sha1(data).hexdigest() == SHA_PATCHED:
        sys.exit("already patched")
    try:
        out = patch(data)
    except ValueError as e:
        sys.exit(str(e))
    open(sys.argv[2], "wb").write(out)
    print(f"patched: draw routine at 0x{CAVE:08x}, vtable slot 0x{VTABLE_SLOT:08x}; sha1 {SHA_PATCHED}")


if __name__ == "__main__":
    main()
