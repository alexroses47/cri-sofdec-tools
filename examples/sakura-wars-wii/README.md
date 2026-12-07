# Worked example: *Sakura Wars: So Long, My Love* (Wii) with Japanese voices

The Wii release (SAKENS) is English-only. The PS2 release shipped a second disc with the Japanese
voices and English subtitles. Gopicolo's undub had already swapped the in-game voices
(`VL0.AFS`), but the cutscenes were still in English. This folder shows how the tools in this
repository took the rest of the way, and contains the two game-specific scripts:

- `build_undub.py` applies the whole undub to an extracted copy of the Wii game.
- `gfrd_dump.py` inspects `firstread.bin`, the container where the subtitles were found.

You need your own copies of both games: the Wii disc, and the PS2 "Disc 2 (Japanese Voice Over)".

## What was found

| Question | Answer | Tool |
|---|---|---|
| Where are the PS2 files? | In `LAYER0.CVM` and `LAYER1.CVM`, CRI ROFS volumes whose directory is encrypted (password `itinenmotanai`). `LAYER1.CVM` is only visible through layer 1's own file system. | `extract_cvm.py`, cvm_tool |
| Can PS2 movies go into the Wii game? | Yes. Once decrypted (key string `hantosikurai`), `MV2504` is byte-identical to the Wii file, so both share the same Sofdec encode. | `sfc_decrypt.py` |
| What to do with each of the 146 movies? | 92 `drop-in`, 14 `same`, 38 `swap-audio`, 1 `duplicate` (`mv3320`), 1 `no-source` (`mv3380`) | `compare_movies.py` |
| Anything the numbers don't show? | 13 `drop-in` tutorials (`mv26xx`) show a PS2 controller: `picture-differs`. They keep the Wii video and get the Japanese audio. | `detect_burned_text.py` |
| Where are the subtitles? | `firstread.bin`, entry `GSTR`: 437 text records. On PS2 they hold the English subtitles; on Wii the same records have empty text. Only `GSTR` and its index `MGRT` differ. | `diff_versions.py`, `gfrd_dump.py` |

The result: 93 movies taken from PS2 as they are, and 51 with Wii video plus Japanese audio (39
bit-for-bit copies, 12 re-encoded to fit, at most ×1.113 faster or padded with silence). Two keep
the Wii version. Both voice archives come from PS2, and the official subtitles come back by
replacing one 680 KB file. No video was re-encoded.

## Steps

The commands assume this repository in `$R`, the Wii image `SAKENS.wbfs`, and the PS2 disc 2 image
`disc2.iso`. [wit](https://wit.wiimm.de/) handles the Wii side. Always work on a copy: the script
changes the extracted Wii folder in place, keeping each original under `work/wii-original/`.

```sh
# 1. Wii: extract the data partition
wit extract --psel data SAKENS.wbfs wii

# 2. PS2: copy the CVM volumes out of both layers, decrypt their directories, unpack them
python3 -I $R/extract_cvm.py disc2.iso cvm
for L in LAYER0 LAYER1; do
  cvm_tool split -p itinenmotanai cvm/$L.CVM cvm/$L.iso
  mkdir -p ps2/$L && bsdtar -xf cvm/$L.iso -C ps2/$L
done

# 3. (optional) look before changing anything
python3 -I $R/diff_versions.py wii/files ps2 > diff.tsv
python3 -I gfrd_dump.py diff wii/files/DISK1/firstread.bin ps2/LAYER0/FIRSTREAD.BIN

# 4. apply the undub (voices, 146 movies, subtitles) and write work/manifest.tsv
python3 -I build_undub.py --wii wii --ps2 ps2 --work work
#   --no-subtitles leaves firstread.bin alone

# 5. rebuild and verify (split for FAT32 drives, USB Loader GX layout)
mkdir -p "wbfs/Sakura Wars So Long My Love Undub [SAKENS]"
wit copy wii "wbfs/Sakura Wars So Long My Love Undub [SAKENS]/SAKENS.wbfs" --split
wit verify "wbfs/Sakura Wars So Long My Love Undub [SAKENS]/SAKENS.wbfs"
```

The build was checked end to end: starting from a fresh extraction, `build_undub.py` reproduces
every file of the hand-made undub byte for byte.

## If some scene needs burned-in subtitles

The `GSTR` subtitles are the official ones. If a Japanese-voiced scene turns out not to be covered
by them, `subtitles/burn_subs.py` can burn the dub's text in, timed to the Japanese voice:

```sh
$R/subtitles/setup.sh
$R/subtitles/.venv/bin/python $R/subtitles/burn_subs.py \
    --dub work/wii-original/files/DISK1/MOVIE/mv1001.sfd \
    --movie wii/files/DISK1/MOVIE/mv1001.sfd --out mv1001.sfd --work subs/mv1001
```

Review `subs/mv1001/final.srt`, fix it if needed, and run again with `--srt` to skip the
transcription. Then copy the result over the movie and rebuild.

## Status

- **Tested:** the build reproduces the hand-made undub byte for byte, and every image passed
  `wit verify`.
- **Not yet tested on a Wii:** whether the game draws the ported `GSTR` subtitles and boots with the
  larger `firstread.bin`.

---

### Resumen en español

Este ejemplo aplica el undub completo de *Sakura Wars: So Long, My Love* para Wii:

- **Voces:** `VL0.AFS` y `VL1.AFS` del disco 2 de PS2.
- **Cinemáticas:** 146 vídeos. 93 van tal cual de PS2, 51 usan el vídeo de Wii con el audio japonés y
  2 se quedan como en Wii.
- **Subtítulos oficiales:** salen de `firstread.bin` de PS2, cuyos 437 textos están vacíos en Wii.

Los pasos de arriba son los mismos. `build_undub.py` guarda cada archivo original de Wii en
`work/wii-original/` antes de cambiarlo. Desde una extracción limpia reproduce el undub hecho a mano
byte a byte. Falta probar en una Wii real que el juego muestre esos subtítulos.
