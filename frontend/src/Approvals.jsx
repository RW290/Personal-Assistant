import { useCallback, useEffect, useState } from "react";
import { api, SignedOutError } from "./api.js";
import ApprovalCard from "./ApprovalCard.jsx";
import { LoadingState, ProgressBar, Spinner } from "./Loading.jsx";

export default function Approvals({ onSignedOut, onChanged = () => {} }) {
  const [tab, setTab] = useState("pending"); // "pending" or "history"
  const [items, setItems] = useState(null); // null while loading
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState("");

  const handleError = useCallback(
    (e) => (e instanceof SignedOutError ? onSignedOut() : setError(e.message)),
    [onSignedOut]
  );

  const load = useCallback(async () => {
    setError("");
    setRefreshing(true);
    try {
      if (tab === "pending") {
        setItems(await api.approvals("pending"));
      } else {
        setItems((await api.approvals()).filter((item) => item.status !== "pending"));
      }
    } catch (e) {
      handleError(e);
    } finally {
      setRefreshing(false);
    }
  }, [tab, handleError]);

  useEffect(() => {
    setItems(null);
    load();
    // Opening the app again from the home screen shows what arrived while it was closed.
    const whenShown = () => document.visibilityState === "visible" && load();
    document.addEventListener("visibilitychange", whenShown);
    return () => document.removeEventListener("visibilitychange", whenShown);
  }, [load]);

  async function decide(item, approve) {
    setError("");
    try {
      const decided = await (approve ? api.approve(item.id) : api.reject(item.id));
      // The card stays, now showing what happened, until the next refresh.
      setItems((current) => current.map((other) => (other.id === item.id ? decided : other)));
      onChanged();
    } catch (e) {
      handleError(e);
    }
  }

  return (
    <>
      <nav className="tabs" aria-label="Approval filter">
        <button className={tab === "pending" ? "active" : ""} onClick={() => setTab("pending")}>
          Waiting
        </button>
        <button className={tab === "history" ? "active" : ""} onClick={() => setTab("history")}>
          History
        </button>
      </nav>

      {error && <p className="error-banner">{error}</p>}
      {items === null && (
        <div className="card progress-card">
          <ProgressBar />
          <LoadingState label="Loading…" />
        </div>
      )}
      {items?.length === 0 && (
        <div className="card empty-card">
          <div className="empty-icon" aria-hidden="true">
            <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
              <path d="M20 6L9 17l-5-5" />
            </svg>
          </div>
          <p>{tab === "pending" ? "Nothing is waiting for you." : "Nothing decided yet."}</p>
        </div>
      )}
      {items?.map((item) => (
        <ApprovalCard key={item.id} item={item} onDecide={decide} />
      ))}

      <button className="ghost-btn refresh" disabled={refreshing} onClick={load}>
        <span className="btn-content">
          {refreshing && items !== null && <Spinner size={14} />}
          <span>{refreshing && items !== null ? "Refreshing…" : "Refresh"}</span>
        </span>
      </button>
    </>
  );
}
