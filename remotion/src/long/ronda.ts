// Traductor de ronda en vivo de GboLongform (16:9): props → escena de `ronda.py` (gbo-video, references/ronda.md).
//
//   python3 <skill>/scripts/ronda.py traducir remotion/src/long/ronda.ts props.json -o edit/escena.json \
//       --opciones '{"public": "/ruta/al/public", "audio": {"path": "/ruta/mezcla.wav"}}'
//
// Qué hay en la ronda:
//  · video     una sola capa a pantalla completa (GboLongform dibuja el video a 1920×1080), `fit: cover`.
//  · gráficos  clips de la misma composición con `ronda: "graficos"` (sin video, sin captions, sin la píldora), solo en las
//              ventanas con algo visible (beats, lower thirds, tarjetas), unidas si están cerca.
//  · píldora   la píldora de capítulo pasa mucho tiempo quieta: va como un still por capítulo (`ronda: "pildora"`) bajo los
//              clips de gráficos, con el mismo fundido de salida y escondida bajo las tarjetas de título y cierre.
//  · subs      los captions (la composición los muestra enteros por chunk, sin animación) como imágenes, escondidos mientras
//              una tarjeta que no es `tag` cubre la pantalla.
// Portada inicial (`cover`/`coverFrames`): no entra en la ronda; el traductor la ignora (la ronda empieza en el contenido) y
// se pone al renderizar en alta.
import { LChunk, LongProps } from "./types";
import { Contexto, Iv, OpcionesComunes, Z, casillas, contexto, estiloBurbuja, minus, overlaps, r3, rgba } from "../ronda-comun";
import { theme } from "../theme";

export type Opciones = OpcionesComunes;

const PILL_EASE = [0.22, 1, 0.36, 1];   // la opacidad de ChapterPill es 1 - ramp(bezier 0.22,1,0.36,1): la misma curva
const FPS = 30000 / 1001;               // Root.tsx

export function ronda(props: LongProps, opciones: Opciones = {}) {
  const ctx: Contexto = contexto(props, opciones, { comp: "GboLongform", W: 1920, H: 1080, fpsComp: FPS });
  const { rt, desde, hasta, duration, W, H } = ctx;
  const layers: Record<string, unknown>[] = [];
  const casilla = casillas(opciones.casillas, { "chapter-pill": props.pildora !== false });

  // ── video: una capa, pantalla completa ────────────────────────────────────────────────────────────────────────
  layers.push(ctx.video(props.video, desde, hasta, {}));

  // ── gráficos ─────────────────────────────────────────────────────────────────────────────────────────────────
  const wins: Iv[] = [];
  props.beats.forEach((b) => wins.push([b.from, b.to]));
  props.lowerThirds.forEach((l) => wins.push([l.from, l.to]));
  props.cards.forEach((c) => wins.push([c.from, c.to]));
  layers.push(...ctx.clips("graficos", wins, (a, b, durationSec) => ({
    video: "", durationSec, captions: [], ronda: "graficos", chapters: props.chapters,
    beats: props.beats.filter(overlaps(a, b)), lowerThirds: props.lowerThirds.filter(overlaps(a, b)),
    cards: props.cards.filter(overlaps(a, b)),
  }), Z.graficos));

  // ── píldora: still por capítulo ───────────────────────────────────────────────────────────────────────────────
  // Se esconde mientras hay una tarjeta de título o de cierre (ChapterPill hidden={fullDark}).
  const fullDark: Iv[] = props.cards.filter((c) => c.kind === "title" || c.kind === "outro").map((c) => [c.from, c.to]);
  // Con casillas la píldora va siempre (para poder encenderla); sin ellas, `pildora: false` la deja fuera.
  for (const c of casilla.on || props.pildora !== false ? props.chapters : []) {
    const mid = (c.start + c.end) / 2;
    minus([[Math.max(c.start, desde), Math.min(c.end, hasta)]], fullDark).forEach(([a, b], k) => {
      if (!(rt(b) > rt(a))) return;
      const L = ctx.still(`pildora-${c.n}-${k}`, { video: "", captions: [], chapters: props.chapters, cards: [], beats: [],
        lowerThirds: [], ronda: "pildora" }, mid, a, b, Z.still) as Record<string, unknown>;
      const fade = r3(rt(c.end - 0.25) - rt(a));   // se apaga en 0,25 s al final del capítulo
      if (Math.abs(b - c.end) < 1e-6 && fade > 0 && r3(rt(b) - rt(a)) - fade >= 0.2) {
        L.box = [0, 0, W, H];
        L.keys = [{ t: 0, box: [0, 0, W, H], opacity: 1 }, { t: fade, box: [0, 0, W, H], opacity: 1, ease: "linear" },
          { t: r3(rt(b) - rt(a)), box: [0, 0, W, H], opacity: 0, ease: PILL_EASE }];
      }
      layers.push({ ...L, ...casilla.grupo("chapter-pill") });
    });
  }

  // ── subtítulos ───────────────────────────────────────────────────────────────────────────────────────────────
  if (opciones.subs !== false && props.captions.length) {
    // La composición los oculta mientras hay una tarjeta que no es `tag` (covering).
    const cubierto: Iv[] = props.cards.filter((c) => c.kind !== "tag").map((c) => [c.from, c.to]);
    const lines = ctx.lineas(props.captions.map((c: LChunk) => ({ text: c.words.map((w) => w.text).join(" "),
      start: c.start, end: c.end })), cubierto);
    // glass: papel al 84 % (el desenfoque del fondo, backdrop-filter, no se puede pintar en una imagen) y texto en tinta
    const style = estiloBurbuja(ctx, { weight: 700, size: 44, color: rgba(theme.ink), bg: rgba("rgba(248,249,250,0.84)"),
      radius: 18, pad: [26, 12], yCenter: H - 64 - 34 });
    if (lines.length) layers.push({ kind: "subs", id: "sub", style, lines, z: Z.encima, ...casilla.grupo("subtitles") });
  }

  const escena: Record<string, unknown> = { version: 1, duration, fps: ctx.fps, speed: ctx.speed, design: [W, H],
    sources: ctx.sources, layers, ...casilla.opciones(layers) };
  const audio = ctx.audio(null, true);
  if (audio) escena.audio = audio;
  escena.notas = [...ctx.notas,
    "captions: la composición los muestra enteros por chunk, sin animación: igual en la ronda; pierden el desenfoque del fondo (glass)",
    "el video se pide con fit cover; GboLongform lo estira a 1920×1080 si la fuente no es 16:9"];
  return escena;
}
