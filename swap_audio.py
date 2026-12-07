"""Keep the video of one Sofdec .sfd and put in the ADX audio of another (e.g. Wii video + PS2 Japanese audio).

Sofdec is an MPEG-1 program stream with ADX audio in 0xC0 packets. The new ADX stream is written
over the payloads of those packets, in order and with the same total length, so the file size,
every timestamp and the video stay exactly as they were (no remuxing).

  * "direct": the source ADX has the same length and format as the target's -> copied bit for bit.
  * "re-encoded": different length or sample rate -> the source audio is decoded, resampled to the
    target rate, fitted to the target's exact sample count (silence if shorter; atempo up to x1.12,
    or a cut, if longer) and encoded to ADX with ffmpeg. The target's ADX header is kept.

Needs ffmpeg/ffprobe (with the adpcm_adx encoder) only for the re-encoded case.

Usage: python3 -I swap_audio.py <video_from.sfd> <audio_from.sfd> <out.sfd>   (prints the mode used)
"""
import hashlib
import math
import struct
import subprocess
import sys
import tempfile

MAX_TEMPO = 1.12


def audio_payloads(d):
    """[(start, end)] of the payloads of the 0xC0 PES packets, in order."""
    i, seg = 0, []
    while i + 4 <= len(d):
        if d[i:i + 3] != b"\x00\x00\x01":
            raise ValueError(f"lost start code at 0x{i:x}")
        c = d[i + 3]
        if c == 0xB9:
            break
        if c == 0xBA:
            i += 14 + (d[i + 13] & 7) if d[i + 4] >> 6 == 1 else 12
            continue
        ln = struct.unpack(">H", d[i + 4:i + 6])[0]
        end = i + 6 + ln
        if c == 0xC0:
            j = i + 6
            while d[j] == 0xFF:
                j += 1
            if d[j] >> 6 == 1:
                j += 2
            j += {2: 5, 3: 10}.get(d[j] >> 4, 1)
            seg.append((j, end))
        i = end
    return seg


def adx_info(a):
    if a[0:2] != b"\x80\x00":
        raise ValueError("not ADX")
    off = struct.unpack(">H", a[2:4])[0]
    ch, rate, n = a[7], struct.unpack(">I", a[8:12])[0], struct.unpack(">I", a[12:16])[0]
    return {"data": off + 4, "channels": ch, "rate": rate, "samples": n, "data_bytes": math.ceil(n / 32) * 18 * ch,
            "format": a[4:8] + a[16:18]}


def reencode(src_sfd, target_adx, ti):
    """ADX with the target's header and the source audio fitted to its exact sample count."""
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "a:0", "-show_entries", "stream=duration",
                        "-of", "csv=p=0", src_sfd], capture_output=True, text=True, check=True)
    dur_src = float(r.stdout.strip().rstrip(","))
    dur_tgt = ti["samples"] / ti["rate"]
    filters, note = [f"aresample={ti['rate']}"], ""
    if dur_src > dur_tgt:
        ratio = dur_src / dur_tgt
        if ratio <= MAX_TEMPO:
            filters.append(f"atempo={ratio:.6f}")
            note = f"atempo x{ratio:.3f}"
        else:
            note = f"cut {dur_src - dur_tgt:.2f}s"
    elif dur_src < dur_tgt:
        note = f"silence +{dur_tgt - dur_src:.2f}s"
    filters += [f"apad=whole_len={ti['samples']}", f"atrim=end_sample={ti['samples']}"]
    with tempfile.NamedTemporaryFile(suffix=".adx") as t:
        subprocess.run(["ffmpeg", "-v", "error", "-y", "-i", src_sfd, "-map", "0:a:0", "-af", ",".join(filters),
                        "-ac", str(ti["channels"]), "-c:a", "adpcm_adx", "-f", "adx", t.name], check=True)
        new = open(t.name, "rb").read()
    ni = adx_info(new)
    if ni["rate"] != ti["rate"] or ni["channels"] != ti["channels"]:
        raise ValueError("re-encoded ADX does not match the target format")
    frames = new[ni["data"]:ni["data"] + ti["data_bytes"]]
    frames += bytes(ti["data_bytes"] - len(frames))  # pad with a silent frame if one is missing
    a, b = ti["data"], ti["data"] + ti["data_bytes"]
    return target_adx[:a] + frames + target_adx[b:], note


def swap(video_p, audio_p, out_p):
    vd = bytearray(open(video_p, "rb").read())
    ad = open(audio_p, "rb").read()
    vs, as_ = audio_payloads(vd), audio_payloads(ad)
    if not vs:
        open(out_p, "wb").write(vd)
        return "no-audio"
    target = b"".join(vd[a:b] for a, b in vs)
    source = b"".join(ad[a:b] for a, b in as_)
    ti, si = adx_info(target), adx_info(source)
    if len(source) == len(target) and ti["format"] == si["format"] and ti["data"] == si["data"]:
        new, mode = source, "direct"
    else:
        new, note = reencode(audio_p, target, ti)
        mode = f"re-encoded ({si['rate']}->{ti['rate']} Hz, {note or 'same length'})"
    if len(new) != len(target):
        raise ValueError("new ADX length differs")
    pos = 0
    for a, b in vs:
        vd[a:b] = new[pos:pos + (b - a)]
        pos += b - a
    open(out_p, "wb").write(vd)
    od = open(out_p, "rb").read()  # check: the output's audio is exactly the new ADX
    if b"".join(od[a:b] for a, b in audio_payloads(od)) != new:
        raise ValueError("audio verification failed")
    return f"{mode}\t{hashlib.sha1(new).hexdigest()[:12]}"


if __name__ == "__main__":
    if len(sys.argv) != 4:
        sys.exit(__doc__)
    print(swap(*sys.argv[1:4]))
