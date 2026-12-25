import type React from "react";
// NEUTRAL PLACEHOLDER BRAND: it belongs to nobody. Replace it with the values of your own marca.md (local profile)
// before publishing a video.
import { loadFont as loadSans } from "@remotion/google-fonts/Inter";
import { loadFont as loadSerif } from "@remotion/google-fonts/SourceSerif4";
import { loadFont as loadMono } from "@remotion/google-fonts/JetBrainsMono";

// Roles, whatever the colors are:
//   azul    = structure, emphasis
//   naranjo = action: ONE CTA per screen, nothing else uses it
const sans = loadSans("normal", { weights: ["500", "600", "700", "800"], subsets: ["latin", "latin-ext"] });
const serif = loadSerif("normal", { weights: ["400", "500"], subsets: ["latin", "latin-ext"] });
loadSerif("italic", { weights: ["400"], subsets: ["latin", "latin-ext"] });
const mono = loadMono("normal", { weights: ["500"], subsets: ["latin"] });

export const theme = {
  ink: "#18181B",
  inkMuted: "#6B7280",
  paper: "#F8F9FA",
  paperSoft: "rgba(248, 249, 250, 0.95)",
  line: "rgba(24, 24, 27, 0.14)",
  azul: "#3B5BDB",
  naranjo: "#F5A524",
  sans: sans.fontFamily, // system: captions, UI, kickers
  serif: serif.fontFamily, // the voice: titles, italics
  mono: mono.fontFamily, // the technical: monogram
  monogram: "xyz", // short mark shown as /<monogram> in lower thirds, cards and thumbnails
};

// kicker = sans 600, tracking 0.24em, uppercase
export const kicker = (size: number, color: string): React.CSSProperties => ({
  fontFamily: theme.sans, fontWeight: 600, fontSize: size, letterSpacing: "0.24em",
  textTransform: "uppercase", color,
});

// cubic easings (never linear — video-use/gbo rule)
export const easeOut = (t: number) => 1 - Math.pow(1 - Math.min(Math.max(t, 0), 1), 3);
export const easeInOut = (t: number) => {
  const x = Math.min(Math.max(t, 0), 1);
  return x < 0.5 ? 4 * x * x * x : 1 - Math.pow(-2 * x + 2, 3) / 2;
};
