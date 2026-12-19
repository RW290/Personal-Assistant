import { useCallback, useEffect, useState } from "react";
import { api, SignedOutError } from "./api.js";
import Activity from "./Activity.jsx";
import Approvals from "./Approvals.jsx";
import Ask from "./Ask.jsx";
import { LoadingState } from "./Loading.jsx";
import Memory from "./Memory.jsx";
import { pushState, turnOffPush, turnOnPush } from "./push.js";
import SignIn from "./SignIn.jsx";

function ApprovalsIcon() {
  return (
    <svg width="19" height="19" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <path d="M9 11l3 3L22 4" />
      <path d="M21 12v7a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h11" />
    </svg>
  );
}

function AskIcon() {
  return (
    <svg width="19" height="19" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <path d="M21 15a2 2 0 0 1-2 2H7l-4 4V5a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2z" />
    </svg>
  );
}

function ActivityIcon() {
  return (
    <svg width="19" height="19" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <circle cx="12" cy="12" r="9" />
      <polyline points="12 7 12 12 15.5 14" />
    </svg>
  );
}

function MemoryIcon() {
  return (
    <svg width="19" height="19" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <path d="M12 2l2.4 4.9 5.4.8-3.9 3.8.9 5.4L12 14.4 7.2 16.9l.9-5.4-3.9-3.8 5.4-.8z" />
      <path d="M8 21h8" />
    </svg>
  );
}

function BrandIcon() {
  return (
    <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <path d="M12 22s8-4 8-10V5l-8-3-8 3v7c0 6 8 10 8 10z" />
      <path d="M9 12l2 2 4-4" />
    </svg>
  );
}

function BellIcon() {
  return (
    <svg width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.75" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <path d="M6 9a6 6 0 0 1 12 0c0 6 2.5 7.5 2.5 7.5h-17S6 15 6 9" />
      <path d="M10.3 20a1.9 1.9 0 0 0 3.4 0" />
    </svg>
  );
}

function SlidersIcon() {
  return (
    <svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.75" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <line x1="4" y1="6" x2="20" y2="6" />
      <line x1="4" y1="12" x2="20" y2="12" />
      <line x1="4" y1="18" x2="20" y2="18" />
      <circle cx="9" cy="6" r="2" fill="var(--card)" />
      <circle cx="15" cy="12" r="2" fill="var(--card)" />
      <circle cx="11" cy="18" r="2" fill="var(--card)" />
    </svg>
  );
}

function PlusIcon() {
  return (
    <svg width="15" height="15" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.1" strokeLinecap="round" aria-hidden="true">
      <path d="M12 5v14M5 12h14" />
    </svg>
  );
}

function TrashIcon() {
  return (
    <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.9" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      <path d="M3 6h18" />
      <path d="M8 6V4a1 1 0 0 1 1-1h6a1 1 0 0 1 1 1v2" />
      <path d="M19 6l-1 14a2 2 0 0 1-2 2H8a2 2 0 0 1-2-2L5 6" />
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
  blocked: "Notifications off in Settings",
  unsupported: "Add to Home Screen for alerts",
  working: "Turning on…",
};

export default function App() {
  // null while checking with the server, then true or false
  const [signedIn, setSignedIn] = useState(null);
  const [screen, setScreen] = useState(screenFromLink);
  const [turns, setTurns] = useState([]);
  const [conversations, setConversations] = useState([]);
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

  const loadConversations = useCallback(() => {
    api
      .conversations()
      .then(setConversations)
      .catch((e) => {
        if (e instanceof SignedOutError) signedOut();
      });
  }, [signedOut]);

  const loadControls = useCallback(() => {
    pushState().then(setNotifications).catch(() => setNotifications("unsupported"));
    api.safety().then(setBrakes).catch(() => setBrakes(null));
  }, []);

  useEffect(() => {
    if (!signedIn) return undefined;
    countWaiting();
    loadControls();
    loadConversations();
    const whenShown = () => {
      if (document.visibilityState === "visible") {
        countWaiting();
        loadControls();
      }
    };
    document.addEventListener("visibilitychange", whenShown);
    return () => document.removeEventListener("visibilitychange", whenShown);
  }, [signedIn, countWaiting, loadControls, loadConversations]);

  useEffect(() => {
    if (!signedIn) return;
    countWaiting();
  }, [signedIn, screen, countWaiting]);

  useEffect(() => {
    if (menuOpen) loadControls();
  }, [menuOpen, loadControls]);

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

  async function openSavedConversation(chat) {
    try {
      setTurns(await api.openConversation(chat.id));
      setScreen("ask");
      setMenuOpen(false);
    } catch (e) {
      if (e instanceof SignedOutError) signedOut();
    }
  }

  async function deleteSavedConversation(chat) {
    try {
      await api.deleteConversation(chat.id);
      setConversations((shown) => shown.filter((item) => item.id !== chat.id));
      if (turns.length && (await api.conversation()).length === 0) setTurns([]);
    } catch (e) {
      if (e instanceof SignedOutError) signedOut();
    }
  }

  async function startNewConversation() {
    try {
      await api.newConversation();
      setTurns([]);
      setScreen("ask");
      loadConversations();
    } catch (e) {
      if (e instanceof SignedOutError) signedOut();
    }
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
    setConversations([]);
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

  const activeScreen = SCREENS.find((item) => item.id === screen);

  const controlsBlock = (
    <div className="controls-stack">
      {brakes && (
        <div className="safety-block">
          <button
            className={brakes.writes ? "control-row on" : "control-row off"}
            onClick={toggleWrites}
            aria-pressed={brakes.writes}
          >
            <span className="status-dot" aria-hidden="true" />
            <span>{brakes.writes ? "Changes allowed" : "Changes turned off"}</span>
          </button>
          <p className="spend-line">
            This month: <strong>${brakes.spent.toFixed(2)}</strong>
            {brakes.cap ? ` of $${brakes.cap}` : ""}
          </p>
        </div>
      )}
      <button
        className={notifications === "on" ? "control-row on" : "control-row"}
        onClick={toggleNotifications}
        disabled={notifications === "unsupported" || notifications === "blocked" || notifications === "working"}
        aria-pressed={notifications === "on"}
      >
        <BellIcon />
        <span>{PUSH_LABELS[notifications]}</span>
      </button>
      {pushProblem && <p className="menu-problem">{pushProblem}</p>}
      <button className="control-row signout" onClick={signOut}>
        <span>Sign out</span>
      </button>
    </div>
  );

  return (
    <div className="shell">
      {/* Persistent desktop sidebar — hidden on phone */}
      <aside className="sidebar" aria-label="Workspace">
        <div className="sidebar-brand">
          <span className="sidebar-mark">
            <BrandIcon />
          </span>
          <span className="sidebar-title">Assistant</span>
        </div>

        <nav className="sidebar-nav" aria-label="Primary">
          {SCREENS.map(({ id, label, Icon }) => (
            <button
              key={id}
              className={screen === id ? "sidebar-link active" : "sidebar-link"}
              onClick={() => go(id)}
            >
              <Icon />
              <span>{label}</span>
              {id === "approvals" && waiting > 0 && <span className="nav-count">{waiting}</span>}
            </button>
          ))}
        </nav>

        <div className="sidebar-history">
          <div className="sidebar-section-head">
            <span>Conversations</span>
            <button
              className="sidebar-new-btn"
              onClick={startNewConversation}
              title="New conversation"
              aria-label="New conversation"
            >
              <PlusIcon />
              <span>New</span>
            </button>
          </div>
          {conversations.length === 0 ? (
            <p className="sidebar-empty">No past conversations yet.</p>
          ) : (
            <div className="sidebar-chats">
              {conversations.slice(0, 12).map((chat) => (
                <div className="sidebar-chat-row" key={chat.id}>
                  <button className="sidebar-chat-open" onClick={() => openSavedConversation(chat)}>
                    <span className="sidebar-chat-title">{chat.title}</span>
                    <span className="sidebar-chat-meta">
                      {new Date(chat.updated).toLocaleDateString([], { month: "short", day: "numeric" })}
                      {" · "}
                      {chat.turns}
                    </span>
                  </button>
                  <button
                    className="sidebar-chat-del"
                    aria-label={`Delete ${chat.title}`}
                    title="Delete"
                    onClick={() => deleteSavedConversation(chat)}
                  >
                    <TrashIcon />
                  </button>
                </div>
              ))}
            </div>
          )}
        </div>

        <div className="sidebar-footer">{controlsBlock}</div>
      </aside>

      {/* Main workspace column */}
      <div className="workspace">
        {/* Compact top header */}
        <header className="app-header">
          <div className="app-header-inner">
            <h1 className="app-title">{activeScreen.label}</h1>
            <div className="header-actions">
              {screen === "ask" && turns.length > 0 && (
                <button className="ghost-btn desktop-only" onClick={startNewConversation}>
                  New conversation
                </button>
              )}
              <button
                className="icon-btn mobile-only"
                aria-label="Settings and controls"
                aria-expanded={menuOpen}
                onClick={() => setMenuOpen((open) => !open)}
              >
                <SlidersIcon />
              </button>
            </div>
          </div>
        </header>

        {/* Mobile secondary controls popover (Settings, Safety, Spend, Sign out) */}
        {menuOpen && (
          <>
            <div className="menu-scrim mobile-only" onClick={() => setMenuOpen(false)} />
            <div className="menu-sheet mobile-only" role="dialog" aria-label="Controls">
              {controlsBlock}
            </div>
          </>
        )}

        <main className={screen === "memory" ? "page page-wide" : "page"}>
          {screen === "approvals" && <Approvals onSignedOut={signedOut} onChanged={countWaiting} />}
          {screen === "ask" && (
            <Ask
              turns={turns}
              setTurns={setTurns}
              conversations={conversations}
              onRefreshConversations={loadConversations}
              onOpenConversation={openSavedConversation}
              onDeleteConversation={deleteSavedConversation}
              onSignedOut={signedOut}
              onReview={() => go("approvals")}
              onApprovalsChanged={countWaiting}
            />
          )}
          {screen === "activity" && <Activity onSignedOut={signedOut} />}
          {screen === "memory" && <Memory onSignedOut={signedOut} />}
        </main>
      </div>

      {/* Phone bottom tab bar — hidden on desktop */}
      <nav className="mobile-nav" aria-label="Primary">
        <div className="mobile-nav-inner">
          {SCREENS.map(({ id, label, Icon }) => (
            <button key={id} className={screen === id ? "active" : ""} onClick={() => go(id)}>
              <span className="mobile-nav-icon">
                <Icon />
                {id === "approvals" && waiting > 0 && <span className="icon-badge">{waiting}</span>}
              </span>
              <span>{label}</span>
            </button>
          ))}
        </div>
      </nav>
    </div>
  );
}
