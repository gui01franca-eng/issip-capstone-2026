#!/usr/bin/env node
/* Validate the branch JSON files before publishing.
   Usage (from the site folder):
     node tools/validate-branches.mjs                 # full check, expects all 54 files, 100 questions each
     node tools/validate-branches.mjs --partial       # skip "missing file" errors (while generating in stages)
     node tools/validate-branches.mjs --count 10 --cultures 2 --partial   # the bundled sample file
   Needs Node 18+. No dependencies. Exits with code 1 if any error is found. */

import fs from "node:fs";
import path from "node:path";
import vm from "node:vm";
import { fileURLToPath } from "node:url";

const root = path.resolve(path.dirname(fileURLToPath(import.meta.url)), "..");
const args = process.argv.slice(2);
const opt = (name, def) => { const i = args.indexOf(name); return i >= 0 ? args[i + 1] : def; };
const EXPECT_COUNT = Number(opt("--count", 100));
const EXPECT_CULTURES = Number(opt("--cultures", 10));
const PARTIAL = args.includes("--partial");
const LETTERS = ["A", "B", "C", "D"];

// Load the survey config exactly as the browser does.
const sandbox = { window: {} };
vm.runInNewContext(fs.readFileSync(path.join(root, "js/config.js"), "utf8"), sandbox);
const CFG = sandbox.window.SITE_CONFIG;
const dataDir = path.join(root, CFG.dataPath);

const axes = CFG.branchIdOrder.map((k) => ({ key: k, values: CFG.survey.find((q) => q.key === k).options.map((o) => o.value) }));
const combos = axes.reduce((acc, ax) => acc.flatMap((c) => ax.values.map((v) => ({ ...c, [ax.key]: v }))), [{}]);
const idOf = (c) => CFG.branchIdOrder.map((k) => c[k]).join("_");

const errors = [], warnings = [];
const err = (f, m) => errors.push(`${f}: ${m}`);
const branches = {};

for (const c of combos) {
  const id = idOf(c), file = `${id}.json`, full = path.join(dataDir, file);
  if (!fs.existsSync(full)) { if (!PARTIAL) err(file, "missing"); continue; }
  const buf = fs.readFileSync(full);
  let text;
  try { text = new TextDecoder("utf-8", { fatal: true }).decode(buf); }
  catch { err(file, "is not valid UTF-8 (re-save the file as UTF-8)"); continue; }
  let data;
  try { data = JSON.parse(text.replace(/^﻿/, "")); } catch (e) { err(file, `invalid JSON — ${e.message}`); continue; }

  if (data.branch_id !== id) err(file, `branch_id "${data.branch_id}" should be "${id}"`);
  for (const k of CFG.branchIdOrder) if (data[k] !== c[k]) err(file, `${k} "${data[k]}" should be "${c[k]}"`);
  if (!data.version) warnings.push(`${file}: no version field`);
  if (!Array.isArray(data.questions)) { err(file, "questions is not an array"); continue; }
  if (data.questions.length !== EXPECT_COUNT) err(file, `has ${data.questions.length} questions, expected ${EXPECT_COUNT}`);

  const seen = new Set();
  let cultures = 0;
  data.questions.forEach((q, i) => {
    const w = `${q.id || "#" + (i + 1)}`;
    if (!q.id) err(file, `question #${i + 1} has no id`);
    if (seen.has(q.id)) err(file, `duplicate id ${q.id}`);
    seen.add(q.id);
    if (!q.stem || !String(q.stem).trim()) err(file, `${w} missing stem`);
    for (const L of LETTERS) if (!q.options || !String(q.options[L] || "").trim()) err(file, `${w} missing option ${L}`);
    if (q.options && Object.keys(q.options).some((k) => !LETTERS.includes(k))) err(file, `${w} has options other than A–D`);
    if (!LETTERS.includes(q.answer)) err(file, `${w} answer must be A, B, C or D`);
    if (!q.dimension) warnings.push(`${file}: ${w} has no dimension`);
    if (!q.explanation) warnings.push(`${file}: ${w} has no explanation`);
    if (q.dimension === "cultures") cultures++;
  });
  if (cultures !== EXPECT_CULTURES) err(file, `has ${cultures} "cultures" questions, expected ${EXPECT_CULTURES}`);
  branches[id] = { combo: c, data };
}

// Cross-branch rules
const ids = Object.keys(branches);
if (ids.length) {
  const ref = branches[ids[0]].data.questions;
  const refMap = new Map(ref.map((q) => [q.id, q]));
  for (const id of ids.slice(1)) {
    const qs = branches[id].data.questions;
    const idsHere = new Set(qs.map((q) => q.id));
    for (const q of ref) if (!idsHere.has(q.id)) err(`${id}.json`, `missing question ${q.id} (present in ${ids[0]}.json)`);
    for (const q of qs) {
      const r = refMap.get(q.id);
      if (!r) { err(`${id}.json`, `extra question ${q.id} not in ${ids[0]}.json`); continue; }
      if (q.answer !== r.answer) err(`${id}.json`, `${q.id} answer ${q.answer} differs from ${ids[0]}.json (${r.answer}) — answers must match in every branch`);
      if (q.dimension !== r.dimension) err(`${id}.json`, `${q.id} dimension "${q.dimension}" differs from ${ids[0]}.json ("${r.dimension}")`);
    }
  }
  // Region should change only "cultures" questions within the same persona + career stage.
  const regionKey = "region";
  const groups = {};
  for (const id of ids) {
    const c = branches[id].combo;
    const g = CFG.branchIdOrder.filter((k) => k !== regionKey).map((k) => c[k]).join("_");
    (groups[g] ||= []).push(id);
  }
  const sig = (q) => JSON.stringify([q.stem, q.options, q.explanation]);
  for (const [g, members] of Object.entries(groups)) {
    if (members.length < 2) continue;
    const base = new Map(branches[members[0]].data.questions.filter((q) => q.dimension !== "cultures").map((q) => [q.id, sig(q)]));
    for (const m of members.slice(1)) {
      for (const q of branches[m].data.questions) {
        if (q.dimension === "cultures") continue;
        if (base.has(q.id) && base.get(q.id) !== sig(q))
          err(`${m}.json`, `${q.id} (not "cultures") differs from ${members[0]}.json — only the cultures questions should vary by region`);
      }
    }
  }
}

console.log(`Checked ${ids.length} of ${combos.length} branch files in ${path.relative(process.cwd(), dataDir) || "."}`);
if (warnings.length) { console.log(`\n${warnings.length} warning(s):`); warnings.slice(0, 50).forEach((w) => console.log("  ⚠ " + w)); }
if (errors.length) {
  console.log(`\n${errors.length} error(s):`);
  errors.slice(0, 200).forEach((e) => console.log("  ✗ " + e));
  process.exit(1);
}
console.log("\n✓ No errors.");
