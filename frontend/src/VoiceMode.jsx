import { useEffect, useRef } from "react";

const POINTS = 900;
const WORDS = {
  listening: "Listening…",
  thinking: "Thinking…",
  speaking: "",
  idle: "Tap the sphere to talk",
};

function shell() {
  const golden = Math.PI * (3 - Math.sqrt(5));
  return Array.from({ length: POINTS }, (_, i) => {
    const y = 1 - (i / (POINTS - 1)) * 2;
    const ring = Math.sqrt(1 - y * y);
    const turn = golden * i;
    return { x: Math.cos(turn) * ring, y, z: Math.sin(turn) * ring, seed: Math.random() * Math.PI * 2 };
  });
}

export default function VoiceMode({ phase, level, caption, onTap, onClose }) {
  const canvas = useRef(null);
  const phaseRef = useRef(phase);
  phaseRef.current = phase;

  useEffect(() => {
    const element = canvas.current;
    const context = element.getContext("2d");
    const points = shell();
    let frame = 0;
    let smooth = 0;
    let spin = 0;
    let size = 0;

    function fit() {
      const ratio = window.devicePixelRatio || 1;
      size = Math.min(window.innerWidth, window.innerHeight * 0.62, 520);
      element.width = size * ratio;
      element.height = size * ratio;
      element.style.width = `${size}px`;
      element.style.height = `${size}px`;
      context.setTransform(ratio, 0, 0, ratio, 0, 0);
    }
    fit();
    window.addEventListener("resize", fit);

    function draw(time) {
      const now = phaseRef.current;
      const heard = now === "listening" || now === "speaking" ? level() : 0;
      const breathing = now === "thinking" ? 0.06 + 0.05 * Math.sin(time / 380) : 0;
      smooth += (Math.max(heard, breathing) - smooth) * 0.18;
      spin += now === "thinking" ? 0.012 : 0.004 + smooth * 0.02;

      const middle = size / 2;
      const radius = size * 0.3 * (1 + smooth * 0.22);
      context.clearRect(0, 0, size, size);

      const halo = context.createRadialGradient(middle, middle, radius * 0.2, middle, middle, radius * 1.6);
      halo.addColorStop(0, `rgba(185, 195, 245, ${0.16 + smooth * 0.3})`);
      halo.addColorStop(0.55, "rgba(205, 184, 245, 0.07)");
      halo.addColorStop(1, "rgba(185, 195, 245, 0)");
      context.fillStyle = halo;
      context.fillRect(0, 0, size, size);

      const cos = Math.cos(spin);
      const sin = Math.sin(spin);
      const tilt = 0.35;
      for (const point of points) {
        const ripple = 1 + smooth * 0.35 * Math.sin(point.seed + time / 160 + point.y * 6);
        let x = point.x * cos - point.z * sin;
        let z = point.x * sin + point.z * cos;
        const y = point.y * Math.cos(tilt) - z * Math.sin(tilt);
        z = point.y * Math.sin(tilt) + z * Math.cos(tilt);
        x *= ripple;
        const depth = (z + 1.6) / 2.6;
        const hue = 230 + 40 * point.y + 30 * smooth;
        context.fillStyle = `hsla(${hue}, 80%, ${72 + depth * 14}%, ${0.18 + depth * 0.7})`;
        const dot = 0.6 + depth * 1.5;
        context.beginPath();
        context.arc(middle + x * radius, middle + y * radius * ripple, dot, 0, Math.PI * 2);
        context.fill();
      }
      frame = requestAnimationFrame(draw);
    }
    frame = requestAnimationFrame(draw);
    return () => {
      cancelAnimationFrame(frame);
      window.removeEventListener("resize", fit);
    };
  }, [level]);

  return (
    <div className="voice-mode" role="dialog" aria-label="Voice mode">
      <button type="button" className="voice-close" aria-label="Close voice mode" onClick={onClose}>
        ×
      </button>
      <button type="button" className="voice-sphere" aria-label={phase === "listening" ? "Done talking" : "Talk"} onClick={onTap}>
        <canvas ref={canvas} />
      </button>
      <p className="voice-state">{WORDS[phase]}</p>
      {caption && <p className="voice-caption">{caption}</p>}
    </div>
  );
}
