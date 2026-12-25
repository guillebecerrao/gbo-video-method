// Traductor de ronda en vivo de GboMontage (9:16, 1080×1920): props → escena de `ronda.py` (gbo-video, references/ronda.md).
//
//   python3 <skill>/scripts/ronda.py traducir remotion/src/reel/ronda-montage.ts props.json -o edit/escena.json --opciones '{…}'
//   python3 <skill>/scripts/ronda.py armar edit/escena.json -o entregas/<pieza>/<…>_vNN.round      (sale a 576×1024)
//
// Qué hay en la ronda:
//  · video     una capa a pantalla completa (`fit: cover`), partida en cada punch-zoom. Un zoom (scale s alrededor de
//              ox,oy, de s0 a s1 con easeInOut cúbico) es la misma caja [ox·W(1-s), oy·H(1-s), W·s, H·s]: va como `keys`
//              (dos claves, curva cúbica). La caja se sale del cuadro (x e y negativos): es lo que hace la composición con
//              `transform: scale`. Con `opciones.zooms: false` el video queda fijo, sin zoom.
//  · gráficos  clips con `ronda: "graficos"` (tarjetas de ficha y flashes blancos), solo en sus ventanas.
//  · subs      captions de Captions.tsx (burbuja "dark" por defecto, o "paper"; naranjo en el chunk del CTA), en y = captionY.
// En la ronda los captions van fijos por línea: pierden el resalte de la palabra enfática, el atenuado de las palabras aún no
// dichas, la entrada de 0,12 s y la sombra. El audio es el del propio video. Portada (`cover`): no entra en la ronda.
import { Chunk } from "../types";
import { Contexto, Iv, OpcionesComunes, Z, casillas, contexto, esCta, estiloCaption, overlaps, r3 } from "../ronda-comun";
import { easeInOut } from "../theme";
import { Flash, MontageProps } from "./GboMontage";

export type Opciones = OpcionesComunes & { zooms?: boolean };
const FPS = 24;                              // Root.tsx; props.fps lo pisa
const EASE = [0.645, 0.045, 0.355, 1];       // easeInOut cúbico de theme.ts como cubic-bezier

export function ronda(props: MontageProps, opciones: Opciones = {}) {
  const fpsC = props.fps ?? FPS;
  const ctx: Contexto = contexto(props, opciones, { comp: "GboMontage", W: 1080, H: 1920, fpsComp: fpsC });
  const { rt, desde, hasta, duration, W, H } = ctx;
  const layers: Record<string, unknown>[] = [];
  const casilla = casillas(opciones.casillas);
  const notas: string[] = [];

  // ── video: tramos a escala 1 y un tramo por zoom ──────────────────────────────────────────────────────────────
  const escala = (z: MontageProps["zooms"][number], t: number) => z.s0 + (z.s1 - z.s0) * easeInOut((t - z.from) / (z.to - z.from));
  const caja = (z: MontageProps["zooms"][number], s: number) => {
    const ox = z.ox ?? 0.5, oy = z.oy ?? 0.5;
    return [Math.round(ox * W * (1 - s)), Math.round(oy * H * (1 - s)), Math.round(W * s), Math.round(H * s)];
  };
  const zooms = opciones.zooms === false ? [] : [...props.zooms].sort((a, b) => a.from - b.from);
  if (opciones.zooms === false && props.zooms.length) notas.push(`zooms desactivados (${props.zooms.length}): el video va fijo`);
  let cur = desde;
  const llano = (a: number, b: number) => { if (b - a > 1e-6) layers.push(ctx.video(props.video, a, b, {})); };
  for (const z of zooms) {
    const a = Math.max(z.from, cur), b = Math.min(z.to, hasta);
    if (b <= a) continue;   // fuera del tramo, o tapado por el zoom anterior (la composición usa el primero que encuentra)
    llano(cur, a);
    const s0 = escala(z, a), s1 = escala(z, b);
    if (rt(b) - rt(a) < 0.2) {   // el motor no anima menos de 0,2 s: queda quieto en la escala del medio
      layers.push(ctx.video(props.video, a, b, { box: caja(z, (s0 + s1) / 2) }));
      notas.push(`zoom @${z.from}: dura menos de 0,2 s de ronda, queda quieto`);
    } else {
      const keys = [{ t: 0, box: caja(z, s0), opacity: 1 }, { t: r3(rt(b) - rt(a)), box: caja(z, s1), opacity: 1, ease: EASE }];
      layers.push(ctx.video(props.video, a, b, { box: keys[0].box, keys }));
    }
    cur = b;
  }
  llano(cur, hasta);

  // ── gráficos ─────────────────────────────────────────────────────────────────────────────────────────────────
  const finFlash = (f: Flash) => f.at + (f.dur ?? 0.16);
  const wins: Iv[] = [];
  props.cards.forEach((c) => wins.push([c.from, c.to]));
  props.flashes.forEach((f) => wins.push([f.at, finFlash(f)]));
  layers.push(...ctx.clips("graficos", wins, (a, b, durationSec) => ({
    video: "", fps: props.fps, durationSec, captions: [], zooms: [], ronda: "graficos",
    cards: props.cards.filter(overlaps(a, b)), flashes: props.flashes.filter((f) => f.at < b && finFlash(f) > a),
  }), Z.graficos));

  // ── subtítulos ───────────────────────────────────────────────────────────────────────────────────────────────
  if (opciones.subs !== false && props.captions.length) {
    const variant = props.captionStyle ?? "dark";
    const y = props.captionY ?? 1340;
    for (const cta of [false, true]) {
      const lines = ctx.lineas((props.captions as Chunk[]).filter((c) => esCta(c) === cta)
        .map((c) => ({ text: c.words.map((w) => w.text).join(" "), start: c.start, end: c.end })));
      if (lines.length) layers.push({ kind: "subs", id: cta ? "sub-cta" : "sub", style: estiloCaption(ctx, variant, cta, y), lines,
        z: Z.encima, ...casilla.grupo("subtitles") });
    }
  }

  const escena: Record<string, unknown> = { version: 1, duration, fps: ctx.fps, speed: ctx.speed, design: [W, H],
    sources: ctx.sources, layers, ...casilla.opciones(layers) };
  const audio = ctx.audio(ctx.resolve(props.video), false);   // el video lleva su audio
  if (audio) escena.audio = audio;
  escena.notas = [...ctx.notas, ...notas,
    "captions fijos por línea (sin resalte de la palabra enfática, sin atenuado ni entrada)",
    "los zooms usan cajas que se salen del cuadro: comprobar que Frameback las acepta (opciones.zooms: false los quita)"];
  return escena;
}
