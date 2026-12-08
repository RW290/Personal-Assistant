import { useCallback, useEffect, useState } from "react";
import { api, SignedOutError } from "./api.js";
import { LoadingState, ProgressBar, Spinner } from "./Loading.jsx";
import { when } from "./when.js";

const AFTER_A_TAP = {
  "waiting for my approval": ["pending", "Waiting for your tap"],
  "ran after I approved it": ["done", "Done after your tap"],
};

function Entry({ entry }) {
  const [tone, words] = entry.ok ? AFTER_A_TAP[entry.note] ?? ["done", "Done"] : ["failed", "Didn't work"];
  return (
    <article className="card">
      <div className="meta">
        <span>{when(entry.time)}</span>
        <span className={`badge ${tone}`}>{words}</span>
      </div>

      <div className="proposal-box">
        <h3 className="section-label">What it did</h3>
        <p className="proposal">{entry.what}</p>
      </div>

      <h3 className="section-label">You asked</h3>
      <p className="quote">“{entry.request}”</p>

      {entry.reason && (
        <>
          <h3 className="section-label">Its reason</h3>
          <p className="section-text">{entry.reason}</p>
        </>
      )}

      {entry.service && (
        <div className="detail-row">
          <h3 className="section-label">{entry.note ? "Affects" : "Used"}</h3>
          <span className="service-pill">{entry.service}</span>
        </div>
      )}

      {entry.problem && (
        <>
          <h3 className="section-label">What went wrong</h3>
          <p className="result-banner failed">{entry.problem}</p>
        </>
      )}
    </article>
  );
}

export default function Activity({ onSignedOut }) {
  const [entries, setEntries] = useState(null); // null while loading
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    setError("");
    setRefreshing(true);
    try {
      setEntries(await api.actions());
    } catch (e) {
      if (e instanceof SignedOutError) onSignedOut();
      else setError(e.message);
    } finally {
      setRefreshing(false);
    }
  }, [onSignedOut]);

  useEffect(() => {
    load();
  }, [load]);

  return (
    <>
      <p className="lead">Everything the assistant did in the last 7 days, newest first.</p>
      {error && <p className="error-banner">{error}</p>}
      {entries === null && (
        <div className="card progress-card">
          <ProgressBar />
          <LoadingState label="Loading…" />
        </div>
      )}
      {entries?.length === 0 && (
        <div className="card empty-card">
          <p>Nothing yet.</p>
        </div>
      )}
      {entries?.map((entry, index) => (
        <Entry key={`${entry.time}-${index}`} entry={entry} />
      ))}
      <button className="ghost-btn refresh" disabled={refreshing} onClick={load}>
        <span className="btn-content">
          {refreshing && entries !== null && <Spinner size={14} />}
          <span>{refreshing && entries !== null ? "Refreshing…" : "Refresh"}</span>
        </span>
      </button>
    </>
  );
}
