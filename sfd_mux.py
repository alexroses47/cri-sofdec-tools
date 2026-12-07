"""Minimal Sofdec (.sfd) muxer that rebuilds a movie the way CRI's own muxer laid it out.

Modelled on the .sfd files of Sakura Wars: So Long, My Love (Wii), the same layout as the PS2 version:
  * 2048-byte MPEG-1 packs; the leading header packs (0xBB system header, 0xBF private stream 2
    with "SofdecStream" and CRITAGS) are copied verbatim from a template .sfd.
  * Video PES (0xE0) with a fixed 12-byte header:
      I/P picture starts:  STD + PTS + DTS
      B picture starts:    5 x 0xFF stuffing + STD + PTS
      no picture start:    9 x 0xFF stuffing + STD + 0x0F
    The timestamp sits in the packet where a picture's unit starts (the sequence/GOP header in
    front of it, if any) and its values come from the template's own clock.
  * Audio PES (0xC0): STD + PTS + 2016 bytes of ADX, then a 1-byte padding packet.
  * When less than 6 bytes are left in a pack, the gap is filled with stuffing bytes in the PES
    header instead of a padding packet, as Sofdec does.

Typical use: replace the video of a movie (e.g. re-encoded with burned-in subtitles) or its
ADX audio (e.g. an undub), keeping everything else as the game expects.

Usage:
  python3 -I sfd_mux.py --template orig.sfd --video new.m1v [--adx audio.adx] --output out.sfd
      (without --adx the template's ADX audio is kept)
  python3 -I sfd_mux.py --test orig.sfd [--output out.sfd]
      (demux + remux the template and compare; validation on the 146 movies of the Wii game:
       138 bit-identical, 144 identical within 1 tick of DTS, audio identical in all 146)

The new video must be MPEG-1 with the same resolution, frame rate and picture count as the
template (the CRITAGS frame count is checked). A closed-GOP ffmpeg encode works, e.g.:
  ffmpeg -i in -vf setpts=N/(30000/1001)/TB -fps_mode passthrough -c:v mpeg1video -q:v 1
         -maxrate 8600k -bufsize 1835008 -g 15 -bf 2 -flags +cgop -sc_threshold 1000000000 -f mpeg1video new.m1v
(renumbering timestamps with setpts matters: Sofdec PTS are irregular and ffmpeg would otherwise
duplicate and drop frames).
"""
import argparse
import bisect
import re
import struct
import sys

PACK = 2048


def parse(d):
    """Split an .sfd into header packs, first PES headers, elementary streams and tail."""
    i, head, vid, aud = 0, [], bytearray(), bytearray()
    pes_v, pes_a, marks_v, marks_a = [], [], [], []
    hdr_v = hdr_a = None
    mux = None
    first_av = None
    tail = b""
    while i < len(d):
        if d[i:i + 4] == b"\x00\x00\x01\xb9":
            tail = d[i:]
            break
        assert d[i:i + 4] == b"\x00\x00\x01\xba", f"pack header expected at 0x{i:x}"
        if mux is None:
            mux = d[i + 9:i + 12]
        j, end = i + 12, i + PACK
        is_av = False
        while j < end:
            c = d[j + 3]
            ln = struct.unpack(">H", d[j + 4:j + 6])[0]
            if c in (0xC0, 0xE0):
                is_av = True
                k = j + 6
                while d[k] == 0xFF:
                    k += 1
                if d[k] >> 6 == 1:
                    k += 2
                t = d[k] >> 4
                if t in (2, 3):
                    m = (len(vid) if c == 0xE0 else len(aud), _rts(d[k:k + 5]), _rts(d[k + 5:k + 10]) if t == 3 else None)
                    (marks_v if c == 0xE0 else marks_a).append(m)
                k += {2: 5, 3: 10}.get(t, 1)
                (pes_v if c == 0xE0 else pes_a).append(d[j:j + 6 + ln])
                if c == 0xE0:
                    hdr_v = hdr_v or d[j + 6:k]
                    vid += d[k:j + 6 + ln]
                else:
                    hdr_a = hdr_a or d[j + 6:k]
                    aud += d[k:j + 6 + ln]
            j += 6 + ln
        if not is_av and first_av is None:
            head.append(d[i:end])
        elif first_av is None:
            first_av = i
        i = end
    return {"head": head, "mux": mux, "video": bytes(vid), "adx": bytes(aud), "hdr_v": hdr_v, "hdr_a": hdr_a, "tail": tail,
            "pes_v": pes_v, "pes_a": pes_a, "marks_v": marks_v, "marks_a": marks_a}


def _rts(b):
    return ((b[0] >> 1) & 7) << 30 | b[1] << 22 | (b[2] >> 1) << 15 | b[3] << 7 | b[4] >> 1


def pictures(es):
    """[(unit_start, type, display_index)] in decode order. A unit starts at the sequence/GOP
    header in front of the picture, if any (that is where MPEG and Sofdec put the PTS)."""
    out, base, maxd, pending = [], 0, -1, None
    for m in re.finditer(b"\x00\x00\x01[\x00\xb3\xb8]", es):
        p = m.start()
        c = es[p + 3]
        if c in (0xB3, 0xB8):
            if pending is None:
                pending = p
            if c == 0xB8:
                base = maxd + 1
            continue
        tr = (es[p + 4] << 2) | (es[p + 5] >> 6)
        kind = "?IPB"[(es[p + 5] >> 3) & 7]
        out.append((pending if pending is not None else p, kind, base + tr))
        pending = None
        maxd = max(maxd, base + tr)
    return out


def clock_table(tpl):
    """display_index -> PTS as written in the template (Sofdec steps are ~3003-3006 ticks)."""
    pics = pictures(tpl["video"])
    starts = [p for p, _, _ in pics]
    t = {}
    for pos, pts, _ in tpl["marks_v"]:
        k = bisect.bisect_left(starts, pos)  # same rule as when muxing
        if k == len(pics) and pics:  # mark in the final packet belongs to the last picture
            k = len(pics) - 1
            t.setdefault(pics[k][2], pts)
        elif k < len(pics):
            t[pics[k][2]] = pts
    return t


def critags_frames(head):
    m = re.search(rb"SFV:DCD\x00\w+\x00\s*(\d+)", b"".join(head))
    return int(m.group(1)) if m else None


def count_pictures(es):
    return es.count(b"\x00\x00\x01\x00")


def ts(prefix, v):
    return bytes([(prefix << 4) | (((v >> 30) & 7) << 1) | 1, (v >> 22) & 0xFF, (((v >> 15) & 0x7F) << 1) | 1,
                  (v >> 7) & 0xFF, ((v & 0x7F) << 1) | 1])


def pack_header(scr, mux):
    return b"\x00\x00\x01\xba" + ts(2, scr) + mux


def pes(sid, header, payload):
    return b"\x00\x00\x01" + bytes([sid]) + struct.pack(">H", len(header) + len(payload)) + header + payload


def padding(n):
    return pes(0xBE, b"", b"\xff" * (n - 6))


def mux(tpl, video, adx, fps=30000 / 1001, lead=0.5):
    out = bytearray(b"".join(tpl["head"]))
    mux_rate = tpl["mux"]
    rate_bps = ((struct.unpack(">I", b"\x00" + mux_rate)[0] >> 1) & 0x3FFFFF) * 50
    scr_step = PACK * 90000 / rate_bps
    n_pack = len(tpl["head"])
    std_v = tpl["hdr_v"].lstrip(b"\xff")[:2]
    if adx:
        std_a = tpl["hdr_a"][:2]
        info = struct.unpack(">BBHBBBBII", adx[:16])  # 0x80 0x00 offset enc block bits channels rate samples
        channels, rate = info[6], info[7]
        frame_bytes = 18 * channels

    def t_audio(pos):  # like Sofdec: the ADX header counts too
        return (pos // frame_bytes) * 32 / rate

    def pts_audio(pos):
        return round((pos // frame_bytes) * 32 * 90000 / rate)

    pics = pictures(video)
    starts = [p for p, _, _ in pics]
    table = clock_table(tpl)
    known = sorted(table)

    def clock(k):
        """Template picture clock; gaps are interpolated between known neighbours."""
        if k in table:
            return table[k]
        i = bisect.bisect_left(known, k)
        if 0 < i < len(known):
            a, b = known[i - 1], known[i]
            return table[a] + round((k - a) * (table[b] - table[a]) / (b - a))
        if i == len(known) and known:  # past the last known picture: keep the template's last real step
            a = known[-1]
            step = table[a] - table[a - 1] if (a - 1) in table else 90000 / fps
            return table[a] + round((k - a) * step)
        return round(k * 90000 / fps)

    def t_video(pos):
        return bisect.bisect_right(starts, pos) / fps

    pv = pa = 0
    MAX_V = PACK - 12 - 6 - 12
    MAX_A = 2016
    while pv < len(video) or pa < len(adx):
        scr = int(n_pack * scr_step)
        audio_turn = pa < len(adx) and (pv >= len(video) or t_audio(pa) <= t_video(pv) + lead)

        def build(limit, extra=0):
            p = pack_header(scr, mux_rate)
            if audio_turn:
                payload = adx[pa:pa + min(MAX_A, limit)]
                return p + pes(0xC0, b"\xff" * extra + std_a + ts(2, pts_audio(pa)), payload), len(payload)
            payload = video[pv:pv + min(MAX_V, limit)]
            k = bisect.bisect_left(starts, pv)  # first unit starting inside this payload
            final = False
            if not (k < len(starts) and starts[k] < pv + len(payload)):
                # no new unit: the last packet (end of sequence) carries the last picture's mark
                final = pv + len(payload) >= len(video)
                k = len(pics) - 1 if final else None
            if k is None:
                hdr = b"\xff" * 9 + std_v + b"\x0f"
            else:
                _, kind, disp = pics[k]
                if kind in "IP":  # DTS = clock at decode index k (k+1 in the final packet)
                    hdr = std_v + ts(3, clock(disp)) + ts(1, clock(k + 1 if final else k))
                else:
                    hdr = b"\xff" * 5 + std_v + ts(2, clock(disp))
            return p + pes(0xE0, b"\xff" * extra + hdr, payload), len(payload)

        p, used = build(PACK)
        rest = PACK - len(p)
        if 0 < rest < 6:  # no room for a padding packet: fill with stuffing bytes, like Sofdec
            p, used = build(PACK, extra=rest)
            rest = PACK - len(p)
            if rest:
                raise RuntimeError("could not fill the pack")
        if audio_turn:
            pa += used
        else:
            pv += used
        if rest:
            p += padding(rest)
        assert len(p) == PACK
        out += p
        n_pack += 1
    out += tpl["tail"]
    return bytes(out)


def same_within(x, y, tol):
    """PES lists equal except for the DTS (bytes 13..17 of the PES) differing by up to tol ticks."""
    if len(x) != len(y):
        return False
    for a, b in zip(x, y):
        if a == b:
            continue
        if a[:13] != b[:13] or a[18:] != b[18:] or abs(_rts(a[13:18]) - _rts(b[13:18])) > tol:
            return False
    return True


def main():
    ap = argparse.ArgumentParser(description="Rebuild a Sofdec .sfd with new MPEG-1 video and/or ADX audio")
    ap.add_argument("--template", help="original .sfd (header packs, clock, audio)")
    ap.add_argument("--video", help="new MPEG-1 elementary stream (.m1v)")
    ap.add_argument("--adx", help="new ADX audio (default: the template's)")
    ap.add_argument("--output")
    ap.add_argument("--test", metavar="SFD", help="demux + remux SFD and compare with the original")
    a = ap.parse_args()
    if a.test:
        d = open(a.test, "rb").read()
        tpl = parse(d)
        new = mux(tpl, tpl["video"], tpl["adx"])
        r = parse(new)
        print("video PES identical:", r["pes_v"] == tpl["pes_v"],
              "| within 1 tick of DTS:", same_within(r["pes_v"], tpl["pes_v"], 1),
              "| audio PES identical:", r["pes_a"] == tpl["pes_a"])
        print("video ES identical:", r["video"] == tpl["video"], "| audio identical:", r["adx"] == tpl["adx"],
              "| headers identical:", r["head"] == tpl["head"], "| size", len(d), "->", len(new),
              "| CRITAGS frames", critags_frames(tpl["head"]), "pictures", count_pictures(tpl["video"]))
        if a.output:
            open(a.output, "wb").write(new)
        return
    if not (a.template and a.video and a.output):
        ap.error("--template, --video and --output are required (or use --test)")
    tpl = parse(open(a.template, "rb").read())
    video = open(a.video, "rb").read()
    adx = open(a.adx, "rb").read() if a.adx else tpl["adx"]
    expected, found = critags_frames(tpl["head"]), count_pictures(video)
    if expected is not None and expected != found:
        sys.exit(f"the new video has {found} pictures but the CRI header says {expected}")
    open(a.output, "wb").write(mux(tpl, video, adx))


if __name__ == "__main__":
    main()
