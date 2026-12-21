// Fails if a component hardcodes a colour. Colours come only from semantic
// tokens (packages/branding/src/tokens.css -> CSS variables). Brief §3.1.
import { readdirSync, readFileSync, statSync } from "node:fs";
import { join, relative } from "node:path";
import { fileURLToPath } from "node:url";

const root = fileURLToPath(new URL("../src", import.meta.url));
const rules = [
  { name: "hex colour", re: /#[0-9a-fA-F]{3,8}\b(?![\w-])/g },
  { name: "rgb()/hsl()/oklch() literal", re: /\b(?:rgba?|hsla?|oklch|oklab)\(\s*\d/g },
  {
    name: "Tailwind palette colour (use a semantic token)",
    re: /\b(?:bg|text|border|ring|fill|stroke|from|to|via|outline|decoration|shadow)-(?:slate|gray|zinc|neutral|stone|red|orange|amber|yellow|lime|green|emerald|teal|cyan|sky|blue|indigo|violet|purple|fuchsia|pink|rose|black|white)(?:-\d{2,3})?\b/g,
  },
];

function* files(dir) {
  for (const name of readdirSync(dir)) {
    const p = join(dir, name);
    if (statSync(p).isDirectory()) yield* files(p);
    else if (/\.(tsx?|css)$/.test(name) && !name.endsWith(".test.ts")) yield p;
  }
}

let failures = 0;
for (const file of files(root)) {
  const lines = readFileSync(file, "utf8").split("\n");
  lines.forEach((line, i) => {
    if (line.includes("check-colors: allow")) return;
    for (const rule of rules) {
      for (const m of line.matchAll(rule.re)) {
        failures++;
        console.error(`${relative(root, file)}:${i + 1}: ${rule.name}: ${m[0]}`);
      }
    }
  });
}
if (failures) {
  console.error(`\n${failures} hardcoded colour(s). Use semantic tokens instead.`);
  process.exit(1);
}
console.log("check-colors: no hardcoded colours");
