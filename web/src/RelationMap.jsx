const WIDTH = 720;
const HEIGHT = 380;
const CX = WIDTH / 2;
const CY = HEIGHT / 2;
const RX = 285;
const RY = 135;
const MAX_NODES = 10;

function truncate(text, limit) {
  return text.length > limit ? `${text.slice(0, limit - 3)}...` : text;
}

function neighboursOf(entry) {
  const nodes = new Map();
  for (const relation of [...entry.outgoing, ...entry.incoming]) {
    if (relation.entry_id === entry.entry_id || nodes.has(relation.entry_id)) continue;
    nodes.set(relation.entry_id, relation);
  }
  return [...nodes.values()];
}

export default function RelationMap({ entry, onSelect }) {
  const all = neighboursOf(entry);
  const nodes = all.slice(0, MAX_NODES).map((relation, index, list) => {
    const angle = (2 * Math.PI * index) / list.length - Math.PI / 2;
    return {
      ...relation,
      x: CX + RX * Math.cos(angle),
      y: CY + RY * Math.sin(angle),
    };
  });

  if (nodes.length === 0) return null;

  return (
    <section className="detail-section">
      <h3>Relation map</h3>
      <div className="map">
        <svg viewBox={`0 0 ${WIDTH} ${HEIGHT}`} role="img" aria-label={`Relation map of ${entry.title}`}>
          {nodes.map((node) => (
            <line
              key={`edge:${node.entry_id}`}
              className="map-edge"
              x1={CX}
              y1={CY}
              x2={node.x}
              y2={node.y}
            />
          ))}

          <circle className="map-center" cx={CX} cy={CY} r="26" />
          <text className="map-center-label" x={CX} y={CY + 44} textAnchor="middle">
            {truncate(entry.title, 26)}
          </text>

          {nodes.map((node) => (
            <g
              key={node.entry_id}
              className={node.is_entry ? "map-node clickable" : "map-node"}
              onClick={() => node.is_entry && onSelect(node.entry_id)}
            >
              <title>{node.title}</title>
              <circle className="map-dot" cx={node.x} cy={node.y} r="18" />
              <text className="map-label" x={node.x} y={node.y + 34} textAnchor="middle">
                {truncate(node.title, 20)}
              </text>
            </g>
          ))}
        </svg>
      </div>
      <p className="map-caption">
        {all.length > nodes.length
          ? `Showing ${nodes.length} of ${all.length} relations.`
          : `${all.length} relations.`}
      </p>
    </section>
  );
}
