# Panduan Adjudikasi Gold Query Set

Setelah anotator A dan B selesai, `hybridrag gold merge` membandingkan kedua anotasi dan menulis `gold/adjudication.csv`. Baris yang tidak setuju perlu diputuskan oleh **adjudicator** — satu orang (atau satu LLM) yang tidak terikat pada salah satu anotator.

Sheet adjudikasi bisa diisi tanpa CLI:

| Langkah | Perintah |
|---|---|
| 1. Gabungkan anotasi A dan B | `uv run hybridrag gold merge` |
| 2. Buat sheet keputusan | `uv run hybridrag gold adjudicate-sheet` |
| 3. Isi `gold/decisions.csv` | editor spreadsheet |
| 4. Periksa | `uv run hybridrag gold check` |
| 5. Finalisasi | `uv run hybridrag gold finalize` |

Jalur LLM (`hybridrag gold adjudicate`) menulis file yang sama. Pilih **satu** jalur saja per putaran; jangan mengisi manual lalu menjalankan `gold adjudicate`, karena file akan tertimpa.

## Kapan sebuah baris perlu diputuskan

`merge` menandai `needs_adjudication=true` bila salah satu kondisi ini gagal:

- `answer_match` — jawaban A dan B sama setelah normalisasi.
- `hops_match` — jumlah hop A dan B sama.
- `entries_jaccard >= 0.5` — irisan `gold_entry_ids` cukup besar.
- Keduanya bukan `drop`.

Secara default sheet hanya berisi baris yang ditandai `true`. Gunakan `--all` bila ingin melihat semua baris, tetapi keputusan pada baris yang sudah setuju **diabaikan** oleh `finalize` — baris itu memakai hasil anotator.

## Sebelum mulai

- Jangan menambah, menghapus, atau mengganti nama kolom.
- Jangan mengubah `qid`; jangan menambah atau menghapus baris.
- Jika `decisions.csv` sudah berisi keputusan, `gold adjudicate-sheet` menolak menimpa kecuali diberi `--force`. Jangan pakai `--force` setelah mengisi manual.

## Arti kolom

| Kolom | Diisi oleh | Aturan |
|---|---|---|
| `qid` | generator | **Jangan diubah.** |
| `draft_question` | generator | Pertanyaan asli dari `candidates.csv`. |
| `hops`, `type` | generator | Draf dari kandidat. Boleh dikoreksi bila keputusan mengubahnya. |
| `seed_entry_ids` | generator | Slug entry sumber. Referensi. |
| `seed_evidence` | generator | Jalur relasi pembentuk pertanyaan. Referensi. |
| `context` | generator | Fakta kartu per seed, format `Judul (slug): key: value; ...`. |
| `a_verdict`, `a_question`, `a_hops`, `a_answer`, `a_entry_ids`, `a_confidence` | anotator A | Referensi; jangan diubah. |
| `b_verdict`, `b_question`, `b_hops`, `b_answer`, `b_entry_ids`, `b_confidence` | anotator B | Referensi; jangan diubah. |
| `answer_match`, `entries_jaccard`, `hops_match` | `merge` | Metrik kesepakatan; jangan diubah. |
| `verdict` | **adjudicator** | `keep`, `fix`, atau `drop`. Wajib diisi. |
| `question` | **adjudicator** | Sudah terisi draf. Perbaiki bila `fix`. |
| `gold_answer` | **adjudicator** | Jawaban final. Wajib kecuali `drop`. |
| `gold_entry_ids` | **adjudicator** | Slug pendukung, dipisah `;`. Wajib kecuali `drop`. |
| `reason` | **adjudicator** | Alasan keputusan, terutama untuk `fix` dan `drop`. |

## Aturan keputusan

1. **Bukti menang, bukan suara mayoritas.** Baca `context` dan `seed_evidence`; pilih jawaban yang didukung bukti, walaupun hanya berasal dari satu anotator.
2. `keep` — salah satu jawaban A/B benar dan pertanyaannya valid. Salin jawaban, `gold_entry_ids`, dan `hops` yang benar ke kolom keputusan. Kolom `question` boleh tetap.
3. `fix` — idenya valid tetapi pertanyaan, jawaban, atau daftar entry perlu digabung/diperbaiki. Tulis hasil akhir di `question`, `gold_answer`, dan `gold_entry_ids`.
4. `drop` — tidak ada jawaban unik, bukti tidak mendukung, atau pertanyaan duplikat. Kosongkan `gold_answer` dan `gold_entry_ids`, isi `reason`.
5. Jika A dan B sama-sama menyebut entry yang valid, gabungkan keduanya.
6. Jangan memakai pengetahuan Dune dari luar korpus.
7. Jangan membuka Qdrant, hasil `hybridrag ask`/`retrieve`, file chunk, atau embedding. Qrels harus independen dari sistem retrieval yang diuji agar perbandingan Vector vs Graph vs Hybrid tidak bias.

## Format jawaban dan entry

- Jawaban tunggal: `Leto Atreides II`.
- Jawaban daftar: `Paul Atreides; Leto Atreides; Jessica Atreides`.
- `gold_entry_ids`: slug yang benar-benar mendukung jawaban, mis. `paul-atreides;leto-atreides`.
- Slug valid terlihat di `context` dalam tanda kurung, mis. `Arrakis (arrakis)`.
- Pisahkan dengan `;` tanpa spasi.
- Untuk `aggregation`, tulis angka di `gold_answer` dan daftar entry yang dihitung di `gold_entry_ids`.

## Cara menyimpan

- Simpan dengan nama yang sama: `gold/decisions.csv`.
- Format **CSV**, pemisah koma, encoding **UTF-8**. Jangan simpan sebagai `.xlsx`.
- Jangan mengubah `qid` dan jangan menambah/menghapus baris.
- Baris dengan `verdict` kosong **dilewati** oleh `finalize`, sehingga pertanyaan itu hilang dari gold set. Isi semua baris, atau tandai `drop` bila memang tidak layak.

## Setelah selesai

```sh
uv run hybridrag gold check      # verdict kosong, jawaban kosong, slug asing, qid duplikat
uv run hybridrag gold finalize   # gold/queries.csv + validasi + mix report
uv run hybridrag gold kappa      # kesepakatan antar-anotator
```

`gold check` melaporkan bagian `decisions`: `blank_verdict`, `invalid_verdict`, `blank_answer`, `unknown_entry_ids`, `not_in_adjudication`, dan `undecided_disagreements`. Perbaiki semuanya sebelum `finalize`.

## Checklist per baris

- [ ] `verdict` terisi salah satu dari `keep`/`fix`/`drop`.
- [ ] `question` final sudah benar.
- [ ] `gold_answer` spesifik dan hanya dari bukti.
- [ ] `gold_entry_ids` berisi slug yang ada di `context`.
- [ ] `hops` dan `type` sesuai keputusan.
- [ ] `reason` menjelaskan `fix`/`drop`.
- [ ] Tidak memakai hasil retrieval, chunk, atau embedding.
