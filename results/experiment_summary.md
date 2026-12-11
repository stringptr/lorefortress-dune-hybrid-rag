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

**Signifikansi** (`E1_retrieval/significance.md`; 94 pasangan, 10.000 bootstrap, Wilcoxon + koreksi Holm): CI 95% recall@10 hybrid [0,637; 0,762] vs bm25 [0,440; 0,577] **tidak tumpang tindih** — keunggulan recall hybrid signifikan. Wilcoxon mrr: hybrid > vector signifikan (p≈0,02, Holm); hybrid ≈ bm25 dan hybrid ≈ graph **tidak signifikan** di mrr (p=0,9–1,0) — keunggulan hybrid ada di coverage (recall), bukan peringkat teratas.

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

Perintah: default kini menjalankan **set 10 query seed** (House Atreides, Arrakis, Paul Atreides, Bene Gesserit, Alia Atreides, Battle of Giedi Prime, Caladan, Abulurd Harkonnen, Rayna Butler, "Ghola atau Axlotl tank") dengan interleaving attempt-major (semua query kebagian plan-cache yang sama per attempt; cold = sampel attempt-0 per query).
Bukti: `results/E3_traverse/bench_traverse.json` — n=50 sampel per depth (10 query × 5 warm).

| Depth | Cold (median) | p50 | p95 |
|---|---|---|---|
| 1 | 45,5 ms | **44,0 ms** | 46,1 ms |
| 2 | 54,7 ms | **55,8 ms** | 65,6 ms |
| 3 | 909,7 ms | **872,9 ms** | 2.209,2 ms |

Spread antar query di depth-2 (p50): Rayna Butler 45,6 ms ← halaman pinggiran → Bene Gesserit 65,6 ms ← hub terpadat — selisih ~1,4×; komposisi neighborhood, bukan ukuran halaman, yang menentukan latensi traversal.

Bacaan: depth-3 ~16× depth-2 — 3 hop dari hub mencakup hampir seluruh komponen graph (korpus kecil, diameter pendek), jadi biayanya eksplorasi near-full component, bukan inefisiensi. p95 depth-3 (2,2 s) = satu query dengan komponen paling lebar.

## E4 — Latensi per Tahap (`bench stages` — seluruh 94 qrels, dengan warm-up)

Perintah: `hybridrag bench stages` (tanpa `--limit`; pass warm-up dibuang sebelum pengukuran sehingga tidak ada model load yang jatuh ke sampel pertama).
Bukti: `results/E4_stages/bench_stages.json` — n=94 per metode.

| Metode | retrieval_total p50 | retrieval_total p95 | llm_s p50 | llm_s p95 | llm_s outlier terburuk |
|---|---|---|---|---|---|
| bm25 | **107,1 ms** | 117,4 ms | 404,0 ms | 908,3 ms | ~7 s |
| graph | 160,9 ms | 195,2 ms | 401,8 ms | 1.600,0 ms | ~12 s |
| vector | 163,1 ms | 181,0 ms | 419,8 ms | 1.306,6 ms | ~13 s |
| hybrid | 216,0 ms | 260,9 ms | 376,5 ms | 916,2 ms | ~12 s |

Bacaan: fusi RRF gratis; overhead hybrid vs graph ≈ +55 ms (vector paralel); biaya generasi ~0,4 s stabil. Outlier llm_s tinggal jawaban yang menggenapi cap 800 token (~7–13 s pada throughput GPU) — cold start model sudah dihilangkan oleh warm-up (run lama tanpa warm-up: p95 92 s).

## E5 — Pertumbuhan (`bench growth --subset 10 25 50 100 --relations both --yes`)

Bukti: `results/E5_growth/bench_growth.json` — 40 latency queries dipin sejak subset terkecil (tetap antar subset), koleksi Qdrant per-signature, storage diukur per komponen.

| Subset | Entry | Total node | Edge semantik | neo4j_database | qdrant_segments | graph p50 | hybrid p50 |
|---|---|---|---|---|---|---|---|
| 10% | 43 | 1.122 | 1.936 | 10,98 MB | 2,3 MB | 5,0 ms | 72,7 ms |
| 25% | 108 | 1.358 | 1.936 | 11,10 MB | 5,2 MB | 6,3 ms | 68,3 ms |
| 50% | 216 | 1.759 | 1.936 | 11,27 MB | 9,9 MB | 11,5 ms | 73,7 ms |
| 100% | 433 | 2.480 | 1.937 | 11,52 MB | 19,2 MB | 66,0 ms | 127,9 ms |

Bacaan: pertumbuhan nyata hanya di **edge struktural + poin Qdrant** (qdrant_segments tumbuh ~8×); `neo4j_database` nyaris konstan (volume preallocated, logical store tumbuh 0,5→1,5 MB). **Caveat E5**: edge LLM dimuat dari cache penuh (1.936 konstan antar subset — tidak diskalakan per subset), jadi kurva latensi 10–50% terutama mencerminkan edge struktural. Latensi melonjak di 100% saat komponen graph padat (MENTIONS 6.410, RELATED_TO 5.363).

## E7 — RAGAS (4 metode × 94 sampel, judge non-thinking Qwen2.5-3B)

Perintah: `hybridrag ragas --input results/<m>.generate.jsonl --output ragas_<m>_summary.json` untuk m ∈ {vector, bm25, graph, hybrid} — judge tetap di semua metode (syarat rubric).
Bukti: `results/E7_ragas/ragas_{m}_summary.json` — `metric_n` = jumlah sel non-NaN (parsing JSON judge 3B kadang gagal; mean hanya dari sel berhasil).

| Metode | faithfulness | answer_relevancy | context_precision | context_recall | n faithfulness |
|---|---|---|---|---|---|
| vector | 0,330 | 0,158 | 0,232 | 0,686 | 56/94 |
| bm25 | 0,435 | 0,173 | 0,212 | 0,666 | 54/94 |
| graph | 0,352 | 0,158 | 0,183 | 0,712 | **49/94** |
| hybrid | 0,354 | 0,191 | 0,215 | 0,707 | 52/94 |

Bacaan: `context_recall` semua metode (0,67–0,71) konsisten dengan recall@10 retrieval — validasi silang antar implementasi. `context_precision` rendah di semua metode: gold tenggelam di antara ±20 chunk konteks. faithfulness rendah (0,33–0,44) = jawaban 1,5B tidak sepenuhnya didukung konteks. **Caveat**: sel faithfulness yang lolos parsing hanya ~52–60% — angka faithfulness paling rapuh terhadap kualitas judge; opsi eskalasi judge 7B tersedia bila dosen menuntut sampel penuh.

## E9 — Closed-book (`evaluate --method hybrid --mode closed-book --judge`)

Bukti: `results/E9_closed_book/hybrid.closed_book.*`

| Kondisi | EM | F1 | judge accuracy |
|---|---|---|---|
| RAG (E2) | 0,170 | 0,226 | 0,202 |
| **closed-book** | **0,021 (2/94)** | 0,101 | **0,085 (8/94)** |

Bacaan: tanpa retrieval, generator 1,5B hampir selalu salah — kontaminasi pengetahuan korpus di bobot model kecil; hampir seluruh akurasi jawaban berasal dari pipeline RAG (2,4× lipat).

## E6 — Ekstraksi P/R (62 halaman teranotasi, prediksi = cache 7B bartowski)

Perintah: `hybridrag gold score-extraction` setelah anotasi manual `gold/extraction/gold.csv` (62/433 halaman; rubrik: subjek di-anchor ke judul halaman, `evidence` verbatim wajib).
Bukti: `results/E6_extraction/extraction.summary.json` (per-halaman di `extraction.jsonl`)

| Sisi | Precision | Recall | F1 | TP | Prediksi | Gold |
|---|---|---|---|---|---|---|
| **Relasi** | 0,080 | 0,071 | **0,075** | 23 | 286 | 326 |
| **Entitas** | 0,477 | 0,270 | 0,345 | 146 | 306 | 540 |

**Dekomposisi 303 gold-miss relasi**:

| Kategori | Jumlah | Contoh |
|---|---|---|
| Tidak ada prediksi berlabel sama | **254 (84%)** | validator evidence-verbatim menolak ~12 dari ~16 kandidat per halaman (median keep 4; 40 halaman 0 prediksi) |
| Pasangan sama, label salah | 28 | gold `MEMBER_OF_HOUSE House Atreides` → pred `HAS_MENTOR` |
| Varian nama objek | 13 | gold `Shaddam Corrino IV` vs pred `Shaddam IV` |
| Varian nama subjek | 8 | gold `Sardaukar` vs pred `Arrakis` |

**Verdict metodologi**: enum gold cocok 100% dengan `LLM_RELATIONS`; `normalize` simetris untuk gold dan prediksi; anchoring gold selaras dengan perilaku prediksi; varian nama ~7% miss. **Penyebab dominan F1 0,075 ada di pipeline ekstraksi**: validator evidence-verbatim memangkas recall (median keep 4/halaman), dan triple yang lolos sering salah label atau salah fakta.

## E8 — Ablasi rerank (hybrid, 94 qrels, retrieval-only)

Bukti: `results/E8_ablation/hybrid.rerank.*` (ON) vs `E1_retrieval/hybrid.retrieval_only.summary.json` (OFF).

| Kondisi | mrr@3 | mrr@10 | hit@3 | recall@10 | latensi p50/query |
|---|---|---|---|---|---|
| rerank OFF | 0,844 | 0,854 | 0,936 | 0,700 | 131 ms |
| **rerank ON** | **0,858** | **0,869** | 0,936 | 0,700 | **18,9 s** |

Bacaan: reranker (cross-encoder) memberi +0,015 mrr@10 dengan biaya **145× lipat** latensi — tidak sepadan untuk penggunaan interaktif; layak hanya jika kualitas ranking di top-3 adalah target mutlak. Weighted-RRF tetap tersedia via `HYBRID_GRAPH_WEIGHT` untuk ablation fusi.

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
10. **E2 vs E7**: faithfulness RAGAS rendah (0,33–0,44 di semua metode) sejalan dengan EM rendah — konsisten: generator kecil menggulat di luar konteks.

## Reproduksi cepat

```sh
uv run pytest -q                                    # 130 lulus (3 integration live saat services hidup)
uv run hybridrag evaluate --method hybrid           # E1 retrieval-only; significance: hybridrag significance
uv run hybridrag evaluate --method hybrid --generate --judge   # E2
uv run hybridrag bench traverse --depth 1 2 3 --repeats 5      # E3 (default: set 10 query)
uv run hybridrag bench stages                       # E4 (seluruh 94 qrels, dengan warm-up)
uv run hybridrag bench growth --subset 10 25 50 100 --relations both --yes  # E5 (destructive)
uv run hybridrag ragas --input results/<m>.generate.jsonl --output ragas_<m>_summary.json  # E7 per metode (±1,75 jam)
uv run hybridrag gold score-extraction              # E6
uv run hybridrag evaluate --method hybrid --mode closed-book --judge  # E9
```
