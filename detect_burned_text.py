"""Find movies where one version has text burned into the picture and the other doesn't.

Typical undub questions: does the source version burn subtitles or captions into its cutscenes?
Which tutorials show the other platform's controller? It compares the two versions frame by frame:
PSNR of the bottom band (where subtitles go) against PSNR of the rest of the frame. When the
pictures are the same scene, both bands score alike; burned-in text makes the bottom band drop
well below the top one.

Both movies are scaled to the TARGET size before comparing, so different resolutions are fine.
They must have the same cut (same picture count): run compare_movies.py first.

Usage: python3 -I detect_burned_text.py TARGET_DIR SOURCE_DIR [name ...] [--band 0.25]
       (no names: every movie present in both folders)
Prints: name, verdict, frames, frames with text only in one version, first and last such frame,
mean PSNR of the top part and of the bottom band. Verdicts:
  same-picture     nothing to report
  text-in-band     burned-in text in one version only (subtitles, captions, a name card)
  picture-differs  the whole picture differs (another edit, another platform's controller...):
                   look at it before using the SOURCE video
"""
import argparse
import json
import os
import re
import subprocess
import tempfile


def size(p):
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-show_entries", "stream=width,height",
                        "-of", "json", p], capture_output=True, text=True, check=True)
    s = json.loads(r.stdout)["streams"][0]
    return s["width"], s["height"]


def psnr_per_frame(a, b, w, h, crop):
    with tempfile.NamedTemporaryFile(suffix=".log", delete=False) as t:
        log = t.name
    f = (f"[0:v]scale={w}:{h},setsar=1,crop={crop}[a];[1:v]scale={w}:{h},setsar=1,crop={crop}[b];"
         f"[a][b]psnr=stats_file={log}")
    subprocess.run(["ffmpeg", "-v", "fatal", "-i", a, "-i", b, "-lavfi", f, "-f", "null", "-"], check=True)
    vals = [float(re.search(r"psnr_avg:(\S+)", x).group(1).replace("inf", "99")) for x in open(log)]
    os.unlink(log)
    return vals


def movies(d):
    return {os.path.splitext(f)[0].lower(): os.path.join(d, f) for f in os.listdir(d)
            if os.path.splitext(f)[1].lower() in (".sfd", ".sfa", ".sfv", ".m1v", ".m2v", ".mpg")}


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("target")
    ap.add_argument("source")
    ap.add_argument("names", nargs="*")
    ap.add_argument("--band", type=float, default=0.25, help="height of the bottom band, as a fraction (default 0.25)")
    ap.add_argument("--drop", type=float, default=8, help="dB the bottom band must fall below the top (default 8)")
    a = ap.parse_args()
    t, s = movies(a.target), movies(a.source)
    names = a.names or sorted(set(t) & set(s))
    print("name\tverdict\tframes\tframes_with_text\tfirst\tlast\tpsnr_top\tpsnr_bottom")
    for n in names:
        w, h = size(t[n])
        bh = int(h * a.band) // 2 * 2
        top = psnr_per_frame(t[n], s[n], w, h, f"{w}:{h - bh - 32}:0:0")
        bottom = psnr_per_frame(t[n], s[n], w, h, f"{w}:{bh}:0:{h - bh}")
        k = min(len(top), len(bottom))
        hits = [i for i in range(k) if bottom[i] < top[i] - a.drop and bottom[i] < 32]
        mt, mb = sum(top[:k]) / k, sum(bottom[:k]) / k
        verdict = "picture-differs" if mt < 30 else "text-in-band" if hits else "same-picture"
        print(f"{n}\t{verdict}\t{k}\t{len(hits)}\t{hits[0] if hits else '-'}\t{hits[-1] if hits else '-'}\t"
              f"{mt:.1f}\t{mb:.1f}", flush=True)


if __name__ == "__main__":
    main()
