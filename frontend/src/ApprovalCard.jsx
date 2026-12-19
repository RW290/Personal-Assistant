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
  draft: "Draft",
  text: "Text",
};

function mailLink(draft) {
  const fields = `subject=${encodeURIComponent(draft.subject)}&body=${encodeURIComponent(draft.body)}`;
  return `mailto:${draft.to.map(encodeURIComponent).join(",")}?${fields}`;
}

function textLink(draft) {
  return `sms:${draft.to_phone || ""}&body=${encodeURIComponent(draft.text)}`;
}

function TextPreview({ draft }) {
  return (
    <div className="draft">
      <p className="draft-line"><span>To</span> {draft.to_name}{draft.to_phone ? ` (${draft.to_phone})` : ", you pick the contact"}</p>
      <pre className="draft-body">{draft.text}</pre>
    </div>
  );
}

function DraftPreview({ draft }) {
  return (
    <div className="draft">
      <p className="draft-line"><span>To</span> {draft.to.join(", ")}</p>
      <p className="draft-line"><span>Subject</span> {draft.subject}</p>
      <pre className="draft-body">{draft.body}</pre>
    </div>
  );
}

export default function ApprovalCard({ item, onDecide }) {
  const [busyAction, setBusyAction] = useState(null); // "approve" | "reject" | null

  async function decide(approve) {
    setBusyAction(approve ? "approve" : "reject");
    await onDecide(item, approve);
    setBusyAction(null);
  }

  const isText = item.kind === "text";
  const isDraft = item.kind === "draft" || isText;
  const app = isText ? "Messages" : "Mail";

  function openDraft() {
    window.location.href = isText ? textLink(item.arguments) : mailLink(item.arguments);
    if (item.status === "pending") decide(true);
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
        <p className="proposal">{isText ? "A text for you to send" : isDraft ? "An email for you to send" : item.summary}</p>
        {isText ? <TextPreview draft={item.arguments} /> : isDraft && <DraftPreview draft={item.arguments} />}
        {item.arguments?.sealed && (
          <p className="draft-body">{item.preview ?? "Encrypted. Unlock on the Memory screen to read it here."}</p>
        )}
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

      {isDraft && item.status === "done" && (
        <div className="actions">
          <button className="secondary" onClick={openDraft}>Open in {app} again</button>
        </div>
      )}

      {item.status === "pending" && (
        <div className="actions">
          <button className="secondary" disabled={busyAction !== null} onClick={() => decide(false)}>
            <span className="btn-content">
              {busyAction === "reject" && <Spinner size={15} />}
              <span>{busyAction === "reject" ? "Rejecting…" : "Reject"}</span>
            </span>
          </button>
          <button className="primary" disabled={busyAction !== null} onClick={isDraft ? openDraft : () => decide(true)}>
            <span className="btn-content">
              {busyAction === "approve" && <Spinner size={15} />}
              <span>{busyAction === "approve" ? (isDraft ? "Opening…" : "Approving…") : isDraft ? `Open in ${app}` : "Approve"}</span>
            </span>
          </button>
        </div>
      )}
    </article>
  );
}
