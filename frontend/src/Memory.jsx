import { useCallback, useEffect, useState } from "react";
import { api, SignedOutError } from "./api.js";
import { LoadingState, Spinner } from "./Loading.jsx";
import { when } from "./when.js";
import Vault from "./Vault.jsx";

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

function ForgetButton({ onForget, onChanged, onError }) {
  const [busy, setBusy] = useState(false);
  const [confirming, setConfirming] = useState(false);
  async function forget() {
    setBusy(true);
    try {
      await onForget();
      onChanged();
    } catch (e) {
      onError(e);
    } finally {
      setBusy(false);
      setConfirming(false);
    }
  }
  return (
    <button
      className={confirming ? "danger small" : "secondary small"}
      disabled={busy}
      onClick={() => (confirming ? forget() : setConfirming(true))}
    >
      {confirming ? "Tap again" : "Forget"}
    </button>
  );
}

function People({ data, vault, onChanged, onError }) {
  if (!data) return null;
  const locked = data.notes.filter((note) => note.text === null).length;
  return (
    <>
      <h2 className="section-title">People</h2>
      <Vault status={vault} onChanged={onChanged} onError={onError} />
      {data.people.length === 0 && (
        <div className="card empty-card">
          <p>No one yet. Tell it: "Maya is my sister".</p>
        </div>
      )}
      {data.people.length > 0 && (
        <div className="card people">
          {data.people.map((person) => (
            <div className="person-row" key={person.id}>
              <span>
                <strong>{person.name}</strong>
                {person.relation && <span className="relation"> · {person.relation}</span>}
              </span>
              <ForgetButton onForget={() => api.forgetPerson(person.id)} onChanged={onChanged} onError={onError} />
            </div>
          ))}
          {data.notes.filter((note) => note.text !== null).map((note) => (
            <div className="person-row note" key={note.id}>
              <span>
                <strong>{note.name}</strong>
                <span className="relation"> · {note.text}</span>
              </span>
              <ForgetButton onForget={() => api.forgetNote(note.id)} onChanged={onChanged} onError={onError} />
            </div>
          ))}
          {locked > 0 && (
            <div className="person-row note">
              <span className="relation">
                {locked} private {locked === 1 ? "note" : "notes"}, locked
              </span>
            </div>
          )}
          {data.links.map((link) => (
            <div className="person-row link" key={link.id}>
              <span>
                {link.names[0]} and {link.names[1]}
                <span className="relation"> · {link.relation}</span>
              </span>
              <ForgetButton onForget={() => api.forgetLink(link.id)} onChanged={onChanged} onError={onError} />
            </div>
          ))}
        </div>
      )}
      <h2 className="section-title">About you</h2>
    </>
  );
}

export default function Memory({ onSignedOut }) {
  const [items, setItems] = useState(null); // null while loading
  const [people, setPeople] = useState(null);
  const [vault, setVault] = useState(null);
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
      const [memories, known, lock] = await Promise.all([api.memories(), api.people(), api.vault()]);
      setItems(memories);
      setPeople(known);
      setVault(lock);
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
        they fit the request. To add one, ask: "remember that…". People are who you've told it about and how they
        connect, with private notes about them encrypted behind Face ID.
      </p>
      {error && <p className="error-banner">{error}</p>}
      {items === null && <LoadingState label="Loading…" />}
      <People data={people} vault={vault} onChanged={load} onError={onError} />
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
