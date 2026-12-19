import { useCallback, useEffect, useState } from "react";
import { api, SignedOutError } from "./api.js";
import { LoadingState, Spinner } from "./Loading.jsx";
import { when } from "./when.js";

function Item({ item, onChanged, onError }) {
  const [busy, setBusy] = useState(null); // "pin" | "forget" | null
  const [confirming, setConfirming] = useState(false);

  async function act(kind, call) {
    setBusy(kind);
    try {
      await call();
      onChanged();
    } catch (e) {
      onError(e);
    } finally {
      setBusy(null);
      setConfirming(false);
    }
  }

  return (
    <article className={item.pinned ? "card memory pinned" : "card memory"}>
      <div className="meta">
        <span>{when(item.time)}</span>
        {item.pinned && <span className="badge done">Pinned</span>}
      </div>
      <p className="proposal">{item.text}</p>
      <div className="actions">
        <button
          className="secondary"
          disabled={busy !== null}
          onClick={() => act("pin", () => api.pinMemory(item.id, !item.pinned))}
        >
          <span className="btn-content">
            {busy === "pin" && <Spinner size={15} />}
            <span>{item.pinned ? "Unpin" : "Pin"}</span>
          </span>
        </button>
        <button
          className={confirming ? "danger" : "secondary"}
          disabled={busy !== null}
          onClick={() => (confirming ? act("forget", () => api.forgetMemory(item.id)) : setConfirming(true))}
        >
          <span className="btn-content">
            {busy === "forget" && <Spinner size={15} />}
            <span>{confirming ? "Tap again to forget" : "Forget"}</span>
          </span>
        </button>
      </div>
    </article>
  );
}

export default function Memory({ onSignedOut }) {
  const [items, setItems] = useState(null); // null while loading
  const [error, setError] = useState("");

  const onError = useCallback(
    (e) => {
      if (e instanceof SignedOutError) onSignedOut();
      else setError(e.message);
    },
    [onSignedOut]
  );

  const load = useCallback(async () => {
    setError("");
    try {
      setItems(await api.memories());
    } catch (e) {
      onError(e);
    }
  }, [onError]);

  useEffect(() => {
    load();
  }, [load]);

  return (
    <>
      <p className="lead">
        What you asked it to remember, newest first. Pinned memories go with every request; the rest are sent when
        they fit the request. To add one, ask: "remember that…".
      </p>
      {error && <p className="error-banner">{error}</p>}
      {items === null && <LoadingState label="Loading…" />}
      {items?.length === 0 && (
        <div className="card empty-card">
          <p>Nothing remembered yet.</p>
        </div>
      )}
      {items?.map((item) => (
        <Item key={item.id} item={item} onChanged={load} onError={onError} />
      ))}
    </>
  );
}
