import { useCallback, useEffect, useState } from "react";
import { api, SignedOutError } from "./api.js";

function when(iso) {
  return new Date(iso).toLocaleString([], {
    weekday: "short",
    month: "short",
    day: "numeric",
    hour: "numeric",
    minute: "2-digit",
  });
}

function Entry({ entry }) {
  const [showDetails, setShowDetails] = useState(false);
  return (
    <article className="card">
      <p className="meta">
        {when(entry.time)}
        <span className={`status ${entry.ok ? "done" : "failed"}`}>{entry.ok ? "Worked" : "Failed"}</span>
      </p>
      <h2>
        <code>{entry.tool}</code>
        {entry.note && <span className="note">{entry.note}</span>}
      </h2>
      <dl>
        <dt>Why</dt>
        <dd>{entry.reason || "No reason given"}</dd>
        <dt>You asked</dt>
        <dd>“{entry.request}”</dd>
        {entry.error && (
          <>
            <dt>Problem</dt>
            <dd className="error">{entry.error}</dd>
          </>
        )}
        <dt>Took</dt>
        <dd>{entry.duration_ms} ms</dd>
      </dl>
      <button className="link small" onClick={() => setShowDetails(!showDetails)}>
        {showDetails ? "Hide exact details" : "Show exact details"}
      </button>
      {showDetails && <pre>{JSON.stringify(entry.arguments, null, 2)}</pre>}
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
      <p className="muted">Every tool call from the last 7 days, newest first.</p>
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
