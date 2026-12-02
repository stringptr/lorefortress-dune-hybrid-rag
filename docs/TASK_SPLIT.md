# Pembagian Task dan Timeline 1 Minggu (3 Anggota)

## A. Catatan Penting Soal Spek

**Timeline 1 minggu sangat ketat** dibanding rencana awal 12 minggu. Karena itu, scope harus dipangkas (lihat bagian B). Tanpa pemangkasan, jadwal ini tidak realistis.

### Pemetaan peran berdasarkan spek

| Anggota | Spek | Peran yang cocok | Alasan |
|---|---|---|---|
| **A1** | Ryzen 5 7535HS, 24GB, RTX 3050 **4GB**, SSD 500GB | **Evaluasi & Dokumentasi** | VRAM paling kecil dan SSD terbatas. Tidak cocok menjalankan LLM lokal atau menyimpan data besar. Tugas ringan (RAGAS via API, analisis, laporan). |
| **A2** | i5-13420H, 24GB DDR4, RTX 3050 **6GB** | **Retrieval & Pipeline** | Cukup untuk embedding lokal (bge-m3 muat di 6GB) dan implementasi retriever. |
| **A3** | i5-12450HX, **64GB**, RTX 3050 6GB, **2TB SSD** | **Infrastruktur & Graph (Neo4j + Ekstraksi)** | RAM 64GB dan SSD besar cocok untuk host Neo4j dan menyimpan data/index. Ekstraksi LLM adalah bagian terberat. |

**Rekomendasi penting:** A3 menjadi **host Neo4j utama** (satu instance, diakses bersama lewat Tailscale/ZeroTier atau lewat dump `neo4j-admin` yang dibagikan). Ini menjamin semua eksperimen berjalan di lingkungan yang sama, terutama untuk **pengukuran latensi (E3–E5)**. Latensi yang diukur di tiga laptop berbeda tidak bisa dibandingkan satu sama lain.

### Keputusan teknis untuk 1 minggu

- **LLM ekstraksi/generator: pakai API** (misalnya model murah seperti GPT-4o-mini, Gemini Flash, atau Claude Haiku). GPU 4–6GB tidak sanggup menjalankan LLM lokal yang layak untuk ekstraksi relasi, dan akan sangat lambat. Estimasi biaya untuk subset korpus biasanya masih di kisaran puluhan dolar atau kurang, tetapi **hitung dulu di Hari 1** berdasarkan jumlah token.
- **Embedding lokal:** `bge-m3` atau `bge-small` di GPU A2/A3, atau pakai API embedding.
- **Judge RAGAS:** model berbeda dari generator, via API.

---

## B. Pemangkasan Scope (Wajib untuk 1 Minggu)

| Komponen | Rencana awal | Versi 1 minggu |
|---|---|---|
| Korpus | Seluruh scrape | **Subset 150–300 halaman** (kanon novel 1–2, atau halaman tokoh/House/planet utama) |
| Query set | 150–200 | **60–80** (±25 single-hop, ±25 2-hop, ±15 3-hop+) |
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

1. Cleaning, dedup, **chunking**, embedding, dan vector index.
2. Implementasi **Vector retriever (baseline)**, **Graph retriever**, **Hybrid retriever (RRF)**.
3. Pipeline generator (prompt context-only) + baseline **closed-book**.
4. **Logger latensi per tahap** (embedding, vector search, traversal, fusi, LLM).
5. Menjalankan E1, E2, E4, E7, E9.

### A3: Graph, Infrastruktur, dan Performa

1. Setup **Neo4j** (host utama), skema graph, constraint, dan index.
2. **Ekstraksi entitas/relasi** dengan LLM (prompt berbasis skema) + **entity resolution** (alias).
3. Load graph dan relasi `MENTIONS` (Chunk↔Entity).
4. Anotasi gold ekstraksi dan evaluasi **Precision/Recall** (E6).
5. Menjalankan E3 (traversal) dan E5 (pertumbuhan: node/edge, storage, latensi), serta ablasi tanpa entity resolution.

---

## D. Timeline 7 Hari

| Hari | A1 (Evaluasi & Laporan) | A2 (Retrieval) | A3 (Graph & Infra) | Milestone |
|---|---|---|---|---|
| **1** | Mulai cari 5+ jurnal SINTA 2, tentukan struktur laporan | Audit data, statistik korpus, tentukan subset bersama | Install Neo4j, tentukan skema node/relasi, hitung estimasi biaya API | **Scope & skema final (rapat bersama)** |
| **2** | Draf query set (tahap 1), siapkan template gold | Cleaning, chunking, embedding, vector index | Prompt ekstraksi, uji pada 10 chunk, mulai batch ekstraksi | **Vector baseline jalan** |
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
| Ekstraksi LLM lambat atau mahal | Uji 10 chunk dulu, gunakan batch async + cache hasil, model murah, subset lebih kecil |
| A3 menjadi *bottleneck* (graph terlambat → A2 dan A1 tidak bisa lanjut) | A2 mulai dari vector baseline dulu. Siapkan **graph mini manual** (±50 triple) agar Graph retriever bisa dikembangkan paralel sebelum KG penuh selesai |
| Latensi tidak valid karena beda mesin | Semua pengukuran latensi dijalankan **hanya di laptop A3**, dengan spesifikasi dicatat |
| Neo4j tidak bisa diakses bersama | Fallback: A3 membagikan dump database, A2 dan A1 memuat ke Neo4j lokal (hanya untuk metrik kualitas, **bukan latensi**) |
| Pembuatan gold set memakan waktu | Mulai Hari 2, kerjakan paralel, targetkan 60 pertanyaan dulu |
| Rate limit API / budget habis | Set batas anggaran, cache semua respons, gunakan satu akun bersama dengan pemantauan |
| Konflik kode | Satu repo Git, branch per anggota, struktur folder disepakati Hari 1 |

---

## F. Struktur Repo yang Disarankan

```
graphrag-dune/
├── data/           (tidak di-commit; hanya skrip dan ID)
├── ingestion/      (A2: cleaning, chunking, embedding)
├── graph/          (A3: skema, ekstraksi, resolusi, loader)
├── retrieval/      (A2: vector, graph, hybrid)
├── eval/           (A1: metrik, RAGAS, statistik)
├── benchmarks/     (A3: latensi, pertumbuhan)
├── gold/           (A1: query set, anotasi)
└── report/
```

---

## G. Yang Saya Perlu dari Anda

Agar bisa lanjut ke eksekusi, kabari:

1. **Statistik scrape:** jumlah halaman dan perkiraan total kata (menentukan ukuran subset).
2. **Budget API** dan penyedia LLM yang boleh dipakai.
3. **Nama anggota** untuk dipetakan ke A1/A2/A3 (atau tukar peran jika ada yang lebih berpengalaman di Neo4j atau evaluasi).

Setelah itu saya bisa langsung membuatkan: **prompt ekstraksi berbasis skema, skrip Cypher (constraint, index, vector index), template gold dataset, skrip Recall@K/MRR, dan konfigurasi RAGAS**, mulai dari bagian yang paling kritis di Hari 1–2.
