#!/usr/bin/env node
// WCAG contrast check for the design tokens in frontend/src/app/globals.css.
//
// Checks every text/background token pair the UI uses, in the dark and the light theme, and fails
// (exit 1) when body text is under 4.5:1 or large text (>= 24px, or bold >= 18.66px) is under 3:1.
// It also fails if the light values used for the OS preference drift from [data-theme="light"].
// Decorative colours (borders, the trace arrows) are not text and are not checked.
//
// Usage: node scripts/check_contrast.mjs [path/to/globals.css]
import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

const here = dirname(fileURLToPath(import.meta.url));
const cssPath = process.argv[2] ?? join(here, "..", "frontend", "src", "app", "globals.css");
const css = readFileSync(cssPath, "utf8");

function block(startPattern) {
  const start = css.search(startPattern);
  if (start === -1) throw new Error(`block not found: ${startPattern}`);
  const open = css.indexOf("{", start);
  let depth = 0;
  for (let i = open; i < css.length; i++) {
    if (css[i] === "{") depth++;
    if (css[i] === "}" && --depth === 0) return css.slice(open + 1, i);
  }
  throw new Error("unbalanced braces");
}

function tokens(body) {
  const out = {};
  for (const m of body.matchAll(/--([a-z0-9-]+):\s*([^;]+);/g)) out[m[1]] = m[2].trim();
  return out;
}

const dark = tokens(block(/:root,\s*\n\[data-theme="dark"\]/));
const light = tokens(block(/^\[data-theme="light"\]/m));
const lightMedia = tokens(block(/:root:not\(\[data-theme="dark"\]\)/));

function rgb(hex) {
  const h = hex.replace("#", "");
  if (!/^[0-9a-f]{6}$/i.test(h)) throw new Error(`not a 6-digit hex colour: ${hex}`);
  return [0, 2, 4].map((i) => parseInt(h.slice(i, i + 2), 16));
}
function luminance(hex) {
  const [r, g, b] = rgb(hex).map((v) => {
    const c = v / 255;
    return c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4;
  });
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}
function ratio(a, b) {
  const [hi, lo] = [luminance(a), luminance(b)].sort((x, y) => y - x);
  return (hi + 0.05) / (lo + 0.05);
}

const SURFACES = ["bg", "panel", "card", "card-2"];
const PAIRS = [
  ...["text", "text-2", "text-muted", "text-subtle"].flatMap((fg) => SURFACES.map((bg) => [fg, bg, "body"])),
  ...SURFACES.map((bg) => ["accent", bg, "body"]), // citation links, trace text, "Layer 2" label
  ["on-accent", "accent", "body"], // primary button label
  ...SURFACES.map((bg) => ["warning", bg, "body"]), // "unreviewed" badge
  ...["bg", "card"].map((bg) => ["danger-fg", bg, "body"]),
  ["danger-fg", "danger-bg", "body"], // error and refusal-free alerts
  ...["bg", "panel", "card"].map((bg) => ["reviewed-fg", bg, "body"]),
  ["inverse-text", "inverse-bg", "body"], // "Continue with GitHub"
  ["text", "avatar", "body"], // avatar initial
  ["code-text", "panel", "body"],
  ...["syn-keyword", "syn-string", "syn-number", "syn-function", "syn-comment"].map((fg) => [fg, "panel", "body"]),
  ["accent", "accent-soft", "large"], // check-mark icon (graphic, 3:1)
];

let failures = 0;
const rows = [];
for (const [themeName, theme] of [["dark", dark], ["light", light]]) {
  for (const [fg, bg, kind] of PAIRS) {
    if (!theme[fg] || !theme[bg]) throw new Error(`token missing in ${themeName}: ${fg} or ${bg}`);
    const r = ratio(theme[fg], theme[bg]);
    const min = kind === "large" ? 3 : 4.5;
    const ok = r >= min;
    if (!ok) failures++;
    rows.push({ themeName, fg, bg, r, min, ok });
  }
}

const drift = Object.keys(light).filter((k) => light[k].toLowerCase() !== (lightMedia[k] ?? "").toLowerCase());
const missingInMedia = Object.keys(lightMedia).filter((k) => !(k in light));
if (drift.length || missingInMedia.length) {
  failures++;
  console.error(`light theme drift between [data-theme="light"] and the OS-preference block: ${[...drift, ...missingInMedia].join(", ")}`);
}
const darkOnly = Object.keys(dark).filter((k) => !(k in light));
if (darkOnly.length) {
  failures++;
  console.error(`tokens defined for dark but not light: ${darkOnly.join(", ")}`);
}

const worst = (name) => rows.filter((r) => r.themeName === name).reduce((a, b) => (b.r < a.r ? b : a));
for (const r of rows.filter((x) => !x.ok)) {
  console.error(`FAIL ${r.themeName}: ${r.fg} on ${r.bg} = ${r.r.toFixed(2)}:1 (needs ${r.min}:1)`);
}
for (const name of ["dark", "light"]) {
  const w = worst(name);
  console.log(`${name}: ${rows.filter((r) => r.themeName === name).length} pairs, lowest ${w.fg} on ${w.bg} = ${w.r.toFixed(2)}:1`);
}
console.log(failures ? `\ncontrast check FAILED (${failures})` : "\ncontrast check passed");
process.exit(failures ? 1 : 0);
