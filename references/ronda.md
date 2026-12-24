# Ronda en vivo: revisar sin renderizar

Una **ronda** es una versión que Frameback arma en el Mac mientras el creador mira, a partir de un manifiesto. El
manifiesto dice qué tramo de cada cámara va en qué caja, qué imagen o clip con alfa va encima, y cuál es la mezcla.
Mover un corte, un rótulo o un gráfico es reescribir segundos en el manifiesto, sin volver a renderizar. El render en
alta se hace **una sola vez**, cuando el creador aprueba, desde los mismos datos.

El motor y su contrato son de Frameback (BL-166 y BL-169, spec «Contrato del manifiesto»). En la skill viven el formato
neutro (la **escena**), `scripts/ronda.py` y el archivado de rondas en `deliver.py`.

## Flujo

1. **El traductor de la composición** convierte sus props en `escena.json` (`ronda.py traducir`, ver abajo). Las mismas
   props alimentan después el render final, así que lo que se aprueba es lo que se renderiza.
2. `python3 scripts/ronda.py armar edit/escena.json -o entregas/<pieza>/<base>_<pieza>[_<ratio>]_vNN.round`. El número
   viene de `deliver.py --next`; una ronda usa el mismo contador que los MP4.
3. `frameback open entregas/<pieza>/<…>_vNN.round`, igual que con un MP4: la revisión queda en
   `entregas/<pieza>/review/<stem>/` y los comentarios pasan de una versión a otra. Al entregar la siguiente versión
   (ronda o MP4) se escribe `nextVideo` y `deliver.py` mueve la carpeta y su revisión juntas a `anteriores/`.
4. Con cada ronda de comentarios: cambias las props, el traductor vuelve a escribir la escena y armas `vNN+1`. Lo que
   no cambió sale de la caché, así que una ronda nueva tarda segundos. Lo único que se vuelve a hacer es un clip de
   Remotion cuyas props o código cambiaron, o un subtítulo con texto nuevo.
5. Al aprobar: render en alta desde las props, como siempre (`references/frameback.md` § Revisar en baja y aprobar en
   alta).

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

**Fidelidad de tiempo.** Una composición que trabaja en cuadros enteros (`Sequence from`, `startFrom` de un video) coloca cada
pieza y su fuente en cuadros redondeados, y la fuente se ve en `off + t` con `off = (round(srcFrom·fps) − round(from·fps)) / fps`,
que se aparta de `srcFrom − from` hasta un cuadro. El traductor debe usar ese mismo `off` y esos mismos bordes de pieza al
escribir `srcStart`, `start` y `end`; si usa los segundos sin redondear, la ronda y el render final quedan separados por
hasta un cuadro de la composición.

Una composición sin traductor no tiene ronda en vivo: se revisa con render, como siempre. Los perfiles no traen código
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
    {"kind": "subs", "id": "sub", "z": 10,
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
| `remotion` | `id`, `entry`, `composition`, `props`, `frames` [a,b] (cuadros de la composición), `still?`, `code` (carpetas extra que el entry importa), `speedup` (def. true), `start`, `end`, `box?`, `z` | Renderiza ese tramo con alfa a la escala de la ronda y lo acelera por `speed`; con `"still": true`, un PNG del cuadro `a` que va como `image`. Empaqueta el entry una sola vez por armado. La clave de caché incluye las props, los cuadros y el código |
| `subs` | `words` [{text,start,end,who}] o `lines` [{text,start,end}]; `style` {`font`, `size`, `color`, `bg`, `radius`, `pad`, `bottom`, `max_chars`, `gap`, `tail`} | Un PNG por línea, centrado abajo. Con `words`, la línea se corta por largo, por pausa o por cambio de hablante |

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

## Caché y disco

- La caché vive en el taller: `<proyecto>/edit/rondas/` (o `--cache`). Las claves son por contenido: ruta, tamaño y
  fecha de la fuente, las props o el texto.
- La ronda enlaza los medios con hardlinks. Si la ronda queda en otro volumen, los copia; Frameback no distingue una
  cosa de la otra. Un symlink se rechaza siempre.
- Borrar una ronda no libera los medios mientras otra ronda o la caché los usen. `python3 scripts/ronda.py limpiar
  edit/rondas` borra de la caché solo lo que ya no enlaza ninguna ronda. Una ronda copiada a otro volumen no cuenta como
  enlace.

## Topes de Frameback

Por ronda: 5000 capas, 16 visibles a la vez, 16 fuentes de video a la vez, hasta 3 h, `manifest.json` de hasta 4 MiB y
4000 archivos distintos. Claves: hasta 8 por capa y 20 000 en total, cajas de al menos 2×2 px, una transición dura al
menos 0,2 s y por ahora se animan como máximo 4 capas a la vez (Frameback lo está midiendo). El tamaño de salida es como
máximo 1920×1080; por defecto es 1440×810. `ronda.py revisar <escena>` cuenta capas, fuentes, claves y capas animadas a
la vez sin armar nada.

Un episodio de 48 min con subtítulos y dos cámaras ronda las 3000 capas.

## Lo que el motor no hace

- No dibuja texto: por eso los subtítulos van como imágenes.
- No mezcla audio: la mezcla llega hecha.
- No anima el foco ni el recorte por sí mismo: un `focus` que cambia se parte en capas de foco fijo.
- El motor de la prueba de la fase A no entiende `keys`, `fit` ni `radius`: con él, las cajas animadas no se ven.

## Requisitos

ffmpeg y ffprobe; Pillow para los subtítulos (está en el venv de video-use); `npx remotion` para las capas `remotion`.
