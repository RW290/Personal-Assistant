import { useEffect, useRef, useState } from "react";

const COLORS = { me: "#ffffff", person: "#7cc4ff", memory: "#b48cff", note: "#ffb86b", locked: "#5b6275" };
const SIZES = { me: 6, person: 3, memory: 1, note: 1, locked: 0.6 };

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
        graph = new ForceGraph3D(holder.current)
          .backgroundColor("#04050c")
          .showNavInfo(false)
          .width(holder.current.clientWidth)
          .height(holder.current.clientHeight)
          .graphData(graphFrom(people, memories))
          .nodeLabel((node) => node.name)
          .nodeColor((node) => COLORS[node.kind])
          .nodeVal((node) => SIZES[node.kind])
          .nodeOpacity(0.95)
          .nodeThreeObjectExtend(true)
          .nodeThreeObject((node) => {
            if (node.kind !== "person" && node.kind !== "me") return null;
            const label = new SpriteText(node.name, node.kind === "me" ? 5 : 3.5, "#e6e9f5");
            label.fontFace = "system-ui, -apple-system, sans-serif";
            label.position.y = node.kind === "me" ? 11 : 8;
            label.material.depthWrite = false;
            return label;
          })
          .nodeResolution(16)
          .linkColor((link) => (link.between ? "#7cc4ff" : "#3a4466"))
          .linkOpacity(0.5)
          .linkWidth((link) => (link.between ? 1.2 : 0.3))
          .linkDirectionalParticles((link) => (link.between ? 3 : 1))
          .linkDirectionalParticleWidth(1.2)
          .linkDirectionalParticleSpeed(0.004)
          .linkLabel((link) => link.label || "")
          .onNodeClick((node) => {
            setPicked(node);
            const distance = 60;
            const ratio = 1 + distance / Math.max(1, Math.hypot(node.x, node.y, node.z));
            graph.cameraPosition({ x: node.x * ratio, y: node.y * ratio, z: node.z * ratio }, node, 1200);
          });
        graph.postProcessingComposer().addPass(new UnrealBloomPass(new THREE.Vector2(256, 256), 1.1, 0.5, 0.1));
        graph.d3Force("link").distance((link) => (link.between ? 45 : link.source.kind === "me" ? 70 : 30));
        graph.d3Force("charge").strength(-90);
        graph.controls().autoRotate = true;
        graph.controls().autoRotateSpeed = 0.6;
        drawn.current = graph;
      } catch (e) {
        if (!gone) setProblem("The graph couldn't start on this device.");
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
        <button className="ghost-btn graph-close" onClick={onClose}>
          Close
        </button>
      </div>
      {problem && <p className="error-banner graph-problem">{problem}</p>}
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
