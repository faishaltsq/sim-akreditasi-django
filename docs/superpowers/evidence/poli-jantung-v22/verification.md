# Bukti verifikasi: POLI-JANTUNG v2.2 setelah review akhir

Dokumen ini menggantikan bukti lama yang tidak sah (screenshot berlabel 375/1024/1366 sebenarnya selebar 768px dan sebagian identik). Hanya hal yang benar-benar diukur yang ditulis di sini. Yang tidak dicek ditulis "tidak diperiksa".

## 0. Lingkungan

| Butir | Nilai |
|---|---|
| Server | `manage.py runserver 127.0.0.1:8914 --settings=verify_settings`, `POLI_JANTUNG_WORKFLOW_ENABLED=true` |
| Port | 8914, bukan 8913: port 8913 sudah dipakai proses `runserver` lain (venv proyek, hidup sejak 13.20, sedang diakses peramban). Proses itu tidak disentuh. |
| Basis data | Salinan `db.sqlite3` di direktori scratchpad, lalu `migrate` (hanya `pasien.0047`). SHA-256 `db.sqlite3` proyek sama sebelum dan sesudah. |
| Peramban | Chromium lewat Playwright MCP; `window.innerWidth` diperiksa sama dengan target sebelum tiap screenshot |
| Akun | `demo.dokter.bima-sakti-perdana` (DPJP kunjungan 196). Akun buatan di salinan DB: `verif.admin` (ADMIN_RS, berperan viewer), `verif.perawat`, `verif.dokter.panjang` |
| Data | 196 (draft), 197 (kunjungan jantung sebelumnya, FINAL, BB 58 kg, data uji), 198 (nama pasien dan DPJP panjang, alergi, nilai kritis, data uji), 185 (Penyakit Dalam, BPJS) |

## 1. Pengukuran tata letak

Sumber: `measurements.json` (53 kombinasi halaman x lebar). Isi sel: `innerWidth/scrollWidth (selisih scrollWidth-clientWidth saat scrollbar tampil) · elemen meluber · kontrol utama < 44px · galat konsol`.
"Elemen meluber" = melewati viewport, melewati kotak induk, atau teks melewati wadahnya (isi wadah yang memang bisa digulir tidak dihitung). Kontrol hanya diukur di bawah 992px.

| Halaman | 375 | 768 | 1024 | 1366 | Screenshot |
|---|---|---|---|---|---|
| antrean-jantung | 375/375 (0) · 0 · 0 · 0 | 768/768 (0) · 0 · 0 · 0 | 1024/1024 (0) · 0 · - · 0 | 1366/1366 (0) · 0 · - · 0 | ya |
| antrean-penyakit-dalam | 375/375 (0) · 0 · 0 · 0 | 768/768 (0) · 0 · 0 · 0 | 1024/1024 (0) · 0 · - · 0 | 1366/1366 (0) · 0 · - · 0 | ya |
| langkah01 | 375/375 (0) · 0 · 0 · 0 | 768/768 (0) · 0 · 0 · 0 | 1024/1024 (0) · 0 · - · 0 | 1366/1366 (0) · 0 · - · 0 | ya |
| langkah02 | 375/375 (0) · 0 · 0 · 0 | 768/768 (0) · 0 · 0 · 0 | 1024/1024 (0) · 0 · - · 0 | 1366/1366 (0) · 0 · - · 0 | tidak (diukur saja) |
| langkah03 | 375/375 (0) · 0 · 0 · 0 | 768/768 (0) · 0 · 0 · 0 | 1024/1024 (0) · 0 · - · 0 | 1366/1366 (0) · 0 · - · 0 | ya |
| langkah03-lapis1 | 375/375 (0) · 0 · 0 · 0 | 768/768 (0) · 0 · 0 · 0 | 1024/1024 (0) · 0 · - · 0 | 1366/1366 (0) · 0 · - · 0 | ya |
| langkah04 | 375/375 (0) · 0 · 0 · 0 | 768/768 (0) · 0 · 0 · 0 | 1024/1024 (0) · 0 · - · 0 | 1366/1366 (0) · 0 · - · 0 | ya |
| langkah05 | 375/375 (0) · 0 · 0 · 0 | 768/768 (0) · 0 · 0 · 0 | 1024/1024 (0) · 0 · - · 0 | 1366/1366 (0) · 0 · - · 0 | tidak (diukur saja) |
| langkah06 | 375/375 (0) · 0 · 0 · 0 | 768/768 (0) · 0 · 0 · 0 | 1024/1024 (0) · 0 · - · 0 | 1366/1366 (0) · 0 · - · 0 | ya |
| langkah07 | 375/375 (0) · 0 · 0 · 0 | 768/768 (0) · 0 · 0 · 0 | 1024/1024 (0) · 0 · - · 0 | 1366/1366 (0) · 0 · - · 0 | tidak (diukur saja) |
| langkah08 | 375/375 (0) · 0 · 0 · 0 | 768/768 (0) · 0 · 0 · 0 | 1024/1024 (0) · 0 · - · 0 | 1366/1366 (0) · 0 · - · 0 | ya |
| langkah09 | 375/375 (0) · 0 · 0 · 0 | 768/768 (0) · 0 · 0 · 0 | 1024/1024 (0) · 0 · - · 0 | 1366/1366 (0) · 0 · - · 0 | ya |
| langkah10 | 375/375 (0) · 0 · 0 · 0 | 768/768 (0) · 0 · 0 · 0 | 1024/1024 (0) · 0 · - · 0 | 1366/1366 (0) · 0 · - · 0 | ya |
| nama-panjang-langkah04 | 375/375 (0) · 0 · 0 · 0 | - | - | - | ya |

Tambahan dari sapuan yang sama:

- Rail langkah pada 1366px: 0 dari 10 tautan melewati rail, pada 11 halaman modul.
- Strip langkah 768/1024: langkah aktif terlihat di dalam strip pada 22/22 halaman.
- Header identitas setelah digulir 700px (768px ke atas): terlihat pada 33/33 halaman.
- Kontrol di area konten (`main`) di bawah 992px: tidak ada yang di bawah 44px (tautan sebaris dalam kalimat tidak dihitung). Isi modal antrean di 375px diukur terpisah (bagian 2), juga tidak ada.
- **Kontrol kerangka aplikasi (sidebar dan bilah atas, di luar `main`) masih di bawah 44px:** 375px: 1 (tombol menu 36x36, pointer halus); 768px: 70 (antrean, admin) dan 42 (modul, dokter). Dengan emulasi sentuh (`pointer: coarse`): 375px 0, 768px 41 (tautan sidebar 26-34px, pencarian 22px, merek 32px). Tidak diperbaiki.
- Tabel antrean menggulir di dalam wadahnya sendiri: lebar isi/wadah 1668/462 (768), 1665/718 (1024), 1665/1053 (1366). **Pada 1366px kolom Aksi dan Detail baru terlihat setelah tabel digulir.**

Sapuan di atas dijalankan sebelum perubahan CSS terakhir yang hanya menyetel `scroll-padding` (tidak mengubah tata letak). Urutan fokus diukur ulang sesudah perubahan itu.

Screenshot: 44 PNG (41 dari sapuan, plus `anatomy-cursor-1366.png`, `modal-consent-375.png`, `identitas-sticky-768.png`). Lebar piksel setiap PNG dibaca dari header IHDR dengan Python: 44/44 sesuai nama, 0 berkas identik. Screenshot sapuan diambil halaman penuh dengan scrollbar disembunyikan (CDP) supaya lebar gambar sama dengan viewport; bilah aksi ponsel yang sticky tampak di tengah gambar halaman penuh karena posisinya mengikuti tinggi viewport.

## 2. Click-through

Antrean diuji sebagai `verif.admin`, modul sebagai DPJP, kecuali disebut lain.

| Kontrol | Hasil yang diamati |
|---|---|
| Tautan sidebar "Poli Spesialis Jantung", 1366px | `/pasien/rajal/?poli=POLI_JANTUNG`, 2 baris, `aria-current="page"` |
| Tautan sidebar lewat menu ponsel, 375px | URL sama, 2 kartu |
| Baris 185: SOAP, Penunjang, Pulang (tabel 1366 dan kartu 375) | Tiap modal terbuka, judul tidak tertutup, di dalam viewport, tertutup dengan Escape |
| Baris 185 dan 196: Lainnya lalu Ranap, Booking, Consent, Konsul (tabel dan kartu) | Sama: semua modal terbuka dan tertutup; di 375px tidak ada kontrol modal < 44px |
| Baris 196: 01 Registrasi, 02 SOAP, 07 Penunjang, 10 Disposisi | `asesmen-poli/?step=1/2/7/10`, status 200 |
| Detail: longitudinal (196), rekam medis (185), nama pasien | 200 |
| Cetak Gelang (185 dan 196) | 200, No. RM yang tercetak sama dengan No. RM baris |
| Cetak SKDP | 200 |
| Cetak SEP (185, belum ada nomor SEP) | 409 dengan teks "SEP belum diterbitkan untuk kunjungan ini..." (perilaku server) |
| Menu Lainnya dengan keyboard (sebelum perbaikan CSS) | Enter membuka, Escape menutup, fokus kembali ke tombol |
| Status antrean dari kartu 375px (196) | `DIPANGGIL` menjadi `SEDANG_DILAYANI`, pesan "Status Antrean ANK-001 (Rizky Pratama) diubah ke Sedang Dilayani."; halaman kembali ke `/pasien/rajal/` tanpa filter poli (perilaku view lama) |
| DPJP dari kartu 375px (198) | Diganti ke dr. Ratna Sari Dewi lalu dikembalikan; nama di kartu dan pesan sukses mengikuti |
| Mode Lapis L12, L1, L12 (langkah 3) | L1: fieldset tersembunyi, ringkasan tampil berlabel, URL `lapis=1`; L12: fieldset kembali, ringkasan tersembunyi |
| Persistensi mode | Setelah L1, tautan rail ke langkah 6 membawa `lapis=L1`, halaman terbuka dalam L1 |
| Ringkasan kelompok kardio | "Derajat murmur: 2/6; Tekanan vena jugularis (JVP): Tidak Meningkat (5 + 0 s.d. 2 cmH2O)", sama dari JS dan dari server |
| Pemilih langkah 375px | Klik buka/tutup; Enter membuka; Tab ke tautan dengan outline; Escape menutup dan fokus ke tombol pemilih; Space membuka; tautan berpindah langkah |
| "Langkah berikutnya" 375px | Dari langkah 6 ke langkah 7, mode Lapis ikut |
| Simpan langkah 4 dengan 36.6 dan 60.5 | Payload `ttv_suhu: 36.6`, `berat_badan: 60.5`, 200 "Tersimpan"; muat ulang tetap 36.6 dan 60.5; `checkValidity()` true. Chrome menampilkan angka dengan koma sesuai locale peramban |
| Nilai turunan | Saat diketik: "dihitung ulang setelah langkah disimpan"; sesudah simpan: MAP 97,3 mmHg, selisih "+2,5 kg dibanding 58 kg pada 06/11/2026", IMT 22,22 |
| PQRST | NRS 5 tampil; NRS 2 dan kosong tersembunyi, teks tetap; mengetik "10" tampil lagi dengan teks utuh |
| Red flag, tombol "Transfer ke IGD" | **403** untuk DPJP demo dan untuk `verif.perawat`. Tidak diperbaiki (lihat bagian 4) |
| Tab anatomi Jantung / Ekstremitas | Gambar berganti |
| Zoom | 1.5x, 2x, 3x, 2x, 1x (lebar gambar 480, 640, 960, 640, 320px) |
| Penanda dengan mouse, Enter pada label | Penanda bertambah; 0 permintaan simpan langkah terkirim |
| Penanda dengan keyboard | Kursor silang terlihat, bergeser +32/-51px, posisi diumumkan; Enter, ketik label, Enter menambah; fokus kembali ke gambar; Escape membatalkan |
| Penanda lama FRONT (lewat JSON) | Ada di daftar "Tubuh depan (diagram tubuh lama)", tanpa titik di diagram jantung |
| Klik titik penanda | Baris disorot dan difokuskan, jumlah penanda tetap |
| "Hapus" pada daftar dari server | Menghapus (4 menjadi 3), fokus ke tombol Hapus berikutnya, tersimpan setelah muat ulang |
| Peringatan belum disimpan, navigasi nyata | Dialog `beforeunload` muncul; Batal: tetap di halaman, nilai utuh; setelah simpan, navigasi tanpa dialog |
| Peringatan, kasus tepi (event sintetis) | Muat dan ganti Lapis: tidak memperingatkan; mengetik: ya; sesudah simpan: tidak; diubah saat simpan berjalan: ya; simpan gagal (400): ya; label penanda belum ditambahkan: ya, dibatalkan: tidak; ganti metode input langkah 9: ya |
| Tandatangani saat ada perubahan | Ditahan: "Ada isian langkah yang belum disimpan. Simpan langkah lebih dulu." |
| Tab dan Shift+Tab langkah 4 (1366, 1024, 768, 375; reduced motion) | 89/89/89/31 perhentian Tab, 18 di formulir; 0 tanpa indikator fokus; 0 elemen formulir tertutup header atau bilah sticky |
| FINAL (197, langkah 4 dan 6), DPJP | Banner final; semua isian nonaktif; tanpa tombol Simpan, Hapus, atau formulir penanda; klik gambar tidak membuka apa pun; zoom dan Lapis tetap jalan; 0 POST |
| VIEWER (admin, 196 langkah 3 dan 6) | Semua isian nonaktif, tanpa Simpan, titik penanda nonaktif, 0 POST |
| Nama panjang 375px | Antrean dan modul tanpa overflow; pemilih langkah 44px dapat dibuka; tombol Simpan ada di viewport pertama; header identitas setinggi 224px (rencana menyebut dua baris ringkas) |
| Kanvas tanda tangan | Goresan mouse tergambar. Tidak bisa dioperasikan dengan keyboard |

Galat konsol: 0 pada sapuan. Yang muncul saat click-through hanya yang disengaja (403 IGD, 400 simpan nilai tidak valid) dan 404 `favicon.ico`.

Click-through baris antrean sampai FINAL/VIEWER dijalankan sebelum dua perubahan CSS terakhir (posisi bilah atas dan `scroll-padding`); sapuan tata letak dan urutan fokus diulang sesudahnya.

**Tidak diperiksa:** pengiriman formulir di modal antrean (SOAP, order, pulang, ranap, booking, consent, konsul); tombol pada banner dan modal nilai kritis; tambah diagnosis; baris resep, simpan dan kirim resep, pintasan GDMT; simpan/tanda tangan/verifikasi CPPT; tambah dan batalkan tindakan; unggah lampiran; unduh PDF edukasi dan EP; tanda tangan medis dan finalisasi (jalur berhasil); addendum; tautan sidebar poli lain; Firefox, Safari, dan perangkat fisik.

## 3. Cacat yang ditemukan di peramban dan sudah diperbaiki

1. Antrean 768px ke atas melebar sampai 1887px: teks `.visually-hidden` di tabel bergulir memperlebar dokumen (regresi dari perbaikan C1 pada putaran ini).
2. "Cetak Gelang Identitas" mengirim pk pasien ke route yang membaca pk kunjungan: mencetak gelang kunjungan lain atau 404 (sudah ada di `master`).
3. Header identitas tertutup bilah atas aplikasi begitu digulir (768px ke atas).
4. Strip langkah tablet tidak pernah menggulir ke langkah aktif.
5. Langkah 8 sampai 10 tanpa gaya; kanvas tanda tangan meluber di 375px dan tak berbingkai.
6. Kotak centang selebar isian teks; legend fieldset mengisi sel grid; input sebaris meregang.
7. Kolom DPJP menyusut menjadi "DP...".
8. Escape pada pemilih langkah meninggalkan fokus pada tautan tersembunyi; fokus tertutup bilah sticky.
9. Label alert nyeri memuat `>=` dan em dash.

## 4. Delivery Gate antislop (mode during)

**Hasil: gate belum bersih.** Butir FAIL ditulis apa adanya.

### Blok 1: Hard Gate

| Aturan | Status | Bukti |
|---|---|---|
| R-02 em dash | **FAIL** (di luar halaman yang diubah) | HTML 10 langkah modul, kunjungan 197, mode Lapis 1, tiga antrean, dan longitudinal: 0. Halaman Pendaftaran: 67 (halaman lama; branch hanya mengubah opsi penjamin dan komentar). String server yang dapat muncul bila ada datanya: label CPPT `S — Subjektif` dan akhiran "hasil belum diinterpretasi" di `professional_presentation.py` (dipakai juga IGD), `gdmt.adjustment_note` (terkunci oleh uji lama) |
| R-03 mobile | **FAIL** (kerangka aplikasi) | Overflow: 0 pada 53 pengukuran. Target sentuh konten: 0 di bawah 44px. Sidebar dan bilah atas pada 768px di bawah 44px |
| R-17 angka | PASS | Selisih BB berasal dari revisi final kunjungan 197; hitungan antrean dari queryset. Data uji ada hanya di salinan DB dan berlabel uji |
| R-18 testimoni | PASS | Tidak ada |
| R-23 aset | PASS | Diagram berlabel "Diagram skematik, bukan gambar radiologis"; tidak ada logo atau foto baru |
| R-24 navigasi | tidak diperiksa (selain tautan Poli Spesialis Jantung, yang berfungsi) | Bagian 2 |
| R-25 kontras | tidak diperiksa | Rasio kontras tidak diukur |
| R-26 kontrol mati | **FAIL** | "Transfer ke IGD" 403 bagi DPJP dan perawat poli. Tautan pratinjau regulasi `href="#"` di panel Langkah 9 (kode lama, tidak tampil pada data uji, tidak diuji) |
| R-27 state | tidak diperiksa penuh | Diamati: kosong (anatomi, diagnosis, CPPT, tindakan, lampiran), galat simpan. Tabel baris resep kosong hanya menampilkan judul kolom. Antrean kosong hanya diuji Django. State memuat tidak diamati |
| R-28 FAQ | PASS | Tidak ada FAQ |
| R-32 keyboard | **FAIL** | Kanvas tanda tangan CPPT hanya bisa dengan penunjuk. Yang diperiksa dan lulus: Tab langkah 4, pemilih langkah, menu Lainnya, Escape modal, diagram anatomi |
| R-33 patch skrip | **FAIL menurut bunyi aturan (cara menyunting)** | Sebagian suntingan diterapkan dengan skrip penggantian teks sekali pakai dari scratchpad. Tidak ada skrip patch di repo atau saat runtime; hasilnya kode sumber biasa |
| R-34 tema | PASS | Tidak ada toggle tema |
| R-35 verifikasi | tidak diperiksa penuh | Yang diklik ada di bagian 2; daftar yang belum diklik ada di bawahnya |
| R-36 klaim | PASS | Tidak ada klaim ditambahkan |
| R-37 arahan | PASS | `DESIGN.md` dan Design Read di rencana |
| R-38 konten nyata | PASS | Semua teks data dari basis data atau skema |
| R-39 semantik | tidak diperiksa penuh | Diketahui: label modal antrean terhubung ke kontrolnya, select status dan DPJP bernama (uji Django). `cursor: pointer` dan nama aksesibel seluruh kontrol tidak diaudit |
| R-40 performa | tidak diperiksa penuh | Dua gambar anatomi punya `width`/`height`. Tidak ada angka performa yang dilaporkan |

### Blok 2: Purpose-Gate

| Aturan | Status | Bukti |
|---|---|---|
| R-01 gradien/glow | PASS | `poli.css` tidak memuat `gradient` |
| R-04 ikon | PASS dengan catatan | Bootstrap Icons bermakna (alergi, red flag, nilai kritis). Emoji pada opsi status antrean dan banner kritis berasal dari kode lama |
| R-06 tipografi | PASS | IBM Plex Sans dan Mono, alasan di `DESIGN.md` |
| R-07 latar berpola | PASS | Tidak ada pada screenshot |
| R-08 panah | PASS dengan catatan | Tidak ada panah baru; banner kritis lama memakai ikon panah |
| R-09 badge | PASS | Badge hanya untuk status nyata |
| R-10 glass | PASS | Tidak ada |
| R-12 bayangan | PASS dengan catatan | `shadow-sm` Bootstrap pada kartu antrean (markup lama), berbeda dari "elevasi datar" di `DESIGN.md` |
| R-13 glow | PASS | Tidak ada |
| R-14 kartu seragam | PASS | Kartu antrean adalah baris data |
| R-19 animasi | PASS | Hanya transisi zoom 120ms dan transisi Bootstrap; zoom dimatikan pada reduced motion (aturan CSS, tidak diamati) |
| R-22 ilustrasi | PASS | Skema jantung dan ekstremitas terkait langsung dengan Langkah 6 |

### Blok 3: Liveliness

| Butir | Jawaban | Bukti |
|---|---|---|
| Dial dinyatakan | ya | ENERGY 1 / RHYTHM 2 / MOTION 1 di rencana |
| Sesuai dial | ya | Tanpa gradien; gerak minimal |
| Satu fokus per layar | ya (penilaian visual) | Formulir langkah dominan; di antrean, banner nilai kritis (lama) lebih menonjol daripada tabel |
| Ruang kosong struktural | ya (penilaian visual) | Screenshot |
| Satu aksen | ya | Indigo untuk aksi utama dan langkah aktif |
| Motif identitas | ya dengan catatan | Nomor langkah mono di rail, strip, judul, dan tombol antrean; kotak 24px yang disebut rencana tidak ada |
| Design Read | ya | Di rencana |

### Blok 4: Craftsmanship dan Quality Locks

| Butir | Status | Bukti |
|---|---|---|
| C-1 niat | PASS | Tabel alasan keputusan di rencana |
| C-2 fungsi | **FAIL** | "Transfer ke IGD" 403 |
| C-3 konten | PASS | Tidak ada bagian templat |
| C-4 ketahanan | **FAIL** | Target sentuh kerangka aplikasi 768px; kanvas tanpa jalur keyboard |
| C-5 bukti | PASS | Tidak ada klaim karangan |
| R-05 tata letak | PASS | Lembar kerja klinis, bukan templat landing |
| R-11 radius | PASS dengan catatan | Pill filter poli beradius 999px, berbeda dari `DESIGN.md` |
| R-15 CTA | PASS | "Simpan langkah 4", "Langkah berikutnya", "Tetapkan", "Daftarkan pasien" |
| R-16 buzzword | PASS | Tidak ada tambahan |
| R-20 identitas | tidak diperiksa | |
| R-21 mode gelap | PASS | Tidak dipaksakan |
| R-29 palet | PASS | 0 warna hex di `poli.css`, template antrean/modul, dan JS poli |
| R-30 tiruan | tidak diperiksa | |
| R-31 alasan | PASS | Tabel keputusan di rencana |

## 5. Regresi

`PYTHONUTF8=1 python manage.py test` pada commit kode terakhir `e027a21`, selesai 28-11-2026 pukul 16.19:

**3243 tes dalam 1344,9 detik: 3224 lulus, 6 gagal, 4 error, 9 dilewati.**

Kesepuluh kegagalan direproduksi pada worktree `master` bersih (`142a870`, dibuat di scratchpad lalu dihapus) dengan `python manage.py test klinis.tests.test_sync_tindakan pasien.tests_asesmen_tindakan_save pasien.tests_wireframe_integration`: 20 tes, 6 gagal, 4 error. Nama tes dan baris galat terakhirnya sama persis di kedua ref.

| Modul | Gagal + error | Galat (sama di `master` dan branch) |
|---|---|---|
| `klinis.tests.test_sync_tindakan.SyncBillingTindakanTest` | 2 + 2 | `BillingItem.DoesNotExist`; `0 != 2`; `0 != 1` |
| `pasien.tests_asesmen_tindakan_save.SimpanTindakanTest` | 3 + 2 | `BillingItem.DoesNotExist`; `0 != 2`; `0 != 1` |
| `pasien.tests_wireframe_integration` (`test_simpan_asesmen_terintegrasi_dokter_dan_perawat`) | 1 + 0 | `0 != 3` |

Tidak ada kegagalan lain, termasuk seluruh modul `pasien.tests_igd_*`.
