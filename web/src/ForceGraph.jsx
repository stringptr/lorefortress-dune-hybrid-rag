import { useMemo, useRef, useState } from "react";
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
const CLICK_TOLERANCE = 5;
const LABEL_ZOOM = 1.8;

export function radiusFor(degree) {
  return Math.min(14, 4 + Math.sqrt(degree || 0) * 1.6);
}

function truncate(text, limit) {
  return text.length > limit ? `${text.slice(0, limit - 3)}...` : text;
}

// Static precomputed layout; interaction (drag) mutates positions afterwards.
function runLayout(nodes, edges) {
  if (!nodes.length) return { nodes: [], edges: [] };
  const simNodes = nodes.map((node, index) => ({
    ...node,
    x: WIDTH / 2 + Math.cos(index * 2.4) * 120,
    y: HEIGHT / 2 + Math.sin(index * 2.4) * 120,
  }));
  const simEdges = edges.map((edge) => ({ ...edge }));
  const simulation = forceSimulation(simNodes)
    .force(
      "link",
      forceLink(simEdges)
        .id((node) => node.id)
        .distance(85)
        .strength(0.3),
    )
    .force("charge", forceManyBody().strength(-260))
    .force("center", forceCenter(WIDTH / 2, HEIGHT / 2))
    .force("collide", forceCollide((node) => radiusFor(node.degree) + 8))
    .force("x", forceX(WIDTH / 2).strength(0.03))
    .force("y", forceY(HEIGHT / 2).strength(0.03))
    .stop();
  for (let i = 0; i < 220; i += 1) simulation.tick();

  // fit the spread into the viewport with a margin
  const xs = simNodes.map((node) => node.x);
  const ys = simNodes.map((node) => node.y);
  const minX = Math.min(...xs);
  const maxX = Math.max(...xs);
  const minY = Math.min(...ys);
  const maxY = Math.max(...ys);
  const fit = Math.min((WIDTH - 60) / Math.max(maxX - minX, 1), (HEIGHT - 60) / Math.max(maxY - minY, 1), 1);
  for (const node of simNodes) {
    node.x = (node.x - (minX + maxX) / 2) * fit + WIDTH / 2;
    node.y = (node.y - (minY + maxY) / 2) * fit + HEIGHT / 2;
  }
  return { nodes: simNodes, edges: simEdges };
}

function endPoint(edge) {
  return [edge.source.id ?? edge.source, edge.target.id ?? edge.target];
}

export default function ForceGraph({
  nodes: rawNodes,
  edges: rawEdges,
  datasetKey,
  edgeLabels = "hover", // "hover" | "always"
  nodeColor = () => "var(--accent)",
  onNodeClick,
  ariaLabel = "Relation graph",
  emptyText = "Nothing to draw.",
  caption = "Wheel = zoom · drag background = pan · drag a node = move · hover = neighbours & edge labels.",
}) {
  const svgRef = useRef(null);
  const drag = useRef(null);
  const [graph, setGraph] = useState(() => runLayout(rawNodes, rawEdges));
  const [view, setView] = useState({ x: 0, y: 0, k: 1 });
  const [hover, setHover] = useState(null);

  // re-layout only when the dataset changes, not on drag edits
  const signature = datasetKey ?? `${rawNodes.length}:${rawEdges.length}`;
  const lastInput = useRef(signature);
  if (lastInput.current !== signature) {
    lastInput.current = signature;
    setGraph(runLayout(rawNodes, rawEdges));
    setView({ x: 0, y: 0, k: 1 });
    setHover(null);
  }

  const neighbours = useMemo(() => {
    if (!hover) return null;
    const ids = new Set([hover]);
    for (const edge of graph.edges) {
      const [source, target] = endPoint(edge);
      if (source === hover) ids.add(target);
      if (target === hover) ids.add(source);
    }
    return ids;
  }, [hover, graph.edges]);

  function scaleAround(k, px, py) {
    setView((current) => ({
      k,
      x: px - ((px - current.x) * k) / current.k,
      y: py - ((py - current.y) * k) / current.k,
    }));
  }

  function onWheel(event) {
    event.preventDefault();
    const [px, py] = toSvgCoords(event);
    scaleAround(Math.min(6, Math.max(0.3, view.k * (event.deltaY < 0 ? 1.15 : 1 / 1.15))), px, py);
  }

  function zoomBy(factor) {
    // toolbar buttons have no cursor position: zoom around the viewport centre
    scaleAround(Math.min(6, Math.max(0.3, view.k * factor)), WIDTH / 2, HEIGHT / 2);
  }

  function toSvgCoords(event) {
    const rect = svgRef.current.getBoundingClientRect();
    return [
      ((event.clientX - rect.left) * WIDTH) / rect.width,
      ((event.clientY - rect.top) * HEIGHT) / rect.height,
    ];
  }

  function onPointerDownBackground(event) {
    svgRef.current.setPointerCapture(event.pointerId);
    drag.current = { mode: "pan", startX: event.clientX, startY: event.clientY, x0: view.x, y0: view.y };
  }

  function onPointerDownNode(event, node) {
    event.stopPropagation();
    svgRef.current.setPointerCapture(event.pointerId);
    const [px, py] = toSvgCoords(event);
    drag.current = {
      mode: "node",
      node,
      offsetX: px - node.x,
      offsetY: py - node.y,
      startX: event.clientX,
      startY: event.clientY,
    };
  }

  function onPointerMove(event) {
    const current = drag.current;
    if (!current) return;
    if (current.mode === "pan") {
      setView((v) => ({
        ...v,
        x: current.x0 + event.clientX - current.startX,
        y: current.y0 + event.clientY - current.startY,
      }));
      return;
    }
    const [px, py] = toSvgCoords(event);
    setGraph((g) => {
      const node = g.nodes.find((item) => item.id === current.node.id);
      if (!node) return g;
      node.x = px - current.offsetX;
      node.y = py - current.offsetY;
      return { ...g };
    });
  }

  function onPointerUp(event) {
    const current = drag.current;
    drag.current = null;
    if (
      !current ||
      current.mode !== "node" ||
      !onNodeClick ||
      Math.abs(event.clientX - current.startX) + Math.abs(event.clientY - current.startY) > CLICK_TOLERANCE
    ) {
      return;
    }
    onNodeClick(current.node.id);
  }

  const showEdgeLabels = edgeLabels === "always" || view.k >= LABEL_ZOOM || Boolean(hover);
  const showAllNodeLabels = graph.nodes.length <= 60;

  return (
    <div className="fg-wrap">
      <div className="fg-toolbar">
        <button type="button" onClick={() => zoomBy(1.25)} aria-label="Zoom in">+</button>
        <button type="button" onClick={() => zoomBy(1 / 1.25)} aria-label="Zoom out">−</button>
        <button type="button" onClick={() => setView({ x: 0, y: 0, k: 1 })}>Reset</button>
      </div>
      <svg
        ref={svgRef}
        className="graph-canvas fg-canvas"
        viewBox={`0 0 ${WIDTH} ${HEIGHT}`}
        role="img"
        aria-label={ariaLabel}
        onWheel={onWheel}
        onPointerDown={onPointerDownBackground}
        onPointerMove={onPointerMove}
        onPointerUp={onPointerUp}
        onPointerLeave={() => {
          drag.current = null;
          setHover(null);
        }}
      >
        <g transform={`translate(${view.x} ${view.y}) scale(${view.k})`}>
          {graph.edges.map((edge, index) => {
            const [source, target] = endPoint(edge);
            const active = !neighbours || (neighbours.has(source) && neighbours.has(target));
            const labelled =
              showEdgeLabels || (hover && (source === hover || target === hover));
            return (
              <g key={`${source}:${target}:${edge.type}:${index}`}>
                <line className={active ? "graph-edge" : "graph-edge dim"} x1={edge.source.x} y1={edge.source.y} x2={edge.target.x} y2={edge.target.y} />
                {labelled && (
                  <text className="fg-edge-label" x={(edge.source.x + edge.target.x) / 2} y={(edge.source.y + edge.target.y) / 2} textAnchor="middle">
                    {edge.type}
                  </text>
                )}
              </g>
            );
          })}

          {graph.nodes.map((node) => {
            const active = !neighbours || neighbours.has(node.id);
            const labelled =
              showAllNodeLabels || hover === node.id || (neighbours && neighbours.has(node.id) && neighbours.size <= 12);
            return (
              <g
                key={node.id}
                className={active ? "graph-node fg-node" : "graph-node fg-node dim"}
                onPointerDown={(event) => onPointerDownNode(event, node)}
                onMouseEnter={() => setHover(node.id)}
                onMouseLeave={() => setHover((current) => (current === node.id ? null : current))}
              >
                <title>{node.title}</title>
                <circle cx={node.x} cy={node.y} r={radiusFor(node.degree)} fill={nodeColor(node)} stroke={hover === node.id ? "var(--accent)" : "#131313"} />
                {labelled && (
                  <text className="fg-node-label" x={node.x} y={node.y - radiusFor(node.degree) - 4} textAnchor="middle">
                    {truncate(node.title, 26)}
                  </text>
                )}
              </g>
            );
          })}
        </g>
      </svg>
      {graph.nodes.length === 0 && <p className="empty">{emptyText}</p>}
      <p className="map-caption fg-hint">{caption}</p>
    </div>
  );
}
