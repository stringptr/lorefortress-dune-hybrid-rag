# E1: teks dan tabel pengganti untuk laporan

Bagian ini menggantikan klaim "hanya Hybrid yang tersedia" dan Tabel 4.2 di laporan. Angka berasal dari `results/*.summary.json` dan `results/significance.md` (94 query, 10.000 resample bootstrap, Wilcoxon dengan koreksi Holm).

## Definisi metrik yang perlu ditulis

Recall@K dihitung terhadap daftar `gold_entry_ids`, bukan satu jawaban tunggal. Satu pertanyaan bisa punya beberapa entri pendukung, sehingga Recall@10 0,70 berarti 70% entri pendukung berhasil masuk sepuluh hasil. Nilai ini tidak bisa dibandingkan langsung dengan akurasi jawaban. Hit@10 menunjukkan proporsi pertanyaan yang setidaknya menemukan satu entri benar di sepuluh hasil teratas.

## Tabel 4.2 Hasil retrieval empat metode pada 94 query

| Metode | Recall@10 | CI 95% | MRR@10 | CI 95% | p Recall vs Hybrid | p MRR vs Hybrid |
|---|---|---|---|---|---|---|
| Vector | 0,528 | 0,453–0,601 | 0,732 | 0,658–0,806 | 2,2e-06 | 0,017 |
| BM25 | 0,508 | 0,440–0,577 | 0,855 | 0,793–0,910 | 3,5e-08 | 0,92 |
| Graph | 0,605 | 0,539–0,670 | 0,826 | 0,759–0,890 | 0,0005 | 0,50 |
| Hybrid | 0,700 | 0,637–0,762 | 0,854 | 0,794–0,908 | — | — |

Nilai p sudah dikoreksi Holm dalam kelompok enam perbandingan per metrik. Hit@10: Vector 0,936; BM25 0,979; Graph 0,936; Hybrid 0,989.

## Narasi pengganti

Hybrid menemukan entri pendukung paling banyak. Recall@10 mencapai 0,700, berbeda nyata dari Graph (0,605; p = 0,0005), BM25 (0,508; p = 3,5e-08), dan Vector (0,528; p = 2,2e-06). Keunggulan ini muncul karena fusi RRF menggabungkan sinyal semantik dan relasi, sehingga entri yang lemah di satu retriever masih bisa terangkat oleh retriever lain.

Pada peringkat awal, gambarnya berbeda. MRR@10 Hybrid 0,854 tidak berbeda nyata dari BM25 (0,855; p = 0,92) maupun Graph (0,826; p = 0,50). Vector justru paling lemah di sini (0,732; p = 0,017 terhadap Hybrid). Artinya Hybrid menambah cakupan, bukan memperbaiki posisi hasil teratas. BM25 tetap baseline yang sangat kuat untuk peringkat pertama, dan klaim "Hybrid unggul di semua metrik" tidak didukung data.

Perbedaan Vector dan Graph pada Recall@10 juga perlu ditulis hati-hati: p = 0,038 tetapi interval kepercayaan selisihnya menyentuh nol (-0,158 sampai +0,007), sehingga efeknya marginal, bukan tegas.
