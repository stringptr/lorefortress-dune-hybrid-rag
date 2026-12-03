import { useState } from "react";

const METHODS = [
  ["hybrid", "Hybrid (RRF)"],
  ["vector", "Vector"],
  ["graph", "Graph"],
  ["bm25", "BM25"],
];

const HOP_OPTIONS = [
  ["", "Semua hop"],
  ["1", "1 hop"],
  ["2", "2 hop"],
  ["3", "3 hop"],
];

function metric(value, digits = 3) {
  return typeof value === "number" ? value.toFixed(digits) : "-";
}

function SummaryCards({ summary }) {
  const cards = [
    ["Query", summary.queries, 0],
    ["Recall@3", summary["recall@3"]],
    ["Recall@5", summary["recall@5"]],
    ["Recall@10", summary["recall@10"]],
    ["MRR", summary.mrr],
    ["EM", summary.em],
    ["F1", summary.f1],
    ["Judge", summary.judge_accuracy],
    ["p50", summary.latency_p50_s],
    ["p95", summary.latency_p95_s],
  ].filter(([, value]) => value !== undefined && value !== null);

  return (
    <div className="metric-grid">
      {cards.map(([label, value, digits]) => (
        <div className="metric" key={label}>
          <span>{label}</span>
          <strong>{metric(value, digits ?? 3)}</strong>
        </div>
      ))}
    </div>
  );
}

export default function Evaluate({ onSelect }) {
  const [method, setMethod] = useState("hybrid");
  const [limit, setLimit] = useState(10);
  const [hop, setHop] = useState("");
  const [depth, setDepth] = useState(2);
  const [rerank, setRerank] = useState(false);
  const [generate, setGenerate] = useState(true);
  const [judge, setJudge] = useState(false);
  const [status, setStatus] = useState("idle");
  const [report, setReport] = useState(null);
  const [error, setError] = useState(null);

  async function handleSubmit(event) {
    event.preventDefault();

    setStatus("loading");
    setError(null);

    try {
      const response = await fetch("/api/evaluate", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          method,
          limit: Number(limit),
          hop: hop ? Number(hop) : null,
          depth: Number(depth),
          rerank,
          generate,
          judge,
        }),
      });
      const body = await response.json();
      if (!response.ok) throw new Error(body.detail ?? `HTTP ${response.status}`);

      setReport(body);
      setStatus("done");
    } catch (err) {
      setReport(null);
      setError(err.message);
      setStatus("error");
    }
  }

  return (
    <>
      <form className="browse-filters eval-form" onSubmit={handleSubmit}>
        <select value={method} onChange={(event) => setMethod(event.target.value)} aria-label="Metode">
          {METHODS.map(([value, label]) => (
            <option key={value} value={value}>
              {label}
            </option>
          ))}
        </select>

        <label className="inline-field">
          Jumlah
          <input
            type="number"
            min="1"
            max="94"
            value={limit}
            onChange={(event) => setLimit(event.target.value)}
          />
        </label>

        <select value={hop} onChange={(event) => setHop(event.target.value)} aria-label="Hop">
          {HOP_OPTIONS.map(([value, label]) => (
            <option key={value} value={value}>
              {label}
            </option>
          ))}
        </select>

        <label className="inline-field">
          Depth
          <input
            type="number"
            min="1"
            max="3"
            value={depth}
            onChange={(event) => setDepth(event.target.value)}
          />
        </label>

        <label className="toggle">
          <input
            type="checkbox"
            checked={rerank}
            onChange={(event) => setRerank(event.target.checked)}
          />
          Rerank
        </label>

        <label className="toggle">
          <input
            type="checkbox"
            checked={generate}
            onChange={(event) => setGenerate(event.target.checked)}
          />
          Jawab
        </label>

        <label className="toggle">
          <input
            type="checkbox"
            checked={generate && judge}
            disabled={!generate}
            onChange={(event) => setJudge(event.target.checked)}
          />
          Judge
        </label>

        <button type="submit" disabled={status === "loading"}>
          {status === "loading" ? "Mengevaluasi..." : "Evaluasi"}
        </button>
      </form>

      {status === "loading" && (
        <p className="empty">
          Menjalankan evaluasi. Jawaban generatif bisa memakan waktu beberapa menit.
        </p>
      )}
      {error && <p className="error">{error}</p>}

      {status === "idle" && (
        <p className="empty">
          Evaluasi memakai gold set. Mulai dari 10 query untuk demo cepat.
        </p>
      )}

      {status === "done" && report && (
        <>
          <SummaryCards summary={report.summary} />

          <section className="result-block">
            <h3>Per hop</h3>
            <div className="table-wrap">
              <table className="eval">
                <thead>
                  <tr>
                    <th>Hop</th>
                    <th>Query</th>
                    <th>R@5</th>
                    <th>MRR</th>
                    <th>EM</th>
                    <th>F1</th>
                    <th>Judge</th>
                  </tr>
                </thead>
                <tbody>
                  {Object.entries(report.summary.by_hops ?? {}).map(([name, row]) => (
                    <tr key={name}>
                      <td>{name}</td>
                      <td>{row.queries}</td>
                      <td>{metric(row["recall@5"])}</td>
                      <td>{metric(row.mrr)}</td>
                      <td>{metric(row.em)}</td>
                      <td>{metric(row.f1)}</td>
                      <td>{metric(row.judge_accuracy)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>

          <section className="result-block">
            <h3>Per query</h3>
            <div className="table-wrap">
              <table className="eval">
                <thead>
                  <tr>
                    <th>QID</th>
                    <th>Hop</th>
                    <th>Pertanyaan</th>
                    <th>Gold</th>
                    <th>Jawaban</th>
                    <th>R@5</th>
                    <th>MRR</th>
                    <th>EM</th>
                    <th>F1</th>
                    <th>Judge</th>
                  </tr>
                </thead>
                <tbody>
                  {report.records.map((row) => (
                    <tr key={row.qid}>
                      <td>{row.qid}</td>
                      <td>{row.hops}</td>
                      <td className="cell-question">
                        {row.question}
                        <div className="cell-links">
                          {row.retrieved?.slice(0, 3).map((entryId) => (
                            <button
                              key={entryId}
                              type="button"
                              className="link"
                              onClick={() => onSelect(entryId)}
                            >
                              {entryId}
                            </button>
                          ))}
                        </div>
                      </td>
                      <td>{row.gold_answer}</td>
                      <td className="cell-question">{row.answer ?? "-"}</td>
                      <td>{metric(row["recall@5"])}</td>
                      <td>{metric(row.mrr)}</td>
                      <td>{metric(row.em)}</td>
                      <td>{metric(row.f1)}</td>
                      <td>
                        {row.judge_correct === undefined ? "-" : row.judge_correct ? "benar" : "salah"}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <p className="browse-count">Hasil disimpan di {report.output}</p>
          </section>
        </>
      )}
    </>
  );
}
