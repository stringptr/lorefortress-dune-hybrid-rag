# Experiment Summary — Graph RAG over Lore Fortress Dune

Rangkuman semua eksperimen (E1–E9) untuk laporan. Setiap bagian mencantumkan **perintah persis**, **file bukti**, dan **angka**. Salinan file di folder `E*` adalah arsip rapi per eksperimen; **salinan root tetap ada** agar CLI (`hybridrag compare`, `ragas`, dll.) tetap jalan tanpa ubah kode. Run baru menulis ke root dengan nama default — pindah manual ke folder E setelahnya.

## Setup (sama untuk semua eksperimen)

| Komponen | Nilai |
|---|---|
| Korpus | 433 halaman, 488.196 kata, 4.930 chunk |
| Embedding | `BAAI/bge-base-en-v1.5` (768-d), koleksi Qdrant per-signature |
| Generator | `hf.co/Qwen/Qwen2.5-1.5B-Instruct-GGUF:Q4_K_M` (Ollama lokal, GPU) |
| Enrichment | `hf.co/bartowski/Qwen2.5-7B-Instruct-GGUF:Q4_K_M` — 433/433 halaman, 1.936 triple valid, 19 label relasi terisi |
| Graph final | mode `both` (kartu + LLM), 433 Entry + 613 Entity, 1.937 edge semantik |
| Gold set | 94 query (41 hop-1 / 30 hop-2 / 23 hop-3), `gold/queries.csv` |
| Metrik | hit@K, recall@K, precision@K, mrr@K (K=3/5/10) + mrr tak-dipotong, entry-level qrels |
| Hardware | mesin lokal (Neo4j 7687, Qdrant 6333, Ollama 11434 + GPU) |

Latensi retrieval sudah bebas bias startup: model embedding/reranker lazy-singleton, satu driver Bolt dipakai ulang antar query.

---

## E1 — Vector vs Graph vs BM25 vs Hybrid (retrieval-only)

Perintah: `hybridrag evaluate --method {vector|graph|bm25|hybrid}`
Bukti: `results/E1_retrieval/*.summary.json` (root: `*.summary.json`)

| Metode | mrr@3 | mrr@10 | hit@3 | hit@10 | recall@10 | p50 latensi |
|---|---|---|---|---|---|---|
| bm25 | 0,840 | **0,855** | 0,904 | 0,979 | 0,508 | **3 ms** |
| graph | 0,817 | 0,826 | 0,894 | 0,979 | 0,605 | 74 ms |
| vector | 0,700 | 0,732 | 0,777 | 0,957 | 0,528 | 49 ms |
| **hybrid** | **0,844** | 0,854 | **0,936** | **0,989** | **0,700** | 131 ms |

Bacaan: hybrid menang recall@10 (+19 poin di atas bm25) dan hit@3; mrr@10 bm25 nyaris setara (judul disebut di query langsung naik peringkat). Graph memberi recall yang tidak bisa diberi bm25; vector memberi ranking yang tidak bisa diberi graph — RRF mengambil keduanya.

## E2 — Single vs Multi-hop (hybrid + `--generate --judge`)

Perintah: `hybridrag evaluate --method hybrid --generate --judge`
Bukti: `results/E2_hops/hybrid.generate.judge.*`

| Hop | n | hit@3 | mrr@10 | EM | F1 | judge accuracy |
|---|---|---|---|---|---|---|
| 1 | 41 | 0,854 | 0,746 | 0,317 | 0,372 | 0,390 |
| 2 | 30 | **1,000** | 0,939 | 0,067 | 0,164 | 0,067 |
| 3 | 23 | **1,000** | 0,942 | 0,043 | 0,053 | 0,043 |
| **total** | 94 | 0,936 | 0,854 | 0,170 | 0,226 | 0,202 |

Bacaan: **retrieval menyelesaikan multi-hop** (target selalu ada di top-3 untuk hop 2–3); yang gagal adalah generator 1,5B — akurasi answernya runtuh 39% → 6,7% → 4,3% seiring hop. Bottleneck jawaban ada di generasi, bukan retrieval.

## E3 — Graph Traversal Latency (`bench traverse --depth 1 2 3 --repeats 5`)

> **Pembaruan menunggu rerun** (commit `c263639`): E3 kini berjalan atas **set 10 query seed** (House Atreides, Arrakis, Paul Atreides, Bene Gesserit, Alia Atreides, Battle of Giedi Prime, Caladan, Abulurd Harkonnen, Rayna Butler, "Ghola atau Axlotl tank") dengan interleaving attempt-major dan breakdown `per_query` — tabel di bawah masih hasil satu query lama, akan diganti setelah rerun dengan services hidup.

Bukti: `results/E3_traverse/bench_traverse.json` (Cypher-only, satu driver, query "House Atreides")

| Depth | Cold | p50 | p95 |
|---|---|---|---|
| 1 | 148,2 ms | **58,4 ms** | 59,0 ms |
| 2 | 67,0 ms | **67,0 ms** | 69,2 ms |
| 3 | 1.088,8 ms | **1.002,5 ms** | 1.014,9 ms |

Bacaan: depth-3 ~15× depth-2 — dari hub besar (House Atreides), 3 hop mencakup hampir seluruh komponen graph (korpus kecil, diameter pendek), jadi biayanya eksplorasi near-full component, bukan inefisiensi. Cold depth-3 termasuk kompilasi query pertama.

## E4 — Latensi per Tahap (`bench stages --limit 10`)

Bukti: `results/E4_stages/bench_stages.json` — p50 per stage, metode hybrid:

| Tahap | p50 | Tahap | p50 |
|---|---|---|---|
| graph_s | 67,5 ms | context_s (ambil chunk) | 97,8 ms |
| vector_s | 45,9 ms | llm_s (generate) | 417,5 ms |
| fusion_s | ~0 ms | retrieval_total_s | 212,4 ms |
| | | total_s | 629,9 ms |

Bacaan: fusi RRF gratis; biaya dominan ada di LLM. `retrieval_total_s` disediakan terpisah agar perbandingan latensi retrieval tidak tercampur LLM. p95 llm_s ~7 s = spike cold model.

## E5 — Pertumbuhan (`bench growth --subset 25 50 100 --relations both --yes`)

Bukti: `results/E5_growth/bench_growth.json` — query set latensi dipin di subset terkecil (tetap antar subset), koleksi Qdrant per-signature sehingga korpus penuh tidak rusak.

| Subset | Entry | Entity | Edge semantik utama | qdrant_active | graph p50 | hybrid p50 |
|---|---|---|---|---|---|---|
| 25% | 108 | 816 | MENTIONS 592 · RELATED_TO 686 | 482,57 MB | 14,1 ms | 64,5 ms |
| 50% | 216 | 743 | MENTIONS 1.922 · RELATED_TO 1.894 | 482,61 MB | 12,7 ms | 67,5 ms |
| 100% | 433 | 613 | MENTIONS 6.410 · RELATED_TO 5.363 | 482,68 MB | 70,8 ms | 132,8 ms |

Bacaan: graph tumbuh sublinear di awal (Entity justru menyusut — nama LLM makin banyak resolve ke Entry nyata), lalu latensi naik di 100% saat komponen graph padat. `qdrant_active` hampir konstan karena volume preallocated — yang tumbuh justru jumlah poin/koleksi, bukan byte. Edge struktural (CITES/HAS_FACT/WRITTEN_BY) tumbuh linear dengan halaman.

## E7 — RAGAS (`hybridrag ragas --input results/hybrid.jsonl`, 94 sampel)

Judge: `hf.co/Qwen/Qwen2.5-3B-Instruct-GGUF:Q4_K_M` (non-thinking), embedding `nomic-embed-text`. Bukti: `results/E7_ragas/ragas_hybrid_summary.json`

| Metrik | Nilai | Bacaan |
|---|---|---|
| faithfulness | 0,356 | jawaban 1,5B sebagian besar tidak didukung konteks (halusinasi) |
| answer_relevancy | 0,149 | jawaban melebar dari pertanyaan |
| context_precision | 0,221 | cermin precision@10 retrieval (0,225) — gold tenggelam di 10 chunk |
| context_recall | **0,707** | validasi silang recall@10 (0,697) — implementasi metrik saling mengonfirmasi |

## E9 — Closed-book (`evaluate --method hybrid --mode closed-book --judge`)

Bukti: `results/E9_closed_book/hybrid.closed_book.*`

| Kondisi | EM | F1 | judge accuracy |
|---|---|---|---|
| RAG (E2) | 0,170 | 0,226 | 0,202 |
| **closed-book** | **0,021 (2/94)** | 0,101 | **0,085 (8/94)** |

Bacaan: tanpa retrieval, generator 1,5B hampir selalu salah — kontaminasi pengetahuan korpus di bobot model kecil; hampir seluruh akurasi jawaban berasal dari pipeline RAG (2,4× lipat).

## E6 — Ekstraksi P/R

**Belum diukur** — menunggu anotasi manual `gold/extraction/gold.csv` (0/433), lalu `hybridrag check-extraction` dan `hybridrag score-extraction`. Cache enrich penuh (433 halaman, 7B) sudah siap.

## E8 — Ablasi (parsial)

Weighted-RRF tersedia via env `HYBRID_GRAPH_WEIGHT` (default 1.0); rerank on/off via `--rerank/--no-rerank`. Sweep penuh belum dijalankan.

---

## Catatan Metodologis (untuk laporan)

1. **Fairness latensi**: model embedding/reranker dan driver Bolt di-cache proses — perbedaan antar metode adalah algoritma, bukan startup.
2. **Seed-pinning**: retriever graph menaruh seed di rank 1 (desain sengaja, diakui sebagai limitation); mrr graph sedikit diuntungkan oleh ini.
3. **hit@5 == hit@10 & mrr@5 == mrr@10**: artefak normal — retrieval mengembalikan tepat 10 item, bukan bug.
4. **Depth-3 dilaporkan apa adanya** (E3): biaya legitimate eksplorasi near-full graph; tidak ada pembatasan tipe edge di tengah eksperimen.
5. **Hub Entity**: edge LLM ke nama unresolved membuat node `entity:human` berdegree 71 pasca-reload; traversal `graph_entries` menyaring interior Entry-only sehingga hub ini tidak menjembatani entry tak berkaitan (terverifikasi: q0008 tetap top-1 arrakis).
6. **Judge RAGAS kecil**: Qwen2.5-3B kadang gagal parsing (di-retry ragas) dan answer_relevancy hanya memperoleh 1 dari 3 generasi variasi — angka relevancy (0,149) bergantung kapabilitas judge; sebut sebagai keterbatasan.
7. **Judge non-thinking wajib**: OpenAI-compatible route Ollama mengabaikan `think:false`; judge thinking (Qwen3.5 GGUF) menghabiskan budget token di reasoning → timeout + NaN. (Judge 2B Qwen3.5 yang pernah dipakai juga rusak: output gibberish repetitif bahkan via API natif.)
8. **ENRICH_MODEL harus cocok dengan cache** (`data/llm`, 7B bartowski dari Colab); model beda = re-extract 433 halaman otomatis (perilaku stale-cache yang disengaja).
9. **Angka E9**: 8/94 judge-correct (5 di hop-1, 3 di hop-2, **0 di hop-3**); jangan tulis "nol sempurna", tulis "8,5% dan runtuh ke 0 di hop tertinggi".
10. **E2 vs E7**: faithfulness RAGAS rendah (0,356) sejalan dengan EM rendah — konsisten: generator kecil menggulat di luar konteks.

## Reproduksi cepat

```sh
uv run pytest -q                                    # 123 lulus (3 integration live)
uv run hybridrag evaluate --method hybrid           # E1 retrieval-only
uv run hybridrag evaluate --method hybrid --generate --judge   # E2
uv run hybridrag bench traverse --depth 1 2 3 --repeats 5      # E3
uv run hybridrag bench stages --limit 10                       # E4
uv run hybridrag bench growth --subset 25 50 100 --relations both --yes  # E5 (destructive)
uv run hybridrag ragas --input results/hybrid.jsonl            # E7 (±1,75 jam)
uv run hybridrag evaluate --method hybrid --mode closed-book --judge  # E9
```
