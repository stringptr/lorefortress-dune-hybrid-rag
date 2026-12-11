import { useEffect, useMemo, useRef, useState } from "react";
import {
  forceCenter,
  forceCollide,
  forceLink,
  forceManyBody,
  forceSimulation,
  forceX,
  forceY,
} from "d3-force";

const WIDTH = 960;
const HEIGHT = 600;
const LIMITS = [50, 100, 150, 250, 500, 10000];
const ALL_LIMIT = 10000;

const PALETTE = ["#f4cf8b", "#e5c6ff", "#e39de3", "#fff5d2", "#c9a86a", "#9e8bd0", "#d0b58f", "#b98fd6"];

function colorFor(name) {
  let hash = 0;
  for (const char of name || "?") hash = (hash * 31 + char.charCodeAt(0)) % 360;
  return PALETTE[hash % PALETTE.length];
}

function radius(degree) {
  return Math.min(14, 4 + Math.sqrt(degree || 0) * 1.6);
}

function layout(data) {
  if (!data.nodes.length) return { nodes: [], edges: [] };
  const nodes = data.nodes.map((node, index) => ({
    ...node,
    x: WIDTH / 2 + Math.cos(index) * 120,
    y: HEIGHT / 2 + Math.sin(index) * 120,
  }));
  const edges = data.edges.map((edge) => ({ ...edge }));
  const simulation = forceSimulation(nodes)
    .force(
      "link",
      forceLink(edges)
        .id((node) => node.id)
        .distance(55)
        .strength(0.35),
    )
    .force("charge", forceManyBody().strength(-140))
    .force("center", forceCenter(WIDTH / 2, HEIGHT / 2))
    .force("collide", forceCollide((node) => radius(node.degree) + 3))
    .force("x", forceX(WIDTH / 2).strength(0.04))
    .force("y", forceY(HEIGHT / 2).strength(0.04))
    .stop();
  const ticks = nodes.length > 250 ? 160 : 260;
  for (let i = 0; i < ticks; i += 1) simulation.tick();

  const xs = nodes.map((node) => node.x);
  const ys = nodes.map((node) => node.y);
  const minX = Math.min(...xs);
  const maxX = Math.max(...xs);
  const minY = Math.min(...ys);
  const maxY = Math.max(...ys);
  const spanX = Math.max(maxX - minX, 1);
  const spanY = Math.max(maxY - minY, 1);
  const fit = Math.min((WIDTH - 80) / spanX, (HEIGHT - 80) / spanY, 1);
  const centerX = (minX + maxX) / 2;
  const centerY = (minY + maxY) / 2;
  for (const node of nodes) {
    node.x = (node.x - centerX) * fit + WIDTH / 2;
    node.y = (node.y - centerY) * fit + HEIGHT / 2;
  }

  return { nodes, edges };
}

export default function Graph({ seed, onSelect, onClearSeed }) {
  const [data, setData] = useState({ nodes: [], edges: [], truncated: false });
  const [status, setStatus] = useState("loading");
  const [error, setError] = useState(null);
  const [category, setCategory] = useState("");
  const [relation, setRelation] = useState("");
  const [depth, setDepth] = useState(1);
  const [limit, setLimit] = useState(150);
  const [categories, setCategories] = useState([]);
  const [hover, setHover] = useState(null);
  const [view, setView] = useState({ x: 0, y: 0, k: 1 });
  const drag = useRef(null);

  useEffect(() => {
    fetch("/api/categories")
      .then((response) => (response.ok ? response.json() : []))
      .then((body) => setCategories(Array.isArray(body) ? body : []))
      .catch(() => setCategories([]));
  }, []);

  useEffect(() => {
    let cancelled = false;
    setStatus("loading");
    setError(null);

    const params = new URLSearchParams({ depth: String(depth), limit: String(limit) });
    if (seed) params.set("seed", seed);
    if (category) params.set("category", category);

    fetch(`/api/graph?${params}`)
      .then(async (response) => {
        const body = await response.json();
        if (!response.ok) throw new Error(body.detail ?? `HTTP ${response.status}`);
        return body;
      })
      .then((body) => {
        if (cancelled) return;
        setData(body);
        setView({ x: 0, y: 0, k: 1 });
        setStatus("done");
      })
      .catch((err) => {
        if (cancelled) return;
        setError(err.message);
        setStatus("error");
      });

    return () => {
      cancelled = true;
    };
  }, [seed, depth, limit, category]);

  const relationOptions = useMemo(() => {
    const counts = new Map();
    for (const edge of data.edges) {
      counts.set(edge.type, (counts.get(edge.type) ?? 0) + 1);
    }
    return [...counts.entries()].sort(
      ([left, leftCount], [right, rightCount]) =>
        rightCount - leftCount || left.localeCompare(right),
    );
  }, [data.edges]);

  useEffect(() => {
    if (relation && !relationOptions.some(([type]) => type === relation)) {
      setRelation("");
    }
  }, [relation, relationOptions]);

  const filtered = useMemo(() => {
    if (!relation) return data;
    const edges = data.edges.filter((edge) => edge.type === relation);
    const ids = new Set(
      edges.flatMap((edge) => [edge.source.id ?? edge.source, edge.target.id ?? edge.target]),
    );
    return { ...data, edges, nodes: data.nodes.filter((node) => ids.has(node.id)) };
  }, [data, relation]);

  const graph = useMemo(() => layout(filtered), [filtered]);
  // Label all nodes only when the graph is sparse enough; otherwise labels follow hover.
  const showAllLabels = !relation && graph.nodes.length <= 80;

  const neighbours = useMemo(() => {
    if (!hover) return null;
    const ids = new Set([hover]);
    for (const edge of graph.edges) {
      const source = edge.source.id ?? edge.source;
      const target = edge.target.id ?? edge.target;
      if (source === hover) ids.add(target);
      if (target === hover) ids.add(source);
    }
    return ids;
  }, [hover, graph.edges]);

  function zoom(factor) {
    setView((current) => ({ ...current, k: Math.min(4, Math.max(0.4, current.k * factor)) }));
  }

  function startDrag(event) {
    drag.current = {
      startX: event.clientX,
      startY: event.clientY,
      x0: view.x,
      y0: view.y,
      k: view.k,
    };
  }

  function moveDrag(event) {
    if (!drag.current) return;
    const dx = event.clientX - drag.current.startX;
    const dy = event.clientY - drag.current.startY;
    setView({ x: drag.current.x0 + dx, y: drag.current.y0 + dy, k: drag.current.k });
  }

  return (
    <section className="graph">
      <div className="graph-controls">
        <label>
          Category
          <select value={category} onChange={(event) => setCategory(event.target.value)}>
            <option value="">All</option>
            {categories.map((item) => (
              <option key={item.name} value={item.name}>
                {item.name} ({item.count})
              </option>
            ))}
          </select>
        </label>

        <label>
          Relation
          <select value={relation} onChange={(event) => setRelation(event.target.value)}>
            <option value="">All</option>
            {relationOptions.map(([type, count]) => (
              <option key={type} value={type}>
                {type} ({count})
              </option>
            ))}
          </select>
        </label>

        <label>
          Entry limit
          <select value={limit} onChange={(event) => setLimit(Number(event.target.value))}>
            {LIMITS.map((value) => (
              <option key={value} value={value}>
                {value === ALL_LIMIT ? "All" : value}
              </option>
            ))}
          </select>
        </label>

        {seed && (
          <>
            <label>
              Depth
              <select value={depth} onChange={(event) => setDepth(Number(event.target.value))}>
                <option value={1}>1 hop</option>
                <option value={2}>2 hops</option>
              </select>
            </label>
            <span className="graph-seed">
              Focus: {seed}
              <button type="button" className="link" onClick={onClearSeed}>
                clear
              </button>
            </span>
          </>
        )}

        <div className="graph-zoom">
          <button type="button" onClick={() => zoom(1.25)} aria-label="Zoom in">
            +
          </button>
          <button type="button" onClick={() => zoom(0.8)} aria-label="Zoom out">
            -
          </button>
          <button type="button" onClick={() => setView({ x: 0, y: 0, k: 1 })}>
            Reset
          </button>
        </div>
      </div>

      {status === "loading" && <p className="empty">Loading graph...</p>}
      {status === "error" && <p className="error">{error}</p>}

      {status === "done" && graph.nodes.length === 0 && (
        <p className="empty">No entries for this filter.</p>
      )}

      {graph.nodes.length > 0 && (
        <>
          <svg
            className="graph-canvas"
            viewBox={`0 0 ${WIDTH} ${HEIGHT}`}
            role="img"
            aria-label="Map of relations between entries"
            onPointerDown={startDrag}
            onPointerMove={moveDrag}
            onPointerUp={() => {
              drag.current = null;
            }}
            onPointerLeave={() => {
              drag.current = null;
              setHover(null);
            }}
          >
            <g transform={`translate(${view.x} ${view.y}) scale(${view.k})`}>
              {graph.edges.map((edge, index) => {
                const source = edge.source.id ?? edge.source;
                const target = edge.target.id ?? edge.target;
                const active = !neighbours || (neighbours.has(source) && neighbours.has(target));
                return (
                  <line
                    key={`${source}:${target}:${index}`}
                    className={active ? "graph-edge" : "graph-edge dim"}
                    x1={edge.source.x}
                    y1={edge.source.y}
                    x2={edge.target.x}
                    y2={edge.target.y}
                  />
                );
              })}

              {graph.nodes.map((node) => {
                const active = !neighbours || neighbours.has(node.id);
                const color = colorFor(node.category);
                return (
                  <g
                    key={node.id}
                    className={active ? "graph-node" : "graph-node dim"}
                    onMouseEnter={() => setHover(node.id)}
                    onClick={() => onSelect(node.id)}
                  >
                    <title>{node.title}</title>
                    <circle
                      cx={node.x}
                      cy={node.y}
                      r={radius(node.degree)}
                      fill={color}
                      stroke={hover === node.id ? "var(--accent)" : "#131313"}
                    />
                    {(hover === node.id ||
                      neighbours?.has(node.id) ||
                      (showAllLabels && node.degree >= 8)) && (
                      <text x={node.x} y={node.y - radius(node.degree) - 3} textAnchor="middle">
                        {node.title.length > 28 ? `${node.title.slice(0, 26)}...` : node.title}
                      </text>
                    )}
                  </g>
                );
              })}
            </g>
          </svg>

          <div className="graph-legend">
            {[...new Set(graph.nodes.map((node) => node.category).filter(Boolean))]
              .slice(0, 8)
              .map((name) => (
                <span key={name}>
                  <i style={{ background: colorFor(name) }} /> {name}
                </span>
              ))}
          </div>

          <p className="map-caption">
            {graph.nodes.length} entries, {graph.edges.length} relations
            {data.truncated ? `, truncated from ${limit}+ entries` : ""}. Click a node to open the
            article.
          </p>
        </>
      )}
    </section>
  );
}
