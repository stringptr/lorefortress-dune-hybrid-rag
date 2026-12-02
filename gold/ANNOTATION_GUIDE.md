# Panduan Anotasi Gold Query Set

Dua anotator mengisi dua file terpisah dan **tidak saling melihat**:

| Anotator | File |
|---|---|
| A | `gold/annotation_a.csv` |
| B | `gold/annotation_b.csv` |

Setiap file berisi 109 kandidat pertanyaan. Isi kolom anotasi, simpan sebagai CSV UTF-8, lalu serahkan kembali. Jangan mengubah `qid`.

## Sebelum mulai

- Jangan menambah, menghapus, atau mengganti nama kolom.
- Jangan mengurutkan ulang baris berdasarkan kolom lain; kalau perlu, urutkan hanya lewat `qid`.
- Satu baris = satu pertanyaan. Jangan menambah baris baru.
- Jangan menjalankan `hybridrag gold annotate` untuk anotator yang memakai sheet manual ini — perintah itu menimpa file yang sama.

## Arti kolom

| Kolom | Diisi oleh | Aturan |
|---|---|---|
| `qid` | generator | **Jangan diubah.** |
| `draft_question` | generator | Pertanyaan asli, hanya untuk referensi. |
| `hops` | generator | 1, 2, atau 3. Koreksi bila draf salah. |
| `type` | generator | `fact`, `path`, `list`, atau `aggregation`. Koreksi bila draf salah dan jelaskan di `notes`. |
| `seed_entry_ids` | generator | Slug entry sumber; referensi, jangan diubah. |
| `seed_evidence` | generator | Jalur relasi yang membentuk pertanyaan. |
| `context` | generator | Fakta kartu dari entry seed, format `Judul (slug): key: value; ...`. |
| `question` | **anotator** | Sudah terisi draf. Biarkan jika valid; perbaiki jika `verdict=fix`. |
| `verdict` | **anotator** | `keep`, `fix`, atau `drop`. Wajib diisi. |
| `gold_answer` | **anotator** | Jawaban final, singkat dan spesifik. Wajib diisi kecuali `drop`. |
| `gold_entry_ids` | **anotator** | Slug entry pendukung jawaban, dipisah `;`. Wajib kecuali `drop`. |
| `confidence` | **anotator** | Angka 0–1. |
| `notes` | **anotator** | Alasan `fix`/`drop`, ambiguitas, atau koreksi `type`. |

## Verdict

- `keep` — pertanyaan valid, unik, dan dijawab oleh `context`/`seed_evidence`; jawaban tidak perlu diubah.
- `fix` — idenya valid tetapi pertanyaannya perlu diperbaiki (ambigu, terlalu umum, salah fokus). Tulis pertanyaan baru di `question`.
- `drop` — tidak ada jawaban unik, bukti tidak mendukung, atau pertanyaan duplikat. Kosongkan `gold_answer` dan `gold_entry_ids`, jelaskan di `notes`.

Jangan memakai `drop` hanya karena pertanyaannya sulit.

Catatan fan-out besar: sebagian pertanyaan `list`/`aggregation` memiliki puluhan hingga 200 entry di `seed_entry_ids`. Untuk baris seperti ini, gunakan `seed_evidence` dan `context` untuk menilai apakah pertanyaannya masih layak; jika tidak praktis atau jawabannya ambigu, tandai `drop` dan jelaskan di `notes`.

## Hops dan tipe

- `hops=1`: jawaban ada di satu entry atau satu edge langsung.
- `hops=2`: perlu satu entry perantara.
- `hops=3`: perlu dua entry perantara atau lebih.
- `fact`: menanyakan satu fakta (mis. homeworld, ayah, house).
- `path`: menanyakan hubungan/rantai antar entry.
- `list`: meminta daftar entry (mis. anggota sebuah House).
- `aggregation`: meminta hitungan atau ringkasan (mis. berapa banyak entry).

## Format jawaban dan entry

- `gold_answer` untuk jawaban tunggal: `Leto Atreides II`.
- `gold_answer` untuk daftar: `Paul Atreides; Leto Atreides; Jessica Atreides`.
- `gold_entry_ids`: slug yang benar-benar mendukung jawaban, mis. `paul-atreides;leto-atreides`.
- Slug yang valid terlihat di `context` dalam tanda kurung, mis. `Arrakis (arrakis)`.
- Sertakan **semua** entry yang relevan, tetapi jangan memasukkan seed yang tidak menjawab pertanyaan.
- Jangan memakai spasi setelah `;` agar konsisten.
- Untuk `aggregation`, tulis angka di `gold_answer` dan daftar entry yang dihitung di `gold_entry_ids`.

## Aturan bukti

1. Jawab hanya dari `context` dan `seed_evidence`.
2. Jangan memakai pengetahuan Dune dari luar korpus.
3. Jika bukti hanya mendukung sebagian jawaban, gunakan `fix` atau `drop`, bukan menebak.
4. Jika dua entry sama-sama benar, masukkan keduanya ke `gold_entry_ids`.
5. `confidence` rendah bukan alasan `drop`; jelaskan keraguan di `notes`.

## Cara menyimpan

- Simpan dengan nama file yang sama: `annotation_a.csv` atau `annotation_b.csv`.
- Format: **CSV**, pemisah koma, encoding **UTF-8**.
- Pastikan tanda kutip pada sel yang berisi koma atau baris baru tidak rusak. Jangan simpan sebagai `.xlsx`.
- Periksa bahwa jumlah baris data tetap 109 dan `qid` tidak berubah.

## Setelah selesai

Jalankan pemeriksaan sebelum digabung:

```sh
uv run hybridrag gold check
```

Perintah ini melaporkan `verdict` kosong, jawaban kosong, slug tak dikenal, dan `qid` duplikat. Setelah bersih:

```sh
uv run hybridrag gold merge
uv run hybridrag gold adjudicate
uv run hybridrag gold finalize
uv run hybridrag gold kappa
```

`merge` membandingkan jawaban ternormalisasi, irisan `gold_entry_ids` (Jaccard ≥ 0,5), `hops`, dan `verdict`. Baris yang tidak setuju dikirim ke adjudicator; baris yang setuju langsung masuk gold.

## Checklist per baris

- [ ] `verdict` terisi salah satu dari `keep`/`fix`/`drop`.
- [ ] `question` final sudah benar.
- [ ] `hops` sesuai.
- [ ] `gold_answer` spesifik dan hanya dari bukti.
- [ ] `gold_entry_ids` berisi slug yang ada di `context`.
- [ ] `confidence` antara 0 dan 1.
- [ ] `notes` menjelaskan setiap `fix`/`drop`.
