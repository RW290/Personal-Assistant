import { useEffect, useRef, useState } from "react";
import { api, SignedOutError } from "./api.js";
import ApprovalCard from "./ApprovalCard.jsx";
import Cards from "./Cards.jsx";
import { PlayfulProgress, Spinner } from "./Loading.jsx";
import Unlock from "./Unlock.jsx";
import VoiceMode from "./VoiceMode.jsx";

const SPOKE = 0.08;

const STARTERS = [
  { label: "What's on today?", send: "What's on my calendar today?" },
  { label: "Brief me, out loud", send: "Brief me", speak: true },
  { label: "Reflect on my day", mode: "reflect", hint: "How was your day? It's sealed with your Face ID lock." },
  { label: "Help me decide", mode: "decide", hint: "What are you deciding?" },
  { label: "Draft an email", fill: "Draft an email to " },
  { label: "Draft a text", fill: "Draft a text to " },
  { label: "Remember something", fill: "Remember that " },
  { label: "Add a to-do", fill: "Add a to-do: " },
  { label: "Add to a list", fill: "Add to my gift ideas: " },
  { label: "Who owes me?", send: "Who owes me money, and how much?" },
  { label: "Find in my Drive", fill: "Find the doc about " },
  { label: "Check my email", send: "Anything important in my email today?" },
];

const MODES = { reflect: "Reflection", decide: "Decision, with your values" };

function greeting() {
  const hour = new Date().getHours();
  return hour < 5 ? "Hello" : hour < 12 ? "Good morning" : hour < 18 ? "Good afternoon" : "Good evening";
}
const QUIET_MS = 1400;

export default function Ask({
  turns,
  setTurns,
  conversations = [],
  onRefreshConversations = () => {},
  onOpenConversation,
  onDeleteConversation,
  onSignedOut,
  onReview,
  onApprovalsChanged = () => {},
}) {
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
  const [voice, setVoice] = useState(false);
  const voiceRef = useRef(false);
  const [caption, setCaption] = useState("");
  const [saved, setSaved] = useState(null);
  const listening = useRef(null);
  const sound = useRef(null);
  const dropRecording = useRef(false);
  const talkedBefore = useRef(false);
  const [mode, setMode] = useState(null);
  const box = useRef(null);
  const bottom = useRef(null);

  useEffect(() => {
    bottom.current?.scrollIntoView({ behavior: "smooth", block: "end" });
  }, [turns.length, busy]);

  function start(starter) {
    setError("");
    if (starter.send) {
      ask(starter.send, Boolean(starter.speak));
      return;
    }
    setMode(starter.mode ?? null);
    if (starter.fill) setText(starter.fill);
    requestAnimationFrame(() => box.current?.focus());
  }

  useEffect(() => {
    open.current = true;
    return () => {
      open.current = false;
      recorder.current?.stream.getTracks().forEach((track) => track.stop());
      player.current?.pause();
      sound.current?.context.close().catch(() => {});
    };
  }, []);

  // The sphere moves with whichever is louder: my voice while it listens, or its reply while it speaks.
  function sounds() {
    if (sound.current) return sound.current;
    const Context = window.AudioContext || window.webkitAudioContext;
    if (!Context) return null;
    const context = new Context();
    const analyser = context.createAnalyser();
    analyser.fftSize = 512;
    const reply = context.createAnalyser();
    reply.fftSize = 512;
    reply.connect(context.destination);
    context.createMediaElementSource(audio()).connect(reply);
    sound.current = { context, analyser, reply, samples: new Uint8Array(512), mic: null };
    return sound.current;
  }

  const level = useRef(() => {
    const now = sound.current;
    if (!now) return 0;
    const loudness = (node) => {
      node.getByteTimeDomainData(now.samples);
      let sum = 0;
      for (const sample of now.samples) sum += ((sample - 128) / 128) ** 2;
      return Math.min(1, Math.sqrt(sum / now.samples.length) * 4);
    };
    const heard = now.mic ? loudness(now.analyser) : 0;
    const said = loudness(now.reply);
    const quiet = listening.current;
    if (quiet && now.mic) {
      const time = performance.now();
      if (heard > SPOKE) {
        quiet.spoke = true;
        quiet.since = time;
      } else if (quiet.spoke && time - quiet.since > QUIET_MS) {
        listening.current = null;
        quiet.stop();
      }
    }
    return Math.max(heard, said);
  }).current;

  function openVoice() {
    setError("");
    const now = sounds();
    now?.context.resume().catch(() => {});
    talkedBefore.current = talkingRef.current;
    if (!talkingRef.current) toggleTalking();
    voiceRef.current = true;
    setVoice(true);
    setCaption("");
    speak();
  }

  function closeVoice() {
    voiceRef.current = false;
    setVoice(false);
    listening.current = null;
    if (recorder.current?.state === "recording") {
      dropRecording.current = true;
      recorder.current.stop();
    }
    player.current?.pause();
    setPlaying(false);
    if (talkingRef.current && !talkedBefore.current) toggleTalking();
  }

  function tapSphere() {
    if (recording) {
      listening.current = null;
      recorder.current.stop();
    } else if (playing) {
      player.current?.pause();
      setPlaying(false);
      speak();
    } else if (!busy && !writing) {
      speak();
    }
  }

  async function showSaved() {
    if (saved) {
      setSaved(null);
      return;
    }
    try {
      const list = await api.conversations();
      setSaved(list);
      onRefreshConversations();
    } catch (e) {
      if (e instanceof SignedOutError) onSignedOut();
      else setError(e.message);
    }
  }

  async function reopen(chat) {
    setError("");
    if (onOpenConversation) {
      await onOpenConversation(chat);
      setSaved(null);
      return;
    }
    try {
      setTurns(await api.openConversation(chat.id));
      setSaved(null);
    } catch (e) {
      if (e instanceof SignedOutError) onSignedOut();
      else setError(e.message);
    }
  }

  async function forgetSaved(chat) {
    if (onDeleteConversation) {
      await onDeleteConversation(chat);
      setSaved((shown) => shown && shown.filter((item) => item.id !== chat.id));
      return;
    }
    try {
      await api.deleteConversation(chat.id);
      setSaved((shown) => shown.filter((item) => item.id !== chat.id));
      if (turns.length && (await api.conversation()).length === 0) setTurns([]);
    } catch (e) {
      if (e instanceof SignedOutError) onSignedOut();
      else setError(e.message);
    }
  }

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
    const on = !talkingRef.current;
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
      await sound.current?.context.resume().catch(() => {});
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
      setSaved(null);
      onRefreshConversations();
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
    const now = voiceRef.current ? sound.current : null;
    if (now) {
      now.mic = now.context.createMediaStreamSource(stream);
      now.mic.connect(now.analyser);
      listening.current = { spoke: false, since: performance.now(), stop: () => made.state === "recording" && made.stop() };
    }
    made.ondataavailable = (event) => pieces.push(event.data);
    made.onstop = async () => {
      stream.getTracks().forEach((track) => track.stop());
      if (now?.mic) {
        now.mic.disconnect();
        now.mic = null;
      }
      setRecording(false);
      if (!open.current || dropRecording.current) {
        dropRecording.current = false;
        return;
      }
      setWriting(true);
      try {
        const kind = made.mimeType || "audio/mp4";
        const name = kind.includes("webm") ? "recording.webm" : "recording.m4a";
        const body = await api.transcribe(new Blob(pieces, { type: kind }), name);
        if (talkingRef.current) {
          setWriting(false);
          if (voiceRef.current) setCaption(body.text);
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
      const body = file
        ? await api.askFile(asked, file, place.current)
        : await api.ask(asked, place.current, progressId, mode ?? "auto");
      setTurns((shown) => [
        ...shown,
        {
          id: body.id,
          asked: body.asked ?? (file ? `${asked} (with ${file.name})` : asked),
          title: body.title,
          message: body.message,
          waiting: body.waiting ?? [],
          cards: body.cards ?? [],
          needsUnlock: Boolean(body.needs_unlock),
        },
      ]);
      setText("");
      setAttached(null);
      setMode(null);
      onRefreshConversations();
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
    <div className="chat">
      {turns.length === 0 && !busy && (
        <section className="welcome">
          <h2 className="welcome-title">{greeting()}.</h2>
          <p className="welcome-sub">Welcome back. What can I help with?</p>
          <div className="starters">
            {STARTERS.map((starter, index) => (
              <button
                key={starter.label}
                type="button"
                className="starter"
                style={{ animationDelay: `${(index % 6) * -0.9}s` }}
                onClick={() => start(starter)}
              >
                {starter.label}
              </button>
            ))}
          </div>
        </section>
      )}

      {turns.map((turn, index) => (
        <div className="exchange" key={turn.id}>
          <p className="bubble mine">{turn.asked}</p>
          <article className="bubble theirs">
            <p className="answer">{turn.message}</p>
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
            {turn.needsUnlock && index === turns.length - 1 && !busy && <Unlock onAskAgain={() => ask(turn.asked)} />}
            <button className="ghost-btn read-aloud" onClick={() => sayAloud(turn.message, false)}>
              Read aloud
            </button>
          </article>
        </div>
      ))}

      {busy && (
        <div className="bubble theirs progress-card">
          <PlayfulProgress step={step} />
        </div>
      )}

      {error && !voice && <p className="error-banner">{error}</p>}

      <div className="conversation-bar mobile-only-flex">
        <button className="ghost-btn" onClick={showSaved}>
          {saved ? "Hide past conversations" : `Past conversations${conversations.length ? ` (${conversations.length})` : ""}`}
        </button>
        {turns.length > 0 && (
          <button className="ghost-btn" disabled={busy} onClick={startOver}>
            New conversation
          </button>
        )}
      </div>

      {saved && (
        <div className="card saved-list mobile-only">
          {saved.length === 0 && <p className="muted">No saved conversations yet.</p>}
          {saved.map((chat) => (
            <div className="saved-row" key={chat.id}>
              <button className="saved-open" onClick={() => reopen(chat)}>
                <span>{chat.title}</span>
                <span className="muted">
                  {new Date(chat.updated).toLocaleString([], { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" })}
                  {" · "}
                  {chat.turns} {chat.turns === 1 ? "request" : "requests"}
                </span>
              </button>
              <button className="ghost-btn" onClick={() => forgetSaved(chat)}>
                Delete
              </button>
            </div>
          ))}
        </div>
      )}

      <div ref={bottom} />

      <form className="composer" onSubmit={submit}>
        {mode && (
          <p className="mode-pill">
            <span>{MODES[mode]}</span>
            <button type="button" aria-label="Clear mode" onClick={() => setMode(null)}>
              ×
            </button>
          </p>
        )}
        {attached && (
          <p className="attached">
            <span>{attached.name}</span>
            <button type="button" className="ghost-btn" onClick={() => setAttached(null)}>
              Remove
            </button>
          </p>
        )}
        <textarea
          ref={box}
          rows={mode === "reflect" ? 5 : 2}
          placeholder={
            mode ? STARTERS.find((starter) => starter.mode === mode).hint : turns.length > 0 ? "Ask a follow-up…" : "Ask anything…"
          }
          value={text}
          onChange={(event) => setText(event.target.value)}
          onKeyDown={(event) => {
            if (event.key === "Enter" && !event.shiftKey && window.matchMedia("(hover: hover)").matches) {
              event.preventDefault();
              if (!busy && (text.trim() || attached)) ask(text);
            }
          }}
        />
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
          <button
            type="button"
            className="secondary tool-btn"
            aria-label="Attach a file"
            title="Attach a file"
            disabled={busy || mode === "reflect"}
            onClick={() => picker.current?.click()}
          >
            <PaperclipIcon />
          </button>
          {canRecord && (
            <button
              type="button"
              className={recording ? "secondary tool-btn recording" : "secondary tool-btn"}
              aria-label={writing ? "Writing it down" : recording ? "Stop and write it down" : "Speak and write it down"}
              title={writing ? "Writing it down…" : recording ? "Stop" : "Speak: I'll type what you say"}
              disabled={busy || writing}
              onClick={speak}
            >
              {writing ? <Spinner size={15} /> : recording ? <span className="recording-dot" /> : <WaveIcon />}
            </button>
          )}
          {canRecord && (
            <button
              type="button"
              className="secondary tool-btn voice-btn"
              aria-label="Voice conversation"
              title="Voice conversation"
              disabled={busy || recording || writing}
              onClick={openVoice}
            >
              <MicIcon />
            </button>
          )}
          <button className="primary" disabled={busy || recording || writing || (!text.trim() && !attached)}>
            <span className="btn-content">
              {busy && <Spinner size={15} />}
              <span>{busy ? "Asking…" : "Send"}</span>
            </span>
          </button>
        </div>
      </form>

      {voice && (
        <VoiceMode
          phase={recording ? "listening" : writing || busy ? "thinking" : playing ? "speaking" : "idle"}
          level={level}
          caption={error || caption}
          onTap={tapSphere}
          onClose={closeVoice}
        />
      )}
    </div>
  );
}

function Icon({ children }) {
  return (
    <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      {children}
    </svg>
  );
}

function PaperclipIcon() {
  return (
    <Icon>
      <path d="M21 11.5l-8.6 8.6a5.5 5.5 0 0 1-7.8-7.8l8.6-8.6a3.7 3.7 0 0 1 5.2 5.2l-8.6 8.6a1.8 1.8 0 0 1-2.6-2.6l7.9-7.9" />
    </Icon>
  );
}

function WaveIcon() {
  return (
    <Icon>
      <path d="M4 10v4M8 6v12M12 3v18M16 7v10M20 10v4" />
    </Icon>
  );
}

function MicIcon() {
  return (
    <Icon>
      <rect x="9" y="2.5" width="6" height="12" rx="3" />
      <path d="M5 11a7 7 0 0 0 14 0M12 18v3.5" />
    </Icon>
  );
}
