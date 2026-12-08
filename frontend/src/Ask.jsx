import { useState } from "react";
import { api, SignedOutError } from "./api.js";
import { ProgressBar, Spinner } from "./Loading.jsx";

export default function Ask({ onSignedOut, onReview }) {
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [reply, setReply] = useState(null); // { asked, title, message, waiting }
  const [error, setError] = useState("");

  async function submit(event) {
    event.preventDefault();
    const asked = text.trim();
    if (!asked) return;
    setBusy(true);
    setError("");
    try {
      const body = await api.ask(asked);
      setReply({ asked, title: body.title, message: body.message, waiting: body.waiting ?? [] });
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
          placeholder="What's on Friday?"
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

      {reply && (
        <article className="card">
          <p className="meta">You asked: “{reply.asked}”</p>
          <h2>{reply.title}</h2>
          <p className="answer">{reply.message}</p>
          {reply.waiting.length > 0 && (
            <div className="reply-actions">
              <button className="primary" onClick={onReview}>
                Review in Approvals
              </button>
            </div>
          )}
        </article>
      )}
    </>
  );
}
