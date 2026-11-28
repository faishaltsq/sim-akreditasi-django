# Bukti Task 8: gerbang regresi v2.2, browser, dan antislop

Branch `feat/poli-jantung-v22`. Server bukti: `POLI_JANTUNG_WORKFLOW_ENABLED=true python manage.py runserver 127.0.0.1:8913`.
Akun: `demo.dokter.bima-sakti-perdana` (DPJP episode 196), kunjungan `196` (REG-APM-20261120084239-10E5, unit POLI-JANTUNG).

## 1. Lebar halaman terukur: 50/50 tanpa scroll horizontal

`document.documentElement.scrollWidth - innerWidth`, diukur di browser sungguhan tanpa cache.
Cakupan: 10 langkah modul + antrean + dua mode Lapis, pada 375/768/1024/1366 px.

| Halaman | 375 | 768 | 1024 | 1366 |
|---|---|---|---|---|
| Antrean `?poli=POLI_JANTUNG` | 0 | 0 | 0 | 0 |
| Langkah 1 | 0 | 0 | 0 | 0 |
| Langkah 2 | 0 | 0 | 0 | 0 |
| Langkah 3 | 0 | 0 | 0 | 0 |
| Langkah 4 | 0 | 0 | 0 | 0 |
| Langkah 5 | 0 | 0 | 0 | 0 |
| Langkah 6 | 0 | 0 | 0 | 0 |
| Langkah 7 | 0 | 0 | 0 | 0 |
| Langkah 8 | 0 | 0 | 0 | 0 |
| Langkah 9 | 0 | 0 | 0 | 0 |
| Langkah 10 | 0 | 0 | 0 | 0 |
| Langkah 1, mode Lapis 1 | 0 | 0 | 0 | 0 |
| Langkah 3, mode Lapis 1 | 0 | 0 | 0 | 0 |

Nilai negatif (mis. -10) berarti halaman lebih sempit dari viewport karena scrollbar, bukan overflow.
52 kombinasi halaman x lebar: **52/52 tanpa overflow**. Screenshot: 52 berkas PNG. Angka mentah: `measurements.json`.

Empat cacat tata letak ditemukan lewat pengukuran ini dan diperbaiki:
1. Strip langkah `grid-auto-columns: max-content` tanpa wadah `overflow` mendorong halaman 181px pada 768-1199px.
2. `<fieldset>` sebagai grid item memakai `min-inline-size: min-content`, sehingga `.pj-grid` di dalamnya menyusut ke lebar konten dan melebarkan halaman.
3. Header identitas duduk di dalam grid 3 kolom sehingga `pj-main` jatuh ke kolom 300px.
4. **Strip langkah memperlebar dokumen 457px pada 768-1024px.** Teks `.visually-hidden` di dalam item yang di-scroll berposisi absolut dan tidak terkurung wadah scroll. Diperbaiki dengan `position: relative` pada `.pj-steps-strip`. Cacat ini hanya muncul setelah langkah 3 punya cukup banyak isian, dan tertangkap karena sapuan lebar diperluas ke seluruh 10 langkah.

## 2. Click-through tercatat

| Kontrol | Hasil |
|---|---|
| Login `demo.dokter.bima-sakti-perdana` | 200, mendarat di `/control/` |
| Tautan sidebar "Poli Spesialis Jantung" | membuka `/pasien/rajal/?poli=POLI_JANTUNG`, 1 baris pasien |
| Toggle "Lapis 1" | fieldset `[data-poli-layer="2"]` menjadi `hidden=true`, `aria-pressed` berpindah |
| Toggle "Lapis 1 + 2" | fieldset terbuka lagi, tidak ada nilai yang hilang |
| Ringkasan Lapis 2 di mode Lapis 1 | "Lapis 2 sudah terisi / Riwayat penyakit jantung sebelumnya: Tidak Ada / Status merokok: Perokok Aktif" |
| Zoom "Perbesar" | label `1x` menjadi `1.5x` |
| Tab "Ekstremitas kanan-kiri" | gambar JANTUNG `hidden`, gambar EKSTREMITAS tampil |
| Klik diagram jantung | form penanda terbuka, koordinat 0.45 / 0.5483 |
| Simpan penanda | pin nomor 1 muncul, JSON terisi `[{"side":"JANTUNG",...}]` |
| Simpan langkah 6 | `Tersimpan. Versi 4.` |
| Simpan langkah 3 (multiselect + select Lapis 2) | `Tersimpan. Versi 5.` |
| Muat ulang langkah 6 | pin 1 dan baris daftar bertahan |
| Kartu ponsel 375px | tabel `display:none`, kartu tampil, 4 tombol aksi bernomor |
| Pemilih langkah 375px | "06 Pemeriksaan Fisik · Langkah 6 dari 10" |

## 3. Tiga bug nyata ditemukan saat click-through dan diperbaiki

1. **CSRF tidak pernah terkirim.** `config/settings.py` menyetel `CSRF_COOKIE_HTTPONLY = True`, tetapi `poli-workflow.js`, `poli-prescription.js`, `poli-cppt.js`, dan `main.js` membaca token dari `document.cookie`. Setiap simpan AJAX modul poli gagal 403. Keempat berkas kini membaca `input[name="csrfmiddlewaretoken"]`.
2. **`collectFields` mengirim token CSRF sebagai isian langkah**, sehingga server menolak seluruh payload dengan `Field tidak dimiliki langkah ini`.
3. **Input penanda kehilangan `data-poli-json`**, sehingga JSON terkirim sebagai string dan validasi `markers` menolak.

## 4. Regresi

| Suite | Hasil |
|---|---|
| `pasien.tests_poli_v22` | 45 OK |
| `pasien.tests_poli_v22 + tests_poli_workflow + tests_poli_rbac + tests_poli_layer1 + tests_poli_layer2` | 181 OK |
| poli suite penuh (12 modul, sebelum Task 7) | 306 OK |
| `tests_poli_v22 + tests_poli_workflow + tests_poli_dashboard_f8` | 110 OK |
| `+ tests_igd_physical_exam`, `tests_igd_workflow`, `tests_poli_langkah9_f6` | 158 OK |
| `tests_poli_v22 + tests_penunjang_f4 + tests_pendaftaran_integrasi + tests_poli_flag` | 111 OK |
| `manage.py check` / `makemigrations --check --dry-run` | 0 isu / tidak ada perubahan tertunda |

### Kegagalan regresi penuh di `master`: pre-existing, dibuktikan

Dijalankan pada worktree `master` bersih (`git worktree add ../_probe_master master`):

| Tes | master | branch ini |
|---|---|---|
| `pasien.tests_asesmen_tindakan_save` (5 tes) | 3 fail + 2 error | sama |
| `klinis.tests.test_sync_tindakan` (3 tes) | fail | sama |
| `pasien.tests_wireframe_integration.test_simpan_asesmen_terintegrasi_dokter_dan_perawat` | fail | sama |

Penyebab bersama: `BillingItem.objects.filter(sumber='ASESMEN')` menghasilkan 0 baris pada kedua ref. Tidak ada berkas billing/tindakan yang disentuh branch ini.

Satu kegagalan bukan pre-existing: `test_identity_column_is_sticky` mengunci markup lama `class="poli-ident-col"` dan `<style>` inline yang sengaja dipindahkan Task 7. Tes diperbarui membaca `.pj-sticky` dari `static/css/poli.css`.

## 5. Delivery Gate antislop

| Blok | Kriteria | Hasil |
|---|---|---|
| 1. Salinan | Tidak ada em dash di teks UI modul dan antrean | PASS: 0 pada 10 berkas |
| 2. Warna | Tidak ada hex baru di template/JS modul, hanya token `DESIGN.md` | PASS: 0 hex (kecocokan `#10003` adalah entitas `&#10003;`, bukan warna) |
| 3. Struktur | Tidak ada `<style>` inline di modul dan antrean; gaya di `static/css/poli.css` | PASS: 0 `<style>` di 8 berkas |
| 4. Data | Tidak ada angka, nama, atau status karangan | PASS: delta BB menulis "Kunjungan jantung pertama, belum ada pembanding" saat tak ada revisi; ringkasan Lapis 2 hanya merender nilai tersimpan |

## 6. Aset statis untuk Vercel

`staticfiles/` di-commit ulang setelah `collectstatic`: 8 berkas baru (`css/poli.css`, `img/poli/*.svg`, `js/poli-anatomy.js`, `js/poli-*.js` yang berubah) plus versi ber-hash dan `.gz`. Tanpa langkah ini build Vercel tidak menyajikan berkas modul.
