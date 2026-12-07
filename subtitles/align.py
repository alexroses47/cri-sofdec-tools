"""Time the text of one dub to the speech of another: subtitles for an undub.

The problem: an undubbed cutscene has the original voices (say Japanese) and no subtitles, but
the game's own dub (say English) says the same lines over the same pictures. Whisper can
transcribe the English dub, but its timings follow the English actors; transcribing the Japanese
and machine-translating loses the official script.

This takes the best of both. Both tracks accompany the same video, and dubs follow the mouth
movements, so each dub sentence lands close to its original-language line. For every sentence of
the dub transcript:
  * the start snaps to the nearest onset of original speech within ARRANQUE seconds;
  * the end stretches while original speech that started inside the sentence keeps going
    (up to +1.5 s);
  * the minimum duration is max(1 s, characters / 17 cps), so it can be read;
  * overlaps are removed and long sentences are wrapped to 2 lines of 42 characters, or split.
Sentences are never merged: without knowing who speaks, that would mix two characters' lines.

Input: whisper.cpp full JSON (-ojf) produced with -dtw (word timestamps), one for each language.
Output: an .srt that can be reviewed by hand and then burned in with burn_subs.py.

Usage: python3 -I align.py DUB.json VOICE.json OUT.srt [--duration SECONDS]
       python3 -I align.py --test
"""
import json
import re
import sys

ARRANQUE = 1.0     # s: max distance to an original-speech onset when snapping the start
MIN_DUR = 1.0      # s
GAP = 0.08         # s between subtitles
MAX_CHARS = 42     # per line
MAX_LINES = 2
CPS = 17           # comfortable reading speed, characters per second
TAIL = 0.35        # s: DTW marks each token's start; a sentence lasts a bit past its last token


def read_srt(p):
    txt = open(p, encoding="utf-8-sig").read()
    out = []
    for block in re.split(r"\n\s*\n", txt.strip()):
        lines = block.strip().splitlines()
        m = next((re.match(r"(\d+):(\d+):(\d+)[,.](\d+)\s*-->\s*(\d+):(\d+):(\d+)[,.](\d+)", x) for x in lines if "-->" in x), None)
        if not m:
            continue
        g = list(map(int, m.groups()))
        a = g[0] * 3600 + g[1] * 60 + g[2] + g[3] / 1000
        b = g[4] * 3600 + g[5] * 60 + g[6] + g[7] / 1000
        i = next(k for k, x in enumerate(lines) if "-->" in x)
        out.append([a, b, "\n".join(x.strip() for x in lines[i + 1:] if x.strip())])  # keeps line breaks
    return out


def whisper_words(p):
    """[(seconds, token)] from a whisper.cpp full JSON made with -dtw (t_dtw is in centiseconds)."""
    out = []
    for seg in json.load(open(p, encoding="utf-8"))["transcription"]:
        for t in seg["tokens"]:
            txt = t["text"]
            if txt.startswith("[_") or not txt.strip():
                continue
            s = t["t_dtw"] / 100 if t.get("t_dtw", -1) >= 0 else t["offsets"]["from"] / 1000
            out.append((s, txt))
    return out


def dub_sentences(p, max_pause=1.2):
    """Whole dub sentences (split at . ! ? or at long pauses) with word timings.
    Drops consecutive repeats (Whisper loops)."""
    words = whisper_words(p)
    sentences, cur = [], []
    for t, txt in words:
        # a long pause ends the sentence, unless the piece has fewer than 4 words
        # (actors pause mid-sentence: "If ... you ever find yourself...")
        if cur and t - cur[-1][0] > max_pause and len("".join(x for _, x in cur).split()) >= 4:
            sentences.append(cur)
            cur = []
        cur.append((t, txt))
        if re.search(r"[.!?…]\W*$", txt.strip()):
            sentences.append(cur)
            cur = []
    if cur:
        sentences.append(cur)
    out = []
    for s in sentences:
        text = re.sub(r"\s+", " ", "".join(x for _, x in s)).strip()
        if not text or re.fullmatch(r"[\W_]+", text):
            continue
        if out and out[-1][2].lower() == text.lower():
            continue
        out.append([s[0][0], s[-1][0] + TAIL, text])
    return out


def voice_spans(p, max_pause=0.7):
    """Spans of original speech: tokens grouped while no pause is longer than max_pause."""
    spans = []
    for t in sorted(t for t, _ in whisper_words(p)):
        if spans and t - spans[-1][1] <= max_pause:
            spans[-1][1] = t
        else:
            spans.append([t, t])
    return [[a, b + TAIL, ""] for a, b in spans]


def fmt(t):
    ms = int(round(t * 1000))
    return f"{ms // 3600000:02d}:{ms // 60000 % 60:02d}:{ms // 1000 % 60:02d},{ms % 1000:03d}"


def write_srt(subs, p):
    with open(p, "w", encoding="utf-8") as f:
        for i, (a, b, t) in enumerate(subs, 1):
            f.write(f"{i}\n{fmt(a)} --> {fmt(b)}\n{t}\n\n")


def wrap(text):
    words, lines, cur = text.split(), [], ""
    for w in words:
        if len(cur) + len(w) + (1 if cur else 0) > MAX_CHARS and cur:
            lines.append(cur)
            cur = w
        else:
            cur = f"{cur} {w}".strip()
    if cur:
        lines.append(cur)
    if len(lines) == 2:  # two lines: balanced break, preferably after punctuation
        best = None
        for i in range(1, len(words)):
            x, y = " ".join(words[:i]), " ".join(words[i:])
            if len(x) <= MAX_CHARS and len(y) <= MAX_CHARS:
                cost = max(len(x), len(y)) - (10 if re.search(r"[,.;:!?]$", x) else 0)
                if x.split()[-1][:1].isupper() and y.split()[0][:1].isupper():
                    cost += 8  # don't split names ("New York Combat / Revue")
                if best is None or cost < best[0]:
                    best = (cost, [x, y])
        if best:
            lines = best[1]
    return lines


def split(a, b, text):
    """If it does not fit in 2 lines, share it over several subtitles, time proportional to length,
    cutting between sentences first, then between lines."""
    pieces = [x for x in re.split(r"(?<=[.!?…])\s+", text) if x]
    groups, cur = [], ""
    for t in pieces:
        cand = f"{cur} {t}".strip()
        if cur and len(wrap(cand)) > MAX_LINES:
            groups.append(cur)
            cur = t
        else:
            cur = cand
    if cur:
        groups.append(cur)
    by_lines = []
    for g in groups:
        w = wrap(g)
        by_lines += ["\n".join(w[i:i + MAX_LINES]) for i in range(0, len(w), MAX_LINES)]
    total = sum(len(g) for g in by_lines)
    out, t = [], a
    for g in by_lines:
        d = (b - a) * len(g) / total
        out.append([t, t + d, g])
        t += d
    return out


def align(dub, voice, duration=None):
    res = []
    for a, b, text in dub:
        if not text or re.fullmatch(r"[\[\(].*[\]\)]|♪.*", text):  # [music], (laughs)...
            continue
        onsets = [x for x, _, _ in voice if abs(x - a) <= ARRANQUE]
        a2 = min(onsets, key=lambda x: abs(x - a)) if onsets else a
        still = [y for x, y, _ in voice if a2 - 0.1 <= x < b]
        b2 = max([b] + [min(y, b + 1.5) for y in still])
        res.append([a2, max(b2, a2 + max(MIN_DUR, len(text) / CPS)), text])
    res.sort()
    for i in range(len(res) - 1):  # no overlaps
        if res[i][1] > res[i + 1][0] - GAP:
            res[i][1] = max(res[i][0] + 0.3, res[i + 1][0] - GAP)
    if duration:
        res = [[a, min(b, duration), t] for a, b, t in res if a < duration]
    out = []
    for a, b, t in res:
        out += split(a, b, t)
    return out


def test():
    dub = [[1.0, 3.0, "Welcome to New York, Shinjiro."], [3.2, 4.0, "[music]"],
           [5.0, 6.0, "This is a very long line that will certainly need to be split into more than two rows of text on screen."],
           [10.0, 11.0, "Huh?"]]
    voice = [[1.2, 3.4, ""], [4.8, 6.9, ""], [7.0, 7.5, ""]]
    r = align(dub, voice, duration=10.5)
    for x in r:
        print(f"{x[0]:6.2f} {x[1]:6.2f} {x[2]!r}")
    assert abs(r[0][0] - 1.2) < 1e-6 and abs(r[0][1] - 3.4) < 1e-6, "first line should follow the original voice"
    assert all(r[i][1] <= r[i + 1][0] for i in range(len(r) - 1)), "no overlaps"
    assert all(len(f) <= MAX_CHARS for x in r for f in x[2].split("\n")), "lines too long"
    assert all(x[2] != "[music]" for x in r), "sound tags are dropped"
    assert r[-1][1] <= 10.5, "clipped to the video length"
    print("test OK")


if __name__ == "__main__":
    if sys.argv[1:] == ["--test"]:
        test()
    elif len(sys.argv) >= 4:
        dur = float(sys.argv[sys.argv.index("--duration") + 1]) if "--duration" in sys.argv else None
        write_srt(align(dub_sentences(sys.argv[1]), voice_spans(sys.argv[2]), dur), sys.argv[3])
    else:
        sys.exit(__doc__)
