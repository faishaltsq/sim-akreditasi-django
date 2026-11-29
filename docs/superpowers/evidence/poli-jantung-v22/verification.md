# Bukti verifikasi: POLI-JANTUNG v2.2, putaran perbaikan kedua

Dokumen ini menggantikan laporan putaran pertama (tersedia di riwayat git pada `623ac3a`,
termasuk click-through terhadap server nyata). Hanya hal yang benar-benar diukur pada putaran
ini yang ditulis. Yang tidak dicek ditulis "tidak diperiksa".

## 0. Cara uji

| Butir | Nilai |
|---|---|
| Server | Tidak ada. Halaman dirender dengan `django.test.Client` ke berkas, lalu dimuat Chromium lewat pencegatan permintaan; `/static/` dilayani dari folder `static/` |
| Basis data | Salinan di direktori scratchpad, `migrate` (`pasien.0047`, `0048`). `db.sqlite3` proyek tidak ditulis |
| Permintaan POST | Dibalas tiruan. Perilaku server dibuktikan oleh tes Django, bukan oleh uji peramban ini |
| Data | Kunjungan 196 (draft), kunjungan jantung sebelumnya FINAL BB 58 kg, pasien bernama panjang, kunjungan Penyakit Dalam. Semuanya data dummy |

## 1. Tata letak (375, 768, 1024, 1366 px)

18 halaman x 4 lebar = 72 pengukuran: tiga antrean, pendaftaran, Langkah 1 sampai 10, Langkah 3
mode Lapis 1, Langkah 2 sebagai perawat, Langkah 8 mode baca, dan pasien bernama panjang.

| Ukuran | Hasil |
|---|---|
| Halaman melebar ke samping | Awalnya hanya pendaftaran (56 px di 375, 52 px di 768); setelah perbaikan 0 |
| Tabel antrean menggulir ke samping di 1366 px | 0; di 1024 px ke bawah antrean memakai kartu |
| Tombol aksi antrean di luar layar | 0 dari semua tombol pada semua lebar |
| Rail langkah melewati kolomnya di 1366 px | 0 |
| Kontrol < 44 px di bawah 992 px, halaman poli dan antrean | 0 (sisa kotak cari 42 px sudah diperbaiki dan diukur 44 px) |
| Tinggi header identitas di 375 px | 148 px; 205 px dengan nama pasien dan DPJP sangat panjang (rencana menyebut dua baris) |
| Galat JavaScript | 0 |

Pendaftaran di bawah 992 px dengan **mouse** masih punya 53 kontrol < 44 px (halaman lama). Dengan
emulasi sentuh (`pointer: coarse`) yang tersisa hanya 8 sampai 9 radio/centang 15 px; sesudahnya
labelnya diberi tinggi 44 px, **belum diukur ulang**.

Screenshot: 46 PNG, lebar piksel dibaca dari header IHDR: semua sesuai nama, 0 berkas identik.

## 2. Interaksi (JavaScript)

| Butir | Hasil yang diamati |
|---|---|
| Versi draft bersama | Halaman v34: simpan resep mengirim 34, simpan langkah sesudahnya mengirim 35, status "Tersimpan. Versi 36." |
| Finalisasi dengan draf resep belum disimpan | Dialog "Draf resep belum disimpan dan akan hilang. Lanjutkan finalisasi?"; Batal: 0 POST |
| Tanda belum disimpan resep | Muncul saat mengetik, hilang setelah simpan |
| Semua centang dilepas | `riwayat_jantung: []` terkirim |
| Galat simpan | Menyebut label field: "Nama zat penyebab alergi: ..." |
| PQRST, skor turun di bawah 4 | Field berisi tetap terlihat |
| Transfer ke IGD | Konfirmasi menyebut nama pasien; Batal: 0 POST; OK: POST ke `.../asesmen-poli/transfer-igd/` |
| Penanda anatomi belum ditambahkan, lalu Tandatangani | "Ada penanda anatomi yang belum ditambahkan. Pilih Tambahkan atau Batal." |
| Langkah 8 mode baca | Tombol metode input nonaktif; pindah halaman tanpa peringatan |
| Tanda tangan keyboard | Enter pada "Tulis nama saya" menggambar nama di kanvas dan menandai CPPT belum disimpan |

**Tidak diperiksa pada putaran ini:** pengiriman nyata formulir ke server dari peramban (modal
antrean, diagnosis, CPPT, tanda tangan dan finalisasi yang berhasil, unggahan lampiran), halaman
pusat kontrol dan matriks PDCA, Firefox, Safari, dan perangkat fisik.

## 3. Delivery Gate antislop (mode during)

**Hasil: belum bersih**, karena R-33.

| Aturan | Status | Bukti |
|---|---|---|
| R-02 em dash | PASS pada halaman yang diperiksa | 18 halaman render: 0. Halaman di luar cakupan masih memuatnya (mis. rekam medis, `kunjungan_detail.html`) |
| R-03 mobile | PASS untuk poli dan antrean; catatan | Bagian 1; pendaftaran dengan mouse di lebar sempit |
| R-17, R-18, R-36, R-38 angka, testimoni, klaim, konten | PASS | Tidak ada angka atau klaim baru; data dari basis data |
| R-23 aset | PASS dengan catatan | Diagram jantung digambar ulang sebagai SVG berdasarkan perintah "perbaiki semua"; berlabel skematik |
| R-24 navigasi | tidak diperiksa penuh | |
| R-25 kontras | tidak diperiksa penuh | Diukur hanya teks diagram: 5,65; 9,68; 5,54 |
| R-26 kontrol mati | PASS untuk dua temuan | Transfer ke IGD dan tautan regulasi; kontrol lain tidak diaudit ulang |
| R-27 state | tidak diperiksa penuh | |
| R-28 FAQ, R-34 tema | PASS | Tidak ada |
| R-32 keyboard | PASS untuk temuan | Tanda tangan punya jalur keyboard; urutan fokus tidak diukur ulang |
| R-33 patch skrip | **FAIL menurut bunyi aturan** | Sebagian suntingan awal putaran ini memakai skrip penggantian teks sekali pakai; tidak ada skrip di repo |
| R-35 verifikasi | tidak diperiksa penuh | Lihat daftar di bagian 2 |
| R-39, R-40 | tidak diperiksa penuh | |
| Purpose-Gate (gradien, glow, glass, badge, radius) | PASS | Radius pill kembali ke token; tanpa gradien baru |
| R-29 palet | PASS dengan catatan | 0 hex baru di CSS, JS, template; SVG diagram memakai hex sendiri |
| Liveliness | PASS (penilaian visual) | Dial ENERGY 1 / RHYTHM 2 / MOTION 1; nomor langkah berkotak sebagai motif |

## 4. Regresi

Pada `bca4b92`, 29-11-2026, `PYTHONUTF8=1 python manage.py test` dijalankan **per bagian** di
latar depan (run sekali jalan sebelumnya dihentikan karena memori komputer menipis). Daftar id tes
gabungan bagian dicocokkan dengan hasil penemuan suite penuh: **3292 tes, semuanya dijalankan.**

| Bagian | Dijalankan | Hasil |
|---|---|---|
| `accounts`, `config`, `klinis` | 136 | lulus |
| `akreditasi` | 932 | lulus |
| `pasien` (6 bagian, termasuk `tests_3s_cascade`) | 1352 | 1 gagal pada run pukul 00.18, 9 dilewati |
| `sdm` (2 bagian) | 877 | lulus |

Jumlah per bagian 3297, lima lebih banyak dari 3292: sebagian tes berjalan lebih dari sekali antarbagian.

- Satu kegagalan: `tests_estimasi.CheckinTerlambatTest.test_checkin_terlambat_menghitung_ulang_dan_mengabari`.
  Tes membentuk jam "45 menit lalu" tanpa tanggal, sehingga antara 00.00 dan 00.45 jatuh ke
  hari sebelumnya. Diulang pukul 00.46: 20 tes modul itu **lulus**. Berkas tesnya sama dengan
  `master`; tidak diubah.
- Kegagalan kedua pada run yang terputus (sekitar pukul 23.2x sampai 23.3x) namanya tidak tercetak.
  Dugaan dari membaca kode: tes pasangannya (`...tepat_waktu...`, "1 jam lagi") yang melewati tengah
  malam. Dugaan ini belum dibuktikan.
- Sepuluh kegagalan lama dari putaran pertama sudah tidak muncul.
