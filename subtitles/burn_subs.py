"""Burn subtitles into a Sofdec cutscene, keeping its audio untouched and its timing exact.

For undubbed cutscenes that have no subtitle data in the game. Steps:
  1. Audio of both versions to 16 kHz mono WAV: the dub (e.g. English, --dub) for the text and
     the undubbed movie (e.g. Japanese, --movie) for the timing.
  2. whisper.cpp transcribes both with word timestamps (-dtw).
  3. align.py puts each dub sentence on the original voice -> final.srt. Review it, fix it if
     needed, and run again with --srt to skip steps 1-3.
  4. Pillow draws each subtitle (white with a black outline) as a transparent PNG.
  5. ffmpeg overlays them and re-encodes the video to MPEG-1 with the movie's size, frame rate,
     picture count and GOP structure, at the best quantizer within the bitrate cap.
  6. sfd_mux.py muxes it with the movie's original ADX audio and CRI headers.
Checks: the result decodes cleanly, the ADX audio is bit-identical, and every frame matches the
original outside the subtitle band (min PSNR >= 30 dB; a one-frame shift would give ~20 dB).

Needs: ffmpeg, whisper.cpp (whisper-cli), Pillow, a ggml Whisper model (setup.sh installs them).

Usage:
  burn_subs.py --dub DUB.sfd --movie UNDUBBED.sfd --out OUT.sfd --work DIR
               [--srt REVIEWED.srt] [--model ggml-large-v3.bin] [--font FILE.ttf]
               [--dub-lang en] [--voice-lang ja] [--maxrate 8600k]
"""
import argparse
import json
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
sys.path.insert(0, os.path.dirname(HERE))
import align  # noqa: E402
import sfd_mux  # noqa: E402

FONTS = ["/System/Library/Fonts/Supplemental/Arial Bold.ttf",
         "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
         "C:/Windows/Fonts/arialbd.ttf"]
CANVAS = (640, 448)   # display size; 320-wide videos get the same layout squeezed horizontally
FONT_SIZE = 26        # ~6 % of the height: readable on a big TV
BOTTOM = 46           # text baseline at ~90 % of the height (TV safe area)
OUTLINE = 3
EXTRA_SPACE = 5       # px added between words (the outline eats into the gap)
VBV = 1835008         # bits (224 KiB), the MPEG-1 maximum


def run(cmd, **kw):
    return subprocess.run(cmd, check=True, **kw)


def video_info(p):
    r = run(["ffprobe", "-v", "error", "-select_streams", "v:0", "-count_packets", "-show_entries",
             "stream=width,height,avg_frame_rate,nb_read_packets", "-of", "json", p], capture_output=True, text=True)
    s = json.loads(r.stdout)["streams"][0]
    num, den = map(int, s["avg_frame_rate"].split("/"))
    return s["width"], s["height"], num, den, int(s["nb_read_packets"])


def gop(p):
    """GOP length and longest run of B pictures of the original, to copy its structure."""
    pics = sfd_mux.pictures(sfd_mux.parse(open(p, "rb").read())["video"])
    kinds = "".join(t for _, t, _ in pics)
    ies = [i for i, t in enumerate(kinds) if t == "I"]
    g = max(1, round(sum(b - a for a, b in zip(ies, ies[1:])) / (len(ies) - 1))) if len(ies) > 1 else 15
    bs = max((len(y) for x in kinds.split("P") for y in x.split("I")), default=0)
    return g, bs


def whisper(wav, lang, base, model):
    """-mc 0: no context between segments (stops repetition loops).
    -dtw large.v3 with -nfa (DTW does not work with flash attention): reliable word timings.
    No VAD: with VAD, word timings come out on the trimmed timeline."""
    run(["whisper-cli", "-m", model, "-l", lang, "-mc", "0", "-nfa", "-dtw", "large.v3",
         "-ojf", "-osrt", "-of", base, "-f", wav], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return base + ".json"


def draw(subs, folder, width, font_file):
    from PIL import Image, ImageDraw, ImageFont
    font = ImageFont.truetype(font_file, FONT_SIZE)
    os.makedirs(folder, exist_ok=True)
    empty = os.path.join(folder, "empty.png")
    Image.new("RGBA", (width, CANVAS[1]), (0, 0, 0, 0)).save(empty)
    paths = []
    for i, (_, _, text) in enumerate(subs):
        im = Image.new("RGBA", CANVAS, (0, 0, 0, 0))
        d = ImageDraw.Draw(im)
        rows = text.split("\n")
        step = FONT_SIZE + 8
        y = CANVAS[1] - BOTTOM - step * len(rows)
        space = d.textlength(" ", font=font) + EXTRA_SPACE
        for r in rows:
            words = r.split(" ")
            widths = [d.textlength(w, font=font) for w in words]
            x = (CANVAS[0] - (sum(widths) + space * (len(words) - 1))) / 2
            for w, wd in zip(words, widths):
                d.text((x, y), w, font=font, fill=(255, 255, 255, 255), stroke_width=OUTLINE, stroke_fill=(0, 0, 0, 255))
                x += wd + space
            y += step
        if width != CANVAS[0]:
            im = im.resize((width, CANVAS[1]), Image.LANCZOS)
        p = os.path.join(folder, f"sub{i:04d}.png")
        im.save(p)
        paths.append(p)
    return empty, paths


def concat_list(subs, empty, paths, duration, p):
    """Image track: empty PNG in the gaps, each subtitle's PNG while it lasts."""
    t, lines = 0.0, ["ffconcat version 1.0"]
    for (a, b, _), r in zip(subs, paths):
        if a > t:
            lines += [f"file '{empty}'", f"duration {a - t:.4f}"]
        lines += [f"file '{r}'", f"duration {b - a:.4f}"]
        t = b
    lines += [f"file '{empty}'", f"duration {max(0.1, duration - t + 1):.4f}", f"file '{empty}'"]
    open(p, "w").write("\n".join(lines) + "\n")


def min_psnr_outside_subs(orig, new, w, h, rate, work):
    """Frame-by-frame PSNR above the subtitle band (through Y4M, constant rate)."""
    ys = []
    for p, n in ((orig, "a.y4m"), (new, "b.y4m")):
        y = os.path.join(work, n)
        run(["ffmpeg", "-v", "error", "-y", "-i", p, "-map", "0:v:0", "-fps_mode", "passthrough",
             "-vf", f"setpts=N/({rate})/TB,crop={w}:{h - 120}:0:0", "-f", "yuv4mpegpipe", y])
        ys.append(y)
    log = os.path.join(work, "psnr.log")
    run(["ffmpeg", "-v", "error", "-i", ys[0], "-i", ys[1], "-lavfi", f"[0:v][1:v]psnr=stats_file={log}", "-f", "null", "-"])
    for y in ys:
        os.remove(y)
    return min(float(re.search(r"psnr_avg:(\S+)", x).group(1).replace("inf", "99")) for x in open(log))


def main():
    ap = argparse.ArgumentParser(description="Burn aligned subtitles into a Sofdec cutscene")
    ap.add_argument("--dub", help=".sfd with the dubbed audio (text source); not needed with --srt")
    ap.add_argument("--movie", required=True, help="undubbed .sfd (video + original voices) to subtitle")
    ap.add_argument("--out", required=True)
    ap.add_argument("--work", required=True)
    ap.add_argument("--srt", help="use this reviewed .srt instead of transcribing")
    ap.add_argument("--model", default=os.path.join(HERE, "models", "ggml-large-v3.bin"))
    ap.add_argument("--font", default=next((f for f in FONTS if os.path.exists(f)), None))
    ap.add_argument("--dub-lang", default="en")
    ap.add_argument("--voice-lang", default="ja")
    ap.add_argument("--maxrate", default="8600k", help="bitrate cap (default: the highest seen in the Wii game's movies)")
    a = ap.parse_args()
    if not a.font:
        ap.error("no default font found: pass --font")
    if not a.srt and not a.dub:
        ap.error("--dub is needed unless --srt is given")
    os.makedirs(a.work, exist_ok=True)
    w, h, num, den, nimg = video_info(a.movie)
    dur = nimg * den / num

    if a.srt:
        final = a.srt
    else:
        dub_wav, voice_wav = os.path.join(a.work, "dub.wav"), os.path.join(a.work, "voice.wav")
        for src, wav in ((a.dub, dub_wav), (a.movie, voice_wav)):
            run(["ffmpeg", "-v", "error", "-y", "-i", src, "-map", "0:a:0", "-ac", "1", "-ar", "16000", wav])
        dj = whisper(dub_wav, a.dub_lang, os.path.join(a.work, "dub"), a.model)
        vj = whisper(voice_wav, a.voice_lang, os.path.join(a.work, "voice"), a.model)
        final = os.path.join(a.work, "final.srt")
        align.write_srt(align.align(align.dub_sentences(dj), align.voice_spans(vj), dur), final)
    subs = align.read_srt(final)
    if not subs:
        sys.exit(f"{final}: no subtitles; the movie is left alone")

    empty, paths = draw(subs, os.path.join(a.work, "png"), w, a.font)
    lst = os.path.join(a.work, "subs.ffconcat")
    concat_list(subs, empty, paths, dur, lst)
    g, bs = gop(a.movie)
    m1v = os.path.join(a.work, "video.m1v")
    # Sofdec timestamps are irregular: if ffmpeg follows them it duplicates and drops frames
    # (measured: one frame off for ~170 frames). Renumber in order and keep every frame.
    rate = f"{num}/{den}"
    run(["ffmpeg", "-v", "error", "-y", "-i", a.movie, "-f", "concat", "-safe", "0", "-i", lst,
         "-filter_complex",
         f"[0:v]setpts=N/({rate})/TB[b];[1:v]fps={rate},format=rgba,setpts=N/({rate})/TB[s];"
         f"[b][s]overlay=0:0:eof_action=pass,format=yuv420p[v]",
         "-map", "[v]", "-an", "-fps_mode", "passthrough", "-frames:v", str(nimg),
         "-c:v", "mpeg1video", "-q:v", "1", "-qmin", "1", "-maxrate", a.maxrate, "-bufsize", str(VBV),
         "-g", str(g), "-bf", str(bs), "-flags", "+cgop", "-sc_threshold", "1000000000",
         "-mbd", "rd", "-trellis", "2", "-f", "mpeg1video", m1v])
    got = sfd_mux.count_pictures(open(m1v, "rb").read())
    if got != nimg:
        sys.exit(f"re-encoded video has {got} pictures, the original {nimg}")
    run([sys.executable, "-I", os.path.join(os.path.dirname(HERE), "sfd_mux.py"),
         "--template", a.movie, "--video", m1v, "--output", a.out])
    run(["ffmpeg", "-v", "error", "-i", a.out, "-f", "null", "-"])
    worst = min_psnr_outside_subs(a.movie, a.out, w, h, rate, a.work)
    if worst < 30:
        sys.exit(f"min PSNR {worst:.1f} dB above the subtitles: frames are misaligned")
    if sfd_mux.parse(open(a.movie, "rb").read())["adx"] != sfd_mux.parse(open(a.out, "rb").read())["adx"]:
        sys.exit("the original audio was not kept bit-identical")
    print(f"OK {os.path.basename(a.out)}: {len(subs)} subtitles, {nimg} pictures, GOP {g}/B{bs}, "
          f"cap {a.maxrate}, min PSNR outside subtitles {worst:.1f} dB")


if __name__ == "__main__":
    main()
