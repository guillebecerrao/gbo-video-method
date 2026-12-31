# Ronda en vivo: revisar sin renderizar

Una **ronda** es una versión que Frameback arma en el Mac mientras el creador mira, a partir de un manifiesto. El
manifiesto dice qué tramo de cada cámara va en qué caja, qué imagen o clip con alfa va encima, y cuál es la mezcla.
Mover un corte, un rótulo o un gráfico es reescribir segundos en el manifiesto, sin volver a renderizar. El render en
alta se hace **una sola vez**, cuando el creador aprueba, desde los mismos datos.

El motor y su contrato son de Frameback (BL-166 y BL-169, spec «Contrato del manifiesto»). En la skill viven el formato
neutro (la **escena**), `scripts/ronda.py` y el archivado de rondas en `deliver.py`.

## Flujo

Es el modo por defecto para revisar: en vivo si se puede; si no, en baja; el alta, solo al aprobar. Antes de la ronda,
`python3 scripts/modo_revision.py entregas/<pieza>` dice cuál toca, en qué puerto y con qué comandos (la primera vez, con
`--composicion` o `--traductor`; `references/frameback.md` § Ronda en vivo). Tras actualizar la skill,
`modo_revision.py --plantilla` revisa que tu copia de Remotion tenga los traductores, `ronda-comun.ts` y la prop `ronda`.

1. **El traductor de la composición** convierte sus props en `escena.json` (`ronda.py traducir`, ver abajo). Las mismas
   props alimentan después el render final, así que lo que se aprueba es lo que se renderiza.
2. `python3 scripts/ronda.py armar edit/escena.json -o entregas/<pieza>/<base>_<pieza>[_<ratio>]_vNN.round`. El número
   viene de `deliver.py --next`; una ronda usa el mismo contador que los MP4.
3. `frameback open entregas/<pieza>/<…>_vNN.round`, igual que con un MP4: la revisión queda en
   `entregas/<pieza>/review/<stem>/` y los comentarios pasan de una versión a otra. Al entregar la siguiente versión
   (ronda o MP4) se escribe `nextVideo` y `deliver.py` mueve la carpeta y su revisión juntas a `anteriores/`.
   Con guion (`edit/guion.json`), `python3 scripts/script_sidecar.py entregas/<pieza>/<…>_vNN.round` deja su
   `<stem>.script.json` junto a la carpeta, como en un render.
4. Con cada ronda de comentarios: cambias las props, el traductor vuelve a escribir la escena y armas `vNN+1`. Lo que
   no cambió sale de la caché, así que una ronda nueva tarda segundos. Lo único que se vuelve a hacer es un clip de
   Remotion cuyas props o código cambiaron, o un subtítulo con texto nuevo.
5. Al aprobar: render en alta desde las props y sellado con `borrador.py sellar` (`references/frameback.md` § Revisar
   en baja y aprobar en alta, «Aprobar una versión en vivo»).

Una ronda no se reescribe nunca: si ya existe la carpeta, el script se niega, porque el creador pudo haberla abierto.
Mientras se arma, la ronda vive en `<…>.round.tmp`; Frameback no reconoce ese nombre, así que nunca ve una ronda a
medias.

## El traductor de cada composición

La escena la escribe un **traductor**, uno por composición, no por perfil. Una composición es código que decide dónde
va cada cosa, y solo ese código sabe hacerlo. Por eso el traductor vive **junto a su composición**, en el mismo proyecto
de Remotion, y usa sus mismas funciones (p. ej. la que calcula las cajas de cada layout). Así la ronda y el render
final no se separan nunca.

```ts
// junto a la composición, p. ej. src/conversa/ronda.ts
import { layoutRects } from "./GboConversa";
export function ronda(props: ConversaProps, opciones: { desde?: number; hasta?: number }) {
  return { version: 1, duration: …, sources: …, audio: …, layers: … };   // la escena de abajo
}
```

`python3 scripts/ronda.py traducir src/conversa/ronda.ts props.json -o edit/escena.json --opciones '{"desde": 60}'`
lo empaqueta con el esbuild del proyecto, lo corre en node (unos 0,4 s) y valida la escena. El traductor recibe en
`RONDA_PROYECTO` la carpeta del proyecto de Remotion (para el `entry` de sus capas y sus fuentes tipográficas) y en
`RONDA_TRADUCTOR` su propia ruta. Lo que tiene diseño (tarjetas, rótulos, fondo) no lo copia el traductor: lo pide como
capa `remotion` de la misma composición, que lo genera con la marca del perfil. Solo los subtítulos van como imágenes,
con la tipografía y los colores de la marca.

Lo que cambia poco va como still (`"still": true`) y lo que se anima como clip, solo en las ventanas en que hay algo
visible. Conviene que las props de cada capa `remotion` lleven solo lo que se ve en su ventana: la clave de caché son
esas props, así que mover un rótulo rehace solo el clip donde está.

**Tiempos en cuadros exactos.** Todo tiempo editorial que llega a las props (cortes y duración de cada tramo, planos,
rótulos, tarjetas, capítulos, piezas) debe caer en un cuadro exacto de la composición: se calcula como `k / fps` y no
con `round(x, 2)` ni en una grilla de 10 ms. Si un corte mueve lo que sigue una fracción de cuadro, cambia la fase de
cada animación posterior y la clave de caché de su clip: hay que rehacerlo todo aunque nada se vea distinto. Con los
cortes en cuadros enteros (moverlos ≤ medio cuadro no se oye), una versión siguiente reutiliza todos los clips cuyo
contenido no cambió, idénticos al render final (en un episodio real, 20 de 20 en vez de 6 de 20). Los tiempos de la
fuente (`srcFrom`) no se cuantizan: siguen al borde de pieza ya cuantizado.
El `fps` de esa grilla es el de la composición, y conviene que sea **el de las cámaras**: con fuentes a 25 fps y velocidad
1,2 la salida da 30 exactos; con 24 × 1,2 = 28,8 se pierden y repiten cuadros. Compruébalo antes de armar: fps × velocidad
debe ser un número entero de cuadros de salida.

**Fidelidad de tiempo.** Una composición que trabaja en cuadros enteros (`Sequence from`, `startFrom` de un video) coloca cada
pieza y su fuente en cuadros redondeados, y la fuente se ve en `off + t` con `off = (round(srcFrom·fps) − round(from·fps)) / fps`,
que se aparta de `srcFrom − from` hasta un cuadro. El traductor debe usar ese mismo `off` y esos mismos bordes de pieza al
escribir `srcStart`, `start` y `end`; si usa los segundos sin redondear, la ronda y el render final quedan separados por
hasta un cuadro de la composición.

**Gráficos hechos aparte.** Los que no están en las props (una tarjeta renderizada sola, que en el render final se pega
después) se suman con `--extras graficos.json`, sin editar la escena a mano:

```json
[{"id": "cta-redes", "file": "edit/graficos/cta.mov", "start": 693.1, "end": 703.4, "x": 0, "y": 0, "width": 1440, "height": 810}]
```

`start` y `end` van en segundos del video final (con la velocidad ya aplicada); una ruta relativa parte de la carpeta donde
corres el comando. Las cajas se miden en el lienzo de `design`; si las tienes en otro tamaño, agrega `--extras-lienzo
1440x810`. Un clip más corto que su ventana se recorta a lo que dura. El render en alta tiene que pegarlos en la misma caja.

Una composición sin traductor no tiene ronda en vivo: se revisa con render en baja. Los perfiles no traen código
de ronda: su marca, colores y nombres llegan en las props.

## La escena (`escena.json`)

Los tiempos van en **segundos de la ronda**, es decir, de lo que se ve. Las cajas van en píxeles del espacio de diseño
(`design`, por defecto 1920×1080). Las rutas son absolutas o relativas a la escena.

```json
{
  "version": 1,
  "duration": 2850.4,
  "fps": 30,
  "speed": 1.2,
  "design": [1920, 1080],
  "sources": {"cam1": {"path": "../public/cam1.mp4"}, "pantalla": {"path": "../public/pantalla.mp4"}},
  "audio": {"path": "mezcla.wav", "start": 0},
  "options": [{"id": "subtitles", "label": "Subtítulos", "groups": ["subtitles"], "default": true}],
  "layers": [
    {"kind": "image", "id": "fondo-duo", "path": "marcos/duo.png", "start": 0, "end": 75.6, "z": 0},
    {"kind": "video", "source": "cam1", "start": 0, "end": 75.6, "srcStart": 12.8,
     "box": [36, 36, 912, 1008], "focus": [0.5, 0.32], "radius": 28, "z": 3},
    {"kind": "video", "source": "cam2", "start": 75.6, "end": 90, "srcStart": 40.1, "fit": "cover", "focus": [0.5, 0.3],
     "radius": 28, "box": [972, 36, 912, 1008], "z": 4,
     "keys": [{"t": 0, "box": [972, 36, 912, 1008], "opacity": 1},
              {"t": 0.45, "box": [36, 36, 1848, 1008], "opacity": 1, "ease": [0.65, 0, 0.35, 1]}]},
    {"kind": "remotion", "id": "tarjeta-2", "entry": "../remotion/src/index.ts", "composition": "Overlay",
     "props": {"card": {"n": 2}}, "frames": [3526, 3620], "code": ["../remotion/src"],
     "start": 72.4, "end": 76.3, "z": 20},
    {"kind": "subs", "id": "sub", "z": 10, "group": "subtitles",
     "style": {"font": "fonts/Display-800.ttf", "size": 46, "bottom": 96, "max_chars": 34},
     "words": [{"text": "hola", "start": 0.5, "end": 0.8, "who": "a"}]}
  ]
}
```

| Capa | Campos | Qué hace `ronda.py` |
|---|---|---|
| `video` | `source`, `start`, `end`, `srcStart` (segundos de la fuente), `box`, `focus` [x,y], `fit` `cover`\|`contain`, o `crop` (px de la fuente), `keys?`, `radius?`, `opacity?`, `z` | Copia liviana de la fuente completa (H.264, alto 540, GOP 30, sin B-frames y con los pts de la fuente tal cual). Con `fit`, pasa `fit` y `focus` y el motor recalcula el recorte en cada cuadro desde la caja (interpolada); sin `fit`, calcula un `crop` fijo en píxeles de la copia (compatible con el motor de la fase A). `crop` no se combina con `fit`. Entre `start` y `end`, la fuente avanza `speed` segundos por cada segundo de ronda |
| `image` | `id`, `path`, `start`, `end`, `box?`, `keys?`, `radius?`, `opacity?`, `z` | La guarda en la caché y la enlaza |
| `clip` | igual que `image`, con un `.mov` ProRes 4444 o un `.webm` VP9 con alfa ya hecho | Igual |
| `remotion` | `id`, `entry`, `composition`, `props`, `frames` [a,b] (cuadros de la composición), `still?`, `code` (carpetas extra que el entry importa), `public?` (carpeta de archivos con la que se empaqueta; `traducir` la pone desde la opción `public`), `speedup` (def. true), `start`, `end`, `box?`, `z` | Renderiza ese tramo con alfa a la escala de la ronda y lo acelera por `speed`; con `"still": true`, un PNG del cuadro `a` que va como `image`. Empaqueta el entry una sola vez por armado. La clave de caché incluye las props, los cuadros y el código; con `public`, también el nombre y el contenido de los archivos de ella que nombran las props |
| `subs` | `words` [{text,start,end,who}] o `lines` [{text,start,end}]; `style` {`font`, `size`, `color`, `bg`, `radius`, `pad`, `bottom`, `max_chars`, `gap`, `tail`} | Un PNG por línea, centrado abajo. Con `words`, la línea se corta por largo, por pausa o por cambio de hablante |

### Casillas (`group` y `options`)

Para que el creador encienda o apague algo en la página de la versión, sin rearmar: las capas llevan `"group": "<id>"`
(cualquier `kind`) y la escena trae `"options": [{"id", "label", "groups", "default"}]`. Una capa se dibuja si no tiene
grupo, si ninguna opción nombra su grupo o si su opción está encendida. Solo cambia la imagen, nunca el audio.

- Hasta 16 opciones. `id` y cada grupo: de 1 a 64 letras, dígitos, `_ . -`, empezando por letra o dígito; los `id` no se
  repiten. `label`: de 1 a 80 caracteres. `groups`: de 1 a 16, sin repetir, cada uno presente en alguna capa y en una sola
  opción. `default`: `true` o `false`, obligatorio.
- Los topes de Frameback se miden con todo encendido.
- `armar` pasa `group` y `options` al manifiesto. Si descarta todas las capas de un grupo, lo quita de su opción (y la
  opción, si se queda sin grupos), con aviso. Una escena sin ellos produce el mismo manifiesto de siempre.
- Con `--extras`, cada gráfico admite `"group"`.
- Lo que el creador marca se conserva en las versiones siguientes mientras el `id` se repita; `frameback show` lo informa
  en `options`. La versión siguiente y el render en alta parten de esa elección.

### Pistas de audio (`audio` como lista)

`audio` tiene dos formas. `{"path", "start"?}` (o `false`) es una **mezcla ya hecha** y todo sigue como siempre. Una
**lista de pistas**, más `master` en la raíz de la escena, deja que el creador oiga y ajuste la voz y la música por
separado en la versión en vivo. Pide la capacidad `live.audio-tracks` (un Frameback sin ella rechaza la lista con 422):

```json
"master": 4.2,
"audio": [
  {"id": "voz", "label": "Voz", "path": "voz_cuerpo.wav", "clips": [{"start": 0, "end": 2918.0, "srcStart": 0}]},
  {"id": "musica", "label": "Música", "path": "music/x.wav", "group": "music", "speed": 1,
   "clips": [{"start": 0, "end": 45.84, "srcStart": 68.178}, {"start": 45.84, "end": 83.67, "srcStart": 66.02}],
   "gain": [[0, -60], [0.6, -17], [35.5, -17], [36.0, -8]]}
]
```

| Campo | Regla |
|---|---|
| `master` (raíz) | dB, de -60 a +12, def. 0. Ganancia de la suma. Solo vale con `audio` como lista |
| `id` | identificador (como el de las casillas), único entre pistas. **Estable**: Frameback guarda por `id` el volumen que fija el creador |
| `label` | de 1 a 80 caracteres, obligatorio |
| `group` | opcional, identificador. Entra en `options` igual que el de una capa: una opción puede nombrar grupos de capas, de pistas o de ambos. Pista apagada = no se suma |
| `path` | relativo a la escena o absoluto; tiene que existir. Solo `.m4a`, `.mp4`, `.aac`, `.wav` o `.mp3` (sin distinguir mayúsculas) |
| `clips` | lista no vacía, ordenada por `start` y sin solaparse dentro de la pista: `0 <= start < end <= duration`, `srcStart >= 0`. Tiempos en segundos de la versión |
| `speed` | def. 1 (de 0,25 a 4). La `speed` de la escena **no** se aplica a las pistas: la fuente avanza `speed` s por segundo de versión dentro de cada clip. **No existe en Frameback**: no va al manifiesto, y una pista con `speed` ≠ 1 solo se oye mezclada (caída y `mezclar`); con `--pistas si` es un error y con `auto` cae a la mezcla en uno |
| `gain` | opcional: `[[t, dB], …]`, `t` estrictamente creciente en segundos **de la versión** (no del clip), dB de -60 a +12. Sin `gain`, 0 dB constante |

**Regla de ganancia** (la misma en vivo y en el render): lineal en dB entre claves; antes de la primera y después de la
última se mantiene su valor; todo valor <= -60 dB es silencio (ganancia 0).

**Fuente mono** (PROTOCOL §9.14.5): un archivo de un solo canal va a los dos canales con ganancia 1 (sin bajarlo 3 dB),
en vivo y en el render final. `mezclar` lo hace así.

**Topes de Frameback (PROTOCOL §9.14.5):** 8 pistas, 500 clips y 5000 claves en total, y 8 clips sonando a la vez entre
todas las pistas. Además, **como mucho 32 entradas de audio de ffmpeg en un mismo segundo** de la versión: los clips
seguidos de una pista que avanzan por su archivo comparten una entrada (el siguiente arranca en `srcStart` >= donde
terminó el anterior en la fuente y a no más de 3 s de ese punto); cada grupo cuenta una vez en cada ventana de 1 s que
toca, sumando todas las pistas. Muchos clips cortos que saltan hacia atrás dentro de un segundo lo pasan. `ronda.py
revisar` los cuenta y avisa; `armar` los exige con pistas en vivo (no en la caída).

**`armar --pistas auto|si|no`** (def. `auto`; sin `--port`, busca de 4747 a 4756 el primero que la declare). `auto` pregunta `live.audio-tracks` al puerto (ver
`soporta` más abajo); `si` la da por declarada; `no` fuerza la caída.

- *Con pistas*, el manifiesto lleva `"audio"`: la lista (`id`, `label`, `path` `media/pista-<id>.<ext>`, `group?`,
  `clips`, `gain`) y `"master"` al lado, en la raíz. Los archivos se enlazan (hardlink, sin copiar). Este formato está en
  una sola función (`manifest_audio`).
- *Caída* (Frameback sin la capacidad, o `--pistas no`): `armar` **mezcla las pistas en un solo audio** (AAC como hoy;
  aplica `master`, sin loudnorm), el manifiesto lleva el `audio: {"path"}` de siempre y avisa «Frameback sin
  live.audio-tracks: audio mezclado en uno». Las casillas de grupos de audio no se pueden mover ahí: se suma lo que diga el `default` de cada opción (avisa). La carpeta
  `.round` guarda `pistas.json` (lo que se horneó; Frameback no lo lee) para poder sellar.

**Volumen por pista (`live.track-volume`).** El creador fija en la página un dB entero por pista (de -24 a +12, def. 0) que
se **suma** al `gain`. La skill nunca lo escribe en el `gain` de la escena: Frameback lo conserva por `id` y se sumaría
dos veces. Se lee de `frameback show`/`list` (`volumes: {"<id>": dB}`) y, al aprobar, del pedido (`review.final_requested`).
`armar --volumen id=dB …` solo lo aplica en la caída (con pistas en vivo lo aplica Frameback y `armar` avisa); la caída
lo anota en su `pistas.json`.

**`ronda.py mezclar`** es el único mezclador (lo usa la caída y el render en alta):

```bash
python3 scripts/ronda.py mezclar edit/escena.json -o edit/mezcla_final.wav --final \
  --aplicado music=true --volumen musica=3
```

El volumen multiplica después de la envolvente: donde el `gain` es -60 dB (silencio) el volumen no lo sube.
Suma las pistas a 48 kHz estéreo según clips, `speed` y `gain`, y aplica `master`; sin sidechain ni otra dinámica.
`--final` añade loudnorm de dos pasadas (-14 LUFS integrados, true peak -1 dBTP): es la mezcla del render en alta
(24 bits). `--aplicado id=true|false …` (como en `sellar`) deja fuera las pistas cuyo grupo quedó apagado (lo que falta
usa el `default`); `--volumen id=dB …` suma el volumen aprobado de cada pista. Escribe junto al WAV
`<nombre>.pistas.json` con lo **sumado**: `master` y, por pista, `id`, `path` (`media/pista-<id>.<ext>`, como en el
manifiesto), `clips`, `gain` y `volume` (omitido = 0), más `label`, `speed`, `group` y el archivo real.
Frameback rechaza la entrega del render (`frameback final deliver`) con `audio_tracks_differ` si el `audioTracks` del
sidecar no coincide con el audio declarado de la versión aprobada (PROTOCOL §9.14.5); `sellar` lo comprueba antes. La caché
(`<carpeta de la escena>/rondas`, o `--cache`) es por contenido: especificación, archivos, duración, `--final` y versión
del mezclador; una mezcla sin cambios no se rehace. Técnica: por pista, un `concat` de silencios y clips de largo exacto
en muestras (cada clip con su propio `-ss`), `volume=eval=frame` en cuadros de 10 ms con la envolvente como árbol de
`if(lt(t,…))` y `amix=normalize=0`. Un episodio de 48 min con 2 pistas, 23 clips y 190 claves se mezcla en unos 4 s;
loudnorm tarda varios minutos más.

### Cajas animadas (`keys`)

En `video`, `clip` e `image`: `"keys": [{"t": 0, "box": [x,y,w,h], "opacity": 1}, {"t": 0.45, "box": […], "opacity": 0,
"ease": [0.65,0,0.35,1]}]`. `t` es relativo al inicio de la capa (segundos de ronda): la primera clave va en 0 y las demás
en orden estrictamente creciente. `ease` es `"linear"`, `"inOut"` o un cubic-bezier con x1 y x2 entre 0 y 1, y se aplica
el de la clave de llegada. `radius` es una máscara redondeada que sigue a la caja: reemplaza al PNG de fondo con
agujeros, así que el fondo va como imagen lisa debajo. `ronda.py` escala `box`, `keys[].box` y `radius` al tamaño de
salida y pasa `t`, `opacity`, `ease`, `fit` y `focus` tal cual.

Una capa de video puede cruzar un cambio de layout mientras su fuente siga continua: así la animación queda dentro de
una sola capa. Un cambio sin transición es un corte: dos capas.

`armar` no escribe en el manifiesto una capa que dura menos de un cuadro de la ronda (`1/fps`) ni una fuera de
`[0, duration]`: la descarta y avisa por stderr (una sin claves que se pasa un poco del final se recorta a `duration`). Con
`words`, una línea que queda sin tiempo porque otro hablante empieza en el mismo instante tampoco se dibuja.

La salida es `manifest.json` con el contrato de Frameback. Los medios van en `media/`, enlazados desde la caché.

## Traductores incluidos

La skill trae el traductor de cada composición pública de `remotion/` con video y tiempo. Todos usan la misma ronda de
dos pasos (`traducir` → `armar`), reciben las props que ya usa el render final y comparten `remotion/src/ronda-comun.ts`
(mapa de tiempos, resolución de fuentes, ventanas de gráficos, subtítulos).

| Composición | Traductor | Salida de `armar` sin `--size` |
|---|---|---|
| `GboLongform` | `remotion/src/long/ronda.ts` | 1440x810 |
| `GboReel` | `remotion/src/reel/ronda.ts` | 576x1024 |
| `GboVertical` | `remotion/src/ronda-vertical.ts` | 576x1024 |
| `GboMontage` | `remotion/src/reel/ronda-montage.ts` | 576x1024 |

Los `Still` (`GboThumb`, `GboCover*`) no tienen ronda: no tienen tiempo. Sin `--size`, `armar` deriva el tamaño de
`design`; con `--size` manda lo que pases, que debe mantener esa proporción.

```bash
python3 scripts/ronda.py traducir remotion/src/long/ronda.ts props.json -o edit/escena.json \
  --opciones '{"public": "/ruta/al/public", "audio": {"path": "/ruta/mezcla.wav"}}'
python3 scripts/ronda.py revisar edit/escena.json
~/Developer/video-use/.venv/bin/python scripts/ronda.py armar edit/escena.json -o entregas/<pieza>/<…>_v01.round
```

**La prop `ronda`.** Lo que tiene diseño no se copia: cada composición tiene una prop opcional `ronda` que le pide solo una
parte (`"graficos"`: sin video ni captions y con fondo transparente; `"pildora"` / `"topic"`: la píldora persistente;
`"fin"`: la tarjeta final, que va sobre los subtítulos). Sin la prop, la composición se renderiza idéntica a antes (0 píxeles
distintos en los stills de comparación). Los clips de gráficos se piden solo en las ventanas con algo visible, unidas si
están a menos de `unir` segundos (def. 1), y sus props llevan solo lo que se ve en la ventana. Lo que pasa mucho tiempo
quieto (píldora de capítulo, píldora de tema) va como still.

**Opciones** (todas opcionales, en `--opciones`):

| Opción | Qué hace |
|---|---|
| `desde`, `hasta` | tramo de las props (s) que entra en la ronda; el 0 de la ronda es `desde` |
| `speed` | aceleración posterior al render (def. 1) |
| `fuentes` | mapa prefijo (o nombre exacto) → carpeta (o archivo) local para los `video` de las props; sin coincidencia, una ruta relativa se busca en `public` y una absoluta va tal cual |
| `public` | el `--public-dir` con el que se renderiza. `traducir` lo anota en cada capa `remotion`: al armar, el bundle lleva el `public/` del proyecto más los archivos de esta carpeta que nombran las props (ante el mismo nombre ganan estos); la carpeta no se copia entera |
| `audio` | `{"path", "start"?}` mezcla ya hecha (`start` = segundo del archivo que corresponde al 0 de las props) o `false`. Sin esto, `GboVertical` y `GboMontage` usan el audio de su video; `GboLongform` y `GboReel` lo silencian y la ronda sale muda, con aviso en `notas` |
| `subs` | `false` quita los subtítulos |
| `tipografia` | `.ttf` de los subtítulos (Pillow lo necesita), o mapa peso → ruta (`{"700": …, "800": …}`). Def.: `<proyecto>/fonts/<Familia>-<peso>.ttf` |
| `casillas` | `true`, o `{"chapter-pill": bool, "subtitles": bool}` para forzar el valor inicial: casillas en la página de la versión (ver abajo). Def. `false`: la escena sale como siempre. **Antes de pasarla, corre `ronda.py soporta live.options`** |
| `unir` | ventana mínima entre clips de gráficos, en s de props (def. 1) |
| `zooms` | solo `GboMontage`: `false` deja el video fijo, sin punch-zoom |

**Casillas y prop `pildora`.** Con `casillas`, los traductores ponen `group` en las capas y declaran solo las opciones
que tengan capas:

| `id` | Texto | Quién la trae | Valor inicial |
|---|---|---|---|
| `chapter-pill` | Píldora de capítulo | `GboLongform` | encendida salvo `pildora: false` en las props |
| `subtitles` | Subtítulos | los cuatro traductores | encendida (salen de `props.captions`) |

Con `casillas`, la píldora va siempre en la ronda, aunque las props digan `pildora: false`, para poder encenderla. Sin
`casillas` y con `pildora: false`, no va. La píldora de tema de `GboReel` no tiene casilla.

`GboLongform` acepta la prop `pildora` (def. encendida; `false` no dibuja la píldora de capítulo), así el render en alta
respeta lo elegido: `pildora` según la casilla y `captions: []` si se apagaron los subtítulos. La prop quita la píldora
persistente; la que la tarjeta de capítulo forma al salir es parte de esa transición y sigue igual, en la ronda y en el
render.

**Al aprobar.** `review.final_requested` trae `options` con el valor de cada casilla. El sidecar del render en alta debe
declarar lo que aplicó (p. ej. `"options": {"chapter-pill": true, "subtitles": false}`, junto a `renderOf`): si falta o
difiere, `frameback final deliver` lo rechaza (`options_differ`). Lo escribe `borrador.py sellar <render> --de
<…_vNN.round> --aplicado chapter-pill=true subtitles=false`, con todas las opciones y con lo que de verdad aplicaste al
renderizar (`references/frameback.md` § Revisar en baja y aprobar en alta).

Un traductor de perfil que ofrezca las mismas casillas usa los mismos `id`. Si sus subtítulos salen de una transcripción
que el render final no quema, nacen apagados; si el creador los enciende, hay que agregarlos a las props del render.

**Preguntar antes: `ronda.py soporta`.** Un Frameback sin soporte de opciones las ignora y **dibuja todas las capas**;
por eso `casillas` va apagado por defecto. `traducir` y `armar` no consultan ningún servidor: quien edita pregunta al
puerto donde va a abrir la versión.

```bash
python3 scripts/ronda.py soporta live.options --port 4747
```

Consulta `http://127.0.0.1:<puerto>/api/health` (2 s de espera, sin proxy); sin `--port` prueba de 4747 a 4756. Dice «sí» y sale con 0 solo si contesta un
Frameback cuya lista `supports` incluye lo pedido; si no, dice «no» con el motivo y sale con 1. No mira el número de
versión. Valores conocidos: `live`, `live.approve`, `live.options`, `live.audio-tracks`, `live.track-volume`. Puede haber varios servidores vivos con soporte
distinto: la respuesta vale solo para ese puerto.

- **Si dice «sí»**, pasa `casillas`.
- **Si dice «no»**, no pases `casillas`, ni pidas como capas los subtítulos que solo iban para esa casilla (los que el
  render final no lleva): se verían siempre.

**Cómo se traduce cada cosa.**

- *Video.* `GboLongform` y `GboReel`: una capa a pantalla completa con `fit: cover`. `GboVertical`: el split screen
  (ventana de alto 1920 − 960·k con el cuadro subido 80·k) es `fit: cover` con foco `[0.5, 80/960]` en una caja que baja y
  sube con `keys` y la curva cúbica de la composición. `GboMontage`: cada punch-zoom es una caja `[ox·W(1−s), oy·H(1−s), W·s,
  H·s]` con dos claves; la caja se sale del cuadro, igual que `transform: scale` (comprobar que Frameback la acepta).
- *Captions.* Una capa `subs` por estilo, con la tipografía, el tamaño, los colores y el radio de la composición (y el naranjo del
  chunk del CTA en `GboVertical`/`GboMontage`). Van **fijos por línea**: se pierden el resalte de la palabra enfática, el
  atenuado de las palabras aún no dichas, la entrada con resorte y la sombra; el vidrio de `GboLongform` (`backdrop-filter`) sale
  como papel al 84 % sin desenfoque. En `GboVertical` los captions viajan por la costura del split: en la ronda van a y = 1340
  fuera del split y a y = 1070 dentro. Se ocultan donde la composición los oculta (tarjetas que cubren, tarjeta final).
- *Portada (`cover`, `coverFrames`).* No entra en la ronda: el traductor la ignora y la ronda empieza en el contenido. La
  portada se pone al renderizar en alta, como siempre.
- *Audio.* La mezcla llega hecha (ver `audio`; `desde` y `speed` mueven su inicio), o el traductor escribe `audio` como
  lista de pistas (§ Pistas de audio) con los tiempos ya en segundos de la versión.

## Caché y disco

- La caché vive en el taller: `<proyecto>/edit/rondas/` (o `--cache`). Las claves son por contenido: ruta, tamaño y
  fecha de la fuente, las props o el texto.
- La ronda enlaza los medios con hardlinks. Si la ronda queda en otro volumen, los copia; Frameback no distingue una
  cosa de la otra. Un symlink se rechaza siempre.
- Borrar una ronda no libera los medios mientras otra ronda o la caché los usen. `python3 scripts/ronda.py limpiar
  edit/rondas` borra de la caché solo lo que ya no enlaza ninguna ronda. Una ronda copiada a otro volumen no cuenta como
  enlace.
- **Caché por contenido.** Cada archivo nuevo se guarda además en `<caché>/contenido/<sha256[:32]><ext>`. Si otra
  clave ya había producido exactamente los mismos bytes (las entradas cambian, el resultado no), el archivo de la clave
  pasa a ser un hardlink al que ya existía y el recién hecho se descarta: el disco guarda una sola copia. `armar` y
  `mezclar` informan « · N iguales a otro ya guardado». Si el hardlink falla (otro disco), todo sigue como antes. Las
  cachés y rondas viejas no se migran. `limpiar` cuenta los nombres que la caché misma le da a un archivo (clave y
  almacén): lo conserva si algo más (una ronda) lo enlaza y, si no, borra todos sus nombres.
- **Huella del código de Remotion.** La clave de una capa `remotion` lleva la huella del código del entry: el contenido
  de los archivos que el entry importa de verdad (esbuild del proyecto con `--bundle --metafile`, paquetes de
  `node_modules` como externos, imágenes, fuentes, audio y video como archivos), todo `public/`, `package.json`,
  `tsconfig.json`, `remotion.config.*` y las versiones de `remotion` y `@remotion/*`, más las carpetas de `code` como
  siempre. Un archivo que nadie importa (scripts, datos, pruebas, notas) ya no rehace las animaciones. Si esbuild falla
  o no está, avisa y la huella cubre todo el proyecto (más amplia: ante la duda, se rehace). Se calcula una vez por entry
  y por armado.

## Topes de Frameback

Por ronda: 5000 capas, 16 visibles a la vez, 16 fuentes de video a la vez, hasta 3 h, `manifest.json` de hasta 4 MiB y
4000 archivos distintos. Claves: hasta 8 por capa y 20 000 en total, cajas de al menos 2×2 px, una transición dura al
menos 0,2 s y por ahora se animan como máximo 4 capas a la vez (Frameback lo está midiendo). El tamaño de salida es como
máximo 1920×1080. Sin `--size` sale de la proporción de `design`, en píxeles pares: lado largo de hasta 1440 en
horizontal o cuadrado (16:9 → 1440×810) y de hasta 1024 en vertical (9:16 → 576×1024). `ronda.py revisar <escena>`
cuenta capas, fuentes, claves y capas animadas a la vez sin armar nada.

Un episodio de 48 min con subtítulos y dos cámaras ronda las 3000 capas.

## Lo que el motor no hace

- No dibuja texto: por eso los subtítulos van como imágenes.
- No mezcla audio por su cuenta: la mezcla llega hecha (`audio: {path}`) o se declara en pistas (`audio` como lista) y
  Frameback las suma en vivo; sin esa capacidad, `ronda.py` las mezcla en una al armar.
- No anima el foco ni el recorte por sí mismo: un `focus` que cambia se parte en capas de foco fijo.
- El motor de la prueba de la fase A no entiende `keys`, `fit` ni `radius`: con él, las cajas animadas no se ven.

## Requisitos

ffmpeg y ffprobe; Pillow para los subtítulos (está en el venv de video-use); `npx remotion` para las capas `remotion`.
