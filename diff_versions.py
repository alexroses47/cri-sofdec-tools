"""List what differs between two extracted versions of a game (e.g. Wii vs PS2, English vs Japanese).

The first question of any undub or port is "what actually changes between these versions?".
Folder layouts often differ between platforms (PS2 files at the root, Wii files under
files/DISK1/...), so files are paired by relative path when possible and otherwise by name
(case-insensitive, when the name is unique on side A; identical copies on side B, such as a
file present on both layers of a PS2 DVD9, count as one).

For each pair: identical, same size but different content, or different size (with the change in
bytes). Files only on one side are listed too. Contents are hashed only when sizes match.

Usage: python3 -I diff_versions.py DIR_A DIR_B [--all] > diff.tsv
       (--all also lists identical files)
Columns: status, path in A, path in B, size A, size B, size B - size A
"""
import argparse
import hashlib
import os


def tree(root):
    out = {}
    for d, _, fs in os.walk(root):
        for f in fs:
            p = os.path.join(d, f)
            out[os.path.relpath(p, root).replace(os.sep, "/").lower()] = p
    return out


def sha1(p):
    h = hashlib.sha1()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 24), b""):
            h.update(b)
    return h.digest()


def same_files(paths):
    if len(paths) == 1:
        return True
    if len({os.path.getsize(p) for p in paths}) != 1:
        return False
    return len({sha1(p) for p in paths}) == 1


def pair(a, b):
    pairs, used = [], set()
    by_name_b = {}
    for k in b:
        by_name_b.setdefault(os.path.basename(k), []).append(k)
    by_name_a = {}
    for k in a:
        by_name_a.setdefault(os.path.basename(k), []).append(k)
    for k in sorted(a):
        if k in b:
            pairs.append((k, k))
            used.add(k)
    paired_a = {x for x, _ in pairs}
    for k in sorted(a):
        if k in paired_a:
            continue
        n = os.path.basename(k)
        cands = [x for x in by_name_b.get(n, []) if x not in used]
        # the same file can appear more than once (e.g. on both layers of a PS2 DVD9): identical
        # copies count as one
        if cands and len(by_name_a[n]) == 1 and same_files([b[x] for x in cands]):
            pairs.append((k, cands[0]))
            used.update(cands)
    paired_a = {x for x, _ in pairs}
    only_a = sorted(k for k in a if k not in paired_a)
    only_b = sorted(k for k in b if k not in used)
    return pairs, only_a, only_b


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("a")
    ap.add_argument("b")
    ap.add_argument("--all", action="store_true")
    o = ap.parse_args()
    a, b = tree(o.a), tree(o.b)
    pairs, only_a, only_b = pair(a, b)
    print("status\tpath_a\tpath_b\tsize_a\tsize_b\tdelta")
    count = {}
    for ka, kb in pairs:
        sa, sb = os.path.getsize(a[ka]), os.path.getsize(b[kb])
        if sa != sb:
            st = "size-differs"
        else:
            st = "identical" if sha1(a[ka]) == sha1(b[kb]) else "content-differs"
        count[st] = count.get(st, 0) + 1
        if st != "identical" or o.all:
            print(f"{st}\t{ka}\t{kb}\t{sa}\t{sb}\t{sb - sa:+d}", flush=True)
    for k in only_a:
        print(f"only-in-a\t{k}\t-\t{os.path.getsize(a[k])}\t-\t-")
    for k in only_b:
        print(f"only-in-b\t-\t{k}\t-\t{os.path.getsize(b[k])}\t-")
    count["only-in-a"], count["only-in-b"] = len(only_a), len(only_b)
    import sys
    print("summary: " + ", ".join(f"{k} {v}" for k, v in sorted(count.items())), file=sys.stderr)


if __name__ == "__main__":
    main()
