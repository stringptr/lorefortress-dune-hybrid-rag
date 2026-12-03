import { useEffect, useState } from "react";

import PromptBox from "./PromptBox.jsx";

const ASK_EXAMPLES = [
  "Why is Arrakis important?",
  "Who is the father of Paul Atreides?",
  "What is the spice melange?",
  "Who rules the Imperium?",
];

const METHODS = [
  ["hybrid", "Hybrid (RRF)"],
  ["vector", "Vector"],
  ["graph", "Graph"],
  ["bm25", "BM25"],
];

const MODES = [
  ["rag", "RAG (pakai konteks)"],
  ["closed-book", "Closed-book (tanpa konteks)"],
];

function seconds(value) {
  return typeof value === "number" ? `${value.toFixed(2)} s` : "-";
}

function buildStats(result) {
  const timings = result.timings ?? {};
  const contextChars = (result.contexts ?? []).reduce((sum, item) => sum + item.text.length, 0);
  const answer = result.answer ?? "";
  return {
    contextChars,
    contextTokens: Math.round(contextChars / 4),
    answerWords: answer.trim() ? answer.trim().split(/\s+/).length : 0,
    total: Object.values(timings).reduce(
      (sum, value) => sum + (typeof value === "number" ? value : 0),
      0,
    ),
  };
}

export default function Ask({ onSelect, query, setQuery }) {
  const [gold, setGold] = useState([]);
  const [method, setMethod] = useState("hybrid");
  const [mode, setMode] = useState("rag");
  const [topK, setTopK] = useState(10);
  const [depth, setDepth] = useState(2);
  const [rerank, setRerank] = useState(false);
  const [status, setStatus] = useState("idle");
  const [result, setResult] = useState(null);
  const [error, setError] = useState(null);

  useEffect(() => {
    fetch("/api/gold/queries")
      .then((response) => (response.ok ? response.json() : []))
      .then((body) => setGold(Array.isArray(body) ? body : []))
      .catch(() => setGold([]));
  }, []);

  async function handleSubmit(event) {
    event.preventDefault();
    const text = query.trim();
    if (!text) return;

    setStatus("loading");
    setError(null);

    try {
      const response = await fetch("/api/ask", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          query: text,
          method,
          mode,
          top_k: Number(topK),
          depth: Number(depth),
          rerank,
        }),
      });
      const body = await response.json();
      if (!response.ok) throw new Error(body.detail ?? `HTTP ${response.status}`);

      setResult({
        ...body,
        request: { top_k: Number(topK), depth: Number(depth), rerank },
      });
      setStatus("done");
    } catch (err) {
      setResult(null);
      setError(err.message);
      setStatus("error");
    }
  }

  const stats = result ? buildStats(result) : null;
  const examples = gold.length > 0 ? gold.slice(0, 4).map((row) => row.question) : ASK_EXAMPLES;

  return (
    <div className="prompt-view">
      <PromptBox
        id="ask-query"
        value={query}
        setValue={setQuery}
        onSubmit={handleSubmit}
        loading={status === "loading"}
        submitLabel="Tanya"
        loadingLabel="Menjawab..."
        placeholder="Ajukan pertanyaan tentang Dune, lalu baca jawaban beserta sitasinya."
        examples={examples}
        options={
          <>
            <label className="prompt-option" htmlFor="ask-method">
              Metode
              <select
                id="ask-method"
                value={method}
                onChange={(event) => setMethod(event.target.value)}
              >
                {METHODS.map(([value, label]) => (
                  <option key={value} value={value}>
                    {label}
                  </option>
                ))}
              </select>
            </label>

            <label className="prompt-option" htmlFor="ask-mode">
              Mode
              <select
                id="ask-mode"
                value={mode}
                onChange={(event) => setMode(event.target.value)}
              >
                {MODES.map(([value, label]) => (
                  <option key={value} value={value}>
                    {label}
                  </option>
                ))}
              </select>
            </label>

            <label className="prompt-option" htmlFor="ask-topk">
              Entri
              <select
                id="ask-topk"
                value={topK}
                onChange={(event) => setTopK(event.target.value)}
              >
                {[5, 10, 15, 20].map((count) => (
                  <option key={count} value={count}>
                    {count}
                  </option>
                ))}
              </select>
            </label>

            <label className="prompt-option" htmlFor="ask-depth">
              Depth
              <select
                id="ask-depth"
                value={depth}
                onChange={(event) => setDepth(event.target.value)}
              >
                {[1, 2, 3].map((count) => (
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

        {status === "done" && result && (
          <div className="chat">
            <p className="chat-question">{result.query}</p>

            <section className="answer-card">
              <h2>Jawaban</h2>
              <p className="answer-text">{result.answer || "Tidak ada jawaban."}</p>
              {result.error && <p className="error">Retrieval: {result.error}</p>}
              {result.citations.length > 0 && (
                <div className="citations">
                  {result.citations.map((citation) => (
                    <button
                      key={citation.entry_id}
                      type="button"
                      className="citation"
                      onClick={() => onSelect(citation.entry_id)}
                    >
                      {citation.title}
                    </button>
                  ))}
                </div>
              )}
            </section>

            <section className="stats-card">
              <h3>Statistik query</h3>
              <div className="stats-grid">
                <div>
                  <span>Metode</span>
                  <strong>{result.method}</strong>
                </div>
                <div>
                  <span>Mode</span>
                  <strong>{result.mode}</strong>
                </div>
                <div>
                  <span>top_k / depth</span>
                  <strong>
                    {result.request?.top_k} / {result.request?.depth}
                  </strong>
                </div>
                <div>
                  <span>Rerank</span>
                  <strong>{result.request?.rerank ? "ya" : "tidak"}</strong>
                </div>
                <div>
                  <span>Entri</span>
                  <strong>{result.retrieved.length}</strong>
                </div>
                <div>
                  <span>Sitasi</span>
                  <strong>{result.citations.length}</strong>
                </div>
                <div>
                  <span>Chunk konteks</span>
                  <strong>{result.contexts.length}</strong>
                </div>
                <div>
                  <span>Konteks</span>
                  <strong>
                    {stats.contextChars} char (~{stats.contextTokens} token)
                  </strong>
                </div>
                <div>
                  <span>Jawaban</span>
                  <strong>{stats.answerWords} kata</strong>
                </div>
                <div>
                  <span>Total</span>
                  <strong>{stats.total.toFixed(2)} s</strong>
                </div>
              </div>
              {Object.keys(result.timings).length > 0 && (
                <div className="timings">
                  {Object.entries(result.timings).map(([key, value]) => (
                    <span key={key}>
                      {key.replace(/_s$/, "")}: {seconds(value)}
                    </span>
                  ))}
                </div>
              )}
            </section>

            <section className="result-block">
              <h3>Entri hasil retrieval</h3>
              {result.retrieved.length === 0 ? (
                <p className="empty">Mode closed-book tidak memakai retrieval.</p>
              ) : (
                <ol className="retrieved">
                  {result.retrieved.map((entry) => (
                    <li key={entry.entry_id}>
                      <span className="rank">#{entry.rank}</span>
                      <button
                        type="button"
                        className="link"
                        onClick={() => onSelect(entry.entry_id)}
                      >
                        {entry.title}
                      </button>
                      <span className="entry-cats">{entry.entry_id}</span>
                    </li>
                  ))}
                </ol>
              )}
            </section>

            {result.contexts.length > 0 && (
              <section className="result-block">
                <h3>Konteks yang dipakai</h3>
                <div className="contexts">
                  {result.contexts.map((context, index) => (
                    <details key={`${context.entry_id}:${context.section}:${index}`} className="context">
                      <summary>
                        <span className="context-entry">{context.entry_id}</span>
                        <span className="section">{context.section}</span>
                      </summary>
                      <p className="text">{context.text}</p>
                    </details>
                  ))}
                </div>
              </section>
            )}
          </div>
        )}
      </div>
    </div>
  );
}
