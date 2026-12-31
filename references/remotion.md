# Remotion en el flujo

Remotion compone gráficos y captions animados sobre un corte YA hecho con video-use.
No reemplaza el corte.

## La plantilla `remotion/` de esta skill
La carpeta `remotion/` trae un proyecto Remotion que funciona: captions con énfasis, lower
third, paneles divididos, tarjeta de título, reel vertical, long form 16:9, portada de reel y
thumbnail de YouTube. Viene con la marca del autor como **ejemplo** (`src/theme.ts`).

**Primer uso (fase 7 por primera vez):**
1. Copiar la plantilla **dentro del perfil**, en `<perfil>/remotion/` (`$GBO_VIDEO_PROFILE/remotion` o
   `~/.config/gbo-video/remotion`), salvo que `perfil.md` → Remotion diga otra ruta o exista `GBO_REMOTION_DIR`.
   Así las reglas de estilo y los componentes que nacen de cada video viajan juntos: si el perfil es un repo
   git, una rama por video lleva ambas cosas y se integra de una vez. No trabajar dentro de la carpeta de la
   skill: al actualizarla se pisarían los cambios del creador.
2. `npm install` en la copia.
3. Reemplazar `src/theme.ts` con los valores del `marca.md` del perfil, incluido `monogram`
   (⏸ mostrar el diff al creador).
4. La copia es del creador: los componentes nuevos o ajustados se versionan con el perfil, no en esta
   skill. Lo que sirva a cualquiera vuelve a la plantilla como propuesta (issue o pull request), sin la marca.
5. Agregar `node_modules` al `.gitignore` del perfil si es un repo.

**Tras actualizar la skill**, `python3 scripts/modo_revision.py --plantilla` dice qué le falta a tu copia para revisar en
vivo (traductor, `src/ronda-comun.ts` o la prop `ronda` de cada composición) y desde qué archivo de la plantilla
portarlo. No la modifica ni avisa por diferencias de marca.

## Reel de montaje (`GboMontage` + `scripts/reel_render.py`)
Para reels guiados por la música (montaje a beats, a menudo con un objeto como protagonista):
`reel_render.py` arma el corte desde un EDL de segmentos (duración en beats con ajuste a la grilla, velocidad,
timelapse, audio ambiente o mudo), la música con licencia (intro apagada hasta el drop, stop, outro natural,
ducking) y los captions alineados por energía. Después renderiza `GboMontage` (captions, tarjetas, zooms y
flashes desde props) o, con `--captions ass`, quema los captions con ffmpeg sin Remotion. Ejemplo de EDL:
`templates/edl.reel.ejemplo.json`. SFX anclados a los props: `scripts/sfx_track.py` + `templates/sfx.ejemplo.json`.

Plugin opcional con conocimiento de Remotion para Claude Code:
```bash
claude plugin marketplace add remotion-dev/claude-code-plugin
claude plugin install remotion@remotion
```

**Licencia:** Remotion es gratis para individuos y empresas pequeñas, pero exige licencia
comercial a partir de cierto tamaño de empresa. Revisar las condiciones vigentes en
remotion.dev antes de usarlo comercialmente.

## Patrón de uso
1. video-use entrega `edit/corte.mp4` + transcript con timestamps por palabra (JSON).
2. Una composición (`GboVertical`, `GboReel`, `GboLongform`) recibe como props: ruta del video,
   palabras con tiempos, lista de énfasis y momentos de gráfico.
3. Componentes reutilizables:
   - `Captions` — chunks de 2–4 palabras, según `estilo.md`
   - paneles divididos con tarjetas/chips sincronizados por palabra
   - tarjeta de título y lower third, con los tokens de `src/theme.ts`
   (el punch-in se hace en ffmpeg, antes de Remotion)
4. Render: `npx remotion render GboReel entregas/reel/ia_charla-agentes_reel_9x16_v04.mp4 --props=edit/props.json` (entregable a `entregas/<pieza>/`; ver SKILL.md § Estructura de carpeta por video). Remotion no agrega el ratio: ponerlo a mano según el tamaño de la composición (`references/nombres.md`); `reel_render.py` lo hace solo

## Regla de carriles
- Captions simples quemados → ffmpeg / `scripts/gbo_render.py` (más rápido).
- Captions con énfasis animado, títulos, lower thirds, gráficos → Remotion.

## Thumbnail de YouTube y portada de reel
- Componentes: `GboThumb` (still 1280×720, long form) y `GboCover` (portada vertical del reel), con
  cuatro `layout`: `duo` (dos retratos en caja), `single` (un retrato a todo el ancho), `frame`
  (un frame del propio video a sangre completa, a menudo mejor que una portada diseñada) y `split`
  (dos frames 50/50 con corte vertical). Los ids `GboCoverSolo` y `GboCoverSplit` son alias de `frame` y `split`.
  Render: `npx remotion still GboThumb entregas/yt/publicacion/thumb-16x9/ia_charla-agentes_yt_thumb-16x9_v01.png --props=<json> --public-dir=edit`
  (las rutas de imagen en los props son relativas a `edit/`).
- Diseño de la plantilla: fondo oscuro, texto ≤ 5 palabras a la izquierda con acento, retratos a
  la derecha, monograma. La esquina inferior derecha queda libre (la tapa la duración de YouTube).
- El texto del thumbnail complementa el título, no lo repite. Verificar legibilidad a 320 px de ancho.
- **Elección de caras: buscar intriga, no solo "verse bien".**
  - Descartar primero lo que no favorece: mueca, boca a medio decir una palabra, ojos cerrados o
    pesados, labios fruncidos, media carcajada con párpados caídos.
  - Ojos bien abiertos y expresión con intención (ceja levantada, gesto) por sobre una sonrisa forzada.
  - Entre los que quedan, priorizar la emoción que genera curiosidad: cara pensativa, planteando
    una idea con fuerza mientras gesticula, intriga, escepticismo, sorpresa. La sonrisa amable
    es el último recurso.
  - Buscar en los momentos de mayor tensión del guion (desacuerdos, preguntas difíciles),
    no muestrear parejo todo el video. Manos gesticulando dentro del cuadro suman energía.
  - Proponer al menos una variante con emoción fuerte junto a la segura, explicando qué emoción busca cada una.
  - Sugerir en el checklist de grabación 3–4 s de "foto" al final de cada sesión (mirando a cámara,
    un par de expresiones): da material de portada sin depender del habla.
- El texto de la portada invita a ver el video; no revela la oferta, el dato ni el remate.

## Portada en el video (`withCover`)
- Las composiciones de video (`GboMontage`, `GboReel`, `GboVertical`, `GboLongform`) van envueltas en `withCover`
  (`src/CoverLead.tsx`): con los props `cover` (imagen relativa a `--public-dir`) y `coverFrames` (default 1), la
  portada ocupa los primeros `coverFrames` frames en una `Sequence` y la composición entera corre después, con sus
  props en tiempo del corte. `calculateMetadata` suma `coverFramesOf(props)` a la duración. Sin `cover`, nada cambia.
- `reel_render.py` pone esos props y verifica el número de frames: si la composición del perfil no está envuelta
  (copias anteriores a BL-010), se detiene en vez de entregar sidecars corridos. Para actualizar una copia: traer
  `src/CoverLead.tsx` y envolver la composición en `Root.tsx` como en la plantilla.
- Qué cover va, el cover art del MP4 y los tiempos de los sidecars: `references/frameback.md` § Portada en el video.
