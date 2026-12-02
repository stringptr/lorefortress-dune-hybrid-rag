import { useEffect, useState } from "react";

import RelationMap from "./RelationMap.jsx";

function RelationList({ heading, relations, empty, onSelect }) {
  return (
    <section className="detail-section">
      <h3>{heading}</h3>
      {relations.length === 0 ? (
        <p className="empty">{empty}</p>
      ) : (
        <ul className="relations">
          {relations.map((relation, index) => (
            <li key={`${relation.relation}:${relation.entry_id}:${index}`}>
              <span className="rel-type">{relation.relation}</span>
              {relation.is_entry ? (
                <button
                  type="button"
                  className="link"
                  onClick={() => onSelect(relation.entry_id)}
                >
                  {relation.title}
                </button>
              ) : (
                <span>{relation.title}</span>
              )}
              {relation.kind && <span className="rel-kind">{relation.kind}</span>}
              {relation.count != null && <span className="rel-kind">x{relation.count}</span>}
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

export default function EntryDetail({ entryId, onClose, onSelect }) {
  const [state, setState] = useState({ status: "loading", entry: null, error: null });

  useEffect(() => {
    let cancelled = false;
    setState({ status: "loading", entry: null, error: null });

    fetch(`/api/entry/${encodeURIComponent(entryId)}`)
      .then(async (response) => {
        const body = await response.json();
        if (!response.ok) throw new Error(body.detail ?? `HTTP ${response.status}`);
        return body;
      })
      .then((entry) => {
        if (!cancelled) setState({ status: "done", entry, error: null });
      })
      .catch((error) => {
        if (!cancelled) setState({ status: "error", entry: null, error: error.message });
      });

    return () => {
      cancelled = true;
    };
  }, [entryId]);

  const entry = state.entry;

  return (
    <section className="detail">
      <div className="detail-head">
        <h2>{entry?.title ?? entryId}</h2>
        <button type="button" className="detail-close" onClick={onClose} aria-label="Tutup detail">
          Tutup
        </button>
      </div>

      {state.status === "loading" && <p className="empty">Memuat detail entri...</p>}
      {state.status === "error" && <p className="error">{state.error}</p>}

      {entry && (
        <>
          {entry.subtitle && <p className="detail-sub">{entry.subtitle}</p>}
          {entry.description && <p className="detail-desc">{entry.description}</p>}

          <p className="detail-meta">
            {[...entry.categories, ...entry.authors].join(" / ")}
            {entry.word_count ? ` / ${entry.word_count} kata` : ""}
          </p>

          {entry.url && (
            <a className="source-link" href={entry.url} target="_blank" rel="noreferrer">
              Buka halaman sumber
            </a>
          )}

          <div className="detail-grid">
            <section className="detail-section">
              <h3>Fact card</h3>
              {entry.facts.length === 0 ? (
                <p className="empty">Entri ini tidak punya fact card.</p>
              ) : (
                <dl className="facts">
                  {entry.facts.map((fact, index) => (
                    <div key={`${fact.key}:${index}`}>
                      <dt>{fact.key}</dt>
                      <dd>{fact.value}</dd>
                    </div>
                  ))}
                </dl>
              )}
            </section>

            <RelationList
              heading="Entri terkait"
              relations={entry.outgoing}
              empty="Tidak ada relasi keluar."
              onSelect={onSelect}
            />
          </div>

          <RelationMap entry={entry} onSelect={onSelect} />

          <RelationList
            heading="Dirujuk oleh"
            relations={entry.incoming}
            empty="Tidak ada entri yang merujuk balik."
            onSelect={onSelect}
          />
        </>
      )}
    </section>
  );
}
