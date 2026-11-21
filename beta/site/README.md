# ISSIP Certification Study Guide: candidate site

A static website with candidate accounts and an admin console.

- **Candidates:** a candidate creates an account. The sign-up form asks for name, email, password, organization, country, the three routing questions and data consent. The routing answers pick one of 54 pre-generated question branches. The candidate then works through that branch in a new random order, with progress saved to their account. They can stop, sign out, resume later, review past results and take new attempts.
- **Administrators:** admins see every candidate and attempt, analytics by persona, career stage, region, dimension and branch, the most-missed questions, and CSV exports.

The site makes **no AI or model calls**. Questions are static JSON files. Accounts and results are stored by Firebase (Authentication + Cloud Firestore), so there is still no server code to run.

## Folder structure

```
issip-study-site/
├── index.html                 Page shell
├── css/styles.css             Styling (light + dark, responsive)
├── js/config.js               ← EDIT: survey wording, consent text, backend + Firebase settings
├── js/app.js                  App logic (sign-up → dashboard → questions → results; admin console)
├── js/backend-firebase.js     Firebase Auth + Firestore adapter
├── js/backend-demo.js         Demo adapter: stores everything in this browser only
├── js/countries.js            Country list for the sign-up form
├── data/branches/             ← PUT THE 54 BRANCH FILES HERE
│   └── (the branch files are not on master: see `../README.md`)
├── firebase/firestore.rules   ← Security rules (who can read/write what)
├── firebase.json              For the Firebase CLI (rules + optional Firebase Hosting)
└── tools/validate-branches.mjs  Checks the branch files before you publish
```

## Demo mode vs Firebase mode

`js/config.js` → `backend.mode`:

- **`"demo"`** (the default) keeps accounts and results in the current browser only. It seeds six example candidates plus two logins, which are shown on the sign-in page:
  - admin: `admin@demo.test` / `demo-admin`
  - candidate: `candidate1@example.com` / `demo-candidate`

  Use demo mode for previews and testing only. It is not secure, and nothing is shared between devices.
- **`"firebase"`** is for real candidates. Follow the setup below.

## Firebase setup (one time, about 20 minutes)

1. Go to https://console.firebase.google.com and create a project, e.g. `issip-study-guide`. Google Analytics is not needed.
2. **Authentication → Get started → Sign-in method → Email/Password → Enable.**
3. **Firestore Database → Create database → Production mode.** Pick a region close to most candidates.
4. **Firestore → Rules:** replace the contents with `firebase/firestore.rules` from this folder, then click **Publish**.
   Or, with the Firebase CLI: `npm i -g firebase-tools`, `firebase login`, `firebase use <project-id>`, `firebase deploy --only firestore:rules`.
5. **Project settings → Your apps → Web (`</>`) → Register app.** Copy the `firebaseConfig` values into `backend.firebase` in `js/config.js`, and set `backend.mode` to `"firebase"`. These values are public identifiers, not secrets. The security rules protect the data.
6. **Authentication → Settings → Authorized domains:** add the domain you host the site on, e.g. `yourname.github.io`.
7. **Make yourself an admin:**
   1. Create an account on the live site.
   2. In **Authentication → Users**, copy your **User UID**.
   3. In **Firestore → Start collection**, create a collection named `admins` with a document whose **Document ID** is that UID. Add any field, e.g. `role: "admin"`.
   4. Sign out and back in. An **Admin** button appears in the header.

   Repeat for each admin. Nobody can make themselves an admin from the site.
8. Optional: in **Authentication → Templates**, customize the password-reset email.

### What is stored

| Collection | Contents | Who can read |
|---|---|---|
| `users/{uid}` | name, email, organization, country, persona, career stage, region, consent (version + time), created/updated | the candidate, admins |
| `attempts/{id}` | branch, question order, answers, flags, status, score, score by dimension, timestamps | the candidate, admins |
| `admins/{uid}` | marks an administrator | that admin only (created in the console) |

Candidates can change their own profile, but not their consent record or join date. They can update an attempt only while it is in progress. Once it is submitted, it is locked. Admins re-score every attempt from the stored answers and the answer key, so an edited score can't skew the analytics.

### Cost

Firebase's free Spark plan covers Authentication and roughly 50,000 document reads and 20,000 writes per day. Progress saves after every 5 changes or every 15 seconds (both adjustable in `quiz` in the config), so a 100-question attempt uses about 25 writes. That is several hundred attempts a day at no cost. Opening the admin console reads every user and attempt once. At capstone scale this is fine; with many thousands of candidates, add paging.

### Privacy checklist before real candidates use it

- Confirm the consent text (`signup.consentText`) with ISSIP and your advisor. Set `signup.privacyUrl` if there is a full notice. Change `consentVersion` whenever the wording changes.
- Check whether storing candidate data needs sign-off, e.g. from Penn State's IRB if results feed research.
- To delete a candidate on request, delete their `users` document and attempts in Firestore, and their account in Authentication → Users.
- CSV exports contain personal data. Store and share them accordingly.

## Adding the 54 real branch files

1. Name each file `<persona>_<career_stage>_<region>.json` and put it in `data/branches/`. The allowed values are:
   - persona: `industry`, `academia`, `government`
   - career_stage: `early`, `mid`, `late`
   - region: `east-asia`, `south-asia`, `middle-east`, `africa`, `south-america`, `western`
2. Follow the schema that `tools/validate-branches.mjs` checks. Each question needs `id`, `dimension`, `stem`, `options` A–D, `answer` and `explanation`. The `branch_id` inside the file must match the file name.
3. Save the files as UTF-8. Write math as Unicode (λ, μ, ≤, ∑, √, x²). LaTeX is not rendered.
4. Raise `version` whenever you change a file. Unfinished attempts on an older version can't be resumed; the candidate is asked to start a new one. Past results on an older version show only their stored score.
5. Run `node tools/validate-branches.mjs` (Node 18+). Add `--partial` while files are still being generated.

If a candidate's profile has no file yet, they see a "not available yet" message with buttons to change their profile or go back.

## Editing wording

Everything candidates read is in `SITE_CONFIG` in `js/config.js`:

- `site`: title and intro
- `signup`: consent text and password length
- `survey`: routing questions, option labels, help text
- `dimensionLabels`: dimension names on the results and admin screens
- `quiz`: show or hide dimension tags, and how often progress is saved

Don't change an option's `value` unless you also rename the branch files **and** update the value lists in `firebase/firestore.rules`. Placeholders are marked `// TODO: team to confirm`.

## Opening it on your computer

**Just want to try it?** Build **ISSIP Study Guide (open me).html** (below) once the 54 branch files are in `data/branches/`, or take it from `prototype/` on `sponsor-content`. Double-click it. It is the whole site in one file, with the branch files built in, so it works without a server.

Double-clicking **index.html** won't work: browsers block a page opened from a folder from loading its own script and data files, so it only shows a message pointing you to the "open me" file.

After you change code, wording or branch files, rebuild the one-file version (Node 18+):

```
node tools/build-standalone.mjs
```

## Running locally (for working on the code)

Browsers block data loading on pages opened by double-clicking, so serve the folder instead:

```
cd issip-study-site
python3 -m http.server 8000
```

Then open http://localhost:8000. Firebase allows `localhost` by default.

## Hosting

This is a static site with no build step. Upload the folder to any static host: GitHub Pages, Netlify, Cloudflare Pages, or a university web server.

Firebase Hosting also works from this folder (`firebase deploy --only hosting`). `firebase.json` already excludes the rules, tools and README from what gets published.

Whichever host you use, add its domain to **Authorized domains** (step 6).

## How the app behaves

- **Question order:** a new Fisher–Yates shuffle (unbiased, using `crypto.getRandomValues`) for every attempt. A–D options are never shuffled, and there is no difficulty or adaptive logic.
- **During a set:** one question per screen, with Previous / Next / Flag for review, a progress bar and a save indicator. **Save & exit** returns to the dashboard.
- **Before submitting:** a summary shows unanswered and flagged questions, with a grid for jumping to any question. Unanswered questions count as incorrect.
- **Results:** overall score, score by dimension, and a filterable review with the correct answers and explanations. Past attempts can be reviewed from the dashboard.
- **Admin:**
  - **Analytics** can use all submitted attempts or only each candidate's latest one.
  - **Candidates** is searchable and filterable, with each candidate's attempts and full answers.
  - **Export CSV** produces `candidates`, `attempts` (with dimension scores) and `responses` (one row per question per attempt, for item analysis). Files are UTF-8 and protected against formula injection.
- **Accessibility:** native form controls, labels and fieldsets, visible focus, a skip link, error summaries linked to the fields, screen-reader announcements, WCAG AA contrast in light and dark mode, and right-to-left text support.
