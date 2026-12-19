import { Component, lazy, Suspense, useCallback, useEffect, useState } from "react";
import { api, SignedOutError } from "./api.js";
import { LoadingState, Spinner } from "./Loading.jsx";
import { when } from "./when.js";
import Vault from "./Vault.jsx";
import { canRecord, useRecorder } from "./recorder.js";

const Graph = lazy(() => import("./Graph.jsx"));

class GraphGuard extends Component {
  state = { failed: false };

  static getDerivedStateFromError() {
    return { failed: true };
  }

  render() {
    if (!this.state.failed) return this.props.children;
    return (
      <div className="card empty-card">
        <p>The 3D graph couldn't load. Check the connection and try again; everything is still listed below.</p>
        <button className="secondary small" onClick={this.props.onClose}>
          OK
        </button>
      </div>
    );
  }
}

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
    </>
  );
}

function Reflect({ entries, vault, onChanged, onError }) {
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [outcome, setOutcome] = useState("");
  const mic = useRecorder((words) => setText((typed) => (typed.trim() ? `${typed.trim()} ${words}` : words)), onError);
  if (!entries || !vault) return null;
  const locked = entries.filter((entry) => entry.text === null).length;

  async function save(event) {
    event.preventDefault();
    setBusy(true);
    setOutcome("");
    try {
      const result = await api.reflect(text);
      setText("");
      const found = result.proposed
        ? `${result.proposed} ${result.proposed === 1 ? "thing" : "things"} from it ${
            result.proposed === 1 ? "is" : "are"
          } waiting for your tap in Approvals.`
        : "Nothing in it to keep beyond the reflection itself.";
      const skipped = result.skipped.length ? ` Left out: ${result.skipped.join("; ")}.` : "";
      setOutcome(`Saved, encrypted. ${result.problem || found}${skipped}`);
      onChanged();
    } catch (e) {
      onError(e);
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <h2 className="section-title">Reflections</h2>
      {!vault.set_up ? (
        <div className="card empty-card">
          <p>Set up the Face ID lock above first: reflections are kept only encrypted.</p>
        </div>
      ) : (
        <form className="card ask" onSubmit={save}>
          <p className="muted">
            How was your day? It's kept encrypted, and the people, notes, memories and to-dos in it are proposed for
            your tap. Speak sends the recording to ElevenLabs to write it down; the keyboard's own dictation doesn't.
          </p>
          <textarea rows={5} value={text} onChange={(e) => setText(e.target.value)} placeholder="Today I…" />
          <div className="ask-actions">
            {canRecord && (
              <button
                type="button"
                className={mic.recording ? "secondary recording" : "secondary"}
                disabled={busy || mic.writing}
                onClick={mic.toggle}
              >
                <span className="btn-content">
                  {mic.writing && <Spinner size={15} />}
                  {mic.recording && <span className="recording-dot" />}
                  <span>{mic.writing ? "Writing it down…" : mic.recording ? "Stop" : "Speak"}</span>
                </span>
              </button>
            )}
            <button className="primary" disabled={busy || mic.recording || mic.writing || !text.trim()}>
              {busy ? "Reading it…" : "Save reflection"}
            </button>
          </div>
          {outcome && <p className="muted">{outcome}</p>}
        </form>
      )}
      {entries.filter((entry) => entry.text !== null).map((entry) => (
        <div className="card people" key={entry.id}>
          <div className="person-row note">
            <span>
              <strong>{new Date(entry.time).toLocaleDateString()}</strong>
              <span className="relation"> · {entry.text}</span>
            </span>
            <ForgetButton onForget={() => api.forgetReflection(entry.id)} onChanged={onChanged} onError={onError} />
          </div>
        </div>
      ))}
      {locked > 0 && (
        <p className="muted">
          {locked} {locked === 1 ? "reflection" : "reflections"}, locked
        </p>
      )}
    </>
  );
}

const LAYERS = [
  ["core", "Core values", "Non-negotiables."],
  ["principle", "Principles", "Guides for an area of life that follow from them."],
  ["situational", "Situational notes", "Exceptions in specific cases, and why."],
];

function ValueRow({ entry, history, onChanged, onError }) {
  const [editing, setEditing] = useState(false);
  const [text, setText] = useState(entry.text || "");
  const [example, setExample] = useState(entry.example || "");
  const [busy, setBusy] = useState(false);

  async function save(event) {
    event.preventDefault();
    setBusy(true);
    try {
      await api.changeValue(entry.id, { text, example });
      setEditing(false);
      onChanged();
    } catch (e) {
      onError(e);
    } finally {
      setBusy(false);
    }
  }

  if (editing) {
    return (
      <form className="card ask" onSubmit={save}>
        <textarea rows={3} value={text} onChange={(e) => setText(e.target.value)} />
        <input value={example} onChange={(e) => setExample(e.target.value)} placeholder="An example (optional)" />
        <div className="ask-actions">
          <button type="button" className="secondary" onClick={() => setEditing(false)}>
            Cancel
          </button>
          <button className="primary" disabled={busy || !text.trim()}>
            Save new version
          </button>
        </div>
      </form>
    );
  }
  return (
    <div className="card people">
      <div className="person-row note">
        <span>
          <strong>{entry.text}</strong>
          {entry.example && <span className="relation"> · e.g. {entry.example}</span>}
          <span className="relation">
            {" "}· {new Date(entry.time).toLocaleDateString()}
            {history > 0 && ` · ${history} older ${history === 1 ? "version" : "versions"} kept`}
          </span>
        </span>
        <span className="row-actions">
          <button className="secondary small" onClick={() => setEditing(true)}>
            Change
          </button>
          <ForgetButton onForget={() => api.forgetValue(entry.id)} onChanged={onChanged} onError={onError} />
        </span>
      </div>
    </div>
  );
}

function Values({ entries, vault, onChanged, onError }) {
  const [layer, setLayer] = useState("core");
  const [text, setText] = useState("");
  const [example, setExample] = useState("");
  const [busy, setBusy] = useState(false);
  if (!entries || !vault) return null;
  const current = entries.filter((entry) => entry.retired === null);
  const locked = current.filter((entry) => entry.text === null).length;
  const older = (entry) => {
    let count = 0;
    let at = entries.find((each) => each.id === entry.replaces);
    while (at && count < 50) {
      count += 1;
      at = entries.find((each) => each.id === at.replaces);
    }
    return count;
  };

  async function add(event) {
    event.preventDefault();
    setBusy(true);
    try {
      await api.addValue({ layer, text, example });
      setText("");
      setExample("");
      onChanged();
    } catch (e) {
      onError(e);
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <h2 className="section-title">Values</h2>
      {!vault.set_up ? (
        <div className="card empty-card">
          <p>Set up the Face ID lock above first: values are kept only encrypted.</p>
        </div>
      ) : (
        <form className="card ask" onSubmit={add}>
          <p className="muted">
            How you make decisions, in your own words. Ask "help me decide…" and it reasons with these. Only you write
            them; a change keeps the old version.
          </p>
          <select value={layer} onChange={(e) => setLayer(e.target.value)}>
            {LAYERS.map(([id, name]) => (
              <option key={id} value={id}>
                {name}
              </option>
            ))}
          </select>
          <textarea rows={3} value={text} onChange={(e) => setText(e.target.value)} placeholder="In your words…" />
          <input value={example} onChange={(e) => setExample(e.target.value)} placeholder="An example (optional)" />
          <div className="ask-actions">
            <button className="primary" disabled={busy || !text.trim()}>
              Add
            </button>
          </div>
        </form>
      )}
      {LAYERS.map(([id, name, about]) => {
        const shown = current.filter((entry) => entry.layer === id && entry.text !== null);
        if (!shown.length) return null;
        return (
          <div key={id}>
            <p className="muted">
              <strong>{name}</strong> · {about}
            </p>
            {shown.map((entry) => (
              <ValueRow key={entry.id} entry={entry} history={older(entry)} onChanged={onChanged} onError={onError} />
            ))}
          </div>
        );
      })}
      {locked > 0 && (
        <p className="muted">
          {locked} {locked === 1 ? "entry" : "entries"}, locked
        </p>
      )}
    </>
  );
}

function Decisions({ entries, vault, onChanged, onError }) {
  const [situation, setSituation] = useState("");
  const [chose, setChose] = useState("");
  const [why, setWhy] = useState("");
  const [busy, setBusy] = useState(false);
  if (!entries || !vault || !vault.set_up) return null;
  const shown = entries.filter((entry) => entry.chose !== null);
  const locked = entries.length - shown.length;

  async function add(event) {
    event.preventDefault();
    setBusy(true);
    try {
      await api.addDecision({ situation, chose, why });
      setSituation("");
      setChose("");
      setWhy("");
      onChanged();
    } catch (e) {
      onError(e);
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <h2 className="section-title">Decisions</h2>
      <form className="card ask" onSubmit={add}>
        <p className="muted">
          What you faced and what you actually chose. It reads the latest ones with your values, so its advice and what
          it proposes follow how you really act. Kept encrypted.
        </p>
        <input value={situation} onChange={(e) => setSituation(e.target.value)} placeholder="The choice you faced" />
        <input value={chose} onChange={(e) => setChose(e.target.value)} placeholder="What you chose" />
        <input value={why} onChange={(e) => setWhy(e.target.value)} placeholder="Why (optional)" />
        <div className="ask-actions">
          <button className="primary" disabled={busy || !situation.trim() || !chose.trim()}>
            Log it
          </button>
        </div>
      </form>
      {shown.map((entry) => (
        <div className="card people" key={entry.id}>
          <div className="person-row note">
            <span>
              <strong>{entry.chose}</strong>
              <span className="relation">
                {" "}· {entry.situation}
                {entry.why && ` · because ${entry.why}`} · {new Date(entry.time).toLocaleDateString()}
              </span>
            </span>
            <span className="row-actions">
              <ForgetButton onForget={() => api.forgetDecision(entry.id)} onChanged={onChanged} onError={onError} />
            </span>
          </div>
        </div>
      ))}
      {locked > 0 && (
        <p className="muted">
          {locked} {locked === 1 ? "decision" : "decisions"}, locked
        </p>
      )}
    </>
  );
}

const MEMORY_SECTIONS = [
  { id: "all", label: "All" },
  { id: "people", label: "People" },
  { id: "reflect", label: "Reflections" },
  { id: "values", label: "Values" },
  { id: "decisions", label: "Decisions" },
  { id: "about", label: "About you" },
];

export default function Memory({ onSignedOut }) {
  const [items, setItems] = useState(null); // null while loading
  const [people, setPeople] = useState(null);
  const [vault, setVault] = useState(null);
  const [entries, setEntries] = useState(null);
  const [kept, setKept] = useState(null);
  const [decided, setDecided] = useState(null);
  const [section, setSection] = useState("all");
  const [showGraph, setShowGraph] = useState(false);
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
      const [memories, known, lock, written, principles, choices] = await Promise.all([
        api.memories(),
        api.people(),
        api.vault(),
        api.reflections(),
        api.values(),
        api.decisions(),
      ]);
      setItems(memories);
      setEntries(written);
      setKept(principles);
      setDecided(choices);
      setPeople(known);
      setVault(lock);
    } catch (e) {
      onError(e);
    }
  }, [onError]);

  useEffect(() => {
    load();
  }, [load]);

  const show = (id) => section === "all" || section === id;

  return (
    <>
      <p className="lead">
        What you asked it to remember, newest first. Pinned memories go with every request; the rest are sent when
        they fit the request. To add one, ask: "remember that…". People are who you've told it about and how they
        connect, with private notes about them encrypted behind Face ID.
      </p>
      {error && <p className="error-banner">{error}</p>}
      {items === null && <LoadingState label="Loading…" />}
      {items !== null && (
        <div className="memory-toolbar">
          <nav className="pill-tabs" aria-label="Memory sections">
            {MEMORY_SECTIONS.map((item) => (
              <button
                key={item.id}
                className={section === item.id ? "pill-tab active" : "pill-tab"}
                onClick={() => setSection(item.id)}
              >
                {item.label}
              </button>
            ))}
          </nav>
          {people && (
            <button className="secondary small graph-open-inline" onClick={() => setShowGraph(true)}>
              See as graph
            </button>
          )}
        </div>
      )}
      {showGraph && (
        <GraphGuard onClose={() => setShowGraph(false)}>
          <Suspense fallback={<LoadingState label="Drawing the graph…" />}>
            <Graph people={people} memories={items} onClose={() => setShowGraph(false)} />
          </Suspense>
        </GraphGuard>
      )}
      {show("people") && <People data={people} vault={vault} onChanged={load} onError={onError} />}
      {show("reflect") && <Reflect entries={entries} vault={vault} onChanged={load} onError={onError} />}
      {show("values") && <Values entries={kept} vault={vault} onChanged={load} onError={onError} />}
      {show("decisions") && <Decisions entries={decided} vault={vault} onChanged={load} onError={onError} />}
      {show("about") && (
        <>
          <h2 className="section-title">About you</h2>
          {items?.length === 0 && (
            <div className="card empty-card">
              <p>Nothing remembered yet.</p>
            </div>
          )}
          {items?.length > 0 && (
            <div className="memory-grid">
              {items.map((item) => (
                <Item key={item.id} item={item} onChanged={load} onError={onError} />
              ))}
            </div>
          )}
        </>
      )}
    </>
  );
}
