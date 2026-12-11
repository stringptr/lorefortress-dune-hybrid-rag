import { useEffect, useMemo, useState } from "react";
import CytoscapeGraph from "./CytoscapeGraph";

const LIMITS = [50, 100, 150, 250, 500, 10000];
const ALL_LIMIT = 10000;

const PALETTE = ["#f4cf8b", "#e5c6ff", "#e39de3", "#fff5d2", "#c9a86a", "#9e8bd0", "#d0b58f", "#b98fd6"];

function colorFor(name) {
  let hash = 0;
  for (const char of name || "?") hash = (hash * 31 + char.charCodeAt(0)) % 360;
  return PALETTE[hash % PALETTE.length];
}

export default function Graph({ seed, onSelect, onClearSeed }) {
  const [data, setData] = useState({ nodes: [], edges: [], truncated: false });
  const [status, setStatus] = useState("loading");
  const [error, setError] = useState(null);
  const [category, setCategory] = useState("");
  const [hidden, setHidden] = useState(() => new Set(["MENTIONS", "RELATED_TO"]));
  const [depth, setDepth] = useState(1);
  const [limit, setLimit] = useState(80);
  const [categories, setCategories] = useState([]);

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

  const filtered = useMemo(() => {
    const edges = data.edges.filter((edge) => !hidden.has(edge.type));
    const ids = new Set(
      edges.flatMap((edge) => [edge.source.id ?? edge.source, edge.target.id ?? edge.target]),
    );
    return { ...data, edges, nodes: data.nodes.filter((node) => ids.has(node.id)) };
  }, [data, hidden]);

  function toggleRelation(type) {
    setHidden((current) => {
      const next = new Set(current);
      if (next.has(type)) next.delete(type);
      else next.add(type);
      return next;
    });
  }

  const datasetKey = `${seed ?? ""}|${category}|${[...hidden].sort().join(",")}|${limit}|${depth}`;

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

        <div className="graph-chips">
          {relationOptions.map(([type, count]) => (
            <label key={type} className={hidden.has(type) ? "chip off" : "chip on"}>
              <input
                type="checkbox"
                checked={!hidden.has(type)}
                onChange={() => toggleRelation(type)}
              />
              {type} ({count})
            </label>
          ))}
        </div>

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
      </div>

      {status === "loading" && <p className="empty">Loading graph...</p>}
      {status === "error" && <p className="error">{error}</p>}

      {status === "done" && filtered.nodes.length === 0 && (
        <p className="empty">No entries for this filter.</p>
      )}

      {status === "done" && filtered.nodes.length > 0 && (
        <>
          <CytoscapeGraph
            nodes={filtered.nodes}
            edges={filtered.edges}
            datasetKey={datasetKey}
            nodeColor={(node) => colorFor(node.category)}
            onNodeClick={onSelect}
            ariaLabel="Map of relations between entries"
            emptyText="No entries for this filter."
          />

          <div className="graph-legend">
            {[...new Set(filtered.nodes.map((node) => node.category).filter(Boolean))]
              .slice(0, 8)
              .map((name) => (
                <span key={name}>
                  <i style={{ background: colorFor(name) }} /> {name}
                </span>
              ))}
          </div>

          <p className="map-caption">
            {filtered.nodes.length} entries, {filtered.edges.length} relations
            {data.truncated ? `, truncated from ${limit}+ entries` : ""}. Click a node to open the
            article.
          </p>
        </>
      )}
    </section>
  );
}
