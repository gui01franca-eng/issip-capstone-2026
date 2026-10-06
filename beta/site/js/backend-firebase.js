/* Firebase backend — Firebase Authentication (email + password) and Cloud Firestore.
   Same interface as backend-demo.js. The SDK is loaded from Google's CDN (gstatic),
   pinned to SITE_CONFIG.backend.firebaseSdkVersion. No server code is involved;
   access control lives in firebase/firestore.rules.

   Firestore layout
     users/{uid}       profile: name, email, organization, country, persona, career_stage,
                       region, consent{accepted, version, at}, createdAt, updatedAt
     attempts/{id}     uid, branch_id, branch_version, persona, career_stage, region,
                       status (in_progress | submitted | abandoned), order[], answers{}, flags{},
                       current, score, total, byDimension{}, startedAt, updatedAt, submittedAt
     admins/{uid}      exists ⇒ that account is an administrator (create it in the console) */

const TIME_FIELDS = ["createdAt", "updatedAt", "startedAt", "submittedAt"];

export async function createFirebaseBackend(cfg) {
  const base = "https://www.gstatic.com/firebasejs/" + cfg.firebaseSdkVersion + "/";
  const [appMod, authMod, fs] = await Promise.all([
    import(base + "firebase-app.js"),
    import(base + "firebase-auth.js"),
    import(base + "firebase-firestore.js"),
  ]);

  const app = appMod.initializeApp(cfg.firebase);
  const auth = authMod.getAuth(app);
  const db = fs.getFirestore(app);
  const ts = () => fs.serverTimestamp();

  // Firestore Timestamps → ISO strings so the app never deals with SDK types.
  function norm(data) {
    if (!data) return data;
    const out = Object.assign({}, data);
    TIME_FIELDS.forEach((k) => {
      const v = out[k];
      if (v && typeof v.toDate === "function") out[k] = v.toDate().toISOString();
    });
    if (out.consent && out.consent.at && typeof out.consent.at.toDate === "function")
      out.consent = Object.assign({}, out.consent, { at: out.consent.at.toDate().toISOString() });
    return out;
  }
  const mapUser = (u) => (u ? { uid: u.uid, email: u.email } : null);

  return {
    mode: "firebase",

    onAuthChange(cb) { authMod.onAuthStateChanged(auth, (u) => cb(mapUser(u))); },

    async signUp(email, password, profile) {
      const cred = await authMod.createUserWithEmailAndPassword(auth, String(email).trim(), password);
      const u = cred.user;
      await fs.setDoc(fs.doc(db, "users", u.uid), Object.assign({}, profile, {
        email: u.email,
        consent: Object.assign({}, profile.consent, { at: ts() }),
        createdAt: ts(), updatedAt: ts(),
      }));
      return mapUser(u);
    },
    async signIn(email, password) {
      const cred = await authMod.signInWithEmailAndPassword(auth, String(email).trim(), password);
      return mapUser(cred.user);
    },
    async signOut() { await authMod.signOut(auth); },
    async resetPassword(email) { await authMod.sendPasswordResetEmail(auth, String(email).trim()); },

    async getProfile(uid) {
      const snap = await fs.getDoc(fs.doc(db, "users", uid));
      return snap.exists() ? norm(snap.data()) : null;
    },
    async saveProfile(uid, profile) {
      const ref = fs.doc(db, "users", uid);
      const snap = await fs.getDoc(ref);
      const data = Object.assign({}, profile, { email: auth.currentUser.email, updatedAt: ts() });
      if (profile.consent) data.consent = Object.assign({}, profile.consent, { at: ts() });
      if (snap.exists()) {
        delete data.consent; // consent is recorded once, at account creation
        await fs.updateDoc(ref, data);
      } else {
        data.createdAt = ts();
        await fs.setDoc(ref, data);
      }
    },
    async isAdmin(uid) {
      try { return (await fs.getDoc(fs.doc(db, "admins", uid))).exists(); }
      catch (e) { return false; }
    },

    async createAttempt(data) {
      const ref = await fs.addDoc(fs.collection(db, "attempts"), Object.assign({}, data, {
        uid: auth.currentUser.uid, startedAt: ts(), updatedAt: ts(), submittedAt: null,
      }));
      return ref.id;
    },
    async updateAttempt(id, patch) {
      const data = Object.assign({}, patch, { updatedAt: ts() });
      if (patch.status === "submitted") data.submittedAt = ts();
      await fs.updateDoc(fs.doc(db, "attempts", id), data);
    },
    async getAttempt(id) {
      const snap = await fs.getDoc(fs.doc(db, "attempts", id));
      return snap.exists() ? Object.assign({ id: snap.id }, norm(snap.data())) : null;
    },
    async listAttempts(uid) {
      const snap = await fs.getDocs(fs.query(fs.collection(db, "attempts"), fs.where("uid", "==", uid)));
      return snap.docs.map((d) => Object.assign({ id: d.id }, norm(d.data())));
    },
    async adminListUsers() {
      const snap = await fs.getDocs(fs.collection(db, "users"));
      return snap.docs.map((d) => Object.assign({ uid: d.id }, norm(d.data())));
    },
    async adminListAttempts() {
      const snap = await fs.getDocs(fs.collection(db, "attempts"));
      return snap.docs.map((d) => Object.assign({ id: d.id }, norm(d.data())));
    },
  };
}
