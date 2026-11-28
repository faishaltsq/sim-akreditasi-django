# Bukti Task 8: gerbang regresi v2.2, browser, dan antislop

Branch `feat/poli-jantung-v22`. Server bukti: `POLI_JANTUNG_WORKFLOW_ENABLED=true python manage.py runserver 127.0.0.1:8913`.
Akun: `demo.dokter.bima-sakti-perdana` (DPJP episode 196), kunjungan `196` (REG-APM-20261120084239-10E5, unit POLI-JANTUNG).

## 1. Lebar halaman terukur (tidak ada scroll horizontal)

`document.documentElement.scrollWidth - innerWidth` per halaman. Diukur di browser sungguhan, CSS tanpa cache.

| Halaman | 375 | 768 | 1024 | 1200 | 1366 |
|---|---|---|---|---|---|
| Antrean `?poli=POLI_JANTUNG` | 0 | 0 | 0 | 0 | 0 |
| Modul langkah 1 | 0 | 0 | 0 | 0 | 0 |
| Modul langkah 4 | 0 | 0 | 0 | 0 | 0 |
| Modul langkah 6 | 0 | 0 | 0 | 0 | 0 |
| Modul langkah 9 | 0 | 0 | 0 | 0 | 0 |
| Modul langkah 10 | 0 | 0 | 0 | 0 | 0 |

30 kombinasi halaman x lebar: 30/30 tanpa overflow. Screenshot: `*.png` (24 berkas), angka mentah: `measurements.json`.

Tiga cacat tata letak ditemukan lewat pengukuran ini dan sudah diperbaiki:
1. Strip langkah `grid-auto-columns: max-content` tanpa wadah `overflow` mendorong halaman 181px pada 768-1199px.
2. `<fieldset>` sebagai grid item memakai `min-inline-size: min-content`, sehingga `.pj-grid` di dalamnya menyusut ke lebar konten dan melebarkan halaman. Diperbaiki dengan `min-inline-size: 0` + `.pj-grid { width: 100% }`.
3. Header identitas duduk di dalam grid 3 kolom sehingga `pj-main` jatuh ke kolom 300px. Diperbaiki dengan `grid-column: 1 / -1` untuk header dan penempatan kolom eksplisit untuk rail/main/panel.

## 2. Click-through tercatat

| Kontrol | Hasil |
|---|---|
| Login `demo.dokter.bima-sakti-perdana` | 200, mendarat di `/control/` |
| Tautan sidebar "Poli Spesialis Jantung" | membuka `/pasien/rajal/?poli=POLI_JANTUNG`, 1 baris pasien |
| Toggle "Lapis 1" | fieldset `[data-poli-layer="2"]` menjadi `hidden=true`, `aria-pressed` berpindah |
| Toggle "Lapis 1 + 2" | fieldset terbuka lagi, tidak ada nilai yang hilang |
| Zoom "Perbesar" | label berubah `1x` menjadi `1.5x` |
| Tab "Ekstremitas kanan-kiri" | gambar JANTUNG `hidden`, gambar EKSTREMITAS tampil |
| Klik diagram jantung | form penanda terbuka, koordinat 0.45 / 0.5483 |
| Simpan penanda | pin nomor 1 muncul, JSON terisi `[{"side":"JANTUNG",...}]` |
| Simpan langkah 6 | `Tersimpan. Versi 4.`, 200 dari `/langkah/6/draft/` |
| Muat ulang langkah 6 | pin 1, baris daftar "MURMUR Murmur sistolik apeks JANTUNG Hapus" bertahan |

## 3. Dua bug nyata yang ditemukan saat click-through dan sudah diperbaiki

1. **CSRF tidak pernah terkirim.** `config/settings.py` menyetel `CSRF_COOKIE_HTTPONLY = True`, tetapi `poli-workflow.js`, `poli-prescription.js`, `poli-cppt.js`, dan `main.js` membaca token dari `document.cookie`. Akibatnya setiap simpan AJAX di modul ini gagal 403 "Token keamanan (CSRF) tidak valid". Keempat berkas kini membaca `input[name="csrfmiddlewaretoken"]` yang dirender
   `{% csrf_token %}`.
2. **`collectFields` mengirim token CSRF sebagai isian langkah.** Payload memuat `csrfmiddlewaretoken`, sehingga `_save_rajal_step` menolak seluruh langkah dengan `Field tidak dimiliki langkah ini`. Kunci itu sekarang dilewati.
3. **Input penanda kehilangan `data-poli-json`.** Tanpa atribut itu, kolektor mengirim JSON penanda sebagai string dan validasi `markers` menolak. Atribut dipasang pada input tersembunyi.

## 4. Regresi

Lihat `regression.txt` untuk keluaran mentah.
