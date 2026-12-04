import { useEffect, useState } from "react";

import RelationMap from "./RelationMap.jsx";

function headingId(text, index) {
  const slug = text.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "");
  return `s-${index}-${slug}`;
}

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

function Infobox({ entry }) {
  return (
    <aside className="wiki-box">
      <h3>{entry.title}</h3>
      {entry.subtitle && <p className="wiki-sub">{entry.subtitle}</p>}
      {entry.facts.length > 0 && (
        <dl className="facts">
          {entry.facts.map((fact, index) => (
            <div key={`${fact.key}:${index}`}>
              <dt>{fact.key}</dt>
              <dd>{fact.value}</dd>
            </div>
          ))}
        </dl>
      )}
      <p className="detail-meta">
        {[...entry.categories, ...entry.authors].join(" / ")}
        {entry.word_count ? ` / ${entry.word_count} words` : ""}
      </p>
      {entry.url && (
        <a className="source-link" href={entry.url} target="_blank" rel="noreferrer">
          Source page
        </a>
      )}
    </aside>
  );
}

export default function EntryDetail({ entryId, onClose, onSelect, onGraph }) {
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
  const sections = entry?.sections ?? [];
  const tldr = entry?.tldr?.replace(/^TL;DR\s*/i, "");

  return (
    <article className="wiki">
      <div className="wiki-bar">
        <button type="button" className="link" onClick={onClose}>
          Back
        </button>
        {entry && <span className="wiki-crumb">{entry.categories.join(" / ") || "Entry"}</span>}
        {entry && (
          <button type="button" className="link wiki-map-link" onClick={() => onGraph(entry.entry_id)}>
            View on map
          </button>
        )}
      </div>

      {state.status === "loading" && <p className="empty">Loading article...</p>}
      {state.status === "error" && <p className="error">{state.error}</p>}

      {entry && (
        <>
          <header className="wiki-head">
            <h2>{entry.title}</h2>
            {entry.subtitle && <p className="wiki-sub">{entry.subtitle}</p>}
            {entry.description && <p className="wiki-lead">{entry.description}</p>}
          </header>

          <div className="wiki-grid">
            <div className="wiki-main">
              {tldr && (
                <p className="wiki-tldr">
                  <strong>Summary:</strong> {tldr}
                </p>
              )}

              {!entry.body_available && (
                <p className="empty">
                  Article body is not available yet. Run <code>hybridrag parse</code>, then reload.
                </p>
              )}

              {sections.map((section, index) => (
                <section key={headingId(section.heading, index)} className="wiki-section">
                  <h2 id={headingId(section.heading, index)}>{section.heading}</h2>
                  <p className="wiki-text">{section.text}</p>
                </section>
              ))}

              {entry.faq.length > 0 && (
                <section className="wiki-section">
                  <h2>Frequently asked questions</h2>
                  {entry.faq.map((item, index) => (
                    <details key={`${item.question}:${index}`} className="faq">
                      <summary>{item.question}</summary>
                      <p className="wiki-text">{item.answer}</p>
                    </details>
                  ))}
                </section>
              )}

              {entry.sources.length > 0 && (
                <section className="wiki-section">
                  <h2>Sources</h2>
                  <ul className="sources">
                    {entry.sources.map((source, index) => (
                      <li key={`${source.name}:${index}`}>
                        <strong>{source.name}</strong>
                        {source.description && <span> {source.description}</span>}
                      </li>
                    ))}
                  </ul>
                </section>
              )}
            </div>

            <div className="wiki-side">
              {sections.length > 0 && (
                <nav className="wiki-box wiki-toc" aria-label="Table of contents">
                  <h3>Contents</h3>
                  <ol>
                    {sections.map((section, index) => (
                      <li key={headingId(section.heading, index)}>
                        <a href={`#${headingId(section.heading, index)}`}>{section.heading}</a>
                      </li>
                    ))}
                  </ol>
                </nav>
              )}
              <Infobox entry={entry} />
            </div>
          </div>

          <div className="wiki-relations">
            <RelationList
              heading="Related entries"
              relations={entry.outgoing}
              empty="No outgoing relations."
              onSelect={onSelect}
            />
            <RelationMap entry={entry} onSelect={onSelect} />
            <RelationList
              heading="Referenced by"
              relations={entry.incoming}
              empty="No entries reference this one."
              onSelect={onSelect}
            />
          </div>
        </>
      )}
    </article>
  );
}
