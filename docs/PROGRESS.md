# PROGRESS

## 2026-12-01 - 11:37 - Dune graph + vector pipeline

**Commit:** 01374d6

**Deskripsi:**
Memindahkan paket dari `src/lostmediawiki` ke `scripts/`, lalu membangun pipeline lengkap: scraper sitemap, parser JSON-LD fact card + prose + link, registry relasi kartu, loader Neo4j, embedding Qdrant, ekstraksi relasi LLM opsional, CLI, dan test.

**Catatan:**
- Dataset mengikuti sitemap saat ini: **433 entry** `/dune/<slug>` (bukan 432; ada entry baru `why-did-paul-threaten-to-destroy-the-spice`). Jumlah tidak di-hardcode.
- Semua output korpus masuk `data/` dan di-gitignore. `compose.yaml` yang sudah ada dipakai apa adanya (Neo4j 2026.10.2, Qdrant v1.20.2, Ollama).
- Mode relasi default `structured`; `llm` memakai endpoint OpenAI-compatible (default Ollama) dengan cache per halaman, enum relasi, dan validasi evidence verbatim.
- Sandbox tidak punya Docker/Java, jadi load Neo4j dan upsert Qdrant belum diverifikasi secara live di sini.
- `growth.md` (untracked, milik pengguna) tidak diubah dan tidak di-commit.

**Hasil:**
- Scrape: 433 halaman, 0 gagal (5 sudah ada dari pilot).
- Parse: 433 record, 0 gagal JSON-LD, **253 entry punya fact card (58,4%)**, body coverage 100%, 481 key kartu unik.
- Chunk: 4.930 chunk, rata-rata 570 karakter, 384 dimensi (model `BAAI/bge-small-en-v1.5` berhasil diunduh).
- Resolusi relasi kartu: 116/196 kandidat (59,2%). Abulurd Harkonnen me-resolve 4 edge semantik: `MEMBER_OF_HOUSE`, `HAS_FATHER`, `HAS_GRANDFATHER`, `HAS_MENTOR`.
- Unit test: 10 lulus, 3 integration test skip (Neo4j/Qdrant tidak tersedia).

**Temuan:**
- Kartu JSON-LD tidak ada di halaman guide/konsep; halaman tersebut tetap masuk sebagai `Entry` untuk vector store.
- Nilai kartu sering berupa frasa bebas ("on Arrakis", "Paul Muad'Dib") sehingga resolusi exact-title hanya 59%; fuzzy resolution sengaja ditunda ke v2.
- Beberapa halaman tidak punya section "Followed from this entry"; parser sekarang menangani section yang hilang.
- Hub page yang di-cache lebih lama tidak memuat satu entry baru, jadi sitemap adalah sumber otoritatif.

**File yang diubah:**
- `pyproject.toml`, `.gitignore`, `README.md`, `.env.example`
- `scripts/__init__.py` (dipindah dari `src/lostmediawiki/__init__.py`)
- `scripts/config.py`, `scripts/scrape.py`, `scripts/parse.py`, `scripts/relations.py`, `scripts/graph.py`, `scripts/vector.py`, `scripts/llm.py`, `scripts/query.py`, `scripts/stats.py`, `scripts/cli.py`
- `tests/test_parse.py`, `tests/test_relations.py`, `tests/test_chunk.py`, `tests/test_llm_schema.py`, `tests/test_integration.py`, `tests/fixtures/abulurd-harkonnen.html`
- `uv.lock`

## 2026-12-01 - 23:15 - Perbaiki dimensi embedding Qdrant

**Commit:** 617e1fb

**Deskripsi:**
Menghapus `EMBED_DIM` dan menurunkan dimensi vektor dari model fastembed itu sendiri. Koleksi Qdrant dibuat dari dimensi hasil probe model, dan jika koleksi lama beda dimensi, error menyuruh `--recreate` alih-alih gagal 400 dari Qdrant.

**Catatan:**
- Penyebab: `EMBED_DIM=384` masih dari `bge-small`, sementara `.env` memakai `bge-base`/`bge-large` (768/1024), sehingga upsert ditolak `expected dim: 384, got 768`.
- `.env` pengguna tidak di-commit (gitignored); `EMBED_DIM` dihapus dan `EMBED_MODEL` disetel ke `BAAI/bge-base-en-v1.5` sesuai permintaan.

**Hasil:**
- Unit test: 14 lulus, 3 integration skip (termasuk 4 test untuk guard dimensi koleksi).
- Belum dijalankan `embed --recreate` di sandbox (tidak ada Qdrant).

**Temuan:**
- Nilai dimensi yang di-hardcode adalah footgun; model fastembed sudah membawa ukurannya (`BAAI/bge-base-en-v1.5` = 768, `bge-large` = 1024, `bge-small` = 384).
- Mengganti model sekarang cukup ubah `EMBED_MODEL` lalu `embed --recreate`; tanpa `--recreate` error eksplisit muncul.

**File yang diubah:**
- `scripts/config.py`, `scripts/vector.py`, `.env.example`, `README.md`

## 2026-12-02 - 06:41 - Selaraskan dokumen dengan implementasi dan konfigurasi

**Commit:** af4d3dd

**Deskripsi:**
Memperbarui `PROJECT_OVERVIEW.md` dan `TASK_SPLIT.md` agar sesuai kondisi project: Qdrant + Neo4j, embedding `bge-base-en-v1.5`, generator/ekstraksi `qwen3:1.7b`, skema `Entry`/`Fact`, dan status eksperimen. Chunking, judge RAGAS, dan rerank dijadikan parameter `.env`/flag CLI, lalu README disesuaikan.

**Catatan:**
- Hanya bagian "Ketentuan Project" yang berasal dari dosen; batas 10–15 relasi adalah teks rencana sendiri, jadi 19 tipe dipertahankan dan dijelaskan.
- `.env` pengguna tidak di-commit; `.env.example` memuat default baru.
- Model dan DB tidak diubah (keputusan terkunci).

**Hasil:**
- Unit test: 16 lulus, 3 integration skip.
- Chunk default tetap 4.930 (target 700 karakter, overlap 0).
- `embed --chunk-target/--chunk-overlap`, `ask --rerank/--no-rerank`, dan `RAGAS_JUDGE_MODEL` tersedia.

**Temuan:**
- Dokumen lama mengklaim Neo4j vector index, delapan label node bertipe, dan edge `MENTIONS` chunk→entity; implementasi sebenarnya memakai Qdrant + payload `entry_id` dan `MENTIONS` Entry→Entry.
- Generator 1.7b berisiko membatasi skor RAGAS; dicatat sebagai limitation dengan judge berbeda dan baseline closed-book.

**File yang diubah:**
- `docs/PROJECT_OVERVIEW.md`, `docs/TASK_SPLIT.md`, `README.md`
- `scripts/config.py`, `scripts/parse.py`, `scripts/vector.py`, `scripts/cli.py`, `scripts/query.py`
- `tests/test_chunk.py`, `.env.example`

## 2026-12-02 - 07:24 - G1: kamus alias + edge ALIAS_OF

**Commit:** 27dfeea

**Deskripsi:**
Menambahkan `gold/aliases.json` (53 alias utama Dune → entry kanonik), memuatnya ke `build_index`, dan membuat node `Entity` + edge `ALIAS_OF` saat `load`. Resolusi entity linking naik dari 59,2% ke 61,2%.

**Catatan:**
- `ALIAS_OF` sengaja manual (tidak masuk enum LLM) agar skema stabil dan tidak menambah halusinasi.
- Alias yang normalisasinya bentrok dengan judul entry diabaikan (judul entry menang), sehingga 53 alias menghasilkan 33 kunci index baru.
- Perlu `load --reset` lagi supaya node/edge alias masuk.

**Hasil:**
- Unit test: 18 lulus, 3 integration skip.
- Semua canonical di `aliases.json` tervalidasi ada di korpus (test).
- `load` mengembalikan field `aliases` di output.

**Temuan:**
- Banyak alias terkenal (Fremen, Sandworm, Bene Gesserit) sudah sama dengan judul entry, jadi menambah kunci index hanya sedikit; sisanya menambah edge `ALIAS_OF` yang berguna untuk traversal.

**File yang diubah:**
- `gold/aliases.json` (baru), `scripts/config.py`, `scripts/relations.py`, `scripts/graph.py`, `tests/test_relations.py`, `docs/PROJECT_OVERVIEW.md`

## 2026-12-02 - 07:40 - Pipeline gold set dua anotator LLM

**Commit:** e72eecf

**Deskripsi:**
Menambah `scripts/gold.py` dan subcommand `gold` untuk membangun gold query set berbasis CSV: `draft` (kandidat hop-1/2/3 dari rantai graph), `annotate` (dua LLM anotator independen), `merge` (gabung A+B + metrik kesepakatan), `adjudicate` (LLM adjudicator hanya untuk disagreement), `finalize` (queries.csv + validasi), dan `kappa`.

**Catatan:**
- Model per peran dari `.env`: `GOLD_ANNOTATOR_A_MODEL`, `GOLD_ANNOTATOR_B_MODEL`, `GOLD_ADJUDICATOR_MODEL`; tidak ada kombinasi yang di-hardcode.
- Artefak CSV di `gold/` dan di-commit; cache per qid di `data/gold/` (gitignored).
- `gold draft` deterministik tanpa LLM; `--polish` opsional untuk merapikan pertanyaan dengan `LLM_MODEL`.
- Anotator B hanya membaca `candidates.csv`, tidak melihat hasil A.

**Hasil:**
- `gold draft` pada korpus penuh: 160 kandidat (60 hop-1, 60 hop-2, 40 hop-3) dalam ~5 detik.
- Unit test: 29 lulus, 3 integration skip.
- `gold kappa` mengembalikan 0 karena anotasi LLM belum dijalankan (Ollama tertutup di sandbox).

**Temuan:**
- Template pertanyaan sengaja kasar; anotator menulis ulang pertanyaan final lewat verdict `fix`.
- Hop-2/3 memakai edge `MENTIONS`/`RELATED_TO` karena edge kartu hanya 116, sehingga kandidat tetap cukup.

**File yang diubah:**
- `scripts/gold.py`, `scripts/config.py`, `scripts/cli.py`, `tests/test_gold.py`, `.env.example`, `README.md`, `gold/candidates.csv`

## 2026-12-02 - 10:49 - Query set 100: draf berstratifikasi dan anotasi agregasi

**Commit:** dfadbec

**Deskripsi:**
Menyesuaikan generator kandidat gold agar menghasilkan 100 pertanyaan final (33 single-hop, 33 2-hop, 22 3-hop+, 12 agregasi/daftar) sesuai keputusan anggaran komputasi. Draft kini memakai alokasi plan 36/36/24/13, seed round-robin antar kategori dengan cap 4 per entry, dedup pertanyaan, serta generator agregasi/daftar dari hub relasi.

**Catatan:**
- Target final dikunci di `TARGET_MIX` dengan toleransi ±3 per bucket; `gold finalize` kini melaporkan `mix`.
- Polish LLM aktif secara default; `--no-polish` dipakai untuk verifikasi offline di sandbox.
- `candidates.csv` yang di-commit dihasilkan tanpa polish karena Ollama tidak tersedia di sandbox; jalankan `gold draft` di mesin anggota untuk versi natural.
- Angka 100 menyimpang dari 150–200 di slide; alasan (komputasi) dicatat di kedua dokumen.

**Hasil:**
- 109 kandidat: 49 single-hop (36 fact + 13 list/aggregation), 36 2-hop, 24 3-hop; tipe: 36 fact, 60 path, 6 list, 7 aggregation.
- Seed lebih seimbang: 345 entry berbeda, maksimum 39 baris per entry (sebelumnya 90).
- Unit test: 33 lulus, 3 integration skip.

**Temuan:**
- Cap per entry hanya berlaku untuk bucket path; hub agregasi wajar mendominasi karena pertanyaannya memang tentang hub.
- Pertanyaan `MENTIONS` perlu kalimat khusus agar tidak berbunyi "recorded as that mention"; sudah ditangani.

**File yang diubah:**
- `scripts/gold.py`, `scripts/cli.py`, `tests/test_gold.py`
- `gold/candidates.csv`
- `docs/PROJECT_OVERVIEW.md`, `docs/TASK_SPLIT.md`

## 2026-12-02 - 11:40 - Retriever vector, graph, BM25, dan hybrid

**Commit:** e6b74f6

**Deskripsi:**
Menambahkan `scripts/retrieval.py` dengan empat retriever entry-level: vector (Qdrant, dedup per entry), graph (entity linking lalu traversal Cypher 1–3 hop), BM25 in-memory dengan title boost, dan hybrid (Reciprocal Rank Fusion vector+graph). CLI mendapat `hybridrag retrieve --method ... --k --depth`.

**Catatan:**
- Semua retriever mengembalikan peringkat entry agar qrels entry-level dipakai adil; chunk tetap di Qdrant dan dihubungkan lewat `entry_id`.
- Entity linking memakai `relations.build_index` (judul, slug, "Other names", `gold/aliases.json`).
- Graph/hybrid menangkap error koneksi dan mengembalikan `error` alih-alih crash.
- BM25 memakai judul diulang tiga kali plus bonus frasa judul, karena idf korpus sangat datar (Atreides muncul di 352 dari 433 halaman).

**Hasil:**
- 37 unit test lulus, 3 integration skip.
- `retrieve --method bm25 "House Atreides"` menempatkan `house-atreides` di rank 1.
- Graph/vector belum diuji live (Neo4j/Qdrant tertutup di sandbox).

**Temuan:**
- BM25 murni menempatkan House Ginaz di atas House Atreides karena normalisasi panjang; tanpa boost judul, baseline sparse terlalu lemah untuk perbandingan.
- Entity linking terverifikasi offline: "Who rules Arrakis?" → `arrakis`, "Abulurd Harkonnen" → `abulurd-harkonnen`; seed tidak terlihat di output graph saat koneksi Neo4j gagal karena hasil dikembalikan setelah query.

**File yang diubah:**
- `scripts/retrieval.py`, `scripts/cli.py`, `tests/test_retrieval.py`
- `README.md`, `docs/PROJECT_OVERVIEW.md`

## 2026-12-02 - 13:39 - Progress bar dan log tahap untuk semua command CLI

**Commit:** 6fa71d7

**Deskripsi:**
Menambahkan helper `scripts/progress.py` (pembungkus tqdm) dan memasang progress bar serta log tahap di seluruh command: `scrape`, `parse`, `embed`, `enrich`, `load`, `stats`, `verify`, `ask`, `retrieve`, dan semua langkah `gold`.

**Catatan:**
- Progress ditulis ke stderr; JSON hasil tetap di stdout agar bisa di-redirect.
- Verbose aktif secara default; `--quiet`/`-q` tersedia di semua command, termasuk sebelum atau sesudah subcommand.
- `tqdm` dijadikan dependency langsung (sebelumnya hanya transitif).
- `ask` dan `retrieve` hanya memakai log tahap karena satu query, bukan loop.

**Hasil:**
- `gold draft --no-polish` menghasilkan kandidat identik (hash sama) sambil menampilkan `1-hop 36/36`, `2-hop 36/36`, `3-hop 24/24`, `list/aggregation 13/13`.
- `--quiet` menghasilkan 0 byte di stderr.
- Unit test: 39 lulus, 3 integration skip (termasuk test baru untuk bar dan quiet).

**Temuan:**
- Pada command yang langsung `break` karena cap, bar per seed akan menyesatkan; karena itu bucket draft memakai log angka, sedangkan bar dipakai pada loop panjang yang benar-benar habis (polish, anotasi, embed, load).

**File yang diubah:**
- `scripts/progress.py` (baru), `scripts/cli.py`
- `scripts/scrape.py`, `scripts/parse.py`, `scripts/vector.py`, `scripts/llm.py`, `scripts/graph.py`
- `scripts/stats.py`, `scripts/query.py`, `scripts/retrieval.py`, `scripts/gold.py`
- `tests/test_progress.py` (baru), `pyproject.toml`, `uv.lock`, `README.md`

## 2026-12-02 - 15:21 - Sheet anotasi manual untuk anotator A dan B

**Commit:** dc83a97

**Deskripsi:**
Menambahkan `hybridrag gold sheets` yang membuat `gold/annotation_a.csv` dan `gold/annotation_b.csv` berisi 109 kandidat dengan kolom yang sama seperti anotator LLM, ditambah `draft_question`, `seed_entry_ids`, `seed_evidence`, dan `context` fakta kartu. Menambahkan `hybridrag gold check` untuk memeriksa verdict kosong, slug tak dikenal, dan qid duplikat, serta panduan `gold/ANNOTATION_GUIDE.md`.

**Catatan:**
- Sheet dibuat dari `gold/candidates.csv` versi polished yang sedang ada; file itu tidak ikut di-commit karena masih perubahan pengguna.
- `gold sheets` menolak menimpa sheet yang sudah berisi kecuali `--force`.
- Anotasi manual dan `gold annotate` memakai path yang sama; jangan menjalankan keduanya untuk anotator yang sama.
- Kolom inti identik dengan `ANNOTATION_FIELDS`, jadi `gold merge` langsung membaca hasil manual.

**Hasil:**
- 109 baris per sheet, 210 KB; semua field anotasi kosong dan `check` melaporkan 109 verdict kosong tanpa slug asing.
- Konteks memakai budget per entry agar semua slug seed tetap terlihat; baris fan-out besar (hingga 202 seed) diberi catatan khusus di panduan.
- Unit test: 43 lulus, 3 integration skip.

**Temuan:**
- Delapan kandidat list/aggregation punya 90–202 seed (fan-out `MENTIONS`/`RELATED_TO`). Ini terlalu besar untuk anotasi manual dan perlu dipertimbangkan untuk di-drop atau dibatasi di generator berikutnya.

**File yang diubah:**
- `scripts/gold.py`, `scripts/cli.py`, `tests/test_gold.py`
- `gold/annotation_a.csv`, `gold/annotation_b.csv`, `gold/ANNOTATION_GUIDE.md`
- `README.md`

## 2026-12-02 - 15:53 - Generator, evaluator, dan benchmark E3-E5

**Commit:** a1db20f

**Deskripsi:**
Menambahkan `scripts/generate.py` (jawaban context-only + mode `closed-book`), `scripts/evaluate.py` (Recall@K, MRR, precision@K per hop dari `gold/queries.csv`, opsional EM/F1 dan LLM-judge), dan `scripts/bench.py` (E3 traversal, E4 breakdown per tahap, E5 pertumbuhan subset). `retrieve` kini mengembalikan `timings` per tahap dan `vector.chunks_for_entries` menjadi jembatan graph→chunk lewat payload `entry_id`.

**Catatan:**
- Konteks generator diambil dari chunk Qdrant milik entry hasil retrieval, bukan dari teks lokal, supaya metode graph/hybrid tetap memakai isi chunk yang sebenarnya.
- `evaluate --judge` menolak jalan bila `RAGAS_JUDGE_MODEL` sama dengan `LLM_MODEL`.
- `bench growth` destruktif (load+embed ulang per subset) sehingga butuh `--yes`; subset diurutkan sehingga 100% terakhir bila disertakan.
- Hasil ditulis ke `results/*.jsonl`, `results/*.summary.json`, dan `results/bench_*.json`; direktori `results/` belum di-commit karena belum ada run live.

**Hasil:**
- Unit test: 64 lulus, 3 integration skip (baru: 7 test generate, 9 evaluate, 5 bench).
- Smoke test offline: `evaluate` menolak tanpa `gold/queries.csv`; `generate` mengembalikan `I don't know from the given context.` dengan `error` koneksi Neo4j; `bench traverse` mencatat error koneksi alih-alih crash.

**Temuan:**
- `build_context` harus selalu menyertakan blok pertama walau melebihi budget, kalau tidak query dengan satu chunk panjang menghasilkan konteks kosong.
- Retrieval hybrid dianggap gagal total bila Neo4j mati, meski vector sehat; itu disengaja agar metrik tidak mencampur dua mode.

**File yang diubah:**
- `scripts/generate.py`, `scripts/evaluate.py`, `scripts/bench.py` (baru)
- `scripts/cli.py`, `scripts/retrieval.py`, `scripts/vector.py`
- `tests/test_generate.py`, `tests/test_evaluate.py`, `tests/test_bench.py` (baru)
- `README.md`, `docs/PROJECT_OVERVIEW.md`

## 2026-12-02 - 16:18 - Sheet adjudikasi manual setelah merge

**Commit:** 7693288

**Deskripsi:**
Menambahkan `hybridrag gold adjudicate-sheet` yang membuat `gold/decisions.csv` dari baris `needs_adjudication=true` di `gold/adjudication.csv`, lengkap dengan konteks fakta kartu, label A dan B, serta metrik kesepakatan. `hybridrag gold check` sekarang juga memvalidasi `decisions.csv`, dan alur manual didokumentasikan di `gold/ADJUDICATION_GUIDE.md`.

**Catatan:**
- Sheet hanya berisi baris yang tidak setuju; `--all` menyertakan baris setuju untuk inspeksi, tetapi keputusan baris itu diabaikan `finalize`.
- `gold adjudicate-sheet` dan `gold adjudicate` menolak menimpa `decisions.csv` yang sudah berisi keputusan kecuali diberi `--force`.
- Kolom keputusan sama dengan `DECISION_FIELDS`, jadi `finalize` membaca hasil manual tanpa konversi.
- Anotator/adjudicator tetap dilarang melihat chunk, embedding, atau hasil retrieval agar qrels tidak bias.

**Hasil:**
- `gold check` melaporkan verdict kosong/invalid, jawaban kosong non-drop, slug asing, qid duplikat, qid di luar adjudication, dan disagreement yang belum diputuskan.
- Unit test: 67 lulus, 3 integration skip.

**Temuan:**
- `finalize` melewati baris yang verdict-nya kosong, sehingga satu baris terlewat dapat menghilangkan pertanyaan dari gold tanpa error; `gold check` sekarang menandai kondisi itu lewat `undecided_disagreements`.

**File yang diubah:**
- `scripts/gold.py`, `scripts/cli.py`, `tests/test_gold.py`
- `gold/ADJUDICATION_GUIDE.md` (baru), `README.md`
## 2026-12-02 - 23:43 - Anotasi gold set dengan GLM, Kimi, dan Claude Haiku

**Commit:** belum di-commit

**Deskripsi:**
Mengisi 109 kandidat gold query set dengan dua anotator LLM dari keluarga berbeda dan satu adjudicator, mengikuti `gold/ANNOTATION_GUIDE.md`. Hasilnya 94 query final setelah adjudikasi. Karena key API langganan OpenCode sudah kedaluwarsa, anotasi dijalankan lewat `opencode run` memakai `scripts/gold_go.py` baru, bukan `hybridrag gold annotate` yang memanggil HTTP.

**Catatan:**
- Model: anotator A `opencode-go/glm-5.3-flash`, anotator B `opencode-go/kimi-k3`, adjudicator `opencode-go/claude-haiku-5-5`. Tiga keluarga berbeda.
- `gold/annotation_a.csv` dan `b.csv` diisi per batch 8 baris, cache per `qid` di `data/gold/go/`. Rerun tidak mengulang baris yang sudah selesai.
- `data/` tidak ada di salinan kerja, jadi korpus dibangun ulang: 433 halaman, 253 fact card, coverage 58,4%, identik dengan angka sebelumnya.
- `gold annotate` dan `gold adjudicate` resmi tidak dipakai karena `TOKENHARBOR_API_KEY` dan credential OpenCode sudah expired (HTTP 401). `scripts/gold_go.py` memakai `opencode run` di langganan yang sama.
- Setelah `gold finalize`, `python -m scripts.gold_go postprocess` wajib dijalankan lagi kalau `finalize` diulang, karena baris list/aggregation dihitung ulang dari `seed_entry_ids`.

**Hasil:**
- Anotator A: 36 keep, 57 fix, 16 drop. Anotator B: 39 keep, 48 fix, 22 drop.
- `gold merge`: 40 baris perlu adjudikasi, answer agreement 0,633.
- `gold kappa`: verdict 0,72; hops 0,942; verdict agreement 0,826.
- Adjudikasi 40 baris: 25 keep, 15 drop. Final 94 query, 69 agreed dan 25 adjudicated.
- Mix final: 30 hop-1, 30 hop-2, 23 hop-3, 11 list/aggregation. Dalam toleransi target (33/33/22/12, ±3), total 94 dari target 100.
- Validasi final: 0 slug asing, 0 pertanyaan duplikat, 0 jawaban kosong pada baris non-drop.
- Unit test: 47 lulus, 3 integration skip (4 test baru untuk `gold_go`).

**Temuan:**
- `gold.py` memakai `set(relations.build_index(...).values())` sebagai daftar slug sah. Karena `build_index` menyimpan satu nilai per kunci, entry yang title ternormalisasinya bertabrakan (mis. `old-earth` dengan "Old Earth") tidak pernah muncul sebagai value dan dilaporkan sebagai slug asing. Diperbaiki dengan menambahkan seluruh `entry_id` ke himpunan itu di `check_sheets` dan `validate`.
- Empat baris list menjawab "N entries, listed in gold_entry_ids", bukan daftar judul. `postprocess` menggantinya dengan judul asli dari korpus.
- Satu baris aggregation (q0107) memasukkan hub `paul-atreides` ke `gold_entry_ids` sehingga jumlah id (3) tidak sama dengan jawaban (2). `postprocess` sekarang menurunkan ulang semua baris list/aggregation dari `seed_entry_ids` tanpa hub, sehingga jumlah id, jawaban, dan bukti konsisten.
- Sebagian jawaban fact berupa kalimat panjang, bukan frasa pendek. Tidak diubah karena masih benar dan metrik utama proyek berbasis entry, tetapi perlu dicatat sebagai keterbatasan kualitas.
- Satu baris (q0068) berlabel `path` padahal hops 1 dan isinya fakta. Tipe tidak dipakai untuk pembagian bucket, jadi dibiarkan.
- `opencode run` menambah sekitar 11 ribu token system prompt per panggilan. Batching 8 baris menekan overhead itu; total panggilan sekitar 40, bukan 258.

**File yang diubah:**
- `scripts/gold_go.py` (baru), `tests/test_gold_go.py` (baru)
- `scripts/gold.py`
- `gold/annotation_a.csv`, `gold/annotation_b.csv`
- `gold/adjudication.csv`, `gold/decisions.csv`, `gold/queries.csv` (baru)
- `docs/PROGRESS.md`

## 2026-12-02 - 16:20 - Perbaiki jawaban kosong akibat thinking qwen3

**Commit:** f06817a

**Deskripsi:**
Run `evaluate --method hybrid --generate --judge` pertama menghasilkan 85/94 jawaban kosong. Diagnosis: qwen3 menjalankan mode thinking sehingga budget 200 token habis di dalam blok `<think>` yang tidak tertutup. Perbaikan di `generate.py`: tambahkan soft switch `/no_think`, buang blok think tertutup maupun tidak tertutup, naikkan max_tokens ke 300, dan retry sekali saat output kosong. Di `evaluate.py`: EM/F1 membuang sitasi "(Judul)" di ujung jawaban, dan prompt judge diperjelas bahwa gold bisa berupa frasa singkat sementara prediksi berupa kalimat penuh.

**Catatan:**
- `results/hybrid.jsonl` yang ada adalah run lama sebelum fix dan akan di-regenerate sepenuhnya.
- Judge RAGAS/qwen3:8b aman karena Ollama menonaktifkan thinking pada mode JSON terstruktur.

**Hasil:**
- Unit test: 75 lulus, 3 integration skip (5 test baru).

**Temuan:**
- Median panjang gold_answer hanya 14 karakter (83/94 <= 60), jadi EM/F1 bermakna begitu jawaban generator benar.
- 9 baris yang sempat ter-judge menunjukkan pola: jawaban terpotong ("The hom") dinilai incorrect dengan benar.

**File yang diubah:**
- `scripts/generate.py`, `scripts/evaluate.py`, `tests/test_generate.py`, `tests/test_evaluate.py`

## 2026-12-02 - 23:45 - JSON mode generator dan chunk konteks relevan

**Commit:** b4a2e69

**Deskripsi:**
Regenerate pertama dengan fix /no_think masih menghasilkan 63/94 jawaban kosong: endpoint OpenAI-compat Ollama mengabaikan soft switch. Dua perbaikan: (1) `_chat` generator kini memakai `response_format={"type":"json_object"}` berbentuk `{"answer": str}` — jalur yang sama yang terbukti menghasilkan konten saat anotasi gold, karena Ollama menonaktifkan thinking untuk structured output; fallback ke plain-text bila endpoint menolak. (2) `vector.chunks_for_entries` menerima `query` dan melakukan ANN per entry sehingga chunk konteks dipilih berdasarkan relevansi terhadap pertanyaan, bukan urutan scroll acak.

**Catatan:**
- Recall@K/MRR tidak terpengaruh (retrieval tidak diubah); yang berubah adalah kualitas konteks dan keluaran generator.
- `max_tokens` generator naik ke 400.

**Hasil:**
- Unit test: 78 lulus, 3 integration skip (3 test baru).

**Temuan:**
- Prompt JSON perlu escape `{{"answer": str}}` pada RAG_SYSTEM karena sistem prompt di-`format()`; closed-book tidak di-format sehingga pakai kurung tunggal.

**File yang diubah:**
- `scripts/generate.py`, `scripts/vector.py`, `tests/test_generate.py`, `tests/test_vector.py`

## 2026-12-03 - 01:17 - think=false native Ollama dan larangan jawaban bernomor

**Commit:** 9118062

**Deskripsi:**
Regenerate ketiga masih menyisakan 42/94 jawaban kosong (llm_s 8-12 dtk = dua attempt habis di reasoning): soft switch `/no_think` maupun structured output tidak mematikan thinking qwen3 pada build Ollama di mesin anggota. Sesuai dokumentasi Ollama, endpoint `/v1/chat/completions` menerima field `think`; request generator (dan judge) kini mengirim `think:false` via `extra_body`, dengan fallback bertingkat bila server menolak. `max_tokens` naik ke 800. Prompt RAG menambah aturan: jawaban path wajib menyebut judul entry, bukan nomor konteks seperti [2], karena judge mencocokkan gold judul.

**Catatan:**
- Fallback: extra_body+response_format -> response_format saja -> plain.
- Judge `RAGAS_JUDGE_MODEL` (hf Qwen3-4B) mendapat perlakuan sama.

**Hasil:**
- Unit test: 79 lulus, 3 integration skip (2 test baru: payload think=false, fallback saat field ditolak).

**Temuan:**
- Pola jawaban hop-2/3 "Entry [2]" muncul 7+ kali pada run sebelumnya; judge menilai incorrect padahal isi benar, jadi ini bug prompt, bukan miskonduksi model.

**File yang diubah:**
- `scripts/generate.py`, `scripts/evaluate.py`, `tests/test_generate.py`

## 2026-12-03 - 14:10 - Analisis run generator qwen2.5, kalibrasi judge, konteks triple

**Commit:** 846ac35

**Deskripsi:**
Regenerate dengan `LLM_MODEL=qwen2.5:1.5b` (non-thinking) menyelesaikan masalah jawaban kosong: 0/94 kosong, EM hop-1 naik ke 0.34 dan F1 0.47. Analisis 21 jawaban hop-1 yang dinilai salah judge menunjukkan ~6 parafrasa benar dinilai salah (CHOAM, House Ginaz, "Canopus system"), sehingga prompt judge diberi aturan eksplisit: parafrasa benar, qualifier minor benar, parsial dari gold multi-bagian salah, kontradiksi salah. Untuk multi-hop: jawaban hop-2/3 dominan entry buku ("Dune: The Battle of Corrin") karena rantai edge tidak terbawa di prosa chunk; ditambahkan `graph_triples` (triple 1..depth hop dari entry ter-retrieve) yang bisa dimasukkan ke konteks via `--graph-triples`.

**Catatan:**
- `results/hybrid.jsonl` (qwen2.5:1.5b) dan `results/hybrid.jsonl.qwen3` (qwen3:1.7b) di-commit sebagai perbandingan ablasi model generator.
- Recall@K/MRR identik di kedua run (0.6452/0.609) - retrieval tidak berubah, yang berubah hanya generator.

**Hasil:**
- Unit test: 83 lulus, 3 integration skip (4 test baru).

**Temuan:**
- Judge hop-2/3 sekarang benar menandai salah: jawaban memang entitas yang berbeda, bukan gaya bahasa.
- Kelemahan multi-hop chunk-RAG adalah temuan E2 yang sah; triple graph adalah kandidat perbaikan dan ablasi E8.

**File yang diubah:**
- `scripts/evaluate.py`, `scripts/generate.py`, `scripts/retrieval.py`, `scripts/cli.py`
- `tests/test_generate.py`, `tests/test_retrieval.py`, `README.md`

## 2026-12-03 - 17:57 - Pre-check deterministik judge dan command compare

**Commit:** b5485e0

**Deskripsi:**
Rerun hybrid dengan judge terkalibrasi membuktikan perubahan diterapkan (2 verdict flip; generator answers 100% identik karena temp 0), tetapi judge hf Qwen3-4B masih menyalahi instruksinya sendiri pada kasus match trivial - "Canopus system" vs gold "Canopus" padahal contoh itu ada harfiah di prompt. Solusi: `gold_contained` menerima jawaban secara deterministik bila semua token gold ternormalisasi ada di prediksi, sehingga hanya kasus sisanya yang diadili LLM. Ditambah `hybridrag compare` yang merangkum semua `results/*.summary.json` jadi satu tabel.

**Catatan:**
- Parsial gold multi-bagian tetap tidak auto-accept ("St. Alia of the Knife" vs 2 gelar).
- Angka EM/F1 identik dengan run sebelumnya karena prompt generator tidak berubah.

**Hasil:**
- Unit test: 86 lulus, 3 integration skip (4 test baru).

**Temuan:**
- Kelemahan judge kecil pada instruksi eksplisit dicatat sebagai limitation laporan; pre-check menutup kasus paling jelas.

**File yang diubah:**
- `scripts/evaluate.py`, `scripts/cli.py`, `tests/test_evaluate.py`
- `results/hybrid.jsonl`, `results/hybrid.summary.json`

## 2026-12-02 - 14:44 - UI React + FastAPI untuk demo retrieval

**Commit:** d442f16

**Deskripsi:**
Menambahkan UI React (Vite) dengan backend FastAPI untuk melihat hasil retrieval vektor: skor, judul, section, teks, dan tautan ke halaman sumber. `scripts/vector.search` sekarang mengembalikan `url` dan teks utuh, dan model embedding di-cache agar tidak dimuat ulang setiap query.

**Catatan:**
- Rencana awal memakai Streamlit dan sempat jalan. Diganti React + FastAPI atas permintaan, sebelum ada commit. `ui/app.py` dihapus supaya hanya ada satu UI.
- Frontend memanggil `/api/search` lewat proxy Vite, jadi tidak perlu CORS di dev. Dua proses: uvicorn di 8000, Vite di 5173.
- FastAPI dan uvicorn masuk grup dependensi `ui`; `httpx` masuk grup `dev` untuk `TestClient`.
- Backend mengembalikan 503 dengan pesan jelas saat Qdrant mati, tidak melempar traceback. `GET /api/health` melaporkan status koleksi.
- Pemotongan teks 240 karakter dihapus dari backend. UI menampilkan teks penuh dalam kotak bergulir. Efek samping: output `hybridrag ask` lebih panjang.
- Belum ada generator jawaban, jadi UI hanya menampilkan passage.

**Hasil:**
- Unit test: 19 lulus, 3 integration skip (16 lama + 3 test API).
- `uvicorn api.main:app` boot; `/api/health` mengembalikan `ok:false` dan nama koleksi saat Qdrant mati; `/api/search` membalas 503 dengan pesan yang terbaca.
- `npm run build` sukses (225 kB JS, 71 kB gzip).
- Jalur render React belum diuji di browser karena Qdrant tidak berjalan di sini.

**Temuan:**
- Koleksi Qdrant punya nama berbeda di dua tempat: `scripts/config.py` default `dune_chunks`, `.env.example` memakai `chunks`. Kalau `.env` tidak lengkap, `embed` dan `ask` bisa menunjuk koleksi berbeda dan UI tampak kosong tanpa error. Default di `config.py` sudah diseragamkan ke `chunks`.
- `EMBED_MODEL` dan `LLM_MODEL` di `config.py` masih berbeda dari `.env.example`; belum diubah.
- Salinan kerja ini tidak punya `data/` maupun `.env`, jadi verifikasi live terhadap Qdrant tidak bisa dilakukan di sini.

**File yang diubah:**
- `api/main.py`, `api/__init__.py`, `tests/test_api.py`, `web/package.json`, `web/package-lock.json`, `web/vite.config.js`, `web/index.html`, `web/.gitignore`, `web/src/main.jsx`, `web/src/App.jsx`, `web/src/styles.css` (baru)
- `scripts/vector.py`, `scripts/config.py`, `pyproject.toml`, `uv.lock`, `README.md`, `docs/PROGRESS.md`

## 2026-12-02 - 21:21 - Detail entri dan graph di UI

**Commit:** 3e18752

**Deskripsi:**
Menambahkan endpoint `GET /api/entry/{entry_id}` yang membaca satu `Entry` dari Neo4j: header, fact card, relasi keluar, dan backlink. Di UI, setiap hasil pencarian punya tombol "Lihat detail" yang membuka panel berisi data itu, dan entri terkait di dalam panel bisa diklik untuk berpindah.

**Catatan:**
- `scripts/graph.run_query` sekarang menerima `params` selain `limit`, supaya `entry_id` dioper sebagai parameter Neo4j, bukan dirangkai ke string Cypher.
- Empat query terpisah, bukan satu query besar: header, facts, relasi keluar, backlink. Tiap query dibatasi `LIMIT $limit` (default 50) karena supernode seperti Arrakis bisa punya banyak edge.
- Relasi keluar menyertakan node `Entity`, tidak hanya `Entry`. Untuk `Entity`, judul diambil dari `name` dan tidak bisa diklik.
- Neo4j mati dibalas 503 dengan pesan yang jelas. Entri tidak dikenal dibalas 404.
- Test API dilewati otomatis lewat `importorskip` kalau grup `ui` belum dipasang, supaya `uv run pytest` tidak gagal saat koleksi test pada mesin yang hanya memakai CLI.

**Hasil:**
- Unit test: 22 lulus, 4 integration skip.
- `npm run build` sukses (228 kB JS, 72 kB gzip).
- Uji live dengan Neo4j mati: `/api/entry/arrakis` membalas 503 dengan pesan koneksi, `/api/health` tetap 200.
- Panel detail belum dilihat di browser dengan data sungguhan karena Neo4j tidak berjalan di sini.

**Temuan:**
- Batch Cypher sempat membuat dua `OPTIONAL MATCH` berurutan menghasilkan produk kartesius antara kategori dan penulis; `collect(DISTINCT ...)` membuat hasilnya tetap benar.
- Belum ada batas jumlah relasi di sisi UI selain scroll. Untuk supernode, 50 baris masih wajar.

**File yang diubah:**
- `api/main.py`, `web/src/EntryDetail.jsx` (baru), `web/src/App.jsx`, `web/src/styles.css`, `scripts/graph.py`, `tests/test_api.py`, `tests/test_integration.py`, `README.md`, `docs/PROGRESS.md`

## 2026-12-02 - 21:27 - Peta relasi radial di panel detail

**Commit:** 34c5ad7

**Deskripsi:**
Menambahkan komponen `RelationMap` yang menggambar entri terpilih di tengah dan tetangganya pada elips, dengan garis dari pusat ke tiap node. Node `Entry` bisa diklik untuk berpindah, node `Entity` hanya label. Tidak ada dependensi baru dan tidak ada perubahan backend karena datanya sudah dikirim `/api/entry/{entry_id}`.

**Catatan:**
- Tetangga digabung dari relasi keluar dan backlink, lalu dideduplikasi per `entry_id`. Maksimal 10 node; sisanya dilaporkan di caption "N dari M relasi ditampilkan."
- SVG dirender tangan, tanpa pustaka graf, supaya tidak menambah berat bundle untuk satu panel.
- Tata letak deterministik: sudut dibagi rata mulai dari atas. Label dipotong 20 karakter untuk node dan 26 karakter untuk pusat.
- Node tanpa `is_entry` (Entity) sengaja tidak punya handler klik dan memakai warna muted.

**Hasil:**
- `npm run build` sukses (229 kB JS, 72,6 kB gzip).
- Render statis `RelationMap` dengan data contoh diverifikasi lewat esbuild dan `renderToStaticMarkup`: 4 lingkaran (1 pusat + 3 tetangga), 3 label, duplikat `Mentat` tergabung, caption "3 relasi."
- Tampilan di browser belum dicek dengan data sungguhan.

**Temuan:**
- Node pada posisi kiri dan kanan elips bisa berdekatan secara vertikal kalau jumlah tetangga banyak. Untuk 10 node masih terbaca; kalau nanti perlu lebih, tata letak lingkaran penuh lebih aman.

**File yang diubah:**
- `web/src/RelationMap.jsx` (baru), `web/src/EntryDetail.jsx`, `web/src/styles.css`, `README.md`, `docs/PROGRESS.md`

## 2026-12-02 - 21:30 - Tab jelajah entri

**Commit:** c9a41f2

**Deskripsi:**
Menambahkan tab "Jelajah" yang menampilkan daftar entri dari Neo4j tanpa perlu query, dengan filter judul dan kategori. Klik satu entri membuka panel detail yang sama seperti dari hasil pencarian. Backend menambah `GET /api/entries` (`q`, `category`, `limit`) dan `GET /api/categories` (nama plus jumlah entri).

**Catatan:**
- Daftar dibatasi 60 entri per permintaan; batas keras 200 lewat validasi `Query`, di luar itu dibalas 422.
- Filter kategori diterapkan dari `collect(DISTINCT c.name)` di Cypher, jadi entri tanpa kategori tetap muncul saat filter kosong.
- Input judul memakai tombol "Terapkan", bukan pencarian langsung per ketikan, supaya tidak perlu debounce.
- Panel detail dipindah ke luar layout dua kolom agar dipakai bersama oleh tab Cari dan Jelajah.

**Hasil:**
- Unit test: 24 lulus, 5 integration skip (2 test API baru, 1 integration baru).
- `npm run build` sukses (232 kB JS, 73 kB gzip).
- Uji live dengan Neo4j mati: `/api/entries` dan `/api/categories` membalas 503; `limit=500` dibalas 422.
- Tampilan tab dan daftar entri belum dicek di browser dengan data sungguhan.

**Temuan:**
- `run_query` menerima parameter `limit` yang tidak dipakai di query kategori. Neo4j mengabaikan parameter berlebih, jadi aman, tetapi tetap satu ketidakkonsistenan kecil.

**File yang diubah:**
- `api/main.py`, `web/src/Browse.jsx` (baru), `web/src/App.jsx`, `web/src/styles.css`, `tests/test_api.py`, `tests/test_integration.py`, `README.md`, `docs/PROGRESS.md`

## 2026-12-02 - 22:04 - Halaman lanjutan di Jelajah dan tautan sumber di detail

**Commit:** 3421ef7

**Deskripsi:**
`GET /api/entries` sekarang menerima `offset` dan mengembalikan `{total, entries}`, sehingga tab Jelajah bisa memuat semua 433 entri lewat tombol "Muat lebih banyak", bukan berhenti di 60. Panel detail juga menampilkan tautan "Buka halaman sumber" yang tadinya hanya ada di kartu hasil pencarian.

**Catatan:**
- Total dihitung dengan satu query `count` memakai filter yang sama, jadi angka "Menampilkan N dari M" tetap benar saat filter aktif.
- Offset divalidasi minimal 0 dan limit maksimal 200.
- `Browse` memakai satu efek yang bergantung pada `filters` dan `offset`. Ganti filter mereset offset ke 0, tombol memuat lanjut memakai `entries.length` sebagai offset. Cleanup `cancelled` mencegah respons lama menimpa hasil filter baru.
- Fetch kategori dan fetch entri tetap terpisah; kegagalan kategori hanya mengosongkan pilihan filter, tidak memblokir daftar.

**Hasil:**
- Unit test: 25 lulus, 5 integration skip (satu test validasi offset baru).
- `npm run build` sukses (232 kB JS, 73,5 kB gzip).
- Perilaku 503 dan 422 tetap sama seperti sebelumnya; bentuk respons `/api/entries` berubah, dan test lama disesuaikan.

**Temuan:**
- Tanpa `total`, tombol "Muat lebih banyak" tidak bisa tahu kapan berhenti; karena itu respons diubah menjadi objek, bukan daftar. Ini breaking change untuk konsumen lain, tetapi saat ini hanya `Browse.jsx` yang memakainya.

**File yang diubah:**
- `api/main.py`, `web/src/Browse.jsx`, `web/src/EntryDetail.jsx`, `web/src/styles.css`, `tests/test_api.py`, `tests/test_integration.py`, `README.md`, `docs/PROGRESS.md`

## 2026-12-03 - 07:10 - Tab Tanya dan Evaluasi di UI

**Commit:** deede86

**Deskripsi:**
Menambahkan dua tab baru. "Tanya" memanggil `generate.answer` lewat `POST /api/ask`: retrieval dijalankan lebih dulu supaya UI bisa menampilkan judul entri, lalu jawaban, sitasi, entri hasil retrieval, dan timings. "Evaluasi" memanggil `evaluate.evaluate` lewat `POST /api/evaluate` dan menampilkan ringkasan metrik, tabel per hop, dan tabel per query. `GET /api/gold/queries` mengisi picker pertanyaan tanpa membocorkan gold answer.

**Catatan:**
- Evaluasi di UI sinkron dan dibatasi `limit` 1..94. Evaluasi penuh tetap lewat CLI.
- Satu metode per run, belum ada tombol bandingkan semua metode.
- `judge` default mati karena butuh model kedua; `generate` default hidup.
- Mode closed-book tidak memanggil retrieval sama sekali, jadi daftar entri kosong.
- Hasil evaluasi ditulis ke `results/ui-<method>-<timestamp>.jsonl`; endpoint membaca balik file itu untuk tabel per query.
- Gold answer hanya ditampilkan di tab Evaluasi, tidak di tab Tanya.

**Hasil:**
- Unit test: 93 lulus, 5 integration skip (6 test API baru).
- `npm run build` sukses (34 modul, 242 kB JS, 75,5 kB gzip).
- Uji live belum dilakukan: Qdrant dan Neo4j tidak berjalan di mesin ini; Ollama hidup.

**Temuan:**
- `evaluate.read_queries` memakai `SystemExit`, jadi endpoint menangkapnya dan membalas 400/503 alih-alih membiarkan proses mati.
- `judge_answer` menolak jalan kalau `RAGAS_JUDGE_MODEL` sama dengan `LLM_MODEL`; konfigurasi default sudah berbeda (`qwen2.5:7b-instruct` vs `qwen3:8b`).

**File yang diubah:**
- `api/main.py`, `web/src/Ask.jsx` (baru), `web/src/Evaluate.jsx` (baru), `web/src/App.jsx`, `web/src/styles.css`, `tests/test_api.py`, `README.md`, `docs/PROGRESS.md`

## 2026-12-03 - 07:32 - Perbandingan metode, unduhan, konteks, dan state URL

**Commit:** 9205044

**Deskripsi:**
Menambah empat hal. Tab Evaluasi punya tombol "Bandingkan metode" yang menjalankan vector, graph, bm25, dan hybrid dengan parameter sama secara retrieval-only, lalu menampilkan R@3, R@5, R@10, MRR, dan p50; klik satu baris memuat detail per query metode itu. Hasil evaluasi bisa diunduh sebagai JSON (summary + records) atau CSV (satu baris per query). Tab Tanya menampilkan chunk konteks yang dipakai generator. Tab aktif, pertanyaan, dan entri terpilih disimpan di URL. `/api/health` sekarang memeriksa Qdrant, Neo4j, dan endpoint LLM secara terpisah.

**Catatan:**
- Perbandingan memakai `POST /api/evaluate` yang sudah ada, dipanggil empat kali berurutan dengan `generate` dan `judge` dipaksa mati. Tidak ada endpoint baru.
- Unduhan dibuat di browser dari respons evaluasi, jadi tidak perlu endpoint file dan tidak ada path traversal.
- `generate.generate` sekarang menyertakan `text` di `contexts`; `/api/ask` meneruskannya sebagai `contexts`.
- State URL memakai `history.replaceState` supaya tidak menumpuk riwayat, dan parameter lain dipertahankan.
- Health memakai timeout 2 detik per layanan. `ok` benar hanya kalau ketiganya hidup; `points` dan `error` Qdrant tetap ada untuk kompatibilitas.
- `Ask` memakai state pertanyaan milik `App`, jadi pindah tab tidak menghapus pertanyaan.

**Hasil:**
- Unit test: 94 lulus, 5 integration skip (satu test health dan satu assertion konteks).
- `npm run build` sukses (245,8 kB JS, 76,6 kB gzip).
- `/api/health` live: Qdrant dan Neo4j gagal, LLM hidup, total sekitar 1,6 detik.
- Uji UI di browser belum dilakukan karena Qdrant dan Neo4j tidak berjalan.

**Temuan:**
- `models.list()` hanya membuktikan endpoint LLM hidup, bukan model sudah di-pull. Default `qwen2.5:7b-instruct` tidak persis ada di daftar Ollama lokal (yang ada `qwen2.5:7b-instruct-q4_K_M`), jadi status LLM hijau belum tentu berarti model siap dipakai.
- Perbandingan tetap memuat ulang entri dan BM25 empat kali karena memakai endpoint evaluasi standar. Untuk limit kecil ini cepat; kalau nanti dipakai untuk 94 query, endpoint khusus lebih hemat.

**File yang diubah:**
- `api/main.py`, `scripts/generate.py`, `web/src/App.jsx`, `web/src/Ask.jsx`, `web/src/Evaluate.jsx`, `web/src/styles.css`, `tests/test_api.py`, `tests/test_generate.py`, `README.md`, `docs/PROGRESS.md`

## 2026-12-03 - 18:37 - UI dirombak meniru duneawakening.com

**Commit:** (belum; git worktree di repo ini rusak — `.git` menunjuk ke `lostmediawiki/.git/worktrees/UI` yang tidak ada, jadi belum bisa commit)

**Deskripsi:**
Mengubah seluruh tampilan web UI agar mirip duneawakening.com (halaman utama, universe-of-dune, media, game-updates): palet emas `#f4cf8b` di atas hitam, aksen krem `#fff5d2`, hover ungu `#e39de3`/`#e5c6ff`, kartu hitam-50% radius 8px, font Archivo (pengganti TT Firs Neue) + Raleway (font body asli situs), ikon berlian (rotated square) ala situs, transisi `cubic-bezier(0.94, 0.17, 0.11, 0.73)`, dan footer gaya situs. Semua teks UI dialihbahasakan ke Inggris sesuai situs referensi.

**Catatan:**
- Struktur fungsi tidak berubah: lima view tetap (Search, Ask, Browse, Map, Evaluate), tab & URL params tetap; hanya bahasa, tema, header, hero, kartu, tombol, dan footer yang diubah.
- View Search kini punya landing hero (judul besar uppercase + eyebrow lowercase ala "the universe").
- Status layanan (Qdrant/Neo4j/LLM) dan jumlah chunk dipindah dari navbar ke footer, ditata ulang seperti baris legal situs referensi; footer menambah disclaimer fan-made.
- Palet node graf diganti ke keluarga warna emas/ungu situs; atmosfer debu/bukit pasir dipertahankan tapi dinetralkan ke abu gelap.
- Kelas legacy (`.detail*`, `.health-row`, `.status`, `.sub`) dipertahankan walau tak dipakai JSX, sesuai aturan surgical changes.
- Tanpa aset/gambar dari situs referensi (hak cipta); tanpa dependensi baru; tanpa router/offcanvas/newsletter.

**Hasil:**
- `npm run build`: sukses, 273,66 kB JS (85,58 kB gzip) dan 27,77 kB CSS (6,08 kB gzip).
- `vite preview` + curl: HTML, JS, CSS semuanya 200 dan `lang="en"` ter-serve.
- Audit kelas: semua `className` di JSX ada padanannya di styles.css baru.
- Verifikasi visual via screenshot tidak bisa dilakukan (tidak ada playwright/chromium di sandbox ini) — perlu cek mata manusia di `npm run dev`.

**Temuan:**
- TT Firs Neue itu font komersial, jadi dipakai Archivo sebagai pendekat terdekat di Google Fonts; Raleway persis sama karena gratis.
- Diamond marker situs ternyata sekadar `<rect transform="rotate(45)">` 12x11 — direplikasi sebagai data-URI di CSS var, tak butuh komponen React.

**File yang diubah:**
- `web/index.html`, `web/src/styles.css` (rombak total), `web/src/App.jsx`, `web/src/PromptBox.jsx`, `web/src/Ask.jsx`, `web/src/Browse.jsx`, `web/src/Evaluate.jsx`, `web/src/Graph.jsx`, `web/src/EntryDetail.jsx`, `web/src/RelationMap.jsx`, `README.md`, `docs/PROGRESS.md`

## 2026-12-03 - 19:25 - Artikel wiki dari prosa hasil parse

**Commit:** (belum)

**Deskripsi:**
Panel detail entri diubah menjadi halaman artikel penuh. `GET /api/entry/{entry_id}` sekarang juga mengembalikan `tldr`, `sections`, `faq`, `sources`, dan `body_available` dari `data/parsed/entries.jsonl`. Artikel menampilkan daftar isi, isi per bagian, FAQ, sumber, fact card, relasi, dan peta relasi. Tab lain tetap ada, dan tombol Kembali mengembalikan tab sebelumnya.

**Catatan:**
- Prosa hanya ada di `entries.jsonl`, bukan di Neo4j. Loader menyimpan seluruh file di memori dan memuat ulang hanya kalau pasangan path dan mtime berubah.
- Kalau file hasil parse tidak ada, endpoint tetap 200 dengan `body_available: false`; UI menyarankan menjalankan `hybridrag parse`.
- Tautan antar entri tidak dirender inline karena teks hasil parse tidak menyimpan posisi anchor. Navigasi tetap lewat daftar relasi.
- `lead` tidak dikirim karena isinya sama dengan `description`.

**Hasil:**
- `pytest`: 99 lulus, 5 skip (3 test baru untuk loader wiki).
- `npm run build`: sukses, 269,9 kB JS.
- Uji live artikel belum dilakukan karena Neo4j tidak berjalan.

**Temuan:**
- Bagian `intro` sering mengulang ringkasan dengan kalimat lebih panjang, jadi ringkasan dan intro bisa terlihat mirip.
- Cache memuat seluruh 433 entri (6,6 MB JSON); cukup untuk UI lokal, tapi bukan pola untuk dataset jauh lebih besar.

**File yang diubah:**
- `api/main.py`, `web/src/App.jsx`, `web/src/EntryDetail.jsx`, `web/src/styles.css`, `tests/test_api.py`, `README.md`, `docs/PROGRESS.md`

## 2026-12-03 - 19:25 - Peta graf global dan fokus entri

**Commit:** (belum)

**Deskripsi:**
Menambahkan `GET /api/graph` dengan parameter `seed`, `depth`, `limit`, dan `category`. Tanpa `seed` endpoint mengembalikan entri berderajat tertinggi beserta relasi antar mereka; dengan `seed` mengembalikan ego network 1 sampai 2 hop. Tab **Peta** menggambar hasilnya dengan `d3-force`: pan, tombol zoom, filter kategori dan tipe relasi, batas entri, hover menyorot tetangga, dan klik node membuka artikel. Artikel punya tombol "Lihat di peta" yang mengisi `seed`.

**Catatan:**
- Node diambil `limit + 1` supaya `truncated` bisa dilaporkan tanpa query hitung terpisah.
- Edge hanya diambil kalau kedua ujungnya masuk himpunan node, jadi hasil selalu konsisten dengan yang tampil.
- Layout dihitung sinkron 260 tick, tanpa animasi, supaya render deterministik dan sederhana.
- `d3-force` adalah dependensi baru; rendering tetap SVG manual.
- Graf penuh berisi 433 entri dan 6.418 tautan prosa, jadi batas node default 150.

**Hasil:**
- `pytest`: 99 lulus, 5 skip (3 test baru untuk endpoint graph, termasuk truncation dan error 503).
- `npm run build`: sukses, 269,9 kB JS (85,2 kB gzip).
- Uji live belum dilakukan karena Neo4j tidak berjalan; sintaks Cypher belum diverifikasi terhadap database sungguhan.

**Temuan:**
- SVG dengan 150 node masih wajar. Kalau batas dinaikkan mendekati 400 dan interaksi terasa berat, edge perlu dipindah ke canvas.
- Query ego memakai variable-length path, jadi kedalaman dibatasi 2 lewat validasi Pydantic.

**File yang diubah:**
- `api/main.py`, `web/src/App.jsx`, `web/src/Graph.jsx` (baru), `web/src/EntryDetail.jsx`, `web/src/styles.css`, `web/package.json`, `web/package-lock.json`, `tests/test_api.py`, `README.md`, `docs/PROGRESS.md`

## 2026-12-03 - 19:25 - Statistik per jawaban di tab Tanya

**Commit:** (belum)

**Deskripsi:**
Tab Tanya menampilkan pertanyaan sebagai bubble dan jawaban sebagai kartu, lalu kartu statistik berisi metode, mode, `top_k`, `depth`, rerank, jumlah entri, sitasi, chunk konteks, ukuran konteks dalam karakter dan perkiraan token, panjang jawaban, total waktu, dan rincian waktu per tahap.

**Catatan:**
- Semua angka dihitung dari respons `/api/ask` yang sudah ada, tidak ada endpoint atau field baru.
- Total waktu adalah jumlah seluruh nilai `timings` karena tahap retrieval, context, dan LLM berjalan berurutan tanpa tumpang tindih.
- Perkiraan token memakai karakter dibagi 4, hanya indikator kasar.

**Hasil:**
- `npm run build`: sukses.
- Uji live menunggu Qdrant, Neo4j, dan model LLM siap.

**Temuan:**
- Respons `/api/ask` tidak membawa skor per entri, jadi statistik belum bisa menampilkan sebaran skor retrieval.

**File yang diubah:**
- `web/src/Ask.jsx`, `web/src/styles.css`, `README.md`, `docs/PROGRESS.md`

## 2026-12-03 - 19:33 - Perbaiki prompt enrich yang tak pernah bisa jalan

**Commit:** fd0bec2

**Deskripsi:**
`enrich` dijalankan pertama kali (LLM_MODEL=qwen2.5:1.5b) dan langsung crash dengan KeyError '"relations"': literal JSON di SYSTEM_PROMPT ditafsirkan str.format sebagai placeholder. Escape kurung kurawal literal, sisakan {relations}, dan tambah test build_messages agar prompt tetap format-safe.

**Catatan:**
- Bug tak pernah ketahuan karena enrich memang belum pernah dijalankan sebelumnya (data/llm kosong).
- enrich kini berjalan dengan qwen2.5:1.5b (non-thinking, cocok untuk ekstraksi JSON).

**Hasil:**
- Unit test: 87 lulus, 3 integration skip (1 test baru).

**File yang diubah:**
- `scripts/llm.py`, `tests/test_llm_schema.py`

## 2026-12-03 - 20:21 - enrich: think=false dan retry untuk model ekstraksi

**Commit:** 201a1a2

**Deskripsi:**
34 cache enrich pertama semuanya kosong ("missing relations list") karena model ekstraksi Qwen3.5-2B (thinking) menghabiskan budget di reasoning, dan `scripts/llm.py` belum punya proteksi apa pun. Ekstraksi kini: request `think:false` via `extra_body` dengan fallback bertingkat (json -> plain), strip blok `<think>` tertutup maupun tidak, retry sekali saat konten kosong, `max_tokens=1024`, dan teks halaman dipotong 12000->9000 karakter agar JSON 30 relasi muat di context window.

**Catatan:**
- Cache kosong harus ditimpa dengan `enrich --force` (tanpa --force akan di-skip).
- Alternatif model: qwen2.5:1.5b/3b non-thinking bebas masalah ini.

**Hasil:**
- Unit test: 90 lulus, 3 integration skip (3 test baru).

**File yang diubah:**
- `scripts/llm.py`, `tests/test_llm_schema.py`

## 2026-12-03 - 20:27 - Menjalankan stack lokal dan memperbaiki jawaban hybrid kosong

**Commit:** (belum)

**Deskripsi:**
Menjalankan Neo4j dan Qdrant lokal, mengisi graf dan vektor, lalu memperbaiki jawaban hybrid yang kosong karena model thinking menghabiskan seluruh `max_tokens`.

**Catatan:**
- Qdrant dijalankan manual tanpa reservasi GPU karena `nvidia-container-toolkit` tidak terpasang; compose tetap meminta `nvidia.com/gpu=all`.
- Ollama memakai instance host di `127.0.0.1:11434` yang sudah punya `qwen3:1.7b`, bukan service compose.
- `.env.example` diubah dari `localhost` ke `127.0.0.1` karena `localhost` resolve ke `::1` sedangkan Qdrant hanya listen IPv4.
- `.env` lokal dibuat dari contoh dengan password Neo4j minimal 8 karakter; file ini gitignored.
- `_chat` sekarang menggandakan `max_tokens` (400 menjadi 800) saat percobaan pertama menghasilkan konten kosong.

**Hasil:**
- `hybridrag load`: 433 Entry, 1.245 Fact, 147 Source, 50 Entity, 33 Category, 9 Author.
- `hybridrag embed`: 4.930 chunk, 768 dimensi, 4.930 point di koleksi `chunks`.
- `pytest`: 104 lulus.
- `/api/ask` hybrid untuk "Who rules Arrakis?" mengembalikan jawaban tidak kosong.
- `/api/entry/arrakis` mengembalikan 7 bagian, 5 FAQ, 36 relasi keluar, 50 masuk.

**Temuan:**
- qwen3:1.7b tetap memakai seluruh 400 token untuk thinking meski `/no_think` dan `response_format` aktif; budget 800 cukup.
- Graph global dengan `limit=20` menghasilkan 310 edge karena semua edge antar node diambil; perlu diperhatikan saat limit besar.

**File yang diubah:**
- `scripts/generate.py`, `tests/test_generate.py`, `.env.example`, `docs/PROGRESS.md`

## 2026-12-03 - 20:31 - Context window ollama dan diagnosa raw enrich

**Commit:** 8bc7fb8

**Deskripsi:**
Cache enrich tetap kosong meski think:false terkirim. Tersangka utama: context window default Ollama 4096 token - prompt ekstraksi ~3k token menyisakan terlalu sedikit ruang output untuk model thinking, dan template GGUF impor (hf.co/unsloth) bisa mengabaikan field think. compose.yaml kini menyetel OLLAMA_CONTEXT_LENGTH=8192 (perlu restart container), dan cache enrich kini menyimpan raw_preview konten model ketika halaman tidak menghasilkan relasi, sehingga kegagalan berikutnya self-diagnosing.

**Catatan:**
- Jalankan `podman compose up -d ollama` lalu `enrich --force`.
- Kalau raw_preview memperlihatkan blok <think> panjang atau output terpotong, model ekstraksi paling praktis adalah qwen2.5:1.5b/3b non-thinking.

**Hasil:**
- Unit test: 90 lulus, 3 integration skip (signature extract_relations berubah jadi (payload, raw)).

**File yang diubah:**
- `scripts/llm.py`, `tests/test_llm_schema.py`, `compose.yaml`

## 2026-12-03 - 20:46 - Diagnosa enrich v2 dan ENRICH_MODEL terpisah

**Commit:** 8c8dee8

**Deskripsi:**
raw_preview "" tidak bisa membedakan "server mengirim konten kosong" vs "thinking pindah ke field terpisah". Diagnosa cache kini menyimpan finish_reason, jumlah completion token, panjang field reasoning (reasoning_content/thinking), dan repr() konten mentah sebelum strip. Ditambah ENRICH_MODEL (default = LLM_MODEL) supaya model ekstraksi bisa dibedakan dari generator.

**Catatan:**
- Qwen3.5-2B thinking + JSON grammar diduga konflik menghasilkan konten kosong; jalur terjamin adalah qwen2.5 non-thinking lewat ENRICH_MODEL.

**Hasil:**
- Unit test: 90 lulus, 3 integration skip.

**File yang diubah:**
- `scripts/llm.py`, `scripts/config.py`, `tests/test_llm_schema.py`, `.env.example`, `README.md`

## 2026-12-03 - 21:08 - Budget output enrich 1024 -> 3000 token

**Commit:** 720539f

**Deskripsi:**
Diagnosa cache memperlihatkan 56/64 halaman gagal dengan finish_reason=length tepat di 1024 token: model menulis JSON pretty-print dengan evidence kalimat verbatim sehingga kehabisan budget di tengah array. max_tokens naik ke 3000 (muat di context 8192 dengan prompt ~3k token) dan prompt meminta JSON kompak tanpa indentasi.

**Catatan:**
- Prasyarat: OLLAMA_CONTEXT_LENGTH=8192 harus aktif di container (cek `podman compose exec ollama sh -c 'echo $OLLAMA_CONTEXT_LENGTH'`); dengan ctx 4096, max_tokens 3000 membuat prompt ikut terpotong.
- Qwen2.5-1.5B terbukti menghasilkan relasi berkualitas di 8 halaman yang sempat selesai.

**Hasil:**
- Unit test: 90 lulus, 3 integration skip.

**File yang diubah:**
- `scripts/llm.py`

## 2026-12-03 - 21:24 - Reskin UI Dune: Awakening dan sidebar

**Commit:** (belum)

**Deskripsi:**
Mengganti shell tab horizontal dengan sidebar kiri tetap berisi wordmark, lima bagian navigasi bernomor, dan status layanan, lalu menyelaraskan tema visual dengan nuansa Dune: Awakening: gelap, pasir, emas, tipografi kapital berjarak lebar, sudut tegas, dan garis tipis. Layout mobile memakai topbar dengan drawer. Latar diberi atmosfer gurun: haze hangat, butiran debu bergerak lambat, grain halus, siluet bukit pasir, dan panel semi-transparan dengan blur agar latar terlihat samar.

**Catatan:**
- Tidak menyalin aset atau halaman duneawakening.com; hanya palet, tipografi, dan ritme layout. Siluet bukit pasir digambar sendiri sebagai SVG.
- Animasi debu berhenti saat `prefers-reduced-motion: reduce`.
- Font Barlow Condensed dan Inter dimuat dari Google Fonts dengan fallback system.
- Tab aktif tetap membersihkan entri terpilih; URL state (`tab`, `q`, `entry`, `seed`) tidak berubah.
- `Graph.jsx` memakai palet node baru dan label hanya tampil saat hover bila node lebih dari 80, agar graf 150 entri tidak penuh teks.
- Tidak ada perubahan backend.

**Hasil:**
- `npm run build`: sukses, 39 modul, 272,75 kB JS (86,19 kB gzip).
- Screenshot 1440px untuk kelima bagian dan halaman artikel, serta 390px untuk mobile, sudah diperiksa.
- Tidak ada error React di console saat memuat setiap bagian.

**Temuan:**
- Aturan `.browse-filters input { width: 100% }` ikut mengenai checkbox sehingga Rerank/Jawab/Judge bertumpuk; diperbaiki dengan `width: auto` khusus checkbox.
- Select filter memakai `width: 100%` dan memaksa satu kontrol per baris; sekarang select punya lebar tetap di desktop dan penuh di mobile.
- `.facts` dibatasi `max-height: 15rem` sehingga baris fakta terakhir terpotong di infobox artikel; batas tinggi dihapus.
- Node tanpa garis tepi menyatu saat graf padat; ditambah stroke gelap agar batas node terbaca.

**File yang diubah:**
- `web/src/App.jsx`, `web/src/styles.css`, `web/src/Graph.jsx`, `web/src/Ask.jsx`, `web/index.html`, `README.md`, `docs/PROGRESS.md`

## 2026-12-03 - 21:25 - Cap 15 relasi pendek dan salvage JSON terpotong

**Commit:** $(git rev-parse --short HEAD~0)

**Deskripsi:**
Meski context 8192 aktif dan budget 3000 token, banyak halaman masih finish_reason=length: model 1.5B menulis belasan relasi dengan evidence panjang, kadang berulang. Prompt kini membatasi 15 relasi dengan evidence satu kalimat <=200 karakter (worst case ~2k token), dan bila respons tetap terpotong, extract_relations men-salvage objek relasi yang sudah lengkap sebelum titik potong.

**Catatan:**
- Evidence <=200 karakter tetap verbatim (substring teks); dampak kualitas diukur E6.
- Bila masih ada halaman length setelah ini, model 1.5b berulang - solusinya ENRICH_MODEL=qwen2.5:3b, bukan kode.

**Hasil:**
- Unit test: 92 lulus, 3 integration skip (2 test baru).

**File yang diubah:**
- `scripts/llm.py`, `tests/test_llm_schema.py`

## 2026-12-03 - 22:30 - E6 dan E7: skor ekstraksi dan command RAGAS

**Commit:** c391770 (E7), 717d0ae (E6)

**Deskripsi:**
Menutup dua eksperimen yang masih belum punya command. E7: `hybridrag ragas` membaca jsonl evaluasi (kini menyimpan `context_texts` teks konteks per query), memakai `RAGAS_JUDGE_MODEL` via langchain-openai dan `RAGAS_EMBED_MODEL` (nomic-embed-text via langchain-ollama - menghindari torch/sentence-transformers) untuk menghitung faithfulness, answer relevancy, context precision, dan context recall ke `results/ragas_summary.json`. E6: `gold extract-sheets` (default semua 433 entri, `--limit` untuk subset), `gold check-extraction` (enum 19 relasi, duplikat, slug), dan `gold score-extraction` yang menghitung P/R/F1 entitas dan relasi per halaman, per tipe relasi, dan per model ke `results/extraction.summary.json`.

**Catatan:**
- jsonl lama tanpa `context_texts` ditolak dengan pesan jelas; regenerate `evaluate --generate` dulu sebelum `ragas`.
- Sheet E6 kosong 433 baris di-commit; panduan di `gold/extraction/EXTRACTION_GUIDE.md`.
- Ragas 0.4.4; import metrik lama masih berfungsi (deprecation warning mengarah ke v1.0).

**Hasil:**
- Unit test: 96 lulus, 3 integration skip (5 test baru).
- Smoke: `ragas --limit 1` menolak jsonl lama dengan pesan benar; `gold extract-sheets` menghasilkan 433 baris; `check-extraction` ok pada sheet kosong.

**File yang diubah:**
- `scripts/ragas_eval.py` (baru), `scripts/generate.py`, `scripts/evaluate.py`, `scripts/gold.py`, `scripts/cli.py`, `scripts/config.py`
- `tests/test_evaluate.py`, `tests/test_generate.py`, `tests/test_gold.py`
- `gold/extraction/` (guide + gold.csv), `.env.example`, `README.md`, `pyproject.toml`, `uv.lock`

## 2026-12-04 - 00:16 - Kembalikan navigasi ke navbar atas

**Commit:** (belum)

**Deskripsi:**
Membatalkan sidebar dan mengembalikan navigasi ke navbar atas yang menempel saat halaman digulir. Navbar memuat wordmark, lima bagian, status layanan, dan jumlah chunk, sementara tema Dune, atmosfer gurun, dan panel transparan tetap dipertahankan.

**Catatan:**
- Drawer mobile, tombol hamburger, scrim, dan state `navOpen` dihapus karena tidak dipakai lagi.
- Di layar sempit, nav menjadi baris kedua dengan lima kolom selebar sama; status layanan disembunyikan, jumlah chunk disembunyikan di bawah 560px.
- Tema, efek debu, siluet bukit pasir, dan `prefers-reduced-motion` tidak berubah.

**Hasil:**
- `npm run build`: sukses, 272,19 kB JS (86,09 kB gzip).
- Screenshot 1440px, 1024px, dan 390px sudah diperiksa; navbar tidak tumpang tindih dan tab aktif tetap bergaris emas.

**Temuan:**
- Status layanan lengkap tidak muat bersama lima tab di bawah 1080px, jadi hanya jumlah chunk yang ditampilkan pada lebar tersebut.

**File yang diubah:**
- `web/src/App.jsx`, `web/src/styles.css`, `README.md`, `docs/PROGRESS.md`

## 2026-12-04 - 00:32 - Logo DUNE dan prompt box ala LLM

**Commit:** (belum)

**Deskripsi:**
Mengganti logo kotak "DL" menjadi "DUNE" dan menaikkan wordmark menjadi "DUNE LORE GRAPH RAG". Tab Cari dan Tanya kini memakai satu kotak pertanyaan lebar dengan tombol kirim, pengaturan ringkas, dan chip contoh pertanyaan; hasil atau jawaban muncul di bawah kotak.

**Catatan:**
- Kotak prompt dipakai bersama lewat komponen baru `PromptBox.jsx`; Enter mengirim, Shift+Enter membuat baris baru.
- Pengaturan yang tadinya berupa slider di sidebar berubah menjadi select ringkas. Nilai default tidak berubah: `top_k` 5 untuk Cari, 10 untuk Tanya, depth 2.
- Contoh pertanyaan Tanya memakai empat pertanyaan pertama dari gold set bila tersedia; jika gagal dimuat, dipakai daftar statis.
- Slider dan layout dua kolom lama dihapus karena tidak dipakai lagi.
- Judul halaman juga diganti menjadi "DUNE LORE GRAPH RAG".

**Hasil:**
- `npm run build`: sukses, 273,07 kB JS (86,49 kB gzip) dan 24,02 kB CSS.
- Screenshot 1440px dan 390px untuk Cari dan Tanya sudah diperiksa; kotak prompt penuh, chip contoh membungkus rapi, dan tombol mengikuti lebar di mobile.

**Temuan:**
- Pertanyaan gold bisa sangat panjang, jadi chip dibatasi 31rem dengan ellipsis dan `title` untuk teks lengkap.

**File yang diubah:**
- `web/src/PromptBox.jsx` (baru), `web/src/App.jsx`, `web/src/Ask.jsx`, `web/src/styles.css`, `web/index.html`, `README.md`, `docs/PROGRESS.md`

## 2026-12-04 - 01:20 - Pisahkan env model ekstraksi dan generator

**Commit:** 73dfe6b

**Deskripsi:**
`LLM_MODEL` sebelumnya dipakai dua peran (ekstraksi enrich dan generator jawaban), sehingga mengganti satu diam-diam mengubah yang lain. Kini `GENERATE_MODEL` mengatur generator (`generate`, `evaluate --generate`) dengan fallback ke `LLM_MODEL`; `ENRICH_MODEL` tetap untuk ekstraksi. Guard judge kini membandingkan dengan generator efektif, dan summary evaluasi mencatat model generator untuk provenance antar run.

**Catatan:**
- `gold draft --polish` tetap memakai LLM_MODEL (perapian draf, bukan bagian eksperimen).
- Tanpa GENERATE_MODEL/ENRICH_MODEL di .env, perilaku identik dengan sebelumnya.

**Hasil:**
- Unit test: 96 lulus, 3 integration skip.

**File yang diubah:**
- `scripts/config.py`, `scripts/generate.py`, `scripts/evaluate.py`, `tests/test_evaluate.py`, `.env.example`, `README.md`

## 2026-12-04 - 01:32 - Notebook Colab untuk enrich dengan model besar

**Commit:** 1ed9efe

**Deskripsi:**
`notebooks/enrich_colab.ipynb` menjalankan `hybridrag enrich` di Google Colab L4 dengan Qwen non-thinking berukuran besar (default qwen2.5:14b-instruct, context 16384) supaya ekstraksi 433 halaman selesai 1-2 jam alih-alih 6+ jam lokal. Alurnya murni CLI repo: clone + uv sync, ollama serve background, sanity 3 halaman, full run background dengan monitor log, lalu zip data/llm untuk diunduh.

**Catatan:**
- Cache data/llm dikunci per entry_id tanpa info model, jadi notebook melarang mengupload cache lokal 1.5b - halaman lama akan di-skip; cache lama diarsipkan lokal sebagai data/llm_1p5b (baseline per-model untuk E6).
- Nama env mengikuti split terbaru: ENRICH_MODEL terpisah dari GENERATE_MODEL/LLM_MODEL.

**Hasil:**
- Notebook valid nbformat 4, 22 cell; tidak mengubah kode pipeline.

**File yang diubah:**
- `notebooks/enrich_colab.ipynb` (baru)

## 2026-12-04 - 02:11 - Dedupe triple dari loop greedy decoding

**Commit:** 9e6970d

**Deskripsi:**
Ekstraktor 7B (bartowski Qwen2.5-7B Q4_K_M di Colab) berulang di temperature 0: satu halaman memasangkan (Ajax, HAS_MENTOR, Hecate) sepuluh kali di antara 14 relasi; 3 dari 6 halaman awal punya triple duplikat. Graph tidak terpengaruh karena `load` memakai MERGE dengan edge_id deterministik, tetapi cache dan hitungan E6 tergembungkan. `validate_relations` kini hanya menerima kemunculan pertama dari setiap triple (subject, relation, object) per halaman; sisanya ditolak dengan reason `duplicate triple`, dan `enrich` melaporkan `duplicate_triples` per run.

**Catatan:**
- Tidak ada perubahan sampling; hasil tetap deterministik.
- Kualitas semantik pilihan relasi (mis. HAS_MENTOR dipakai longgar) adalah wilayah E6, bukan bug.

**Hasil:**
- Unit test: 97 lulus, 3 integration skip (1 test baru).

**File yang diubah:**
- `scripts/llm.py`, `tests/test_llm_schema.py`

## 2026-12-04 - 09:56 - Ablasi weighted RRF untuk E8

**Commit:** c6706ec

**Deskripsi:**
`rrf` menerima bobot opsional per ranking, dan hybrid menskalakan kontribusi ranking graph dengan `HYBRID_GRAPH_WEIGHT` (default 1.0 = RRF polos, hasil tidak berubah). Satu parameter menutup varian semantic-first (bobot rendah) dan graph-first (bobot tinggi) sebagai titik ekstrem, sehingga ablasi fusion dijalankan lewat env + `--output` alih-alih menambah METHODS. Metrik retrieval-level (Recall@K/MRR) tidak butuh LLM, jadi ablasi ini nyaris gratis.

**Catatan:**
- `METHODS` tetap 4; tabel utama E1 tidak berubah, weighted variant masuk tabel E8.
- Test bobot memakai ranking disjoint (item di dua list ikut terbobot - desain awal test salah math).

**Hasil:**
- Unit test: 98 lulus; test alias `test_committed_aliases_point_to_real_entries` gagal karena data/parsed kosong di sandbox (korpus dipindah pengguna) - bukan regresi kode, kembali lulus begitu korpus ada.

**File yang diubah:**
- `scripts/retrieval.py`, `scripts/config.py`, `tests/test_retrieval.py`

## 2026-12-04 - 10:33 - Cache koleksi Qdrant per signature embed

**Commit:** 9194d9b

**Deskripsi:**
`embed` kini menghitung signature sha8 dari (model embed, chunk target/overlap, limit subset, hash konten korpus) dan membangun koleksi `<QDRANT_COLLECTION>-<signature>`. Koleksi existing yang tidak kosong adalah cache hit: model tidak dimuat, upsert dilewati; `data/embed_state.json` mencatat koleksi aktif dan semua pembaca Qdrant (search, chunks_for_entries, stats) mengikutinya. `embed-list` dan `embed-use` (baru) menampilkan dan menukar state dalam hitungan detik. `bench growth` memakai `embed(limit=n)` tanpa recreate sehingga tiap subset menyimpan koleksinya sendiri.

**Catatan:**
- `QDRANT_COLLECTION` berubah makna menjadi prefix; didokumentasikan di README dan .env.example.
- Graph tidak di-cache: Neo4j Community satu database; load graph hanya detik.
- Koleksi lama versi sebelum cache (tanpa suffix signature) tidak otomatis terpakai - jalankan `embed` sekali untuk membangun koleksi bersignature dan mengaktifkannya.

**Hasil:**
- Unit test: 105 lulus, 3 integration skip (6 test baru: signature stabil/sensitif, cache hit tanpa load model, rebuild saat koleksi hilang, embed-use, embed-list).

**File yang diubah:**
- `scripts/vector.py`, `scripts/stats.py`, `scripts/bench.py`, `scripts/cli.py`, `tests/test_vector.py`, `.env.example`, `README.md`

## 2026-12-05 - 04:15 - Metrik ter-cap: mrr@K dan hit@K di 3/5/10

**Commit:** 32c25d8

**Deskripsi:**
`retrieval_scores` kini menghasilkan `mrr@K` (1/rank bila gold pertama ada di top-k, selain itu 0) dan `hit@K` (1.0 bila minimal satu gold entry masuk top-k) untuk K=3/5/10, melengkapi recall@K dan precision@K yang sudah ada. `summarize`/`by_hops` merata-ratakan keempat keluarga metrik, dan `compare` menampilkan kolom baru. MRR uncapped dipertahankan demi kompatibilitas summary lama (dengan top_k=10, mrr == mrr@10).

**Catatan:**
- Summary lama tanpa kunci baru tampil kosong di compare; regenerate evaluasi retrieval-only (tanpa LLM, cepat) untuk tabel E1 lengkap.
- Run --generate --judge tidak wajib diulang karena metrik ini hanya menyentuh retrieval.

**Hasil:**
- Unit test: 106 lulus, 3 integration skip (2 test baru).

**File yang diubah:**
- `scripts/evaluate.py`, `tests/test_evaluate.py`, `docs/PROJECT_OVERVIEW.md`

## 2026-12-05/06 - Audit rubrik: 4 blocker + 3 akurasi diperbaiki

**Commit:** 321afa0, af5c046, 5f173ba, b53b192, 4ebeadd

**Deskripsi:**
Audit kode terhadap rubrik dosen menemukan 4 blocker yang semuanya terverifikasi dan diperbaiki. (1) Graph retriever: path traversal menembus hub Fact/Category (recall@3 hop-1 hanya 0.092; q0008 "Arrakis" mengembalikan alia-atreides) dan seed tidak pernah masuk ranking - kini Cypher membawa `all(n IN nodes(p) WHERE n:Entry)` via konstanta ENTRY_ONLY_PATH_FILTER di kedua query (graph_entries + graph_triples), seed dipin distance-0 di _rank_graph_results, dan load_entries tidak dijalankan saat index diberikan (E3/E4 bersih). (2) ragas: samples dibungkus EvaluationDataset (list membuat evaluate() crash) dan gate judge dibandingkan ke GENERATE_MODEL. (3) bench growth kini mengukur latency retrieval-only per subset (5 gold query, graph+hybrid, p50/p95 + error count) dan memisahkan qdrant_active_bytes (direktori koleksi aktif) dari volumes total yang kumulatif akibat cache signature. (4) score_extraction menghitung halaman entity-only (union gold_entities | gold_triples). P1: gold_contained jadi substring ternormalisasi (urutan kata dihitung; limitation kontradiksi didokumentasikan), triple graph masuk context_texts agar RAGAS melihat konteks yang benar, dan bench stages menambah retrieval_total_s terpisah dari llm_s.

**Catatan:**
- Semua angka E1/E3/E4 lama invalid akibat fix graph retriever - regenerate wajib sebelum laporan.
- Verify live yang tersisa di mesin anggota: q0008 graph top-1 = arrakis, recall hop-1 naik, ragas --limit 2 jalan, bench growth punya field latency, isi gold/extraction/gold.csv lalu score-extraction.

**Hasil:**
- Unit test: 112 lulus, 3 integration skip (test baru: filter Entry di kedua Cypher, ranking seed-first, lazy corpus load, EvaluationDataset, gate GENERATE_MODEL, entity-only P/R, substring order-sensitivity, triples di contexts, retrieval_total_s).

**File yang diubah:**
- `scripts/retrieval.py`, `scripts/ragas_eval.py`, `scripts/bench.py`, `scripts/stats.py`, `scripts/gold.py`, `scripts/evaluate.py`, `scripts/generate.py`
- `tests/test_retrieval.py`, `tests/test_evaluate.py`, `tests/test_gold.py`, `tests/test_generate.py`, `tests/test_bench.py`

## 2026-12-06 - Audit kritik-2: cache model, latensi yang jujur, higiene evaluasi

**Commit:** 608a7fe, 741f3be

**Deskripsi:**
Audit kritik kedua (13 klaim) terverifikasi benar kecuali nuansa kecil di gold_contained. Perbaikan Tahap A+B: (1) TextEmbedding/reranker jadi lazy singleton modul-level - load model 0,5-0,7 dtk tidak lagi mendominasi latensi per query, sehingga perbandingan E1/E4/E5 antar metode adil; reset_models() untuk test. (2) Integration test menghitung koleksi aktif, bukan prefix. (3) bench growth memfilter gold query yang seed-nya ada di subset (_queries_with_seeds) - tanpa itu p50 25% bisa ~0 karena graph tak menyentuh Neo4j. (4) bench traverse reuse satu driver; graph_entries menerima param driver opsional. (5) compare_results melewati summary non-retrieval (extraction.summary.json sebelumnya muncul baris palsu). (6) ragas default output per input (ragas_<stem>_summary.json) + ChatOpenAI mengirim think:false (judge = model thinking). (7) enrich menandai cache model lain sebagai stale dan re-extract otomatis. (8) PATH_NODE_FILTER melonggarkan ke Entry OR Entity agar edge LLM ke unresolved entity tetap reachable di graph_triples. (9) Test baru: capture Cypher graph_triples, _growth_latency p50/errors/note, substring order-sensitivity, generate triples di contexts.

**Catatan:**
- Singleton model berumur proses: ganti EMBED_MODEL perlu restart; reset_models() tersedia untuk test.
- Keputusan tertunda: depth-3 traversal diukur dulu di mesin anggota sebelum diputuskan pembatasan edge; seed-pinning MRR ditulis sebagai limitation retriever graph.

**Hasil:**
- Unit test: 115 lulus, 3 integration skip.

**File yang diubah:**
- `scripts/vector.py`, `scripts/bench.py`, `scripts/retrieval.py`, `scripts/evaluate.py`, `scripts/ragas_eval.py`, `scripts/llm.py`, `scripts/cli.py`
- `tests/test_vector.py`, `tests/test_bench.py`, `tests/test_retrieval.py`, `tests/test_evaluate.py`, `tests/test_integration.py`

## 2026-12-06 - Audit kritik-3: P0-P4 diperbaiki dan diverifikasi hidup

**Commit:** 6bd9f51, 963c45a, 9920125, 24a4c45, 845afe0, 9e081a4

**Deskripsi:**
Semua klaim kritik-3 diverifikasi benar dengan pengukuran live (services lokal). P0: variabel `cached` (counter) tertimpa dict bacaan cache → TypeError di jalur cache-hit saat model cocok; diperbaiki dengan `cached_page` + 2 test enrich loop (hit = tanpa panggilan LLM; cache model lain = re-extract + rewrite). P1: filter path dipisah — `graph_entries` interior Entry-only, `graph_triples` Entity hanya endpoint akhir (interior Entry) via `ENTITY_ENDPOINT_PATH_FILTER`; terbukti perlu setelah reload: `entity:human` kini 71 edge, `not mentioned` 39. P2: query set latency E5 dipilih sekali di subset terkecil (fallback scan penuh, note bila kosong) sehingga komposisi query tetap antar subset. P3: driver Neo4j singleton proses (`_get_driver`/`reset_driver`) dipakai `graph_entries`/`graph_triples`; latensi E4/E5 bebas Bolt handshake. P4: `_scores` RAGAS gagal keras bila metrik < 4 hilang; fallback konstruktor ChatOpenAI tanpa `extra_body`.

**Catatan:**
- Terbukti live: enrich `--limit 2` → cached=2, processed=0 tanpa TypeError (jalur yang tadinya crash).
- Depth-3 traverse terukur ulang penuh: p50 1002,5 ms (cold 1088,8) — ~15x depth-2; dilaporkan apa adanya sebagai biaya eksplorasi near-full component.
- `docs/PROJECT_OVERVIEW.md` §D dapat subsection "Justifikasi Skema" (481 key/343 single-use; 180/433 tanpa kartu; 184/253 di luar label bersih; edge-membawa-semantik; preseden DBpedia/Wikidata/GraphRAG; trade-off + konsekuensi filter) dan tabel status eksperimen diperbarui.
- E1 regenerasi penuh di graph final (mode=both, 1937 semantic edges): hybrid mrr@10 0,854 / hit@3 0,936 / recall@10 0,700; graph 0,826/0,894/0,605; bm25 0,855/0,904/0,508; vector 0,732/0,777/0,528.

**Hasil:**
- Unit test 122 lulus (3 integration ikut live); results/ E1×4 + bench_traverse + bench_stages + bench_growth ter-commit.

**File yang diubah:**
- `scripts/llm.py`, `scripts/retrieval.py`, `scripts/bench.py`, `scripts/ragas_eval.py`
- `tests/test_llm_schema.py`, `tests/test_retrieval.py`, `tests/test_bench.py`, `tests/test_evaluate.py`
- `docs/PROJECT_OVERVIEW.md`, `docs/PROGRESS.md`, `results/*`, `.env.example`

## 2026-12-06 - E2, E7, E9 dijalankan penuh; judge RAGAS diperbaiki

**Commit:** 474384e, 5ae4b41, 453492b, bbe3c38

**Deskripsi:**
(1) E2/E9: `evaluate --method hybrid --generate --judge` penuh 94 query — retrieval hit@3 = 1.0 untuk hop 2-3 tapi judge accuracy 0.39/0.067/0.043 per hop (EM 0.170, F1 0.226, judge 0.202 overall): bottleneck ada di generator 1.5B, bukan retrieval. (2) Diagnosa RAGAS gagal total (NaN semua): RAGAS_JUDGE_MODEL=Qwen3.5-2B ternyata model rusak (gibberish repetitif bahkan via API natif, 81 dtk/call); judge 4B thinking sehat tapi OpenAI-route Ollama MENGABAIKAN think:false sehingga reasoning memakan token (300+ dtk/panggilan, LLMDidNotFinishException). Solusi: judge non-thinking Qwen2.5-3B-Instruct + RunConfig(timeout=600, max_retries=2, max_workers=2). Smoke lalu full RAGAS 94 sampel (1j45m): faithfulness 0.356, answer_relevancy 0.149, context_precision 0.221, context_recall 0.707 — context_recall validasi silang recall@10 (0.697), context_precision cermin precision@10 (0.225). (3) E9: `evaluate --mode closed-book` baru (skip retrieval, implies answers, output terpisah) — EM 0.0, F1 0.022, judge 0.0/94: tidak ada kontaminasi pengetahuan; seluruh akurasi jawaban berasal dari retrieval.

**Catatan:**
- Judge 3B kadang OUTPUT_PARSING_FAILURE (di-retry ragas) dan answer_relevancy hanya memperoleh 1 dari 3 generasi variasi — tulis sebagai keterbatasan judge kecil di laporan.
- .env.example RAGAS_JUDGE_MODEL diubah ke Qwen2.5-3B-Instruct dengan komentar alasan; syarat gate "judge ≠ generator" tetap terpenuhi (3B ≠ 1.5B).

**Hasil:**
- 123 unit test lulus; results/ baru: hybrid.jsonl (generate+judge), ragas_hybrid_summary.json, hybrid_closed_book.jsonl+summary.

**File yang diubah:**
- `scripts/ragas_eval.py`, `scripts/evaluate.py`, `scripts/cli.py`, `.env.example`
- `tests/test_evaluate.py`
- `docs/PROJECT_OVERVIEW.md` (tabel status E), `docs/PROGRESS.md`, `results/*`

## 2026-12-06 - Arsip results per eksperimen + experiment_summary.md

**Commit:** lihat `git log -- results/E*` (organisasi) setelah bbe3c38

**Deskripsi:**
results/ diorganisir manual (tanpa ubah kode): folder E1_retrieval, E2_hops, E3_traverse, E4_stages, E5_growth, E7_ragas, E9_closed_book berisi salinan beri nama parameter (hybrid.retrieval_only, hybrid.generate.judge, hybrid.closed_book). Salinan root dipertahankan agar CLI (compare, ragas, dsb.) tetap jalan. Varian hybrid retrieval-only dipulihkan dari commit 9e081a4 karena root hybrid.* telah ditimpa run generate+judge. experiment_summary.md menyimpan perintah, angka utama, dan catatan metodologis untuk laporan. Koreksi penting: E9 closed-book = 8/94 judge-correct (5 hop-1, 3 hop-2, 0 hop-3), bukan nol sempurna.

**Catatan:**
- Run CLI baru tetap menulis ke root dengan nama default; pindah manual ke folder E setelahnya.
- compare_results hanya membaca glob root non-rekursif - tabel perbandingan hidup di experiment_summary.md.

**Hasil:**
- 16 file arsip di 7 folder E + experiment_summary.md; semua angka ditarik langsung dari summary committed.

**File yang diubah:**
- `results/E*/*`, `results/experiment_summary.md`, `docs/PROGRESS.md`

## 2026-12-08 - 22:57 - Signifikansi statistik E1: bootstrap CI dan Wilcoxon
## 2026-12-04 - 02:35 - Restyle branch dengan logo minimalis dan relasi lengkap

**Commit:** (belum)

**Deskripsi:**
Menutup janji metodologi "bootstrap CI 95% dan uji berpasangan (Wilcoxon) antar metode" yang sebelumnya belum ada di kode. `scripts/significance.py` membaca `results/<method>.jsonl` yang sudah ada, memasangkan query berdasarkan `qid`, lalu menghitung mean dengan CI bootstrap persentil 10.000 resample, selisih berpasangan antar metode (CI bootstrap untuk selisih), Wilcoxon signed-rank dua sisi, rank-biserial effect size, dan koreksi Holm dalam tiap kelompok (scope × metrik). Perintah baru: `hybridrag significance`.

**Catatan:**
- Tidak ada retrieval atau LLM yang dijalankan; seluruh angka berasal dari artefak 94 query yang sudah ada, jadi aman dijalankan tanpa Neo4j, Qdrant, dan korpus.
- Resample memakai seed 42 dan indeks yang sama untuk kedua metode, sehingga CI selisih benar-benar berpasangan.
- Holm dihitung per metrik dan per scope (6 perbandingan), bukan global, agar tidak terlalu konservatif.
- Nilai nol dibuang pada Wilcoxon (zero_method wilcox), konsisten dengan uji peringkat standar; jumlah sampel nonzero dilaporkan per pasangan.

**Hasil:**
- 144 pasangan diuji (4 metode × 6 metrik × 4 scope); 69 signifikan setelah Holm.
- Recall@10: hybrid 0,700 [0,637; 0,762] mengalahkan graph 0,605 (selisih +0,095, p = 0,0005) dan vector 0,528 (+0,172, p = 2,2e-06).
- MRR@10: hybrid 0,854 dan graph 0,826 tidak berbeda signifikan (p = 0,50); BM25 0,855 juga setara hybrid (p = 0,92). Keunggulan hybrid atas graph hanya pada recall, bukan pada peringkat.
- Per hop: pada hop 1 hybrid > graph di MRR (+0,107, p = 0,018); pada hop 2 dan 3 vector kalah dari hybrid (selisih MRR 0,265 dan 0,345, p = 0,025 dan 0,012).
- Unit test: 5 test baru lulus.

**File yang diubah:**
- `scripts/significance.py` (baru), `scripts/cli.py`
- `tests/test_significance.py` (baru)
- `results/significance.json`, `results/significance.md` (baru)
- `docs/PROGRESS.md`

## 2026-12-08 - 23:15 - Test alias skip saat korpus tidak tersedia

**Commit:** (belum)

**Deskripsi:**
`test_committed_aliases_point_to_real_entries` sebelumnya memanggil `load_entries()` langsung, sehingga suite gagal di checkout bersih atau saat symlink `data/` tidak menunjuk ke korpus (`no parsed entries; run hybridrag parse first`). Fixture baru `corpus_entries` di `tests/conftest.py` memeriksa `data/parsed/entries.jsonl` lebih dulu dan memanggil `pytest.skip` dengan alasan yang jelas bila tidak ada. Test tetap memeriksa hal yang sama ketika korpus tersedia.

**Catatan:**
- Fixture dipusatkan di `conftest.py` supaya test lain yang butuh korpus bisa memakainya tanpa menduplikasi cek path.
- Skip, bukan gagal, karena `data/` memang gitignored dan korpus tidak ikut repo.
- Logika assertion tidak berubah: setiap nilai di `gold/aliases.json` harus menunjuk entry_id yang ada.

**Hasil:**
- `uv run pytest`: 145 lulus, 6 skip (5 integrasi Neo4j/Qdrant + 1 korpus), 0 gagal.
- Alasan skip tercetak saat `-rs`: `no parsed corpus at .../data/parsed/entries.jsonl; run hybridrag parse first`.

**File yang diubah:**
- `tests/conftest.py` (baru), `tests/test_relations.py`
- `docs/PROGRESS.md`

## 2026-12-09 - 18:03 - E5 diulang: subset 10/25/50/100, storage terpakai, 31 sampel

**Commit:** (belum)

**Deskripsi:**
`bench growth` dijalankan ulang dengan empat subset, sampel latensi yang cukup, dan cara ukur storage yang benar. Perubahan kode: `stats._disk_size` memakai blok disk (`st_blocks`) bukan ukuran semu, `stats._neo4j_logical_bytes` menjumlahkan payload logis node dan relasi, `bench._growth_latency` melakukan warm-up sekali per metode, dan `bench.growth` memakai 40 gold query (31 valid di subset terkecil) dengan opsi `--latency-queries`.

**Catatan:**
- Angka storage lama menyesatkan: 544,9 MB "Neo4j" ternyata 514 MB log transaksi dan hanya 4,8 MB data; 482 MB "Qdrant" adalah ukuran semu sparse, pemakaian disk 41 MB dengan segmen 19 MB.
- File store Neo4j tidak menyusut saat node dihapus, jadi subset kecil mewarisi high-water run sebelumnya. Karena itu ukuran yang dipakai adalah payload logis (label, key, value, tipe relasi); ukuran file database dilaporkan sebagai referensi saja.
- Qdrant memakai ukuran segmen koleksi aktif. WAL dan total seluruh koleksi cached dicatat terpisah karena total itu konstan setelah keempat koleksi ada.
- Entity turun 855 ke 613 sementara Entry naik 43 ke 433. Penjelasan paling masuk akal: makin banyak judul tersedia, makin banyak nilai kartu ter-resolve menjadi edge antarentri, sehingga node Entity bebas berkurang. Ini belum diverifikasi dengan hitungan nilai yang gagal resolve.
- Lonjakan latensi dari subset 50% ke 100% bersifat superlinear (graf 7,7 ke 42,0 ms p50). Kandidat penyebabnya kepadatan relasi dan supernode, belum didiagnosis.
- Rerun hanya butuh 20 detik karena koleksi Qdrant per signature sudah ter-cache; run pertama yang membangun semuanya memakan lebih dari 25 menit.

**Hasil:**
| Subset | Entri | Chunk | Neo4j logis | Qdrant segmen | Graf p50/p95 | Hybrid p50/p95 |
|---|---|---|---|---|---|---|
| 10% | 43 | 501 | 515 KB | 2,15 MB | 3,8/7,1 ms | 33,4/38,7 ms |
| 25% | 108 | 1.285 | 620 KB | 5,02 MB | 5,1/9,0 ms | 35,4/47,4 ms |
| 50% | 216 | 2.497 | 844 KB | 9,47 MB | 7,7/19,3 ms | 39,5/47,5 ms |
| 100% | 433 | 4.930 | 1.438 KB | 18,43 MB | 42,0/65,4 ms | 93,2/144,8 ms |

- n = 31 per subset per metode, 0 error.
- Node total 1.122 ke 2.480, edge 2.273 ke 17.860.
- Storage Qdrant naik hampir linear dengan jumlah chunk; payload Neo4j naik 2,8 kali untuk korpus 10 kali lebih besar.
- Unit test: 125 lulus.

**File yang diubah:**
- `scripts/stats.py`, `scripts/bench.py`, `scripts/cli.py`
- `tests/test_stats.py` (baru)
- `results/bench_growth.json`
- `docs/PROGRESS.md`
## 10-12-2026 - 14:31 - Anotasi gold ekstraksi E6 (62 halaman) dan skor baseline LLM

**Commit:** (lihat commit extraction gold di repo log)

**Deskripsi:**
- Mengisi `gold/extraction/gold.csv` untuk 62 halaman stratified (karakter 20, Bene Gesserit 5, Fremen 6, event 8, planet 7, organisasi 5, teknologi/konsep 8, Great Houses 4, FAQ 4). Anotasi blind terhadap `data/llm/*.json`, hanya dari `data/parsed/entries.jsonl` (`body_text`), label terbatas pada 19 relasi skema LLM, evidence verbatim per baris.
- Eksekusi paralel via 4 anotator dengan rubrik identik; duplikat halaman `bene-gesserit` (muncul di dua batch) di-dedup, versi batch 1 yang dipertahankan.
- Memvalidasi `gold check-extraction` (ok: true, 502 baris, 62 entri) lalu menjalankan `gold score-extraction`.

**Catatan:**
- 502 baris gold: 326 relasi + 176 entitas.
- Halaman FAQ dan teknologi memang tipis — 19 label skema tidak mencakup fakta "X dibuat/dipakai oleh Y", hal itu dicatat sebagai baris entity.
- Scoring memakai exact-match triple ternormalisasi (lowercase, tanpa tanda baca); variasi nama ("Duke Leto" vs "Leto Atreides I") dihitung miss — sesuai desain E6 (variabel terkontrol).

**Hasil (Qwen2.5-7B-Instruct Q4_K_M, 62 entri):**
| Metric | Precision | Recall | F1 | TP | Pred | Gold |
|---|---|---|---|---|---|---|
| Relasi | 0.0804 | 0.0706 | 0.0752 | 23 | 286 | 326 |
| Entitas | 0.4771 | 0.2704 | 0.3452 | 146 | 306 | 540 |

- Relasi terbaik LLM: RULED (F1 0.41), OCCURRED_AT (0.27), HAS_ENEMY (0.20), PART_OF_SYSTEM (0.20).
- LLM over-prediksi HAS_MENTOR (261 pred), HAS_SPECIES (182), PARTICIPATED_IN kurang (12 pred vs 183 gold), SIBLING_OF dan CHILD_OF 0 TP.
- Contoh kegagalan: cache `baron-vladimir-harkonnen.json` berisi objek "not mentioned".

**Temuan:**
- Baseline E6 rendah (F1 relasi 0.075) terutama karena kualitas cache LLM 7B Q4, bukan bug scorer (dicek manual per halaman).
- Kandidat perbaikan E6 lanjutan: prompt schema-guided/few-shot, model lebih besar, atau pemetaan alias nama pada scoring.

**File yang diubah:**
- `gold/extraction/gold.csv`
- `results/extraction.summary.json`, `results/extraction.jsonl` (baru)
- `docs/PROGRESS.md`

## 2026-12-11 - Sinkronisasi arsip results/E* dengan root

**Commit:** lihat "results: refresh per-experiment archive" (setelah 47d382b)

**Deskripsi:**
Folder E1-E9 disinkronkan dengan hasil terbaru di root: E3/E4/E5 diganti (run 10-query, 94 qrels + warm-up, growth LLM-relations), E7 kini 4 metode (metric_n tercatat), E6_extraction (62 halaman, relations P=0.080 R=0.071, entities P=0.477 R=0.270), E8_ablation (hybrid rerank-on), significance (bootstrap CI + Wilcoxon) masuk E1_retrieval, dan 4 file {m}.generate.* masuk E2_hops. E1/E2/E9 terverifikasi identik dengan root (md5) dan dibiarkan.

**Catatan:**
- metric_n faithfulness rendah di semua metode (49-56/94) - parsing JSON judge 3B marginal; di bawah ambang eskalasi 50% untuk graph (49). Sampaikan sebagai keterbatasan atau eskalasi judge 7B.
- experiment_summary.md belum memuat angka-angka baru ini - refresh terpisah.

**File yang diubah:**
- `results/E3_traverse`, `E4_stages`, `E5_growth`, `E7_ragas`, `E6_extraction/`, `E8_ablation/`, `E1_retrieval/significance.*`, `E2_hops/{m}.generate.*`, `docs/PROGRESS.md`

## 2026-12-11 - Refresh experiment_summary.md dengan set pengukuran final

**Commit:** docs(results): refresh experiment_summary (setelah 4ad4537)

**Deskripsi:**
Semua section E1-E9 di experiment_summary.md kini memuat angka terbaru: E3 10-query (44/56/873 ms p50, spread per query 45.6-65.6 ms di depth-2), E4 94 qrels + warm-up (outlier llm_s 92 s turun ke 7-13 s), E5 4 subset (caveat: edge LLM konstan 1936 antar subset karena cache dimuat penuh), E7 4 metode dengan metric_n (faithfulness 49-56/94 = metrik paling rapuh), E6 62 halaman + dekomposisi 303 miss (84% = validator evidence memangkas recall) + verdict metodologi, E8 rerank (+0.015 mrr@10 dengan biaya 145x latensi), E1 + significance (CI recall@10 hybrid vs bm25 tidak tumpang tindih; mrr hybrid vs bm25/graph tidak signifikan). Blok reproduksi diperbarui ke default CLI kini.

**Catatan:**
- Keputusan E7 faithfulness (laporkan dengan caveat vs eskalasi judge 7B) menunggu konfirmasi dosen/mahasiswa.

**File yang diubah:**
- `results/experiment_summary.md`, `docs/PROGRESS.md`
Mengambil alih restyle Satria di `feat/UI-restyle` ke branch baru `feat/UI-restyle-logo`, mengganti brand dengan lockup minimalis DUNE / GRAPH RAG, memperluas filter relasi ke seluruh tipe Entry→Entry, memperbaiki loader relasi kartu, dan menambah opsi batas entri sampai seluruh arsip.

**Catatan:**
- Symlink `data` dan `volumes` yang di-commit dengan path absolut `/home/ia/...` dihapus dari index. Folder lokal dipindahkan sementara sebelum checkout lalu dikembalikan, jadi data tidak tersentuh.
- Video hero dan nuansa pasir hangat dari branch lama tidak dipakai, sesuai keputusan. Bahasa UI tetap Inggris.
- Loader punya bug: `card_relations` hanya dipanggil untuk entri terakhir di luar loop. Setelah diperbaiki, `load` menghasilkan 120 edge kartu, bukan 1.
- Query graph sekarang memakai semua relasi antar Entry, bukan hanya `MENTIONS` dan `RELATED_TO`. Ego network memakai daftar tipe Entry→Entry sebagai jalur.
- Batas entri API dinaikkan ke 10.000 dan UI menambah opsi All.
- Layout graf melakukan auto-fit ke viewBox agar 433 node tidak terpotong.
- Label hanya tampil otomatis saat graf kecil tanpa filter relasi; selain itu muncul saat hover.
- Test retry generator disesuaikan dengan default `max_tokens` 800 di branch ini.

**Hasil:**
- `uv run pytest -q`: 112 lulus.
- `npm run build`: sukses, 274,18 kB JS (86,85 kB gzip) dan 27,67 kB CSS.
- `/api/graph?limit=10000`: 433 node, 11.892 edge, 13 tipe relasi, `truncated=false`.
- Playwright: pilihan All merender 433 node dan 11.892 edge; filter `MEMBER_OF_HOUSE` merender 52 node dan 44 edge tanpa error console.
- Screenshot desktop dan mobile sudah diperiksa.

**Temuan:**
- Dokumen menyebut 26 tipe relasi, tetapi hanya 13 yang benar-benar ada sebagai Entry→Entry di database setelah load. Tipe non-Entry seperti `HAS_FACT`, `IN_CATEGORY`, `WRITTEN_BY`, `CITES`, dan `ALIAS_OF` tidak bisa muncul di peta Entry.
- Tipe LLM seperti `ALLY_OF` dan `KILLED_BY` masih kosong karena ekstraksi LLM belum dijalankan.

**File yang diubah:**
- `api/main.py`, `scripts/graph.py`, `tests/test_api.py`, `tests/test_generate.py`
- `web/index.html`, `web/src/App.jsx`, `web/src/Graph.jsx`, `web/src/styles.css`, `README.md`, `docs/PROGRESS.md`

## 2026-12-04 - 02:44 - Perbaiki hover navbar dan logo

**Commit:** (belum)

**Deskripsi:**
Memperbaiki hover menu navigasi dan logo yang terlihat mati dan sempat memunculkan kotak krem besar.

**Catatan:**
- Penyebab kotak krem: aturan global `button:hover:not(:disabled)` memiliki spesifisitas lebih tinggi daripada `.nav-item:hover` dan `.brand-mark:hover`, sehingga latar emas tombol menimpa latar transparan.
- Hover nav sekarang memakai `:not(:disabled)` agar menang, dengan warna ungu `--purple`; item aktif memakai `--lilac`.
- Logo memakai override yang sama sehingga latar dan border tetap transparan saat hover.
- Transisi hover dipercepat dari 0,6 detik menjadi 0,22 detik.

**Hasil:**
- Playwright: item nonaktif saat hover `rgb(227, 157, 227)`, item aktif saat hover `rgb(229, 198, 255)`, latar transparan.
- Playwright: logo saat hover memakai latar dan border transparan, warna teks tetap `rgb(245, 245, 245)`.
- `npm run build`: sukses.

**File yang diubah:**
- `web/src/styles.css`, `docs/PROGRESS.md`

## 2026-12-11 - Merge feat/UI ke master

**Commit:** merge commit ini

**Deskripsi:**
Web UI (React web/, API FastAPI api/ dengan 13 routes, restyle duneawakening-style, tab ask/evaluate/compare/download + relation map) resmi di master. Empat konflik diselesaikan dengan mempertahankan kedua intent: vector.py (singleton model master menang atas lru_cache feat/UI — helper embedding_model() terhapus karena yatim akibat merge), test_integration.py (current_collection + 2 test API baru), .env.example (localhost, konsisten dengan config.py hasil merge), PROGRESS.md (kedua rangkaian entri dipertahankan). Dep UI ada di dependency-group: `uv sync --group ui`.

**Catatan:**
- Pasca-merge: 151 unit test lulus (21 baru dari feat/UI), 5 integration skip (services mati), api import OK, CLI OK.
- Belum di-push ke origin/master — menunggu konfirmasi.

**File yang diubah:**
- `web/*`, `api/*`, `scripts/vector.py`, `scripts/config.py`, `scripts/generate.py`, `pyproject.toml`, `.env.example`, `docs/PROGRESS.md`, `tests/*`

## 2026-12-11 - UI: graph visualisasi interaktif

**Commit:** feat(ui): interactive relation graph

**Deskripsi:**
Komponen bersama ForceGraph.jsx (d3-force, tanpa dependency baru): wheel-zoom di kursor, pan drag background, drag node dengan pin (klik vs drag dipisahkan toleransi 5px), toolbar +/-/reset, layout dijarangkan (link 85, charge -260, collide +8), label relasi pada edge (hover / zoom >= 1.8x / always), label node ber-halo selalu tampil untuk graph <= 60 node. Graph.jsx memakai ForceGraph untuk view korpus (filter kategori/relasi/limit tetap); RelationMap.jsx mengganti roda statis 10-node dengan neighborhood lengkap (maks 40, label relasi selalu tampil, node pusat di-highlight). styles.css +40 baris.

**Catatan:**
- Verifikasi otomatis: vite build sukses. Perasaan interaksi (zoom di kursor, drag pin) perlu dicek manual di browser: `uv sync --group ui` + `uvicorn api.main:app` + `npm run dev` di web/.

**File yang diubah:**
- `web/src/ForceGraph.jsx` (baru), `web/src/Graph.jsx`, `web/src/RelationMap.jsx`, `web/src/styles.css`, `docs/PROGRESS.md`

## 2026-12-11 - Fix label soup + pinch zoom di graph

**Commit:** fix(ui): tame the graph label soup; add pinch zoom

**Deskripsi:**
Akar tampilan padat: edgeLabels="always" merender label di SEMUA edge termasuk yang redup. Kini label hanya untuk edge aktif; label istirahat hanya bila <=30 edge; hover node menampilkan nama relasi edge-nya; zoom >=1.8x menampilkan label area terlihat. Pinch dua-pointer = zoom di sekitar midpoint bergerak (wheel tetap zoom, sesuai keputusan). Cap tetangga RelationMap turun ke 30.

**Catatan:**
- Verifikasi: vite build sukses; feeling pinch/scroll perlu dicek manual di browser.

**File yang diubah:**
- `web/src/ForceGraph.jsx`, `web/src/RelationMap.jsx`

## 2026-12-11 - Graph visualisasi dibangun ulang di atas Cytoscape

**Commit:** feat(ui): rebuild the graph views on cytoscape + fcose

**Deskripsi:**
Dua kegagalan ForceGraph buatan tangan: label sup kembali saat zoom (semua edge berlabel saat tidak ada hover) dan wheel/pinch bocor ke halaman (listener wheel React passive). CytoscapeGraph.jsx baru menggantinya: canvas cytoscape menangani wheel/pinch/pan/drag sendiri, label node+edge memakai min-zoomed-font-size (hilang saat zoom-out, muncul saat terbaca), layout fcose (nodeSeparation 140, idealEdgeLength 90), hover = highlight tetangga + nama relasi pada zoom berapa pun, toolbar zoom/fit. Graph.jsx limit default 80; RelationMap edgeLabels always dengan cap 80 edge; ForceGraph.jsx dihapus.

**Catatan:**
- Dep baru: cytoscape + cytoscape-fcose (bundle >500 kB, diterima demi keterbacaan).
- Verifikasi build sukses; feel pinch/drag/layout perlu cek manual di browser.

**File yang diubah:**
- `web/src/CytoscapeGraph.jsx` (baru), `web/src/Graph.jsx`, `web/src/RelationMap.jsx`, `web/src/styles.css`, `web/src/ForceGraph.jsx` (hapus), `web/package.json`, `web/package-lock.json`

## 2026-12-11 - Layout dijarangkan + chips relasi

**Commit:** feat(ui): spread the graph and tame label collisions

**Deskripsi:**
fcose dijarangkan (nodeRepulsion 22000, idealEdgeLength 130, nodeSeparation 220). Label node berbasis degree: hub berlabel lebih awal, daun hanya saat zoom dekat (min-zoomed-font-size = mapData(degree,0,40,30,12)); label edge minimal 20px. Dropdown relasi diganti chips multi-toggle; MENTIONS/RELATED_TO pre-nonaktif (84% edge) dan node yatim ikut disembunyikan sehingga layout menyebar.

**Catatan:**
- Verifikasi build sukses; kepadatan final perlu cek di browser.

**File yang diubah:**
- `web/src/CytoscapeGraph.jsx`, `web/src/Graph.jsx`, `web/src/styles.css`

## 2026-12-11 - Dim label di luar neighborhood saat hover

**Commit:** feat(ui): grey out labels outside the hovered neighbourhood

**Deskripsi:**
Hover node → node/edge di luar neighborhood diberi class dim (label abu-abu 35%, fill 30%, edge 8%) via cy.batch; mouseout menghapusnya. Fokus pasif tanpa mengubah layout.

**File yang diubah:**
- `web/src/CytoscapeGraph.jsx`

## 2026-12-11 - Fix race hover-out yang menghapus dimming

**Commit:** fix(ui): stale mouseout wiped the hover dimming

**Deskripsi:**
mouseout node lama bisa tiba setelah mouseover node baru dan menghapus semua class dim → hanya sebagian node ter-gray. hoveredId ref membuat mouseout stale diabaikan; mouseover selalu recompute dari clean slate.

**File yang diubah:**
- `web/src/CytoscapeGraph.jsx`
