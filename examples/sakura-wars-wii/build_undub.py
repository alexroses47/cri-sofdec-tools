"""Apply the Japanese-voice undub to an extracted Wii Sakura Wars: So Long, My Love (SAKENS).

A worked example of the tools in this repository put together for one game; see README.md here.

Inputs
  --wii   the data partition of the Wii game extracted with wit (the folder that has files/ and sys/).
          It is modified in place; every file replaced is first moved to WORK/wii-original/, so the
          script can be run again and the Wii files are never lost.
  --ps2   a folder with the files of the PS2 Japanese-voice disc 2 (both LAYER0 and LAYER1 unpacked,
          see README). Searched recursively; names are matched case-insensitively.
  --work  scratch folder (decrypted PS2 movies, Wii originals, manifest).

What it changes (all under files/DISK1/)
  VOICE/vl0.afs, vl1.afs   <- PS2 VL0.AFS, VL1.AFS (same entry count is checked)
  MOVIE/mvXXXX.sfd         per movie, the most faithful option:
      ps2    the decrypted PS2 movie as is (same MPEG-1 encode and picture count as the Wii one)
      audio  Wii video + PS2 Japanese audio (swap_audio.py) when the PS2 video is MPEG-2, has a
             different picture count, or is a tutorial (mv26xx: the PS2 video shows a PS2 pad)
      wii    left alone: mv3380 (not on the PS2 disc) and mv3320 (on the PS2 disc MV3320.SFC is a
             copy of MV3220, so there is no Japanese audio for it)
  firstread.bin            <- the Wii file with its GSTR entry taken from PS2 FIRSTREAD.BIN: GSTR
                              holds the official English subtitles for the Japanese-voiced scenes;
                              the Wii file has the same 437 slots with empty text. The rest stays
                              Wii (the PS2 MGRT entry freezes the game at the first dialogue).
  sys/main.dol             <- patch_dol.py: the Wii game reads those subtitles but its draw method
                              is empty; the patch writes it back. Both are skipped with
                              --no-subtitles.

Usage: python3 -I build_undub.py --wii DIR --ps2 DIR --work DIR [--no-subtitles]
"""
import argparse
import hashlib
import os
import shutil
import struct
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(os.path.dirname(HERE)))  # the repository root
sys.path.insert(0, HERE)
import sfc_decrypt  # noqa: E402
import sfd_mux  # noqa: E402
import swap_audio  # noqa: E402
import gfrd_dump  # noqa: E402  (this folder)
import patch_dol  # noqa: E402  (this folder)

KEEP_WII = {
    "mv3380": "not on the PS2 disc",
    "mv3320": "PS2 MV3320.SFC is a copy of MV3220",
}
# Known SHA-1 of firstread.bin: the subtitle port is only applied between these two versions.
FIRSTREAD_WII = "71651dcdaf7ae3739d9d42ddb8f2d6c369cb919f"
FIRSTREAD_PS2 = "cf12c7cf7faeffbe64dc992350276d5204145359"
# Wii file with only GSTR from PS2. Copying the whole PS2 file also brings its MGRT entry, which makes
# the game freeze at the first dialogue (no portrait); see gfrd_dump.py.
FIRSTREAD_MIXED = "c4075b7ee44a970ab644057c650b82382444ba59"


def sha1(p):
    h = hashlib.sha1()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 24), b""):
            h.update(b)
    return h.hexdigest()


def afs_entries(p):
    with open(p, "rb") as f:
        h = f.read(8)
    if h[:4] != b"AFS\x00":
        raise ValueError(f"{p} is not an AFS archive")
    return struct.unpack("<I", h[4:8])[0]


def index_ps2(root):
    """UPPER-CASE basename -> [paths]. The same name often appears on both layers."""
    found = {}
    for d, _, fs in os.walk(root):
        for f in fs:
            found.setdefault(f.upper(), []).append(os.path.join(d, f))
    return found


def need(idx, name):
    """The file called `name`, or None. Copies on both layers must be identical."""
    ps = idx.get(name)
    if not ps:
        return None
    if len(ps) > 1 and len({sha1(p) for p in ps}) > 1:
        sys.exit(f"{name} exists twice under --ps2 with different contents")
    return ps[0]


class Tree:
    """Replace files in the Wii tree, moving each original to WORK/wii-original/ the first time."""

    def __init__(self, wii, work):
        self.wii, self.orig = wii, os.path.join(work, "wii-original")

    def original(self, rel):
        o = os.path.join(self.orig, rel)
        return o if os.path.exists(o) else os.path.join(self.wii, rel)

    def backup(self, rel):
        """Move the Wii file to the backup folder (once) and return the backup's path."""
        dst, o = os.path.join(self.wii, rel), os.path.join(self.orig, rel)
        if not os.path.exists(o):
            os.makedirs(os.path.dirname(o), exist_ok=True)
            shutil.move(dst, o)
        return o

    def put(self, rel, write):
        """write(tmp_path) produces the new file; then it replaces files/<rel>."""
        dst = os.path.join(self.wii, rel)
        self.backup(rel)
        tmp = dst + ".new"
        write(tmp)
        os.replace(tmp, dst)
        return sha1(dst)


def movie_facts(p):
    pl = sfd_mux.parse(open(p, "rb").read())
    return sfd_mux.count_pictures(pl["video"]), b"\x00\x00\x01\xb5" in pl["video"]  # B5 = MPEG-2 extension


def decide(name, wii_p, ps2_p):
    if name in KEEP_WII:
        return "wii", KEEP_WII[name]
    if ps2_p is None:
        return "wii", "not on the PS2 disc"
    (fw, _), (fp, mpeg2) = movie_facts(wii_p), movie_facts(ps2_p)
    if name.startswith("mv26"):
        return "audio", "tutorial: Wii video"
    if mpeg2:
        return "audio", "PS2 video is MPEG-2"
    if fw != fp:
        return "audio", f"{fw} vs {fp} pictures"
    return "ps2", "decrypted PS2 movie"


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--wii", required=True)
    ap.add_argument("--ps2", required=True)
    ap.add_argument("--work", required=True)
    ap.add_argument("--no-subtitles", action="store_true")
    a = ap.parse_args()
    disk = os.path.join("files", "DISK1")
    if not os.path.isdir(os.path.join(a.wii, disk, "MOVIE")):
        sys.exit(f"{a.wii} does not look like the extracted Wii game (no {disk}/MOVIE)")
    ps2 = index_ps2(a.ps2)
    for n in ("VL0.AFS", "VL1.AFS", "FIRSTREAD.BIN"):
        if need(ps2, n) is None:
            sys.exit(f"{n} not found under {a.ps2}: unpack both LAYER0 and LAYER1")
    tree, rows = Tree(a.wii, a.work), []
    dec = sfc_decrypt.Decryptor()

    for wii_n, ps2_n in (("vl0.afs", "VL0.AFS"), ("vl1.afs", "VL1.AFS")):
        rel = os.path.join(disk, "VOICE", wii_n)
        n = afs_entries(tree.original(rel))
        if afs_entries(need(ps2, ps2_n)) != n:
            sys.exit(f"{ps2_n} has a different number of entries than the Wii {wii_n}")
        h = tree.put(rel, lambda t, s=need(ps2, ps2_n): shutil.copyfile(s, t))
        rows.append((rel, "ps2", f"{n} entries", h))
        print(f"{wii_n} <- PS2 {ps2_n} ({n} entries)", flush=True)

    movies = os.path.join(a.work, "ps2-movies")
    os.makedirs(movies, exist_ok=True)
    # movies in the Wii folder, plus any already moved to the backup by an interrupted run
    names = set()
    for d in (os.path.join(a.wii, disk, "MOVIE"), os.path.join(tree.orig, disk, "MOVIE")):
        if os.path.isdir(d):
            names |= {f[:-4].lower() for f in os.listdir(d) if f.lower().endswith(".sfd")}
    names = sorted(names)
    for name in names:
        rel = os.path.join(disk, "MOVIE", name + ".sfd")
        wii_p = tree.original(rel)
        sfc = need(ps2, name.upper() + ".SFC")
        ps2_p = None
        if sfc:
            ps2_p = os.path.join(movies, name + ".sfd")
            if not os.path.exists(ps2_p) or os.path.getsize(ps2_p) != os.path.getsize(sfc):
                dec.file(sfc, ps2_p)
        how, note = decide(name, wii_p, ps2_p)
        if how == "ps2":
            h = tree.put(rel, lambda t: shutil.copyfile(ps2_p, t))
        elif how == "audio":
            wii_p = tree.backup(rel)  # read the Wii movie from its backup: its place gets the new file
            res = {}
            h = tree.put(rel, lambda t: res.update(m=swap_audio.swap(wii_p, ps2_p, t)))
            note += "; " + res["m"].split("\t")[0]
        else:
            h = sha1(wii_p)
        rows.append((rel, how, note, h))
        print(f"{name}: {how} ({note})", flush=True)

    rel = os.path.join(disk, "firstread.bin")
    if a.no_subtitles:
        print("firstread.bin: left as is (--no-subtitles)")
    else:
        hw, hp = sha1(tree.original(rel)), sha1(need(ps2, "FIRSTREAD.BIN"))
        if hw != FIRSTREAD_WII or hp != FIRSTREAD_PS2:
            sys.exit("firstread.bin: unexpected version (Wii or PS2 file is not the known one); "
                     "nothing changed there. Use --no-subtitles to skip it.")
        mixed = gfrd_dump.splice(open(tree.original(rel), "rb").read(),
                                 open(need(ps2, "FIRSTREAD.BIN"), "rb").read(), "GSTR")
        if hashlib.sha1(mixed).hexdigest() != FIRSTREAD_MIXED:
            sys.exit("firstread.bin: the spliced file is not the tested one; nothing changed there")
        h = tree.put(rel, lambda t: open(t, "wb").write(mixed))
        rows.append((rel, "mixed", "Wii file + PS2 GSTR (official subtitles)", h))
        print("firstread.bin <- Wii file with the PS2 GSTR entry (subtitles)")

        rel = os.path.join("sys", "main.dol")
        data = open(tree.original(rel), "rb").read()
        try:
            new = patch_dol.patch(data)
        except ValueError as e:
            sys.exit(f"main.dol: {e}; nothing changed there. Use --no-subtitles to skip it.")
        h = tree.put(rel, lambda t: open(t, "wb").write(new))
        rows.append((rel, "patch", "draws the cutscene subtitles (patch_dol.py)", h))
        print("main.dol <- patched to draw the cutscene subtitles")

    man = os.path.join(a.work, "manifest.tsv")
    with open(man, "w") as f:
        f.write("file\tsource\tnote\tsha1\n")
        f.writelines("\t".join(r) + "\n" for r in rows)
    count = {k: sum(r[1] == k for r in rows if "MOVIE" in r[0]) for k in ("ps2", "audio", "wii")}
    print(f"done: movies {count}; manifest {man}")


if __name__ == "__main__":
    main()
