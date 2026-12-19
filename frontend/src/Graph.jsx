import { useEffect, useRef, useState } from "react";

const COLORS = { me: "#d8f6ff", person: "#8fdcef", memory: "#b9b4ec", note: "#efc9a8", locked: "#4a5a70" };
const STARS = { me: [16, 0.9], person: [10, 0.75], memory: [7, 0.75], note: [7, 0.75], locked: [4, 0.35] };
const SIZES = { me: 1.4, person: 0.7, memory: 0.3, note: 0.3, locked: 0.2 };

function shorten(text, most = 60) {
  return text.length > most ? `${text.slice(0, most - 1)}…` : text;
}

export function graphFrom(people, memories) {
  const nodes = [{ id: "me", kind: "me", name: "You", detail: "" }];
  const links = [];
  const byName = {};
  for (const person of people.people) {
    const id = `person-${person.id}`;
    byName[person.name] = id;
    nodes.push({ id, kind: "person", name: person.name, detail: person.relation });
    links.push({ source: "me", target: id, label: person.relation });
  }
  for (const link of people.links) {
    const [a, b] = link.names.map((name) => byName[name]);
    if (a && b) links.push({ source: a, target: b, label: link.relation, between: true });
  }
  for (const note of people.notes) {
    const owner = byName[note.name];
    if (!owner) continue;
    const locked = note.text === null;
    const id = `note-${note.id}`;
    nodes.push({
      id,
      kind: locked ? "locked" : "note",
      name: locked ? "A private note, locked" : shorten(note.text),
      detail: locked ? "Unlock with Face ID to read it" : note.text,
    });
    links.push({ source: owner, target: id });
  }
  for (const memory of memories) {
    const id = `memory-${memory.id}`;
    nodes.push({ id, kind: "memory", name: shorten(memory.text), detail: memory.text });
    links.push({ source: "me", target: id });
  }
  return { nodes, links };
}

function starTexture(THREE) {
  const canvas = document.createElement("canvas");
  canvas.width = canvas.height = 128;
  const paint = canvas.getContext("2d");
  const halo = paint.createRadialGradient(64, 64, 0, 64, 64, 64);
  halo.addColorStop(0, "rgba(255,255,255,1)");
  halo.addColorStop(0.08, "rgba(255,255,255,0.85)");
  halo.addColorStop(0.25, "rgba(255,255,255,0.22)");
  halo.addColorStop(1, "rgba(255,255,255,0)");
  paint.fillStyle = halo;
  paint.fillRect(0, 0, 128, 128);
  paint.globalCompositeOperation = "lighter";
  for (const [w, h] of [[64, 2], [2, 64]]) {
    const ray = paint.createRadialGradient(64, 64, 0, 64, 64, 40);
    ray.addColorStop(0, "rgba(255,255,255,0.5)");
    ray.addColorStop(1, "rgba(255,255,255,0)");
    paint.fillStyle = ray;
    paint.fillRect(64 - w / 2, 64 - h / 2, w, h);
  }
  const texture = new THREE.CanvasTexture(canvas);
  texture.colorSpace = THREE.SRGBColorSpace;
  return texture;
}

function hologram(THREE) {
  const shell = new THREE.IcosahedronGeometry(120, 4);
  const group = new THREE.Group();
  group.add(new THREE.LineSegments(
    new THREE.WireframeGeometry(shell),
    new THREE.LineBasicMaterial({ color: 0x5fc8e0, transparent: true, opacity: 0.05, depthWrite: false })
  ));
  group.add(new THREE.Points(
    shell,
    new THREE.PointsMaterial({ color: 0x9fe6f5, size: 1.4, transparent: true, opacity: 0.35, depthWrite: false })
  ));
  return group;
}

export function only(data, kinds) {
  const nodes = data.nodes.filter((node) => node.kind === "me" || kinds.has(node.kind === "locked" ? "note" : node.kind));
  const kept = new Set(nodes.map((node) => node.id));
  return { nodes, links: data.links.filter((link) => kept.has(link.source) && kept.has(link.target)) };
}

const KINDS = [
  ["person", "people"],
  ["memory", "memories"],
  ["note", "notes"],
];

export default function Graph({ people, memories, onClose }) {
  const holder = useRef(null);
  const drawn = useRef(null);
  const [kinds, setKinds] = useState(() => new Set(["person", "memory", "note"]));
  const [picked, setPicked] = useState(null);
  const [problem, setProblem] = useState("");

  useEffect(() => {
    let graph;
    let gone = false;
    (async () => {
      try {
        const [{ default: ForceGraph3D }, { UnrealBloomPass }, THREE, { default: SpriteText }] = await Promise.all([
          import("3d-force-graph"),
          import("three/examples/jsm/postprocessing/UnrealBloomPass.js"),
          import("three"),
          import("three-spritetext"),
        ]);
        if (gone || !holder.current) return;
        const glow = starTexture(THREE);
        graph = new ForceGraph3D(holder.current)
          .backgroundColor("#070b14")
          .showNavInfo(false)
          .width(holder.current.clientWidth)
          .height(holder.current.clientHeight)
          .graphData(graphFrom(people, memories))
          .nodeLabel((node) => node.name)
          .nodeColor((node) => COLORS[node.kind])
          .nodeVal((node) => SIZES[node.kind])
          .nodeThreeObjectExtend(false)
          .nodeThreeObject((node) => {
            const group = new THREE.Group();
            const star = new THREE.Sprite(new THREE.SpriteMaterial({
              map: glow,
              color: COLORS[node.kind],
              transparent: true,
              opacity: STARS[node.kind][1],
              blending: THREE.AdditiveBlending,
              depthWrite: false,
            }));
            star.scale.set(STARS[node.kind][0], STARS[node.kind][0], 1);
            group.add(star);
            if (node.kind === "person" || node.kind === "me") {
              const label = new SpriteText(node.name, node.kind === "me" ? 3.2 : 2.4, "rgba(170, 228, 242, 0.7)");
              label.fontFace = "system-ui, -apple-system, sans-serif";
              label.position.y = node.kind === "me" ? 7 : 5;
              label.material.depthWrite = false;
              group.add(label);
            }
            return group;
          })
          .linkColor((link) => (link.between ? "#7fd6ea" : "#4f8fa3"))
          .linkOpacity(0.28)
          .linkWidth(0)
          .linkDirectionalParticles((link) => (link.between ? 2 : 0))
          .linkDirectionalParticleWidth(0.6)
          .linkDirectionalParticleColor(() => "#bdf1ff")
          .linkDirectionalParticleSpeed(0.003)
          .linkLabel((link) => link.label || "")
          .onNodeClick((node) => {
            setPicked(node);
            const distance = 60;
            const ratio = 1 + distance / Math.max(1, Math.hypot(node.x, node.y, node.z));
            graph.cameraPosition({ x: node.x * ratio, y: node.y * ratio, z: node.z * ratio }, node, 1200);
          });
        graph.postProcessingComposer().addPass(new UnrealBloomPass(new THREE.Vector2(256, 256), 0.45, 0.3, 0.4));
        graph.d3Force("link").distance((link) => (link.between ? 45 : link.source.kind === "me" ? 70 : 30));
        graph.d3Force("charge").strength(-90);
        graph.controls().autoRotate = true;
        graph.controls().addEventListener("start", () => {
          graph.controls().autoRotate = false;
        });
        graph.controls().autoRotateSpeed = 0.35;
        graph.scene().add(hologram(THREE));
        drawn.current = graph;
      } catch (e) {
        if (!gone) setProblem("The 3D graph couldn't load on this device. Everything is still listed on the Memory screen.");
      }
    })();
    return () => {
      gone = true;
      drawn.current = null;
      graph?._destructor();
    };
  }, [people, memories]);

  useEffect(() => {
    drawn.current?.graphData(only(graphFrom(people, memories), kinds));
  }, [kinds, people, memories]);

  function recenter() {
    setPicked(null);
    drawn.current?.cameraPosition({ x: 0, y: 0, z: 220 }, { x: 0, y: 0, z: 0 }, 900);
  }

  function flip(kind) {
    setKinds((shown) => {
      const next = new Set(shown);
      if (next.has(kind)) next.delete(kind);
      else next.add(kind);
      return next;
    });
  }

  return (
    <div className="graph-overlay">
      <div className="graph-canvas" ref={holder} />
      <div className="graph-top">
        <span>Everything it knows, all at once</span>
        <span className="graph-actions">
          <button className="ghost-btn graph-close" onClick={recenter}>
            Recenter
          </button>
          <button className="ghost-btn graph-close" onClick={onClose}>
            Close
          </button>
        </span>
      </div>
      {problem && <p className="error-banner graph-problem">{problem}</p>}
      {!problem && !picked && (
        <p className="graph-hint">Drag to turn · pinch to zoom · two fingers to move · tap a star</p>
      )}
      {picked && (
        <div className="graph-picked" onClick={() => setPicked(null)}>
          <strong>{picked.kind === "me" ? "You" : picked.kind === "person" ? picked.name : picked.kind === "memory" ? "Memory" : "Private note"}</strong>
          {picked.detail && <p>{picked.detail}</p>}
        </div>
      )}
      <div className="graph-legend">
        {KINDS.map(([kind, label]) => (
          <button
            key={kind}
            className={kinds.has(kind) ? "graph-chip" : "graph-chip off"}
            style={{ color: COLORS[kind] }}
            onClick={() => flip(kind)}
          >
            ● {label}
          </button>
        ))}
      </div>
    </div>
  );
}
