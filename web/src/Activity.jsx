import { useCallback, useEffect, useState } from "react";
import { api, SignedOutError } from "./api.js";
import { when } from "./when.js";

const AFTER_A_TAP = {
  "waiting for my approval": ["pending", "Waiting for your tap"],
  "ran after I approved it": ["done", "Done after your tap"],
};

function Entry({ entry }) {
  const [tone, words] = entry.ok ? AFTER_A_TAP[entry.note] ?? ["done", "Done"] : ["failed", "Didn't work"];
  return (
    <article className="card">
      <p className="meta">
        {when(entry.time)}
        <span className={`status ${tone}`}>{words}</span>
      </p>

      <h3>What it did</h3>
      <p className="proposal">{entry.what}</p>

      <h3>You asked</h3>
      <p>“{entry.request}”</p>

      {entry.reason && (
        <>
          <h3>Its reason</h3>
          <p>{entry.reason}</p>
        </>
      )}

      {entry.service && (
        <>
          <h3>{entry.note ? "Affects" : "Used"}</h3>
          <p>{entry.service}</p>
        </>
      )}

      {entry.problem && (
        <>
          <h3>What went wrong</h3>
          <p className="error">{entry.problem}</p>
        </>
      )}
    </article>
  );
}

export default function Activity({ onSignedOut }) {
  const [entries, setEntries] = useState(null); // null while loading
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    setError("");
    try {
      setEntries(await api.actions());
    } catch (e) {
      if (e instanceof SignedOutError) onSignedOut();
      else setError(e.message);
    }
  }, [onSignedOut]);

  useEffect(() => {
    load();
  }, [load]);

  return (
    <>
      <p className="muted">Everything the assistant did in the last 7 days, newest first.</p>
      {error && <p className="error">{error}</p>}
      {entries === null && <p className="muted">Loading…</p>}
      {entries?.length === 0 && <p className="empty muted">Nothing yet.</p>}
      {entries?.map((entry, index) => (
        <Entry key={`${entry.time}-${index}`} entry={entry} />
      ))}
      <button className="link refresh" onClick={load}>
        Refresh
      </button>
    </>
  );
}
