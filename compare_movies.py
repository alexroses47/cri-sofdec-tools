"""Compare the Sofdec movies of two versions of a game and say, per movie, how to undub it.

TARGET is the version you are modifying (e.g. the English Wii release); SOURCE is the one that has
the voices you want (e.g. the Japanese PS2 disc, decrypted). Movies are paired by file name
(case-insensitive, any extension: .sfd, .sfa, .sfc...). Pure Python, no ffmpeg needed.

Per pair it prints a TSV row with the picture count, video codec and size, ADX format and length,
whether video and audio are already identical, and a suggestion:
  drop-in     same MPEG version, size and picture count: the SOURCE file can replace the TARGET
              one as is (check that SOURCE contains nothing that must not be there, such as
              another platform's button prompts)
  swap-audio  the videos differ (MPEG-2 vs MPEG-1, other cut, other size): keep the TARGET video and
              put the SOURCE audio in it with swap_audio.py
  same        already identical, nothing to do
  no-source   the movie only exists in TARGET
  no-audio    one of them has no audio stream
  duplicate   the SOURCE video is identical to another SOURCE movie and does not match its own
              TARGET picture count (e.g. a placeholder copy): its audio belongs to the other scene

The suggestion only looks at the streams (codec, size, picture count, hashes), never at the
pictures. A drop-in can therefore show something the TARGET must not: on Sakura Wars, 13 of the 23
tutorials (mv26xx) had the same encode and picture count on both consoles but the PS2 picture shows a
PS2 pad, so the final undub kept the Wii video and swapped the audio. That was the only kind of
disagreement (133 of 146 matched). Run detect_burned_text.py on every drop-in before trusting it.

Usage: python3 -I compare_movies.py TARGET_DIR SOURCE_DIR > comparison.tsv
"""
import hashlib
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import sfd_mux  # noqa: E402
import swap_audio  # noqa: E402


def facts(p):
    pl = sfd_mux.parse(open(p, "rb").read())
    v = pl["video"]
    m = re.search(b"\x00\x00\x01\xb3", v)
    w = h = 0
    if m:
        x = v[m.start() + 4:m.start() + 7]
        w, h = (x[0] << 4) | (x[1] >> 4), ((x[1] & 15) << 8) | x[2]
    out = {"pictures": sfd_mux.count_pictures(v), "codec": "mpeg2" if b"\x00\x00\x01\xb5" in v else "mpeg1",
           "size": f"{w}x{h}", "video_sha1": hashlib.sha1(v).hexdigest(), "audio": "-", "audio_sha1": "-"}
    if pl["adx"]:
        a = swap_audio.adx_info(pl["adx"])
        out["audio"] = f"{a['rate']}Hz {a['channels']}ch {a['samples'] / a['rate']:.2f}s"
        out["audio_sha1"] = hashlib.sha1(pl["adx"]).hexdigest()
    return out


def suggest(t, s):
    if t["video_sha1"] == s["video_sha1"] and t["audio_sha1"] == s["audio_sha1"]:
        return "same"
    if "-" in (t["audio"], s["audio"]):
        return "no-audio"
    if (t["codec"], t["size"], t["pictures"]) == (s["codec"], s["size"], s["pictures"]):
        return "drop-in"
    return "swap-audio"


def movies(d):
    return {os.path.splitext(f)[0].lower(): os.path.join(d, f) for f in os.listdir(d)
            if os.path.splitext(f)[1].lower() in (".sfd", ".sfa", ".sfc", ".sfv")}


def main():
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    tgt, src = movies(sys.argv[1]), movies(sys.argv[2])
    sf = {k: facts(p) for k, p in src.items()}
    owners = {}
    for k in sorted(sf):
        owners.setdefault(sf[k]["video_sha1"], []).append(k)
    cols = ["name", "suggestion", "pictures_target", "pictures_source", "video_target", "video_source",
            "audio_target", "audio_source", "same_video", "same_audio"]
    print("\t".join(cols))
    for name in sorted(tgt):
        t = facts(tgt[name])
        vt = f"{t['codec']} {t['size']}"
        if name not in src:
            print("\t".join([name, "no-source", str(t["pictures"]), "-", vt, "-", t["audio"], "-", "-", "-"]))
            continue
        s = sf[name]
        twins = [k for k in owners[s["video_sha1"]] if k != name]
        # the copy that matches its own TARGET picture count is taken as the genuine one
        sug = f"duplicate of {twins[0]}" if twins and t["pictures"] != s["pictures"] else suggest(t, s)
        print("\t".join([name, sug, str(t["pictures"]), str(s["pictures"]), vt, f"{s['codec']} {s['size']}",
                         t["audio"], s["audio"], "yes" if t["video_sha1"] == s["video_sha1"] else "no",
                         "yes" if t["audio_sha1"] == s["audio_sha1"] else "no"]), flush=True)


if __name__ == "__main__":
    main()
