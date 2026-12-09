# Penilaian Kelayakan dan Rencana Project Graph RAG (Dataset Dune, lorefortress.com)

## Ketentuan Project (Slide Dosen)

Graph RAG ( Connecting Graph database to Vector )

Eksperimen | Metrik
Vector vs Graph vs Hybrid | Recall@K, MRR
Single-hop vs Multi-hop queries | Answer accuracy
Graph traversal | Query latency
Graph + Vector integration | End-to-end retrieval latency
Pertumbuhan jumlah node dan edge | Latency, storage size
Entity/relationship extraction | Precision, recall
Generative answer (jika menggunakan LLM) | RAGAS Faithfulness, Response Relevancy

Untuk RAGAS, gunakan minimal empat metrik berikut:
Faithfulness: Seberapa jauh klaim dalam jawaban didukung oleh konteks yang ditemukan.
Response Relevancy: Seberapa relevan jawaban terhadap pertanyaan.
Context Precision: Seberapa baik konteks yang relevan diprioritaskan dalam hasil retrieval.
Context Recall: Seberapa lengkap informasi yang diperlukan berhasil ditemukan.

## Keputusan Terkunci dan Konfigurasi

Keputusan berikut sudah final; parameter yang bisa diubah dibaca dari `.env` dan dapat dioverride lewat flag CLI.

| Komponen | Keputusan | Default / catatan |
|---|---|---|
| Graph DB | Neo4j (community) | `NEO4J_URI`, `NEO4J_USER`, `NEO4J_PASSWORD` |
| Vector DB | Qdrant `v1.20.2`, HTTP 6333 | `QDRANT_URL`, `QDRANT_COLLECTION=chunks`; cosine, dimensi mengikuti model |
| Embedding | `BAAI/bge-base-en-v1.5` (fastembed, 768-d) | satu model untuk semua eksperimen (`EMBED_MODEL`) |
| LLM ekstraksi & generator | `qwen3:1.7b` via Ollama (OpenAI-compatible), suhu 0 | `LLM_MODEL`; cache per halaman |
| LLM judge RAGAS | wajib berbeda dari generator | `RAGAS_JUDGE_MODEL` (default `qwen3:8b`) |
| Chunking | configurable | `CHUNK_TARGET=700` karakter, `CHUNK_OVERLAP=0`; flag `embed --chunk-target/--chunk-overlap` |
| Rerank | configurable, default nonaktif | `RERANK_ENABLED=false`, `RERANK_MODEL=BAAI/bge-reranker-base`; flag `ask --rerank/--no-rerank` |
| Orkestrasi | pipeline kustom Python (`scripts/`) | bukan LlamaIndex/LangChain, agar latensi per tahap terukur |
| Data | lokal, `data/` gitignored | korpus tidak diredistribusi |

Catatan chunking: slide dosen menyebut 300–500 token + overlap. Default 700 karakter (≈175 token) adalah granularitas per-section; untuk memenuhi target token, set `CHUNK_TARGET=1400–2000` dan `CHUNK_OVERLAP=200`, lalu laporkan nilai yang dipakai bersama hasil.

## A. Penilaian Kelayakan Data

**Kesimpulan: layak, dengan skor sekitar 8/10**, dengan beberapa catatan yang harus ditangani sejak awal.

### Kelebihan

| Aspek | Penilaian |
|---|---|
| **Kepadatan relasi** | Sangat tinggi: keluarga, House, planet, organisasi (Bene Gesserit, Fremen, Guild), peristiwa, dan tokoh saling terhubung. Ini ideal untuk graph. |
| **Multi-hop alami** | Pertanyaan seperti "Siapa kakek dari penguasa yang menaklukkan Arrakis setelah Harkonnen?" memang butuh penelusuran relasi. Ini sesuai dengan eksperimen single-hop vs multi-hop. |
| **Ambiguitas entitas** | Paul Atreides = Muad'Dib = Usul = Kwisatz Haderach. Ini menguji kualitas *entity resolution*, yang menarik secara akademik. |
| **Domain tertutup** | Ground truth bisa dibuat secara manual, dan pertanyaan bisa dikontrol. |
| **Skala fleksibel** | Bisa dipecah menjadi subset 10%/25%/50%/100% untuk eksperimen pertumbuhan node/edge. |

### Risiko dan Kelemahan (Perlu Diwaspadai)

1. **Kontaminasi pengetahuan LLM.** Dune sangat terkenal, jadi LLM bisa menjawab dengan benar dari memori parametrik tanpa konteks. Akibatnya Faithfulness dan Answer Accuracy bisa menyesatkan, dan keunggulan Graph RAG bisa tidak terlihat. **Solusi:** tambahkan baseline *closed-book* (tanpa retrieval), dan prompt generator dengan aturan "jawab hanya dari konteks". Beberapa pertanyaan sebaiknya diarahkan ke detail obscure atau spesifik wiki yang tidak mungkin dihafal LLM.
2. **Ukuran data sudah diukur.** 433 halaman `/dune`, 488.196 kata (≈650 ribu token), 4.930 chunk, 253 halaman dengan kartu fakta (1.364 baris fakta), 116 edge semantik kartu. Ukuran ini cukup untuk eksperimen E5 (subset 25/50/100%) tanpa augmentasi sintetis.
3. **Legal dan etika — sudah ditangani.** `robots.txt` mengizinkan crawl; ToS melarang scraping wholesale, redistribusi, dan training model. Korpus disimpan lokal di `data/` (gitignored); repo hanya berisi skrip, ID, dan gold set. `data/raw/manifest.json` menyimpan `source_url`, `author`, waktu ambil, dan hash.
4. **Kualitas teks scrape.** Parser hanya mengambil `.prose-article`, TL;DR, dan FAQ (bukan navigasi/iklan/footer); body coverage 100% dari 433 halaman, 0 kegagalan JSON-LD. Kartu fakta diambil dari JSON-LD `about.additionalProperty`, bukan dari HTML tampilan.
5. **Satu sumber saja.** Bias gaya penulisan dan keterbatasan generalisasi. Ini cukup dicatat sebagai *limitation*, tidak perlu diperbaiki.

---

## B. Rencana Masalah

**Latar belakang.** RAG berbasis vector similarity unggul untuk pencarian semantik tetapi lemah pada pertanyaan yang jawabannya tersebar di beberapa dokumen dan membutuhkan penalaran relasi antar entitas. Graph RAG menambahkan struktur relasional eksplisit, tetapi punya biaya ekstraksi, penyimpanan, dan latensi.

**Rumusan masalah:**

1. Seberapa besar peningkatan kualitas retrieval (Recall@K, MRR) dari pendekatan Graph dan Hybrid dibanding Vector-only?
2. Bagaimana akurasi jawaban pada query single-hop vs multi-hop pada ketiga pendekatan?
3. Bagaimana latensi traversal graph dan latensi end-to-end Hybrid berubah terhadap pertumbuhan graph?
4. Seberapa akurat ekstraksi entitas/relasi otomatis oleh LLM?
5. Bagaimana kualitas jawaban generatif (RAGAS) pada ketiga pendekatan?

**Tujuan.** Membangun sistem Graph RAG pada korpus Dune dan mengevaluasinya secara kuantitatif terhadap baseline vector RAG.

**Hipotesis.**

- H1: Hybrid > Vector ≥/≤ Graph pada Recall@K dan MRR secara keseluruhan.
- H2: Keunggulan Graph/Hybrid membesar pada query multi-hop (≥2 hop), dan tidak signifikan pada single-hop.
- H3: Latensi traversal tumbuh sub-linear terhadap jumlah node jika dibatasi kedalaman (depth ≤3).

---

## C. Arsitektur Sistem

```
[Scraped HTML]
      │
      ▼
 1. Preprocessing (JSON-LD fact card, prose sections, FAQ; chunking configurable)
      │
      ├────────► 2a. Embedding bge-base (768-d) ──► Qdrant (payload: entry_id, section, text)
      │
      └────────► 2b. LLM extraction qwen3:1.7b (schema-guided, cache per halaman,
                        │                         validasi evidence verbatim)
                        ▼
                 3. Entity resolution (judul/slug exact + alias "Other names")
                        │
                        ▼
                 4. Neo4j (Entry, Fact, Category, Author, Source, Entity)
                    Chunk tidak menjadi node; jembatan ke Qdrant = entry_id

─────────────────────  QUERY TIME  ─────────────────────
Query ─► entity linking
          ├─ Vector retriever (Qdrant top-k)                                      [ada]
          ├─ BM25 baseline (sparse, entry-level)                                  [ada]
          ├─ Graph retriever (seed → k-hop Cypher → entry via entry_id)           [ada]
          └─ Hybrid (RRF vector + graph)                                          [ada]
                    │
                    ▼
          Rerank opsional (cross-encoder, RERANK_ENABLED)                         [configurable]
                    │
                    ▼
          LLM generator qwen3:1.7b (context-only) → jawaban + sitasi entry/chunk  [belum]
                    │
                    ▼
          Evaluator (Recall@K, MRR, RAGAS, latency logger)                        [belum]
```

**Stack final:**

- Bahasa: Python 3.12 dengan `uv`.
- Graph: Neo4j di `localhost:7687`; vector: Qdrant di `localhost:6333` (HTTP), keduanya lewat `compose.yaml` (rootless Podman).
- Embedding: `BAAI/bge-base-en-v1.5` via fastembed, 768-d, cosine.
- LLM ekstraksi & generator: `qwen3:1.7b` via Ollama OpenAI-compatible, suhu 0.
- LLM judge RAGAS: `RAGAS_JUDGE_MODEL` (default `qwen3:8b`), wajib berbeda dari generator.
- Orkestrasi: pipeline kustom (`scripts/`), tanpa framework agent.
- Evaluasi: RAGAS, pandas, scipy (ditambahkan saat modul evaluasi dibuat).
- Logging: waktu per tahap (embedding, vector search, traversal, fusi, LLM).

---

## D. Desain Graph

Skema mengikuti bentuk data sumber: setiap halaman punya kartu fakta key/value yang tidak seragam, sehingga node generik `Entry` + `Fact` lebih tepat daripada delapan label bertipe.

### Justifikasi Skema (kenapa `Entry` generik + edge bertipe)

Kandidat alternatif adalah node bertipe (`Person`, `Location`, `Event`, ...). Data menolaknya:

1. **Kartu fakta tidak seragam.** 433 halaman menghasilkan **481 key kartu berbeda, 343 di antaranya hanya dipakai 1 halaman**. Menipe-jadikan node dari key semacam ini menghasilkan 300+ label yang masing-masing nyaris kosong.
2. **Mayoritas halaman tidak punya tipe yang bisa ditaruh.** **180/433 (42%) tanpa kartu sama sekali**; dari 253 yang berkartu, **184 di luar lima label bersih** apa pun (Father/Mother/House/Located/Ruled). Node bertipe memaksa asal-asalan: `Died 10175 AG` bukan Person, bukan Event.
3. **Semantik hidup di edge, bukan di label.** `HAS_FATHER`, `RULED`, `LOCATED_IN` pada edge sudah menjawab "siapa/apa"; label node menambah informasi yang tidak dipakai retriever (traversal menyaring `Entry`-to-`Entry`, bukan per label). Precedent: DBpedia dan Wikidata menipe `Thing`/item generik dan menaruh semantik di properti-relationship; Microsoft GraphRAG juga memakai node generik + edge berdeskripsi.
4. **E6 jadi variabel terkontrol.** Skor ekstraksi (P/R triple) dihitung langsung atas `(subject, relation, object)` LLM tanpa lapisan pemetaan "nama→label" yang bisa salah sendiri; satu-satunya variabel E6 tetap kualitas ekstraksi.
5. **Trade-off diakui.** Skema generik kehilangan query "semua Person" (bisa dijawab via `IN_CATEGORY`), dan membutuhkan disiplin filter traversal — node hub struktural (`Fact`, `Category`, `Author`, `Source`) **harus** dikeluarkan dari jalur traversal, karena satu `IN_CATEGORY` menghubungkan seluruh halaman sekategori (filter `Entry`-only di retriever graph, `Entity` hanya sebagai endpoint `graph_triples`).

### Skema Node

| Label | Isi | Properti kunci |
|---|---|---|
| `Entry` | 433 halaman; tipe dibaca dari kategori | `entry_id` (slug), `title`, `subtitle`, `description`, `url`, `published`, `modified`, `has_card`, `word_count` |
| `Fact` | satu baris kartu `(key, value)`, dipakai bersama antar entry | `fact_id`, `key`, `value` |
| `Category` | 33 nilai `articleSection` (Characters, Great Houses, Planets, ...) | `name` |
| `Author` | penulis halaman | `name` |
| `Source` | buku/sumber yang dikutip | `name`, `description` |
| `Entity` | hanya mode LLM: nama yang tidak cocok dengan entry mana pun | `entity_id`, `name` |

Chunk tidak disimpan sebagai node Neo4j. Chunk hidup di Qdrant dengan payload `entry_id`, `title`, `section`, `text`, `url`; graph↔vector dihubungkan lewat `entry_id` (filter Qdrant), bukan edge `MENTIONS` chunk→entity.

### Skema Relasi

| Relasi | Arah | Sumber | Contoh |
|---|---|---|---|
| `HAS_FACT` | Entry→Fact | kartu | Abulurd → (Father, Quentin Butler) |
| `IN_CATEGORY` | Entry→Category | JSON-LD | House Atreides → Great Houses |
| `WRITTEN_BY` | Entry→Author | halaman | Arrakis → Michael |
| `CITES` | Entry→Source | JSON-LD citation | Abulurd → Dune (appendix) |
| `MENTIONS` | Entry→Entry | prose links | Abulurd → Vorian Atreides |
| `RELATED_TO` | Entry→Entry | followed-from / mentioned-in | `kind` = followed_from / mentioned_in |
| `ALIAS_OF` | Entity→Entry | `gold/aliases.json` (manual) | Muad'Dib → Paul Atreides |
| `HAS_FATHER`, `HAS_MOTHER`, `HAS_GRANDFATHER`, `HAS_GRANDMOTHER`, `HAS_MENTOR` | Entry→Entry | kartu | Abulurd → Quentin Butler |
| `MEMBER_OF_HOUSE` | Entry→Entry | kartu (House/allegiance) | Abulurd → House Harkonnen |
| `HAS_ENEMY` | Entry→Entry | kartu | House Atreides → House Harkonnen |
| `LOCATED_IN`, `PART_OF_SYSTEM` | Entry→Entry | kartu | Arrakis → Canopus |
| `RULED`, `FOUNDED`, `LED`, `HAS_SPECIES` | Entry→Entry | kartu | Paul → House Atreides |
| `ALLY_OF`, `CHILD_OF`, `SIBLING_OF`, `KILLED_BY`, `PARTICIPATED_IN`, `OCCURRED_AT` | Entry/Entity | LLM | Paul → Battle of Arrakeen |

Total 19 tipe relasi semantik + 7 relasi struktural (termasuk `ALIAS_OF` manual). Batas "10–15" pada rancangan awal tidak dipertahankan karena kartu fakta sudah terstruktur dan tipe tambahan dibutuhkan untuk evaluasi multi-hop.

**Provenance dan index:**

- Edge kartu menyimpan `kind='card'`, `key`, `value`.
- Edge LLM menyimpan `source='llm'`, `confidence`, `evidence` (verbatim), `section`, `model`; nama yang tidak cocok menjadi node `Entity`.
- Edge `ALIAS_OF` menyimpan `kind='manual'` dan entity alias (`Entity.source='manual'`), dibangun dari `gold/aliases.json` saat `load`.
- Constraint unik: `Entry.entry_id`, `Fact.fact_id`, `Category.name`, `Author.name`, `Source.name`, `Entity.entity_id`; index `Fact.key`.
- Qdrant: HNSW cosine, dimensi mengikuti model; query graph→vector memakai filter payload `entry_id`.

### Strategi Retrieval

1. **Vector:** embed query → top-k chunk Qdrant → dedup ke peringkat entry.
2. **BM25:** indeks sparse in-memory dari teks entry (judul berbobot) → peringkat entry; baseline tanpa graph/embedding.
3. **Graph:** entity linking (judul/slug/alias) → node seed → traversal 1–3 hop → entry target; chunk diambil via filter `entry_id`.
4. **Hybrid:** kandidat vector + kandidat graph → Reciprocal Rank Fusion → rerank opsional → top-k.

Semua retriever mengembalikan peringkat **entry**, sehingga qrels entry-level dipakai adil. `retrieve --method vector|graph|bm25|hybrid --k 10 --depth 2` menjalankan satu kueri; pooling audit memakai union keempatnya.

---

## E. Desain Eksperimen

### Persiapan Gold Dataset

- **Query set:** 100 pertanyaan (keputusan anggaran komputasi, deviasi dari 150–200): 33 single-hop, 33 2-hop, 22 3-hop+, 12 agregasi/daftar. Draf LLM dialokasikan 36/36/24/13 kandidat (buffer ±10%) lalu dipangkas saat anotasi/adjudikasi.
- Tiap pertanyaan memiliki: gold answer, gold halaman pendukung, jumlah hop, dan tipe (`fact`/`path`/`list`/`aggregation`).
- Anotasi: 2 LLM anotator independen + 1 LLM adjudicator hanya untuk baris tidak setuju; artefak CSV di `gold/`. Cohen's kappa dilaporkan dari A vs B.
- **Gold ekstraksi:** anotasi manual 50–100 halaman/chunk (entitas dan relasi) untuk menghitung precision/recall.

### Tabel Eksperimen

| # | Eksperimen | Variabel | Metrik | Prosedur singkat |
|---|---|---|---|---|
| E1 | Vector vs Graph vs Hybrid (+ BM25 baseline) | metode retrieval, K ∈ {3,5,10} | Recall@K, MRR@K, Hit@K, Precision@K untuk `fact`/`path`; set Recall/Precision/exact-set untuk `list`/`aggregation` | Jalankan query pada 4 metode, bandingkan pada qrels entry-level yang sudah diaudit pooling |
| E2 | Single vs Multi-hop | jumlah hop (1, 2, 3+) | Answer accuracy (EM/F1 + LLM-judge) | Pecah hasil E1 per kategori hop |
| E3 | Graph traversal | kedalaman 1/2/3, branching | Query latency (p50, p95) | Ukur waktu Cypher saja, 5–10 pengulangan, cache dingin & hangat |
| E4 | Integrasi Graph+Vector | pipeline Vector, Graph, Hybrid | End-to-end retrieval latency (breakdown per tahap) | Instrumentasi waktu embedding, search, traversal, fusi |
| E5 | Pertumbuhan graph | subset 10/25/50/100% (+ augmentasi sintetis jika perlu) | Latency, storage size (MB store + index), jumlah node/edge | Bangun ulang graph per ukuran, ulangi E3/E4 |
| E6 | Ekstraksi entitas/relasi | model LLM/prompt (zero-shot vs schema-guided vs few-shot) | Precision, Recall, F1 (entitas & relasi terpisah) | Bandingkan dengan gold anotasi manual |
| E7 | Jawaban generatif | metode retrieval | RAGAS: **Faithfulness, Response Relevancy, Context Precision, Context Recall** | Sama dengan E1, generator tetap, judge LLM tetap |
| E8 *(tambahan)* | Ablasi | tanpa entity resolution, tanpa rerank, tanpa chunk-link | Δ metrik | Menunjukkan kontribusi tiap komponen |
| E9 *(tambahan)* | Closed-book baseline | tanpa retrieval | Accuracy, Faithfulness | Mengukur kontaminasi pengetahuan LLM |

### Status Implementasi

| Eksperimen | Status | Bukti / modul |
|---|---|---|
| E1 Vector vs Graph vs Hybrid (+ BM25) | terukur | `evaluate --method …`; hit@K, recall@K, precision@K, mrr@K (K=3/5/10) + mrr tak-dipotong, per hop; hasil di `results/*.summary.json`; CI 95% + Wilcoxon Holm: hybrid Recall@10 0,700 mengalahkan graph 0,605 dan vector 0,528, tetapi MRR seri dengan BM25 (0,855) dan graph (0,826) |
| E2 Single vs Multi-hop | terukur | `evaluate --method hybrid --generate --judge` di `results/hybrid.summary.json`; per hop: hit@3 = 1.0 (hop 2–3), judge accuracy 0.39 → 0.067 → 0.043 |
| E3 Graph traversal | terukur | `results/bench_traverse.json`: depth 1/2/3 = 58/67/1002 ms p50 (cold 149/67/1089), satu driver |
| E4 End-to-end latency | terukur | `results/bench_stages.json` — per tahap (`vector_s`, `graph_s`, `fusion_s`, `context_s`, `llm_s`) + `retrieval_total_s` |
| E5 Pertumbuhan graph | terukur | `results/bench_growth.json` — subset 10/25/50/100, query set tetap (n=31 per subset, warm-up), mode=both; storage payload logis Neo4j 515→1.438 KB dan segmen Qdrant 2,15→18,43 MB; graf p50 3,8→42,0 ms, hybrid 33,4→93,2 ms |
| E6 Ekstraksi P/R | menunggu anotasi | `enrich` penuh 433 halaman (cache 7B); sheet `gold/extraction/gold.csv` → `check-extraction` → `score-extraction` |
| E7 RAGAS | terukur | `results/ragas_hybrid_summary.json` (94 sampel, judge non-thinking Qwen2.5-3B): faithfulness 0.356, relevancy 0.149, context_precision 0.221, context_recall 0.707 |
| E8 Ablasi | sebagian | weighted-RRF via `HYBRID_GRAPH_WEIGHT`; rerank on/off via `--rerank` |
| E9 Closed-book | terukur | `results/hybrid_closed_book.summary.json`: EM 0.0, F1 0.022, judge 0.0 — tanpa retrieval model 1.5B tidak pernah benar (tidak ada kontaminasi pengetahuan) |

### Kontrol Metodologi

- Embedding, LLM generator, prompt, suhu, dan hardware **dijaga tetap** antar kondisi.
- Latensi: warm-up dulu, ulang ≥10 kali, laporkan median dan p95, catat spesifikasi mesin.
- Signifikansi statistik: bootstrap CI 95% dan uji berpasangan (Wilcoxon) antar metode — lihat `hybridrag significance` dan `results/significance.md`.
- Seed acak dan versi model/library dicatat untuk reprodusibilitas.
- Judge RAGAS memakai model berbeda dari generator, dan sampel dicek manual untuk validasi.

---

## F. Rencana Pelaksanaan

Rencana 12 minggu dipadatkan menjadi **1 minggu** untuk tiga anggota; rincian peran dan timeline harian ada di [`TASK_SPLIT.md`](TASK_SPLIT.md). Status saat ini:

| Tahap | Status |
|---|---|
| Audit data & statistik korpus | selesai (433 halaman, 488.196 kata) |
| Cleaning, parsing, chunking, embedding, vector baseline | selesai (`scrape`, `parse`, `embed`, `ask`) |
| Skema graph, load Neo4j, kartu fakta | selesai (`load`) |
| Ekstraksi relasi LLM + cache + validasi | selesai (`enrich`); kualitas belum diukur (E6) |
| Entity resolution alias | sebagian (exact title + kartu "Other names" + kamus `gold/aliases.json` + edge `ALIAS_OF`); fuzzy matching & verifikasi LLM belum |
| Graph, Hybrid & BM25 retriever | selesai (`retrieve`); graph/hybrid belum diuji dengan Neo4j/Qdrant hidup |
| Generator + closed-book | belum |
| Gold query set | draf 109 kandidat; anotasi 2 LLM + adjudicator belum dijalankan |
| Evaluator (Recall/MRR/set metrics/RAGAS/latensi) | belum |
| Benchmark pertumbuhan & laporan | belum |

---

## G. Risiko dan Mitigasi

| Risiko | Dampak | Mitigasi |
|---|---|---|
| Kontaminasi pengetahuan LLM | Hasil bias | Baseline closed-book (E9), prompt context-only, pertanyaan detail spesifik |
| Biaya/waktu ekstraksi LLM besar | Jadwal molor | Uji pada sampel dulu, batch + cache, model lebih murah/lokal, batasi scope kanon |
| Kualitas ekstraksi buruk (halusinasi relasi) | Graph noisy | Prompt berbasis skema, validasi tipe relasi, threshold, evaluasi E6, entity resolution |
| Entity resolution gagal (alias) | Recall graph rendah | Kamus alias manual untuk tokoh utama + fuzzy matching + LLM verifikasi |
| Gold set kecil/bias | Kesimpulan lemah | Verifikasi manual, hitung kappa, laporkan CI |
| Ukuran data terlalu kecil untuk E5 | Tren tidak terlihat | Augmentasi sintetis/ekstensi sumber, atau gunakan subset sebagai proxy dan nyatakan limitation |
| Latensi tidak konsisten | Data tidak valid | Warm-up, ulang banyak kali, lingkungan terisolasi |
| Variabilitas judge RAGAS | Skor tidak stabil | Suhu 0, ulang beberapa kali, validasi manual sampel |
| Isu hak cipta/ToS | Masalah etika | Riset non-komersial, tidak redistribusi data mentah, sitasi sumber |
| Graph traversal meledak (supernode seperti "Arrakis") | Latensi tinggi | Batas depth, batas branching, filter tipe relasi |
| Kapabilitas generator `qwen3:1.7b` terbatas | Jawaban generatif dan skor RAGAS rendah; keunggulan Hybrid sulit terlihat | Laporkan sebagai limitation, prompt context-only, judge berbeda, uji closed-book; model generator lebih besar hanya sebagai ablation terpisah |
| VRAM 4–6 GB per laptop | Generator/judge besar tidak bisa berjalan bersamaan | Generator 1.7b + embedding base; judge 8b hanya di host 6 GB+ atau via API; semua configurable |
| Chunking default ≠ slide dosen | Hasil tidak sesuai spesifikasi 300–500 token | `CHUNK_TARGET`/`CHUNK_OVERLAP` configurable; set 1400–2000/200 untuk ≈300–500 token dan laporkan nilainya |

---

## H. Literatur dan Buku

**Penting:** saya tidak bisa memverifikasi peringkat SINTA terkini dari sini, dan Anda butuh minimal 5 rujukan terakreditasi SINTA 2. Saran strategi:

1. Cari di **Garuda (garuda.kemdikbud.go.id)** dan **sinta.kemdiktisaintek.go.id** dengan kata kunci: *Retrieval-Augmented Generation, knowledge graph, GraphRAG, RAG chatbot, ekstraksi entitas, Neo4j*.
2. Cek peringkat jurnal langsung di SINTA (misalnya jurnal seperti RESTI, JITEKI, dan sejenisnya sering muncul, tetapi **verifikasi peringkatnya sendiri**).
3. Gunakan referensi internasional sebagai fondasi teori (tidak menggantikan syarat SINTA 2, tapi memperkuat landasan):
   - Lewis et al. (2020), *Retrieval-Augmented Generation for Knowledge-Intensive NLP Tasks*, NeurIPS.
   - Edge et al. (2024), *From Local to Global: A Graph RAG Approach to Query-Focused Summarization*, Microsoft Research.
   - Es et al. (2024), *RAGAS: Automated Evaluation of Retrieval Augmented Generation*, EACL Demo.
   - Yang et al. (2018), *HotpotQA* (dataset multi-hop QA), EMNLP.
   - Peng et al. (2024), *Graph Retrieval-Augmented Generation: A Survey*.

**Buku (syarat "terdapat buku"):**

- Jurafsky & Martin, *Speech and Language Processing* (3rd ed. draft), bab tentang RAG, embedding, dan IR.
- Manning, Raghavan & Schütze, *Introduction to Information Retrieval* (metrik Recall, MRR, evaluasi).
- Robinson, Webber & Eifrem, *Graph Databases* (O'Reilly), untuk desain model graph dan Cypher.

Mohon verifikasi detail sitasi (tahun, venue, judul persis) sebelum dimasukkan ke daftar pustaka.

---

## I. Status dan Jawaban

1. **Statistik data:** 433 halaman HTML (cached di `data/raw/`), 488.196 kata (≈650 ribu token), output terstruktur `data/parsed/entries.jsonl`; 4.930 chunk, 253 kartu fakta, 1.364 baris fakta.
2. **LLM dan sumber daya:** generator/ekstraksi `qwen3:1.7b` lokal via Ollama; judge RAGAS configurable (default `qwen3:8b`); embedding `bge-base-en-v1.5`; target hardware RTX 3050 4–6 GB per anggota, pengukuran latensi hanya di satu host.
3. **Luaran:** laporan + repo; timeline 1 minggu sesuai `TASK_SPLIT.md`.

Langkah implementasi berikutnya: (a) finalisasi `gold/queries.csv` dari anotasi manusia, (b) jalankan `evaluate` untuk keempat metode dan `bench` E3/E4/E5, (c) RAGAS untuk E7, (d) gold anotasi ekstraksi untuk E6, (e) ablasi E8.
