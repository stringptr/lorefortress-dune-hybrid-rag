import { useEffect, useRef } from "react";
import cytoscape from "cytoscape";
import fcose from "cytoscape-fcose";

let layoutRegistered = false;
if (!layoutRegistered) {
  cytoscape.use(fcose);
  layoutRegistered = true;
}

const FONT_MIN = 12;
const EDGE_LABEL_MIN = 20;
const EDGE_LABEL_CAP = 80;

export default function CytoscapeGraph({
  nodes: rawNodes,
  edges: rawEdges,
  datasetKey,
  nodeColor = () => "#f4cf8b",
  onNodeClick,
  edgeLabels = "hover", // "hover" | "always"
  ariaLabel = "Relation graph",
  emptyText = "Nothing to draw.",
  caption = "Wheel / pinch = zoom · drag background = pan · drag a node = move · hover = neighbours & relation names.",
}) {
  const containerRef = useRef(null);
  const cyRef = useRef(null);
  const handlers = useRef({});
  handlers.current = { onNodeClick, nodeColor };

  const dataSignature = `${datasetKey ?? ""}|${rawNodes.length}:${rawEdges.length}`;

  useEffect(() => {
    if (!containerRef.current || !rawNodes.length) return undefined;

    const elements = [
      ...rawNodes.map((node) => ({
        data: {
          id: node.id,
          title: node.title,
          size: 12 + Math.sqrt(node.degree ?? 0) * 3.2,
          color: handlers.current.nodeColor(node),
        },
      })),
      ...rawEdges.map((edge, index) => ({
        data: {
          id: `edge:${index}`,
          source: edge.source.id ?? edge.source,
          target: edge.target.id ?? edge.target,
          type: edge.type ?? edge.relation ?? "",
        },
      })),
    ];

    const cy = cytoscape({
      container: containerRef.current,
      elements,
      wheelSensitivity: 0.25,
      minZoom: 0.15,
      maxZoom: 6,
      style: [
        {
          selector: "node",
          style: {
            "background-color": "data(color)",
            width: "data(size)",
            height: "data(size)",
            label: "data(title)",
            color: "#efe6cf",
            "font-size": FONT_MIN,
            // hubs get labels early, leaves only when zoomed in close
            "min-zoomed-font-size": "mapData(degree, 0, 40, 30, 12)",
            "text-valign": "bottom",
            "text-margin-y": 4,
            "text-wrap": "ellipsis",
            "text-max-width": 160,
            "border-width": 1.5,
            "border-color": "#131313",
            "overlay-opacity": 0,
          },
        },
        {
          selector: "edge",
          style: {
            width: 1.5,
            "line-color": "#4a4438",
            opacity: 0.45,
            "curve-style": "haystack",
            "haystack-radius": 0.4,
            label: "data(type)",
            color: "#b9b19b",
            "font-size": 9,
            "min-zoomed-font-size": EDGE_LABEL_MIN,
            "text-rotation": "autorotate",
            "text-background-color": "#131313",
            "text-background-opacity": 0.75,
            "text-background-padding": 2,
            "overlay-opacity": 0,
          },
        },
        {
          selector: "node.hover",
          style: {
            "border-color": "#f4cf8b",
            "border-width": 3,
            // a hovered node keeps its label readable at any zoom
            "min-zoomed-font-size": 0,
          },
        },
        {
          selector: "edge.hover",
          style: {
            "line-color": "#f4cf8b",
            opacity: 1,
            width: 2,
            // hovered edges show their relation name regardless of zoom
            "min-zoomed-font-size": 0,
          },
        },
        {
          selector: "node.dim",
          style: {
            color: "#8a8577",
            "text-opacity": 0.35,
            "background-opacity": 0.3,
            "border-color": "#2a2a2a",
          },
        },
        {
          selector: "edge.dim",
          style: {
            opacity: 0.08,
          },
        },
        {
          selector: "node.grabbed",
          style: { "overlay-opacity": 0.08, "overlay-color": "#f4cf8b" },
        },
      ],
      layout: {
        name: "fcose",
        nodeSeparation: 220,
        idealEdgeLength: 130,
        nodeRepulsion: 22000,
        padding: 30,
        animate: true,
        animationDuration: 350,
        randomize: true,
      },
    });
    cyRef.current = cy;

    // a stale mouseout from the previous node must not wipe the new node's dimming
    const hoveredId = { current: null };
    const applyHover = (node) => {
      hoveredId.current = node.id();
      cy.batch(() => {
        cy.nodes().removeClass("hover").removeClass("dim");
        cy.edges().removeClass("hover").removeClass("dim");
        node.addClass("hover");
        node.neighborhood("node").addClass("hover");
        node.neighborhood("edge").addClass("hover");
        cy.nodes().not(node.openNeighborhood()).addClass("dim");
        cy.edges().not(node.openNeighborhood()).addClass("dim");
      });
    };
    cy.on("mouseover", "node", (event) => applyHover(event.target));
    cy.on("mouseout", "node", (event) => {
      if (hoveredId.current !== event.target.id()) return;
      hoveredId.current = null;
      cy.batch(() => {
        cy.nodes().removeClass("hover").removeClass("dim");
        cy.edges().removeClass("hover").removeClass("dim");
      });
    });
    cy.on("tap", "node", (event) => handlers.current.onNodeClick?.(event.target.id()));

    if (edgeLabels === "always" && rawEdges.length <= EDGE_LABEL_CAP) {
      // sparse graph: relation names readable at rest
      cy.edges().style({ "min-zoomed-font-size": 0 });
    }

    return () => {
      cy.destroy();
      cyRef.current = null;
    };
    // datasetKey is the dataset identity; nodes/edges reload together with it
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [dataSignature, edgeLabels, datasetKey]);

  function zoomBy(factor) {
    const cy = cyRef.current;
    if (!cy) return;
    const extent = cy.extent();
    cy.zoom({
      level: Math.min(6, Math.max(0.15, cy.zoom() * factor)),
      renderedPosition: { x: (extent.x1 + extent.x2) / 2, y: (extent.y1 + extent.y2) / 2 },
    });
  }

  return (
    <div className="fg-wrap">
      <div className="fg-toolbar">
        <button type="button" onClick={() => zoomBy(1.25)} aria-label="Zoom in">+</button>
        <button type="button" onClick={() => zoomBy(1 / 1.25)} aria-label="Zoom out">−</button>
        <button type="button" onClick={() => cyRef.current?.fit(undefined, 30)}>Reset</button>
      </div>
      <div ref={containerRef} className="cy-canvas" aria-label={ariaLabel} />
      {!rawNodes.length && <p className="empty">{emptyText}</p>}
      <p className="map-caption fg-hint">{caption}</p>
    </div>
  );
}
