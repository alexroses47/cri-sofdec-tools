# Worked example: *Sakura Wars: So Long, My Love* (Wii) with Japanese voices

The Wii release (SAKENS) is English-only. The PS2 release shipped a second disc with the Japanese
voices and English subtitles. Gopicolo's undub had already swapped the in-game voices
(`VL0.AFS`), but the cutscenes were still in English. This folder shows how the tools in this
repository took the rest of the way, and contains the game-specific scripts:

- `build_undub.py` applies the whole undub to an extracted copy of the Wii game.
- `gfrd_dump.py` inspects `firstread.bin`, the container where the subtitles were found.
- `patch_dol.py` makes the Wii game draw those subtitles in the cutscenes (see below).

You need your own copies of both games: the Wii disc, and the PS2 "Disc 2 (Japanese Voice Over)".

## What was found

| Question | Answer | Tool |
|---|---|---|
| Where are the PS2 files? | In `LAYER0.CVM` and `LAYER1.CVM`, CRI ROFS volumes whose directory is encrypted (password `itinenmotanai`). `LAYER1.CVM` is only visible through layer 1's own file system. | `extract_cvm.py`, cvm_tool |
| Can PS2 movies go into the Wii game? | Yes. Once decrypted (key string `hantosikurai`), `MV2504` is byte-identical to the Wii file, so both share the same Sofdec encode. | `sfc_decrypt.py` |
| What to do with each of the 146 movies? | 92 `drop-in`, 14 `same`, 38 `swap-audio`, 1 `duplicate` (`mv3320`), 1 `no-source` (`mv3380`) | `compare_movies.py` |
| Anything the numbers don't show? | 13 `drop-in` tutorials (`mv26xx`) show a PS2 controller: `picture-differs`. They keep the Wii video and get the Japanese audio. | `detect_burned_text.py` |
| Where are the subtitles? | `firstread.bin`, entry `GSTR`: 437 text records. On PS2 they hold the English subtitles; on Wii the same records have empty text. Only `GSTR` and `MGRT` differ. | `diff_versions.py`, `gfrd_dump.py` |
| Can the whole PS2 `firstread.bin` be used? | No. The first Wii test with it froze at the first dialogue after the opening scene. In Dolphin, the game's log showed `(MFCR)/Not Face File` and the portrait was empty. With the Wii file and only `GSTR` from PS2, the dialogue, the portraits and the subtitles all work. The PS2 `MGRT` is engine data that must stay Wii's, not an index of the subtitles. | Dolphin (game log + screenshots), `gfrd_dump.py splice` |
| Why doesn't the Wii show them with the PS2 file? | Tested on a Wii: the game ran fine but the cutscenes had no text. The Wii executable still reads, times and builds each subtitle. Only the draw method of that object was emptied (a bare `blr`). The PS2 executable still has it, so it was rebuilt from the Wii's own drawing functions. | capstone (disassembler), `patch_dol.py` |

The result: 93 movies taken from PS2 as they are, and 51 with Wii video plus Japanese audio (39
bit-for-bit copies, 12 re-encoded to fit, at most ×1.113 faster or padded with silence). Two keep
the Wii version. Both voice archives come from PS2. The official subtitles come back by
moving one entry (`GSTR`) of `firstread.bin` and changing 120 bytes of `main.dol`. No video was re-encoded.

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

# 4. apply the undub (voices, 146 movies, subtitles + main.dol patch) and write work/manifest.tsv
python3 -I build_undub.py --wii wii --ps2 ps2 --work work
#   --no-subtitles leaves firstread.bin and main.dol alone

# 5. rebuild and verify (split for FAT32 drives, USB Loader GX layout)
mkdir -p "wbfs/Sakura Wars So Long My Love Undub [SAKENS]"
wit copy wii "wbfs/Sakura Wars So Long My Love Undub [SAKENS]/SAKENS.wbfs" --split
wit verify "wbfs/Sakura Wars So Long My Love Undub [SAKENS]/SAKENS.wbfs"
```

The build was checked end to end: starting from a fresh extraction, `build_undub.py` reproduces
every file of the hand-made undub byte for byte.

## How the missing draw method was found

This is the general lesson for undubs: **if the text data is there but nothing shows, compare the
executables, not just the data.**

1. The PS2 and Wii executables carry the same module, recognizable by its strings (`Movie Full`,
   `VibStream`, `movieId`, `Frame`, `Text`). The code that uses those strings is the same in both.
2. That module's object has the same vtable layout on both consoles. On PS2, slot 7 points to a
   routine that draws the text object over the movie. On Wii, it points to a bare `blr`.
3. The PS2 routine calls four functions. Their Wii counterparts were found by pairing the
   functions around them by call count (for example 33 and 32 callers, 16 and 13), and by a Wii
   draw site that already uses the same sequence (`0x8006afc8`).
4. The routine is written into zero padding of the `.init` section, and the vtable slot is pointed
   at it. `patch_dol.py` checks every byte it relies on before changing anything.

`patch_dol.py` only accepts the original SAKENS `main.dol` (SHA-1 `bcac2ab2…`) and produces
`7001edcd…`. To use it on its own:

```sh
python3 -I patch_dol.py wii/sys/main.dol main.patched.dol && mv main.patched.dol wii/sys/main.dol
```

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

- **Tested on a real Wii:** the patched `main.dol` draws the official English subtitles over the
  Japanese voices in the cutscenes.
- **Fixed after that test:** the first build used the whole PS2 `firstread.bin` and froze at the
  first dialogue. Now only `GSTR` comes from PS2. Tested in Dolphin up to the meeting with the uncle
  (scene change, portraits, dialogue choice). Confirmation on the Wii is pending.
- **Tested:** the build reproduces the hand-made undub byte for byte, and every image passed
  `wit verify`.

---

### Resumen en español

Este ejemplo aplica el undub completo de *Sakura Wars: So Long, My Love* para Wii:

- **Voces:** `VL0.AFS` y `VL1.AFS` del disco 2 de PS2.
- **Cinemáticas:** 146 vídeos. 93 van tal cual de PS2, 51 usan el vídeo de Wii con el audio japonés y
  2 se quedan como en Wii.
- **Subtítulos oficiales:** la entrada `GSTR` de `firstread.bin` de PS2, cuyos 437 textos están vacíos en
  Wii. Solo esa entrada: con el archivo de PS2 entero el juego se cuelga en el primer diálogo, porque la
  entrada `MGRT` tiene que ser la de Wii.
- **`main.dol`:** el juego de Wii lee esos subtítulos pero no los dibuja, porque su método de dibujo
  quedó vacío. `patch_dol.py` lo reconstruye con las funciones de la propia Wii (120 bytes).

Los pasos de arriba son los mismos. `build_undub.py` guarda cada archivo original de Wii en
`work/wii-original/` antes de cambiarlo. Desde una extracción limpia reproduce el undub hecho a mano
byte a byte. **Probado en una Wii real:** las cinemáticas muestran los subtítulos. El cuelgue del primer
diálogo se corrigió después y se probó en Dolphin; falta confirmarlo en la Wii.

---

If this helped you, you can support the work through
[GitHub Sponsors](https://github.com/sponsors/alexroses47). / Si te sirvió, puedes apoyar el trabajo
en [GitHub Sponsors](https://github.com/sponsors/alexroses47).
