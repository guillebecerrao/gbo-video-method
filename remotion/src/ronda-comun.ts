// Piezas comunes de los traductores de ronda en vivo (gbo-video, references/ronda.md § «Traductores incluidos»).
//
// Cada composición pública tiene su traductor junto a ella (long/ronda.ts, reel/ronda.ts, reel/ronda-montage.ts,
// ronda-vertical.ts). Los cuatro comparten esto: el mapa de tiempos, la resolución de fuentes, las ventanas de gráficos,
// las capas `remotion` y el estilo de los subtítulos. Nada de aquí dibuja: lo que tiene diseño lo pide cada traductor a
// su composición con la prop `ronda`.
import { existsSync } from "node:fs";
import { join } from "node:path";
import { theme } from "./theme";

export type Box = [number, number, number, number];
export type Iv = [number, number];

// z de las capas: video abajo, stills persistentes, gráficos, subtítulos, y lo que va por encima de los subtítulos
export const Z = { video: 0, still: 1, graficos: 8, subs: 10, fin: 20, encima: 30 };

export type OpcionesComunes = {
  desde?: number;        // segundo de las props donde empieza la ronda (def. 0)
  hasta?: number;        // segundo de las props donde termina (def. durationSec)
  speed?: number;        // aceleración posterior al render (def. 1)
  // Cómo llegar a los archivos que nombran las props (rutas de staticFile o URLs). Clave = prefijo (o nombre exacto) →
  // carpeta (o archivo) local. Sin coincidencia, una ruta absoluta va tal cual y una relativa se busca en `public`.
  fuentes?: Record<string, string>;
  public?: string;       // el --public-dir con el que se renderiza (para las rutas relativas)
  // Mezcla ya hecha. `path` es la mezcla completa y `start` el segundo de ese archivo que corresponde al segundo 0 de las
  // props (def. 0). `false` = ronda muda. Si falta: las composiciones cuyo video lleva audio (GboVertical, GboMontage) usan
  // el audio del propio video; las que lo silencian (GboLongform, GboReel) quedan mudas y lo avisan en `notas`.
  audio?: false | { path: string; start?: number };
  subs?: boolean;        // subtítulos con el estilo de la composición (def. true si las props traen captions)
  // Tipografía de los subtítulos (la ronda los pinta como imagen con Pillow, que necesita un .ttf): una ruta, o un mapa
  // peso → ruta, p. ej. {"700": "…/Archivo-700.ttf", "800": "…/Archivo-800.ttf"}. Def.: <proyecto>/fonts/<Familia>-<peso>.ttf
  tipografia?: string | Record<string, string>;
  proyecto?: string;     // proyecto de Remotion (def. env RONDA_PROYECTO, que pone ronda.py)
  fps?: number;          // de la ronda (def. 30)
  unir?: number;         // s de props: ventanas de gráficos más cerca que esto van en un solo clip (def. 1)
  // Casillas en la versión en vivo (píldora de capítulo, subtítulos) para encenderlas o apagarlas sin rearmar. Def. false:
  // un Frameback sin soporte de opciones las ignora y dibuja todas las capas (`ronda.py soporta live.options`). Un objeto
  // fuerza el valor inicial.
  casillas?: Casillas;
};

// Ids estables: Frameback conserva lo que el creador marcó en las versiones siguientes que repiten el id.
const CASILLAS = { "chapter-pill": "Píldora de capítulo", subtitles: "Subtítulos" };
export type Casilla = keyof typeof CASILLAS;
export type Casillas = boolean | Partial<Record<Casilla, boolean>>;

// `grupo(id)` va esparcido en la capa (vacío sin casillas, así la escena sale igual que antes) y `opciones(layers)` en la
// escena: solo las de los grupos que tengan capas, con el default de la composición salvo que las opciones lo fuercen.
export function casillas(o: Casillas | undefined, defaults: Partial<Record<Casilla, boolean>> = {}) {
  const on = !!o;
  const forzados: Partial<Record<Casilla, boolean>> = typeof o === "object" && o ? o : {};
  for (const [k, v] of Object.entries(forzados)) {
    if (!(k in CASILLAS) || typeof v !== "boolean") {
      throw new Error(`opciones.casillas: ${k} no vale; solo ${Object.keys(CASILLAS).join(", ")}, con true o false`);
    }
  }
  return {
    on,
    grupo: (id: Casilla): { group?: Casilla } => (on ? { group: id } : {}),
    opciones: (layers: Record<string, unknown>[]) => {
      const list = (Object.keys(CASILLAS) as Casilla[]).filter((id) => layers.some((L) => L.group === id))
        .map((id) => ({ id, label: CASILLAS[id], groups: [id], default: forzados[id] ?? defaults[id] ?? true }));
      return list.length ? { options: list } : {};
    },
  };
}

export const r3 = (x: number) => Math.round(x * 1000) / 1000;

export const union = (xs: Iv[], gap = 0): Iv[] => {
  const s = xs.filter(([a, b]) => b > a).sort((p, q) => p[0] - q[0]);
  const out: Iv[] = [];
  for (const [a, b] of s) {
    const last = out[out.length - 1];
    if (last && a <= last[1] + gap) last[1] = Math.max(last[1], b); else out.push([a, b]);
  }
  return out;
};
export const minus = (xs: Iv[], ys: Iv[]): Iv[] => {
  let cur = union(xs);
  for (const [c, d] of union(ys)) {
    cur = cur.flatMap(([a, b]): Iv[] => (d <= a || c >= b ? [[a, b]]
      : ([[a, Math.min(b, c)], [Math.max(a, d), b]] as Iv[]).filter(([p, q]) => q - p > 1e-6)));
  }
  return cur;
};
export const overlaps = (a: number, b: number) => (x: { from: number; to: number }) => x.from < b && x.to > a;

export const rgba = (c: string, alpha?: number): number[] => {
  const h = c.trim().match(/^#([0-9a-f]{6})$/i);
  if (h) return [0, 2, 4].map((i) => parseInt(h[1].slice(i, i + 2), 16)).concat(Math.round(255 * (alpha ?? 1)));
  const m = c.match(/rgba?\(([^)]+)\)/);
  const v = (m ? m[1] : c).split(",").map((x) => parseFloat(x));
  return [v[0], v[1], v[2], Math.round(255 * (alpha ?? (v.length > 3 ? v[3] : 1)))];
};

export type Contexto = ReturnType<typeof contexto>;

export function contexto(props: { durationSec: number }, o: OpcionesComunes,
  c: { comp: string; W: number; H: number; fpsComp: number }) {
  const proyecto = o.proyecto ?? process.env.RONDA_PROYECTO;
  if (!proyecto) throw new Error("falta el proyecto de Remotion: opciones.proyecto o RONDA_PROYECTO (lo pone ronda.py)");
  const entry = join(proyecto, "src", "index.ts");
  const desde = o.desde ?? 0;
  const hasta = Math.min(o.hasta ?? props.durationSec, props.durationSec);
  if (!(hasta > desde)) throw new Error(`tramo vacío: desde ${desde} hasta ${hasta}`);
  const speed = o.speed ?? 1;
  const rt = (t: number) => r3((t - desde) / speed);   // segundo de las props → segundo de la ronda
  const duration = rt(hasta);
  const notas: string[] = [];
  const { W, H, fpsComp } = c;

  const sources: Record<string, { path: string }> = {};
  const srcId: Record<string, string> = {};
  const resolve = (src: string): string => {
    for (const [pre, dir] of Object.entries(o.fuentes ?? {})) {
      if (src === pre) return dir;
      if (src.startsWith(pre)) return join(dir, decodeURIComponent(src.slice(pre.length)));
    }
    if (/^https?:\/\//.test(src)) throw new Error(`${src}: ninguna entrada de opciones.fuentes cubre esa URL`);
    if (src.startsWith("/")) return src;
    if (!o.public) throw new Error(`${src}: ruta relativa sin opciones.public (el --public-dir) ni opciones.fuentes`);
    return join(o.public, src);
  };
  const sourceOf = (src: string) => {
    if (srcId[src]) return srcId[src];
    const path = resolve(src);
    let id = (path.split("/").pop() ?? "src").replace(/\.[^.]+$/, "").replace(/[^A-Za-z0-9_-]/g, "_");
    for (let k = 2; sources[id] && sources[id].path !== path; k++) id = `${id}_${k}`;
    sources[id] = { path };
    return (srcId[src] = id);
  };

  // Capa de video del tramo [a, b] de las props (la fuente avanza a la par: las props están en el tiempo del video).
  const video = (src: string, a: number, b: number, extra: Record<string, unknown>) => ({
    kind: "video", source: sourceOf(src), start: rt(a), end: rt(b), srcStart: r3(a), fit: "cover", focus: [0.5, 0.5],
    box: [0, 0, W, H], z: Z.video, ...extra,
  });

  const remotion = (id: string, p: Record<string, unknown>, frames: [number, number], start: number, end: number, z: number,
    still = false, extra: Record<string, unknown> = {}) => ({
    kind: "remotion", id, entry, composition: c.comp, props: p, frames, ...(still ? { still: true } : {}), start, end, z, ...extra,
  });

  // Ventanas [a, b] (s de props) → clips de la composición solo en esos tramos, unidas si están a menos de `unir`.
  // `mk(a, b, duracionProps)` devuelve las props del clip: conviene que lleven solo lo que se ve en la ventana, porque la
  // clave de caché son esas props.
  const clips = (prefix: string, wins: Iv[], mk: (a: number, b: number, durationSec: number) => Record<string, unknown>,
    z: number) => {
    const out: Record<string, unknown>[] = [];
    for (const [a, b] of union(wins.map(([x, y]) => [Math.max(x, desde), Math.min(y, hasta)] as Iv), o.unir ?? 1)) {
      const fa = Math.round(a * fpsComp), fb = Math.max(fa, Math.round(b * fpsComp) - 1);
      const start = Math.max(0, rt(fa / fpsComp)), end = Math.min(duration, rt((fb + 1) / fpsComp));
      if (!(end > start)) continue;
      out.push(remotion(`${prefix}-${fa}`, mk(a, b, (fb + 2) / fpsComp), [fa, fb], start, end, z));
    }
    return out;
  };
  // Un still de la composición en un cuadro estable, mostrado de `a` a `b` (s de props).
  const still = (id: string, p: Record<string, unknown>, frameT: number, a: number, b: number, z: number) => {
    const f = Math.round(frameT * fpsComp);
    return remotion(id, { ...p, durationSec: (f + 2) / fpsComp }, [f, f], rt(a), rt(b), z, true);
  };

  // Audio: mezcla de las opciones, o el del propio video (si `propio` y la ronda va a 1x), o nada.
  const audio = (propio: string | null, silenciada: boolean) => {
    if (o.audio) return { path: o.audio.path, start: r3((o.audio.start ?? 0) + desde / speed) };
    if (o.audio === false) return undefined;
    if (propio && speed === 1) return { path: propio, start: r3(desde) };
    notas.push(silenciada
      ? "ronda muda: el video de esta composición va silenciado; pasa opciones.audio con la mezcla"
      : "ronda muda: con speed distinto de 1 el audio del video no sirve; pasa opciones.audio con la mezcla ya acelerada");
    return undefined;
  };

  const ttf = (weight: number): string => {
    const t = o.tipografia;
    const p = typeof t === "string" ? t : t?.[String(weight)]
      ?? join(proyecto, "fonts", `${theme.sans.replace(/["']/g, "").split(",")[0].trim().replace(/\s+/g, "")}-${weight}.ttf`);
    if (!existsSync(p)) throw new Error(`falta la tipografía de los subtítulos (${p}): pasa opciones.tipografia ` +
      `(ruta a un .ttf, o un mapa peso → ruta) o deja un .ttf en <proyecto>/fonts/`);
    return p;
  };

  // Subtítulos: líneas (s de props) menos los tramos donde la composición los esconde, ya en tiempo de ronda.
  const lineas = (xs: { text: string; start: number; end: number }[], ocultos: Iv[] = []) => {
    const out: { text: string; start: number; end: number }[] = [];
    for (const x of xs) {
      for (const [a, b] of minus([[Math.max(x.start, desde), Math.min(x.end, hasta)]], ocultos)) {
        if (rt(b) - rt(a) >= 0.04) out.push({ text: x.text, start: rt(a), end: rt(b) });
      }
    }
    return out;
  };

  return { proyecto, entry, desde, hasta, speed, rt, duration, notas, W, H, fpsComp, sources, resolve, video, remotion, clips, still,
    audio, ttf, lineas, fps: o.fps ?? 30, comp: c.comp };
}

// Estilo de subtítulo (`style` de la capa `subs`) para una burbuja con relleno `bg`, centrada en `yCenter` (px de diseño).
// La imagen mide size + 2·pad[1] de alto, así que el relleno vertical sale de la altura que tiene la burbuja en CSS.
export function estiloBurbuja(ctx: Contexto, o: { weight: number; size: number; color: number[]; bg: number[]; radius: number;
  pad: [number, number]; yCenter: number }) {
  const h = o.size + 2 * o.pad[1];
  return { font: ctx.ttf(o.weight), size: o.size, color: o.color, bg: o.bg, radius: o.radius, pad: o.pad,
    bottom: Math.round(ctx.H - o.yCenter - h / 2), max_chars: 200 };
}

// Los captions de Captions.tsx (GboVertical y GboMontage): burbuja "paper" o "dark", y la del CTA en naranjo.
export const esCta = (c: { cta?: boolean; words: { text: string }[] }) =>
  !!c.cta || c.words.some((w) => /^(s[ií]gueme|cr[eé]ate)/i.test(w.text.normalize("NFC")));

export function estiloCaption(ctx: Contexto, variant: "paper" | "dark", cta: boolean, yCenter: number) {
  if (variant === "dark") {
    return estiloBurbuja(ctx, { weight: 800, size: 58, color: rgba(cta ? theme.ink : theme.paper),
      bg: cta ? rgba(theme.naranjo) : rgba("rgba(16,20,24,0.88)"), radius: 20, pad: [28, 21], yCenter });
  }
  return estiloBurbuja(ctx, { weight: 700, size: 60, color: rgba(theme.ink), bg: rgba(cta ? theme.naranjo : theme.paperSoft),
    radius: 28, pad: [36, 23], yCenter });
}
