# cri-sofdec-tools

Python tools for **undubbing the cutscenes of games that use CRI Middleware movies** (Sofdec video
with ADX audio), with a complete worked example: the Japanese-voice undub of *Sakura Wars: So Long,
My Love* for Wii, built from the PS2 Japanese-voice disc.

[Versión en español](README.es.md)

## Why cutscenes are the hard part of an undub

CRI's middleware (Sofdec for video, ADX for audio, AFS and ROFS/CVM for archives) shipped in a large
share of PS2, GameCube, Wii, Dreamcast and Xbox games. Two problems keep showing up when undubbing
them:

- **In-game voices are usually easy.** They sit in archives (often `.AFS`) that can be swapped
  whole when both versions have the same entry count.
- **Cutscene voices are not.** They are muxed inside the movie files together with the video, and
  the two versions rarely match. They may come from different platforms, be encrypted, be MPEG-2 in
  one version and MPEG-1 in the other, have re-cut scenes, or run for different lengths. A general
  tool such as ffmpeg can't simply remux them: Sofdec timestamps are irregular, so ffmpeg drops and
  duplicates frames, and the games expect CRI's exact packet layout.

The result is many undubs with Japanese voices in gameplay and English cutscenes, or with
cutscenes re-encoded at a quality loss. These tools aim at the clean option for each movie:

1. Use the source file as is when it is compatible.
2. Otherwise move only the audio into the target video, without touching a byte of the video.
3. Re-encode only when nothing else is possible.

## The tools

All are pure Python 3 with no dependencies. ffmpeg is only needed to re-encode audio or video.

| Tool | What it does | Works for |
|---|---|---|
| `compare_movies.py` | Pairs the movies of two versions and suggests, per movie, `drop-in`, `swap-audio`, `same`, `duplicate` or `no-source`. | any Sofdec game |
| `swap_audio.py` | Keeps one movie's video and puts another movie's ADX audio in it, in place. The audio is copied bit for bit when the formats match, otherwise re-encoded to fit exactly. | any Sofdec game |
| `sfd_mux.py` | Rebuilds a `.sfd` with new MPEG-1 video and/or ADX audio the way CRI's muxer lays it out, e.g. to burn in subtitles. `--test` checks it against your files. | Sofdec games with this packet layout |
| `extract_cvm.py` | Copies the CRI ROFS volumes (`*.CVM`) out of a PS2 DVD image, including layer 1 of dual-layer dumps, which normal ISO tools don't show. | PS2 games with CVM volumes |
| `sfc_decrypt.py` | Decrypts the PS2 `.SFC` movies of *Sakura Wars: So Long, My Love*. | this game (other key strings untested) |

**Opening CVM volumes.** Use [cvm_tool](https://github.com/JayFoxRox/cvm_tool):
`cvm_tool split -p <password> LAYER0.CVM layer0.iso`. This writes a plain ISO that any tool unpacks
(`bsdtar -xf layer0.iso`). On macOS cvm_tool needs a stand-in `malloc.h` (one line:
`#include <stdlib.h>`) to compile.

## Why these were ported to Python

The knowledge existed before this project. cvm_tool (C++) opened the CVM volumes, and PS2Tools
(Godot) decrypted the movies. They were built for different jobs, though:

- **They work one file at a time.** PS2Tools is a GUI app where each movie is opened by hand.
  cvm_tool needs each CVM copied out of the disc image first, and on a dual-layer disc the second
  one is invisible to normal ISO tools. *Sakura Wars* has 146 movies spread over two layers.
- **They needed extra pieces.** PS2Tools asks for a `PRIMES.TBL` file it doesn't ship. That table
  turned out to be CRI's list of 1024 primes starting at 16411, so `sfc_decrypt.py` generates it.
- **An undub is a pipeline.** Extract, decrypt, compare, choose, swap, rebuild and verify. Having
  every step in one scriptable language makes the process repeatable and lets each step check
  the previous one.

Every port was checked against a known answer before it was trusted:

| Check | Result |
|---|---|
| PS2 `MV2504.SFC` decrypted vs the Wii `mv2504.sfd` | byte-identical. Both versions share the same encode, so PS2 movies can go into the Wii game unconverted. |
| `extract_cvm.py` + cvm_tool vs the files read straight from the image | 4327 / 4327 files identical |
| `sfd_mux.py --test` (demux + remux) on the 146 Wii movies | 138 bit-identical, 144 identical within one 90 kHz tick of DTS, audio identical in 146 |
| `swap_audio.py` vs the movies in the finished undub | identical in both the direct and the re-encoded case |

## A workflow for any Sofdec undub

1. **Get both versions' files out.** For Wii, use `wit extract`. For PS2 with CVM volumes, use
   `extract_cvm.py`, then cvm_tool, then `bsdtar`.
2. **Decrypt** the movies if the source version scrambles them.
3. **Look for an identical movie in both versions.** If one exists, the two versions share the
   encode, and whole files can move between them.
4. **Compare:** `python3 -I compare_movies.py TARGET_MOVIES SOURCE_MOVIES > comparison.tsv`
5. **Review what a script can't see.** A `drop-in` movie may still show the wrong platform's
   button prompts, or text you don't want. Watch those before copying.
6. **Apply:** copy the `drop-in` files, and run `swap_audio.py TARGET.sfd SOURCE.sfd OUT.sfd` for
   the `swap-audio` ones. Keep the target's version for `no-source` and `duplicate`.
7. **Look for subtitle data before burning subtitles.** List the files that differ between the
   versions. Subtitles are often runtime text that the other version keeps with empty slots.
8. **Rebuild and verify** the image (`wit copy` + `wit verify` on Wii), then test on hardware.

## Worked example: *Sakura Wars: So Long, My Love* (Wii)

The Wii release is English-only. The PS2 release shipped a second disc with the Japanese voices
and English subtitles. Gopicolo's undub had already swapped the in-game voices (`VL0.AFS`); the
cutscenes were still in English.

| Step | What happened |
|---|---|
| Disc | PS2 DVD9 whose files live in `LAYER0.CVM` and `LAYER1.CVM`. The directory is encrypted with the password `itinenmotanai`; `LAYER1.CVM` is only reachable through layer 1's own file system. |
| Movies | 146 `.SFC` files, each 2048-byte sector scrambled (key string `hantosikurai`). |
| Shared encode | `MV2504` decrypted is byte-identical to the Wii file. |
| Voices | `VL0.AFS` and `VL1.AFS` from PS2 (same entry counts as Wii). |
| `compare_movies.py` | 92 `drop-in`, 14 `same`, 38 `swap-audio`, 1 `duplicate`, 1 `no-source` |

What was finally applied:

| Movies | Decision | Why |
|---|---|---|
| 93 | PS2 file as is | same MPEG-1 encode and picture count |
| 38 | Wii video + PS2 audio | PS2 video is MPEG-2 or cut differently |
| 13 | Wii video + PS2 audio | `drop-in` by the numbers, but these tutorials show a PS2 controller: the human review of step 5 |
| 2 | Wii as is | `mv3380` doesn't exist on PS2. PS2 `mv3320` is a copy of `mv3220`, flagged as `duplicate`, so it has no Japanese audio of its own. |

Of the 51 audio swaps, 39 were bit-for-bit copies. The other 12 were re-encoded to fit the Wii
movie's exact length, slowed by at most ×1.113 or padded with silence (41.9 dB SNR against the
decoded source).

**Subtitles.** Burning subtitles in with `sfd_mux.py` was ready as a fallback. Step 7 made it
unnecessary:

- Of all the files that differ between the PS2 disc 2 and Wii, the big one is `firstread.bin`, a
  container of 8 resources.
- Its `GSTR` table holds 437 text records. On PS2 they carry the official English subtitles for the
  Japanese-voiced scenes. On Wii the same records are there, with position and colours, but the
  text is empty.
- Replacing that one file (+11 KB) brings the official subtitles back, with no video re-encoded.

## Limits

- Tested on one game. `sfd_mux.py` reproduces the packet layout of this game's movies; run
  `--test` on a few of yours before relying on it.
- `sfc_decrypt.py` is specific to this game's scheme.
- `compare_movies.py` compares streams, not pictures. It can't tell that two videos with the same
  numbers show different things.
- No game data is included. You need your own discs.

## Credits

- [PS2Tools](https://github.com/punk7890/PS2Tools) by punk7890: the Sakura 5 PS2 Movie Decrypter
  that `sfc_decrypt.py` is ported from (MIT).
- [cvm_tool](https://github.com/JayFoxRox/cvm_tool) by roxfan and JayFoxRox: CRI ROFS decryption.
  It is not included here: use it directly.
- Gopicolo: the original voice undub of *Sakura Wars: So Long, My Love* for Wii.

## License

MIT, see `LICENSE`. `sfc_decrypt.py` is derived from PS2Tools and carries its MIT notice too.
