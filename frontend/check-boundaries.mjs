/**
 * Checks who may import whom in src. Each layer may use the ones below it:
 *
 *   shell > features > ui > core
 *
 * A feature may not import another feature. The shell finds features by itself.
 */
import { readdirSync, readFileSync } from "node:fs";
import { dirname, join, relative, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const SRC = resolve(process.argv[2] ?? join(dirname(fileURLToPath(import.meta.url)), "src"));
const MAY_USE = {
  core: ["core"],
  ui: ["ui", "core"],
  features: ["ui", "core"],
  shell: ["shell", "ui", "core"],
};
const IMPORT =
  /(?:\bfrom|\bimport(?:\.meta\.glob(?:<[^(]*>)?)?)\s*\(?\s*(?:\/\*.*?\*\/\s*)?["'`](\.[^"'`]*)["'`]/g;
/** The one file that finds the features. */
const REGISTRY = join("shell", "features.ts");

const problems = [];
for (const entry of readdirSync(SRC, { recursive: true, withFileTypes: true })) {
  if (!entry.isFile() || !/\.(tsx?|css)$/.test(entry.name)) continue;
  const file = join(entry.parentPath, entry.name);
  const [layer, feature] = relative(SRC, file).split(/[\\/]/);
  if (layer === "main.tsx" || relative(SRC, file) === REGISTRY) continue;
  if (!(layer in MAY_USE)) {
    problems.push(`${relative(SRC, file)} is in no known layer`);
    continue;
  }
  for (const [, target] of readFileSync(file, "utf8").matchAll(IMPORT)) {
    const path = relative(SRC, resolve(dirname(file), target));
    const [toLayer, toFeature] = path.split(/[\\/]/);
    const own = layer === "features" && toLayer === "features" && toFeature === feature;
    if (!own && !MAY_USE[layer].includes(toLayer))
      problems.push(`${relative(SRC, file)} may not import ${path}`);
  }
}
if (problems.length > 0) {
  console.error(problems.join("\n"));
  process.exit(1);
}
