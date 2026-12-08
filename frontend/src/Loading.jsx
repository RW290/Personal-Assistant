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
