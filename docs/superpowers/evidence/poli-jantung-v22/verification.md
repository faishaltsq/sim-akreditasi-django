# Bukti Task 8: gerbang regresi v2.2, browser, dan antislop

Branch `feat/poli-jantung-v22`. Server bukti: `POLI_JANTUNG_WORKFLOW_ENABLED=true python manage.py runserver 127.0.0.1:8913`.
Akun: `demo.dokter.bima-sakti-perdana` (DPJP episode 196), kunjungan `196` (REG-APM-20261120084239-10E5, unit POLI-JANTUNG).

## 1. Lebar halaman terukur (tidak ada scroll horizontal)

`document.documentElement.scrollWidth - innerWidth` per halaman, diukur di browser sungguhan tanpa cache.

| Halaman | 375 | 768 | 1024 | 1200 | 1366 |
|---|---|---|---|---|---|
| Antrean `?poli=POLI_JANTUNG` | 0 | 0 | 0 | 0 | 0 |
| Modul langkah 1 | 0 | 0 | 0 | 0 | 0 |
| Modul langkah 4 | 0 | 0 | 0 | 0 | 0 |
| Modul langkah 6 | 0 | 0 | 0 | 0 | 0 |
| Modul langkah 9 | 0 | 0 | 0 | 0 | 0 |
| Modul langkah 10 | 0 | 0 | 0 | 0 | 0 |

30 kombinasi halaman x lebar: 30/30 tanpa overflow. Screenshot 24 berkas, angka mentah di `measurements.json`.

Tiga cacat tata letak ditemukan lewat pengukuran dan diperbaiki:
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
| Zoom "Perbesar" | label `1x` menjadi `1.5x` |
| Tab "Ekstremitas kanan-kiri" | gambar JANTUNG `hidden`, gambar EKSTREMITAS tampil |
| Klik diagram jantung | form penanda terbuka, koordinat 0.45 / 0.5483 |
| Simpan penanda | pin nomor 1 muncul, JSON terisi `[{"side":"JANTUNG",...}]` |
| Simpan langkah 6 | `Tersimpan. Versi 4.`, 200 dari `/langkah/6/draft/` |
| Muat ulang langkah 6 | pin 1 dan baris daftar bertahan |
| Kartu ponsel 375px | tabel `display:none`, kartu tampil, 4 tombol aksi bernomor |
| Pemilih langkah 375px | "06 Pemeriksaan Fisik · Langkah 6 dari 10" |

## 3. Tiga bug nyata ditemukan saat click-through dan diperbaiki

1. **CSRF tidak pernah terkirim.** `config/settings.py` menyetel `CSRF_COOKIE_HTTPONLY = True`, tetapi `poli-workflow.js`, `poli-prescription.js`, `poli-cppt.js`, dan `main.js` membaca token dari `document.cookie`. Akibatnya setiap simpan AJAX modul poli gagal 403. Keempat berkas kini membaca `input[name="csrfmiddlewaretoken"]`.
2. **`collectFields` mengirim token CSRF sebagai isian langkah**, sehingga server menolak seluruh payload dengan `Field tidak dimiliki langkah ini`.
3. **Input penanda kehilangan `data-poli-json`**, sehingga JSON terkirim sebagai string dan validasi `markers` menolak.

## 4. Regresi

| Suite | Hasil |
|---|---|
| `pasien.tests_poli_v22` | 31 OK |
| poli suite penuh (workflow, layer1, layer2, langkah8/9/10, admin_viewer, rbac, flag, dashboard_f8, routing, dpjp) | 306 OK |
| `pasien.tests_poli_v22 + tests_poli_workflow + tests_poli_dashboard_f8` (setelah pembersihan token) | 110 OK |
| `+ tests_igd_physical_exam`, `tests_igd_workflow`, `tests_poli_langkah9_f6` | 158 OK |
| regresi penuh `pasien klinis akreditasi` | 2234 tes dijalankan, 7 fail + 4 error + 9 skip |

### Kegagalan regresi penuh: semuanya pre-existing di `master`

Dibuktikan dengan menjalankan tes yang sama pada worktree `master` bersih (`git worktree add ../_probe_master master`):

| Tes | master | branch ini |
|---|---|---|
| `pasien.tests_asesmen_tindakan_save` (5) | 3 fail + 2 error | sama |
| `klinis.tests.test_sync_tindakan` (3) | fail | sama |
| `pasien.tests_wireframe_integration.test_simpan_asesmen_terintegrasi_dokter_dan_perawat` | fail | sama |

Penyebabnya `BillingItem.objects.filter(sumber='ASESMEN')` menghasilkan 0 baris: alur simpan asesmen tindakan tidak membuat baris billing pada kedua ref. Tidak ada berkas billing/tindakan yang disentuh branch ini (`git diff --name-only master...HEAD` tidak memuat `asesmen_tindakan.py`, `klinis/services/`, atau `professional_billing.py`).

Satu kegagalan lain, `test_identity_column_is_sticky`, **bukan** pre-existing: tes itu mengunci markup lama `class="poli-ident-col"` dan `<style>` inline yang sengaja dipindahkan Task 7. Tes diperbarui membaca `.pj-sticky` dari `static/css/poli.css`.

## 5. Delivery Gate antislop

| Blok | Kriteria | Hasil |
|---|---|---|
| 1. Salinan | Tidak ada em dash di teks UI modul dan antrean | PASS: 0 pada 10 berkas |
| 2. Warna | Tidak ada hex baru di template/JS modul, hanya token `DESIGN.md` | PASS: 0 hex (satu-satunya kecocokan `#10003` adalah entitas `&#10003;`, bukan warna) |
| 3. Struktur | Tidak ada `<style>` inline di modul dan antrean; gaya di `static/css/poli.css` | PASS: 0 `<style>` di 8 berkas |
| 4. Data | Tidak ada angka, nama, atau status karangan; semua dari ORM atau skema | PASS: delta BB menampilkan "Kunjungan jantung pertama, belum ada pembanding" saat tidak ada revisi; ringkasan hanya merender nilai yang ada |
