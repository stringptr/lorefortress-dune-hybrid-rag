import { useEffect, useState } from "react";

import Ask from "./Ask.jsx";
import Browse from "./Browse.jsx";
import EntryDetail from "./EntryDetail.jsx";
import Evaluate from "./Evaluate.jsx";
import Graph from "./Graph.jsx";
import PromptBox from "./PromptBox.jsx";

function formatScore(hit) {
  return typeof hit.rerank_score === "number" ? hit.rerank_score.toFixed(4) : hit.score.toFixed(4);
}

const VIEWS = [
  {
    id: "search",
    label: "Search",
    nav: "Passage",
    eyebrow: "the archive",
    title: "Search the Dune archive",
    description:
      "Retrieve the most relevant passages from the Dune lore archive, then open the entry they came from.",
  },
  {
    id: "ask",
    label: "Ask",
    nav: "Answers",
    eyebrow: "the oracle",
    title: "Ask the archive",
    description:
      "Ask a question, read the answer with citations, and inspect the retrieval cost of every query.",
  },
  {
    id: "browse",
    label: "Browse",
    nav: "Index",
    eyebrow: "the index",
    title: "Browse every entry",
    description: "Explore the full archive by title and category.",
  },
  {
    id: "graph",
    label: "Map",
    nav: "Graph",
    eyebrow: "the relations",
    title: "Map the relations",
    description: "See how entries connect to each other. Click a node to open the article.",
  },
  {
    id: "evaluate",
    label: "Evaluate",
    nav: "Metrics",
    eyebrow: "the benchmark",
    title: "Evaluate retrieval",
    description: "Measure retrieval quality against the gold set and compare methods.",
  },
];

const SEARCH_EXAMPLES = [
  "Why is Arrakis important?",
  "What is the spice melange?",
  "Who are the Bene Gesserit?",
  "What is the homeworld of the Bene Tleilax?",
  "Who produces gholas?",
];

const TABS = VIEWS.map((item) => item.id);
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
  const [seed, setSeed] = useState(initialParams.get("seed") || "");

  const activeView = VIEWS.find((item) => item.id === view) ?? VIEWS[0];
  const services = Object.entries(health?.services ?? {});

  useEffect(() => {
    fetch("/api/health")
      .then((response) => response.json())
      .then(setHealth)
      .catch(() => setHealth({ ok: false, error: "API unreachable", services: {} }));
  }, []);

  useEffect(() => {
    const params = new URLSearchParams(window.location.search);
    if (view === "search") params.delete("tab");
    else params.set("tab", view);
    if (query.trim()) params.set("q", query);
    else params.delete("q");
    if (selected) params.set("entry", selected);
    else params.delete("entry");
    if (seed) params.set("seed", seed);
    else params.delete("seed");
    const search = params.toString();
    window.history.replaceState(
      null,
      "",
      `${window.location.pathname}${search ? `?${search}` : ""}${window.location.hash}`,
    );
  }, [view, query, selected, seed]);

  function go(nextView) {
    setView(nextView);
    setSelected(null);
  }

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
    <div className="app">
      <div className="atmosphere" aria-hidden="true">
        <div className="haze" />
        <div className="dust dust-a" />
        <div className="dust dust-b" />
        <div className="grain" />
        <svg className="dunes" viewBox="0 0 1440 420" preserveAspectRatio="none">
          <path
            d="M0 250 C 240 190, 380 300, 620 260 C 860 220, 1050 300, 1440 230 L 1440 420 L 0 420 Z"
            fill="#1c1c1c"
          />
          <path
            d="M0 320 C 300 270, 520 360, 760 320 C 980 285, 1200 350, 1440 300 L 1440 420 L 0 420 Z"
            fill="#121212"
          />
        </svg>
      </div>

      <header className="masthead">
        <div className="masthead-inner">
          <button
            type="button"
            className="brand-mark"
            onClick={() => go("search")}
            aria-label="DUNE GRAPH RAG, go to the search page"
          >
            <span className="brand-lockup">
              <span className="brand-name">DUNE</span>
              <span className="brand-sub">GRAPH RAG</span>
            </span>
          </button>

          <nav className="main-nav" aria-label="Main navigation">
            {VIEWS.map((item) => (
              <button
                key={item.id}
                type="button"
                className={view === item.id ? "nav-item active" : "nav-item"}
                onClick={() => go(item.id)}
                aria-current={view === item.id ? "page" : undefined}
              >
                <span>{item.label}</span>
              </button>
            ))}
          </nav>
        </div>
      </header>

      <div className="content">
        <main className="main">
          {selected ? (
            <EntryDetail
              entryId={selected}
              onClose={() => setSelected(null)}
              onSelect={setSelected}
              onGraph={(id) => {
                setSeed(id);
                setView("graph");
                setSelected(null);
              }}
            />
          ) : (
            <>
              <header className={view === "search" ? "page-head hero" : "page-head"}>
                <p className="eyebrow">{activeView.eyebrow}</p>
                <h1>{activeView.title}</h1>
                <p className="page-desc">{activeView.description}</p>
              </header>

              {view === "search" && (
                <div className="prompt-view">
                  <PromptBox
                    id="query"
                    value={query}
                    setValue={setQuery}
                    onSubmit={handleSubmit}
                    loading={status === "loading"}
                    submitLabel="Search"
                    loadingLabel="Searching..."
                    placeholder="Ask anything about Dune, then retrieve the most relevant passages."
                    examples={SEARCH_EXAMPLES}
                    options={
                      <>
                        <label className="prompt-option" htmlFor="topk">
                          Results
                          <select
                            id="topk"
                            value={topK}
                            onChange={(event) => setTopK(event.target.value)}
                          >
                            {[3, 5, 10, 15, 20].map((count) => (
                              <option key={count} value={count}>
                                {count}
                              </option>
                            ))}
                          </select>
                        </label>
                        <label className="prompt-option check">
                          <input
                            type="checkbox"
                            checked={rerank}
                            onChange={(event) => setRerank(event.target.checked)}
                          />
                          Rerank
                        </label>
                      </>
                    }
                  />

                  <div className="prompt-output">
                    {error && <p className="error">{error}</p>}

                    {status === "done" && hits.length === 0 && (
                      <p className="empty">No results.</p>
                    )}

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
                                Open source
                              </a>
                            )}
                            <button
                              type="button"
                              className="link"
                              onClick={() => setSelected(hit.entry_id)}
                            >
                              Read more
                            </button>
                          </div>
                        </li>
                      ))}
                    </ol>
                  </div>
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

              {view === "graph" && (
                <Graph seed={seed} onSelect={setSelected} onClearSeed={() => setSeed("")} />
              )}

              {view === "evaluate" && (
                <div className="browse">
                  <Evaluate onSelect={setSelected} />
                </div>
              )}
            </>
          )}
        </main>
      </div>

      <footer className="site-footer">
        <div className="footer-inner">
          <div className="footer-cta">
            <h2>
              Stay up to date on
              <br />
              the Dune archive
            </h2>
            <div className="footer-status">
              {!health && (
                <span className="service">
                  <i /> checking...
                </span>
              )}
              {health && services.length === 0 && (
                <span className="service bad">
                  <i /> API down
                </span>
              )}
              {services.map(([name, service]) => (
                <span
                  key={name}
                  className={service.ok ? "service ok" : "service bad"}
                  title={service.error ?? ""}
                >
                  <i /> {name}
                </span>
              ))}
              {health?.points && <span className="masthead-points">{health.points} chunks</span>}
            </div>
          </div>

          <nav className="footer-nav" aria-label="Footer navigation">
            {VIEWS.map((item) => (
              <button key={item.id} type="button" className="nav-link" onClick={() => go(item.id)}>
                {item.label}
              </button>
            ))}
          </nav>

          <p className="footer-meta">
            <span className="brand-line">Dune Lore Graph RAG</span>
            <span>
              Fan-made retrieval research tool over Lore Fortress data. Not affiliated with Funcom
              or Legendary.
            </span>
          </p>
        </div>
      </footer>
    </div>
  );
}
