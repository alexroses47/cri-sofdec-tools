# cri-sofdec-tools

Herramientas en Python para **hacer undubs, subtitular y estudiar las cinemáticas de juegos que usan
vídeo de CRI Middleware** (vídeo Sofdec con audio ADX). Se crearon y validaron haciendo el undub con
voces japonesas de *Sakura Wars: So Long, My Love* para Wii, a partir del disco japonés de PS2.

[English version](README.md) · [Caso completo: Sakura Wars (Wii)](examples/sakura-wars-wii/)

[![Sponsor](https://img.shields.io/badge/Sponsor-%E2%9D%A4-db61a2?logo=githubsponsors)](https://github.com/sponsors/alexroses47)
Si estas herramientas te ahorran tiempo, puedes [apoyar el trabajo](#apoyo).

## Por qué importa

El middleware de CRI (Sofdec para vídeo, ADX para audio, AFS y ROFS/CVM para archivos) está en una
gran parte de los juegos de PS2, GameCube, Wii, Dreamcast y Xbox. Muchos de esos juegos existen en
varias versiones: japonesa y occidental, ports entre consolas, discos con voces alternativas. Un
undub devuelve las voces originales a la versión localizada, la que la gente puede jugar y leer, y así
conserva las interpretaciones originales.

Donde los undubs suelen fallar es en las cinemáticas:

- **Las voces del juego suelen ser fáciles.** Están en archivos contenedores (a menudo `.AFS`) que se
  pueden cambiar enteros si ambas versiones tienen el mismo número de entradas.
- **Las voces de las cinemáticas no.** Van mezcladas con la imagen dentro del vídeo, y las dos
  versiones casi nunca coinciden: pueden venir de consolas distintas, estar cifradas, ser MPEG-2 en
  una y MPEG-1 en otra, estar montadas distinto o durar distinto.
- **Las herramientas de vídeo generales las rompen.** Los tiempos de Sofdec son irregulares, así que
  ffmpeg descarta y duplica imágenes si los sigue. Los juegos esperan la estructura exacta de paquetes
  de CRI, y el codificador y el empaquetador oficiales de CRI vienen con su SDK de licencia.

Por eso muchos undubs tienen voces japonesas al jugar y cinemáticas en inglés, o cinemáticas
recodificadas con pérdida. Estas herramientas buscan la opción más limpia para cada vídeo:

1. Usar el archivo de la otra versión sin tocarlo cuando es compatible.
2. Si no, pasar solo el audio, sin cambiar un byte de la imagen.
3. Recodificar solo cuando no queda otra, y entonces verificar cada imagen.

## Qué hacen distinto

| Tarea | Forma habitual | Problema | Aquí |
|---|---|---|---|
| Sacar archivos de un DVD9 de PS2 con volúmenes CVM | Montar la ISO y usar cvm_tool con cada CVM | Al montarla, la capa 1 no se ve, y las posiciones se buscan a mano | `extract_cvm.py` lee el sistema de archivos de ambas capas |
| Descifrar los `.SFC` cifrados de PS2 | PS2Tools, con ventana, de a un archivo, un solo juego | Pide un `PRIMES.TBL` que no incluye y la contraseña va fija | `sfc_decrypt.py`: por línea de comandos, en lote, genera la tabla, lee directo de la ISO, acepta cualquier `--password` y puede encontrarla en el ejecutable del juego (`--find-password`) |
| Decidir qué hacer con cada vídeo | Verlos; ffprobe a mano | Lento y fácil equivocarse con más de 100 vídeos | `compare_movies.py` sugiere qué hacer con cada uno y detecta duplicados de relleno |
| Detectar texto quemado o imágenes distintas | Verlos | Es fácil perderse un cartel de dos segundos | `detect_burned_text.py` da un veredicto por vídeo con PSNR imagen a imagen |
| Cambiar el audio de un vídeo | Separar y volver a empaquetar con herramientas generales, o recodificar | Rompe los tiempos de Sofdec o pierde calidad | `swap_audio.py` escribe el ADX nuevo en su sitio: mismo tamaño, mismos tiempos y audio idéntico bit a bit si el formato coincide |
| Meter vídeo nuevo en un Sofdec | El SDK de CRI | No está al alcance de casi nadie | `sfd_mux.py` reconstruye la estructura de CRI, validado con 146 vídeos comerciales |
| Subtitular una cinemática con undub | Traducir automáticamente el audio original, o usar los tiempos del doblaje | Pierde el guion oficial o los tiempos no cuadran | `subtitles/`: el texto oficial del doblaje, con los tiempos de la voz original |
| Encontrar dónde están los datos (subtítulos, guiones) | Adivinar | No hay por dónde empezar | `diff_versions.py` lista lo que de verdad difiere entre dos versiones |
| Los subtítulos están en los datos pero el juego no muestra nada | Quemarlos en todos los vídeos | Recodifica todas las cinemáticas | Comparar los dos ejecutables: en Sakura Wars a la Wii solo le faltaba el método de dibujo, y `patch_dol.py` lo devuelve (120 bytes) |

## Las herramientas

| Herramienta | Sirve para… | Alcance |
|---|---|---|
| `diff_versions.py` | listar los archivos que difieren entre dos versiones extraídas (idénticos, mismo tamaño con contenido distinto, cambio de tamaño, solo en un lado) | cualquier juego |
| `compare_movies.py` | emparejar los vídeos de dos versiones y obtener para cada uno `drop-in`, `swap-audio`, `same`, `duplicate` o `no-source` | cualquier juego con Sofdec |
| `detect_burned_text.py` | encontrar vídeos con texto quemado en una sola versión, o con imagen distinta | cualquier juego (necesita ffmpeg) |
| `swap_audio.py` | conservar el vídeo de un archivo y ponerle el audio ADX de otro, en su sitio | cualquier juego con Sofdec |
| `sfd_mux.py` | reconstruir un `.sfd` con vídeo MPEG-1 y/o audio ADX nuevos, con la estructura de CRI | Sofdec con esta estructura (`--test` lo comprueba con los tuyos) |
| `subtitles/align.py` | sincronizar la transcripción del doblaje con las voces originales (tiempos por palabra de Whisper) | cualquier par de idiomas |
| `subtitles/burn_subs.py` | quemar esos subtítulos en un Sofdec, conservar intacto su audio y comprobar cada imagen | Sofdec + ffmpeg + whisper.cpp |
| `extract_cvm.py` | copiar los volúmenes ROFS de CRI (`*.CVM`) de una imagen de DVD de PS2, incluida la capa 1 | juegos de PS2 con volúmenes CVM |
| `sfc_decrypt.py` | descifrar vídeos `.SFC` cifrados por sectores; `--find-password` prueba cada texto del ejecutable del juego | el esquema de CRI; una contraseña confirmada por ahora (`--list-passwords`) |
| `examples/sakura-wars-wii/` | el undub completo de un juego, más `gfrd_dump.py` para su contenedor de subtítulos y `patch_dol.py`, que hace que la Wii dibuje los subtítulos de las cinemáticas | este juego |

Solo Python 3, sin paquetes, salvo donde se indica. ffmpeg hace falta para recodificar o comparar
imágenes. Las herramientas de `subtitles/` necesitan whisper.cpp y Pillow (las instala
`subtitles/setup.sh`).

**Abrir los CVM.** Usa [cvm_tool](https://github.com/JayFoxRox/cvm_tool). No se incluye, ni tampoco
el port a Python que se hizo para este proyecto: el README de cvm_tool dice que el código de roxfan no
tiene licencia («asumir todos los derechos reservados»), así que un port derivado de él no se puede
publicar, y menos con licencia MIT. Nada de este repositorio deriva de cvm_tool. `extract_cvm.py` solo
lee los directorios ISO 9660 estándar del DVD para copiar los `.CVM`, y no descifra nada. La contraseña
del CVM también es un texto plano. En Sakura Wars, `itinenmotanai` está junto a `cdrom0:\MODULE\` en
el ejecutable.

`cvm_tool split -p <contraseña> LAYER0.CVM layer0.iso` genera una ISO normal que cualquier
herramienta descomprime (`bsdtar -xf layer0.iso`). En macOS se compila con un `malloc.h` de reemplazo
que tenga una sola línea, `#include <stdlib.h>`:
`clang++ -O2 -I<carpeta con malloc.h> -D_FILE_OFFSET_BITS=64 -D_fseeki64=fseeko -D_ftelli64=ftello -D__int64=off_t *.cpp -o cvm_tool`.

## Casos de uso

- **Undub dentro de la misma consola** (por ejemplo, la versión estadounidense y la japonesa del mismo
  juego). Casi todo saldrá `drop-in` o `same`, y algún `swap-audio` donde se editaron logos o textos en
  la imagen.
- **Undub entre consolas** (por ejemplo, voces japonesas de un disco de PS2 en una versión de Wii, como
  en el ejemplo). Primero comprueba si comparten codificación. Espera `swap-audio` donde cambien el
  códec o el montaje.
- **Cambiar solo el audio** cuando la imagen de destino debe quedarse: carteles traducidos, los botones
  de la consola correcta, otro logo.
- **Subtítulos para cinemáticas con undub** cuando el juego no tiene datos de subtítulos para ellas: el
  guion oficial del doblaje con los tiempos de las voces originales.
- **Traducciones de fans** que necesitan vídeo nuevo, como letras de canciones o carteles quemados
  traducidos: recodificar y reconstruir con `sfd_mux.py`.
- **Investigar antes de todo eso**: qué archivos cambian entre versiones, dónde está el texto, qué
  vídeos son de relleno.

## Ejemplos

Todas las salidas son reales, de *Sakura Wars: So Long, My Love* (destino: Wii; origen: disco 2 de
PS2).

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

`mv2600` es un tutorial cuya versión de PS2 muestra el mando de PS2: se conserva el vídeo de Wii y solo
se cambia el audio. `mv0000` es el opening, donde las dos versiones muestran un cartel distinto durante
algo más de un segundo.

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

## Pasos para cualquier undub con Sofdec

1. **Extrae ambas versiones.** En Wii, con `wit extract`. En PS2 con volúmenes CVM, con
   `extract_cvm.py`, luego cvm_tool y luego `bsdtar`.
2. **Mira qué difiere:** `diff_versions.py`.
3. **Descifra** los vídeos si la versión de origen los cifra.
4. **Busca un vídeo idéntico en ambas versiones.** Si lo hay, comparten codificación y se pueden pasar
   archivos enteros.
5. **Compara** con `compare_movies.py` y revisa las imágenes con `detect_burned_text.py`.
6. **Revisa a ojo** lo marcado: `picture-differs`, `text-in-band`, `duplicate`.
7. **Aplica:** copia los `drop-in` y usa `swap_audio.py` para el resto. En `no-source` y `duplicate`,
   deja la versión de destino.
8. **Subtítulos:** busca primero si existen como datos de texto (`diff_versions.py` otra vez). Si los
   datos están pero no sale nada en pantalla, compara los ejecutables: puede que solo una versión haya
   perdido el código que los dibuja (ver el ejemplo). Trae solo las entradas que contienen el texto:
   otras entradas del mismo archivo pueden ser datos del motor que deben quedarse como en el destino.
   Prueba más allá del primer diálogo del juego, no solo la cinemática. Quémalos con `subtitles/` solo
   donde no los haya.
9. **Reconstruye y verifica** la imagen (`wit copy` + `wit verify` en Wii) y prueba en la consola.

## Cómo se validaron

| Comprobación | Resultado |
|---|---|
| `MV2504.SFC` de PS2 descifrado frente a `mv2504.sfd` de Wii | idénticos byte a byte |
| `extract_cvm.py` + cvm_tool frente a los archivos leídos directo de la imagen | 4327 / 4327 idénticos |
| `sfd_mux.py --test` con los 146 vídeos de Wii | 138 idénticos bit a bit, 144 salvo un tic de reloj de 90 kHz en el DTS, audio idéntico en los 146 |
| `compare_movies.py` frente a las decisiones del undub terminado | misma decisión en 133 de 146. Las 13 diferencias tienen una sola causa, explicada abajo. |
| `swap_audio.py`, `subtitles/` y el build de ejemplo frente a los scripts originales | archivos de salida idénticos |
| El undub de Sakura Wars en una Wii real | arranca; funcionan las voces y las cinemáticas subtituladas. La primera build se colgaba en el primer diálogo (usaba el `firstread.bin` de PS2 entero). Corregido y probado en Dolphin; falta confirmarlo en la Wii. |

### Los 13 vídeos en que `compare_movies.py` y el undub no coinciden

Los 13 son tutoriales: mv2600, mv2602, mv2603, mv2605, mv2608, mv2611, mv2613, mv2614, mv2615, mv2616, mv2619, mv2620, mv2622. En cada uno, las dos consolas tienen la misma codificación MPEG-1 y
el mismo número de imágenes, así que `compare_movies.py` dice `drop-in`. Pero la imagen de PS2 muestra
el mando de PS2 y sus botones, así que el undub conservó el vídeo de Wii y solo puso el audio japonés.
Es un punto ciego sistemático, no casualidad: el script compara flujos, no píxeles.
`detect_burned_text.py` marca los 13 como `picture-differs` (PSNR medio por debajo de 30 dB; imágenes
idénticas dan 99). Los otros 10 tutoriales tienen distinto número de imágenes, y para ellos el script
ya sugiere `swap-audio`.

**Regla para otros juegos:** pasa `detect_burned_text.py` por cada `drop-in` antes de copiarlo. Así se
habría detectado cada discrepancia de este juego.

## Límites

- Probado con un solo juego. `sfd_mux.py` reproduce la estructura de paquetes de este juego; ejecuta
  `--test` con algunos de tus vídeos antes de confiar en él.
- Los vídeos con subtítulos quemados se midieron imagen a imagen, pero **todavía no se han reproducido
  en una consola**. Al decodificarlos salen más avisos de DTS que con los originales (26 frente a 3 en
  `mv1001`).
- `sfc_decrypt.py` tiene una contraseña confirmada. `--find-password` debería servir para otros juegos que
  usen el mismo esquema, pero aún no se ha probado con ninguno. Envía las contraseñas que confirmes.
- `compare_movies.py` compara flujos de datos, no imágenes. Para eso están `detect_burned_text.py` y tus
  ojos.
- No incluye datos de ningún juego. Necesitas tus propios discos.

## Créditos

- [PS2Tools](https://github.com/punk7890/PS2Tools) de punk7890: el Sakura 5 PS2 Movie Decrypter, del que
  se portó `sfc_decrypt.py` (MIT).
- [cvm_tool](https://github.com/JayFoxRox/cvm_tool) de roxfan y JayFoxRox: el descifrado de ROFS de CRI.
  No se incluye aquí: úsalo directamente.
- [whisper.cpp](https://github.com/ggml-org/whisper.cpp): el reconocimiento de voz de `subtitles/`.
- [Capstone](https://www.capstone-engine.org/): el desensamblador con el que se compararon los ejecutables de PS2 y Wii.
- Gopicolo: el undub original de las voces de *Sakura Wars: So Long, My Love* para Wii.

## Apoyo

Estas herramientas llevaron muchas horas de ingeniería inversa y de pruebas en consola real. Si te
sirvieron, puedes apoyar el trabajo futuro (más juegos, más formatos) con
[GitHub Sponsors](https://github.com/sponsors/alexroses47) o con el botón **Sponsor** de arriba de esta
página. Compartir el repositorio o mencionarlo en tu undub también ayuda.

## Licencia

MIT, ver `LICENSE`. `sfc_decrypt.py` deriva de PS2Tools y lleva también su aviso MIT.
