import { useState } from "react";
import { api } from "./api.js";
import { Spinner } from "./Loading.jsx";

export default function SignIn({ onSignedIn }) {
  const [token, setToken] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  async function submit(event) {
    event.preventDefault();
    setBusy(true);
    setError("");
    try {
      await api.signIn(token);
      onSignedIn();
    } catch (e) {
      setError(e.message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <main className="center">
      <form className="card sign-in-card" onSubmit={submit}>
        <div className="brand-header">
          <div className="brand-mark" aria-hidden="true">
            <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
              <path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z" />
              <path d="M9 12l2 2 4-4" />
            </svg>
          </div>
          <h1>Assistant</h1>
          <p className="sign-in-copy">
            Paste your token once. You stay signed in for two weeks, and the token itself isn't saved on this
            phone.
          </p>
        </div>

        <label className="field">
          <span className="field-label">Access token</span>
          <input
            type="password"
            autoComplete="off"
            placeholder="Paste your token"
            value={token}
            onChange={(event) => setToken(event.target.value)}
          />
        </label>

        <button className="primary" disabled={busy || !token}>
          <span className="btn-content">
            {busy && <Spinner size={15} />}
            <span>{busy ? "Signing in…" : "Sign in"}</span>
          </span>
        </button>

        {error && <p className="error-banner">{error}</p>}
      </form>
    </main>
  );
}
