# Pembagian Task dan Timeline 1 Minggu (3 Anggota)

## A. Catatan Penting Soal Spek

**Timeline 1 minggu sangat ketat** dibanding rencana awal 12 minggu. Karena itu, scope harus dipangkas (lihat bagian B). Tanpa pemangkasan, jadwal ini tidak realistis.

### Pemetaan peran berdasarkan spek

| Anggota | Spek | Peran yang cocok | Alasan |
|---|---|---|---|
| **A1** | Ryzen 5 7535HS, 24GB, RTX 3050 **4GB**, SSD 500GB | **Evaluasi & Dokumentasi** | VRAM paling kecil dan SSD terbatas. Tidak cocok menjalankan LLM lokal atau menyimpan data besar. Tugas ringan (RAGAS dengan judge configurable, analisis, laporan). |
| **A2** | i5-13420H, 24GB DDR4, RTX 3050 **6GB** | **Retrieval & Pipeline** | Cukup untuk embedding lokal (bge-base 768-d) dan implementasi retriever. |
| **A3** | i5-12450HX, **64GB**, RTX 3050 6GB, **2TB SSD** | **Infrastruktur & Graph (Neo4j + Ekstraksi)** | RAM 64GB dan SSD besar cocok untuk host Neo4j dan menyimpan data/index. Ekstraksi LLM adalah bagian terberat. |

**Rekomendasi penting:** A3 menjadi **host Neo4j utama** (satu instance, diakses bersama lewat Tailscale/ZeroTier atau lewat dump `neo4j-admin` yang dibagikan). Ini menjamin semua eksperimen berjalan di lingkungan yang sama, terutama untuk **pengukuran latensi (E3–E5)**. Latensi yang diukur di tiga laptop berbeda tidak bisa dibandingkan satu sama lain.

### Keputusan teknis untuk 1 minggu

- **LLM ekstraksi/generator: `qwen3:1.7b` lokal via Ollama** (OpenAI-compatible, suhu 0, cache per halaman). Keputusan ini sudah final; GPU 4–6 GB cukup untuk model 1.7b. Konsekuensi: kualitas generatif terbatas dan harus dilaporkan sebagai limitation, dengan judge RAGAS dari model berbeda.
- **Embedding lokal:** `BAAI/bge-base-en-v1.5` (768-d, fastembed) untuk semua eksperimen.
- **Vector DB + Graph DB:** Qdrant (chunk + payload `entry_id`) dan Neo4j (graph); bukan vector index Neo4j.
- **Chunking:** configurable via `CHUNK_TARGET`/`CHUNK_OVERLAP`; set 1400–2000/200 untuk target 300–500 token sesuai slide.
- **Judge RAGAS:** `RAGAS_JUDGE_MODEL` (default `qwen3:8b`), wajib berbeda dari generator.
- **Rerank:** opsional via `RERANK_ENABLED`; default nonaktif.

---

## B. Pemangkasan Scope (Wajib untuk 1 Minggu)

| Komponen | Rencana awal | Versi 1 minggu |
|---|---|---|
| Korpus | Seluruh scrape | **Subset 150–300 halaman** (kanon novel 1–2, atau halaman tokoh/House/planet utama) |
| Query set | 150–200 | **100** (33 single-hop, 33 2-hop, 22 3-hop+, 12 agregasi/daftar; deviasi karena anggaran komputasi) |
| Gold ekstraksi | 50–100 chunk | **25–30 chunk** |
| Anotator ganda & Cohen's kappa | 30% subset | Opsional, 15–20 pertanyaan saja |
| E5 pertumbuhan | 10/25/50/100% | **3 titik: 25/50/100% dari subset** |
| Ablasi (E8) | Penuh | **Hanya 1: tanpa entity resolution** |
| Closed-book (E9) | Ya | Tetap dipertahankan (murah dan penting) |
| Literatur | ≥5 SINTA 2 | **Paralel sepanjang minggu** (tugas A1) |

---

## C. Pembagian Task per Anggota

### A1: Evaluasi, Literatur, dan Laporan

1. Mencari dan memverifikasi **≥5 jurnal SINTA 2** + 3 buku (cek peringkat langsung di SINTA).
2. Menyusun **gold query set** (bersama A2 dan A3): draf lewat LLM, verifikasi manual.
3. Menyiapkan skrip evaluasi: **Recall@K, MRR**, dan konfigurasi **RAGAS** (4 metrik).
4. Menjalankan RAGAS, analisis statistik (bootstrap CI, Wilcoxon), membuat grafik dan tabel.
5. Menulis laporan (Bab latar belakang, metodologi, hasil, pembahasan).

### A2: Retrieval Pipeline

1. Cleaning, dedup, **chunking configurable**, embedding, dan index Qdrant.
2. Implementasi **Vector retriever (baseline)**, **Graph retriever**, **Hybrid retriever (RRF)**.
3. Pipeline generator (prompt context-only) + baseline **closed-book**.
4. **Logger latensi per tahap** (embedding, vector search, traversal, fusi, LLM).
5. Menjalankan E1, E2, E4, E7, E9.

### A3: Graph, Infrastruktur, dan Performa

1. Setup **Neo4j** (host utama), skema graph, constraint, dan index.
2. **Ekstraksi entitas/relasi** dengan LLM (prompt berbasis skema) + **entity resolution** (alias).
3. Load graph dan edge `MENTIONS` Entry→Entry; chunk tetap di Qdrant (payload `entry_id`).
4. Anotasi gold ekstraksi dan evaluasi **Precision/Recall** (E6).
5. Menjalankan E3 (traversal) dan E5 (pertumbuhan: node/edge, storage, latensi), serta ablasi tanpa entity resolution.

---

## D. Timeline 7 Hari

| Hari | A1 (Evaluasi & Laporan) | A2 (Retrieval) | A3 (Graph & Infra) | Milestone |
|---|---|---|---|---|
| **1** | Mulai cari 5+ jurnal SINTA 2, tentukan struktur laporan | Audit data, statistik korpus, tentukan subset bersama | Install Neo4j + Qdrant, tentukan skema, verifikasi model lokal (qwen3:1.7b, judge) | **Scope & skema final (rapat bersama)** |
| **2** | Draf query set (tahap 1), siapkan template gold | Chunking, embedding, index Qdrant | Prompt ekstraksi, uji pada 10 chunk, mulai batch ekstraksi | **Vector baseline jalan** |
| **3** | Verifikasi query set, skrip Recall@K dan MRR | Vector retriever + generator + closed-book | Lanjut ekstraksi, entity resolution, load ke Neo4j | **KG v1 termuat** |
| **4** | Finalisasi gold set, setup RAGAS, tulis bab 1–2 | Graph retriever + Hybrid (RRF) | Anotasi gold ekstraksi, hitung P/R (E6), uji traversal | **Query set final + 3 retriever siap** |
| **5** | Jalankan RAGAS (E7), uji statistik | Jalankan E1, E2, E4, E9 | Jalankan E3, E5 (build 25/50/100%), ablasi | **Semua eksperimen selesai** |
| **6** | Grafik, tabel, analisis hasil, tulis bab hasil | Bantu analisis error, rapikan kode | Kumpulkan metrik storage/latensi, dokumentasi skema | **Draf laporan lengkap** |
| **7** | Finalisasi laporan, daftar pustaka | Repo + README + reproduksibilitas | Review teknis laporan, cek konsistensi angka | **Pengumpulan (buffer 1 hari tidak ada, siapkan cadangan)** |

### Titik sinkronisasi

- **Akhir Hari 1:** rapat 30–60 menit untuk mengunci scope, skema, dan konfigurasi (model, embedding, K, seed).
- **Akhir Hari 3:** cek apakah KG v1 dan vector baseline siap. Jika **ekstraksi terlambat**, pangkas subset korpus, jangan pangkas evaluasi.
- **Akhir Hari 5:** *freeze* eksperimen. Setelah ini tidak ada eksperimen baru.

---

## E. Risiko Khusus Timeline 1 Minggu

| Risiko | Mitigasi |
|---|---|
| Ekstraksi lokal lambat | Uji 10 halaman dulu, cache per halaman, `OLLAMA_NUM_PARALLEL=1`, batasi subset |
| A3 menjadi *bottleneck* (graph terlambat → A2 dan A1 tidak bisa lanjut) | A2 mulai dari vector baseline dulu. Siapkan **graph mini manual** (±50 triple) agar Graph retriever bisa dikembangkan paralel sebelum KG penuh selesai |
| Latensi tidak valid karena beda mesin | Semua pengukuran latensi dijalankan **hanya di laptop A3**, dengan spesifikasi dicatat |
| Neo4j tidak bisa diakses bersama | Fallback: A3 membagikan dump database, A2 dan A1 memuat ke Neo4j lokal (hanya untuk metrik kualitas, **bukan latensi**) |
| Pembuatan gold set memakan waktu | Mulai Hari 2, kerjakan paralel, targetkan 60 pertanyaan dulu |
| Model/judge tidak tersedia atau VRAM kurang | Judge lebih kecil/API sementara, catat konfigurasi di laporan; cache semua respons |
| Konflik kode | Satu repo Git, branch per anggota, struktur folder disepakati Hari 1 |

---

## F. Struktur Repo

```
lostmediawiki/
├── scripts/        (pipeline: scrape, parse, relations, graph, vector, llm, query, stats, cli)
├── tests/          (unit + integration)
├── data/           (gitignored: raw/, parsed/, llm/)
├── gold/           (A1: query set, anotasi ekstraksi)          — belum dibuat
├── eval/           (A1: metrik, RAGAS, statistik)              — belum dibuat
├── benchmarks/     (A3: latensi, pertumbuhan)                  — belum dibuat
├── docs/           (PROJECT_OVERVIEW, TASK_SPLIT, PROGRESS)
└── compose.yaml    (Neo4j, Qdrant, Ollama)
```

---

## G. Status Input

1. **Statistik scrape:** 433 halaman, 488.196 kata (≈650 ribu token), 4.930 chunk; 253 kartu fakta dan 1.364 baris fakta.
2. **LLM:** lokal `qwen3:1.7b` (Ollama) untuk ekstraksi/generator; judge `qwen3:8b` (configurable via `RAGAS_JUDGE_MODEL`).
3. **Anggota:** A1/A2/A3 sesuai tabel bagian A.

Langkah berikutnya: retriever graph/hybrid, generator, evaluator, gold set, dan benchmark (lihat `PROJECT_OVERVIEW.md` bagian F).
