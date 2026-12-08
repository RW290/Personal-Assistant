import { useState } from "react";
import { api, SignedOutError } from "./api.js";
import { ProgressBar, Spinner } from "./Loading.jsx";

const EARLIER_TURNS_SENT = 6;

export default function Ask({ turns, setTurns, onSignedOut, onReview }) {
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  async function submit(event) {
    event.preventDefault();
    const asked = text.trim();
    if (!asked) return;
    setBusy(true);
    setError("");
    try {
      const earlier = turns.slice(-EARLIER_TURNS_SENT).map((turn) => ({ asked: turn.asked, answer: turn.message }));
      const body = await api.ask(asked, earlier);
      setTurns([...turns, { asked, title: body.title, message: body.message, waiting: body.waiting ?? [] }]);
      setText("");
    } catch (e) {
      if (e instanceof SignedOutError) onSignedOut();
      else setError(e.message);
    } finally {
      setBusy(false);
    }
  }

  return (
    <>
      <form className="card ask" onSubmit={submit}>
        <p className="muted">
          Type a request, the same as saying it to the Action button. Anything that changes something waits in
          Approvals for your tap.
        </p>
        <textarea
          rows={3}
          placeholder={turns.length > 0 ? "Ask a follow-up…" : "What's on Friday?"}
          value={text}
          onChange={(event) => setText(event.target.value)}
        />
        <button className="primary" disabled={busy || !text.trim()}>
          <span className="btn-content">
            {busy && <Spinner size={15} />}
            <span>{busy ? "Asking…" : "Ask"}</span>
          </span>
        </button>
      </form>

      {busy && (
        <div className="card progress-card">
          <ProgressBar label="Working on your request…" />
        </div>
      )}

      {error && <p className="error-banner">{error}</p>}

      {turns.length > 0 && (
        <div className="conversation-bar">
          <p className="muted">Your next request continues this conversation.</p>
          <button className="ghost-btn" disabled={busy} onClick={() => setTurns([])}>
            New conversation
          </button>
        </div>
      )}

      {[...turns].reverse().map((turn, index) => (
        <article className="card" key={turns.length - index}>
          <p className="meta">You asked: “{turn.asked}”</p>
          <h2>{turn.title}</h2>
          <p className="answer">{turn.message}</p>
          {turn.waiting.length > 0 && (
            <div className="reply-actions">
              <button className="primary" onClick={onReview}>
                Review in Approvals
              </button>
            </div>
          )}
        </article>
      ))}
    </>
  );
}
