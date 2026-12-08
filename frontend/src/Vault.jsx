import { useState } from "react";
import { api } from "./api.js";
import { newPasskey, passkeysWork, prfSecret } from "./passkey.js";

function clock(iso) {
  return new Date(iso).toLocaleTimeString([], { hour: "numeric", minute: "2-digit" });
}

const MINUTE_WORDS = { 15: "15 minutes", 60: "1 hour", 240: "4 hours", 1440: "1 day" };

export default function Vault({ status, onChanged, onError }) {
  const [busy, setBusy] = useState(false);
  const [recovery, setRecovery] = useState("");
  const [shownKey, setShownKey] = useState("");
  const [typing, setTyping] = useState(false);

  async function act(call) {
    setBusy(true);
    try {
      await call();
      onChanged();
    } catch (e) {
      onError(e);
    } finally {
      setBusy(false);
    }
  }

  if (!status) return null;

  if (shownKey) {
    return (
      <div className="card vault">
        <h3 className="section-label">Your recovery key</h3>
        <p>Save it in your password manager now. It's shown only once, and it unlocks your notes if the passkey is ever lost.</p>
        <pre className="draft-body recovery">{shownKey}</pre>
        <div className="actions">
          <button className="secondary" onClick={() => navigator.clipboard?.writeText(shownKey)}>Copy</button>
          <button className="primary" onClick={() => setShownKey("")}>I saved it</button>
        </div>
      </div>
    );
  }

  if (!status.set_up) {
    return (
      <div className="card vault">
        <h3 className="section-label">Private notes: not set up</h3>
        <p>Notes about people are encrypted so only your Face ID can read them. Set up the lock to keep them.</p>
        <div className="actions">
          <button
            className="primary"
            disabled={busy || !passkeysWork()}
            onClick={() =>
              act(async () => {
                const { credentialId, prf } = await newPasskey(status.salt);
                const done = await api.vaultSetup({ prf, credential_id: credentialId, salt: status.salt });
                setShownKey(done.recovery_key);
              })
            }
          >
            {busy ? "Setting up…" : "Set up Face ID lock"}
          </button>
        </div>
      </div>
    );
  }

  if (status.unlocked) {
    return (
      <div className="card vault unlocked">
        <h3 className="section-label">Private notes: unlocked until {clock(status.unlocked_until)}</h3>
        <div className="actions">
          <select
            value={status.minutes}
            disabled={busy}
            onChange={(e) => act(() => api.vaultMinutes(Number(e.target.value)))}
            aria-label="Stay unlocked for"
          >
            {status.minutes_allowed.map((minutes) => (
              <option key={minutes} value={minutes}>
                Unlock for {MINUTE_WORDS[minutes]}
              </option>
            ))}
          </select>
          <button className="secondary" disabled={busy} onClick={() => act(() => api.vaultLock())}>
            Lock now
          </button>
        </div>
      </div>
    );
  }

  return (
    <div className="card vault">
      <h3 className="section-label">Private notes: locked</h3>
      <div className="actions">
        <button
          className="primary"
          disabled={busy}
          onClick={() => act(async () => api.vaultUnlock({ prf: await prfSecret(status.credential_id, status.salt) }))}
        >
          {busy ? "Unlocking…" : "Unlock with Face ID"}
        </button>
        <button className="secondary" disabled={busy} onClick={() => setTyping(!typing)}>
          Recovery key
        </button>
      </div>
      {typing && (
        <form
          className="recovery-form"
          onSubmit={(e) => {
            e.preventDefault();
            act(() => api.vaultUnlock({ recovery_key: recovery })).then(() => setRecovery(""));
          }}
        >
          <input value={recovery} onChange={(e) => setRecovery(e.target.value)} placeholder="XXXX-XXXX-…" autoComplete="off" />
          <button className="secondary" disabled={busy || !recovery}>Unlock</button>
        </form>
      )}
    </div>
  );
}
