# R-22 privacy audit: ISSIP Survey Site (static code read, no execution)

Audit date: 2026-10-06. Method: static read of the seven files, line-numbered. The rules were NOT run in the Firebase emulator; the app was NOT executed. Copies of the files were hash-compared (SHA-256, first 12 hex) against the OneDrive originals and are byte-identical, so every line number below refers to the originals.

Source folder: `C:\Users\gui01\The Pennsylvania State University\ISSIP Capstone - Documents\General\PDR\Survey Site\`

Abbreviations: APP = `js/app.js`, DEMO = `js/backend-demo.js`, FB = `js/backend-firebase.js`, CFG = `js/config.js`, RULES = `firebase/firestore.rules`, README = `README.md`, IDX = `index.html`. Format: `FILE:line "verbatim quote"`.

Requirement under test (R-22): "The site shall store personal data only with recorded consent and only in the listed account fields. Each record shall be visible only to that candidate and administrators, and shall be deletable on request."

Current state of the folder: `CFG:20 mode: "demo"` and the Firebase settings are empty (`CFG:23 apiKey: "",` ... `CFG:28 appId: "",`). No Firebase project is configured in this folder, so whether the rules file is deployed anywhere is not determinable from code.

---

## 1. FIELD INVENTORY

### 1A. Fields the forms collect

Sign-up form, `signUpForm()` APP:564-599 (form has `novalidate: true`, APP:565, so validation is the JS in `readProfileForm`, APP:486-504):

| # | Field | Where | Evidence | Required |
|---|---|---|---|---|
| 1 | Full name (free text, max 120) | APP:568 | `field("pf-name", "Full name", h("input", { name: "name", type: "text", autocomplete: "name", maxlength: "120", required: true }))`; JS check APP:495 `errors.push(["pf-name", "Enter your full name."])` | yes |
| 2 | Email | APP:569 | `h("input", { name: "email", type: "email", autocomplete: "email", required: true })`; regex check APP:492 | yes |
| 3 | Password | APP:570 | `h("input", { name: "password", type: "password", autocomplete: "new-password", required: true })`; min length `CFG:34 minPasswordLength: 8`, APP:493 | yes |
| 4 | Organization (free text, max 160) | APP:572 | `h("input", { name: "organization", type: "text", autocomplete: "organization", maxlength: "160", required: true })`; APP:496 `"Enter your organization."` | yes |
| 5 | Country (ISO code select) | APP:573, 457-462 | `h("select", { name: "country", required: true, autocomplete: "country" }`; APP:497 `"Select your country."` | yes |
| 6 | persona (Industry / Academia / Government) | APP:576 via `routingFieldsets` APP:463-478; options CFG:62-84 | CFG:65 `prompt: "Which best describes where you work?"` | yes (APP:500) |
| 7 | career_stage (early / mid / late) | CFG:85-94 | CFG:87 `prompt: "Where are you in your career?"` | yes |
| 8 | region (6 values) | CFG:95-108 | CFG:97 `prompt: "Which region do you mainly work in?"` | yes |
| 9 | Consent checkbox | APP:479-484, 577 | APP:482 `h("input", { type: "checkbox", id: "consent", name: "consent" })` (no `required`, not pre-checked) | gated by JS, APP:502 |

Total: 9 form inputs = 8 data fields (name, email, password, organization, country, persona, career_stage, region) + 1 consent checkbox.

Profile form, `viewProfile()` APP:634-669 (shown when an Auth user has no profile document, APP:196 `if (!profile) { state.phase = "profile"; render(); return; }`, and for later edits): name APP:643, email read-only APP:644 (`readonly: true`), organization APP:645, country APP:646, three routing questions APP:648, consent only when new `APP:649 if (isNew) form.appendChild(consentField());`. No new fields beyond the sign-up set.

Sign-in form APP:601-630: email APP:604, password APP:605. Password reset: email only, APP:610-615.

Other inputs: no free-text input exists in the quiz (answers are radios, APP:748; flags are a button, APP:762). The only other text input is the admin search box (APP:1081-1082), which is not stored. A search of APP for `textarea|contenteditable|comment|feedback` found nothing.

### 1B. Fields written to Firestore (Firebase backend)

**users/{uid}**. Sign-up write, FB:48-57:
```
FB:51  await fs.setDoc(fs.doc(db, "users", u.uid), Object.assign({}, profile, {
FB:52    email: u.email,
FB:53    consent: Object.assign({}, profile.consent, { at: ts() }),
FB:54    createdAt: ts(), updatedAt: ts(),
```
`profile` is built in APP:489 `{ name, organization, country }` + routing answers APP:498-501 + consent APP:586 `{ accepted: true, version: CFG.signup.consentVersion }`. Email and password are removed from it first: APP:585 `const { email, password } = data; delete data.email; delete data.password;`. The password is therefore NOT written to Firestore.

Stored keys (10): `name, email, organization, country, persona, career_stage, region, consent{accepted, version, at}, createdAt, updatedAt`. This equals the doc comment FB:7-8 and the rule's `hasOnly` list RULES:17-18. Same shape from `saveProfile` FB:69-81.
**Unlisted fields in users: none.**

**attempts/{id}**. Create, APP:285-289 plus FB:88-90:
```
APP:286  branch_id: branch.branch_id, branch_version: branch.version || "",
APP:287  persona: p.persona, career_stage: p.career_stage, region: p.region,
APP:288  status: "in_progress", order: order.map((q) => q.id), answers: {}, flags: {}, current: 0,
FB:89    uid: auth.currentUser.uid, startedAt: ts(), updatedAt: ts(), submittedAt: null,
```
Later updates add: `answers, flags, current` (APP:246), `status` (APP:283, 306, 341), and on submit `score, total, byDimension` (APP:341 + `scoreAnswers` APP:183), plus `updatedAt`/`submittedAt` (FB:94-95). Full set (17) per FB:9-11: `uid, branch_id, branch_version, persona, career_stage, region, status, order[], answers{}, flags{}, current, score, total, byDimension{}, startedAt, updatedAt, submittedAt`.

**Unlisted fields in attempts (9, strict reading against the listed set):**
| Field | Why it is not in the listed set | Evidence |
|---|---|---|
| `uid` | identifier linking every attempt to the account (and so to name/email) | FB:89 |
| `branch_id`, `branch_version` | which question file/version was served (derived from persona/career_stage/region) | APP:286 |
| `status` | in_progress / submitted / abandoned | APP:288 |
| `order` | the per-attempt shuffled question order | APP:288 |
| `flags` | which questions the candidate flagged for review (behavioural) | APP:288, 762-763 |
| `current` | cursor position within the set | APP:288 |
| `startedAt`, `submittedAt` | per-attempt timestamps beyond "created/updated" | FB:89, 95 |

Considered covered by the listed set: `persona, career_stage, region` (copy of profile answers), `answers, score, total, byDimension` (practice results), `updatedAt`. README discloses the wider attempt set (README:62 `"branch, question order, answers, flags, status, score, score by dimension, timestamps"`), but the consent text does not (see section 6).

**admins/{uid}**. No code writes it: the only access is a read, FB:83 `getDoc(fs.doc(db, "admins", uid))`; the rule is `RULES:31 allow write: if false;`. Documents are created by hand in the console (RULES:5-6 `"Create that document by hand in the Firebase console; nobody can create it from the site."`; README:51 `"Add any field, e.g. \`role: "admin"\`."`). The content of real admin docs is not determinable from code.

**No IP address, user agent, geolocation, device ID, referrer or free-text field (other than name and organization) is written by any code in the seven files.** Searches of all seven files for `userAgent|navigator\.|ip_?address|geolocation|sendBeacon|XMLHttpRequest|cookie|sessionStorage` returned no code hits. The only `fetch` is for branch JSON, APP:162 `res = await fetch(url, { cache: "no-cache" })`. What Google/Firebase itself records server-side (Auth sign-in metadata, request logs, IPs) is not determinable from code.

### 1C. Fields written to localStorage (demo backend)

Single key `DEMO:16 const KEY = "issip-demo-db-v1";`, written at DEMO:43 `localStorage.setItem(KEY, JSON.stringify(db))`. Whole-DB shape, DEMO:59:
`{ v: 1, accounts: {}, users: {}, admins: {}, attempts: {}, session: null, seededAt: now() }`

| Bucket | Content | Evidence |
|---|---|---|
| `accounts[id]` | `{ email, pw }` (pw = password hash or plaintext fallback, see below) | DEMO:133 `db.accounts[id] = { email, pw: await hash(password) };` |
| `users[id]` (real sign-up) | profile (name, organization, country, persona, career_stage, region, consent{accepted, version}) + `email, createdAt, updatedAt`. **No `consent.at`.** | DEMO:134 `db.users[id] = Object.assign({}, profile, { email, createdAt: now(), updatedAt: now() });` |
| `users[id]` (seed) | adds `demo: true` and `consent: { accepted: true, version: "demo", at: now() }` | DEMO:62-63 |
| `attempts[id]` | same fields as Firestore (data + `uid, startedAt, updatedAt, submittedAt`); seed attempts add `demo: true` | DEMO:161, 103 |
| `admins[id]` | `true` for seeded admin only | DEMO:64 `if (admin) fresh.admins[id] = true;` |
| `session` | uid of the signed-in account | DEMO:135 `db.session = id` |
| `seededAt` | seed time | DEMO:59 |

Extra stored fields not in the listed set (demo only): `accounts.pw`, `session`, `seededAt`, `demo` flag.

### 1D. Password handling

**Firebase backend.** The password goes only to the Firebase Auth SDK, FB:49 `authMod.createUserWithEmailAndPassword(auth, String(email).trim(), password)`, and sign-in FB:59. It is removed from the profile before any Firestore write (APP:585) and the users rule rejects unknown keys (RULES:17-18). Hashing/storage is done by Firebase Authentication and is not visible in code. Client-side minimum 8 characters (`CFG:34`, APP:493); any server-side minimum is a Firebase platform setting, not determinable from code. Email and password hash therefore live in Firebase Auth, a store separate from Firestore and not covered by `firestore.rules`.

**Demo backend.** Password stored in localStorage as SHA-256 of a fixed prefix + password, no per-user salt:
```
DEMO:25  const buf = await crypto.subtle.digest("SHA-256", new TextEncoder().encode("issip-demo:" + pw));
DEMO:27  } catch (e) { return "plain:" + pw; }
```
If `crypto.subtle` is unavailable or throws, the password is stored in plaintext (`"plain:" + pw`). Demo admin and candidate passwords are hard-coded in source, DEMO:31-32 `admin: { email: "admin@demo.test", password: "demo-admin" }` and shown on the sign-in page, APP:553-557. No server-side minimum length in demo (client-only, APP:493).

---

## 2. CONSENT GATE

### Client side (blocks sign-up)
1. Form submit handler APP:580-597: `const { data, errors } = readProfileForm(form, { account: true, consent: true });` (APP:582)
2. The check, APP:502: `if (opts.consent && !form.elements.consent.checked) errors.push(["consent", "Please agree to the data notice to create your account."]);`
3. Block, APP:583-584: `showFormErrors(form, errors);` then `if (errors.length) return;`, so `backend.signUp` (APP:590) is never reached when the box is unchecked.
4. After it passes, APP:586 `data.consent = { accepted: true, version: CFG.signup.consentVersion };`. The `accepted: true` value is hard-coded, not read from the checkbox; correctness depends on APP:502.
5. The checkbox has no `required` attribute (APP:482) and the form is `novalidate` (APP:565), so the JS check is the only client gate.

Same check for the "Complete your profile" path, APP:649 `if (isNew) form.appendChild(consentField());`, APP:656 `readProfileForm(form, { consent: isNew })`, APP:658 consent object, APP:661 `backend.saveProfile`. `saveProfile` is only called from APP:661 and `signUp` only from APP:590; no other client path creates a profile.

### Server-side
- **Firestore rules enforce it on the users doc**, RULES:36-39:
  ```
  allow create: if signedIn() && request.auth.uid == uid
    && validProfile(request.resource.data)
    && request.resource.data.consent.accepted == true
    && request.resource.data.createdAt == request.time;
  ```
  If `consent` is absent the expression errors and the rule denies (standard Firestore semantics; not emulator-tested here).
- **Not covered server-side (gaps):**
  - Auth account creation. `FB:49` creates the Firebase Auth account BEFORE the users doc is written (`FB:51`). No code in the folder gates Auth sign-up on consent (README:8 `"so there is still no server code to run"`; no blocking function exists). If the Firestore write is rejected, the Auth account (email + password hash) remains; the repo has no rollback (no `deleteUser` anywhere) and the form shows an error, APP:593-595.
  - Attempts. RULES:49-50 `allow create: if signedIn() && request.resource.data.uid == request.auth.uid` does not require a users doc or consent to exist, so a signed-in account with no consent record can create attempts (persona/career_stage/region/answers) through the API.
  - Consent content. RULES:38 checks only `accepted == true`. `consent.version` and `consent.at` are not validated, and extra keys inside the `consent` map are not blocked (RULES:17-18 checks top-level keys only). `at` is set by the client SDK as a server timestamp (FB:53) but the rule never requires `at == request.time`.
- **Demo backend: no server-side consent check at all**: DEMO:129-136 `signUp` accepts any profile. The only gate is the client JS above.
- No re-consent: `CFG:40 consentVersion: "draft-2026-09",   // bump when the wording changes; stored with each account`, but the version is read only for storing (APP:586, 658) and display (APP:1099, 1149); no code compares the stored version with the current one or re-prompts. No consent withdrawal path exists (RULES:43 makes consent immutable; there is no UI to revoke).

---

## 3. RULES PROPERTIES (firebase/firestore.rules, static read)

| | Property | Verdict | Rule lines and quote |
|---|---|---|---|
| (a) | users doc cannot be created without `consent.accepted == true` | **PRESENT** | RULES:38 `&& request.resource.data.consent.accepted == true`. Caveats: `version`/`at` not validated; Auth creation and attempts creation are not consent-gated (section 2). |
| (b) | candidate A cannot read candidate B's users doc or attempts | **PRESENT** | users: RULES:35 `allow read: if signedIn() && (request.auth.uid == uid \|\| isAdmin());` attempts: RULES:48 `allow read: if isAdmin() \|\| (signedIn() && resource.data.uid == request.auth.uid);` The client query matches, FB:103 `fs.where("uid", "==", uid)`. No catch-all `match`, so other paths are default-deny (RULES:9-10, only `/admins`, `/users`, `/attempts` matched). |
| (c) | a non-admin cannot read admin data or other users | **PRESENT** | admins: RULES:30 `allow read: if signedIn() && request.auth.uid == uid;` (a non-admin can read only their own, nonexistent, admin doc); other users: RULES:35 as above. `isAdmin()` = `RULES:14 signedIn() && exists(/databases/$(database)/documents/admins/$(request.auth.uid))`. |
| (d) | consent record cannot be edited after creation | **PRESENT** | RULES:43 `&& request.resource.data.consent == resource.data.consent;` (also RULES:42 `createdAt` unchanged). A candidate cannot delete and recreate: RULES:44 `allow delete: if isAdmin();` and create requires `request.auth.uid == uid` (RULES:36). Client matches: FB:75 `delete data.consent; // consent is recorded once, at account creation`. |
| (e) | a submitted attempt is locked | **PRESENT** | RULES:58 `&& resource.data.status == 'in_progress'` (also locks `abandoned`). Create is forced to in_progress, RULES:51. Update limited to listed keys, RULES:59-60 `affectedKeys().hasOnly(['answers', 'flags', 'current', 'status', 'score', 'total', 'byDimension', 'updatedAt', 'submittedAt'])`. Note: score/total/byDimension are client-supplied and unvalidated; README:65 says admins re-score. Admins have no update right (only delete, RULES:62). |
| (f) | admins cannot be self-created | **PRESENT** | RULES:31 `allow write: if false;` (comment RULES:5-6). Whether `isAdmin()` can be spoofed depends only on who can write `admins/*` via console/Admin SDK, not determinable from code. |

Result for the six requested properties: 6 PRESENT, 0 ABSENT, 0 PARTIAL (static read of the rules text).

Additional properties checked (not in the requested six):

| Property | Verdict | Lines |
|---|---|---|
| (g) only the listed fields can be stored | **PARTIAL** | users: exact whitelist, RULES:17-18 `d.keys().hasOnly(['name', 'email', 'organization', 'country', 'persona', 'career_stage', 'region', 'consent', 'createdAt', 'updatedAt'])` with types/lengths RULES:19-26. attempts: top-level whitelist RULES:52-54 (includes the 9 unlisted fields of section 1B). Values inside maps/lists are unconstrained: `answers`, `flags`, `byDimension`, `consent` are not type- or shape-checked; only `order` has a size cap (RULES:55 `order.size() <= 500`). A candidate using the API directly could store arbitrary data inside those maps in their own docs. |
| (h) attempts require a recorded consent | **ABSENT** | RULES:49-50 (no `exists(users/...)` or consent check) |
| (i) consent version and time are validated | **ABSENT** | RULES:38 checks `accepted` only |
| (j) candidate can delete their own data | **ABSENT** | RULES:44 and RULES:62 `allow delete: if isAdmin();` |
| (k) all-admin visibility is limited | n/a | any account with an `admins/{uid}` doc can read every user and attempt (RULES:35, 48); number and identity of admins not determinable from code |

Counts for the requested six plus extras: PRESENT 6, PARTIAL 1 (g), ABSENT 3 (h, i, j).

---

## 4. DELETION

| Path | Exists? | Evidence |
|---|---|---|
| Candidate self-service delete (UI) | **No** | No "delete account/data" control anywhere in APP. The only confirmation dialog is for starting a new set, APP:689 `confirmThen("Start a new practice set?"`. JS `delete` hits are object-key operations only (APP:142, 585, 763). |
| Backend interface methods | **No** | Interface listing DEMO:5-14 has no delete; FB:43-114 returns no delete function; no `deleteDoc`, `deleteUser` or `remove` calls exist in the seven files. |
| Admin delete (UI) | **No** | Admin console has Analytics, Candidates, Export CSV only (APP:955); candidate detail APP:1089-1114 has no delete control. |
| Firestore rule permitting delete | **Admin only** | RULES:44 `allow delete: if isAdmin();`, RULES:62 `allow delete: if isAdmin();`. Candidates cannot delete their own docs. No client code calls it, so it is reachable only via console/API. |
| Manual / console procedure | **Documented** | README:75 `"To delete a candidate on request, delete their \`users\` document and attempts in Firestore, and their account in Authentication → Users."` Three separate manual deletions; no cascade (no server code, README:8). |
| Request intake (how a candidate asks) | **Not determinable from code** | The consent text (CFG:36-39) names no contact or request channel; `CFG:41 privacyUrl: "",` is empty so no notice link is shown (APP:483). |
| Copies already exported | **No mechanism** | CSV exports (section 7) are saved to the admin's computer; nothing deletes them (README:76 `"CSV exports contain personal data. Store and share them accordingly."`). |
| Demo mode | **Whole-DB wipe only** | `APP:561` "Reset demo data" button (shown on the sign-in page to anyone) calls DEMO:190-193 `localStorage.removeItem(KEY)` then re-seeds. No per-account delete. |

---

## 5. DEMO-MODE DIFFERENCES (beta will run in demo mode)

Demo mode is the default in this folder (`CFG:20`). The one-file "open me" build is also demo (`ISSIP Study Guide (open me).html:437 mode: "demo"`; it is a bundle of the same code; not diffed line by line). Data stays in the browser, DEMO:1-3 `"keeps accounts and results in THIS browser (localStorage)... Not secure and not shared between devices: use only for previews and testing."` and no code sends it anywhere; the only `fetch` is branch JSON (APP:162). The demo banner says so, APP:398-399 `"Accounts and results are stored only in this browser. Switch to Firebase before real candidates use the site."`

| Property | Firestore rules | Demo backend | Verdict for demo |
|---|---|---|---|
| (a) consent required to create user | RULES:38 | none; DEMO:129-136 `signUp` accepts any profile; client JS check only (APP:502) | **ABSENT** server-side |
| consent time recorded | `at: ts()` FB:53 | not set for real sign-ups: DEMO:134 builds the user from `profile` only (APP:586 has `accepted, version`). Seeds do set `at` (DEMO:63). Admin view shows "—" for the date (APP:1099 `fmtDate(u.consent.at)`), CSV `consent_at` is empty (APP:1149) | version only, **no time** |
| (b) A cannot read B's users doc | RULES:35 | `DEMO:149 async getProfile(id) { need(); return clone(db.users[id]) \|\| null; }`: `need()` only checks "signed in"; any signed-in user can read any profile by uid | **ABSENT** for users doc |
| (b) attempts read | RULES:48 | owner or admin: DEMO:56 `canSeeAttempt`, DEMO:173, DEMO:177 | PRESENT |
| (c) admin lists admin-only | RULES:35, 48 | DEMO:181, 185 `if (!db.admins[u.uid]) throw err("permission-denied")` | PRESENT in code; but `DEMO:156 async isAdmin(id) { return !!db.admins[id]; }` has no auth check, and `admins` is plain JSON in localStorage, editable in dev tools |
| (d) consent immutable | RULES:43 | DEMO:150-155 `db.users[id] = Object.assign({}, prev, profile, { email: u.email, createdAt: prev.createdAt, updatedAt: now() });` a `profile.consent` would overwrite the stored one; the UI only sends consent when `isNew` (APP:658) | **ABSENT** in backend (UI-only) |
| (e) submitted attempt locked | RULES:58 | DEMO:166 `if (!a \|\| a.uid !== u.uid \|\| a.status !== "in_progress") throw err("permission-denied");` | PRESENT |
| (f) admins not self-created | RULES:31 | no code path creates admins except seed (DEMO:64), but localStorage is writable by anyone with the browser | not enforceable in demo |
| field whitelist / types / lengths | RULES:17-26, 52-55 | none; `signUp`, `createAttempt` (DEMO:161), `updateAttempt` (DEMO:167 `Object.assign(a, clone(patch), ...)`) accept any keys; `status` unchecked at create (rule requires `in_progress`, RULES:51); `uid` and `branch_id` could be patched | **ABSENT** |
| email == auth email | RULES:20 | DEMO:134, 153 set email from the session | equivalent |
| password hashing | Firebase Auth | SHA-256 with fixed prefix, plaintext fallback (DEMO:25-27) | weaker |
| delete | admin-only (RULES:44, 62) | none (only whole-DB reset, DEMO:190-193) | n/a |
| password reset | Firebase email | `DEMO:147 throw err("demo/unsupported"` | not available |
| login protection | Firebase Auth throttling (platform) | none; `friendlyError` lists `auth/too-many-requests` (APP:105) but demo never raises it | none |

Other demo-specific facts:
- Hard-coded admin login is displayed on the sign-in page (APP:553-557) with one-click fill (APP:559); anyone using that browser can open the admin console and see every record in that browser's database, including real beta testers' data and the CSV exports.
- `APP:1222 window.__issip = { shuffle, branchIdFrom, validateBranch, scoreAnswers, csv, state, get backend() { return backend; } };` exposes `state` and the backend on `window` (comment says "for automated tests only"). In demo mode this gives console access to every backend method including the unguarded `getProfile` (DEMO:149).
- In demo mode the project team receives no data from testers (nothing is transmitted); anything the team sees would arrive as a CSV export or screenshot supplied by the tester. Whether the beta plan relies on that is not determinable from code.

---

## 6. DISCREPANCIES vs the PDR commitment

PDR statement (2026-10-02): "The survey only asks for sector, career stage and region, and nothing that identifies a person" and the request to approve "a requirement that the survey collects no personal information".

1. **The sign-up form requires name, email, password, organization and country in addition to the three routing answers.** APP:568-573 (all `required`), checks APP:492-497. README:5 states it: `"The sign-up form asks for name, email, password, organization, country, the three routing questions and data consent."`
2. **Name and email directly identify a person, and are stored with the survey answers.** users doc keys RULES:17-18; the attempt copies persona/career_stage/region and carries `uid` (APP:287, FB:89), which links the survey answers to name/email. Admin screens and CSVs show them together (APP:1068-1076, 1096-1099, 1152-1156).
3. **The PDR "no personal information" requirement and R-22 conflict as quoted.** R-22 itself presupposes stored personal data ("store personal data only with recorded consent"). The site as built matches R-22's field list, not the PDR statement.
4. **"Sector" maps to `persona`** (Industry / Academia / Government, CFG:67-83), asked as "Which best describes where you work?" (CFG:65). Career stage and region are as stated (CFG:85-108).
5. **Consent is recorded as version + time only in Firebase mode** (FB:53, 73); in demo mode a real sign-up records `accepted` + `version` but no time (DEMO:134 vs APP:586).
6. **Consent text and version are drafts.** CFG:35 `// TODO: team to confirm wording with ISSIP / advisor before collecting real data.`; CFG:40 `consentVersion: "draft-2026-09"`; CFG:41 `privacyUrl: ""`.
7. **Consent text does not name everything stored.** CFG:36-39: `"...store my name, email, organization, country, profile answers and practice results to run this study guide and to improve it. My data will not be sold or shared outside the project."` It does not mention per-attempt timestamps, question order or flags (README:62 does), the Firebase/Google storage provider (FB:1-4), that all administrators can see the data, CSV exports, a retention period, or how to request deletion.
8. **"Deletable on request"** has no site mechanism for the candidate and no admin UI; it is a three-step manual console procedure (README:75), and candidates cannot delete their own docs under the rules (RULES:44, 62).
9. **"Visible only to that candidate and administrators"** is enforced by the Firestore rules (section 3 b, c) if those rules are the ones deployed (not determinable from code). It is not enforced in demo mode (section 5). The footer asserts it either way: `CFG:51-52 privacyNote: "Your account details and results are visible only to you and the ISSIP study-guide administrators.", // TODO: team to confirm`.
10. **"Only with recorded consent"** is enforced on the Firestore users doc and in the client form, but not on the Firebase Auth account (email + password hash can exist without consent, FB:49 before FB:51) nor on attempts creation (RULES:49-50), and not at all in demo mode.
11. **"Only in the listed account fields"**: users doc matches exactly (RULES:17-18). Attempt docs hold 9 fields beyond the list (section 1B), and map contents are unconstrained (section 3 g).

---

## 7. OTHER PRIVACY-RELEVANT ITEMS

- **CSV export of personal data**, `exportsDef()` APP:1139-1174, `adminExport()` APP:1181-1194:
  - candidates CSV, APP:1146-1147: `["uid", "name", "email", "organization", "country_code", "country", "persona", "career_stage", "region", "branch_id", "consent_version", "consent_at", "created_at", ...]`
  - attempts CSV, APP:1152: `["attempt_id", "uid", "name", "email", "branch_id", ...]`
  - responses CSV, APP:1162: `["attempt_id", "uid", "email", "branch_id", "status", "position", "question_id", ...]` (one row per question per attempt)
  - No de-identified/pseudonymised export option; no export log. Warning shown: APP:1184 `"They contain personal data: store and share them only as your data agreement allows."`; README:76. `saveFile` uses `window.claude.use("downloads")` when present (APP:1128-1131), otherwise a normal browser download (APP:1133-1136); what the `window.claude` host does with the file is not determinable from code. Formula-injection guard APP:1121.
- **Consent-text placeholders / TODOs:** CFG:35, CFG:40, CFG:41 (above); also TODO-marked intro and subtitle (CFG:46, 50) and footer (CFG:52). README:73 `"Confirm the consent text (\`signup.consentText\`) with ISSIP and your advisor."`; README:74 `"Check whether storing candidate data needs sign-off, e.g. from Penn State's IRB if results feed research."` Neither is resolved in code.
- **Analytics / tracking:** none in code. IDX:49-51 loads only local scripts; `css/styles.css` has no external URLs; FB:19-21 imports only `firebase-app.js`, `firebase-auth.js`, `firebase-firestore.js`; no `measurementId` in CFG:22-29; README:41 `"Google Analytics is not needed."` Hosting-level logs (if Firebase Hosting or another host is used) are not determinable from code.
- **Third-party request before consent (Firebase mode only):** FB:17 `const base = "https://www.gstatic.com/firebasejs/" + cfg.firebaseSdkVersion + "/";` and FB:19-21 dynamic imports run at boot (APP:1207-1208), before any sign-up or consent. Demo mode makes no such request.
- **Retention:** no retention period or purge logic anywhere (search for `retention` found nothing).
- **Account-existence disclosure:** sign-up shows APP:97 `"An account with this email already exists. Sign in instead."` (APP:595). Whether Firebase's own enumeration protection applies is not determinable from code.
- **Orphan Auth accounts:** see section 2 (no rollback after a rejected users write).
- **Admin access scope:** every admin loads all users and attempts at once (APP:924 `Promise.all([backend.adminListUsers(), backend.adminListAttempts()])`); no per-admin audit trail in code.
- **`window.__issip`** exposes app state and the backend object to the browser console (APP:1222). In Firebase mode this grants no extra rights (rules still apply); in demo mode see section 5.
- **Public-facing config values:** the Firebase `apiKey` etc. are intended to be public (CFG:17-18, README:46); access control rests entirely on RULES, which makes the deployed-rules question (not determinable from code) the single point of failure for Firebase mode.

---

## NOT DETERMINABLE FROM CODE
1. Whether `firebase/firestore.rules` is deployed to any Firebase project (config is empty, CFG:23-28; mode is demo, CFG:20).
2. Who holds Firebase console / Admin SDK access, and how many `admins/{uid}` docs exist or what they contain.
3. What Firebase Auth/Firestore/Google record server-side (sign-in metadata, request logs, IP addresses, backups, region), and any server-side minimum password length.
4. Behaviour of the rules at runtime (not run in the emulator); the "missing `consent` field denies" result relies on standard Firestore semantics.
5. What `window.claude.use("downloads")` does with exported CSVs outside this code.
6. The data-handling plan (IRB status, retention, deletion request channel) beyond the README prompts at README:73-76.
7. Whether Firebase Hosting or another host adds access logs.
