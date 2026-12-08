import { useCallback, useEffect, useState } from "react";
import { api } from "./api.js";
import Activity from "./Activity.jsx";
import Approvals from "./Approvals.jsx";
import Ask from "./Ask.jsx";
import SignIn from "./SignIn.jsx";

const SCREENS = [
  { id: "approvals", label: "Approvals" },
  { id: "ask", label: "Ask" },
  { id: "activity", label: "Activity" },
];

export default function App() {
  // null while checking with the server, then true or false
  const [signedIn, setSignedIn] = useState(null);
  const [screen, setScreen] = useState("approvals");
  const signedOut = useCallback(() => setSignedIn(false), []);

  useEffect(() => {
    api
      .me()
      .then(() => setSignedIn(true))
      .catch(() => setSignedIn(false));
  }, []);

  async function signOut() {
    await api.signOut().catch(() => {});
    signedOut();
  }

  if (signedIn === null) return <main className="center muted">Loading…</main>;
  if (!signedIn) return <SignIn onSignedIn={() => setSignedIn(true)} />;

  return (
    <div className="page">
      <header>
        <h1>{SCREENS.find((item) => item.id === screen).label}</h1>
        <button className="link" onClick={signOut}>
          Sign out
        </button>
      </header>

      {screen === "approvals" && <Approvals onSignedOut={signedOut} />}
      {screen === "ask" && <Ask onSignedOut={signedOut} onReview={() => setScreen("approvals")} />}
      {screen === "activity" && <Activity onSignedOut={signedOut} />}

      <nav className="nav">
        {SCREENS.map((item) => (
          <button key={item.id} className={screen === item.id ? "active" : ""} onClick={() => setScreen(item.id)}>
            {item.label}
          </button>
        ))}
      </nav>
    </div>
  );
}
