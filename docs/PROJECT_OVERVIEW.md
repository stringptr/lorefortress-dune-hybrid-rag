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
2. **Ukuran data belum diketahui.** Sebelum lanjut, cek jumlah halaman, total token, dan jumlah entitas perkiraan. Jika terlalu kecil (<300 halaman atau <200k token), pertumbuhan node/edge tidak akan terlihat jelas dan perlu augmentasi. Jika terlalu besar, biaya ekstraksi LLM membengkak.
3. **Legal dan etika.** Lore Fortress adalah situs penggemar, dan Dune adalah IP berhak cipta. Cek ToS/robots.txt situs, gunakan data hanya untuk riset non-komersial, **jangan redistribusi dataset mentah** ke repositori publik (cukup bagikan skrip, ID, dan pertanyaan evaluasi), dan cantumkan sitasi sumber di laporan.
4. **Kualitas teks scrape.** Cek sisa boilerplate (navigasi, iklan, footer), duplikasi halaman, dan konten spoiler atau timeline yang saling bertentangan antar buku.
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
[Scraped HTML/Text]
      │
      ▼
 1. Preprocessing (cleaning, dedup, chunking 300–500 token + overlap)
      │
      ├──────────────► 2a. Embedding ──► Vector Index (Neo4j vector index)
      │
      └──────────────► 2b. LLM Extraction (entity + relation, schema-guided)
                              │
                              ▼
                      3. Entity Resolution (alias merge, normalisasi)
                              │
                              ▼
                      4. Knowledge Graph (Neo4j)
                      (Chunk ↔ Entity ↔ Entity)

 ─────────────────────  QUERY TIME  ─────────────────────
 Query ─► Query analysis (entity linking)
           ├─ Vector retriever (top-k chunk)
           ├─ Graph retriever (entity seed → k-hop traversal → chunk/triple)
           └─ Hybrid retriever (vector seeds + graph expansion, fusi RRF)
                      │
                      ▼
              Reranking / context assembly
                      │
                      ▼
              LLM Generator ──► Jawaban + sitasi chunk
                      │
                      ▼
              Evaluator (Recall@K, MRR, RAGAS, latency logger)
```

**Stack yang disarankan:**

- Bahasa: Python
- DB: Neo4j (graph + vector index). Alternatif: Qdrant + Neo4j, kalau ingin membandingkan DB terpisah
- Embedding: `bge-base` (tetapkan satu untuk semua eksperimen)
- LLM ekstraksi & generator: satu model tetap, suhu 0. Gunakan model berbeda untuk judge RAGAS agar tidak bias terhadap diri sendiri
- Orkestrasi: LlamaIndex atau LangChain, atau pipeline kustom (lebih mudah diukur latensinya)
- Evaluasi: RAGAS, pandas, scipy
- Logging: waktu per tahap (embedding, vector search, traversal, LLM)

---

## D. Desain Graph

### Skema Node

| Label | Contoh | Properti kunci |
|---|---|---|
| `Character` | Paul Atreides | name, aliases[], description |
| `House` | House Atreides | name, motto |
| `Planet` | Arrakis | name, type |
| `Organization` | Bene Gesserit, Spacing Guild | name |
| `Event` | Battle of Arrakeen | name, era |
| `Concept` | Spice Melange, Kwisatz Haderach | name |
| `Book` | Dune (1965) | title, year |
| `Chunk` | potongan teks | id, text, embedding, source_url |

### Skema Relasi

| Relasi | Arah | Contoh |
|---|---|---|
| `PARENT_OF` | Character→Character | Leto → Paul |
| `SPOUSE_OF` | Character↔Character | Leto — Jessica |
| `MEMBER_OF` | Character→House/Org | Jessica → Bene Gesserit |
| `RULES` | Character→Planet/House | Leto → Caladan |
| `ENEMY_OF` / `ALLIED_WITH` | Entity↔Entity | Atreides — Harkonnen |
| `LOCATED_ON` | Entity→Planet | Arrakeen → Arrakis |
| `PARTICIPATED_IN` | Character→Event | Paul → Battle of Arrakeen |
| `ALIAS_OF` | Entity→Entity | Muad'Dib → Paul |
| `MENTIONS` | Chunk→Entity | **jembatan graph ↔ vector** |
| `NEXT` | Chunk→Chunk | urutan dokumen (opsional) |

**Prinsip desain:**

- Batasi **8–10 tipe node dan 10–15 tipe relasi** agar ekstraksi konsisten dan mudah dievaluasi.
- Setiap triple menyimpan `source_chunk_id` untuk *provenance*, sehingga hasil graph bisa dikembalikan ke teks sumber dan dinilai dengan metrik retrieval chunk.
- Buat index pada `name`, `aliases`, dan vector index pada `Chunk.embedding` (dan opsional pada deskripsi entitas).

### Strategi Retrieval

1. **Vector:** embed query → top-k chunk.
2. **Graph:** LLM atau entity linker mengenali entitas query → cari node seed → traversal 1–3 hop (Cypher) → kumpulkan triple dan chunk terhubung via `MENTIONS`.
3. **Hybrid:** vector top-k sebagai seed → ekspansi tetangga di graph → gabungkan dengan *Reciprocal Rank Fusion* → rerank → ambil top-k akhir.

---

## E. Desain Eksperimen

### Persiapan Gold Dataset

- **Query set:** 150–200 pertanyaan: ±60 single-hop, ±60 2-hop, ±40 3-hop+ (tambahan: ±20 pertanyaan agregasi/daftar).
- Tiap pertanyaan memiliki: gold answer, gold chunk/halaman pendukung, jumlah hop.
- Buat dengan LLM sebagai draf, lalu **verifikasi manual** (minimal 2 anotator pada subset 30% untuk menghitung Cohen's kappa).
- **Gold ekstraksi:** anotasi manual 50–100 halaman/chunk (entitas dan relasi) untuk menghitung precision/recall.

### Tabel Eksperimen

| # | Eksperimen | Variabel | Metrik | Prosedur singkat |
|---|---|---|---|---|
| E1 | Vector vs Graph vs Hybrid | metode retrieval, K ∈ {3,5,10} | Recall@K, MRR (+ nDCG opsional) | Jalankan semua query pada 3 metode, bandingkan pada gold chunk |
| E2 | Single vs Multi-hop | jumlah hop (1, 2, 3+) | Answer accuracy (EM/F1 + LLM-judge) | Pecah hasil E1 per kategori hop |
| E3 | Graph traversal | kedalaman 1/2/3, branching | Query latency (p50, p95) | Ukur waktu Cypher saja, 5–10 pengulangan, cache dingin & hangat |
| E4 | Integrasi Graph+Vector | pipeline Vector, Graph, Hybrid | End-to-end retrieval latency (breakdown per tahap) | Instrumentasi waktu embedding, search, traversal, fusi |
| E5 | Pertumbuhan graph | subset 10/25/50/100% (+ augmentasi sintetis jika perlu) | Latency, storage size (MB store + index), jumlah node/edge | Bangun ulang graph per ukuran, ulangi E3/E4 |
| E6 | Ekstraksi entitas/relasi | model LLM/prompt (zero-shot vs schema-guided vs few-shot) | Precision, Recall, F1 (entitas & relasi terpisah) | Bandingkan dengan gold anotasi manual |
| E7 | Jawaban generatif | metode retrieval | RAGAS: **Faithfulness, Response Relevancy, Context Precision, Context Recall** | Sama dengan E1, generator tetap, judge LLM tetap |
| E8 *(tambahan)* | Ablasi | tanpa entity resolution, tanpa rerank, tanpa chunk-link | Δ metrik | Menunjukkan kontribusi tiap komponen |
| E9 *(tambahan)* | Closed-book baseline | tanpa retrieval | Accuracy, Faithfulness | Mengukur kontaminasi pengetahuan LLM |

### Kontrol Metodologi

- Embedding, LLM generator, prompt, suhu, dan hardware **dijaga tetap** antar kondisi.
- Latensi: warm-up dulu, ulang ≥10 kali, laporkan median dan p95, catat spesifikasi mesin.
- Signifikansi statistik: bootstrap CI 95% dan uji berpasangan (Wilcoxon) antar metode.
- Seed acak dan versi model/library dicatat untuk reprodusibilitas.
- Judge RAGAS memakai model berbeda dari generator, dan sampel dicek manual untuk validasi.

---

## F. Rencana Pelaksanaan (±12 Minggu)

| Minggu | Aktivitas | Output |
|---|---|---|
| 1–2 | Audit data scrape, tentukan scope kanon, studi literatur, setup lingkungan | Statistik korpus, daftar pustaka awal |
| 3 | Cleaning, chunking, embedding, vector baseline | Vector RAG berjalan |
| 4–5 | Desain skema, ekstraksi LLM, entity resolution, load ke Neo4j | KG v1 |
| 6 | Anotasi gold set (query + ekstraksi) | Dataset evaluasi |
| 7–8 | Implementasi Graph & Hybrid retriever, eksperimen E1, E2, E7 | Hasil retrieval & generatif |
| 9 | Eksperimen E3, E4, E5 (latensi & skala) | Hasil performa |
| 10 | E6, E8, E9, analisis statistik | Hasil lengkap |
| 11–12 | Penulisan laporan/paper, visualisasi, finalisasi repo | Laporan akhir |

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

## I. Langkah Selanjutnya

Agar rencana ini bisa dipertajam, beri tahu saya:

1. **Statistik data hasil scrape:** jumlah halaman, total token/kata, dan format (HTML/JSON/teks).
2. **LLM dan sumber daya** yang akan dipakai (API berbayar, model lokal, spesifikasi GPU/RAM).
3. **Jenis luaran:** laporan, paper, atau keduanya, dan apakah ada batas waktu.

Setelah itu saya bisa membantu menyusun prompt ekstraksi, skrip Cypher/Neo4j, template gold dataset, atau kode evaluasi RAGAS.
