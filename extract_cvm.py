"""Copy the CRI ROFS volumes (*.CVM) out of a PS2 DVD image, including dual-layer (DVD9) dumps.

A PS2 DVD9 image holds two ISO9660 file systems: one for layer 0 at the start of the image and a
second one for layer 1, starting where layer 0's volume ends. Mounting the image (or most ISO
tools) only shows layer 0, so a file such as LAYER1.CVM is invisible. This script reads both
volume descriptors, walks both directory trees and copies every *.CVM it finds.

The .CVM files are then opened with cvm_tool (https://github.com/JayFoxRox/cvm_tool):
  cvm_tool split -p <password> LAYER1.CVM layer1.iso
which writes a plain, decrypted ISO that any ISO tool can unpack (e.g. bsdtar -xf layer1.iso).

Usage:
  python3 -I extract_cvm.py disc.iso OUTDIR          copy every *.CVM into OUTDIR
  python3 -I extract_cvm.py disc.iso --list          list the files of both layers (path, offset, size)
"""
import os
import struct
import sys

SECTOR = 2048


def read(f, lba, n=SECTOR):
    f.seek(lba * SECTOR)
    return f.read(n)


def pvd_at(f, base):
    """The primary volume descriptor of a volume starting at sector `base`, or None."""
    d = read(f, base + 16)
    if len(d) == SECTOR and d[0] == 1 and d[1:6] == b"CD001":
        return d
    return None


def walk(f, base, lba, size, path=""):
    """Yield (path, absolute byte offset, size) for every file under a directory extent."""
    data = read(f, base + lba, size)
    i = 0
    while i < len(data):
        ln = data[i]
        if ln == 0:  # records never cross a sector boundary: skip to the next sector
            i = (i // SECTOR + 1) * SECTOR
            continue
        rec = data[i:i + ln]
        ext, sz, flags, nlen = struct.unpack_from("<I", rec, 2)[0], struct.unpack_from("<I", rec, 10)[0], rec[25], rec[32]
        name = rec[33:33 + nlen]
        i += ln
        if name in (b"\x00", b"\x01"):
            continue
        name = name.decode("ascii", "replace").split(";")[0]
        if flags & 2:
            yield from walk(f, base, ext, sz, f"{path}{name}/")
        else:
            yield f"{path}{name}", (base + ext) * SECTOR, sz


def volumes(f):
    """Bases (in sectors) of the ISO9660 volumes in the image: layer 0 and, for DVD9, layer 1."""
    pvd0 = pvd_at(f, 0)
    if pvd0 is None:
        sys.exit("not an ISO9660 image")
    out = [(0, pvd0)]
    # In PS2 DVD9 dumps layer 1's descriptor sits in the first sector after layer 0 (sector = layer 0's
    # volume space size), and its addresses count from 16 sectors earlier, as if it were a volume of
    # its own. (Measured on Sakura Wars: So Long, My Love, disc 2.)
    end0 = struct.unpack_from("<I", pvd0, 80)[0]
    pvd1 = pvd_at(f, end0 - 16)
    if pvd1 is not None:
        out.append((end0 - 16, pvd1))
    return out


def files(f):
    for layer, (base, pvd) in enumerate(volumes(f)):
        root = pvd[156:190]
        lba, size = struct.unpack_from("<I", root, 2)[0], struct.unpack_from("<I", root, 10)[0]
        for path, off, sz in walk(f, base, lba, size):
            yield layer, path, off, sz


def main():
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    iso, out = sys.argv[1], sys.argv[2]
    with open(iso, "rb") as f:
        found = list(files(f))
        if out == "--list":
            for layer, path, off, sz in found:
                print(f"{layer}\t{path}\t{off}\t{sz}")
            return
        os.makedirs(out, exist_ok=True)
        cvms = [x for x in found if x[1].upper().endswith(".CVM")]
        if not cvms:
            sys.exit("no .CVM files found")
        for layer, path, off, sz in cvms:
            dst = os.path.join(out, os.path.basename(path))
            print(f"layer {layer}: {path} ({sz / 2**30:.2f} GiB) -> {dst}")
            f.seek(off)
            with open(dst, "wb") as o:
                left = sz
                while left:
                    blk = f.read(min(left, 64 << 20))
                    if not blk:
                        sys.exit("short read: the image is truncated")
                    o.write(blk)
                    left -= len(blk)


if __name__ == "__main__":
    main()
