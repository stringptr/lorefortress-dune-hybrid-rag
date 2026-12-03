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
    label: "Cari",
    nav: "Passage",
    eyebrow: "01 / Retrieval",
    title: "Cari passage",
    description:
      "Telusuri potongan teks paling relevan dari arsip Dune, lalu buka entri asalnya.",
  },
  {
    id: "ask",
    label: "Tanya",
    nav: "Jawaban",
    eyebrow: "02 / Generation",
    title: "Tanya arsip",
    description:
      "Ajukan pertanyaan, baca jawaban dengan sitasi, dan periksa biaya retrieval per query.",
  },
  {
    id: "browse",
    label: "Jelajah",
    nav: "Indeks",
    eyebrow: "03 / Index",
    title: "Jelajah entri",
    description: "Telusuri seluruh entri berdasarkan judul dan kategori.",
  },
  {
    id: "graph",
    label: "Peta",
    nav: "Graf",
    eyebrow: "04 / Relations",
    title: "Peta relasi",
    description: "Lihat bagaimana entri saling terhubung. Klik node untuk membuka artikel.",
  },
  {
    id: "evaluate",
    label: "Evaluasi",
    nav: "Metrik",
    eyebrow: "05 / Benchmark",
    title: "Evaluasi retrieval",
    description: "Ukur kualitas retrieval terhadap gold set dan bandingkan metode.",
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
            fill="#1c150d"
          />
          <path
            d="M0 320 C 300 270, 520 360, 760 320 C 980 285, 1200 350, 1440 300 L 1440 420 L 0 420 Z"
            fill="#120e09"
          />
        </svg>
      </div>

      <header className="masthead">
        <div className="masthead-inner">
          <button
            type="button"
            className="brand-mark"
            onClick={() => go("search")}
            aria-label="Ke halaman cari"
          >
            <span className="brand-glyph">DUNE</span>
            <span className="brand-text">
              <strong>DUNE LORE GRAPH RAG</strong>
              <small>Retrieval archive</small>
            </span>
          </button>

          <nav className="main-nav" aria-label="Navigasi utama">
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

          <div className="masthead-status">
            <div className="service-list">
              {!health && (
                <span className="service">
                  <i /> memeriksa...
                </span>
              )}
              {health && services.length === 0 && (
                <span className="service bad">
                  <i /> API gagal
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
            </div>
            {health?.points && <span className="masthead-points">{health.points} chunk</span>}
          </div>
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
              <header className="page-head">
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
                    submitLabel="Cari"
                    loadingLabel="Mencari..."
                    placeholder="Tanyakan apa saja tentang Dune, lalu telusuri passage yang paling relevan."
                    examples={SEARCH_EXAMPLES}
                    options={
                      <>
                        <label className="prompt-option" htmlFor="topk">
                          Hasil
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
                      <p className="empty">Tidak ada hasil.</p>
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
                                Buka sumber
                              </a>
                            )}
                            <button
                              type="button"
                              className="link"
                              onClick={() => setSelected(hit.entry_id)}
                            >
                              Buka artikel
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
    </div>
  );
}
