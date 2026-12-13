// Generate daisyUI multi-theme CSS that also re-maps django-unfold colors.
//
// Outputs:
//   - daisy-themes.css            (imported by styles.css, compiled into the bundle)
//   - whiteneuron/base/themes.py  (theme names/schemes for the admin theme picker)
//
// Usage: node scripts/gen-themes.mjs   (run automatically by scripts/tailwind.sh)
//        WN_THEMES="light,dark,dracula" node scripts/gen-themes.mjs   (subset, smaller CSS)

import { writeFileSync } from "node:fs";
import themes from "daisyui/theme/object.js";

// light/dark follow the project's UNFOLD["COLORS"]: daisyUI's base and primary point at
// unfold's palette (resolved at runtime), so daisyUI components (buttons, selects,
// alerts...) sit on the same surfaces as unfold's own widgets. daisyUI's stock dark
// base (a gray slate) looked like gray blocks on unfold's navy dark background.
const OVERRIDES = {
  light: {
    "--color-base-100": "oklch(100% 0 0)",
    "--color-base-200": "var(--color-base-50)",
    "--color-base-300": "var(--color-base-100)",
    "--color-base-content": "var(--color-base-900)",
    "--color-primary": "var(--color-primary-600)",
    "--color-primary-content": "oklch(100% 0 0)",
  },
  dark: {
    // unfold dark: page/cards on base-900, darker wells on base-950, text base-100
    "--color-base-100": "var(--color-base-900)",
    "--color-base-200": "color-mix(in oklab, var(--color-base-900), var(--color-base-950))",
    "--color-base-300": "var(--color-base-950)",
    "--color-base-content": "var(--color-base-100)",
    "--color-primary": "var(--color-primary-500)",
    "--color-primary-content": "oklch(100% 0 0)",
  },
};

// light/dark keep the palette configured in UNFOLD["COLORS"]; every other theme
// derives unfold's primary/base scales from its own daisyUI colors.
const KEEP_UNFOLD_COLORS = new Set(["light", "dark"]);

// daisyUI base-100/200/300 collide with unfold's gray scale (--color-base-*),
// so they are exposed as --ui-color-base-* and re-scoped onto daisyUI
// components in styles.css.
const COLLIDING = new Set(["--color-base-100", "--color-base-200", "--color-base-300"]);

// Colors are mixed at build time (linear interpolation in OKLab, same as CSS
// `color-mix(in oklab, ...)`) so the bundle ships plain oklch() values.
const parse = (v) => {
  const m = /^oklch\(([\d.]+)%\s+([\d.]+)\s+([\d.]+)\)$/.exec(v.trim());
  if (!m) throw new Error(`Unsupported color: ${v}`);
  const [L, C, h] = [m[1] / 100, +m[2], (m[3] * Math.PI) / 180];
  return [L, C * Math.cos(h), C * Math.sin(h)];
};
const format = ([L, a, b]) => {
  const C = Math.hypot(a, b);
  const h = C < 1e-4 ? 0 : ((Math.atan2(b, a) * 180) / Math.PI + 360) % 360;
  const r = (n, d) => +n.toFixed(d);
  return `oklch(${r(L * 100, 2)}% ${r(C, 4)} ${r(h, 2)})`;
};
const WHITE = "oklch(100% 0 0)";
const BLACK = "oklch(0% 0 0)";
// pct% of `color` mixed with (100 - pct)% of `other`
const mix = (color, pct, other) => {
  const [x, y, t] = [parse(color), parse(other), pct / 100];
  return format(x.map((c, i) => c * t + y[i] * (1 - t)));
};

// Contrast with white text (WCAG 2): unfold draws its primary buttons, the sidebar's active
// badge and other marks as text-white on bg-primary-600, whatever the theme. A theme whose
// primary is light (retro, coffee, lemonade...) gave about 2:1 there. From 600 on, a step is
// made darker (lower L, same hue and chroma) until white on it reaches MIN_CONTRAST, and each
// step stays darker than the one before.
const MIN_CONTRAST = 4.5;
const toLinearSrgb = ([L, a, b]) => {
  const l = (L + 0.3963377774 * a + 0.2158037573 * b) ** 3;
  const m = (L - 0.1055613458 * a - 0.0638541728 * b) ** 3;
  const s = (L - 0.0894841775 * a - 1.291485548 * b) ** 3;
  return [
    4.0767416621 * l - 3.3077115913 * m + 0.2309699292 * s,
    -1.2684380046 * l + 2.6097574011 * m - 0.3413193965 * s,
    -0.0041960863 * l - 0.7034186147 * m + 1.707614701 * s,
  ].map((c) => Math.min(1, Math.max(0, c)));
};
const luminance = (color) => {
  const [r, g, b] = toLinearSrgb(parse(color));
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
};
const contrast = (one, other) => {
  const [hi, lo] = [luminance(one), luminance(other)].sort((x, y) => y - x);
  return (hi + 0.05) / (lo + 0.05);
};
const darker = (color, step = 0.005) => {
  const [L, a, b] = parse(color);
  return format([Math.max(0, L - step), a, b]);
};
const lightness = (color) => parse(color)[0];
// Darken until the colour holds MIN_CONTRAST against every colour in `against`.
const readableOn = (color, against) => {
  let c = color;
  while (against.some((o) => contrast(c, o) < MIN_CONTRAST) && lightness(c) > 0) c = darker(c);
  return c;
};
// primary-600..950: white text on them (unfold's primary buttons), and, on a light theme, they
// as text on the theme's card surface (links, the active tab): both hold MIN_CONTRAST. Each
// weight stays at least 0.04 darker than the one before, so hover (700) still shows.
const readablePrimary = (scale, surface) => {
  let previous = null;
  for (const w of [600, 700, 800, 900, 950]) {
    let c = readableOn(scale[w], surface ? [WHITE, surface] : [WHITE]);
    while (previous !== null && lightness(c) > lightness(previous) - 0.04 && lightness(c) > 0) c = darker(c);
    scale[w] = previous = c;
  }
  return scale;
};

// Weight -> [percentage of primary, mixed with]. 500 is the theme primary itself.
const PRIMARY_STEPS = {
  50: [8, WHITE], 100: [16, WHITE], 200: [32, WHITE], 300: [52, WHITE], 400: [76, WHITE],
  500: [100, WHITE],
  600: [88, BLACK], 700: [75, BLACK], 800: [62, BLACK], 900: [50, BLACK], 950: [36, BLACK],
};

// unfold's base scale always runs light (50) -> dark (950). Light themes use it
// as "background -> text", dark themes as "text -> background".
// Weight -> percentage of base-content mixed into base-100 (or a daisy base color).
const BASE_STEPS_LIGHT = {
  50: "--color-base-200", 100: "--color-base-300",
  200: 14, 300: 24, 400: 40, 500: 54, 600: 66, 700: 76, 800: 85, 900: 92, 950: 96,
};
const BASE_STEPS_DARK = {
  50: 96, 100: 92, 200: 85, 300: 75, 400: 60, 500: 45, 600: 30, 700: 16, 800: 8,
  900: "--color-base-100", 950: "--color-base-300",
};
const FONT = {
  "subtle-light": "var(--color-base-500)",
  "default-light": "var(--color-base-600)",
  "important-light": "var(--color-base-900)",
  "subtle-dark": "var(--color-base-400)",
  "default-dark": "var(--color-base-300)",
  "important-dark": "var(--color-base-100)",
};

// unfold's own rules that paint a surface with an opaque var(--color-white) background outside
// dark mode (unfold/static/unfold/css/styles.css), by the cascade layer unfold puts them in: each
// is repainted in that same layer, so it wins only over unfold's own rule, by coming after it
// (tests_regressions checks each selector is still there, in that layer)
const UNFOLD_WHITE_SURFACES = {
  utilities: [
    ".bg-white",
    ".hover\\:bg-white:hover",
    ".\\[\\&\\>\\.active\\]\\:bg-white>.active",
    ".\\[\\&\\>\\.active\\]\\:hover\\:bg-white>.active:hover",
  ],
  unlayered: [
    "dialog",
    ".calendarbox",
    ".clockbox",
    ".select2.select2-container",
    ".select2-container.select2-container--open .select2-dropdown",
    "div.djangoql-completion",
  ],
};

const decl = (vars) =>
  Object.entries(vars)
    .map(([k, v]) => `  ${k}: ${v};`)
    .join("\n");

const wanted = (process.env.WN_THEMES || "").split(",").map((n) => n.trim()).filter(Boolean);
const names = Object.keys(themes).filter((n) => !wanted.length || wanted.includes(n) || n === "light" || n === "dark").sort((a, b) => {
  // light & dark first, then alphabetical
  const rank = (n) => (n === "light" ? 0 : n === "dark" ? 1 : 2);
  return rank(a) - rank(b) || a.localeCompare(b);
});

let css = `/* AUTO-GENERATED by scripts/gen-themes.mjs — do not edit by hand. */\n`;
const schemes = {};

for (const name of names) {
  const theme = { ...themes[name], ...(OVERRIDES[name] || {}) };
  const scheme = theme["color-scheme"] === "dark" ? "dark" : "light";
  schemes[name] = scheme;

  // 1) daisyUI tokens. Works on <html> and on nested previews (theme picker swatches).
  const daisyVars = {};
  for (const [k, v] of Object.entries(theme)) {
    if (k === "color-scheme") continue;
    daisyVars[COLLIDING.has(k) ? k.replace("--color-", "--ui-color-") : k] = v;
  }
  const sel = name === "light"
    ? `:root:not([data-theme]), [data-theme="light"]`
    : `[data-theme="${name}"]`;
  css += `\n${sel} {\n  color-scheme: ${scheme};\n${decl(daisyVars)}\n}\n`;

  // 2) unfold tokens. html[...] (0,1,1) beats unfold's inline ":root" (0,1,0).
  if (!KEEP_UNFOLD_COLORS.has(name)) {
    const unfoldVars = {};
    const primary = {};
    for (const [w, [pct, other]] of Object.entries(PRIMARY_STEPS)) primary[w] = mix(theme["--color-primary"], pct, other);
    // a light theme's cards are drawn on its base-100 (see --wn-surface below), not on white
    const surface = scheme === "light" ? theme["--color-base-100"] : null;
    for (const [w, c] of Object.entries(readablePrimary(primary, surface))) unfoldVars[`--color-primary-${w}`] = c;
    const steps = scheme === "dark" ? BASE_STEPS_DARK : BASE_STEPS_LIGHT;
    for (const [w, step] of Object.entries(steps)) {
      unfoldVars[`--color-base-${w}`] = typeof step === "string"
        ? theme[step]
        : mix(theme["--color-base-content"], step, theme["--color-base-100"]);
    }
    // base-600 is unfold's ordinary text on a light theme (font-default-light): readable on the
    // card surface; the darker weights stay at least as dark as it
    if (surface) {
      let previous = unfoldVars["--color-base-600"] = readableOn(unfoldVars["--color-base-600"], [surface]);
      for (const w of [700, 800, 900, 950]) {
        let c = unfoldVars[`--color-base-${w}`];
        while (lightness(c) > lightness(previous) && lightness(c) > 0) c = darker(c);
        unfoldVars[`--color-base-${w}`] = previous = c;
      }
    }
    for (const [k, v] of Object.entries(FONT)) unfoldVars[`--color-font-${k}`] = v;
    // --wn-surface: what a card is drawn on in this theme, for pages of the projects that draw
    // their own cards (var(--wn-surface, var(--color-white))).
    if (scheme === "light") unfoldVars["--wn-surface"] = theme["--color-base-100"];
    css += `html[data-theme="${name}"] {\n${decl(unfoldVars)}\n}\n`;
    // unfold's cards, fields, active tabs, dialogs and main area are bg-white: on a light theme
    // they take the theme's own surface, as the sidebar and the page already do, instead of
    // staying pure white on a cream or pastel admin. Only those backgrounds, and only where
    // they would be white: --color-white is also the colour of text-white (white text on the
    // primary buttons), so it is not touched; a background not listed here stays white, as
    // before. The rule must not outrank anything that paints over bg-white (a ticked checkbox's
    // checked:bg-primary-600, an open dialog.ui-modal's dim layer): each selector keeps its own
    // specificity (the theme scope in :where(), no :is() list, which takes its heaviest member),
    // and it sits in the cascade layer of unfold's own rule, so it beats that rule only by
    // coming after it. Dark themes keep all of it: unfold draws their surfaces with dark:bg-base-*;
    // so does unfold's dark mode under a light theme (html.dark, set by its own theme switch on the
    // login page while wnTheme stays), hence :not(.dark) in the scope.
    if (scheme === "light") {
      const scope = `:where(html[data-theme="${name}"]:not(.dark))`;
      const rule = (list, indent) =>
        `${indent}${list.map((s) => `${scope} ${s}`).join(`,\n${indent}`)} {\n${indent}  background-color: var(--wn-surface);\n${indent}}\n`;
      css += `@layer utilities {\n${rule(UNFOLD_WHITE_SURFACES.utilities, "  ")}}\n`;
      css += rule(UNFOLD_WHITE_SURFACES.unlayered, "");
    }
  }
}

writeFileSync("daisy-themes.css", css);

const py = `# AUTO-GENERATED by scripts/gen-themes.mjs — do not edit by hand.
# daisyUI themes compiled into base/css/styles.css, mapped to their color scheme.
DAISYUI_THEMES = {
${names.map((n) => `    "${n}": "${schemes[n]}",`).join("\n")}
}
`;
writeFileSync("whiteneuron/base/themes.py", py);

console.log(`Generated ${names.length} themes.`);
