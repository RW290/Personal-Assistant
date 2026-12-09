import { useEffect, useRef, useState } from "react";
import { api, SignedOutError } from "./api.js";
import ApprovalCard from "./ApprovalCard.jsx";
import Cards from "./Cards.jsx";
import { PlayfulProgress, Spinner } from "./Loading.jsx";

export default function Ask({ turns, setTurns, onSignedOut, onReview, onApprovalsChanged = () => {} }) {
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [recording, setRecording] = useState(false);
  const [writing, setWriting] = useState(false);
  const [step, setStep] = useState(null);
  const [cards, setCards] = useState({});
  const [attached, setAttached] = useState(null);
  const picker = useRef(null);
  const place = useRef(null);
  const recorder = useRef(null);
  const open = useRef(true);
  const [talking, setTalking] = useState(() => localStorage.getItem("talk-back") === "on");
  const talkingRef = useRef(talking);
  const player = useRef(null);
  const [playing, setPlaying] = useState(false);
  const canRecord = Boolean(navigator.mediaDevices?.getUserMedia && window.MediaRecorder);

  useEffect(() => {
    open.current = true;
    return () => {
      open.current = false;
      recorder.current?.stream.getTracks().forEach((track) => track.stop());
      player.current?.pause();
    };
  }, []);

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

  function audio() {
    if (!player.current) player.current = new Audio();
    return player.current;
  }

  function toggleTalking() {
    const on = !talking;
    setTalking(on);
    talkingRef.current = on;
    localStorage.setItem("talk-back", on ? "on" : "off");
    const element = audio();
    if (on) {
      // Playing inside the tap lets iOS play later replies without another tap.
      element.src = "data:audio/mpeg;base64,";
      element.play().catch(() => {});
    } else {
      element.pause();
      setPlaying(false);
    }
  }

  async function sayAloud(message, thenListen) {
    try {
      const blob = await api.speak(message);
      if (!open.current) return;
      const element = audio();
      element.src = URL.createObjectURL(blob);
      element.onended = () => {
        setPlaying(false);
        URL.revokeObjectURL(element.src);
        if (thenListen && talkingRef.current && open.current) speak();
      };
      setPlaying(true);
      await element.play();
    } catch (e) {
      setPlaying(false);
      if (e instanceof SignedOutError) onSignedOut();
      else setError(e.message);
    }
  }

  const waitingIds = turns.flatMap((turn) => turn.waiting ?? []).join(",");
  useEffect(() => {
    if (!waitingIds) return;
    api
      .approvals()
      .then((items) => setCards(Object.fromEntries(items.map((item) => [item.id, item]))))
      .catch((e) => {
        if (e instanceof SignedOutError) onSignedOut();
      });
    onApprovalsChanged();
  }, [waitingIds, onSignedOut, onApprovalsChanged]);

  async function decideHere(item, approve) {
    setError("");
    try {
      const decided = await (approve ? api.approve(item.id) : api.reject(item.id));
      setCards((shown) => ({ ...shown, [decided.id]: decided }));
      onApprovalsChanged();
    } catch (e) {
      if (e instanceof SignedOutError) onSignedOut();
      else setError(e.message);
    }
  }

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

  async function speak() {
    if (recording) {
      recorder.current.stop();
      return;
    }
    setError("");
    let stream;
    try {
      stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    } catch {
      setError("The microphone is off for this app. Allow it in your browser's settings, or type instead.");
      return;
    }
    const pieces = [];
    const made = new MediaRecorder(stream);
    made.ondataavailable = (event) => pieces.push(event.data);
    made.onstop = async () => {
      stream.getTracks().forEach((track) => track.stop());
      if (!open.current) return;
      setRecording(false);
      setWriting(true);
      try {
        const kind = made.mimeType || "audio/mp4";
        const name = kind.includes("webm") ? "recording.webm" : "recording.m4a";
        const body = await api.transcribe(new Blob(pieces, { type: kind }), name);
        if (talkingRef.current) {
          setWriting(false);
          await ask(body.text);
          return;
        }
        setText((typed) => (typed.trim() ? `${typed.trim()} ${body.text}` : body.text));
      } catch (e) {
        if (e instanceof SignedOutError) onSignedOut();
        else setError(e.message);
      } finally {
        setWriting(false);
      }
    };
    made.start();
    recorder.current = made;
    setRecording(true);
  }

  function submit(event) {
    event.preventDefault();
    ask(text);
  }

  async function ask(words, speakIt = false) {
    const file = attached;
    const asked = words.trim() || (file ? "What's in this file?" : "");
    if (!asked) return;
    setBusy(true);
    setError("");
    setStep(null);
    const progressId = Array.from(crypto.getRandomValues(new Uint8Array(12)), (b) => b.toString(16).padStart(2, "0")).join("");
    // Asks the server what it is doing every so often; if it can't tell, the playful words carry on alone.
    const watcher = setInterval(() => {
      api
        .progress(progressId)
        .then((body) => open.current && body.step && setStep(body.step))
        .catch(() => {});
    }, 700);
    try {
      const body = file ? await api.askFile(asked, file, place.current) : await api.ask(asked, place.current, progressId);
      setTurns((shown) => [
        ...shown,
        {
          id: body.id,
          asked: file ? `${asked} (with ${file.name})` : asked,
          title: body.title,
          message: body.message,
          waiting: body.waiting ?? [],
          cards: body.cards ?? [],
        },
      ]);
      setText("");
      setAttached(null);
      if (talkingRef.current || speakIt) sayAloud(body.message, talkingRef.current);
    } catch (e) {
      if (e instanceof SignedOutError) onSignedOut();
      else setError(e.message);
    } finally {
      clearInterval(watcher);
      setBusy(false);
      setStep(null);
    }
  }

  return (
    <>
      <form className="card ask" onSubmit={submit}>
        <p className="muted">
          Type a request or tap Speak, the same as saying it to the Action button. Attach a PDF or a picture to
          ask about it; it's read for that one request and never kept. In Talk mode, what you say is
          asked straight away, the answer is spoken back, and it listens again until you tap Stop. Anything that
          changes something waits in Approvals for your tap.
        </p>
        <textarea
          rows={3}
          placeholder={turns.length > 0 ? "Ask a follow-up…" : "What's on Friday?"}
          value={text}
          onChange={(event) => setText(event.target.value)}
        />
        {attached && (
          <p className="attached">
            <span>{attached.name}</span>
            <button type="button" className="ghost-btn" onClick={() => setAttached(null)}>
              Remove
            </button>
          </p>
        )}
        <input
          ref={picker}
          type="file"
          accept="application/pdf,image/png,image/jpeg,image/gif,image/webp"
          hidden
          onChange={(event) => {
            setAttached(event.target.files?.[0] ?? null);
            event.target.value = "";
          }}
        />
        <div className="ask-actions">
          <button type="button" className="secondary" disabled={busy} onClick={() => picker.current?.click()}>
            Attach
          </button>
          {canRecord && (
            <button
              type="button"
              className={recording ? "secondary recording" : "secondary"}
              disabled={busy || writing}
              onClick={speak}
            >
              <span className="btn-content">
                {writing && <Spinner size={15} />}
                {recording && <span className="recording-dot" />}
                <span>{writing ? "Writing it down…" : recording ? "Stop" : "Speak"}</span>
              </span>
            </button>
          )}
          {canRecord && (
            <button type="button" className={talking ? "secondary talking" : "secondary"} onClick={toggleTalking}>
              {talking ? (playing ? "Speaking…" : "Talk mode on") : "Talk mode"}
            </button>
          )}
          <button className="primary" disabled={busy || recording || writing || (!text.trim() && !attached)}>
            <span className="btn-content">
              {busy && <Spinner size={15} />}
              <span>{busy ? "Asking…" : "Ask"}</span>
            </span>
          </button>
        </div>
      </form>

      {turns.length === 0 && !busy && (
        <button className="secondary briefing-btn" onClick={() => ask("Brief me", true)}>
          Brief me, out loud
        </button>
      )}

      {busy && (
        <div className="card progress-card">
          <PlayfulProgress step={step} />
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
          <button className="ghost-btn" onClick={() => sayAloud(turn.message, false)}>
            Read aloud
          </button>
          {turn.cards?.length > 0 && <Cards cards={turn.cards} />}
          {turn.waiting.length > 0 && (
            <div className="in-chat-approvals">
              {turn.waiting.map((id) =>
                cards[id] ? <ApprovalCard key={id} item={cards[id]} onDecide={decideHere} /> : null
              )}
              {turn.waiting.some((id) => !cards[id]) && (
                <button className="ghost-btn" onClick={onReview}>
                  Review in Approvals
                </button>
              )}
            </div>
          )}
        </article>
      ))}
    </>
  );
}
