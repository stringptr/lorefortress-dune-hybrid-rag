import { useState } from "react";

const METHODS = [
  ["hybrid", "Hybrid (RRF)"],
  ["vector", "Vector"],
  ["graph", "Graph"],
  ["bm25", "BM25"],
];

const HOP_OPTIONS = [
  ["", "All hops"],
  ["1", "1 hop"],
  ["2", "2 hops"],
  ["3", "3 hops"],
];

function metric(value, digits = 3) {
  return typeof value === "number" ? value.toFixed(digits) : "-";
}

function methodLabel(value) {
  const found = METHODS.find(([key]) => key === value);
  return found ? found[1] : value;
}

function download(content, filename, type) {
  const url = URL.createObjectURL(new Blob([content], { type }));
  const anchor = document.createElement("a");
  anchor.href = url;
  anchor.download = filename;
  anchor.click();
  URL.revokeObjectURL(url);
}

function csvCell(value) {
  const text = value == null ? "" : String(value);
  return `"${text.replace(/"/g, '""')}"`;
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
  const [compare, setCompare] = useState(null);
  const [comparing, setComparing] = useState(false);
  const [error, setError] = useState(null);

  async function requestReport(target, withAnswers) {
    const response = await fetch("/api/evaluate", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        method: target,
        limit: Number(limit),
        hop: hop ? Number(hop) : null,
        depth: Number(depth),
        rerank,
        generate: withAnswers && generate,
        judge: withAnswers && judge,
      }),
    });
    const body = await response.json();
    if (!response.ok) throw new Error(body.detail ?? `HTTP ${response.status}`);
    return body;
  }

  async function handleSubmit(event) {
    event.preventDefault();

    setStatus("loading");
    setError(null);

    try {
      const body = await requestReport(method, true);
      setReport(body);
      setStatus("done");
    } catch (err) {
      setReport(null);
      setError(err.message);
      setStatus("error");
    }
  }

  async function runComparison() {
    setComparing(true);
    setCompare([]);
    setError(null);

    try {
      const bodies = [];
      for (const [value] of METHODS) {
        bodies.push(await requestReport(value, false));
        setCompare([...bodies]);
      }
    } catch (err) {
      setError(err.message);
    } finally {
      setComparing(false);
    }
  }

  function downloadJson() {
    const payload = { method: report.method, summary: report.summary, records: report.records };
    download(
      JSON.stringify(payload, null, 2),
      `eval-${report.method}-${Date.now()}.json`,
      "application/json",
    );
  }

  function downloadCsv() {
    const columns = [
      "qid",
      "hops",
      "type",
      "question",
      "gold_answer",
      "answer",
      "retrieved",
      "recall@5",
      "mrr",
      "em",
      "f1",
      "judge_correct",
    ];
    const lines = [columns.join(",")];
    for (const row of report.records) {
      lines.push(
        columns
          .map((column) => {
            const value = row[column];
            return csvCell(Array.isArray(value) ? value.join(";") : value);
          })
          .join(","),
      );
    }
    download(
      lines.join("\n"),
      `eval-${report.method}-${Date.now()}.csv`,
      "text/csv",
    );
  }

  return (
    <>
      <form className="browse-filters eval-form" onSubmit={handleSubmit}>
        <select value={method} onChange={(event) => setMethod(event.target.value)} aria-label="Method">
          {METHODS.map(([value, label]) => (
            <option key={value} value={value}>
              {label}
            </option>
          ))}
        </select>

        <label className="inline-field">
          Count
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
          Answer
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

        <button type="submit" disabled={status === "loading" || comparing}>
          {status === "loading" ? "Evaluating..." : "Evaluate"}
        </button>

        <button
          type="button"
          className="secondary"
          onClick={runComparison}
          disabled={status === "loading" || comparing}
        >
          {comparing ? "Comparing..." : "Compare methods"}
        </button>
      </form>

      {status === "loading" && (
        <p className="empty">
          Running the evaluation. Generative answers can take several minutes.
        </p>
      )}
      {error && <p className="error">{error}</p>}

      {status === "idle" && (
        <p className="empty">
          Evaluation uses the gold set. Start with 10 queries for a quick demo.
        </p>
      )}

      {compare && compare.length > 0 && (
        <section className="result-block">
          <h3>Method comparison (retrieval-only)</h3>
          <div className="table-wrap">
            <table className="eval">
              <thead>
                <tr>
                  <th>Method</th>
                  <th>Query</th>
                  <th>R@3</th>
                  <th>R@5</th>
                  <th>R@10</th>
                  <th>MRR</th>
                  <th>p50</th>
                </tr>
              </thead>
              <tbody>
                {compare.map((row) => (
                  <tr
                    key={row.method}
                    className={report?.method === row.method ? "row-click active" : "row-click"}
                    onClick={() => {
                      setReport(row);
                      setMethod(row.method);
                      setStatus("done");
                    }}
                  >
                    <td>{methodLabel(row.method)}</td>
                    <td>{row.summary.queries}</td>
                    <td>{metric(row.summary["recall@3"])}</td>
                    <td>{metric(row.summary["recall@5"])}</td>
                    <td>{metric(row.summary["recall@10"])}</td>
                    <td>{metric(row.summary.mrr)}</td>
                    <td>{metric(row.summary.latency_p50_s)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          <p className="browse-count">
            Numbers exclude generative answers. Click a row for per-query detail.
          </p>
        </section>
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
                    <th>Question</th>
                    <th>Gold</th>
                    <th>Answer</th>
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
                        {row.judge_correct === undefined
                          ? "-"
                          : row.judge_correct
                            ? "correct"
                            : "incorrect"}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <div className="downloads">
              <button type="button" className="secondary" onClick={downloadJson}>
                Download JSON
              </button>
              <button type="button" className="secondary" onClick={downloadCsv}>
                Download CSV
              </button>
            </div>
            <p className="browse-count">Results saved to {report.output}</p>
          </section>
        </>
      )}
    </>
  );
}
