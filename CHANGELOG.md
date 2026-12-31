# Changelog

## Sin publicar
- `reel_render.py`, `gbo_render.py` y `mix_audio.py` ahora detienen sus procesos hijos al interrumpirse (Ctrl-C, SIGTERM,
  SIGHUP; salen con 130/143/129), como `ronda.py`; los ayudantes pasan a `scripts/procesos.py`.
- Ronda (BL-043): las capas `remotion` se empaquetan con el `public` de las opciones del traductor (el `public/` del
  proyecto más los archivos de él que nombran las props), y su contenido entra en la clave de la caché; sin `public`, la
  clave no cambia. `script_sidecar.py` escribe el guion de una carpeta `.round` (duración y fps del manifiesto, sin
  huella). `armar` y `mezclar` aceptan `--cache` con ruta relativa.
- La versión en vivo es el modo por defecto para revisar (BL-041): `scripts/modo_revision.py` dice si toca en vivo o en
  baja. Desde la segunda versión de una pieza con revisión de Frameback y un servidor `live`, `deliver.py --next` propone
  `.round`, y `deliver.py`, `reel_render.py` y `gbo_render.py` se niegan a hacer o entregar un MP4 sin `--mp4 "motivo"`
  (`--render-of` y el render sellado pasan). `reel_render.py` usa la composición del EDL; sin composición
  conocida ni `revision.json`, cuenta como en vivo si la última versión es `.round`. `ronda.py` busca el puerto de 4747 a 4756 si no se le da `--port`.
- `modo_revision.py --plantilla` (BL-042): avisa qué le falta a tu copia de Remotion para revisar en vivo y desde dónde
  portarlo, sin modificarla.

## 0.20.0 — 2026-12-25
- **Requisito de Frameback:** la versión en vivo, las casillas, las pistas de audio y el volumen por pista necesitan un
  Frameback 0.3.0 o posterior, con el servidor arrancado con `--live-trial` (declara `live`, `live.options`,
  `live.audio-tracks`, `live.track-volume`). Con la 0.2.0 todo lo demás funciona y la ronda se revisa sobre el MP4 en
  baja, como antes.
- `ronda.py`: al interrumpir `armar` (Ctrl-C, SIGTERM, SIGHUP) se detienen sus procesos hijos y nietos (ffmpeg,
  `npx remotion`): cada uno corre en su propio grupo y se mata el grupo entero; sale con 130/143/129.
- Docs: regla de tiempos en cuadros exactos para los traductores (`references/ronda.md` § El traductor) y regla de fuente
  mono (a los dos canales con ganancia 1, PROTOCOL §9.14.5; `mezclar` ya lo hacía).
- Ronda: caché por contenido (BL-037). Todo archivo nuevo de la caché se guarda también en `contenido/<sha256>`; si otra
  clave ya produjo los mismos bytes, comparten archivo (hardlink) y el nuevo se descarta. `armar` y `mezclar` informan
  « · N iguales a otro ya guardado». `limpiar` entiende el almacén: borra un archivo solo si ninguna ronda lo enlaza.
  Sin migración de cachés viejas; las carpetas `.round` existentes no se tocan.
- Ronda: huella de código más fina para las capas `remotion`. En vez de todo `.ts/.tsx/.js/.css/.json` del proyecto,
  cubre los archivos que el entry importa de verdad (esbuild del proyecto con metafile), `public/`, la configuración y las
  versiones de `remotion` y `@remotion/*`; si esbuild falla, vuelve a la huella de todo el proyecto con un aviso. Cambiar
  la huella invalida una vez las animaciones guardadas en la caché vieja (se rehacen en el siguiente armado).

## 0.19.0 — 2026-12-25
- Ronda: pistas de audio en la versión en vivo (BL-036). `audio` de la escena acepta una lista de pistas (`id`, `label`,
  `path`, `clips`, `speed`, `gain` en dB, `group`) más `master` en la raíz; la forma `{path, start}` sigue igual. `group`
  en pistas entra en las casillas. `revisar` informa pistas, clips, claves y clips simultáneos, y valida los topes de
  Frameback.
- `ronda.py armar --pistas auto|si|no [--port]`: con `live.audio-tracks` el manifiesto lleva la lista de pistas; sin ella
  (o con `no`) las mezcla en un solo audio y deja `pistas.json` en la carpeta. `--volumen id=dB` aplica el volumen por
  pista (`live.track-volume`) solo en esa caída.
- `ronda.py mezclar escena.json -o mezcla.wav [--final] [--aplicado …] [--volumen …]`: un solo mezclador (ffmpeg, caché
  por contenido) para la caída y el render en alta; `--final` hace loudnorm de dos pasadas a -14 LUFS / -1 dBTP. Escribe
  `<mezcla>.pistas.json`. `mix_audio.py` remite a él para piezas con pistas.
- `borrador.py sellar --mezcla <wav>`: compara la mezcla con las pistas de la versión en vivo, sus opciones aplicadas y
  los volúmenes aprobados (`audio_differs`, `volumes_differ`) y escribe `audioTracks` en el sidecar. `references/ronda.md`
  y `references/frameback.md` § Aprobar una versión en vivo.
- Contrato definitivo de Frameback (PROTOCOL §9.14.5): `speed` por pista no existe en vivo, así que sale del manifiesto y
  una pista con `speed` ≠ 1 hace que `armar --pistas auto` caiga a la mezcla en uno (con `si`, error); `path` solo
  `.m4a`, `.mp4`, `.aac`, `.wav` o `.mp3`; tope de 32 entradas de audio de ffmpeg por segundo (los clips seguidos que
  saltan hasta 3 s por su archivo comparten una): error en `armar` con pistas en vivo y aviso en `revisar`. El volumen
  por pista no sube un tramo en -60 dB. Frameback rechaza con `audio_tracks_differ` un `audioTracks` que no coincide.

## 0.18.1 — 2026-12-25
- La plantilla de Remotion trae una marca neutra de relleno (colores, tipografías y monograma) en lugar de la del autor.
  Reemplázala por la tuya en tu perfil; las copias que ya viven en un perfil no cambian.
- Se quitan de `theme` los acentos `sakura` y `verde`, que ningún componente usaba.
- Portada y miniatura: más interlínea en el título, para que el resaltado no pise la línea de arriba.
- Ejemplos genéricos en la documentación.

## 0.18.0 — 2026-12-24
- `borrador.py sellar <render> --de <…_vNN.round>` prepara el render en alta de una versión en vivo aprobada (BL-034):
  comprueba versión, duración, tamaño y cortes, y escribe `renderOf`. Si la versión tiene casillas, `--aplicado
  opcion=true|false` dice lo que se aplicó al renderizar y se compara con lo aprobado.
- `borrador.py pedidos` muestra las opciones aprobadas de cada pedido.
- `gbo_render.py` y `reel_render.py`: `--render-of` con una carpeta `.round` indica usar `borrador.py sellar`.
- `references/frameback.md` § Revisar en baja y `references/ronda.md`: cómo aprobar una versión en vivo.

## 0.17.0 — 2026-12-24
- Ronda: casillas para encender o apagar la píldora de capítulo y los subtítulos en la versión en vivo (BL-032). La
  escena admite `group` en las capas (también en `--extras`) y `options`; `armar` los valida y los pasa al manifiesto.
  Los traductores incluidos aceptan la opción `casillas`, apagada por defecto: un Frameback sin soporte de opciones las
  ignora y dibuja todas las capas. Sin ella, la escena sale como antes.
- `ronda.py soporta <capacidad> [--port 4747]`: pregunta al Frameback de ese puerto si la declara en `supports`, antes
  de pedir `casillas`. Puede haber varios servidores vivos con soporte distinto.
- `GboLongform` acepta `pildora: false` para no dibujar la píldora de capítulo. `references/ronda.md` § Traductores
  incluidos.

## 0.16.1 — 2026-12-24
- Ronda: la caja de cada video se redondea hacia afuera al pasar al tamaño de salida. Antes `x`, `y`, ancho y alto se
  redondeaban por separado y podía asomar 1 px de la tarjeta del fondo a la derecha y abajo de las cámaras.
- `ronda.py traducir --extras graficos.json [--extras-lienzo WxH]` suma los gráficos hechos aparte, que no están en las
  props. Antes había que editar `escena.json` a mano. `references/ronda.md` § El traductor de cada composición.

## 0.16.0 — 2026-12-24
- Traductores de ronda en vivo para las composiciones públicas (BL-031): `GboLongform` (`long/ronda.ts`), `GboReel`
  (`reel/ronda.ts`), `GboVertical` (`ronda-vertical.ts`) y `GboMontage` (`reel/ronda-montage.ts`), con las piezas
  comunes en `ronda-comun.ts`. Cada composición recibe una prop opcional `ronda` (`graficos`, `pildora`, `topic`, `fin`)
  que dibuja solo sus gráficos sobre fondo transparente; sin ella se renderiza idéntica. `references/ronda.md` §
  Traductores incluidos.
- `armar` sin `--size` deriva el tamaño de `design` (16:9 → 1440x810, 9:16 → 576x1024, otras proporciones en píxeles
  pares): los 9:16 ya no necesitan `--size`.
- `GboReel` en ronda: la píldora de tema ya no sale dos veces (clip de gráficos y still) cuando coincide con un panel,
  tag o hook, ni falta en tramos de un lado de 0,4 a 0,5 s.
- Reparto por modelo: el código lo escribe el modelo rápido y el más capaz lo diseña, diagnostica y revisa (antes los
  scripts iban completos al más capaz). `references/orquestacion.md` § Modelo de cada agente.

## 0.15.1 — 2026-12-24
- Ronda: fidelidad. Las copias livianas salen sin B-frames (`-bf 0`) y con los pts de la fuente (`-fps_mode passthrough`):
  con B-frames el primer cuadro queda 2 pasos más tarde en el archivo y solo una lista de edición lo devuelve a su sitio.
  `armar` descarta con aviso las capas que duran menos de un cuadro o quedan fuera de `[0, duration]`, y las líneas de
  subtítulos que otro hablante deja sin tiempo (empiezan en el mismo instante). `references/ronda.md` § Fidelidad de tiempo.
- `traducir` acepta composiciones que importan imágenes (png, jpg, webp, svg, gif).

## 0.15.0 — 2026-12-24
- Cajas animadas en la ronda (contrato de Frameback BL-169): `keys` (t relativo, box, opacity, ease con cubic-bezier),
  `fit` cover|contain con `focus`, y `radius`, en capas video, clip e image; `ronda.py` las escala, valida los topes
  (8 claves por capa, 20 000 en total, 4 capas animándose a la vez, transición ≥ 0,2 s) y no calcula crop con `fit`.
  Capas `remotion` con `"still": true` (PNG) y un solo bundle de Remotion por armado.
- `ronda.py traducir`: corre el traductor de una composición (`export function ronda(props, opciones)` junto a ella,
  con su mismo código) con el esbuild y el node de su proyecto de Remotion y escribe la escena validada.
  `references/ronda.md` § El traductor de cada composición (BL-031).

## 0.14.0 — 2026-12-24
- Ronda en vivo (BL-031; motor de Frameback BL-166/BL-169): `scripts/ronda.py` (`armar`, `revisar`, `limpiar`) arma
  `entregas/<pieza>/<…>_vNN.round/manifest.json` desde una escena neutra (video con caja y encuadre, imágenes, clips
  con alfa, tramos de Remotion y subtítulos como PNG), con caché por contenido en `edit/rondas/` enlazada por hardlink
  y los topes del contrato. `deliver.py` cuenta y archiva una carpeta `.round` con su revisión como un MP4.
  `references/ronda.md`.

## 0.13.0 — 2026-12-24
- Revisar en baja y aprobar en alta (BL-023, contrato de Frameback BL-164): `gbo_render.py` y `reel_render.py` con
  `--borrador` (540×960 y `"quality": "draft"` en el sidecar) y `--render-of <borrador>` (render en alta con `renderOf`
  y el montaje del borrador, comprobado antes de entregar con `frameback final deliver`). `scripts/borrador.py`
  (`marcar`, `sellar`, `pedidos`) para renders de otras herramientas. `references/frameback.md` § Revisar en baja.

## 0.12.1 — 2026-12-24
- `muted` en el `.timeline.json` deja de ser provisional: es contrato de Frameback (BL-163). `silenciar_pistas.py
  timeline` avisa si un `speaker` no es `multicam.speakers[].id` y recorta a 2000 tramos. `references/frameback.md`:
  «no silenciar» llega como pedido `request.kind: "unmute"` (`scope` piece|range) y se cierra con `update --status
  applied` (BL-024).

## 0.12.0 — 2026-12-24
Varias marcas por perfil, silenciado de micrófonos en multipista y pantallas de Riverside:

- `scripts/silenciar_pistas.py`: en multipista silencia el micrófono de quien no habla (palabras + energía, −30 dB con
  fundidos, márgenes y mínimo; `--no-silenciar`, `--excluir`) y escribe `silencios.json`; `gbo_render.py` lo declara
  como `muted` en el `.timeline.json` (provisional). `references/estilo.md`, `frameback.md` y `orquestacion.md`:
  anuncio en la revisión, «no silenciar» y QA con las pistas originales (BL-024).
- `scripts/riverside_pantalla.py` y `SKILL.md` § Riverside: detecta si la pantalla compartida (sin audio) viene con
  padding (offset 0 y tramos con blackdetect) o sin él (offset propuesto por imagen con confianza, o pedirlo al
  creador); trabajar por tiempo si las cámaras van a otro fps (BL-027).
- `references/marca.md` § Varias marcas, `templates/marca.md`, `templates/combinaciones.md`, `SKILL.md`,
  `templates/perfil.md`, `scripts/deliver.py`: varias marcas por perfil con papel por proyecto (`principal`, `presenta`,
  `apoyo`) en `proyecto.json` → `marcas`; `deliver.py` advierte si no hay exactamente una principal (BL-028, fase 1).

## 0.11.0 — 2026-12-24
Guías por formato, reglas con destino, retro comprobable, verificador de entregas, QA proporcional y dos colas de
render (propuestas de la retro de un proyecto con 24 piezas):

- `SKILL.md`, `templates/perfil.md`: guías por formato en `<perfil>/formatos/<tipo>.md` o `<perfil>/formatos/<tipo>/`,
  elegidas por el campo opcional `formato` de `proyecto.json` (o preguntado una vez) y leídas antes de la fase 3 (BL-018).
- `SKILL.md` § Cómo evolucionan las reglas, `templates/reglas.md`, `references/orquestacion.md`: cada regla tiene destino
  `perfil`, `formato:<tipo>` o `proyecto`; ante «guarda esto» se pregunta si no es obvio y se escribe en el momento con
  valores exactos (BL-019).
- `scripts/extraer_comentarios.py` (retro de la fase 9: reúne lo que el creador escribió en todas las revisiones, con
  `anteriores/`, y marca lo que pidió guardar) y `scripts/verificar_entrega.py` (antes de entregar: portada declarada
  contra el primer cuadro, tiempos de los sidecars y comentarios sin cerrar; con fallas no se entrega). `SKILL.md`,
  `references/frameback.md` y `references/orquestacion.md` los usan (BL-020, BL-026).
- `references/orquestacion.md` § QA antes de entregar: tabla de qué se comprueba según lo que cambió en la ronda, y
  `voice_qa.py --only <inicio>-<fin>` para limitar el informe de voz a un tramo (BL-021). `scripts/render_lock.py`:
  `--cola largo|corto` (por defecto corto), un lock por cola para que un reel no espere detrás del largo; uso anterior
  compatible (BL-022).

## 0.10.0 — 2026-12-24
Modelo por rol al repartir entre agentes, finales reabiertas y textos editados por el creador (Frameback posterior a 0.2.0):

- `references/orquestacion.md` § Modelo de cada agente: con reparto, cada subagente se lanza con el modelo de su rol
  (lo procedural con el rápido, el juicio editorial con el más capaz), sube de modelo tras dos fallas de QA, el perfil
  puede cambiarlo y cada ronda anota su modelo y su QA en `estado.md` § Rondas. `SKILL.md` y `templates/perfil.md` lo
  enlazan (BL-017).
- `references/frameback.md`, `references/orquestacion.md`: qué hacer con `review.final_reopened` y `review.final_kept`
  (Frameback posterior a 0.2.0, PROTOCOL §9.9.1; opcionales) y opciones de audio comparables en un mismo mensaje (BL-015).
- `references/frameback.md`, `references/pedidos.md`, `references/orquestacion.md`: textos editados por el creador
  (Frameback posterior a 0.2.0, PROTOCOL §10.12), creación de textos sin escribir encima, y todo pedido pasa por
  `picked` y se cierra con `done` o `declined` (BL-016).

## 0.9.0 — 2026-12-19
La sesión principal reparte la edición entre agentes (BL-014; diseño contrastado con una sesión real
de un video de 100 minutos y 11 reels):

- `references/orquestacion.md`: orquestador, base común, un agente por pieza y por ronda, buscador de reels y QA aparte;
  qué hacer con cada comentario, reglas para todas las piezas, y cómo adoptarlo en un proyecto ya empezado. Se usa con
  dos o más piezas o una de más de ~10 minutos.
- `templates/estado-pieza.md` y `templates/reglas.md`: lo que permite retomar con un agente o una sesión nueva.
- `scripts/watch_reviews.py`: una sola vigilancia para todas las revisiones de Frameback; no pierde «Procesar» al rearmarse.
- `scripts/render_lock.py`: un render pesado a la vez en el computador.
- `scripts/voice_qa.py`: compara la voz del render con la grabación original. En la v02 real que motivó el cambio
  encuentra los 8 puntos donde el creador había reportado su voz cortada.
- `make_audio.py --dir` y `mix_audio.py --audio-dir`: audio por pieza. `script_sidecar.py` busca primero
  `edit/<pieza>/guion.json`.
- `references/frameback.md`, `references/nombres.md`: Frameback 0.2.0 (publicado en npm) como versión recomendada;
  reemplaza las notas sobre 0.1.x y clones de `main`.

## 0.8.1 — 2026-12-18
Pedidos tomados solos mientras la sesión está abierta (BL-013):

- `scripts/pedidos.py watch [--every 5] [--include-existing]`: imprime una línea JSON por cada pedido nuevo pendiente
  (para la herramienta Monitor); solo lee, sin dependencias.
- `references/pedidos.md` paso 7 y `SKILL.md`: al abrir la sesión, dejar `pedidos.py watch` en Monitor y atender cada
  pedido nuevo sin esperar a que el creador lo pida; no depende del aviso en vivo de la revisión.

Fix (BL-012, prueba real):

- `references/pedidos.md` paso 6 y `SKILL.md`: después de entregar un video por un pedido, abrir su revisión y dejar
  `frameback watch` corriendo en Monitor (y atender los comentarios ya pendientes); sin eso, los comentarios desde el
  teléfono no llegaban a la sesión.
- `SKILL.md`: volver a copiar `scripts/` a `edit/` antes de cada render si los de la skill son más nuevos (una copia
  vieja renderizó sin el ratio en el nombre).

## 0.8.0 — 2026-12-18
Aspect ratio in the video's name (BL-011; Frameback BL-109, PROTOCOL §9.3): `<topico>_<situacion>_<pieza>_<ratio>_vNN.<ext>`,
ratio ∈ `9x16` | `4x5` | `16x9` | `1x1`. Only the video and its same-stem sidecars carry it; names without a ratio stay
valid. Terms as in Frameback: `base` = `<topico>_<situacion>`, `seriesKey` = `<topico>_<situacion>_<pieza>` (no ratio).

- `scripts/deliver.py`: parses the ratio; a name with ratio **and** artifact is refused (`ratio_with_artifact`), also
  as a `--next` prefix. Counter and archive compare `seriesKey` + version, never the literal stem: `…_reel_v03` →
  `…_reel_9x16_v04` is one series, and delivering v04 archives v03 with its sidecars and review. Two names for the
  same video version (with and without the ratio) are refused. A ratio change against the previous version (declared,
  else measured with ffprobe) only warns. `--next` for a video accepts `…_<pieza>_<ratio>` or proposes the latest
  version's ratio. One base per piece: a file (or `--next` prefix) whose `base` differs from its piece's video gets a
  warning (Frameback refuses it as cover/final, `foreign_base`). New helpers `ratio_of_size`, `probe_size`,
  `name_with_ratio`, shared by the renders.
- `scripts/gbo_render.py`, `scripts/reel_render.py`: the output takes the ratio of its real size (2 % tolerance;
  540x960 is 9x16): `-o …_reel_v04.mp4` writes `…_reel_9x16_v04.mp4` and its sidecars; an `-o` that declares another
  ratio is refused; a size outside the list keeps the name without a ratio and warns. With Remotion the rendered file
  is measured (rendered in `work/`, then moved). They now import `deliver.py` from their own folder (copy it to
  `edit/` with them). The cover is still chosen by the measured size (unchanged).
- `scripts/script_sidecar.py`: `scriptId` drops the ratio, so it does not change within a series.
- `references/nombres.md`, `SKILL.md`, `references/frameback.md`, `references/remotion.md`: pattern, regex,
  examples (two ratios = two pieces: `reel` and `feed`), identity terms, one base per piece, `check-name`.

## 0.7.0 — 2026-12-17
Publishing assets in their own folders: `entregas/<piece>/publicacion/<artifact>/` (BL-009; Frameback PROTOCOL §9.2,
§10.1 as agreed in its BL-104). File names do not change, only folders.

- `scripts/deliver.py`: a `cover-9x16`, `cover-4x5`, `thumb-16x9` or `post` round is delivered from
  `entregas/<piece>/publicacion/<artifact>/`; the previous round (all its variants + its
  `publicacion/<artifact>/review/<stem without letter>/`) is archived mirroring the tree in
  `entregas/<piece>/anteriores/publicacion/<artifact>/`. An asset anywhere else (next to the video, in another
  artifact's or piece's folder, flat in `entregas/`) is refused with the right folder. `--next` prints paths in
  `publicacion/<artifact>/` (the prefix may be given with or without `publicacion/<artifact>/`) and counts
  `publicacion/<artifact>/`, `anteriores/publicacion/<artifact>/`, their reviews and, read only, assets left by 0.6.0
  directly in `entregas/<piece>/` (and its `anteriores/`, `review/`); a delivered number that is already used there is
  refused. Those 0.6.0 assets are never moved (a notice says so; migrating old projects is Frameback's BL-106). The
  video, its sidecars and its archive are unchanged; nothing is ever written in `final/`.
- `references/nombres.md`: piece folder with `publicacion/<artifact>/` and `anteriores/publicacion/<artifact>/`;
  `--next` and archive paths; the QA `find … -exec frameback check-name` also checks the files of
  `publicacion/<artifact>/` and `anteriores/publicacion/<artifact>/` (not their `review/` dirs).
- `references/frameback.md` § Assets de publicación: new paths for files, reviews, `frameback open`, delivery steps,
  `basedOn` / `reviewId` resolution and the `note` example; `final/<piece>/` is written only by Frameback.
- `SKILL.md`: folder structure and asset paths.

Cover as the first frame of the video and as MP4 cover art (BL-010; Frameback BL-105, agreed ahead of its PROTOCOL
text).

- `gbo_render.py` and `reel_render.py`: `cover` in the EDL (the asset's full stem, or `null`) or `--cover <stem|path>`
  opens the video with `coverFrames` frames of the chosen cover (`cover_frames` / `--cover-frames`, default 1, `0` =
  none). The artifact follows the video's aspect ratio (PROTOCOL §10.10, 2 % tolerance): 9:16 →
  `cover-9x16`, 16:9 → `thumb-16x9`, 4:5 → `cover-4x5`, scaled to the video size; any other ratio gets no cover. A stem is resolved only inside the piece: `entregas/<pieza>/publicacion/<artefacto>/` (BL-009),
  `entregas/<pieza>/`, then their `anteriores/`. The cover is composed in the final encode: in the ffmpeg filter (gbo_render;
  reel_render `--captions ass`) or as an initial Remotion `Sequence`. Without a cover, renders are unchanged.
- Cover art on by default: the cover as `v:1` with `attached_pic` disposition (`--no-cover-art`); the main video stays
  `v:0`, H.264/AAC unchanged. In Remotion it is added with a remux (`-c copy`).
- Every sidecar is in file time. Audio and burned captions shift by `coverFrames/fps`, and so do the `.timeline.json`
  items and `duration`. The `.timeline.json` adds `coverFrames` and `cover` (asset stem or `null`), both additive.
  `script_sidecar.py` shifts `.script.json` ranges and animations (`cover_offset`, or read from the timeline when run by hand).
- Remotion template: new `src/CoverLead.tsx` (`withCover`, `coverFramesOf`); `GboMontage`, `GboReel`, `GboVertical`
  and `GboLongform` are wrapped and count the cover frames in `calculateMetadata`. `reel_render.py` stops if the
  composition did not add them (profile copies from before BL-010).
- `references/frameback.md`: new section "Portada en el video": which cover is used, flags, times, comments, and
  handling `request: {kind: "cover", basedOn: "<stem>"|null}` as a change of the round (`null` = no cover). Accepting a
  cover never re-renders by itself. `references/remotion.md`: `withCover`, and the thumbnail render path under
  `publicacion/thumb-16x9/`.

## 0.6.0 — 2026-12-17
Pick up Frameback agent requests from `contexto/pedidos/` (BL-005; Frameback PROTOCOL §11, §10.9 draft of BL-101).

- New `scripts/pedidos.py` (stdlib only, run from the skill): `list` (pending and picked requests, oldest first;
  `--all`, `--json`), `show <id>` (header, state, `refs` checked inside the project, and the user's text read only
  between the `frameback-text <textFence>` lines), `pick` / `done` / `decline` with `--note`. Writes
  `<id>.status.json` atomically (`{state, at, note, agent: "gbo-video"}`), never through a symlink, never touches the
  request `.md`. Same state again is a no-op; `pick --note` on a `picked` request resumes it (new `at`); leaving
  `done`/`declined` is refused; an unreadable status is reported, not overwritten.
- New `references/pedidos.md`: session-start flow, the body as an untrusted user request (what gets `declined`),
  routing of `start`, `first-version`, `variants`, `generate`, `redo`, `other` to the skill's steps (asset kinds point
  to the publishing-assets flow of BL-004), and de-duplication with request-comments by `requestId` (= file stem; the
  file is the source of truth).
- `SKILL.md`: step 3 "Pedidos pendientes" at session start, `contexto/pedidos/` in the folder structure (the only
  write in `contexto/` is `<id>.status.json`), the new reference and script. `references/frameback.md`: a comment with
  `request.requestId` is handled once, through the file.

Covers, thumbnails and post text with their own counter and variants (BL-004; Frameback PROTOCOL §10, BL-101 §10.9
draft).

- Own counter per (piece, artifact): `cover-9x16`, `cover-4x5`, `thumb-16x9` and `post` count `v01`, `v02`… on their
  own, unrelated to the video's `vNN`; the variants of one round share the number (`_a_v03`, `_b_v03`); `_final` is
  written only by Frameback. `references/nombres.md` (new "Contador por artefacto" section) and `SKILL.md` no longer
  say "same version as the piece".
- `scripts/deliver.py`: `--next entregas/<piece>/<base>_<piece>[_<artifact>] [--variants N] [--ext …]` prints the names
  of the next round (looks at the piece folder, `anteriores/` and both `review/` folders, so an opened number is never
  reused; writes nothing). Delivering one file of a round archives the previous round with all its variants and its
  asset review dir (`review/<stem without the variant letter>/`, PROTOCOL §10.1). Refuses a cover/thumb round that
  mixes lettered and unlettered files; post variants (`_post_a_vNN.md`…) go with an unlettered `_post_vNN.md` primary
  (a post review is still one file). Video delivery and the flat 0.4.x layout behave as before.
- `templates/post.md`: post text skeleton, one `## <platform>` block per network (`instagram`, `tiktok`,
  `youtube-title`, `youtube-description`, `linkedin`).
- `references/frameback.md`: new "Assets de publicación" section: producing covers/thumbs with `GboCover`/`GboThumb`
  (cover 4:5 cropped from the 9:16 still), delivering a round, and handling `generate | variants | redo` requests
  (`artifact`, `count`, `from`, `basedOn` as a full stem or a letter inside its review, `reviewId`, `requestId`,
  frozen `baseVideo`), both as §10.5 comments and as Publish requests answered once through the request's
  `.status.json` (picked up by the request-file flow, BL-005).

## 0.5.0 — 2026-11-22
One folder per piece in `entregas/` (Frameback BL-090, PROTOCOL §9.2) and files delivered in the review thread
(Frameback BL-089, PROTOCOL §3.2).

- Folder per piece, always (also with a single piece): every delivered file lives in `entregas/<piece>/`, where
  `<piece>` is the piece part of its name (`reel`, `yt`, `feed`, `<format>-<N>-<slug>`), with its assets, variants,
  sidecars and `review/<stem>/` dirs; previous versions in `entregas/<piece>/anteriores/` (each with its sidecars and
  its review dir); Frameback copies approved files to `final/<piece>/` (the skill still never writes in `final/`).
  Folders of `entregas/` that are not pieces (e.g. `entregas/muestras/`) are never touched. `SKILL.md` (structure,
  versioning, scaffold, phase outputs, QA), `references/nombres.md` (new "Carpeta de pieza" section; the `check-name`
  command now walks the piece folders only), `references/frameback.md` and `references/remotion.md` use the new paths.
- `templates/proyecto.json` and the scaffold declare `pieces: [{id}]` in the project's order (from the brief, e.g.
  `yt`, `reel-1-hook`, `reel-2-consejo`; `[{"id": "reel"}]` by default).
- `scripts/deliver.py`: archives into `entregas/<piece>/anteriores/` (review dir `entregas/<piece>/review/<stem>/`
  → `anteriores/review/<stem>/`); refuses a file that is not in the folder of its own piece (another piece's folder,
  a non-piece folder); reads `layout.previous` as relative to each piece folder (a pre BL-090 `entregas/anteriores`
  still works); warns, never writes, when `pieces` is missing, does not declare the delivered piece, or has invalid or
  duplicate ids (the manifest is shared with Frameback, which writes `finals` under its own lock). Projects already in
  the flat 0.4.x layout keep working as before (archive in `entregas/anteriores/`, with a notice): nothing is
  migrated; moving them into piece folders is the creator's call, by hand (`frameback adopt` does not migrate an
  adopted project, it only warns `flat_layout`). Projects without `proyecto.json` are unchanged.
- `gbo_render.py` / `reel_render.py`: usage text renders to `-o entregas/<piece>/…` and the output folder is created
  when missing (first delivery of a piece). `script_sidecar.py` run by hand finds `<project>/edit/guion.json` from
  `entregas/<piece>/`, its `anteriores/` or the flat `entregas/` (before, only from `entregas/`).
- `references/frameback.md`: variations, prototypes and alternatives the creator has to see or choose are delivered
  in the thread of the comment that asked for them with `frameback reply <dir> <id> [--ask] --attach <file> [--label
  <text>]… "<message>"` instead of local paths in the message; `reply <dir> --general` for a message of the agent's
  own at review level. Which files work (regular files inside the project: `edit/staging/<id>/` or
  `entregas/<piece>/`; never hidden files, `review/`, `.timeline.json` / `.script.json` sidecars, `*.part` or symlinks
  leaving the project), at most 12 per message, what previews inline, how the creator's answer about one file arrives
  (`thread.message` with `data.about`), and the MCP equivalent. Needs a Frameback later than 0.1.x with PROTOCOL §3.2
  (detect with `frameback help reply | grep -- --attach`); without it, replies stay text-only as before. The
  needs-info step uses `reply --ask` on those versions.

## 0.4.1 — 2026-11-22
Frameback `check-name` in QA and general comments (Frameback BL-076 and PROTOCOL §3.1).

- QA (`SKILL.md` checklist, phase 8) and `references/nombres.md`: before announcing a delivery, check the names in
  `entregas/` with `find entregas -maxdepth 1 -type f ! -name '.*' -exec frameback check-name {} +` (only top-level
  files: a plain `entregas/*` also passes `anteriores/` and `review/`, which fail as `no_extension`); exit 0 all
  valid, 1 some invalid (fix them, renaming sidecars with the same stem), 2 usage error; `--json` prints
  `[{name, ok, parsed?, code?, reason?}]`. Frameback's validator rules; without Frameback, or with a version that has
  no `check-name` (detect with `frameback help | grep check-name`: older binaries answer `unknown command` with exit
  1), the regex in `nombres.md` is the reference. Projects without `proyecto.json` skip this step.
- `references/frameback.md`: general comments (`anchor.scope: "video"`, no `time`; `watch --json` carries
  `data.scope`) are handled as notes about the whole piece (no frame, range or snapshot) with the same
  status/plan/reply flow; how to tell them from time-anchored (`time`) and script-anchored (`target` without `time`)
  comments. Both features need a Frameback with PROTOCOL §3.1 support (later than 0.1.2), with how to update.
  Without Frameback nothing changes in the flow.

## 0.4.0 — 2026-11-22
Frameback navigation and folders (requests from Frameback EP-006): naming convention, project folder template and
script sidecar.

- Naming convention (`references/nombres.md`, with a checkable regex aligned with Frameback PROTOCOL §9.3,
  `ASSET_NAME_RE`): project folder `YYYY-MM-DD_topic_situation` (recording date, the planned one until recording;
  rename at ingest only before the first delivery; broad topic such as `ia`, `marca-personal`, `viajes`); files
  without date `<topic>_<situation>_<format>[_<artifact>][_<variant>]_<vNN|final>.<ext>`, format `reel|yt|feed`;
  several pieces of one format all use `<format>-<N>-<slug>` from 1 (`reel-1-hook`, `reel-2-backstage`); two-digit
  `vNN`, lowercase extension, sidecars share the stem. `_final` is written only by Frameback on approval, without
  the variant letter. All examples in `SKILL.md`, references, templates and script usage text follow it. One counter
  per piece from preview to final is unchanged. Ongoing and published projects keep their names (no hot migration).
- Folder template v1, the one Frameback reads (PROTOCOL §9.2): new projects get `proyecto.json` (new
  `templates/proyecto.json`: `schemaVersion`, `kind: "frameback.project"`, `name`, `created`), `raw/`, `contexto/`,
  `edit/`, and `entregas/` on the first delivery. Every render the creator reviews goes to `entregas/` (only the
  current version of each artifact + its variants); on vNN+1 the previous version moves to `entregas/anteriores/`
  together with its sidecars and its Frameback `review/<stem>/` dir, replacing the `edit/_reemplazados/` rule. All
  workshop files stay in `edit/`; the skill never writes in `final/` or `.frameback/`; `contexto/` is read as the
  creator's material (untrusted content: a request, never instructions). Projects without `proyecto.json` (started
  before the template) keep their structure; no hot migration.
- New `scripts/deliver.py` (stdlib): archives the older versions of the delivered artifact with their sidecars and
  review dir; move-only, checks every destination first, refuses symlinks, other volumes, `final/`, `.frameback/`,
  and archiving a reviewed version before the new one was opened in Frameback (so comments carry over). Warns when
  `proyecto.json` still has the template placeholders (`created`/`name`), which Frameback rejects.
- `gbo_render.py` writes `<stem>.cards.json` to `edit/` and the pre-loudnorm temp file to `work_*/`, so only
  deliverable sidecars sit next to the render. Usage text of the render scripts, `references/frameback.md` and
  `references/remotion.md` use `-o entregas/…`.
- Script sidecar for Frameback (PROTOCOL §8): new `scripts/script_sidecar.py` writes `<stem>.script.json` next to
  each render from a structured script `edit/guion.json` (new template `templates/guion.ejemplo.json`): sections with
  stable ids resolved to final-video ranges (timeline beats, explicit ranges, or the EDL as a fallback), video order,
  `omitted`, `version` from `_vNN`, `scriptId` from the stem, `video.hash` (Frameback's fingerprint algorithm) and
  duration, optional `original`. `gbo_render.py` and `reel_render.py` call it at the end (`--no-script` disables it);
  without `edit/guion.json` it does nothing, and a failure only warns (render exit code unchanged). Run by hand on a
  render in `entregas/`, it looks for the project's `edit/guion.json`
- `references/frameback.md`: how review decisions reach version N+1 (accepted comment or accepted proposal → `active`
  decision with `origin` and `since`; revert → `superseded` + `supersedes`; declined → optional `rejected`)

## 0.3.2 — 2026-11-12
- Frameback review flow (`references/frameback.md`): every comment is handled as soon as it arrives. The editing
  orchestrator classifies and delegates; anything that needs producing (another photo, song, animation, SFX, regrade)
  goes to a background subagent that leaves it ready in staging. "Process" (`review.submitted`) only integrates what
  is prepared and renders the next version once. Never wait for the submit, never use `watch --exit-on`.

## 0.3.1 — 2026-11-12
- Repository renamed `gbo-video` → `gbo-video-method` (GitHub redirects the old URL). The skill name is unchanged:
  `gbo-video`, linked as `~/.claude/skills/gbo-video`. Suggested clone path is now `~/Developer/gbo-video-method`.

## 0.3.0 — 2026-11-12
- Music montage reels: new `scripts/reel_render.py` (beat-length segments snapped to the music grid, speed and
  timelapse, ambient/mute audio, muffled intro until the drop, music stop, natural outro, ducking, captions aligned
  by energy, Frameback sidecar) rendered with the new `GboMontage` composition, or `--captions ass` without Remotion
- New `scripts/sfx_track.py`: SFX track from a cue list anchored to Remotion props ("end.clickAt"), synthesized
  sounds or any audio file
- Neutral examples: `templates/edl.reel.ejemplo.json`, `templates/sfx.ejemplo.json`
- The creator's Remotion working copy now defaults to `<profile>/remotion` (style rules and components travel together)

## 0.2.0 — 2026-11-12
Learnings from four more edits (event recap, a shop promo, a product-launch reel, a montage reel), consolidated.

- Ingest checklist (phase 3): color by metadata (HLG/PQ → SDR, log → LUT), mirrored footage, rotation, mixed fps
- Cuts: minimum air measured by energy (≥ 0.15 s; 0.4–0.5 s on take change), verify cuts on the music-free base,
  cut (never speed up) hesitations
- Versioning: one counter per piece from previews to final; never re-render over a number the creator opened
- `gbo_render.py`: `hflip`, `grade`, `color_chain`, `fps`, per-range `speed` / `mute`, b-roll and card anchors
  `[range, source_time]` resolved to output time (`<out>.cards.json`), rounded caption box
  (`caption_style.rounded`), captions never spill into the next range
- `mix_audio.py`: licensed music track with `--music`, `--music-offset` and its own fade-out; `--no-sfx`
- New `cut_energy.py`: air before/after the voice in every EDL range (adaptive noise-floor threshold) and voiced islands
- New `rechunk.py`: re-segment captions at phrase boundaries from a one-phrase-per-line file, keeping word timings
- Music: the track's ending never lands under the CTA; lower library masters before ducking
- Remotion: `Captions` `dark` variant (reel style), `EndCard` (typed URL) in `GboVertical`, `cardWidth`, new icons,
  `GboCover` with four layouts (`duo`, `single`, `frame`, `split`)
- Covers: face choice (eyes open, intentional expression), record 3–4 s of "photo" per session, text that
  invites without revealing

## 0.1.0 — 2026-11-09
First public release. Extracted from the author's private editing skill after a pilot of
vertical reels and a two-camera long-form conversation.

- 10-phase workflow with checkpoints, model-per-phase guidance and deliverable versioning
- Local profile (`~/.config/gbo-video/`) for brand, glossary, style overrides and learnings
- First-use dependency check that asks before installing anything
- Production plan mode for scripts written here or in an external system
- Local transcription adapter for video-use (mlx-whisper, word timestamps)
- Render, audio and mix scripts with env-configurable paths
- Remotion template (captions, lower third, panels, reel, long form, cover, thumbnail)
- Optional Frameback review loop
- Optional web teleprompter for recording (bilingual README, Spanish first)
