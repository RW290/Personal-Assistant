import { useEffect, useState } from "react";
import { api } from "./api.js";
import Vault from "./Vault.jsx";

// Shown under an answer that needed the Face ID lock open: unlock (or set it up) right here, then ask again.
export default function Unlock({ onAskAgain }) {
  const [status, setStatus] = useState(null);
  const [error, setError] = useState("");

  function load() {
    api.vault().then(setStatus).catch((e) => setError(e.message));
  }

  useEffect(load, []);

  if (error) return <p className="error">{error}</p>;
  if (!status) return null;
  if (status.unlocked) {
    return (
      <div className="unlock-done">
        <span>Unlocked.</span>
        <button className="primary" onClick={onAskAgain}>
          Ask again
        </button>
      </div>
    );
  }
  return (
    <div className="in-chat-unlock">
      <Vault status={status} onChanged={load} onError={(e) => setError(e.message)} />
    </div>
  );
}
