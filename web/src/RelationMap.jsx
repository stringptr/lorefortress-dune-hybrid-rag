import CytoscapeGraph from "./CytoscapeGraph";

const MAX_NODES = 30;

// One edge per (source, target, relation); incoming edges are flipped to point
// at the centre entry so the map reads as "this page's relations".
function neighbourhoodOf(entry) {
  const nodesById = new Map();
  const edges = [];
  const seen = new Set();

  const addEdge = (relation, outgoing) => {
    const other = { id: relation.entry_id, title: relation.title, degree: relation.count ?? 1 };
    if (!nodesById.has(relation.entry_id)) nodesById.set(relation.entry_id, other);
    const [source, target] = outgoing ? [entry.entry_id, relation.entry_id] : [relation.entry_id, entry.entry_id];
    const key = `${source}:${target}:${relation.relation}`;
    if (!seen.has(key)) {
      seen.add(key);
      edges.push({ source, target, type: relation.relation });
    }
  };

  for (const relation of entry.outgoing ?? []) addEdge(relation, true);
  for (const relation of entry.incoming ?? []) addEdge(relation, false);

  const nodes = [
    { id: entry.entry_id, title: entry.title, degree: nodesById.size, center: true },
    ...[...nodesById.values()].slice(0, MAX_NODES),
  ];
  const nodeIds = new Set(nodes.map((node) => node.id));
  return { nodes, edges: edges.filter((edge) => nodeIds.has(edge.source) && nodeIds.has(edge.target)) };
}

export default function RelationMap({ entry, onSelect }) {
  const { nodes, edges } = neighbourhoodOf(entry);
  if (!nodes.length || nodes.length === 1) return null;

  return (
    <section className="detail-section">
      <h3>Relation map</h3>
      <CytoscapeGraph
        nodes={nodes}
        edges={edges}
        datasetKey={entry.entry_id}
        edgeLabels="always"
        nodeColor={(node) => (node.center ? "#f4cf8b" : "#e5c6ff")}
        onNodeClick={(id) => {
          if (id !== entry.entry_id) onSelect(id);
        }}
        ariaLabel={`Relation map of ${entry.title}`}
        caption={`${nodes.length - 1} linked entries, ${edges.length} relations — hover a node to see relation names; pinch or wheel to zoom.`}
      />
    </section>
  );
}
