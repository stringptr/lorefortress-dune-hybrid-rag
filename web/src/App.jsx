import { useEffect, useState } from "react";

import Ask from "./Ask.jsx";
import Browse from "./Browse.jsx";
import EntryDetail from "./EntryDetail.jsx";
import Evaluate from "./Evaluate.jsx";

function formatScore(hit) {
  return typeof hit.rerank_score === "number" ? hit.rerank_score.toFixed(4) : hit.score.toFixed(4);
}

const TABS = ["search", "ask", "browse", "evaluate"];
const initialParams = new URLSearchParams(window.location.search);
const initialTab = TABS.includes(initialParams.get("tab")) ? initialParams.get("tab") : "search";

export default function App() {
  const [health, setHealth] = useState(null);
  const [view, setView] = useState(initialTab);
  const [query, setQuery] = useState(initialParams.get("q") ?? "");
  const [topK, setTopK] = useState(5);
  const [rerank, setRerank] = useState(false);
  const [status, setStatus] = useState("idle");
  const [hits, setHits] = useState([]);
  const [error, setError] = useState(null);
  const [selected, setSelected] = useState(initialParams.get("entry") || null);

  useEffect(() => {
    fetch("/api/health")
      .then((response) => response.json())
      .then(setHealth)
      .catch(() => setHealth({ ok: false, error: "API tidak bisa dihubungi", services: {} }));
  }, []);

  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    if (view === "search") params.delete("tab");
    else params.set("tab", view);
    if (query.trim()) params.set("q", query);
    else params.delete("q");
    if (selected) params.set("entry", selected);
    else params.delete("entry");
    const search = params.toString();
    window.history.replaceState(
      null,
      "",
      `${window.location.pathname}${search ? `?${search}` : ""}${window.location.hash}`,
    );
  }, [view, query, selected]);

  async function handleSubmit(event) {
    event.preventDefault();
    const text = query.trim();
    if (!text) return;

    setStatus("loading");
    setError(null);

    try {
      const response = await fetch("/api/search", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ query: text, top_k: Number(topK), rerank }),
      });
      const body = await response.json();
      if (!response.ok) throw new Error(body.detail ?? `HTTP ${response.status}`);

      setHits(body.hits);
      setSelected(null);
      setStatus("done");
    } catch (err) {
      setHits([]);
      setError(err.message);
      setStatus("error");
    }
  }

  return (
    <div className="shell">
      <header>
        <h1>Dune Lore Retrieval</h1>
        <p className="sub">
          Cari passage, tanya dengan konteks, jelajahi entri, dan evaluasi retrieval terhadap gold set.
        </p>
        {health && (
          <div className="health-row">
            {Object.keys(health.services ?? {}).length === 0 && (
              <span className="status bad">API gagal</span>
            )}
            {Object.entries(health.services ?? {}).map(([name, service]) => (
              <span
                key={name}
                className={service.ok ? "status ok" : "status bad"}
                title={service.error ?? ""}
              >
                {name}: {service.ok ? "ok" : "gagal"}
              </span>
            ))}
            {health.services?.qdrant?.ok && (
              <span className="health-note">
                {health.points} chunk di {health.collection}
              </span>
            )}
          </div>
        )}

        <nav className="tabs">
          <button
            type="button"
            className={view === "search" ? "tab active" : "tab"}
            onClick={() => setView("search")}
          >
            Cari
          </button>
          <button
            type="button"
            className={view === "ask" ? "tab active" : "tab"}
            onClick={() => setView("ask")}
          >
            Tanya
          </button>
          <button
            type="button"
            className={view === "browse" ? "tab active" : "tab"}
            onClick={() => setView("browse")}
          >
            Jelajah
          </button>
          <button
            type="button"
            className={view === "evaluate" ? "tab active" : "tab"}
            onClick={() => setView("evaluate")}
          >
            Evaluasi
          </button>
        </nav>
      </header>

      {selected && (
        <EntryDetail
          entryId={selected}
          onClose={() => setSelected(null)}
          onSelect={setSelected}
        />
      )}

      {view === "search" && (
        <div className="layout">
          <aside>
            <form onSubmit={handleSubmit}>
              <label htmlFor="query">Pertanyaan</label>
              <input
                id="query"
                value={query}
                onChange={(event) => setQuery(event.target.value)}
                placeholder="Why is Arrakis important?"
                autoComplete="off"
              />

              <label htmlFor="topk">Jumlah hasil: {topK}</label>
              <input
                id="topk"
                type="range"
                min="1"
                max="20"
                value={topK}
                onChange={(event) => setTopK(event.target.value)}
              />

              <label className="toggle">
                <input
                  type="checkbox"
                  checked={rerank}
                  onChange={(event) => setRerank(event.target.checked)}
                />
                Rerank
              </label>

              <button type="submit" disabled={status === "loading" || !query.trim()}>
                {status === "loading" ? "Mencari..." : "Cari"}
              </button>
            </form>
          </aside>

          <main>
            {error && <p className="error">{error}</p>}

            {status === "idle" && (
              <p className="empty">
                Masukkan pertanyaan untuk melihat passage yang paling relevan.
              </p>
            )}

            {status === "done" && hits.length === 0 && <p className="empty">Tidak ada hasil.</p>}

            <ol className="hits">
              {hits.map((hit, index) => (
                <li key={`${hit.entry_id}:${hit.section}:${index}`} className="hit">
                  <div className="hit-head">
                    <h2>{hit.title}</h2>
                    <span className="section">{hit.section}</span>
                    <span className="score">{formatScore(hit)}</span>
                  </div>
                  <p className="text">{hit.text}</p>
                  <div className="hit-actions">
                    {hit.url && (
                      <a href={hit.url} target="_blank" rel="noreferrer">
                        Buka sumber
                      </a>
                    )}
                    <button
                      type="button"
                      className="link"
                      onClick={() => setSelected(hit.entry_id)}
                    >
                      Lihat detail
                    </button>
                  </div>
                </li>
              ))}
            </ol>
          </main>
        </div>
      )}

      {view === "ask" && (
        <Ask onSelect={setSelected} query={query} setQuery={setQuery} />
      )}

      {view === "browse" && (
        <div className="browse">
          <Browse onSelect={setSelected} />
        </div>
      )}

      {view === "evaluate" && (
        <div className="browse">
          <Evaluate onSelect={setSelected} />
        </div>
      )}
    </div>
  );
}
