import { useCallback, useEffect, useState } from "react";
import { api } from "./api.js";
import Activity from "./Activity.jsx";
import Approvals from "./Approvals.jsx";
import Ask from "./Ask.jsx";
import { LoadingState } from "./Loading.jsx";
import Memory from "./Memory.jsx";
import { pushState, turnOffPush, turnOnPush } from "./push.js";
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
  { id: "ask", label: "Ask", Icon: AskIcon },
  { id: "approvals", label: "Approvals", Icon: ApprovalsIcon },
  { id: "activity", label: "Activity", Icon: ActivityIcon },
  { id: "memory", label: "Memory", Icon: MemoryIcon },
];

function screenFromLink() {
  const asked = new URLSearchParams(window.location.search).get("screen");
  return SCREENS.some((item) => item.id === asked) ? asked : "ask";
}

const PUSH_LABELS = {
  on: "Notifications on",
  off: "Turn on notifications",
  blocked: "Notifications are off in Settings",
  unsupported: "Add to Home Screen for notifications",
  working: "Turning on…",
};

function BellIcon() {
  return (
    <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <path d="M6 9a6 6 0 0 1 12 0c0 6 2.5 7.5 2.5 7.5h-17S6 15 6 9" />
      <path d="M10.3 20a1.9 1.9 0 0 0 3.4 0" />
    </svg>
  );
}

function MenuIcon() {
  return (
    <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" aria-hidden="true">
      <path d="M4 7h16M4 12h16M4 17h10" />
    </svg>
  );
}

export default function App() {
  // null while checking with the server, then true or false
  const [signedIn, setSignedIn] = useState(null);
  const [screen, setScreen] = useState(screenFromLink);
  const [turns, setTurns] = useState([]);
  const [menuOpen, setMenuOpen] = useState(false);
  const [waiting, setWaiting] = useState(0);
  const [notifications, setNotifications] = useState("unsupported");
  const [pushProblem, setPushProblem] = useState("");
  const [brakes, setBrakes] = useState(null);
  const signedOut = useCallback(() => setSignedIn(false), []);

  const countWaiting = useCallback(() => {
    api
      .approvals("pending")
      .then((items) => setWaiting(items.length))
      .catch(() => {});
  }, []);

  useEffect(() => {
    if (!signedIn) return undefined;
    countWaiting();
    const whenShown = () => document.visibilityState === "visible" && countWaiting();
    document.addEventListener("visibilitychange", whenShown);
    return () => document.removeEventListener("visibilitychange", whenShown);
  }, [signedIn, screen, countWaiting]);

  useEffect(() => {
    if (!menuOpen) return;
    pushState().then(setNotifications).catch(() => setNotifications("unsupported"));
    api.safety().then(setBrakes).catch(() => setBrakes(null));
  }, [menuOpen]);

  async function toggleWrites() {
    if (!brakes) return;
    setBrakes(await api.setWrites(!brakes.writes).catch(() => brakes));
  }

  async function toggleNotifications() {
    setPushProblem("");
    const was = notifications;
    setNotifications("working");
    try {
      setNotifications(was === "on" ? await turnOffPush() : await turnOnPush());
    } catch (error) {
      setNotifications(was);
      setPushProblem(error.message);
    }
  }

  function go(id) {
    setScreen(id);
    setMenuOpen(false);
  }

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
        <button className="icon-btn" aria-label="Menu" aria-expanded={menuOpen} onClick={() => setMenuOpen((open) => !open)}>
          <MenuIcon />
        </button>
        <h1 className="app-title">{SCREENS.find((item) => item.id === screen).label}</h1>
        <button
          className={screen === "approvals" ? "icon-btn active" : "icon-btn"}
          aria-label={`Approvals, ${waiting} waiting`}
          onClick={() => go(screen === "approvals" ? "ask" : "approvals")}
        >
          <ApprovalsIcon />
          {waiting > 0 && <span className="badge">{waiting}</span>}
        </button>
      </header>

      {menuOpen && (
        <>
          <div className="menu-scrim" onClick={() => setMenuOpen(false)} />
          <nav className="menu-sheet" aria-label="Menu">
            {SCREENS.map(({ id, label, Icon }) => (
              <button key={id} className={screen === id ? "active" : ""} onClick={() => go(id)}>
                <Icon />
                <span>{label}</span>
                {id === "approvals" && waiting > 0 && <span className="badge inline">{waiting}</span>}
              </button>
            ))}
            <button
              className={notifications === "on" ? "menu-notify on" : "menu-notify"}
              onClick={toggleNotifications}
              disabled={notifications === "unsupported" || notifications === "blocked" || notifications === "working"}
              aria-pressed={notifications === "on"}
            >
              <BellIcon />
              <span>{PUSH_LABELS[notifications]}</span>
            </button>
            {pushProblem && <p className="menu-problem">{pushProblem}</p>}
            {brakes && (
              <>
                <button
                  className={brakes.writes ? "menu-notify on" : "menu-notify off"}
                  onClick={toggleWrites}
                  aria-pressed={brakes.writes}
                >
                  <span>{brakes.writes ? "Changes allowed" : "Changes turned off"}</span>
                </button>
                <p className="menu-spend">
                  This month: ${brakes.spent.toFixed(2)}
                  {brakes.cap ? ` of $${brakes.cap}` : ""}
                </p>
              </>
            )}
            <button className="menu-signout" onClick={signOut}>
              <span>Sign out</span>
            </button>
          </nav>
        </>
      )}

      <main>
        {screen === "approvals" && <Approvals onSignedOut={signedOut} onChanged={countWaiting} />}
        {screen === "ask" && (
          <Ask
            turns={turns}
            setTurns={setTurns}
            onSignedOut={signedOut}
            onReview={() => go("approvals")}
            onApprovalsChanged={countWaiting}
          />
        )}
        {screen === "activity" && <Activity onSignedOut={signedOut} />}
        {screen === "memory" && <Memory onSignedOut={signedOut} />}
      </main>
    </div>
  );
}
