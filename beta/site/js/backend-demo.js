/* Demo backend — keeps accounts and results in THIS browser (localStorage).
   Same interface as backend-firebase.js, so the app code is identical in both modes.
   Not secure and not shared between devices: use only for previews and testing.

   Backend interface (all methods return Promises unless noted):
     mode                              "demo" | "firebase"
     onAuthChange(cb)                  cb({uid, email} | null); fires once at start, then on every change
     signUp(email, password, profile)  creates the account and the profile document
     signIn(email, password) / signOut() / resetPassword(email)
     getProfile(uid) → profile | null     saveProfile(uid, profile)
     isAdmin(uid) → boolean
     createAttempt(data) → id   updateAttempt(id, patch)   getAttempt(id)   listAttempts(uid)
     adminListUsers() → [{uid, ...profile}]   adminListAttempts() → [{id, ...attempt}]
   Errors are thrown as Error objects with a Firebase-style `code`. */

const KEY = "issip-demo-db-v1";

function err(code, message) { const e = new Error(message || code); e.code = code; return e; }
function now() { return new Date().toISOString(); }
function uid() { return "u_" + Math.random().toString(36).slice(2, 10) + Date.now().toString(36); }
function clone(x) { return x == null ? x : JSON.parse(JSON.stringify(x)); }

async function hash(pw) {
  try {
    const buf = await crypto.subtle.digest("SHA-256", new TextEncoder().encode("issip-demo:" + pw));
    return Array.from(new Uint8Array(buf)).map((b) => b.toString(16).padStart(2, "0")).join("");
  } catch (e) { return "plain:" + pw; }
}

export const DEMO_LOGINS = {
  admin: { email: "admin@demo.test", password: "demo-admin" },
  candidate: { email: "candidate1@example.com", password: "demo-candidate" },
};

export async function createDemoBackend({ loadBranch }) {
  let memory = null;
  function load() {
    try { const raw = localStorage.getItem(KEY); if (raw) return JSON.parse(raw); } catch (e) { /* fall through */ }
    return memory;
  }
  function save(db) {
    memory = db;
    try { localStorage.setItem(KEY, JSON.stringify(db)); } catch (e) { /* memory only */ }
  }

  let db = load();
  if (!db || db.v !== 1) { db = await seed(); save(db); }

  const listeners = [];
  function emit() { const u = current(); listeners.forEach((cb) => cb(u)); }
  function current() {
    const u = db.session && db.accounts[db.session];
    return u ? { uid: db.session, email: u.email } : null;
  }
  function need() { const u = current(); if (!u) throw err("permission-denied", "Not signed in."); return u; }
  function canSeeAttempt(u, a) { return a.uid === u.uid || !!db.admins[u.uid]; }

  async function seed() {
    const fresh = { v: 1, accounts: {}, users: {}, admins: {}, attempts: {}, session: null, seededAt: now() };
    const add = async (id, email, password, profile, admin) => {
      fresh.accounts[id] = { email, pw: await hash(password) };
      fresh.users[id] = Object.assign({ email, demo: true, createdAt: now(), updatedAt: now(),
        consent: { accepted: true, version: "demo", at: now() } }, profile);
      if (admin) fresh.admins[id] = true;
    };
    await add("demo-admin", DEMO_LOGINS.admin.email, DEMO_LOGINS.admin.password,
      { name: "Demo Administrator", organization: "ISSIP (demo)", country: "US",
        persona: "academia", career_stage: "late", region: "western" }, true);

    // Example candidates — clearly fake, for trying out the admin console.
    const people = [
      ["candidate1@example.com", "Example Candidate 1", "Example Services Ltd", "BD", "industry", "mid", "south-asia", 3],
      ["candidate2@example.com", "Example Candidate 2", "Example Consulting", "IN", "industry", "mid", "south-asia", 2],
      ["candidate3@example.com", "Example Candidate 3", "Example Health Group", "LK", "industry", "mid", "south-asia", 1],
      ["candidate4@example.com", "Example Candidate 4", "Example Retail Co.", "NP", "industry", "mid", "south-asia", 0.5],
      ["candidate5@example.com", "Example Candidate 5", "Example University", "JP", "academia", "early", "east-asia", 0],
      ["candidate6@example.com", "Example Candidate 6", "Example Ministry", "KE", "government", "late", "africa", 0],
    ];
    let branch = null;
    try { branch = await loadBranch("industry_mid_south-asia"); } catch (e) { /* seed without attempts */ }
    let n = 0;
    for (const p of people) {
      n++;
      const id = "demo-cand-" + n;
      await add(id, p[0], n === 1 ? DEMO_LOGINS.candidate.password : "demo-" + Math.random().toString(36).slice(2),
        { name: p[1], organization: p[2], country: p[3], persona: p[4], career_stage: p[5], region: p[6] });
      if (!branch || !p[7]) continue;
      const attempts = Math.floor(p[7]);
      const addAttempt = (k, submitted) => {
        const order = branch.questions.map((q) => q.id).sort(() => Math.random() - 0.5); // seed data only
        const answers = {}, flags = {};
        const skill = 0.45 + Math.random() * 0.45;
        branch.questions.forEach((q) => {
          if (!submitted && Math.random() < 0.6) return;
          const wrong = ["A", "B", "C", "D"].filter((L) => L !== q.answer);
          answers[q.id] = Math.random() < skill ? q.answer : wrong[Math.floor(Math.random() * 3)];
          if (Math.random() < 0.1) flags[q.id] = true;
        });
        const day = new Date(Date.now() - (10 - n - k) * 86400000).toISOString();
        const a = { uid: id, branch_id: branch.branch_id, branch_version: branch.version,
          persona: p[4], career_stage: p[5], region: p[6], status: submitted ? "submitted" : "in_progress",
          order, answers, flags, current: submitted ? 0 : Object.keys(answers).length,
          startedAt: day, updatedAt: day, submittedAt: submitted ? day : null, demo: true };
        if (submitted) Object.assign(a, scoreOf(branch, answers));
        fresh.attempts["demo-att-" + n + "-" + k] = a;
      };
      for (let k = 0; k < attempts; k++) addAttempt(k, true);
      if (p[7] % 1) addAttempt(9, false);
    }
    return fresh;
  }

  function scoreOf(branch, answers) {
    const byDimension = {}; let score = 0;
    branch.questions.forEach((q) => {
      const d = q.dimension || "general"; byDimension[d] = byDimension[d] || { correct: 0, total: 0 };
      byDimension[d].total++;
      if (answers[q.id] === q.answer) { score++; byDimension[d].correct++; }
    });
    return { score, total: branch.questions.length, byDimension };
  }

  return {
    mode: "demo",
    demoLogins: DEMO_LOGINS,

    onAuthChange(cb) { listeners.push(cb); setTimeout(() => cb(current()), 0); },

    async signUp(email, password, profile) {
      email = String(email).trim().toLowerCase();
      if (Object.values(db.accounts).some((a) => a.email === email)) throw err("auth/email-already-in-use");
      const id = uid();
      db.accounts[id] = { email, pw: await hash(password) };
      db.users[id] = Object.assign({}, profile, { email, createdAt: now(), updatedAt: now() });
      db.session = id; save(db); emit();
      return { uid: id, email };
    },
    async signIn(email, password) {
      email = String(email).trim().toLowerCase();
      const pw = await hash(password);
      const id = Object.keys(db.accounts).find((k) => db.accounts[k].email === email && db.accounts[k].pw === pw);
      if (!id) throw err("auth/invalid-credential");
      db.session = id; save(db); emit();
      return { uid: id, email };
    },
    async signOut() { db.session = null; save(db); emit(); },
    async resetPassword() { throw err("demo/unsupported", "Password reset emails are not sent in demo mode."); },

    async getProfile(id) { need(); return clone(db.users[id]) || null; },
    async saveProfile(id, profile) {
      const u = need(); if (u.uid !== id) throw err("permission-denied");
      const prev = db.users[id] || { createdAt: now() };
      db.users[id] = Object.assign({}, prev, profile, { email: u.email, createdAt: prev.createdAt, updatedAt: now() });
      save(db);
    },
    async isAdmin(id) { return !!db.admins[id]; },

    async createAttempt(data) {
      const u = need();
      const id = "att_" + Math.random().toString(36).slice(2, 10);
      db.attempts[id] = Object.assign(clone(data), { uid: u.uid, startedAt: now(), updatedAt: now(), submittedAt: null });
      save(db); return id;
    },
    async updateAttempt(id, patch) {
      const u = need(); const a = db.attempts[id];
      if (!a || a.uid !== u.uid || a.status !== "in_progress") throw err("permission-denied");
      Object.assign(a, clone(patch), { updatedAt: now() });
      if (patch.status === "submitted") a.submittedAt = now();
      save(db);
    },
    async getAttempt(id) {
      const u = need(); const a = db.attempts[id];
      if (!a) return null; if (!canSeeAttempt(u, a)) throw err("permission-denied");
      return Object.assign({ id }, clone(a));
    },
    async listAttempts(id) {
      const u = need(); if (u.uid !== id && !db.admins[u.uid]) throw err("permission-denied");
      return Object.keys(db.attempts).filter((k) => db.attempts[k].uid === id).map((k) => Object.assign({ id: k }, clone(db.attempts[k])));
    },
    async adminListUsers() {
      const u = need(); if (!db.admins[u.uid]) throw err("permission-denied");
      return Object.keys(db.users).map((k) => Object.assign({ uid: k }, clone(db.users[k])));
    },
    async adminListAttempts() {
      const u = need(); if (!db.admins[u.uid]) throw err("permission-denied");
      return Object.keys(db.attempts).map((k) => Object.assign({ id: k }, clone(db.attempts[k])));
    },

    /* demo-only helper */
    async resetDemoData() {
      try { localStorage.removeItem(KEY); } catch (e) { /* ignore */ }
      db = await seed(); save(db); emit();
    },
  };
}
