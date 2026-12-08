import { useCallback, useEffect, useState } from "react";
import { api, SignedOutError } from "./api.js";
import ApprovalCard from "./ApprovalCard.jsx";

export default function Approvals({ onSignedOut }) {
  const [tab, setTab] = useState("pending"); // "pending" or "history"
  const [items, setItems] = useState(null); // null while loading
  const [error, setError] = useState("");

  const handleError = useCallback(
    (e) => (e instanceof SignedOutError ? onSignedOut() : setError(e.message)),
    [onSignedOut]
  );

  const load = useCallback(async () => {
    setError("");
    try {
      if (tab === "pending") {
        setItems(await api.approvals("pending"));
      } else {
        setItems((await api.approvals()).filter((item) => item.status !== "pending"));
      }
    } catch (e) {
      handleError(e);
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
    } catch (e) {
      handleError(e);
    }
  }

  return (
    <>
      <nav className="tabs">
        <button className={tab === "pending" ? "active" : ""} onClick={() => setTab("pending")}>
          Waiting
        </button>
        <button className={tab === "history" ? "active" : ""} onClick={() => setTab("history")}>
          History
        </button>
      </nav>

      {error && <p className="error">{error}</p>}
      {items === null && <p className="muted">Loading…</p>}
      {items?.length === 0 && (
        <p className="empty muted">{tab === "pending" ? "Nothing is waiting for you." : "Nothing decided yet."}</p>
      )}
      {items?.map((item) => (
        <ApprovalCard key={item.id} item={item} onDecide={decide} />
      ))}

      <button className="link refresh" onClick={load}>
        Refresh
      </button>
    </>
  );
}
