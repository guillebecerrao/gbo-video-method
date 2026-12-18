# Convención de nombres

Decidida por el creador (2026-11-22) para que Frameback encuentre proyectos y versiones sin adivinar. Es convención
de archivos: sin Frameback instalado no cambia nada del flujo. La norma es Frameback `docs/PROTOCOL.md` §9.3
(`ASSET_NAME_RE` / `parseAssetName` en `src/core/project.ts`); la regex de abajo la replica para poder comprobar
nombres. Si alguna vez difieren, **manda §9.3**.

## Carpeta de proyecto

`AAAA-MM-DD_topico_situacion/`
- **Fecha de grabación** (no de edición ni de publicación). Si aún no se graba, la prevista. Si la grabación cambia
  de día, se renombra la carpeta al ingerir el material, **solo antes de la primera entrega**; después no se toca.
- **Tópico amplio**, pocos y estables: `ia`, `marca-personal`, `builderia`…
- **Situación**: 2–4 palabras de qué pasó o de qué trata: `charla-agentes`, `ministra-ciencia-evento`.
- Ej.: `2026-11-20_ia_charla-agentes/`

## Carpeta de pieza

Cada archivo entregado vive en la carpeta de **su pieza**: `entregas/<pieza>/`, donde `<pieza>` es la parte de pieza
del nombre (`reel`, `yt`, `feed` o `<formato>-<N>-<slug>`). **Siempre**, también cuando el proyecto tiene una sola pieza
(`entregas/reel/`). Ahí va el video; los assets de publicación van **una carpeta por artefacto** en
`entregas/<pieza>/publicacion/<artefacto>/` (`cover-9x16/`, `cover-4x5/`, `thumb-16x9/`, `post/`; PROTOCOL §9.2, §10.1,
BL-104). Las versiones previas del video, en `entregas/<pieza>/anteriores/`; las de cada asset, en
`entregas/<pieza>/anteriores/publicacion/<artefacto>/` (el mismo árbol, nunca planas en `anteriores/`). Lo aprobado lo
copia Frameback a `final/<pieza>/` (video y assets juntos); gbo-video nunca escribe ahí. Un archivo de otra pieza dentro
de una carpeta de pieza, o de otro artefacto dentro de `publicacion/<artefacto>/`, Frameback lo lista como sin
clasificar; los sueltos en `entregas/` solo se leen como legado del layout plano de 0.4.x, y los assets sueltos en
`entregas/<pieza>/` (como los dejaba 0.6.0) como legado de antes de BL-104 (no se migran; BL-106 de Frameback). Los
**nombres no cambian**, solo las carpetas. Las piezas se declaran en `proyecto.json` (`pieces: [{"id": …}]`, en el
orden del proyecto). Ej.: `entregas/yt/ia_charla_yt_v03.mp4`,
`entregas/reel-1-hook/publicacion/cover-9x16/ia_charla_reel-1-hook_cover-9x16_b_v01.jpg`.

## Archivos

```
<topico>_<situacion>_<formato>[_<ratio>|_<artefacto>][_<variante>]_<vNN|final>.<ext>
```
- **Sin fecha** (la fecha ya está en la carpeta).
- **Partes**: minúsculas, sin tildes ni ñ; `-` dentro de cada parte, `_` solo entre partes.
- **formato** ∈ `reel` | `yt` | `feed`. Una sola pieza de ese formato: `reel` a secas. Varias piezas del mismo
  formato: **todas**, también la primera, llevan `<formato>-<N>-<slug>`, con número **y** slug, numeradas desde 1
  (`reel-1-hook`, `reel-2-backstage`). `reel-2` sin slug y `reel-0-x` son inválidos.
- **ratio** (opcional, solo el video; BL-011, Frameback BL-109): `9x16` | `4x5` | `16x9` | `1x1`, justo después de la
  pieza: `ia_charla-agentes_reel_9x16_v04.mp4`. Lo llevan **solo el video y sus sidecars de mismo stem**; un asset
  nunca (su artefacto ya dice el formato): un nombre con ratio **y** artefacto es inválido (`ratio_with_artifact`).
  Los renders (`gbo_render.py`, `reel_render.py`) escriben el ratio de su **tamaño real** de salida (tolerancia 2 %:
  un preview de 540x960 es `9x16`, 1080x1350 es `4x5`): con `-o …_reel_v04.mp4` escriben `…_reel_9x16_v04.mp4`, y se
  niegan si el `-o` declara otro ratio. Si el tamaño no calza con ninguno, el nombre va sin ratio y avisan. Los nombres
  sin ratio (todos los de antes) **siguen siendo válidos**; ahí Frameback usa el ratio medido. **Una pieza, un ratio**:
  dos ratios a la vez son dos piezas (`reel` en 9x16 y `feed` en 4x5); si cambia entre versiones, `deliver.py` solo
  avisa. El final **conserva el ratio** (`…_reel_9x16_v04.mp4` → `…_reel_9x16_final.mp4`). La portada del video la
  elige su tamaño medido, no el nombre (`references/frameback.md` § Portada en el video).
- **artefacto** (opcional; sin él, es el video): `cover-9x16` | `cover-4x5` | `thumb-16x9` | `post`. Cada uno lleva
  su **propio contador** por pieza (§ Contador por artefacto).
- **variante** (opcional): una letra `a`–`z`, justo antes de la versión. Las variantes de una ronda comparten `vNN`.
- **versión**: `v` + dos dígitos (`v01`, `v02`…; `v100` en adelante permitido). **`_final` lo escribe Frameback** al
  aprobar (copia); gbo-video nunca crea un `_final`. El final **no lleva la letra de variante**: aprobar
  `…_cover-9x16_b_v02.jpg` da `…_cover-9x16_final.jpg` (nunca `_<letra>_final`).
- **Extensión** siempre en minúsculas (`.mp4`, no `.MP4`).
- **Sidecars** con el mismo stem que su video (ratio incluido): `.srt`, `.timeline.json`, `.script.json`.
- **Identidad** (PROTOCOL §9.3, mismos términos que Frameback): `base` = `<topico>_<situacion>`; `seriesKey` =
  `<topico>_<situacion>_<pieza>` (más `_<artefacto>` en un asset), **sin ratio**; `stem` = el nombre sin extensión,
  literal (con ratio). El contador y el archivado comparan `seriesKey` + versión, nunca el stem: `…_reel_v03` →
  `…_reel_9x16_v04` es una sola serie.
- **Una base por pieza** (§9.3): todo archivo de una pieza empieza con la misma `base` que el video de la pieza (la de
  la carpeta del proyecto si un video de la pieza la usa; si no, la de su video de versión más alta). Un archivo con
  otra base (`otroproj_x_reel_cover-9x16_a_v03.png` en `entregas/reel/`) Frameback lo deja sin clasificar y no lo
  acepta como cover ni como final (`400 foreign_base`); `deliver.py` y `--next` avisan.

Ejemplos válidos:
```
ia_charla-agentes_reel_v01.mp4                 # sin ratio: sigue siendo válido
ia_charla-agentes_reel_9x16_v02.mp4            # misma serie que v01
ia_charla-agentes_reel_9x16_v02.srt
ia_charla-agentes_reel_9x16_v02.timeline.json
ia_charla-agentes_yt_16x9_v03.mp4
ia_charla-agentes_feed_4x5_v01.mp4             # otro ratio del mismo material = otra pieza (feed)
ia_charla-agentes_yt_thumb-16x9_v01.png
ia_charla-agentes_reel_cover-9x16_b_v02.jpg
ia_ministra-ciencia-evento_reel-1-discurso_v01.mp4
ia_ministra-ciencia-evento_reel-2-backstage_v01.mp4
marca-personal_rutina-manana_feed_post_v01.md
ia_charla-agentes_reel_final.mp4          # solo Frameback
ia_charla-agentes_reel_9x16_final.mp4     # solo Frameback (el final conserva el ratio)
ia_charla-agentes_reel_cover-9x16_final.jpg   # solo Frameback (aprobada la variante b)
```
Inválidos: `ia_charla-agentes_reel-2_v01.mp4` (sin slug), `ia_charla-agentes_reel_v3.mp4` (un dígito),
`IA_Charla_reel_v01.mp4` (mayúsculas), `ia_tecnología_reel_v01.mp4` (tilde), `2026-11-20_ia_charla_reel_v01.mp4`
(fecha en el archivo), `ia_charla_youtube_v01.mp4` (formato fuera de la lista), `ia_charla-agentes_reel-0-hook_v01.mp4`
(número 0), `ia_charla-agentes_reel_v01.MP4` (extensión en mayúsculas), `ia_charla-agentes_reel_cover-9x16_b_final.jpg`
(final con letra de variante), `ia_charla-agentes_reel_9x16_cover-9x16_v01.jpg` (ratio y artefacto a la vez),
`ia_charla-agentes_reel_post_9x16_v01.md` (ídem), `ia_charla-agentes_9x16_reel_v01.mp4` (el ratio va después de la
pieza), `ia_charla-agentes_reel_3x4_v01.mp4` (ratio fuera de la lista: con otro tamaño, sin ratio).

## Contador por artefacto

Norma: PROTOCOL §9.3, §10.1 y §10.9. Cada par (pieza, artefacto) cuenta por su lado:

- **Video** (sin sufijo de artefacto): un solo contador por pieza, con o sin ratio, de los previews al final
  (`SKILL.md` § Versionado de entregables): `…_reel_v03` → `…_reel_9x16_v04`.
- **`cover-9x16`, `cover-4x5`, `thumb-16x9`, `post`**: contador propio `v01`, `v02`… que **no sigue al video** ni a los
  otros artefactos. El reel puede ir en `v05` con su cover en `v02` y el post en `v01`. Empieza en `v01` con la primera
  ronda de ese artefacto en esa pieza.
- **Una ronda = un número.** Cada entrega nueva del artefacto (`generate`, `variants`, `redo` desde cero o sobre una
  versión) sube el número; las variantes de esa ronda lo comparten (`…_cover-9x16_a_v03.jpg`, `…_cover-9x16_b_v03.jpg`).
  Las letras empiezan de nuevo en `a` en cada ronda. Un archivo solo sin letra cuenta como variante `a`; en covers y
  thumbs una ronda **no mezcla** archivos con y sin letra (`deliver.py` se niega).
- **Post con variantes**: `…_post_a_vNN.md`, `…_post_b_vNN.md`… **más** `…_post_vNN.md` como primario, copia de la
  variante recomendada (la revisión de un post en Frameback sigue siendo de un solo archivo, PROTOCOL §10.9). La
  ronda entera (primario y variantes) se archiva junta.
- **`final`** lo pone solo Frameback al aprobar (copia en `final/<pieza>/`, sin letra); no consume número ni reinicia
  el contador.
- **Nunca reusar un número** que el creador ya vio (también si se borró el archivo): eso es una ronda nueva.
- Siguiente número sin calcular a mano: `python3 edit/deliver.py --next
  entregas/<pieza>/publicacion/<artefacto>/<base>_<pieza>_<artefacto> [--variants N] [--ext jpg]` imprime los nombres
  de la ronda siguiente, ya en `publicacion/<artefacto>/` (no escribe nada). Recorre `publicacion/<artefacto>/`,
  `anteriores/publicacion/<artefacto>/` y sus `review/`, y también, solo para contar, los assets que sigan en la
  ubicación de 0.6.0 (`entregas/<pieza>/`, su `anteriores/` y sus `review/`): nunca reusa un número. Para el video,
  `--next entregas/<pieza>/<base>_<pieza>[_<ratio>]` (mira `entregas/<pieza>/`, su `anteriores/` y las carpetas
  `review/`; cuenta la serie con y sin ratio). Con ratio en el prefijo lo usa (y avisa si cambia respecto de la versión
  anterior); sin ratio propone el de la última versión (el del nombre o, si no lo tiene, el medido con `ffprobe`). En el
  post, con `--variants` imprime también el primario.
- Al entregar la ronda nueva, `python3 edit/deliver.py entregas/<pieza>/publicacion/<artefacto>/<uno de sus archivos>`
  archiva la anterior **con todas sus variantes** y su revisión (`publicacion/<artefacto>/review/<stem sin letra>/`, una
  por artefacto + versión) en `entregas/<pieza>/anteriores/publicacion/<artefacto>/`. Un asset fuera de
  `publicacion/<artefacto>/` (p. ej. suelto en `entregas/<pieza>/`) no se entrega: `deliver.py` se niega y dice la ruta
  correcta. Los de 0.6.0 que ya estaban en `entregas/<pieza>/` se quedan ahí (solo avisa).

Ej. en `entregas/reel/`: `ia_charla_reel_9x16_v04.mp4`; en `publicacion/cover-9x16/`, `ia_charla_reel_cover-9x16_a_v02.jpg`,
`ia_charla_reel_cover-9x16_b_v02.jpg` y `review/ia_charla_reel_cover-9x16_v02/`; en `publicacion/post/`,
`ia_charla_reel_post_v01.md`; en `anteriores/publicacion/cover-9x16/`, `ia_charla_reel_cover-9x16_{a,b}_v01.jpg` y
`review/ia_charla_reel_cover-9x16_v01/`.

## Regex comprobable

Réplica de `ASSET_NAME_RE` (§9.3, con el ratio de BL-109). La regex sola no rechaza `_<letra>_final`: esa regla es de
esta convención. El ratio y el artefacto son excluyentes (una sola alternativa).

```
PARTE    = [a-z0-9]+(-[a-z0-9]+)*
carpeta  = ^[0-9]{4}-[0-9]{2}-[0-9]{2}_PARTE_PARTE$
archivo  = ^PARTE_PARTE_(reel|yt|feed)(-[1-9][0-9]*-PARTE)?(_(9x16|4x5|16x9|1x1)|_(cover-9x16|cover-4x5|thumb-16x9|post))?(_[a-z])?_(v[0-9]{2,}|final)\.[a-z0-9]+(\.[a-z0-9]+)*$
```

## Comprobar antes de entregar (QA, fase 8)

Antes de avisar una entrega, comprobar los nombres de lo que queda en las carpetas de pieza `entregas/<pieza>/` y en
sus `publicacion/<artefacto>/` y `anteriores/publicacion/<artefacto>/`, y que cada archivo esté en la carpeta de su
pieza (la parte de pieza de su nombre = el nombre de la carpeta) y, si es un asset, en la de su artefacto. **Manda el
validador de Frameback**; la regex de arriba es la referencia solo cuando no está.

- **Con Frameback** (`command -v frameback`) **y** una versión que tenga el comando (`frameback help | grep -q
  check-name`; viene desde 0.2.0, el 0.1.x no lo trae y responde `unknown command` con exit 1, que no hay que leer como
  «nombre inválido»):

  ```
  find entregas -mindepth 2 -maxdepth 5 -type f ! -name '.*' \( -path 'entregas/reel*' -o -path 'entregas/yt*' -o -path 'entregas/feed*' \) \( -path 'entregas/*/*' ! -path 'entregas/*/*/*' -o -path 'entregas/*/publicacion/*/*' ! -path 'entregas/*/publicacion/*/*/*' -o -path 'entregas/*/anteriores/publicacion/*/*' ! -path 'entregas/*/anteriores/publicacion/*/*/*' \) -exec frameback check-name {} +
  ```

  Solo los archivos sueltos de cada carpeta de pieza y de cada `publicacion/<artefacto>/` (vigente y en
  `anteriores/`): un glob como `entregas/*/*` también recibiría las carpetas `anteriores/`, `publicacion/` y `review/`
  (las marcaría `fail`, `no_extension`), y los archivos de carpetas que no son pieza (`entregas/muestras/`), que no
  siguen la convención ni hay que tocar. Lee solo el nombre base (los archivos no necesitan existir), así que no ve la
  carpeta: que cada archivo esté en `entregas/<su pieza>/` o en `entregas/<su pieza>/publicacion/<su artefacto>/` se
  mira aparte (`deliver.py` se niega a entregar uno fuera de su carpeta y dice cuál es). En un proyecto que sigue en el layout plano de 0.4.x
  (archivos sueltos en `entregas/`), el mismo comando con `find entregas -maxdepth 1 -type f ! -name '.*' …`.
  Exit `0` = todos válidos; `1` = alguno inválido (cada `fail` trae `code: reason`, p. ej. `bad_version: version 'v3'
  needs two digits (e.g. v03)`, o `ratio_with_artifact` si un asset lleva ratio); `2` = error de uso. Un `check-name`
  anterior a BL-109 marca como inválido un video con ratio (`unknown_artifact` o parecido): ahí manda la regex de § Regex comprobable. Con `--json` imprime `[{name, ok, parsed?, code?, reason?}]`.
  Corregir cada nombre que falle (renombrar el archivo **y sus sidecars** con el mismo stem) y volver a correrlo hasta
  exit 0. Si el archivo ya se abrió en Frameback, renombrarlo deja huérfana su revisión: preguntar al creador antes.
- **Sin Frameback** (o sin `check-name`): comprobar con la regex de § Regex comprobable (más la regla de
  `_<letra>_final`). Nada más cambia en el flujo.
- **Proyectos sin `proyecto.json`** (anteriores a la plantilla) se saltan este paso: conservan sus nombres.

## Proyectos existentes

Los proyectos en curso (p. ej. el de la ministra o HelloWorld) **conservan sus nombres hasta terminar**: no migrar en
caliente (rompe revisiones abiertas y rutas que el creador ya tiene). Los ya publicados no se migran. La convención
aplica a proyectos nuevos.
