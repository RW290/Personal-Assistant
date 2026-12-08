import { useState } from "react";
import { Spinner } from "./Loading.jsx";
import { when } from "./when.js";

const STATUS_WORDS = {
  pending: "Waiting",
  approved: "Approved",
  rejected: "Rejected",
  done: "Done",
  failed: "Didn't work",
};

const KIND_WORDS = {
  add: "Add",
  change: "Change",
  delete: "Delete",
  remember: "Remember",
  forget: "Forget",
};

export default function ApprovalCard({ item, onDecide }) {
  const [busyAction, setBusyAction] = useState(null); // "approve" | "reject" | null

  async function decide(approve) {
    setBusyAction(approve ? "approve" : "reject");
    await onDecide(item, approve);
    setBusyAction(null);
  }

  return (
    <article className={`card approval ${item.kind}`}>
      <div className="meta">
        <span className="meta-left">
          <span className="kind-pill">{KIND_WORDS[item.kind]}</span>
          <span>{when(item.created_at)}</span>
        </span>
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
          <button className="secondary" disabled={busyAction !== null} onClick={() => decide(false)}>
            <span className="btn-content">
              {busyAction === "reject" && <Spinner size={15} />}
              <span>{busyAction === "reject" ? "Rejecting…" : "Reject"}</span>
            </span>
          </button>
          <button className="primary" disabled={busyAction !== null} onClick={() => decide(true)}>
            <span className="btn-content">
              {busyAction === "approve" && <Spinner size={15} />}
              <span>{busyAction === "approve" ? "Approving…" : "Approve"}</span>
            </span>
          </button>
        </div>
      )}
    </article>
  );
}
