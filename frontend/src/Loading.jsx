import { useEffect, useState } from "react";

export function Spinner({ size = 18, className = "" }) {
  return (
    <span
      className={`spinner ${className}`.trim()}
      style={{ width: size, height: size }}
      aria-hidden="true"
    />
  );
}

export function ProgressBar({ label }) {
  return (
    <div className="progress-wrap" role="status" aria-live="polite">
      <div className="progress-track">
        <div className="progress-fill" />
      </div>
      {label && (
        <div className="progress-label">
          <Spinner size={14} />
          <span>{label}</span>
        </div>
      )}
    </div>
  );
}

export function LoadingState({ label = "Loading…" }) {
  return (
    <div className="loading-state" role="status" aria-live="polite">
      <Spinner size={22} />
      <span>{label}</span>
    </div>
  );
}

const QUIRKY = [
  "Pondering",
  "Fiddle-faddling",
  "Noodling",
  "Rummaging",
  "Consulting the oracle",
  "Shuffling papers",
  "Connecting the dots",
  "Mulling it over",
  "Doing the thing",
  "Tidying thoughts",
  "Herding calendars",
  "Brewing an answer",
];

function useRotatingWord(running) {
  const [index, setIndex] = useState(() => Math.floor(Math.random() * QUIRKY.length));
  useEffect(() => {
    if (!running) return undefined;
    const timer = setInterval(() => setIndex((i) => (i + 1 + Math.floor(Math.random() * 3)) % QUIRKY.length), 1800);
    return () => clearInterval(timer);
  }, [running]);
  return QUIRKY[index];
}

// The real step from the server ("Checking your calendar") when there is one, with a playful word beside it.
export function PlayfulProgress({ step }) {
  const word = useRotatingWord(true);
  const main = step && step !== "Thinking" ? step : word;
  return (
    <div className="progress-wrap" role="status" aria-live="polite">
      <div className="progress-track">
        <div className="progress-fill" />
      </div>
      <div className="progress-label playful">
        <span className="playful-star" aria-hidden="true">✻</span>
        <span key={main} className="playful-word">{main}</span>
        <span className="dots" aria-hidden="true"><i>.</i><i>.</i><i>.</i></span>
        {main !== word && <span className="playful-aside">{word.toLowerCase()}</span>}
      </div>
    </div>
  );
}
