/* ISSIP Study Guide — static client app with candidate accounts and an admin console.
   - Accounts/results go through a backend adapter: backend-demo.js (this browser only)
     or backend-firebase.js (Firebase Auth + Firestore). No server code of our own.
   - Question content is static JSON in SITE_CONFIG.dataPath. NO AI / model calls at runtime.
   - All text from data files and users is inserted with textContent (never innerHTML). */

import { createDemoBackend } from "./backend-demo.js";

const CFG = window.SITE_CONFIG;
const LETTERS = ["A", "B", "C", "D"];
const app = document.getElementById("app");
const headerActions = document.getElementById("header-actions");
const live = document.getElementById("live");
const dialog = document.getElementById("confirm-dialog");

let backend = null;

const state = {
  phase: "boot",          // boot | auth | profile | dashboard | loading | quiz | summary | results | review | admin | error
  authTab: "signup",
  user: null, profile: null, isAdmin: false,
  myAttempts: [],
  attempt: null,          // active attempt: {id, branch, order[q], answers, flags, current}
  review: null,           // read-only results context
  reviewFilter: "all",
  admin: { tab: "overview", users: null, attempts: null, branches: {}, selectedUid: null,
           filter: { q: "", persona: "", career_stage: "", region: "" }, scope: "all" },
  notice: null, error: null, loadingText: "",
};

/* ================================================================= utils */

function h(tag, attrs, ...kids) {
  const el = document.createElement(tag);
  if (attrs) for (const k of Object.keys(attrs)) {
    const v = attrs[k];
    if (v === null || v === undefined || v === false) continue;
    if (k.startsWith("on") && typeof v === "function") el.addEventListener(k.slice(2), v);
    else if (k === "class") el.className = v;
    else if (v === true) el.setAttribute(k, "");
    else el.setAttribute(k, v);
  }
  kids.forEach((c) => add(el, c));
  return el;
}
function add(el, c) {
  if (c === null || c === undefined || c === false) return;
  if (Array.isArray(c)) { c.forEach((x) => add(el, x)); return; }
  el.appendChild(typeof c === "string" || typeof c === "number" ? document.createTextNode(String(c)) : c);
}
function announce(msg) { live.textContent = ""; setTimeout(() => { live.textContent = msg; }, 30); }
function focusHeading() {
  const t = app.querySelector("[data-autofocus]");
  if (t) t.focus();
  window.scrollTo(0, 0);
}
function fmtDate(iso) {
  if (!iso) return "—";
  const d = new Date(iso);
  return isNaN(d) ? "—" : d.toLocaleDateString(undefined, { year: "numeric", month: "short", day: "numeric" });
}
function pct(c, t) { return t ? Math.round((c / t) * 100) : 0; }

function randomInt(n) {
  const c = window.crypto;
  if (c && c.getRandomValues) {
    const max = Math.floor(0x100000000 / n) * n; // rejection sampling: no modulo bias
    const buf = new Uint32Array(1);
    do { c.getRandomValues(buf); } while (buf[0] >= max);
    return buf[0] % n;
  }
  return Math.floor(Math.random() * n);
}
// Fisher–Yates (Durstenfeld) shuffle; returns a new array.
function shuffle(arr) {
  const a = arr.slice();
  for (let i = a.length - 1; i > 0; i--) { const j = randomInt(i + 1); [a[i], a[j]] = [a[j], a[i]]; }
  return a;
}

const surveyQ = (key) => CFG.survey.find((q) => q.key === key);
function optionLabel(key, value) {
  const q = surveyQ(key); const o = q && q.options.find((x) => x.value === value);
  return o ? o.label : value || "—";
}
const branchIdFrom = (p) => CFG.branchIdOrder.map((k) => p[k]).join("_");
const profileLabel = (p) => CFG.branchIdOrder.map((k) => optionLabel(k, p[k])).join(" · ");
function dimLabel(tag) {
  if (!tag) return "General";
  return (CFG.dimensionLabels && CFG.dimensionLabels[tag]) ||
    tag.replace(/[-_]+/g, " ").replace(/^\w/, (c) => c.toUpperCase());
}

function friendlyError(e) {
  const code = (e && e.code) || "";
  const map = {
    "auth/email-already-in-use": "An account with this email already exists. Sign in instead.",
    "auth/invalid-credential": "Email or password is incorrect.",
    "auth/invalid-login-credentials": "Email or password is incorrect.",
    "auth/wrong-password": "Email or password is incorrect.",
    "auth/user-not-found": "Email or password is incorrect.",
    "auth/weak-password": "Choose a stronger password (at least " + CFG.signup.minPasswordLength + " characters).",
    "auth/invalid-email": "Enter a valid email address.",
    "auth/missing-email": "Enter your email address first.",
    "auth/too-many-requests": "Too many attempts. Wait a few minutes and try again.",
    "auth/network-request-failed": "We couldn't reach the server. Check your connection and try again.",
    "auth/operation-not-allowed": "Email sign-in isn't switched on for this site yet. An administrator needs to enable Email/Password in Firebase Authentication.",
    "unavailable": "We couldn't reach the server. Check your connection and try again.",
    "permission-denied": "You don't have permission to do that. Try signing out and in again.",
    "demo/unsupported": "Password reset emails aren't sent in demo mode.",
  };
  return map[code] || (e && e.message ? e.message : "Something went wrong.") + (code ? " (" + code + ")" : "");
}

/* ======================================================= branch loading */

class BranchError extends Error {
  constructor(kind, message, details) { super(message); this.kind = kind; this.details = details || []; }
}
function validateBranch(data, expectedId) {
  const errs = [];
  if (!data || typeof data !== "object") return ["File is not a JSON object."];
  if (data.branch_id !== expectedId) errs.push(`branch_id is "${data.branch_id}" but the file name expects "${expectedId}".`);
  if (!Array.isArray(data.questions) || !data.questions.length) { errs.push("questions must be a non-empty array."); return errs; }
  const seen = {};
  data.questions.forEach((q, i) => {
    const where = "Question #" + (i + 1) + (q && q.id ? " (" + q.id + ")" : "");
    if (!q || typeof q !== "object") { errs.push(where + ": not an object."); return; }
    if (!q.id) errs.push(where + ": missing id."); else if (seen[q.id]) errs.push(where + ": duplicate id.");
    seen[q.id] = true;
    if (typeof q.stem !== "string" || !q.stem.trim()) errs.push(where + ": missing stem.");
    if (!q.options) errs.push(where + ": missing options.");
    else LETTERS.forEach((L) => { if (typeof q.options[L] !== "string" || !q.options[L].trim()) errs.push(where + ": option " + L + " is missing."); });
    if (!LETTERS.includes(q.answer)) errs.push(where + ': answer must be "A", "B", "C" or "D".');
  });
  return errs;
}
const branchCache = {};
function loadBranch(id) {
  if (!branchCache[id]) {
    branchCache[id] = fetchBranch(id);
    branchCache[id].catch(() => { delete branchCache[id]; });
  }
  return branchCache[id];
}
async function fetchBranch(id) {
  // The one-file build ("open me" file) carries the branches inside the page.
  const embedded = window.EMBEDDED_BRANCHES && window.EMBEDDED_BRANCHES[id];
  if (embedded) {
    const errs = validateBranch(embedded, id);
    if (errs.length) throw new BranchError("invalid", "The question set has formatting problems.", errs.slice(0, 12));
    return embedded;
  }
  if (location.protocol === "file:") {
    if (window.EMBEDDED_BRANCHES)
      throw new BranchError("missing", "The question set for this profile isn't available yet.", ["Not included in this one-file build: " + id + ".json"]);
    throw new BranchError("file", "This page was opened directly from your computer, so the browser blocks it from loading the question files.",
      ["Open \"ISSIP Study Guide (open me).html\" instead, or serve the folder (see README), e.g. python3 -m http.server 8000"]);
  }
  const url = CFG.dataPath + encodeURIComponent(id) + ".json";
  let res;
  try { res = await fetch(url, { cache: "no-cache" }); }
  catch (e) { throw new BranchError("network", "We couldn't reach the question files. Check your connection and try again.", ["File: " + url]); }
  if (res.status === 404) throw new BranchError("missing", "The question set for this profile isn't available yet.", ["Expected file: " + url]);
  if (!res.ok) throw new BranchError("http", "The question set couldn't be loaded (HTTP " + res.status + ").", ["File: " + url]);
  let data;
  try { data = JSON.parse((await res.text()).replace(/^﻿/, "")); }
  catch (e) { throw new BranchError("parse", "The question set file is not valid JSON.", ["File: " + url, String(e.message || e)]); }
  const errs = validateBranch(data, id);
  if (errs.length) throw new BranchError("invalid", "The question set file has formatting problems.",
    ["File: " + url].concat(errs.slice(0, 12), errs.length > 12 ? ["…and " + (errs.length - 12) + " more"] : []));
  return data;
}

function scoreAnswers(branch, answers) {
  const byDimension = {}; let score = 0;
  branch.questions.forEach((q) => {
    const d = q.dimension || "general"; // Firestore map keys can't be empty
    byDimension[d] = byDimension[d] || { correct: 0, total: 0 };
    byDimension[d].total++;
    if (answers[q.id] === q.answer) { score++; byDimension[d].correct++; }
  });
  return { score, total: branch.questions.length, byDimension };
}

/* ============================================================ auth flow */

let authBusy = false; // ignore auth events while sign-up/in is writing the profile

async function afterSignIn(user) {
  state.user = user;
  showLoading("Loading your account…");
  try {
    const [profile, isAdmin] = await Promise.all([backend.getProfile(user.uid), backend.isAdmin(user.uid)]);
    state.profile = profile; state.isAdmin = isAdmin;
    if (!profile) { state.phase = "profile"; render(); return; }
    await goDashboard();
  } catch (e) { showError("We couldn't load your account.", friendlyError(e)); }
}

function onAuth(user) {
  if (authBusy) return;
  if (!user) {
    stopSaving();
    Object.assign(state, { user: null, profile: null, isAdmin: false, attempt: null, myAttempts: [], review: null });
    state.admin.users = state.admin.attempts = null;
    state.phase = "auth"; render(); return;
  }
  if (state.user && state.user.uid === user.uid && state.phase !== "boot" && state.phase !== "auth") return;
  afterSignIn(user);
}

async function doSignOut() {
  await flushSave();
  state.notice = "You're signed out.";
  try { await backend.signOut(); } catch (e) { state.notice = null; }
}

/* ======================================================= save progress */

let pending = 0, pendingNav = false, saveTimer = null, saveChain = Promise.resolve(), saveState = "saved";

function setSaveState(s) {
  saveState = s;
  const el = document.getElementById("save-status");
  if (el) { el.textContent = saveLabel(); el.dataset.state = s; }
}
function saveLabel() {
  return { saved: "All changes saved", saving: "Saving…", unsaved: "Unsaved changes", error: "Couldn't save — retrying" }[saveState];
}
function markDirty(isAnswer) {
  if (isAnswer) pending++; else pendingNav = true;
  setSaveState("unsaved");
  if (pending >= CFG.quiz.saveEveryNChanges) flushSave();
  else if (!saveTimer) saveTimer = setTimeout(flushSave, CFG.quiz.saveEverySeconds * 1000);
}
function stopSaving() { clearTimeout(saveTimer); saveTimer = null; pending = 0; pendingNav = false; }
function flushSave() {
  clearTimeout(saveTimer); saveTimer = null;
  saveChain = saveChain.then(async () => {
    const a = state.attempt;
    if (!a || (!pending && !pendingNav)) return;
    const n = pending; pending = 0; pendingNav = false;
    setSaveState("saving");
    try {
      await backend.updateAttempt(a.id, { answers: a.answers, flags: a.flags, current: a.current });
      setSaveState(pending || pendingNav ? "unsaved" : "saved");
    } catch (e) {
      pending += n || 1; setSaveState("error");
      if (!saveTimer) saveTimer = setTimeout(flushSave, 10000);
    }
  });
  return saveChain;
}
document.addEventListener("visibilitychange", () => { if (document.visibilityState === "hidden") flushSave(); });
window.addEventListener("pagehide", () => { flushSave(); });

/* ============================================================== actions */

function showLoading(text) { state.phase = "loading"; state.loadingText = text; render(); }
function showError(title, message, details, actions) {
  state.error = { title, message, details: details || [], actions };
  state.phase = "error"; render();
}

async function goDashboard() {
  await flushSave();
  state.attempt = null; state.review = null;
  showLoading("Loading your dashboard…");
  try { state.myAttempts = await backend.listAttempts(state.user.uid); }
  catch (e) { state.myAttempts = []; state.notice = "We couldn't load your past attempts: " + friendlyError(e); }
  state.phase = "dashboard"; render();
}

async function startNewAttempt(discardId) {
  const p = state.profile;
  const branchId = branchIdFrom(p);
  showLoading("Preparing your practice set…");
  let branch;
  try { branch = await loadBranch(branchId); }
  catch (e) { return branchErrorScreen(e, p); }
  try {
    if (discardId) await backend.updateAttempt(discardId, { status: "abandoned" });
    const order = shuffle(branch.questions); // fresh random order for every attempt
    const id = await backend.createAttempt({
      branch_id: branch.branch_id, branch_version: branch.version || "",
      persona: p.persona, career_stage: p.career_stage, region: p.region,
      status: "in_progress", order: order.map((q) => q.id), answers: {}, flags: {}, current: 0,
    });
    state.attempt = { id, branch, order, answers: {}, flags: {}, current: 0 };
    stopSaving(); setSaveState("saved");
    state.phase = "quiz"; render();
    announce("Practice set ready. " + order.length + " questions.");
  } catch (e) { showError("We couldn't start your practice set.", friendlyError(e)); }
}

async function resumeAttempt(a) {
  showLoading("Restoring your progress…");
  let branch;
  try { branch = await loadBranch(a.branch_id); }
  catch (e) { return branchErrorScreen(e, a); }
  const byId = Object.fromEntries(branch.questions.map((q) => [q.id, q]));
  const ok = (branch.version || "") === (a.branch_version || "") && Array.isArray(a.order) &&
    a.order.length === branch.questions.length && a.order.every((id) => byId[id]);
  if (!ok) {
    try { await backend.updateAttempt(a.id, { status: "abandoned" }); } catch (e) { /* ignore */ }
    state.notice = "The question set was updated since you started, so that attempt can't be resumed. Please start a new one.";
    return goDashboard();
  }
  state.attempt = { id: a.id, branch, order: a.order.map((id) => byId[id]), answers: a.answers || {}, flags: a.flags || {},
    current: Math.min(Math.max(0, a.current | 0), a.order.length - 1) };
  stopSaving(); setSaveState("saved");
  state.phase = "quiz"; render(); announce("Progress restored.");
}

function branchErrorScreen(e, p) {
  const err = e instanceof BranchError ? e : new BranchError("unknown", String(e && e.message || e));
  const extra = err.kind === "missing"
    ? "Your profile is " + profileLabel(p) + ". Question sets are being added in stages. You can change your profile or check back later."
    : null;
  showError("We couldn't open your practice set", err.message + (extra ? " " + extra : ""), err.details, [
    ["Back to my dashboard", goDashboard, true],
    err.kind === "missing" ? ["Edit my profile", () => { state.phase = "profile"; render(); }] : null,
  ]);
}

function goTo(i) {
  const a = state.attempt;
  a.current = Math.min(Math.max(0, i), a.order.length - 1);
  markDirty(false);
  state.phase = "quiz"; render();
}

async function submitAttempt() {
  const a = state.attempt;
  const btn = app.querySelector("#submit-btn");
  if (btn) { btn.disabled = true; btn.textContent = "Submitting…"; }
  await flushSave();
  const s = scoreAnswers(a.branch, a.answers);
  try {
    await backend.updateAttempt(a.id, Object.assign({ answers: a.answers, flags: a.flags, current: a.current, status: "submitted" }, s));
    stopSaving();
    state.review = { branch: a.branch, order: a.order, answers: a.answers, flags: a.flags, profile: state.profile, own: true, attemptId: a.id };
    state.attempt = null; state.reviewFilter = "all";
    state.phase = "results"; render(); announce("Answers submitted. Your results are shown.");
  } catch (e) {
    if (btn) { btn.disabled = false; btn.textContent = "Submit answers"; }
    const msg = app.querySelector("#submit-error");
    if (msg) { msg.hidden = false; msg.textContent = "Your answers weren't submitted: " + friendlyError(e) + " Please try again."; msg.focus(); }
  }
}

async function openReview(attempt, ownerProfile, own) {
  showLoading("Loading answers…");
  let branch = null;
  try { branch = await loadBranch(attempt.branch_id); } catch (e) { /* handled below */ }
  const byId = branch ? Object.fromEntries(branch.questions.map((q) => [q.id, q])) : {};
  const usable = branch && (branch.version || "") === (attempt.branch_version || "") && (attempt.order || []).every((id) => byId[id]);
  if (!usable) {
    showError("This attempt can't be shown in full",
      "The question set it used (" + attempt.branch_id + ", version " + (attempt.branch_version || "—") + ") has been changed or removed. " +
      "The stored score was " + (attempt.total ? attempt.score + " of " + attempt.total : "not recorded") + ".", [],
      [["Back", own ? goDashboard : () => { state.phase = "admin"; render(); }, true]]);
    return;
  }
  state.review = { branch, order: attempt.order.map((id) => byId[id]), answers: attempt.answers || {}, flags: attempt.flags || {},
    profile: { persona: attempt.persona, career_stage: attempt.career_stage, region: attempt.region },
    own, owner: ownerProfile, attempt };
  state.reviewFilter = "all";
  state.phase = own ? "results" : "review"; render();
}

function confirmThen(title, body, confirmLabel, fn) {
  if (!dialog || typeof dialog.showModal !== "function") { fn(); return; }
  dialog.querySelector("#confirm-title").textContent = title;
  dialog.querySelector("#confirm-body").textContent = body;
  dialog.querySelector('[data-dialog="confirm"]').textContent = confirmLabel;
  dialog._onConfirm = fn;
  dialog.showModal();
}
if (dialog) dialog.addEventListener("click", (e) => {
  const b = e.target.closest("[data-dialog]"); if (!b) return;
  dialog.close();
  if (b.getAttribute("data-dialog") === "confirm" && dialog._onConfirm) dialog._onConfirm();
});

/* =============================================================== render */

const VIEWS = {
  boot: () => viewLoadingCard("Starting…"), loading: () => viewLoadingCard(state.loadingText || "Loading…"),
  auth: viewAuth, profile: viewProfile, dashboard: viewDashboard, quiz: viewQuiz, summary: viewSummary,
  results: viewResults, review: viewResults, admin: viewAdmin, error: viewError,
};
function render() {
  app.innerHTML = "";
  renderHeader();
  if (backend && backend.mode === "demo" && state.phase !== "boot")
    app.appendChild(h("p", { class: "demo-banner" }, h("strong", null, "Demo mode. "),
      "Accounts and results are stored only in this browser. Switch to Firebase before real candidates use the site."));
  app.appendChild(VIEWS[state.phase]());
  focusHeading();
}

function renderHeader() {
  headerActions.innerHTML = "";
  if (!state.user || !state.profile) {
    if (state.user) headerActions.appendChild(h("button", { type: "button", class: "btn btn-sm", onclick: doSignOut }, "Sign out"));
    return;
  }
  const inQuiz = state.phase === "quiz" || state.phase === "summary";
  headerActions.appendChild(h("span", { class: "chip", title: state.user.email }, state.profile.name || state.user.email));
  if (state.phase !== "dashboard")
    headerActions.appendChild(h("button", { type: "button", class: "btn btn-sm", onclick: goDashboard },
      inQuiz ? "Save & exit" : "My dashboard"));
  if (state.isAdmin && state.phase !== "admin")
    headerActions.appendChild(h("button", { type: "button", class: "btn btn-sm", onclick: openAdmin }, "Admin"));
  headerActions.appendChild(h("button", { type: "button", class: "btn btn-sm btn-quiet", onclick: doSignOut }, "Sign out"));
}

/* --------------------------------------------------------- small views */

function viewLoadingCard(text) {
  return h("div", { class: "card", role: "status" },
    h("div", { class: "btn-row" }, h("div", { class: "spinner", "aria-hidden": "true" }),
      h("h1", { tabindex: "-1", "data-autofocus": true, class: "h-inline" }, text)));
}

function viewError() {
  const e = state.error || {};
  const box = h("div", { class: "card error-card", role: "alert" },
    h("h1", { tabindex: "-1", "data-autofocus": true }, e.title || "Something went wrong"),
    h("p", null, e.message || ""));
  if (e.details && e.details.length)
    box.appendChild(h("details", { class: "error-details" }, h("summary", null, "Technical details (for the site team)"),
      h("ul", null, e.details.map((d) => h("li", null, h("code", null, d))))));
  const acts = (e.actions || [["Back to my dashboard", state.user ? goDashboard : () => { state.phase = "auth"; render(); }, true]]).filter(Boolean);
  box.appendChild(h("div", { class: "btn-row mt" }, acts.map(([label, fn, primary]) =>
    h("button", { type: "button", class: "btn" + (primary ? " btn-primary" : ""), onclick: fn }, label))));
  return box;
}

function noticeBox() {
  if (!state.notice) return null;
  const n = h("div", { class: "notice", role: "status" }, h("p", null, state.notice));
  state.notice = null;
  return n;
}

/* ------------------------------------------------------- form helpers */

function field(id, label, input, hint) {
  const hintId = hint ? id + "-hint" : null;
  if (hintId) input.setAttribute("aria-describedby", hintId);
  input.id = id;
  return h("div", { class: "field" }, h("label", { for: id }, label), hint ? h("p", { class: "field-hint", id: hintId }, hint) : null, input);
}
function countrySelect(value) {
  const sel = h("select", { name: "country", required: true, autocomplete: "country" }, h("option", { value: "" }, "Select a country"));
  window.COUNTRY_CODES.map((c) => [c, window.countryName(c)]).sort((a, b) => a[1].localeCompare(b[1]))
    .forEach(([c, n]) => sel.appendChild(h("option", { value: c, selected: c === value }, n)));
  return sel;
}
function routingFieldsets(profile) {
  return CFG.survey.map((q) => {
    const helpId = "help-" + q.key;
    const fs = h("fieldset", { class: "choice-group", "aria-describedby": q.help ? helpId : null },
      h("legend", null, q.prompt), q.help ? h("p", { class: "group-help", id: helpId }, q.help) : null);
    const grid = h("div", { class: "choices" });
    q.options.forEach((opt) => {
      const id = "opt-" + q.key + "-" + opt.value;
      grid.appendChild(h("label", { class: "choice", for: id },
        h("input", { type: "radio", name: q.key, id, value: opt.value, checked: profile && profile[q.key] === opt.value }),
        h("span", null, h("span", { class: "choice-label" }, opt.label), opt.help ? h("span", { class: "choice-help" }, opt.help) : null)));
    });
    fs.appendChild(grid);
    return fs;
  });
}
function consentField() {
  const s = CFG.signup;
  return h("div", { class: "consent" },
    h("label", { class: "check", for: "consent" }, h("input", { type: "checkbox", id: "consent", name: "consent" }),
      h("span", null, s.consentText, s.privacyUrl ? [" ", h("a", { href: s.privacyUrl, target: "_blank", rel: "noopener" }, "Read the privacy notice")] : null)));
}
// Reads name/org/country/routing (+ email/password/consent when present). Returns {data, errors:[[fieldId,msg]]}.
function readProfileForm(form, opts) {
  const v = (n) => (form.elements[n] ? String(form.elements[n].value || "").trim() : "");
  const errors = [];
  const data = { name: v("name"), organization: v("organization"), country: v("country") };
  if (opts.account) {
    data.email = v("email"); data.password = form.elements.password.value;
    if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(data.email)) errors.push(["su-email", "Enter a valid email address."]);
    if (data.password.length < CFG.signup.minPasswordLength) errors.push(["su-password", "Use at least " + CFG.signup.minPasswordLength + " characters for your password."]);
  }
  if (!data.name) errors.push(["pf-name", "Enter your full name."]);
  if (!data.organization) errors.push(["pf-organization", "Enter your organization."]);
  if (!data.country) errors.push(["pf-country", "Select your country."]);
  CFG.survey.forEach((q) => {
    const c = form.querySelector('input[name="' + q.key + '"]:checked');
    if (c) data[q.key] = c.value; else errors.push(["opt-" + q.key + "-" + q.options[0].value, "Answer: " + q.prompt]);
  });
  if (opts.consent && !form.elements.consent.checked) errors.push(["consent", "Please agree to the data notice to create your account."]);
  return { data, errors };
}
function showFormErrors(form, errors) {
  form.querySelectorAll("[aria-invalid]").forEach((el) => el.removeAttribute("aria-invalid"));
  const box = form.querySelector(".form-errors");
  box.innerHTML = "";
  if (!errors.length) { box.hidden = true; return; }
  box.hidden = false;
  if (errors.length > 1) box.appendChild(h("p", { class: "form-error" }, "Please fix these " + errors.length + " things:"));
  box.appendChild(h("ul", null, errors.map(([id, msg]) => {
    const el = document.getElementById(id); if (el) el.setAttribute("aria-invalid", "true");
    return h("li", null, h("a", { href: "#" + id, onclick: (e) => { e.preventDefault(); const t = document.getElementById(id); if (t) t.focus(); } }, msg));
  })));
  box.focus();
}
function formErrorBox() { return h("div", { class: "form-errors", role: "alert", tabindex: "-1", hidden: true }); }
function setBusy(form, busy, label) {
  const b = form.querySelector('button[type="submit"]');
  if (!b) return;
  if (busy) { b.dataset.label = b.textContent; b.textContent = label; b.disabled = true; }
  else { b.textContent = b.dataset.label || b.textContent; b.disabled = false; }
}

/* ----------------------------------------------------------- auth view */

function viewAuth() {
  const root = h("div");
  root.appendChild(h("h1", { tabindex: "-1", "data-autofocus": true }, CFG.site.subtitle));
  root.appendChild(h("p", { class: "lead" }, CFG.site.intro));
  add(root, noticeBox());

  const tabs = h("div", { class: "seg", role: "group", "aria-label": "Account" });
  [["signup", "Create an account"], ["signin", "Sign in"]].forEach(([k, label]) =>
    tabs.appendChild(h("button", { type: "button", class: "btn seg-btn", "aria-pressed": state.authTab === k ? "true" : "false",
      onclick: () => { state.authTab = k; render(); const f = app.querySelector("form input"); if (f) f.focus(); } }, label)));
  root.appendChild(tabs);

  if (backend.mode === "demo") root.appendChild(demoHelp());
  root.appendChild(state.authTab === "signup" ? signUpForm() : signInForm());
  return root;
}

function demoHelp() {
  const L = backend.demoLogins;
  const fill = (who) => () => {
    state.authTab = "signin"; render();
    app.querySelector("#si-email").value = L[who].email;
    app.querySelector("#si-password").value = L[who].password;
    app.querySelector('#signin-form button[type="submit"]').focus();
  };
  return h("div", { class: "notice" },
    h("p", null, h("strong", null, "Try the demo accounts. "), "The admin can see every candidate. The example candidate already has results."),
    h("ul", { class: "plain-list" },
      h("li", null, "Admin: ", h("code", null, L.admin.email), " / ", h("code", null, L.admin.password)),
      h("li", null, "Candidate: ", h("code", null, L.candidate.email), " / ", h("code", null, L.candidate.password))),
    h("div", { class: "btn-row" },
      h("button", { type: "button", class: "btn btn-sm", onclick: fill("admin") }, "Sign in as admin"),
      h("button", { type: "button", class: "btn btn-sm", onclick: fill("candidate") }, "Sign in as candidate"),
      h("button", { type: "button", class: "btn btn-sm btn-quiet", onclick: async () => { await backend.resetDemoData(); state.notice = "Demo data reset."; render(); } }, "Reset demo data")));
}

function signUpForm() {
  const form = h("form", { class: "card", novalidate: true, id: "signup-form" });
  form.appendChild(h("h2", null, "Your details"));
  form.appendChild(h("div", { class: "field-grid" },
    field("pf-name", "Full name", h("input", { name: "name", type: "text", autocomplete: "name", maxlength: "120", required: true })),
    field("su-email", "Email", h("input", { name: "email", type: "email", autocomplete: "email", required: true })),
    field("su-password", "Password", h("input", { name: "password", type: "password", autocomplete: "new-password", required: true }),
      "At least " + CFG.signup.minPasswordLength + " characters."),
    field("pf-organization", "Organization", h("input", { name: "organization", type: "text", autocomplete: "organization", maxlength: "160", required: true })),
    field("pf-country", "Country", countrySelect(""))));
  form.appendChild(h("h2", { class: "mt" }, "Your practice profile"));
  form.appendChild(h("p", { class: "muted" }, "These answers choose which version of the question set you get. You can change them later."));
  add(form, routingFieldsets(null));
  form.appendChild(consentField());
  form.appendChild(formErrorBox());
  form.appendChild(h("div", { class: "btn-row" }, h("button", { type: "submit", class: "btn btn-primary" }, "Create account")));
  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    const { data, errors } = readProfileForm(form, { account: true, consent: true });
    showFormErrors(form, errors);
    if (errors.length) return;
    const { email, password } = data; delete data.email; delete data.password;
    data.consent = { accepted: true, version: CFG.signup.consentVersion };
    setBusy(form, true, "Creating account…");
    authBusy = true;
    try {
      const user = await backend.signUp(email, password, data);
      authBusy = false;
      await afterSignIn(user);
    } catch (err) {
      authBusy = false; setBusy(form, false);
      showFormErrors(form, [["su-email", friendlyError(err)]]);
    }
  });
  return form;
}

function signInForm() {
  const form = h("form", { class: "card narrow", novalidate: true, id: "signin-form" });
  form.appendChild(h("h2", null, "Sign in"));
  form.appendChild(field("si-email", "Email", h("input", { name: "email", type: "email", autocomplete: "email", required: true })));
  form.appendChild(field("si-password", "Password", h("input", { name: "password", type: "password", autocomplete: "current-password", required: true })));
  form.appendChild(formErrorBox());
  const msg = h("p", { class: "muted small", role: "status" });
  form.appendChild(h("div", { class: "btn-row" },
    h("button", { type: "submit", class: "btn btn-primary" }, "Sign in"),
    h("button", { type: "button", class: "btn btn-quiet btn-sm", onclick: async () => {
      const email = form.elements.email.value.trim();
      if (!email) { showFormErrors(form, [["si-email", "Enter your email address, then choose Forgot password."]]); return; }
      try { await backend.resetPassword(email); msg.textContent = "If an account exists for " + email + ", we've sent a link to reset the password."; }
      catch (err) { msg.textContent = friendlyError(err); }
    } }, "Forgot password?")));
  form.appendChild(msg);
  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    const email = form.elements.email.value.trim(), pw = form.elements.password.value;
    const errs = [];
    if (!email) errs.push(["si-email", "Enter your email address."]);
    if (!pw) errs.push(["si-password", "Enter your password."]);
    showFormErrors(form, errs); if (errs.length) return;
    setBusy(form, true, "Signing in…");
    authBusy = true;
    try { const user = await backend.signIn(email, pw); authBusy = false; await afterSignIn(user); }
    catch (err) { authBusy = false; setBusy(form, false); showFormErrors(form, [["si-password", friendlyError(err)]]); }
  });
  return form;
}

/* -------------------------------------------------------- profile view */

function viewProfile() {
  const p = state.profile, isNew = !p;
  const root = h("div");
  root.appendChild(h("h1", { tabindex: "-1", "data-autofocus": true }, isNew ? "Complete your profile" : "Edit your profile"));
  root.appendChild(h("p", { class: "lead" }, isNew
    ? "We need a few details before you start."
    : "Changes apply to your next practice set. Sets you've already started keep their questions."));
  const form = h("form", { class: "card", novalidate: true });
  form.appendChild(h("div", { class: "field-grid" },
    field("pf-name", "Full name", h("input", { name: "name", type: "text", autocomplete: "name", maxlength: "120", value: p ? p.name : "" })),
    field("pf-email", "Email", h("input", { type: "email", value: state.user.email, readonly: true, "aria-readonly": "true" }), "Your sign-in email can't be changed here."),
    field("pf-organization", "Organization", h("input", { name: "organization", type: "text", autocomplete: "organization", maxlength: "160", value: p ? p.organization : "" })),
    field("pf-country", "Country", countrySelect(p ? p.country : ""))));
  form.appendChild(h("h2", { class: "mt" }, "Your practice profile"));
  add(form, routingFieldsets(p));
  if (isNew) form.appendChild(consentField());
  form.appendChild(formErrorBox());
  form.appendChild(h("div", { class: "btn-row" },
    h("button", { type: "submit", class: "btn btn-primary" }, isNew ? "Save and continue" : "Save changes"),
    isNew ? null : h("button", { type: "button", class: "btn", onclick: goDashboard }, "Cancel")));
  form.addEventListener("submit", async (e) => {
    e.preventDefault();
    const { data, errors } = readProfileForm(form, { consent: isNew });
    showFormErrors(form, errors); if (errors.length) return;
    if (isNew) data.consent = { accepted: true, version: CFG.signup.consentVersion };
    setBusy(form, true, "Saving…");
    try {
      await backend.saveProfile(state.user.uid, data);
      state.profile = await backend.getProfile(state.user.uid);
      state.notice = isNew ? null : "Profile saved.";
      await goDashboard();
    } catch (err) { setBusy(form, false); showFormErrors(form, [["pf-name", friendlyError(err)]]); }
  });
  root.appendChild(form);
  return root;
}

/* ------------------------------------------------------ dashboard view */

function viewDashboard() {
  const p = state.profile;
  const root = h("div");
  root.appendChild(h("h1", { tabindex: "-1", "data-autofocus": true }, "Welcome, " + (p.name || "candidate")));
  add(root, noticeBox());

  const open = state.myAttempts.filter((a) => a.status === "in_progress").sort((a, b) => String(b.updatedAt).localeCompare(String(a.updatedAt)))[0];
  const done = state.myAttempts.filter((a) => a.status === "submitted").sort((a, b) => String(b.submittedAt).localeCompare(String(a.submittedAt)));

  const practice = h("section", { class: "card", "aria-labelledby": "prac-h" }, h("h2", { id: "prac-h" }, "Practice"));
  if (open) {
    const answered = Object.keys(open.answers || {}).length;
    practice.appendChild(h("p", null, "You have a practice set in progress: ", h("strong", null, answered + " of " + (open.order || []).length + " answered"),
      ", last saved " + fmtDate(open.updatedAt) + "."));
    practice.appendChild(h("div", { class: "btn-row" },
      h("button", { type: "button", class: "btn btn-primary", onclick: () => resumeAttempt(open) }, "Resume"),
      h("button", { type: "button", class: "btn", onclick: () => confirmThen("Start a new practice set?",
        "Your unfinished set will be closed without a score, and you'll get a new random question order.", "Start new set",
        () => startNewAttempt(open.id)) }, "Start a new set instead")));
  } else {
    practice.appendChild(h("p", null, "Each practice set includes every question for your profile, in a new random order each time."));
    practice.appendChild(h("div", { class: "btn-row" },
      h("button", { type: "button", class: "btn btn-primary", onclick: () => startNewAttempt() }, done.length ? "Start a new practice set" : "Start my practice set →")));
  }
  root.appendChild(practice);

  root.appendChild(h("section", { class: "card", "aria-labelledby": "prof-h" },
    h("div", { class: "card-head" }, h("h2", { id: "prof-h" }, "Your profile"),
      h("button", { type: "button", class: "btn btn-sm", onclick: () => { state.phase = "profile"; render(); } }, "Edit profile")),
    h("dl", { class: "dl" },
      dlRow("Practice profile", profileLabel(p)),
      dlRow("Organization", p.organization || "—"),
      dlRow("Country", window.countryName(p.country) || "—"),
      dlRow("Email", state.user.email))));

  const hist = h("section", { class: "card", "aria-labelledby": "hist-h" }, h("h2", { id: "hist-h" }, "Your results"));
  if (!done.length) hist.appendChild(h("p", { class: "muted m0" }, "Your scores will appear here after you submit a practice set."));
  else hist.appendChild(h("div", { class: "table-scroll" }, h("table", { class: "data-table" },
    h("thead", null, h("tr", null, ["Submitted", "Profile", "Score", ""].map((t) => h("th", { scope: "col" }, t)))),
    h("tbody", null, done.map((a) => h("tr", null,
      h("td", null, fmtDate(a.submittedAt)),
      h("td", null, profileLabel(a)),
      h("td", { class: "num" }, a.total ? a.score + " / " + a.total + " (" + pct(a.score, a.total) + "%)" : "—"),
      h("td", null, h("button", { type: "button", class: "btn btn-sm", onclick: () => openReview(a, p, true) }, "Review"))))))));
  root.appendChild(hist);
  return root;
}
function dlRow(k, v) { return h("div", { class: "dl-row" }, h("dt", null, k), h("dd", null, v)); }

/* ----------------------------------------------------------- quiz view */

function viewQuiz() {
  const a = state.attempt, total = a.order.length, q = a.order[a.current], n = a.current + 1;
  const isLast = a.current === total - 1;
  const counts = () => {
    const ans = a.order.filter((x) => a.answers[x.id]).length, fl = a.order.filter((x) => a.flags[x.id]).length;
    return ans + " answered · " + fl + " flagged";
  };
  const root = h("div");
  root.appendChild(h("div", { class: "progress-head" },
    h("h1", { class: "progress-count", tabindex: "-1", "data-autofocus": true }, "Question " + n + " of " + total),
    h("span", { class: "muted small", id: "answered-count" }, counts()),
    h("span", { class: "save-status small", id: "save-status", role: "status", "data-state": saveState }, saveLabel())));
  root.appendChild(h("div", { class: "progress-bar", role: "progressbar", "aria-label": "Progress through the set",
    "aria-valuemin": "1", "aria-valuemax": String(total), "aria-valuenow": String(n) },
    h("span", { style: "width:" + ((n / total) * 100).toFixed(2) + "%" })));

  const card = h("section", { class: "card q-card", "aria-labelledby": "stem-" + q.id });
  if (CFG.quiz.showDimensionTag || a.flags[q.id])
    card.appendChild(h("div", { class: "chips mb" },
      CFG.quiz.showDimensionTag ? h("span", { class: "chip" }, dimLabel(q.dimension)) : null,
      a.flags[q.id] ? h("span", { class: "chip chip-flag" }, "⚑ Flagged for review") : null));
  const opts = h("div", { class: "options" });
  LETTERS.forEach((L) => {
    const id = "ans-" + q.id + "-" + L;
    const input = h("input", { type: "radio", name: "answer", id, value: L, checked: a.answers[q.id] === L });
    input.addEventListener("change", () => {
      a.answers[q.id] = L; markDirty(true);
      document.getElementById("answered-count").textContent = counts();
    });
    opts.appendChild(h("label", { class: "option", for: id }, input,
      h("span", { class: "opt-letter", "aria-hidden": "true" }, L + "."),
      h("span", { class: "opt-text", dir: "auto" }, h("span", { class: "visually-hidden" }, "Option " + L + ": "), q.options[L])));
  });
  card.appendChild(h("fieldset", null, h("legend", null, h("span", { class: "stem", id: "stem-" + q.id, dir: "auto" }, q.stem)), opts));

  const flagged = !!a.flags[q.id];
  card.appendChild(h("div", { class: "btn-row q-nav" },
    h("button", { type: "button", class: "btn", disabled: a.current === 0, onclick: () => goTo(a.current - 1) }, "← Previous"),
    h("button", { type: "button", class: "btn btn-flag", "aria-pressed": flagged ? "true" : "false", onclick: () => {
      if (a.flags[q.id]) delete a.flags[q.id]; else a.flags[q.id] = true;
      markDirty(true); render();
      const fb = app.querySelector(".btn-flag"); if (fb) fb.focus();
      announce(a.flags[q.id] ? "Question flagged for review." : "Flag removed.");
    } }, flagged ? "⚑ Flagged" : "⚐ Flag for review"),
    h("span", { class: "spacer" }),
    isLast
      ? h("button", { type: "button", class: "btn btn-primary", onclick: () => { flushSave(); state.phase = "summary"; render(); } }, "Review & submit →")
      : h("button", { type: "button", class: "btn btn-primary", onclick: () => goTo(a.current + 1) }, "Next →")));
  root.appendChild(card);
  root.appendChild(h("div", { class: "btn-row" },
    h("button", { type: "button", class: "btn btn-quiet btn-sm", onclick: () => { flushSave(); state.phase = "summary"; render(); } }, "See all questions / submit")));
  root.appendChild(h("p", { class: "muted small mt" }, "Your progress saves automatically. You can sign out and resume later from your dashboard."));
  return root;
}

/* -------------------------------------------------------- summary view */

function viewSummary() {
  const a = state.attempt;
  const unanswered = [], flagged = [];
  a.order.forEach((q, i) => { if (!a.answers[q.id]) unanswered.push(i); if (a.flags[q.id]) flagged.push(i); });
  const root = h("div");
  root.appendChild(h("h1", { tabindex: "-1", "data-autofocus": true }, "Review before submitting"));
  root.appendChild(h("div", { class: "stat-row" },
    stat(a.order.length - unanswered.length, "Answered"), stat(unanswered.length, "Unanswered"), stat(flagged.length, "Flagged")));
  const jump = (title, list, empty) => h("section", { class: "card", "aria-label": title },
    h("h2", null, title + " (" + list.length + ")"),
    list.length ? h("ul", { class: "jump-list" }, list.map((i) => h("li", null,
      h("button", { type: "button", class: "btn btn-sm", onclick: () => goTo(i) }, "Question " + (i + 1)))))
      : h("p", { class: "muted m0" }, empty));
  root.appendChild(jump("Unanswered questions", unanswered, "Every question has an answer."));
  root.appendChild(jump("Flagged for review", flagged, "No questions flagged."));

  const grid = h("ul", { class: "grid-nav", "aria-label": "All questions" });
  a.order.forEach((q, i) => {
    const ans = !!a.answers[q.id], fl = !!a.flags[q.id];
    const label = "Question " + (i + 1) + ", " + (ans ? "answered" : "unanswered") + (fl ? ", flagged" : "");
    grid.appendChild(h("li", null, h("button", { type: "button", class: (ans ? "answered " : "") + (fl ? "flagged" : ""),
      "aria-label": label, title: label, onclick: () => goTo(i) }, String(i + 1))));
  });
  root.appendChild(h("section", { class: "card", "aria-label": "All questions" }, h("h2", null, "All questions"),
    h("div", { class: "legend-row", "aria-hidden": "true" },
      h("span", { class: "lg-answered" }, "Answered"), h("span", null, "Unanswered"), h("span", { class: "lg-flagged" }, "Flagged")), grid));
  root.appendChild(h("div", { class: "card" },
    unanswered.length ? h("p", { class: "form-error" }, unanswered.length + " question" + (unanswered.length === 1 ? " is" : "s are") + " unanswered and will be marked incorrect.") : null,
    h("p", { class: "form-error", id: "submit-error", tabindex: "-1", role: "alert", hidden: true }),
    h("div", { class: "btn-row spread" },
      h("button", { type: "button", class: "btn", onclick: () => goTo(a.current) }, "← Back to questions"),
      h("button", { type: "button", class: "btn btn-primary", id: "submit-btn", onclick: submitAttempt }, "Submit answers"))));
  return root;
}
function stat(num, label) {
  return h("div", { class: "stat" }, h("span", { class: "stat-num" }, String(num)), h("span", { class: "stat-label" }, label));
}

/* ------------------------------------------------ results / review view */

function viewResults() {
  const r = state.review, total = r.order.length;
  let correct = 0; const dims = {};
  r.order.forEach((q) => {
    const ok = r.answers[q.id] === q.answer; if (ok) correct++;
    const d = q.dimension || ""; dims[d] = dims[d] || { correct: 0, total: 0 };
    dims[d].total++; if (ok) dims[d].correct++;
  });
  const dimOrder = Object.keys(dims).sort((a, b) => dimLabel(a).localeCompare(dimLabel(b)));
  const p = pct(correct, total);
  const adminView = !r.own;

  const root = h("div");
  if (adminView) root.appendChild(h("p", { class: "m0" }, h("button", { type: "button", class: "btn btn-quiet btn-sm", onclick: () => { state.phase = "admin"; render(); } }, "← Back to candidate")));
  root.appendChild(h("h1", { tabindex: "-1", "data-autofocus": true },
    adminView ? "Results: " + (r.owner && r.owner.name || "candidate") : "Your results"));
  root.appendChild(h("section", { class: "card", "aria-label": "Overall score" },
    h("div", { class: "score-hero" }, h("div", { class: "score-big" }, p + "%"),
      h("div", null, h("p", { class: "score-line" }, correct + " of " + total + " correct"),
        h("p", { class: "muted m0" }, profileLabel(r.profile) + " · set version " + (r.branch.version || "—") +
          (r.attempt && r.attempt.submittedAt ? " · submitted " + fmtDate(r.attempt.submittedAt) : "") +
          (r.attempt && r.attempt.status === "in_progress" ? " · not submitted yet" : ""))))));

  root.appendChild(h("section", { class: "card", "aria-labelledby": "dim-h" }, h("h2", { id: "dim-h" }, "Score by dimension"),
    barTable(["Dimension", "Correct", "Score"], dimOrder.map((d) => ({
      label: dimLabel(d), cells: [dims[d].correct + " / " + dims[d].total], value: pct(dims[d].correct, dims[d].total) })))));

  const listWrap = h("div");
  const drawList = () => {
    listWrap.innerHTML = "";
    const ol = h("ol", { class: "review-list" });
    r.order.forEach((q, i) => {
      const mine = r.answers[q.id], ok = mine === q.answer;
      if (state.reviewFilter === "wrong" && (ok || !mine)) return;
      if (state.reviewFilter === "blank" && mine) return;
      if (state.reviewFilter === "flagged" && !r.flags[q.id]) return;
      const status = !mine ? "Unanswered" : ok ? "Correct" : "Incorrect";
      const item = h("li", { class: "review-item " + (!mine ? "is-blank" : ok ? "is-correct" : "is-wrong") },
        h("div", { class: "review-meta" }, h("strong", null, "Question " + (i + 1)),
          h("span", { class: "chip " + (!mine ? "" : ok ? "chip-ok" : "chip-bad") }, (ok ? "✓ " : mine ? "✗ " : "– ") + status),
          h("span", { class: "chip" }, dimLabel(q.dimension)),
          r.flags[q.id] ? h("span", { class: "chip chip-flag" }, "⚑ Flagged") : null,
          h("span", { class: "muted small" }, "ID " + q.id)),
        h("p", { class: "stem stem-sm", dir: "auto" }, q.stem));
      item.appendChild(h("ul", { class: "review-opts" }, LETTERS.map((L) => {
        const isC = L === q.answer, isMine = L === mine;
        return h("li", { class: isC ? "correct" : isMine ? "chosen-wrong" : "" },
          h("span", { class: "opt-letter" }, L + "."), h("span", { class: "opt-text", dir: "auto" }, q.options[L]),
          isMine || isC ? h("span", { class: "tags" }, isMine ? h("span", { class: "tag tag-yours" }, adminView ? "Their answer" : "Your answer") : null,
            isC ? h("span", { class: "tag tag-correct" }, "Correct answer") : null) : null);
      })));
      item.appendChild(h("p", { class: "small mt0" }, h("strong", null, adminView ? "Their answer: " : "Your answer: "), mine || "none", " · ",
        h("strong", null, "Correct answer: "), q.answer));
      if (q.explanation) item.appendChild(h("p", { class: "explanation", dir: "auto" }, h("strong", null, "Why: "), q.explanation));
      ol.appendChild(item);
    });
    listWrap.appendChild(ol.children.length ? ol : h("p", { class: "muted" }, "No questions match this filter."));
  };
  const filterRow = h("div", { class: "filter-row", role: "group", "aria-label": "Filter review list" });
  [["all", "All"], ["wrong", "Incorrect"], ["blank", "Unanswered"], ["flagged", "Flagged"]].forEach(([k, label]) =>
    filterRow.appendChild(h("button", { type: "button", class: "btn btn-sm", "aria-pressed": state.reviewFilter === k ? "true" : "false",
      onclick: (e) => {
        state.reviewFilter = k;
        [...filterRow.children].forEach((b) => b.setAttribute("aria-pressed", "false"));
        e.currentTarget.setAttribute("aria-pressed", "true");
        drawList(); announce("Showing " + label.toLowerCase() + " questions.");
      } }, label)));
  drawList();
  root.appendChild(h("section", { "aria-labelledby": "rev-h" }, h("h2", { id: "rev-h" }, "Review every question"), filterRow, listWrap));

  if (!adminView) root.appendChild(h("div", { class: "card" },
    h("p", null, "Want another attempt? A new practice set uses a new random question order."),
    h("div", { class: "btn-row" },
      h("button", { type: "button", class: "btn btn-primary", onclick: () => startNewAttempt() }, "Start a new practice set"),
      h("button", { type: "button", class: "btn", onclick: goDashboard }, "Back to my dashboard"))));
  return root;
}

// Table with a proportional bar in the last column. rows: [{label, cells:[...], value: 0-100}]
function barTable(headers, rows, empty) {
  if (!rows.length) return h("p", { class: "muted m0" }, empty || "No data yet.");
  return h("div", { class: "table-scroll" }, h("table", { class: "dim-table" },
    h("thead", null, h("tr", null, headers.map((t) => h("th", { scope: "col" }, t)), h("th", { scope: "col" }, h("span", { class: "visually-hidden" }, "Bar")))),
    h("tbody", null, rows.map((r) => h("tr", null,
      h("th", { scope: "row" }, r.label),
      r.cells.map((c) => h("td", { class: "num" }, c)),
      h("td", { class: "num" }, r.value === null ? "—" : r.value + "%"),
      h("td", { class: "bar-cell" }, r.value === null ? null : h("div", { class: "bar", title: r.label + ": " + r.value + "%", "aria-hidden": "true" },
        h("span", { style: "width:" + r.value + "%" }))))))));
}

/* ======================================================= admin console */

async function openAdmin() {
  await flushSave();
  state.attempt = null;
  state.phase = "admin";
  if (!state.admin.users) await loadAdminData(); else render();
}

async function loadAdminData() {
  showLoading("Loading candidates and results…");
  try {
    const [users, attempts] = await Promise.all([backend.adminListUsers(), backend.adminListAttempts()]);
    const ids = [...new Set(attempts.map((a) => a.branch_id).filter(Boolean))];
    const branches = {};
    await Promise.all(ids.map((id) => loadBranch(id).then((b) => { branches[id] = b; }, () => { branches[id] = null; })));
    // Re-score from stored answers against the answer key, so a tampered score can't skew analytics.
    attempts.forEach((a) => {
      const b = branches[a.branch_id];
      a._branchOk = !!b && (b.version || "") === (a.branch_version || "");
      if (a.status === "submitted") {
        if (a._branchOk) Object.assign(a, { _calc: scoreAnswers(b, a.answers || {}) });
        else a._calc = { score: a.score || 0, total: a.total || 0, byDimension: a.byDimension || {} };
        a._pct = pct(a._calc.score, a._calc.total);
      }
    });
    state.admin.users = users; state.admin.attempts = attempts; state.admin.branches = branches;
    state.admin.loadedAt = new Date();
    state.phase = "admin"; render();
  } catch (e) {
    showError("We couldn't load the admin data.", friendlyError(e), [], [["Back to my dashboard", goDashboard, true]]);
  }
}

function viewAdmin() {
  const A = state.admin;
  const root = h("div");
  root.appendChild(h("div", { class: "card-head" },
    h("h1", { tabindex: "-1", "data-autofocus": true, class: "m0" }, "Admin"),
    h("div", { class: "btn-row" },
      h("span", { class: "muted small" }, "Loaded " + (A.loadedAt ? A.loadedAt.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" }) : "")),
      h("button", { type: "button", class: "btn btn-sm", onclick: loadAdminData }, "Refresh"))));
  const tabs = h("div", { class: "seg mt", role: "group", "aria-label": "Admin sections" });
  [["overview", "Analytics"], ["candidates", "Candidates"], ["export", "Export CSV"]].forEach(([k, label]) =>
    tabs.appendChild(h("button", { type: "button", class: "btn seg-btn", "aria-pressed": A.tab === k && !(k === "candidates" && A.selectedUid) ? "true" : "false",
      onclick: () => { A.tab = k; A.selectedUid = null; render(); } }, label)));
  root.appendChild(tabs);
  if (A.tab === "overview") root.appendChild(adminOverview());
  else if (A.tab === "candidates") root.appendChild(A.selectedUid ? adminCandidate(A.selectedUid) : adminCandidates());
  else root.appendChild(adminExport());
  return root;
}

function submittedFor(scope) {
  const subs = state.admin.attempts.filter((a) => a.status === "submitted");
  if (scope !== "latest") return subs;
  const latest = {};
  subs.forEach((a) => { if (!latest[a.uid] || String(a.submittedAt) > String(latest[a.uid].submittedAt)) latest[a.uid] = a; });
  return Object.values(latest);
}

function adminOverview() {
  const A = state.admin;
  const subs = submittedFor(A.scope);
  const allSubs = A.attempts.filter((a) => a.status === "submitted");
  const inProg = A.attempts.filter((a) => a.status === "in_progress").length;
  const active = new Set(allSubs.map((a) => a.uid)).size;
  const avg = subs.length ? Math.round(subs.reduce((s, a) => s + a._pct, 0) / subs.length) : null;

  const wrap = h("div");
  wrap.appendChild(h("div", { class: "stat-row mt" },
    stat(A.users.length, "Registered candidates"), stat(active, "Submitted at least once"),
    stat(allSubs.length, "Submitted attempts"), stat(inProg, "In progress"),
    stat(avg === null ? "—" : avg + "%", "Average score")));

  const scopeSel = h("select", { id: "scope", onchange: (e) => { A.scope = e.target.value; render(); } },
    h("option", { value: "all", selected: A.scope === "all" }, "All submitted attempts"),
    h("option", { value: "latest", selected: A.scope === "latest" }, "Each candidate's latest attempt"));
  wrap.appendChild(h("div", { class: "field inline-field" }, h("label", { for: "scope" }, "Analytics include"), scopeSel));

  const groupRows = (key) => surveyQ(key).options.map((o) => {
    const g = subs.filter((a) => a[key] === o.value);
    return { label: o.label, cells: [String(g.length)], value: g.length ? Math.round(g.reduce((s, a) => s + a._pct, 0) / g.length) : null };
  });
  CFG.survey.forEach((q) => wrap.appendChild(h("section", { class: "card", "aria-label": "Average score by " + q.key },
    h("h2", null, "Average score by " + optionAxisName(q.key)),
    barTable([optionAxisName(q.key, true), "Attempts", "Avg score"], groupRows(q.key)))));

  // By dimension (pooled)
  const dims = {};
  subs.forEach((a) => Object.entries(a._calc.byDimension || {}).forEach(([d, v]) => {
    dims[d] = dims[d] || { correct: 0, total: 0 }; dims[d].correct += v.correct; dims[d].total += v.total;
  }));
  wrap.appendChild(h("section", { class: "card", "aria-label": "Score by dimension" }, h("h2", null, "Score by dimension"),
    h("p", { class: "muted small" }, "Share of all answers in each dimension that were correct."),
    barTable(["Dimension", "Correct answers", "Score"], Object.keys(dims).sort((a, b) => dimLabel(a).localeCompare(dimLabel(b)))
      .map((d) => ({ label: dimLabel(d), cells: [dims[d].correct + " / " + dims[d].total], value: pct(dims[d].correct, dims[d].total) })))));

  // Most-missed questions (IDs are shared across branches; wording shown from one branch)
  const qs = {};
  subs.forEach((a) => {
    const b = A.branches[a.branch_id]; if (!a._branchOk) return;
    b.questions.forEach((q) => {
      const e = qs[q.id] = qs[q.id] || { id: q.id, dimension: q.dimension, stem: q.stem, n: 0, correct: 0 };
      e.n++; if ((a.answers || {})[q.id] === q.answer) e.correct++;
    });
  });
  const missed = Object.values(qs).sort((x, y) => x.correct / x.n - y.correct / y.n || y.n - x.n).slice(0, 10);
  wrap.appendChild(h("section", { class: "card", "aria-label": "Most-missed questions" }, h("h2", null, "Most-missed questions"),
    h("p", { class: "muted small" }, "Lowest share answered correctly. Wording shown is from one branch; question IDs and answers are the same in every branch."),
    missed.length ? h("div", { class: "table-scroll" }, h("table", { class: "data-table" },
      h("thead", null, h("tr", null, ["ID", "Question", "Dimension", "Correct"].map((t) => h("th", { scope: "col" }, t)))),
      h("tbody", null, missed.map((m) => h("tr", null, h("td", null, m.id),
        h("td", { class: "clip", dir: "auto" }, m.stem), h("td", null, dimLabel(m.dimension)),
        h("td", { class: "num" }, pct(m.correct, m.n) + "% of " + m.n)))))) : h("p", { class: "muted m0" }, "No submitted attempts yet.")));

  // By branch
  const byBranch = {};
  subs.forEach((a) => { (byBranch[a.branch_id] = byBranch[a.branch_id] || []).push(a._pct); });
  wrap.appendChild(h("section", { class: "card", "aria-label": "Average score by branch" }, h("h2", null, "Average score by branch"),
    barTable(["Branch", "Attempts", "Avg score"], Object.keys(byBranch).sort().map((b) => ({
      label: b, cells: [String(byBranch[b].length)], value: Math.round(byBranch[b].reduce((s, x) => s + x, 0) / byBranch[b].length) })),
      "No submitted attempts yet.")));
  return wrap;
}
function optionAxisName(key, cap) {
  const n = { persona: "persona", career_stage: "career stage", region: "region" }[key] || key;
  return cap ? n.charAt(0).toUpperCase() + n.slice(1) : n;
}

function candidateRows() {
  const A = state.admin, f = A.filter, q = f.q.toLowerCase();
  return A.users.filter((u) => {
    if (f.persona && u.persona !== f.persona) return false;
    if (f.career_stage && u.career_stage !== f.career_stage) return false;
    if (f.region && u.region !== f.region) return false;
    if (q && ![u.name, u.email, u.organization, window.countryName(u.country)].some((x) => String(x || "").toLowerCase().includes(q))) return false;
    return true;
  }).map((u) => {
    const mine = A.attempts.filter((a) => a.uid === u.uid);
    const subs = mine.filter((a) => a.status === "submitted").sort((a, b) => String(b.submittedAt).localeCompare(String(a.submittedAt)));
    return { u, submitted: subs.length, inProgress: mine.some((a) => a.status === "in_progress"), latest: subs[0] || null,
      best: subs.length ? Math.max(...subs.map((a) => a._pct)) : null };
  }).sort((a, b) => String(b.u.createdAt).localeCompare(String(a.u.createdAt)));
}

function adminCandidates() {
  const A = state.admin, f = A.filter;
  const wrap = h("div", { class: "mt" });
  const tableWrap = h("div");
  const draw = () => {
    const rows = candidateRows();
    tableWrap.innerHTML = "";
    tableWrap.appendChild(h("p", { class: "muted small", role: "status" }, rows.length + " of " + A.users.length + " candidates"));
    if (!rows.length) { tableWrap.appendChild(h("p", { class: "muted" }, "No candidates match these filters.")); return; }
    tableWrap.appendChild(h("div", { class: "table-scroll card flush" }, h("table", { class: "data-table" },
      h("thead", null, h("tr", null, ["Name", "Email", "Organization", "Country", "Profile", "Submitted", "Latest", "Best", "Joined"].map((t) => h("th", { scope: "col" }, t)))),
      h("tbody", null, rows.map((r) => h("tr", null,
        h("td", null, h("button", { type: "button", class: "link-btn", onclick: () => { A.selectedUid = r.u.uid; render(); } }, r.u.name || "(no name)")),
        h("td", null, r.u.email), h("td", null, r.u.organization || "—"), h("td", null, window.countryName(r.u.country) || "—"),
        h("td", null, profileLabel(r.u)),
        h("td", { class: "num" }, String(r.submitted), r.inProgress ? h("span", { class: "chip chip-sm", title: "Has a set in progress" }, "+1 open") : null),
        h("td", { class: "num" }, r.latest ? r.latest._pct + "%" : "—"),
        h("td", { class: "num" }, r.best === null ? "—" : r.best + "%"),
        h("td", { class: "num" }, fmtDate(r.u.createdAt))))))));
  };
  const sel = (key) => h("select", { id: "f-" + key, onchange: (e) => { f[key] = e.target.value; draw(); } },
    h("option", { value: "" }, "All"), surveyQ(key).options.map((o) => h("option", { value: o.value, selected: f[key] === o.value }, o.label)));
  wrap.appendChild(h("div", { class: "filters" },
    h("div", { class: "field" }, h("label", { for: "f-q" }, "Search"),
      h("input", { id: "f-q", type: "search", value: f.q, placeholder: "Name, email, organization, country", oninput: (e) => { f.q = e.target.value; draw(); } })),
    CFG.survey.map((q) => h("div", { class: "field" }, h("label", { for: "f-" + q.key }, optionAxisName(q.key, true)), sel(q.key)))));
  draw();
  wrap.appendChild(tableWrap);
  return wrap;
}

function adminCandidate(uid) {
  const A = state.admin;
  const u = A.users.find((x) => x.uid === uid);
  const wrap = h("div", { class: "mt" });
  wrap.appendChild(h("button", { type: "button", class: "btn btn-quiet btn-sm", onclick: () => { A.selectedUid = null; render(); } }, "← All candidates"));
  if (!u) { wrap.appendChild(h("p", null, "Candidate not found.")); return wrap; }
  wrap.appendChild(h("section", { class: "card mt", "aria-labelledby": "cand-h" }, h("h2", { id: "cand-h" }, u.name || u.email),
    h("dl", { class: "dl" }, dlRow("Email", u.email), dlRow("Organization", u.organization || "—"),
      dlRow("Country", window.countryName(u.country) || "—"), dlRow("Practice profile", profileLabel(u)),
      dlRow("Branch", branchIdFrom(u)), dlRow("Joined", fmtDate(u.createdAt)),
      dlRow("Consent", u.consent && u.consent.accepted ? "Accepted (" + (u.consent.version || "—") + ") on " + fmtDate(u.consent.at) : "—"))));
  const mine = A.attempts.filter((a) => a.uid === uid).sort((a, b) => String(b.startedAt).localeCompare(String(a.startedAt)));
  wrap.appendChild(h("section", { class: "card", "aria-labelledby": "att-h" }, h("h2", { id: "att-h" }, "Attempts (" + mine.length + ")"),
    mine.length ? h("div", { class: "table-scroll" }, h("table", { class: "data-table" },
      h("thead", null, h("tr", null, ["Started", "Status", "Branch", "Answered", "Score", ""].map((t) => h("th", { scope: "col" }, t)))),
      h("tbody", null, mine.map((a) => h("tr", null,
        h("td", null, fmtDate(a.startedAt)),
        h("td", null, h("span", { class: "chip chip-sm " + (a.status === "submitted" ? "chip-ok" : a.status === "abandoned" ? "" : "chip-flag") },
          { submitted: "Submitted", in_progress: "In progress", abandoned: "Closed" }[a.status] || a.status)),
        h("td", null, a.branch_id + " v" + (a.branch_version || "—")),
        h("td", { class: "num" }, Object.keys(a.answers || {}).length + " / " + (a.order || []).length),
        h("td", { class: "num" }, a.status === "submitted" ? a._calc.score + " / " + a._calc.total + " (" + a._pct + "%)" : "—"),
        h("td", null, h("button", { type: "button", class: "btn btn-sm", onclick: () => openReview(a, u, false) }, "View answers")))))))
      : h("p", { class: "muted m0" }, "No attempts yet.")));
  return wrap;
}

/* ------------------------------------------------------------ CSV export */

function csv(rows) {
  const esc = (v) => {
    let s = v === null || v === undefined ? "" : String(v);
    if (/^[=+\-@\t\r]/.test(s)) s = "'" + s; // stop spreadsheet formula injection
    return /[",\n\r]/.test(s) ? '"' + s.replace(/"/g, '""') + '"' : s;
  };
  return "﻿" + rows.map((r) => r.map(esc).join(",")).join("\r\n") + "\r\n";
}
async function saveFile(filename, text) {
  try {
    if (window.claude && typeof window.claude.use === "function") {
      const dl = await window.claude.use("downloads");
      if (dl) { await dl.save({ filename, data: new Blob([text], { type: "text/csv;charset=utf-8" }) }); return true; }
    }
  } catch (e) { /* fall back to a normal download */ }
  const url = URL.createObjectURL(new Blob([text], { type: "text/csv;charset=utf-8" }));
  const a = h("a", { href: url, download: filename });
  document.body.appendChild(a); a.click(); a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 5000);
  return true;
}
function exportsDef() {
  const A = state.admin;
  const byUid = Object.fromEntries(A.users.map((u) => [u.uid, u]));
  const stamp = new Date().toISOString().slice(0, 10);
  const dimsSeen = [...new Set(A.attempts.flatMap((a) => Object.keys((a._calc && a._calc.byDimension) || {})))].sort();
  return [
    { file: "candidates-" + stamp + ".csv", label: "Candidates", desc: "One row per account: details, profile, consent and attempt summary.",
      rows: () => [["uid", "name", "email", "organization", "country_code", "country", "persona", "career_stage", "region", "branch_id",
        "consent_version", "consent_at", "created_at", "attempts_submitted", "latest_score_pct", "best_score_pct"]]
        .concat(candidateRowsAll().map((r) => [r.u.uid, r.u.name, r.u.email, r.u.organization, r.u.country, window.countryName(r.u.country),
          r.u.persona, r.u.career_stage, r.u.region, branchIdFrom(r.u), r.u.consent && r.u.consent.version, r.u.consent && r.u.consent.at,
          r.u.createdAt, r.submitted, r.latest ? r.latest._pct : "", r.best === null ? "" : r.best])) },
    { file: "attempts-" + stamp + ".csv", label: "Attempts", desc: "One row per practice set: status, dates, score and score by dimension.",
      rows: () => [["attempt_id", "uid", "name", "email", "branch_id", "branch_version", "persona", "career_stage", "region", "status",
        "started_at", "submitted_at", "answered", "flagged", "score", "total", "score_pct"].concat(dimsSeen.map((d) => "dim_" + (d || "general") + "_pct"))]
        .concat(A.attempts.map((a) => {
          const u = byUid[a.uid] || {}, c = a._calc;
          return [a.id, a.uid, u.name, u.email, a.branch_id, a.branch_version, a.persona, a.career_stage, a.region, a.status,
            a.startedAt, a.submittedAt, Object.keys(a.answers || {}).length, Object.keys(a.flags || {}).length,
            c ? c.score : "", c ? c.total : "", c ? a._pct : ""].concat(dimsSeen.map((d) => c && c.byDimension[d] ? pct(c.byDimension[d].correct, c.byDimension[d].total) : ""));
        })) },
    { file: "responses-" + stamp + ".csv", label: "Responses", desc: "One row per question per attempt: answer given, correct answer and whether it was right. Good for item analysis.",
      rows: () => {
        const out = [["attempt_id", "uid", "email", "branch_id", "status", "position", "question_id", "dimension", "answer", "correct_answer", "is_correct", "flagged"]];
        A.attempts.forEach((a) => {
          const b = a._branchOk ? A.branches[a.branch_id] : null;
          const key = b ? Object.fromEntries(b.questions.map((q) => [q.id, q])) : {};
          (a.order || []).forEach((qid, i) => {
            const q = key[qid], ans = (a.answers || {})[qid] || "";
            out.push([a.id, a.uid, (byUid[a.uid] || {}).email, a.branch_id, a.status, i + 1, qid, q ? q.dimension : "", ans,
              q ? q.answer : "", q ? (ans === q.answer ? 1 : 0) : "", (a.flags || {})[qid] ? 1 : 0]);
          });
        });
        return out;
      } },
  ];
}
function candidateRowsAll() {
  const f = state.admin.filter, saved = Object.assign({}, f);
  Object.assign(f, { q: "", persona: "", career_stage: "", region: "" });
  const rows = candidateRows(); Object.assign(f, saved); return rows;
}
function adminExport() {
  const wrap = h("div", { class: "mt" });
  const status = h("p", { class: "muted small", role: "status" });
  wrap.appendChild(h("p", { class: "muted" }, "Files open in Excel or Google Sheets (UTF-8). They contain personal data: store and share them only as your data agreement allows."));
  exportsDef().forEach((d) => wrap.appendChild(h("section", { class: "card export-card" },
    h("div", null, h("h2", null, d.label), h("p", { class: "muted m0" }, d.desc)),
    h("button", { type: "button", class: "btn", onclick: async () => {
      const rows = d.rows();
      await saveFile(d.file, csv(rows));
      status.textContent = "Prepared " + d.file + " (" + (rows.length - 1) + " rows).";
    } }, "Download " + d.label.toLowerCase()))));
  wrap.appendChild(status);
  return wrap;
}

/* ================================================================= boot */

async function boot() {
  document.getElementById("site-title").textContent = CFG.site.title;
  document.getElementById("privacy-note").textContent = CFG.site.privacyNote;
  document.title = CFG.site.title;
  render();
  try {
    if (CFG.backend.mode === "firebase") {
      if (!CFG.backend.firebase || !CFG.backend.firebase.apiKey || !CFG.backend.firebase.projectId)
        throw Object.assign(new Error("Firebase mode is on, but the Firebase settings in js/config.js are empty."), { setup: true });
      const mod = window.__issipFirebase ? { createFirebaseBackend: window.__issipFirebase } : await import("./backend-firebase.js");
      backend = await mod.createFirebaseBackend(CFG.backend);
    } else {
      backend = await createDemoBackend({ loadBranch });
    }
  } catch (e) {
    showError("The site isn't set up yet", (e && e.message) || String(e),
      e && e.setup ? ["See README → Firebase setup, or set backend.mode to \"demo\"."] : ["Could not load the account service. Check your connection, then reload."],
      [["Reload", () => location.reload(), true]]);
    return;
  }
  backend.onAuthChange(onAuth);
}

// Exposed for automated tests only. Contains no network or AI calls.
window.__issip = { shuffle, branchIdFrom, validateBranch, scoreAnswers, csv, state, get backend() { return backend; } };
boot();
