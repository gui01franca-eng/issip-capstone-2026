#!/usr/bin/env node
/* Builds "ISSIP Study Guide (open me).html": the whole site in ONE file that opens with a
   double-click (no server needed). Run from the site folder after changing any code, wording
   or branch files:   node tools/build-standalone.mjs
   Every JSON file in data/branches/ is embedded, so the file grows with the branches. */
import fs from "node:fs";
import path from "node:path";
import { fileURLToPath } from "node:url";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const read = (p) => fs.readFileSync(path.join(root, p), "utf8");
const safe = (js) => js.replace(/<\/script/gi, "<\\/script");

let html = read("index.html");
const css = read("css/styles.css");

const dir = path.join(root, "data/branches");
const branches = {};
for (const f of fs.readdirSync(dir).filter((f) => f.endsWith(".json")).sort()) {
  branches[f.slice(0, -5)] = JSON.parse(fs.readFileSync(path.join(dir, f), "utf8").replace(/^﻿/, ""));
}
const json = JSON.stringify(branches).replace(/</g, "\\u003c");

const demo = read("js/backend-demo.js").replace(/^export\s+/gm, "");
const fb = read("js/backend-firebase.js").replace(/^export\s+/gm, "");
const app = read("js/app.js").replace(/^import\s.*$/m, "");

html = html
  .replace('<link rel="stylesheet" href="css/styles.css">', () => `<style>\n${css}\n</style>`)
  .replace('<script src="js/config.js"></script>', () => `<script>\n${safe(read("js/config.js"))}\n</script>`)
  .replace('<script src="js/countries.js"></script>', () =>
    `<script>\n${safe(read("js/countries.js"))}\n</script>\n  <script>window.EMBEDDED_BRANCHES = ${json};</script>`)
  .replace('<script type="module" src="js/app.js"></script>', () =>
    `<script type="module">\n${safe(demo)}\n${safe(fb)}\nwindow.__issipFirebase = createFirebaseBackend;\n${safe(app)}\n</script>`)
  .replace(/\n  <script>\n    \/\/ Opened by double-click\?[\s\S]*?<\/script>/, "");

const out = path.join(root, "ISSIP Study Guide (open me).html");
fs.writeFileSync(out, html);
console.log(`Wrote ${path.basename(out)} (${Math.round(html.length / 1024)} KB, ${Object.keys(branches).length} branch file(s) embedded)`);
