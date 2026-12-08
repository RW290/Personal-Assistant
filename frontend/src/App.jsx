import { useCallback, useEffect, useState } from "react";
import { api } from "./api.js";
import Activity from "./Activity.jsx";
import Approvals from "./Approvals.jsx";
import Ask from "./Ask.jsx";
import { LoadingState } from "./Loading.jsx";
import Memory from "./Memory.jsx";
import SignIn from "./SignIn.jsx";

function ApprovalsIcon() {
  return (
    <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.9" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <path d="M9 11l3 3L22 4" />
      <path d="M21 12v7a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h11" />
    </svg>
  );
}

function AskIcon() {
  return (
    <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.9" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z" />
    </svg>
  );
}

function ActivityIcon() {
  return (
    <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.9" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <circle cx="12" cy="12" r="9" />
      <polyline points="12 7 12 12 15.5 14" />
    </svg>
  );
}

function MemoryIcon() {
  return (
    <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.9" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <path d="M12 2l2.4 4.9 5.4.8-3.9 3.8.9 5.4L12 14.4 7.2 16.9l.9-5.4-3.9-3.8 5.4-.8z" />
      <path d="M8 21h8" />
    </svg>
  );
}

const SCREENS = [
  { id: "approvals", label: "Approvals", Icon: ApprovalsIcon },
  { id: "ask", label: "Ask", Icon: AskIcon },
  { id: "activity", label: "Activity", Icon: ActivityIcon },
  { id: "memory", label: "Memory", Icon: MemoryIcon },
];

function screenFromLink() {
  const asked = new URLSearchParams(window.location.search).get("screen");
  return SCREENS.some((item) => item.id === asked) ? asked : "approvals";
}

export default function App() {
  // null while checking with the server, then true or false
  const [signedIn, setSignedIn] = useState(null);
  const [screen, setScreen] = useState(screenFromLink);
  const [turns, setTurns] = useState([]);
  const signedOut = useCallback(() => setSignedIn(false), []);

  useEffect(() => {
    api
      .me()
      .then(() => setSignedIn(true))
      .catch(() => setSignedIn(false));
  }, []);

  async function signOut() {
    await api.signOut().catch(() => {});
    setTurns([]);
    signedOut();
  }

  if (signedIn === null) {
    return (
      <main className="center">
        <LoadingState label="Loading…" />
      </main>
    );
  }
  if (!signedIn) return <SignIn onSignedIn={() => setSignedIn(true)} />;

  return (
    <div className="page">
      <header className="app-header">
        <h1 className="app-title">{SCREENS.find((item) => item.id === screen).label}</h1>
        <div className="header-actions">
          <button className="ghost-btn" onClick={signOut}>
            Sign out
          </button>
        </div>
      </header>

      <main>
        {screen === "approvals" && <Approvals onSignedOut={signedOut} />}
        {screen === "ask" && (
          <Ask turns={turns} setTurns={setTurns} onSignedOut={signedOut} onReview={() => setScreen("approvals")} />
        )}
        {screen === "activity" && <Activity onSignedOut={signedOut} />}
        {screen === "memory" && <Memory onSignedOut={signedOut} />}
      </main>

      <nav className="nav" aria-label="Primary">
        <div className="nav-inner">
          {SCREENS.map(({ id, label, Icon }) => (
            <button key={id} className={screen === id ? "active" : ""} onClick={() => setScreen(id)}>
              <Icon />
              <span>{label}</span>
            </button>
          ))}
        </div>
      </nav>
    </div>
  );
}
