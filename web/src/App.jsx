import { useEffect, useState } from "react";

import Ask from "./Ask.jsx";
import Browse from "./Browse.jsx";
import EntryDetail from "./EntryDetail.jsx";
import Evaluate from "./Evaluate.jsx";
import Graph from "./Graph.jsx";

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
  const [navOpen, setNavOpen] = useState(false);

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

  useEffect(() => {
    if (!navOpen) return undefined;
    function handleKey(event) {
      if (event.key === "Escape") setNavOpen(false);
    }
    window.addEventListener("keydown", handleKey);
    return () => window.removeEventListener("keydown", handleKey);
  }, [navOpen]);

  useEffect(() => {
    document.body.style.overflow = navOpen ? "hidden" : "";
    return () => {
      document.body.style.overflow = "";
    };
  }, [navOpen]);

  function go(nextView) {
    setView(nextView);
    setSelected(null);
    setNavOpen(false);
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

      <aside className={navOpen ? "sidebar open" : "sidebar"} id="sidebar">
        <button
          type="button"
          className="brand-mark"
          onClick={() => go("search")}
          aria-label="Ke halaman cari"
        >
          <span className="brand-glyph">DL</span>
          <span className="brand-text">
            <strong>DUNE LORE</strong>
            <small>Retrieval archive</small>
          </span>
        </button>

        <div className="sidebar-rule" />

        <nav className="side-nav" aria-label="Navigasi utama">
          {VIEWS.map((item, index) => (
            <button
              key={item.id}
              type="button"
              className={view === item.id ? "side-link active" : "side-link"}
              onClick={() => go(item.id)}
              aria-current={view === item.id ? "page" : undefined}
            >
              <span className="side-index">{String(index + 1).padStart(2, "0")}</span>
              <span className="side-label">{item.label}</span>
              <span className="side-desc">{item.nav}</span>
            </button>
          ))}
        </nav>

        <div className="sidebar-foot">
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
          {health?.services?.qdrant?.ok && (
            <p className="sidebar-note">
              {health.points} chunk / {health.collection}
            </p>
          )}
          <p className="sidebar-copy">Local archive</p>
        </div>
      </aside>

      {navOpen && (
        <button
          type="button"
          className="nav-scrim"
          aria-label="Tutup navigasi"
          onClick={() => setNavOpen(false)}
        />
      )}

      <div className="content">
        <header className="topbar">
          <button
            type="button"
            className="nav-toggle"
            onClick={() => setNavOpen(true)}
            aria-expanded={navOpen}
            aria-controls="sidebar"
          >
            <span />
            <span />
            <span />
            <span className="sr-only">Buka navigasi</span>
          </button>
          <span className="topbar-title">{activeView.label}</span>
          <span className="topbar-meta">
            {health?.points ? `${health.points} chunk` : "lokal"}
          </span>
        </header>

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

                  <div className="layout-main">
                    {error && <p className="error">{error}</p>}

                    {status === "idle" && (
                      <p className="empty">
                        Masukkan pertanyaan untuk melihat passage yang paling relevan.
                      </p>
                    )}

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
