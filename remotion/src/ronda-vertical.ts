// Traductor de ronda en vivo de GboVertical (9:16, 1080×1920): props → escena de `ronda.py` (gbo-video, references/ronda.md).
//
//   python3 <skill>/scripts/ronda.py traducir remotion/src/ronda-vertical.ts props.json -o edit/escena.json --opciones '{…}'
//   python3 <skill>/scripts/ronda.py armar edit/escena.json -o entregas/<pieza>/<…>_vNN.round      (sale a 576×1024)
//
// Qué hay en la ronda:
//  · video     GboVertical pone el video a 1080×1920 en una ventana que se achica de arriba hacia abajo en los `splits`
//              (alto 1920 - 960·k, k = envelope de 0,3 s) y sube el cuadro 80·k px. Eso es exactamente `fit: cover` con
//              foco [0.5, 80/960] en la caja [0, 0, 1080, 1920 - 960·k]: una capa por tramo, y en cada split la caja va con
//              `keys` (baja en 0,3 s, se queda, vuelve en 0,3 s) con la curva cúbica de la composición.
//  · gráficos  clips con `ronda: "graficos"` (lower third, panel del split, tarjeta de título), solo en sus ventanas.
//  · subs      captions con el estilo de Captions.tsx: burbuja "paper" o "dark" (captionStyle) y naranjo en el chunk del CTA.
//              En un split los captions viajan por la costura (y = 960 + 110·k): en la ronda van fijos, a y = 1340 fuera del
//              split y a y = 1070 dentro (a 0,15 s de cada borde); el salto de 270 px ocurre a mitad de la transición.
//              Se ocultan bajo la tarjeta de título y desde end.from + 0,3.
//  · fin       la tarjeta final (`ronda: "fin"`) por encima de los subtítulos.
// En la ronda los captions van fijos por línea: pierden el resalte azul de la palabra enfática (paper), el atenuado de las
// palabras aún no dichas (dark), la entrada de 0,12 s y la sombra. Portada (`cover`): no entra en la ronda.
import { Chunk, GboProps, Split } from "./types";
import { Contexto, Iv, OpcionesComunes, Z, casillas, contexto, esCta, estiloCaption, overlaps, r3 } from "./ronda-comun";
import { easeInOut } from "./theme";

export type Opciones = OpcionesComunes;
const FPS = 24;                                                    // Root.tsx
const EASE = [0.645, 0.045, 0.355, 1];                              // easeInOut cúbico de theme.ts como cubic-bezier
const FOCO_Y = 80 / 960;                                            // el cuadro sube 80·k px mientras la ventana pierde 960·k
const D = 0.3;                                                      // envelope(…, 0.3) de GboVertical

export function ronda(props: GboProps, opciones: Opciones = {}) {
  const ctx: Contexto = contexto(props, opciones, { comp: "GboVertical", W: 1080, H: 1920, fpsComp: FPS });
  const { rt, desde, hasta, duration, W, H } = ctx;
  const layers: Record<string, unknown>[] = [];
  const casilla = casillas(opciones.casillas);
  const notas: string[] = [];

  // ── video: tramos completos y tramos de split ─────────────────────────────────────────────────────────────────
  const env = (s: Split, t: number) => Math.min(easeInOut((t - s.from) / D), easeInOut((s.to - t) / D));
  const alto = (k: number) => Math.round(H - 960 * k);
  const splits = [...props.splits].sort((a, b) => a.from - b.from);
  let cur = desde;
  const completo = (a: number, b: number) => { if (b - a > 1e-6) layers.push(ctx.video(props.video, a, b, {})); };
  for (const s of splits) {
    const a = Math.max(s.from, cur), b = Math.min(s.to, hasta);
    if (b <= a) continue;
    completo(cur, a);
    // claves en los bordes de las rampas; k en cada una según el envelope de la composición
    const pts = [...new Set([a, s.from + D, s.to - D, b].map(r3))].filter((t) => t >= a && t <= b).sort((x, y) => x - y);
    const keys: { t: number; box: number[]; opacity: number; ease?: unknown }[] = [];
    pts.forEach((t, i) => {
      const k = env(s, t);
      const cambia = i > 0 && env(s, pts[i - 1]) !== k;   // rampa (curva cúbica) o meseta (lineal)
      let box = [0, 0, W, alto(k)];
      const tt = r3(rt(t) - rt(a));
      // el motor exige 0,2 s como mínimo entre dos cajas distintas: un recorte de rampa más corto queda en la caja anterior
      if (i > 0 && cambia && tt - keys[i - 1].t < 0.2) { box = keys[i - 1].box; notas.push(`split @${s.from}: una rampa recortada por desde/hasta quedó quieta`); }
      keys.push({ t: tt, box, opacity: 1, ...(i ? { ease: cambia ? EASE : "linear" } : {}) });
    });
    layers.push(ctx.video(props.video, a, b, { box: keys[0].box, focus: [0.5, FOCO_Y], keys }));
    cur = b;
  }
  completo(cur, hasta);

  // ── gráficos ─────────────────────────────────────────────────────────────────────────────────────────────────
  const wins: Iv[] = [];
  props.splits.forEach((s) => wins.push([s.from, s.to]));
  if (props.lowerThird) wins.push([props.lowerThird.from, props.lowerThird.to]);
  if (props.titleCard) wins.push([props.titleCard.from, props.titleCard.to]);
  layers.push(...ctx.clips("graficos", wins, (a, b, durationSec) => ({
    video: "", durationSec, captions: [], splits: props.splits.filter(overlaps(a, b)), ronda: "graficos",
    lowerThird: props.lowerThird && overlaps(a, b)(props.lowerThird) ? props.lowerThird : undefined,
    titleCard: props.titleCard && overlaps(a, b)(props.titleCard) ? props.titleCard : undefined,
  }), Z.graficos));

  // ── fin: la tarjeta final, encima de los subtítulos ───────────────────────────────────────────────────────────
  if (props.end) {
    const end = props.end;
    layers.push(...ctx.clips("fin", [[end.from, props.durationSec]], (_a, _b, durationSec) => ({
      video: "", durationSec, captions: [], splits: [], end, ronda: "fin" }), Z.fin));
  }

  // ── subtítulos ───────────────────────────────────────────────────────────────────────────────────────────────
  if (opciones.subs !== false && props.captions.length) {
    const variant = props.captionStyle ?? "paper";
    const ocultos: Iv[] = [];
    if (props.titleCard) ocultos.push([props.titleCard.from, props.titleCard.to]);
    if (props.end) ocultos.push([props.end.from + 0.3, 1e9]);
    // y de la costura: dentro de cada split (menos 0,15 s en cada borde) los captions van en 1070
    const dentro: Iv[] = splits.map((s) => [s.from + D / 2, s.to - D / 2] as Iv).filter(([a, b]) => b > a);
    const grupos = new Map<string, { cta: boolean; y: number; xs: { text: string; start: number; end: number }[] }>();
    for (const c of props.captions as Chunk[]) {
      const cta = esCta(c), text = c.words.map((w) => w.text).join(" ");
      const piezas: [Iv, number][] = [];
      const enSplit = dentro.flatMap((d) => {
        const a = Math.max(c.start, d[0]), b = Math.min(c.end, d[1]);
        return b > a ? [[a, b] as Iv] : [];
      });
      enSplit.forEach((iv) => piezas.push([iv, 960 + 110]));
      let fuera: Iv[] = [[c.start, c.end]];
      for (const iv of enSplit) fuera = fuera.flatMap(([a, b]): Iv[] => (iv[1] <= a || iv[0] >= b ? [[a, b]]
        : ([[a, iv[0]], [iv[1], b]] as Iv[]).filter(([p, q]) => q - p > 1e-6)));
      fuera.forEach((iv) => piezas.push([iv, 1340]));
      for (const [iv, y] of piezas) {
        const key = `${cta}-${y}`;
        if (!grupos.has(key)) grupos.set(key, { cta, y, xs: [] });
        grupos.get(key)!.xs.push({ text, start: iv[0], end: iv[1] });
      }
    }
    for (const [key, g] of grupos) {
      const lines = ctx.lineas(g.xs, ocultos);
      if (lines.length) layers.push({ kind: "subs", id: `sub-${key}`, style: estiloCaption(ctx, variant, g.cta, g.y), lines, z: Z.subs, ...casilla.grupo("subtitles") });
    }
  }

  const escena: Record<string, unknown> = { version: 1, duration, fps: ctx.fps, speed: ctx.speed, design: [W, H],
    sources: ctx.sources, layers, ...casilla.opciones(layers) };
  const audio = ctx.audio(ctx.resolve(props.video), false);   // el video lleva su audio
  if (audio) escena.audio = audio;
  escena.notas = [...ctx.notas, ...notas,
    "captions fijos por línea (sin resalte de la palabra enfática ni entrada de 0,12 s); en un split, y fija a 1070 en vez de viajar por la costura",
    "el fondo ink detrás del video no se pinta: en un split el panel cubre todo lo que deja libre la ventana"];
  return escena;
}
