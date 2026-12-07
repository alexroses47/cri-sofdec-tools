# cri-sofdec-tools

Python tools for **undubbing, subtitling and studying the cutscenes of games that use CRI
Middleware movies** (Sofdec video with ADX audio), built and validated while making the
Japanese-voice undub of *Sakura Wars: So Long, My Love* for Wii from the PS2 Japanese-voice disc.

[Versión en español](README.es.md) · [Worked example: Sakura Wars (Wii)](examples/sakura-wars-wii/)

[![Sponsor](https://img.shields.io/badge/Sponsor-%E2%9D%A4-db61a2?logo=githubsponsors)](https://github.com/sponsors/alexroses47)
If these tools save you time, you can [support the work](#support).

## Why this matters

CRI's middleware (Sofdec for video, ADX for audio, AFS and ROFS/CVM for archives) shipped in a
large share of PS2, GameCube, Wii, Dreamcast and Xbox games. Many of those games exist in several
versions: Japanese and Western releases, ports between consoles, discs with alternative voices.
An undub, which puts the original voices back into a localized release, preserves the original
performances in the version people can actually play and read.

The cutscenes are where undubs usually fail:

- **In-game voices are usually easy.** They sit in archives (often `.AFS`) that can be swapped
  whole when both versions have the same entry count.
- **Cutscene voices are not.** They are muxed inside the movie files with the video, and the two
  versions rarely match. They may come from different platforms, be encrypted, be MPEG-2 in one
  version and MPEG-1 in the other, be re-cut, or run for different lengths.
- **General video tools break them.** Sofdec timestamps are irregular, so ffmpeg drops and
  duplicates frames when it follows them. Games expect CRI's exact packet layout, and CRI's own
  encoder and muxer come with its licensed SDK.

The usual result is undubs with Japanese gameplay and English cutscenes, or cutscenes re-encoded
at a loss. These tools aim at the cleanest option for each movie:

1. Use the other version's file untouched when it is compatible.
2. Otherwise move only the audio, without changing a byte of the video.
3. Re-encode only when there is no other way, and then verify every frame.

## What they do differently

| Task | Usual approach | Problem | Here |
|---|---|---|---|
| Get files out of a PS2 DVD9 with CVM volumes | Mount the ISO, then run cvm_tool on each CVM | Layer 1 is invisible when mounted, so offsets are found by hand | `extract_cvm.py` reads both layers' file systems |
| Decrypt scrambled PS2 `.SFC` movies | PS2Tools GUI, one file at a time, one game | Needs a `PRIMES.TBL` it doesn't ship, and the password is built in | `sfc_decrypt.py`: command line, batch, generates the table, reads straight from the ISO, takes any `--password` and can find it in the game's executable (`--find-password`) |
| Decide what to do with each movie | Watch them; run ffprobe by hand | Slow and easy to get wrong across 100+ movies | `compare_movies.py` suggests an action per movie and flags placeholder duplicates |
| Spot burned-in text or different pictures | Watch them | Easy to miss a two-second name card | `detect_burned_text.py` gives a per-movie verdict from frame-by-frame PSNR |
| Replace a movie's audio | Demux and remux with general tools, or re-encode | Breaks Sofdec timing, loses quality | `swap_audio.py` writes the new ADX in place: same size, same timestamps, bit-identical audio when the formats match |
| Put new video into a Sofdec file | CRI's SDK | Not available to most people | `sfd_mux.py` rebuilds CRI's layout, validated on 146 retail movies |
| Subtitle an undubbed cutscene | Machine-translate the original audio, or reuse the dub's timings | Loses the official script, or the timing is off | `subtitles/`: official dub text, timed to the original voice |
| Find where data lives (subtitles, scripts) | Guess | Nothing to go on | `diff_versions.py` lists what really differs between two versions |
| Subtitle data is there but the game shows nothing | Burn subtitles into every movie | Re-encodes every cutscene | Compare the two executables: on Sakura Wars the Wii had only lost the draw method, and `patch_dol.py` puts it back (120 bytes) |

## The tools

| Tool | Use it to… | Scope |
|---|---|---|
| `diff_versions.py` | list the files that differ between two extracted versions (identical, same size but different content, size change, only on one side) | any game |
| `compare_movies.py` | pair the movies of two versions and get `drop-in`, `swap-audio`, `same`, `duplicate` or `no-source` for each | any Sofdec game |
| `detect_burned_text.py` | find movies with burned-in text in only one version, or with a different picture | any game (needs ffmpeg) |
| `swap_audio.py` | keep one movie's video and put in another movie's ADX audio, in place | any Sofdec game |
| `sfd_mux.py` | rebuild a `.sfd` with new MPEG-1 video and/or ADX audio, in CRI's layout | Sofdec movies with this layout (`--test` checks yours) |
| `subtitles/align.py` | time the dub's transcript to the original voices (Whisper word timings) | any language pair |
| `subtitles/burn_subs.py` | burn those subtitles into a Sofdec movie, keep its audio intact and check every frame | Sofdec + ffmpeg + whisper.cpp |
| `extract_cvm.py` | copy the CRI ROFS volumes (`*.CVM`) out of a PS2 DVD image, including layer 1 | PS2 games with CVM volumes |
| `sfc_decrypt.py` | decrypt sector-scrambled `.SFC` movies; `--find-password` tries every string of the game's executable | CRI's scheme; one password confirmed so far (`--list-passwords`) |
| `examples/sakura-wars-wii/` | the whole undub of one game, plus `gfrd_dump.py` for its subtitle container and `patch_dol.py`, which makes the Wii draw the cutscene subtitles | this game |

Python 3 only, no packages, except where noted. ffmpeg is needed to re-encode or compare pictures.
The `subtitles/` tools need whisper.cpp and Pillow (`subtitles/setup.sh` installs them).

**Opening CVM volumes.** Use [cvm_tool](https://github.com/JayFoxRox/cvm_tool). It is not
included, and neither is the Python port of it made for this project: cvm_tool's README states that
roxfan's code has no license ("assume All Rights Reserved"), so a port derived from it can't be
published, let alone under MIT. Nothing in this repository derives from cvm_tool. `extract_cvm.py`
only reads the standard ISO 9660 directories of the DVD to copy the `.CVM` files out, and does no
decryption. The CVM password is a plain string too. On Sakura Wars, `itinenmotanai` sits next to
`cdrom0:\MODULE\` in the executable.

`cvm_tool split -p <password> LAYER0.CVM layer0.iso` writes a plain ISO that any tool unpacks
(`bsdtar -xf layer0.iso`). On macOS it compiles with a stand-in `malloc.h` holding one line,
`#include <stdlib.h>`:
`clang++ -O2 -I<folder with malloc.h> -D_FILE_OFFSET_BITS=64 -D_fseeki64=fseeko -D_ftelli64=ftello -D__int64=off_t *.cpp -o cvm_tool`.

## Use cases

- **Same-platform undub** (e.g. a US and a Japanese release of the same console game). Most movies
  will come out `drop-in` or `same`, and a few `swap-audio` where logos or text were edited into the
  picture.
- **Cross-platform undub** (e.g. Japanese voices from a PS2 disc into a Wii release, as in the
  example). Check for a shared encode first. Expect `swap-audio` wherever the codec or cut differs.
- **Audio-only replacement** when the target's picture must stay: translated signs, the right
  platform's button prompts, a different logo.
- **Subtitles for undubbed cutscenes** when the game has no subtitle data for them: the official dub
  script timed to the original voices.
- **Fan translations** that need new video, such as translated burned-in lyrics or signs: re-encode
  and rebuild with `sfd_mux.py`.
- **Research before any of that**: which files change between versions, where the text lives, which
  movies are placeholders.

## Examples

All outputs below are real, from *Sakura Wars: So Long, My Love* (target: Wii; source: PS2 disc 2).

```sh
$ python3 -I diff_versions.py wii/files ps2 > diff.tsv
summary: content-differs 303, identical 2647, only-in-a 277, only-in-b 443, size-differs 157
$ grep firstread diff.tsv
size-differs  disk1/firstread.bin  layer0/firstread.bin  682896  694048  +11152
```

```sh
$ python3 -I compare_movies.py wii/files/DISK1/MOVIE ps2-movies
name    suggestion           pictures_target  pictures_source  video_target   video_source
mv0002  swap-audio           615              615              mpeg1 640x448  mpeg2 640x448
mv1001  drop-in              3087             3087             mpeg1 640x448  mpeg1 640x448
mv3320  duplicate of mv3220  800              600              mpeg1 640x448  mpeg2 640x448
mv3380  no-source            590              -                mpeg1 640x448  -
```

```sh
$ python3 -I detect_burned_text.py wii/files/DISK1/MOVIE ps2-movies mv0000 mv1001 mv2600
name    verdict          frames  frames_with_text  first  last  psnr_top  psnr_bottom
mv2600  picture-differs  191     0                 -      -     21.3      27.1
mv1001  same-picture     3087    0                 -      -     99.0      99.0
mv0000  text-in-band     3090    35                96     132   81.2      82.9
```

`mv2600` is a tutorial whose PS2 version shows a PS2 controller, so the Wii video is kept and only
the audio is swapped. `mv0000` is the opening, where the two versions show a different name card
for about a second.

```sh
$ python3 -I sfc_decrypt.py MV2504.SFC --find-password SLUS_219.30
hantosikurai	confirmed on 4 sectors
3953 strings tried, 1 match
$ python3 -I sfc_decrypt.py MV2504.SFC mv2504.sfd --password hantosikurai
```

```sh
$ python3 -I swap_audio.py wii/mv2601.sfd ps2/mv2601.sfd out/mv2601.sfd
re-encoded (48000->48000 Hz, atempo x1.073)
$ python3 -I sfd_mux.py --test wii/mv1001.sfd
video PES identical: True | within 1 tick of DTS: True | audio PES identical: True
```

```sh
$ subtitles/.venv/bin/python subtitles/burn_subs.py --dub wii/mv1001.sfd --movie undub/mv1001.sfd \
      --out out/mv1001.sfd --work work/mv1001
OK mv1001.sfd: 22 subtitles, 3087 pictures, GOP 14/B2, cap 8600k, min PSNR outside subtitles 40.5 dB
```

## A workflow for any Sofdec undub

1. **Extract both versions.** For Wii, use `wit extract`. For PS2 with CVM volumes, use
   `extract_cvm.py`, then cvm_tool, then `bsdtar`.
2. **See what differs:** `diff_versions.py`.
3. **Decrypt** the movies if the source version scrambles them.
4. **Look for one identical movie in both versions.** If there is one, they share the encode and
   whole files can move.
5. **Compare** with `compare_movies.py`, then check the pictures with `detect_burned_text.py`.
6. **Review by eye** whatever is flagged: `picture-differs`, `text-in-band`, `duplicate`.
7. **Apply:** copy the `drop-in` files and run `swap_audio.py` for the rest. Keep the target's
   version for `no-source` and `duplicate`.
8. **Subtitles:** look for runtime text data first (`diff_versions.py` again). If the data is there
   but nothing shows on screen, compare the executables: the code to draw it may have been removed
   from one version only (see the example). Move only the entries that hold the text: other entries
   of the same file can be engine data that must stay the target's. Test past the first in-game
   dialogue, not just the cutscene. Burn them in with `subtitles/` only for what has none.
9. **Rebuild and verify** the image (`wit copy` + `wit verify` on Wii), then test on hardware.

## How they were validated

| Check | Result |
|---|---|
| PS2 `MV2504.SFC` decrypted vs the Wii `mv2504.sfd` | byte-identical |
| `extract_cvm.py` + cvm_tool vs files read straight from the image | 4327 / 4327 identical |
| `sfd_mux.py --test` on the 146 Wii movies | 138 bit-identical, 144 within one 90 kHz tick of DTS, audio identical in all 146 |
| `compare_movies.py` vs the decisions of the finished undub | same decision for 133 / 146. All 13 differences have one cause, explained below. |
| `swap_audio.py`, `subtitles/` and the example build vs the original scripts | identical output files |
| The Sakura Wars undub on a real Wii | boots; voices and subtitled cutscenes work. The first build froze at the first dialogue (it used the whole PS2 `firstread.bin`). Fixed and tested in Dolphin; Wii confirmation pending. |

### The 13 movies where `compare_movies.py` and the undub differ

All 13 are tutorials: mv2600, mv2602, mv2603, mv2605, mv2608, mv2611, mv2613, mv2614, mv2615, mv2616, mv2619, mv2620, mv2622. In each one, both consoles have the same MPEG-1 encode and the
same picture count, so `compare_movies.py` says `drop-in`. But the PS2 picture shows a PS2 pad and its
buttons, so the undub kept the Wii video and only swapped in the Japanese audio. This is a systematic
blind spot, not chance: the script compares streams, not pixels. `detect_burned_text.py` flags all 13
as `picture-differs` (mean PSNR under 30 dB; identical pictures score 99). The other 10 tutorials
differ in picture count, so the script already suggests `swap-audio` for them.

**Rule for other games:** run `detect_burned_text.py` on every `drop-in` before copying it. Every
mismatch in this game would have been caught that way.

## Limits

- Tested on one game. `sfd_mux.py` reproduces this game's packet layout; run `--test` on some of
  your movies before relying on it.
- Movies with burned-in subtitles were measured frame by frame but have **not been played on a
  console yet**. Their decode gives more DTS warnings than retail files (26 vs 3 in `mv1001`).
- `sfc_decrypt.py` has one confirmed password. `--find-password` should work for other games that use the
  same scheme, but none has been tried yet. Please send passwords you confirm.
- `compare_movies.py` compares streams, not pictures. Use `detect_burned_text.py` and your eyes for
  that.
- No game data is included. You need your own discs.

## Credits

- [PS2Tools](https://github.com/punk7890/PS2Tools) by punk7890: the Sakura 5 PS2 Movie Decrypter
  that `sfc_decrypt.py` is ported from (MIT).
- [cvm_tool](https://github.com/JayFoxRox/cvm_tool) by roxfan and JayFoxRox: CRI ROFS decryption.
  It is not included here: use it directly.
- [whisper.cpp](https://github.com/ggml-org/whisper.cpp): speech recognition for `subtitles/`.
- [Capstone](https://www.capstone-engine.org/): the disassembler used to compare the PS2 and Wii executables.
- Gopicolo: the original voice undub of *Sakura Wars: So Long, My Love* for Wii.

## Support

These tools took many hours of reverse engineering and testing on real hardware. If they helped your
project, you can support further work (more games, more formats) through
[GitHub Sponsors](https://github.com/sponsors/alexroses47), or with the **Sponsor** button at the top
of this page. Sharing the repository or crediting it in your undub also helps.

## License

MIT, see `LICENSE`. `sfc_decrypt.py` is derived from PS2Tools and carries its MIT notice too.
