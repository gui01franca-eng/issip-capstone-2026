/* ==========================================================================
   SITE CONFIG — the only file the team needs to edit for wording changes.
   --------------------------------------------------------------------------
   - Change prompts, option labels and help text freely.
   - Do NOT change an option's `value` unless you also rename the matching
     branch JSON files. Branch IDs are built from the values:
         <persona>_<career_stage>_<region>     e.g. industry_mid_south-asia
   - Everything marked "TODO: team to confirm" is a placeholder.
   ========================================================================== */

window.SITE_CONFIG = {
  /* ---- Where accounts and results are stored --------------------------------
     "demo"     : everything is kept in THIS browser only (for previews and testing).
                  Seeds example candidates and an admin login shown on the sign-in page.
     "firebase" : real accounts via Firebase Authentication + Cloud Firestore.
                  Paste your web-app config below (Firebase console → Project settings →
                  Your apps). These values are public identifiers, not secrets; access is
                  controlled by firebase/firestore.rules. See README → "Firebase setup". */
  backend: {
    mode: "demo",
    firebaseSdkVersion: "12.19.0",
    firebase: {
      apiKey: "",
      authDomain: "",
      projectId: "",
      storageBucket: "",
      messagingSenderId: "",
      appId: "",
    },
  },

  /* ---- Account sign-up ------------------------------------------------------ */
  signup: {
    minPasswordLength: 8,
    // TODO: team to confirm wording with ISSIP / advisor before collecting real data.
    consentText:
      "I agree that ISSIP and the Penn State capstone team may store my name, email, " +
      "organization, country, profile answers and practice results to run this study guide " +
      "and to improve it. My data will not be sold or shared outside the project.",
    consentVersion: "draft-2026-09",   // bump when the wording changes; stored with each account
    privacyUrl: "",                    // optional link to a full privacy notice
  },

  site: {
    title: "ISSIP Certification Study Guide",
    subtitle: "Personalized 100-question practice set", // TODO: team to confirm
    intro:
      "Create a free account to get a practice set framed for your work context. " +
      "The content and correct answers are the same for every candidate; only the framing " +
      "of the questions changes. Your progress is saved, so you can stop and resume any time.", // TODO: team to confirm
    privacyNote:
      "Your account details and results are visible only to you and the ISSIP study-guide administrators.", // TODO: team to confirm
  },

  // Folder (relative to index.html) that holds the 54 branch files.
  dataPath: "data/branches/",

  // Order of the segments in a branch ID. Must match the JSON file names.
  branchIdOrder: ["persona", "career_stage", "region"],

  // The routing survey. `key` must match the field name used in the branch JSON.
  survey: [
    {
      key: "persona",
      prompt: "Which best describes where you work?",
      help: "Choose the setting you spend most of your working time in.", // TODO: team to confirm
      options: [
        {
          value: "industry",
          label: "Industry",
          help: "Companies, consultancies, start-ups and other private-sector organizations.", // TODO: team to confirm
        },
        {
          value: "academia",
          label: "Academia",
          help: "Universities, colleges and research institutes, as faculty, researcher or student.", // TODO: team to confirm
        },
        {
          value: "government",
          label: "Government",
          help: "Public agencies, intergovernmental bodies and public-service non-profits.", // TODO: team to confirm
        },
      ],
    },
    {
      key: "career_stage",
      prompt: "Where are you in your career?",
      help: "Count years of professional experience in any field.", // TODO: team to confirm
      options: [
        { value: "early", label: "Early career", help: "About 0–5 years of professional experience." }, // TODO: team to confirm
        { value: "mid", label: "Mid career", help: "About 6–15 years; typically leading projects or small teams." }, // TODO: team to confirm
        { value: "late", label: "Late career", help: "About 16+ years; typically senior, executive or advisory roles." }, // TODO: team to confirm
      ],
    },
    {
      key: "region",
      prompt: "Which region do you mainly work in?",
      help: "Pick the region whose business and cultural context you work in most often.", // TODO: team to confirm
      options: [
        // TODO: team to confirm — where do Southeast Asia, Central Asia, Central America and the Caribbean belong?
        { value: "east-asia", label: "East Asia", help: "e.g. China, Japan, Korea, Taiwan, Mongolia." }, // TODO: team to confirm
        { value: "south-asia", label: "South Asia", help: "e.g. Bangladesh, India, Nepal, Pakistan, Sri Lanka." }, // TODO: team to confirm
        { value: "middle-east", label: "Middle East", help: "e.g. Gulf states, Levant, Iran, Türkiye." }, // TODO: team to confirm
        { value: "africa", label: "Africa", help: "All African countries, including North Africa." }, // TODO: team to confirm
        { value: "south-america", label: "South America", help: "e.g. Brazil, Argentina, Chile, Colombia, Peru." }, // TODO: team to confirm
        { value: "western", label: "Western", help: "North America, Europe, Australia and New Zealand." }, // TODO: team to confirm
      ],
    },
  ],

  // Display names for the `dimension` tags used in the question files.
  // Any tag not listed here is shown as-is (hyphens turned into spaces).
  // Beta (2026-10-06): the six ISSIP T6-Model dimensions used in the Sponsor's bank (R-01),
  // replacing the placeholder tags. AI-assisted edit (Claude), see 09 Repo/AI-USE.md.
  dimensionLabels: {
    disciplines: "Disciplines",
    systems: "Systems",
    cultures: "Cultures",
    technologies: "Technologies",
    practices: "Practices",
    mindsets: "Mindsets",
  },

  quiz: {
    showDimensionTag: true, // show the dimension label on each question screen
    saveEveryNChanges: 5,   // progress is saved after this many answer/flag changes…
    saveEverySeconds: 15,   // …or after this many seconds, whichever comes first
  },
};
