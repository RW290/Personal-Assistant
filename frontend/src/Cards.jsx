import { useState } from "react";
import { when } from "./when.js";

const SHOWN_AT_FIRST = 4;
const DAY = 24 * 60 * 60 * 1000;

function clock(date) {
  return date.toLocaleTimeString([], { hour: "numeric", minute: "2-digit" });
}

function eventTime(start, end) {
  const wholeDays = start.getHours() === 0 && start.getMinutes() === 0 && (end - start) % DAY === 0;
  return wholeDays ? "All day" : `${clock(start)} to ${clock(end)}`;
}

function EventCard({ card }) {
  const start = new Date(card.start);
  const end = new Date(card.end);
  return (
    <li className="mini-card event">
      <div className="date-tile" aria-hidden="true">
        <span>{start.toLocaleDateString([], { weekday: "short" })}</span>
        <strong>{start.getDate()}</strong>
      </div>
      <div className="mini-body">
        <p className="mini-title">{card.title}</p>
        <p className="mini-meta">
          {start.toLocaleDateString([], { weekday: "short", month: "short", day: "numeric" })} · {eventTime(start, end)}
        </p>
      </div>
    </li>
  );
}

function senderName(from) {
  return from.replace(/<[^>]*>/, "").replace(/"/g, "").trim() || from;
}

function EmailCard({ card }) {
  return (
    <li className="mini-card email">
      <div className="mini-body">
        <div className="mini-row">
          <p className="mini-from">{senderName(card.from)}</p>
          <span className="service-pill">{card.account}</span>
        </div>
        <p className="mini-title">{card.subject || "(no subject)"}</p>
        <p className="mini-snippet">{card.snippet}</p>
        <p className="mini-meta">{when(card.date)}</p>
      </div>
    </li>
  );
}

export default function Cards({ cards }) {
  const [all, setAll] = useState(false);
  const shown = all ? cards : cards.slice(0, SHOWN_AT_FIRST);
  const events = cards.every((card) => card.kind === "event");
  const emails = cards.every((card) => card.kind === "email");
  return (
    <section className="looked-at">
      <h3 className="section-label">
        {events ? "From your calendar" : emails ? "From your email" : "What it looked at"}
      </h3>
      <ul className="mini-cards">
        {shown.map((card) =>
          card.kind === "event" ? (
            <EventCard key={`event-${card.id}`} card={card} />
          ) : (
            <EmailCard key={`email-${card.id}`} card={card} />
          ),
        )}
      </ul>
      {cards.length > SHOWN_AT_FIRST && (
        <button className="ghost-btn" onClick={() => setAll(!all)}>
          {all ? "Show fewer" : `Show all ${cards.length}`}
        </button>
      )}
    </section>
  );
}
