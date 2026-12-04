// Who is signed in (docs/phase_12_hosted_labeler.md, "Deploy").
//
// On Firebase Hosting, /__/firebase/init.json gives the project's web config (its API key is
// public by design, and so isn't committed), and the contributor signs in with email and
// password through Firebase Auth. Every API call carries the ID token in Authorization;
// the SDK refreshes it before it expires. Sign-up is off in the project: accounts are
// made by the maintainer, and "Set or reset my password" sends Firebase's email.
//
// A local run (uvicorn serving this folder on localhost, LABELER_AUTH=dev) has no
// init.json (404): the dev stub, a contributor id typed in and sent as X-Dev-User. The
// stub is offered only on localhost or 127.0.0.1; anywhere else a missing init.json is an
// error (the server refuses X-Dev-User there anyway).
//
// Both give: mode, ready() -> the user id or null, headers() -> what to add to a request,
// signIn(...), reset(email), signOut().

const SDK = "https://www.gstatic.com/firebasejs/13.4.0";
const UID_KEY = "labeler.uid";
const LOCAL = ["localhost", "127.0.0.1"];

export async function setup() {
  const r = await fetch("/__/firebase/init.json", { cache: "no-cache" });
  if (r.status === 404 && LOCAL.includes(location.hostname)) return devAuth();
  if (!r.ok) throw new Error(`the sign-in settings didn't load (${r.status})`);
  return firebaseAuth(await r.json());
}

function devAuth() {
  let uid = localStorage.getItem(UID_KEY);
  return {
    mode: "dev",
    ready: async () => uid,
    headers: async () => ({ "X-Dev-User": uid || "" }),
    signIn: async (id) => {
      uid = id.trim();
      localStorage.setItem(UID_KEY, uid);
      return uid;
    },
    reset: async () => {},
    signOut: async () => { uid = null; localStorage.removeItem(UID_KEY); },
  };
}

async function firebaseAuth(config) {
  const { initializeApp } = await import(`${SDK}/firebase-app.js`);
  const fa = await import(`${SDK}/firebase-auth.js`);
  const app = initializeApp(config);
  // No popup/redirect resolver: email and password need neither, and without one the SDK
  // loads no Google iframe.
  const auth = fa.initializeAuth(app, {
    persistence: [fa.indexedDBLocalPersistence, fa.browserLocalPersistence],
  });
  const first = new Promise((resolve) => {
    const stop = fa.onAuthStateChanged(auth, (user) => { stop(); resolve(user); });
  });
  return {
    mode: "firebase",
    // the persisted sign-in once the SDK has restored it; after that, whoever signed in
    ready: async () => { await first; return auth.currentUser?.uid || null; },
    headers: async () => {
      const user = auth.currentUser;
      if (!user) return {};
      try {
        return { Authorization: `Bearer ${await user.getIdToken()}` };
      } catch (e) {
        return {}; // a refresh that failed (offline, a disabled account): the server says 401
      }
    },
    signIn: async (email, password) =>
      (await fa.signInWithEmailAndPassword(auth, email.trim(), password)).user.uid,
    reset: (email) => fa.sendPasswordResetEmail(auth, email.trim()),
    signOut: () => fa.signOut(auth),
  };
}
