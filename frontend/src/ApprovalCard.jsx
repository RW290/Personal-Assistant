import { useState } from "react";
import { when } from "./when.js";

const STATUS_WORDS = { approved: "Approved", rejected: "Rejected", done: "Done", failed: "Didn't work" };

export default function ApprovalCard({ item, onDecide }) {
  const [busy, setBusy] = useState(false);

  async function decide(approve) {
    setBusy(true);
    await onDecide(item, approve);
    setBusy(false);
  }

  return (
    <article className="card">
      <p className="meta">
        {when(item.created_at)}
        {item.status !== "pending" && (
          <span className={`status ${item.status}`}>{STATUS_WORDS[item.status]}</span>
        )}
      </p>

      <h3>You asked</h3>
      <p>“{item.request}”</p>

      <h3>Proposed</h3>
      <p className="proposal">{item.summary}</p>

      <h3>Affects</h3>
      <p>{item.service}</p>

      {item.result && <p className={item.status === "failed" ? "error" : "result"}>{item.result}</p>}

      {item.status === "pending" && (
        <div className="actions">
          <button className="secondary" disabled={busy} onClick={() => decide(false)}>
            Reject
          </button>
          <button className="primary" disabled={busy} onClick={() => decide(true)}>
            Approve
          </button>
        </div>
      )}
    </article>
  );
}
