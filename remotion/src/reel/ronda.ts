// Traductor de ronda en vivo de GboReel (9:16, 1080×1920): props → escena de `ronda.py` (gbo-video, references/ronda.md).
//
//   python3 <skill>/scripts/ronda.py traducir remotion/src/reel/ronda.ts props.json -o edit/escena.json --opciones '{…}'
//   python3 <skill>/scripts/ronda.py armar edit/escena.json -o entregas/<pieza>/<…>_vNN.round      (sale a 576×1024)
//
// Qué hay en la ronda:
//  · video     una capa a pantalla completa (GboReel dibuja el video a 1080×1920), `fit: cover`.
//  · gráficos  clips de la misma composición con `ronda: "graficos"` (hook, paneles, tags y la entrada/salida de la píldora de
//              tema), solo en las ventanas con algo visible, unidas si están cerca.
//  · tema      la píldora de tema pasa mucho tiempo quieta: stills por lado (`ronda: "topic"`) solo donde no hay un clip de
//              gráficos, que ya la trae (también las entradas de 0,4 s al cambiar de lado y la salida de 0,3 s).
//  · subs      captions con el estilo de GboReel (burbuja oscura, Archivo 800), un chunk por línea.
//  · fin       la tarjeta final (`ronda: "fin"`), un clip desde end.from hasta el final, por encima de los subtítulos.
// En la ronda los captions van fijos por línea: pierden el resalte azul de la palabra enfática, el atenuado de las palabras
// aún no dichas y la entrada con resorte. Portada (`cover`): no entra en la ronda.
import { RChunk, ReelProps } from "./types";
import { Contexto, Iv, OpcionesComunes, Z, casillas, contexto, estiloBurbuja, minus, overlaps, rgba } from "../ronda-comun";
import { theme } from "../theme";

export type Opciones = OpcionesComunes;
const FPS = 30000 / 1001;   // Root.tsx

export function ronda(props: ReelProps, opciones: Opciones = {}) {
  const ctx: Contexto = contexto(props, opciones, { comp: "GboReel", W: 1080, H: 1920, fpsComp: FPS });
  const { rt, desde, hasta, duration, W, H } = ctx;
  const layers: Record<string, unknown>[] = [];
  const casilla = casillas(opciones.casillas);
  layers.push(ctx.video(props.video, desde, hasta, {}));

  const sinHook = { ...props.hook, from: 0, to: 0 };
  const base = { video: "", captions: [] as RChunk[], sides: props.sides, hook: props.hook, end: props.end };
  // ── gráficos ─────────────────────────────────────────────────────────────────────────────────────────────────
  const wins: Iv[] = [];
  wins.push([props.hook.from, props.hook.to + 0.6]);
  props.panels.forEach((p) => wins.push([p.from, p.to]));
  props.tags.forEach((g) => wins.push([g.from, g.to]));

  // Píldora de tema (Topic): opacidad = ramp(desde el inicio del tramo de `sides`, 0,4 s) · (1 - ramp(salida, 0,3 s))
  // tramos [a, b] con píldora en un mismo lado, y el instante estable del que sale su still
  const tramos: { a: number; b: number; quieta: number }[] = [];
  if (props.topic) {
    const p = props.topic;
    const segs = props.sides.map((s, i) => ({ a: s.from, b: i === props.sides.length - 1 ? Infinity : s.to }));
    for (const g of segs) {
      const a = Math.max(g.a, p.from), b = Math.min(g.b, p.to);
      if (b <= a) continue;
      wins.push([a, Math.min(a + 0.4, b)]);
      if (b === p.to) wins.push([Math.max(a, b - 0.3), b]);
      const sa = a + 0.4, sb = b === p.to ? b - 0.3 : b;
      // el cuadro del still nunca llega a `b`: ahí la píldora ya cambió de lado
      tramos.push({ a, b, quieta: Math.min((sa + sb) / 2, (Math.ceil(b * FPS) - 1) / FPS) });
    }
  }
  const graficos = ctx.clips("graficos", wins, (a, b, durationSec) => ({
    ...base, durationSec, ronda: "graficos",
    topic: props.topic && overlaps(a, b)(props.topic) ? props.topic : undefined,
    panels: props.panels.filter(overlaps(a, b)), tags: props.tags.filter(overlaps(a, b)),
  }), Z.graficos);
  layers.push(...graficos);
  // Los clips ya dibujan la píldora: el still va solo donde no hay clip, o se vería doble (sombra y alfa duplicados). Los
  // bordes se redondean a cuadros de la composición igual que en ctx.clips, para no dejar huecos ni solapes.
  const cuadro = (t: number) => rt(Math.round(t * FPS) / FPS);
  const conClip = graficos.map((c) => [c.start, c.end] as Iv);
  tramos.forEach(({ a, b, quieta }, i) => {
    const A = Math.max(0, cuadro(Math.max(a, desde))), B = Math.min(duration, cuadro(Math.min(b, hasta)));
    if (!(B > A)) return;
    minus([[A, B]], conClip).filter(([x, y]) => y - x >= 1 / ctx.fps - 1e-3).forEach(([x, y], k) => {
      layers.push({ ...ctx.still(`tema-${i}-${k}`, { ...base, topic: props.topic, panels: [], tags: [], ronda: "topic",
        hook: sinHook }, quieta, a, b, Z.still), start: x, end: y });
    });
  });

  // ── fin: la tarjeta final, encima de los subtítulos ───────────────────────────────────────────────────────────
  layers.push(...ctx.clips("fin", [[props.end.from, props.durationSec]], (_a, _b, durationSec) => ({
    ...base, durationSec, ronda: "fin", hook: sinHook, panels: [], tags: [] }), Z.fin));

  // ── subtítulos ───────────────────────────────────────────────────────────────────────────────────────────────
  if (opciones.subs !== false && props.captions.length) {
    const lines = ctx.lineas(props.captions.map((c) => ({ text: c.words.map((w) => w.text).join(" "), start: c.start, end: c.end })),
      [[props.end.from + 0.3, 1e9]]);   // GboReel los oculta desde end.from + 0,3
    const style = estiloBurbuja(ctx, { weight: 800, size: 58, color: rgba(theme.paper), bg: rgba("rgba(16,20,24,0.88)"),
      radius: 20, pad: [28, 21], yCenter: 1310 });   // CAP_Y de GboReel
    if (lines.length) layers.push({ kind: "subs", id: "sub", style, lines, z: Z.subs, ...casilla.grupo("subtitles") });
  }

  const escena: Record<string, unknown> = { version: 1, duration, fps: ctx.fps, speed: ctx.speed, design: [W, H],
    sources: ctx.sources, layers, ...casilla.opciones(layers) };
  const audio = ctx.audio(null, true);
  if (audio) escena.audio = audio;
  escena.notas = [...ctx.notas,
    "captions fijos por línea: sin resalte azul de la palabra enfática, sin atenuado de las no dichas, sin entrada con resorte, una sola línea (la burbuja de GboReel parte en dos si no cabe)"];
  return escena;
}
