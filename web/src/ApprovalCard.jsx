import { useState } from "react";
import { when } from "./when.js";

const STATUS_WORDS = {
  pending: "Waiting",
  approved: "Approved",
  rejected: "Rejected",
  done: "Done",
  failed: "Didn't work",
};

export default function ApprovalCard({ item, onDecide }) {
  const [busy, setBusy] = useState(false);

  async function decide(approve) {
    setBusy(true);
    await onDecide(item, approve);
    setBusy(false);
  }

  return (
    <article className="card">
      <div className="meta">
        <span>{when(item.created_at)}</span>
        <span className={`badge ${item.status}`}>{STATUS_WORDS[item.status]}</span>
      </div>

      <div className="proposal-box">
        <h3 className="section-label">Proposed</h3>
        <p className="proposal">{item.summary}</p>
      </div>

      <h3 className="section-label">You asked</h3>
      <p className="quote">“{item.request}”</p>

      <div className="detail-row">
        <h3 className="section-label">Affects</h3>
        <span className="service-pill">{item.service}</span>
      </div>

      {item.result && (
        <p className={`result-banner ${item.status === "failed" ? "failed" : "ok"}`}>{item.result}</p>
      )}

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
