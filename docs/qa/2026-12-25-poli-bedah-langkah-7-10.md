# Bukti verifikasi pembenaran Poli Spesialis Bedah Langkah 7 sampai 10

Cabang: `feat/bedah-langkah-7-10`. Nomor K mengikuti `docs/sumber/2026-12-25-kutipan-pembenaran-bedah-langkah-7-10.md`.

## 1. Cara menguji

| Lapisan | Alat | Catatan |
|---|---|---|
| Tes unit dan integrasi Django | `manage.py test` | Ditulis lebih dulu dan dilihat gagal sebelum kode. SQLite di lokal; SQLite dan PostgreSQL di GitHub Actions. |
| Skrip JavaScript | `node --check` | Dijalankan setiap berkas JavaScript diubah. |
| Peramban | Playwright, Chromium, `qa/uji_peramban/` | Tiap skrip menyalakan server sendiri pada SQLite baru dengan data dummy dan menulis `laporan.md`. Di GitHub lewat `uji-peramban.yml`. |

## 2. Skrip peramban Langkah 7 sampai 10

`qa/uji_peramban/bedah_langkah_7_10.py`. Alur inti satu episode sampai final dengan akun uji perawat dan DPJP.

| Kelompok | Yang diperiksa |
|---|---|
| Langkah 7 | Beda Lapis 1 dan Lapis 1 + 2; usulan order perawat tanpa order dan tagihan; persetujuan DPJP; status penunjang disimpan |
| Langkah 8 | Diagnosis dan klasifikasi DPJP, panel alur ikut tanpa muat ulang; diagnosis utama ICD-10; satu diagnosis keperawatan |
| Langkah 9 | Perawatan luka oleh perawat; CPPT disimpan sebagai draf, dilanjutkan, ditandatangani; simpan lalu ekspor edukasi; rencana tindak lanjut; persetujuan tindakan bertanda tangan di layar |
| Langkah 10 | TTV akhir; disposisi; finalisasi ditolak selagi CPPT belum diverifikasi; verifikasi dari antrean; tanda tangan dan finalisasi; tidak ada tombol tulis sesudah final |
| Tata letak | 375 px dan 1366 px tanpa gulir mendatar; kontrol pada 375 px minimal 48 x 48 px dan berlabel; tanpa galat JavaScript dan tanpa respons 5xx |

Draf AI dan asuhan profesi lain tidak dijalankan di peramban; keduanya dicakup tes Django (`tests_bedah_ai_*`, `tests_bedah_asuhan*`).

Menjalankan:

```bash
python manage.py migrate --noinput
python qa/uji_peramban/bedah_langkah_7_10.py --keluaran <folder>
```

## 3. Hasil skrip peramban

Lokal, 27 Desember 2026 (Windows, Chromium, SQLite): 22 butir LULUS, 0 GAGAL, termasuk 30 layar pada 375 px dan 1366 px tanpa gulir mendatar, tanpa galat JavaScript, dan tanpa respons 5xx. Hasil di GitHub Actions ada pada bagian 7.

## 4. Temuan dari uji peramban

1. Sesudah final, formulir catat tindakan Langkah 9 beserta tombol kirim PA dan batalkan tagihan masih tampil, padahal isian sudah tidak bisa disimpan. Sekarang disembunyikan; daftar tindakan tetap terbaca.
2. Beberapa kontrol Poli Bedah di layar sempit hanya setinggi 44 px. Sekarang 48 px; Poli Jantung tidak berubah.

Keduanya berpenjaga tes `pasien/tests_bedah_layar.py`.

## 5. Yang diminta dokumen tetapi belum atau baru sebagian dibangun

Belum dibangun:

| Butir | Isi |
|---|---|
| K-131 | Penyesuaian dosis untuk gangguan ginjal dan hati. |
| K-136 | Pencarian kode ICD-9-CM saat mengisi nama tindakan operasi; kode diketik lalu diperiksa ke master. |
| K-170 | APM, Mobile JKN, dan notifikasi otomatis. Booking slot dan pengingat WhatsApp yang dikirim petugas sudah ada. |
| K-253 | Verifikasi CPPT sekaligus banyak; verifikasi dilakukan per catatan. |
| K-272 | Rekomendasi AI tentang penyesuaian terapi, interaksi obat, atau kelayakan operasi. |
| K-320 | Kirim brosur lewat WhatsApp; cetak dan PDF sudah ada. |

Baru sebagian:

| Butir | Batasnya |
|---|---|
| K-35 | Jam order tersimpan dan tampil di layar, tidak dicetak pada PDF rekam medis. |
| K-50, K-205, K-289 | Pelaksana tindakan mengikuti peran profesi; belum terhubung ke SPK atau RKK per orang. |
| K-60 | Sumber isian dicatat per diagnosis, catatan, draf, dan langkah, bukan per kolom. |
| K-84 | DRP tampil di antrean farmasi hanya untuk dibaca; belum ada penutupan telaah. |
| K-99, K-118, K-142 | Tidak ada pengiriman elektronik atau panggilan otomatis (termasuk Sisrute dan BPJS); koordinasi lewat tiket unit dan cetakan. |
| K-132 | Belum ada langkah telaah resep tersendiri oleh apoteker. |
| K-158 | PDF edukasi menjadi lampiran kunjungan, tidak masuk Pusat Berkas otomatis. |
| K-179 | Terapis wicara, okupasi terapis, dan penata anestesi belum punya jenis akun sendiri. |
| K-229, K-313 sampai K-315 | Ringkasan isi berkas PPK/SOP tidak dipecah menjadi indikasi, kontraindikasi, dan langkah. |
| K-231, K-319 | Brosur belum dikirim ke pasien dari sistem. |
| K-255 | Antrean verifikasi tanpa notifikasi seketika. |
| K-260 sampai K-264 | Satu formulir responsif tanpa mode terpisah dan tanpa kamus istilah medis; dikte dan konversi tulisan tangan bergantung pada peramban. |
| K-321 | Draf AI hanya membaca kelompok usia, lokasi, dan diabetes; komorbid lain belum dibaca. |

Menunggu data rumah sakit (alurnya ada, isinya belum):

- Angka rujukan hasil penunjang (K-9).
- Komponen tarif jasa medis dan sarana (K-14 sampai K-16, K-36 sampai K-38, K-223, K-307).
- Paket dan aturan INA-CBG (K-222, K-306).
- Aturan interaksi obat (K-131).
- Berkas PPK/SOP, teks persetujuan tindakan, dan pengesahan teks brosur (K-19, K-229, K-230).

## 6. Regresi penuh

GitHub Actions, 27 Desember 2026. "Dasar" berarti kegagalan yang sudah ada di `master` dengan nama tes yang sama.

| Aplikasi | SQLite | PostgreSQL |
|---|---|---|
| pasien | 3170 tes, 0 gagal (b06e5ab) | 3129 tes, 20 gagal, semuanya dasar (b06e5ab) |
| klinis | 120 tes, 0 gagal | 96 tes, 25 gagal, semuanya dasar |
| accounts | 101 tes, 0 gagal | 101 tes, 0 gagal |
| sdm | 877 tes, 14 gagal, semuanya dasar | 877 tes, 34 gagal, semuanya dasar |
| akreditasi | 2904 tes, 0 gagal | tidak dijalankan |

Baris selain pasien dijalankan pada e09f73f; perubahan sesudahnya hanya satu berkas CSS beserta hasil bangunannya dan tesnya.

## 7. Hasil CI akhir

- Delapan skrip peramban Poli Bedah pada e09f73f: 171 butir LULUS, 0 GAGAL (`bedah_langkah_7_10` dan `bedah_fase4` sampai `bedah_fase9`).
- `bedah_langkah_7_10` diulang pada b06e5ab: 22 LULUS, 0 GAGAL.
- Tidak ada kegagalan baru dibanding `master`.

## 8. Yang tidak diuji

- Perangkat fisik (tablet, stylus, kamera) dan peramban selain Chromium.
- Pengenalan tulisan tangan dan dikte suara: bergantung pada peramban dan setelan server.
- Jawaban model AI nyata.
- Data master dan tarif milik rumah sakit; uji memakai data dummy dan katalog hasil seed.
- Skrip peramban memakai SQLite; penguncian baris PostgreSQL dicakup tes Django di GitHub Actions.
