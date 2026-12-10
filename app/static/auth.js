const config = JSON.parse(document.getElementById("fb-config").textContent);
const form = document.getElementById("auth-form"), msg = document.getElementById("auth-msg");
const csrf = document.querySelector('meta[name="csrf"]').content;
const submit = document.getElementById("submit");
let registering = false;

const authReady = config.apiKey
  ? Promise.all([
      import("https://www.gstatic.com/firebasejs/10.12.2/firebase-app.js"),
      import("https://www.gstatic.com/firebasejs/10.12.2/firebase-auth.js")
    ]).then(async ([appSdk, authSdk]) => {
      const auth = authSdk.getAuth(appSdk.initializeApp(config));
      await authSdk.setPersistence(auth, authSdk.inMemoryPersistence);
      return { auth, ...authSdk };
    })
  : Promise.reject(new Error("Login is not configured yet. Add the Firebase web config to .env."));

if (config.apiKey) {
  submit.disabled = true;
  msg.textContent = "Connecting to login service…";
}

authReady.then(() => {
  submit.disabled = false;
  msg.textContent = "";
}).catch(err => {
  submit.disabled = true;
  msg.textContent = err.message;
});

document.getElementById("toggle").onclick = e => {
  registering = !registering;
  document.getElementById("name-field").hidden = !registering;
  submit.textContent = registering ? "Create account" : "Login";
  e.target.textContent = registering ? "Have an account? Login" : "New here? Create account";
};

document.getElementById("reset").onclick = async () => {
  try {
    const { auth, sendPasswordResetEmail } = await authReady;
    await sendPasswordResetEmail(auth, form.email.value);
    msg.textContent = "If that account exists, a reset email was sent.";
  } catch {
    msg.textContent = "Reset unavailable. Check the email address and Firebase configuration, then try again.";
  }
};

form.onsubmit = async e => {
  e.preventDefault();
  msg.textContent = "";
  submit.disabled = true;
  try {
    const { auth, signInWithEmailAndPassword, createUserWithEmailAndPassword, updateProfile } = await authReady;
    const sign = registering ? createUserWithEmailAndPassword : signInWithEmailAndPassword;
    const { user } = await sign(auth, form.email.value, form.password.value);
    const name = form.elements.name.value.trim();
    if (registering && name) await updateProfile(user, { displayName: name });
    const res = await fetch("/auth/session", {
      method: "POST", headers: { "Content-Type": "application/json", "X-CSRF-Token": csrf },
      body: JSON.stringify({ idToken: await user.getIdToken(true), name }) });
    const data = await res.json();
    if (!res.ok) throw new Error(data.error);
    const next = new URLSearchParams(location.search).get("next");
    location.href = next && next.startsWith("/") && !next.startsWith("//") && !next.includes("\\") ? next : data.redirect;
  } catch (err) {
    msg.textContent = err.code ? "Login failed: " + err.code.replace("auth/", "").replaceAll("-", " ") : err.message;
  } finally {
    submit.disabled = !config.apiKey;
  }
};
