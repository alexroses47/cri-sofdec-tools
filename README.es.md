# cri-sofdec-tools

Herramientas en Python para **hacer el undub de las cinemáticas de juegos que usan vídeo de CRI
Middleware** (vídeo Sofdec con audio ADX). Incluye un caso completo como ejemplo: el undub con voces
japonesas de *Sakura Wars: So Long, My Love* para Wii, hecho a partir del disco japonés de PS2.

[English version](README.md)

## Por qué las cinemáticas son lo difícil de un undub

El middleware de CRI (Sofdec para vídeo, ADX para audio, AFS y ROFS/CVM para archivos) está en una
gran parte de los juegos de PS2, GameCube, Wii, Dreamcast y Xbox. Al hacer undubs de esos juegos se
repiten dos problemas:

- **Las voces del juego suelen ser fáciles.** Están en archivos contenedores (a menudo `.AFS`) que
  se pueden cambiar enteros si ambas versiones tienen el mismo número de entradas.
- **Las voces de las cinemáticas no.** Van mezcladas dentro del archivo de vídeo, y las dos versiones
  casi nunca coinciden: pueden venir de consolas distintas, estar cifradas, ser MPEG-2 en una y MPEG-1
  en otra, tener escenas recortadas o durar distinto. Una herramienta general como ffmpeg no sirve
  para volver a empaquetarlas: los tiempos de Sofdec son irregulares, así que ffmpeg descarta y
  duplica imágenes, y los juegos esperan la estructura exacta de paquetes de CRI.

Por eso muchos undubs tienen voces japonesas al jugar y cinemáticas en inglés, o cinemáticas
recodificadas con pérdida de calidad. Estas herramientas buscan la opción limpia para cada vídeo:

1. Usar el archivo de la otra versión tal cual cuando es compatible.
2. Si no, pasar solo el audio al vídeo de destino, sin tocar un byte de la imagen.
3. Recodificar solo cuando no queda otra.

## Las herramientas

Todas son Python 3 puro, sin dependencias. ffmpeg solo hace falta para recodificar audio o vídeo.

| Herramienta | Qué hace | Sirve para |
|---|---|---|
| `compare_movies.py` | Empareja los vídeos de dos versiones y sugiere qué hacer con cada uno: `drop-in` (usar tal cual), `swap-audio` (cambiar el audio), `same`, `duplicate` o `no-source`. | cualquier juego con Sofdec |
| `swap_audio.py` | Conserva el vídeo de un archivo y le pone el audio ADX de otro, en el sitio. Copia el audio bit a bit si el formato coincide; si no, lo recodifica ajustado exactamente. | cualquier juego con Sofdec |
| `sfd_mux.py` | Reconstruye un `.sfd` con vídeo MPEG-1 y/o audio ADX nuevos, con la misma estructura que el empaquetador de CRI (por ejemplo, para quemar subtítulos). `--test` lo comprueba con tus archivos. | juegos Sofdec con esta estructura de paquetes |
| `extract_cvm.py` | Copia los volúmenes ROFS de CRI (`*.CVM`) de una imagen de DVD de PS2, incluida la capa 1 de los discos de doble capa, que las herramientas ISO normales no muestran. | juegos de PS2 con volúmenes CVM |
| `sfc_decrypt.py` | Descifra los vídeos `.SFC` de PS2 de *Sakura Wars: So Long, My Love*. | este juego (no probado con otras claves) |

**Abrir los CVM.** Usa [cvm_tool](https://github.com/JayFoxRox/cvm_tool):
`cvm_tool split -p <contraseña> LAYER0.CVM layer0.iso`. Esto genera una ISO normal que cualquier
herramienta descomprime (`bsdtar -xf layer0.iso`). En macOS, para compilarlo hace falta un `malloc.h`
de reemplazo con una sola línea: `#include <stdlib.h>`.

## Por qué se portaron a Python

El conocimiento ya existía antes de este proyecto: cvm_tool (C++) abría los CVM y PS2Tools (Godot)
descifraba los vídeos. Pero estaban hechas para otro uso:

- **Trabajan de a un archivo.** PS2Tools es un programa con ventana donde cada vídeo se abre a mano.
  cvm_tool necesita que cada CVM se copie antes fuera de la imagen del disco, y en un disco de doble
  capa el segundo no aparece con las herramientas ISO normales. *Sakura Wars* tiene 146 vídeos
  repartidos en dos capas.
- **Les faltaban piezas.** PS2Tools pide un `PRIMES.TBL` que no incluye. Resultó ser la lista de
  1024 números primos de CRI a partir del 16411, así que `sfc_decrypt.py` la genera.
- **Un undub es una cadena de pasos:** extraer, descifrar, comparar, decidir, cambiar, reconstruir y
  verificar. Con todos los pasos en un mismo lenguaje que se puede automatizar, el proceso se repite
  igual cada vez y cada paso comprueba el anterior.

Cada port se comprobó contra un resultado conocido antes de confiar en él:

| Comprobación | Resultado |
|---|---|
| `MV2504.SFC` de PS2 descifrado frente a `mv2504.sfd` de Wii | idénticos byte a byte. Ambas versiones comparten la codificación, así que los vídeos de PS2 entran en la Wii sin convertir. |
| `extract_cvm.py` + cvm_tool frente a los archivos leídos directo de la imagen | 4327 / 4327 archivos idénticos |
| `sfd_mux.py --test` (desarmar y rearmar) con los 146 vídeos de Wii | 138 idénticos bit a bit, 144 idénticos salvo un tic de reloj de 90 kHz en el DTS, audio idéntico en los 146 |
| `swap_audio.py` frente a los vídeos del undub terminado | idénticos tanto en el caso de copia directa como en el recodificado |

## Pasos para cualquier undub con Sofdec

1. **Saca los archivos de ambas versiones.** En Wii, con `wit extract`. En PS2 con volúmenes CVM, con
   `extract_cvm.py`, luego cvm_tool y luego `bsdtar`.
2. **Descifra** los vídeos si la versión de origen los cifra.
3. **Busca un vídeo idéntico en las dos versiones.** Si lo hay, comparten codificación y se pueden
   pasar archivos enteros de una a otra.
4. **Compara:** `python3 -I compare_movies.py VIDEOS_DESTINO VIDEOS_ORIGEN > comparacion.tsv`
5. **Revisa lo que un script no ve.** Un vídeo `drop-in` puede mostrar los botones de otra consola o
   textos que no quieres. Míralos antes de copiarlos.
6. **Aplica:** copia los `drop-in`, y para los `swap-audio` ejecuta
   `swap_audio.py DESTINO.sfd ORIGEN.sfd SALIDA.sfd`. En los `no-source` y `duplicate`, deja el de
   destino.
7. **Antes de quemar subtítulos, busca si existen como datos.** Lista los archivos que difieren entre
   versiones. Los subtítulos suelen ser texto que el juego dibuja, y la otra versión a veces conserva
   los huecos vacíos.
8. **Reconstruye y verifica** la imagen (`wit copy` + `wit verify` en Wii) y prueba en la consola.

## Caso real: *Sakura Wars: So Long, My Love* (Wii)

La versión de Wii solo trae inglés. La de PS2 traía un segundo disco con las voces japonesas y
subtítulos en inglés. El undub de Gopicolo ya cambiaba las voces del juego (`VL0.AFS`), pero las
cinemáticas seguían en inglés.

| Paso | Qué pasó |
|---|---|
| Disco | DVD9 de PS2 con sus archivos dentro de `LAYER0.CVM` y `LAYER1.CVM`. El índice está cifrado con la contraseña `itinenmotanai`; a `LAYER1.CVM` solo se llega por el sistema de archivos propio de la capa 1. |
| Vídeos | 146 archivos `.SFC`, cada sector de 2048 bytes cifrado (clave `hantosikurai`). |
| Codificación compartida | `MV2504` descifrado es idéntico byte a byte al de Wii. |
| Voces | `VL0.AFS` y `VL1.AFS` de PS2 (mismo número de entradas que en Wii). |
| `compare_movies.py` | 92 `drop-in`, 14 `same`, 38 `swap-audio`, 1 `duplicate`, 1 `no-source` |

Lo que se aplicó al final:

| Vídeos | Decisión | Por qué |
|---|---|---|
| 93 | archivo de PS2 tal cual | misma codificación MPEG-1 y mismo número de imágenes |
| 38 | vídeo de Wii + audio de PS2 | el vídeo de PS2 es MPEG-2 o está montado distinto |
| 13 | vídeo de Wii + audio de PS2 | por números eran `drop-in`, pero son tutoriales que muestran el mando de PS2: la revisión humana del paso 5 |
| 2 | Wii tal cual | `mv3380` no existe en PS2. El `mv3320` de PS2 es una copia de `mv3220`, marcado como `duplicate`, así que no tiene audio japonés propio. |

De los 51 cambios de audio, 39 fueron copias bit a bit. Los otros 12 se recodificaron para durar
exactamente lo mismo que el vídeo de Wii: se aceleraron como mucho ×1,113 o se rellenaron con
silencio (41,9 dB de SNR frente al original decodificado).

**Subtítulos.** Quemarlos en la imagen con `sfd_mux.py` estaba listo como plan B. El paso 7 lo hizo
innecesario:

- De todos los archivos que difieren entre el disco 2 de PS2 y la Wii, el importante es
  `firstread.bin`, un contenedor de 8 recursos.
- Su tabla `GSTR` tiene 437 registros de texto. En PS2 traen los subtítulos oficiales en inglés de las
  escenas con voz japonesa. En Wii están los mismos registros, con posición y colores, pero con el
  texto vacío.
- Cambiar ese único archivo (+11 KB) recupera los subtítulos oficiales sin recodificar ningún vídeo.

## Límites

- Probado con un solo juego. `sfd_mux.py` reproduce la estructura de paquetes de los vídeos de este
  juego; ejecuta `--test` con algunos de los tuyos antes de confiar en él.
- `sfc_decrypt.py` es específico del cifrado de este juego.
- `compare_movies.py` compara flujos de datos, no imágenes. No puede saber que dos vídeos con los
  mismos números muestran cosas distintas.
- No incluye datos de ningún juego. Necesitas tus propios discos.

## Créditos

- [PS2Tools](https://github.com/punk7890/PS2Tools) de punk7890: el Sakura 5 PS2 Movie Decrypter, del
  que se portó `sfc_decrypt.py` (MIT).
- [cvm_tool](https://github.com/JayFoxRox/cvm_tool) de roxfan y JayFoxRox: el descifrado de ROFS de
  CRI. No se incluye aquí: úsalo directamente.
- Gopicolo: el undub original de las voces de *Sakura Wars: So Long, My Love* para Wii.

## Licencia

MIT, ver `LICENSE`. `sfc_decrypt.py` deriva de PS2Tools y lleva también su aviso MIT.
