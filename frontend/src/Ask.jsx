import { useEffect, useRef, useState } from "react";
import { api, SignedOutError } from "./api.js";
import Cards from "./Cards.jsx";
import { ProgressBar, Spinner } from "./Loading.jsx";

export default function Ask({ turns, setTurns, onSignedOut, onReview }) {
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const place = useRef(null);

  // For the weather only: rounded here to about 7 miles, so the exact spot never leaves the phone.
  useEffect(() => {
    const rough = (degrees) => Math.round(degrees * 10) / 10;
    navigator.geolocation?.getCurrentPosition(
      ({ coords }) => {
        place.current = { latitude: rough(coords.latitude), longitude: rough(coords.longitude) };
      },
      () => {},
      { maximumAge: 30 * 60 * 1000, timeout: 10000 }
    );
  }, []);

  useEffect(() => {
    api
      .conversation()
      .then((kept) => setTurns((shown) => kept.map((turn) => shown.find((old) => old.id === turn.id) ?? turn)))
      .catch((e) => {
        if (e instanceof SignedOutError) onSignedOut();
      });
  }, [setTurns, onSignedOut]);

  async function startOver() {
    setError("");
    try {
      await api.newConversation();
      setTurns([]);
    } catch (e) {
      if (e instanceof SignedOutError) onSignedOut();
      else setError(e.message);
    }
  }

  async function submit(event) {
    event.preventDefault();
    const asked = text.trim();
    if (!asked) return;
    setBusy(true);
    setError("");
    try {
      const body = await api.ask(asked, place.current);
      setTurns((shown) => [
        ...shown,
        {
          id: body.id,
          asked,
          title: body.title,
          message: body.message,
          waiting: body.waiting ?? [],
          cards: body.cards ?? [],
        },
      ]);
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
          <button className="ghost-btn" disabled={busy} onClick={startOver}>
            New conversation
          </button>
        </div>
      )}

      {[...turns].reverse().map((turn) => (
        <article className="card" key={turn.id}>
          <p className="meta">You asked: “{turn.asked}”</p>
          <h2>{turn.title}</h2>
          <p className="answer">{turn.message}</p>
          {turn.cards?.length > 0 && <Cards cards={turn.cards} />}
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
