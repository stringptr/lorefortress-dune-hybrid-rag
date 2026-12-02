import { useEffect, useState } from "react";

const PAGE_SIZE = 60;

export default function Browse({ onSelect }) {
  const [categories, setCategories] = useState([]);
  const [query, setQuery] = useState("");
  const [filters, setFilters] = useState({ q: "", category: "" });
  const [offset, setOffset] = useState(0);
  const [entries, setEntries] = useState([]);
  const [total, setTotal] = useState(0);
  const [status, setStatus] = useState("loading");
  const [loadingMore, setLoadingMore] = useState(false);
  const [error, setError] = useState(null);

  useEffect(() => {
    fetch("/api/categories")
      .then((response) => response.json())
      .then((body) => setCategories(Array.isArray(body) ? body : []))
      .catch(() => setCategories([]));
  }, []);

  useEffect(() => {
    const params = new URLSearchParams({ limit: String(PAGE_SIZE), offset: String(offset) });
    if (filters.q) params.set("q", filters.q);
    if (filters.category) params.set("category", filters.category);

    const append = offset > 0;
    let cancelled = false;
    setError(null);
    if (append) setLoadingMore(true);
    else setStatus("loading");

    fetch(`/api/entries?${params}`)
      .then(async (response) => {
        const body = await response.json();
        if (!response.ok) throw new Error(body.detail ?? `HTTP ${response.status}`);
        return body;
      })
      .then((body) => {
        if (cancelled) return;
        setTotal(body.total);
        setEntries((previous) => (append ? [...previous, ...body.entries] : body.entries));
        setStatus("done");
      })
      .catch((err) => {
        if (cancelled) return;
        setError(err.message);
        setStatus("error");
      })
      .finally(() => {
        if (!cancelled) setLoadingMore(false);
      });

    return () => {
      cancelled = true;
    };
  }, [filters, offset]);

  function applyFilters(next) {
    setOffset(0);
    setFilters(next);
  }

  function handleSubmit(event) {
    event.preventDefault();
    applyFilters({ q: query.trim(), category: filters.category });
  }

  return (
    <>
      <form className="browse-filters" onSubmit={handleSubmit}>
        <input
          value={query}
          onChange={(event) => setQuery(event.target.value)}
          placeholder="Cari judul entri"
          autoComplete="off"
          aria-label="Cari judul entri"
        />
        <select
          value={filters.category}
          onChange={(event) => applyFilters({ ...filters, category: event.target.value })}
          aria-label="Filter kategori"
        >
          <option value="">Semua kategori</option>
          {categories.map((category) => (
            <option key={category.name} value={category.name}>
              {category.name} ({category.count})
            </option>
          ))}
        </select>
        <button type="submit">Terapkan</button>
      </form>

      {status === "loading" && <p className="empty">Memuat entri...</p>}
      {error && <p className="error">{error}</p>}
      {status === "done" && entries.length === 0 && (
        <p className="empty">Tidak ada entri yang cocok.</p>
      )}

      <ul className="entries">
        {entries.map((entry) => (
          <li key={entry.entry_id}>
            <button type="button" className="entry-row" onClick={() => onSelect(entry.entry_id)}>
              <span className="entry-title">{entry.title}</span>
              {entry.subtitle && <span className="entry-sub">{entry.subtitle}</span>}
              <span className="entry-cats">
                {[...new Set(entry.categories)].filter(Boolean).join(" / ")}
              </span>
            </button>
          </li>
        ))}
      </ul>

      {entries.length > 0 && (
        <p className="browse-count">
          Menampilkan {entries.length} dari {total} entri.
        </p>
      )}

      {entries.length > 0 && entries.length < total && (
        <button
          type="button"
          className="load-more"
          onClick={() => setOffset(entries.length)}
          disabled={loadingMore}
        >
          {loadingMore ? "Memuat..." : "Muat lebih banyak"}
        </button>
      )}
    </>
  );
}
