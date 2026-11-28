# Poli Spesialis Jantung v2.2: Menu Baru, Penyelarasan Spesifikasi, dan Remake UI/UX

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking. Setiap task yang menyentuh template juga wajib membaca `C:\Users\cubeb\.claude\skills\antislop\SKILL.md` (mode: during, preferensi global) dan `DESIGN.md`.

**Goal:** Menu "Poli Spesialis Jantung" menggantikan aksi klinis lama di dasbor rawat jalan, modul 10 langkah diselaraskan dengan dokumen v2.2, dan seluruh layar modul + antrean dirancang ulang agar rapi di ponsel, tablet, dan desktop.

**Architecture:** Mesin alur, skema `RAJAL_JANTUNG_STEPS`, dan view yang sudah ada (F0 sampai F8) tetap dipakai. Plan ini hanya (1) membetulkan pintu masuk menu dan flag rilis, (2) menambah/menyesuaikan field skema yang belum sama dengan v2.2, (3) mengganti lapisan presentasi `poli_workflow.html` dan `rajal_dashboard.html` dengan stylesheet modul tersendiri berbasis token `DESIGN.md`. Tidak ada model alur baru, tidak ada pengubahan perilaku IGD.

**Tech Stack:** Django 6.1.2, Python 3.12, Bootstrap 5 (dari `templates/base.html`), JS vanilla di `static/js/`, `python manage.py test` (tanpa pytest), Playwright MCP untuk bukti browser.

**Spec:** `C:/Users/cubeb/Downloads/Modul_RME_Polispesialis_Jantung_ARIMA_v2.2_Final.docx` (v2.2). Rujukan pendukung yang tetap berlaku: `docs/plans/2026-11-24-modul-rme-poli-jantung-10-langkah.md` (ADR-1 sampai ADR-16), `docs/plans/2026-11-24-poli-jantung-matriks-spesifikasi.md` (ID `S<n>-L<lapis>-<urut>`), `DESIGN.md`.

---

## 0. Temuan analisis (kondisi 2026-11-28, diukur di server lokal)

| # | Temuan | Bukti |
|---|---|---|
| 1 | Menu sidebar "Poli Jantung" menuju `?poli=Jantung`. `resolve_code('Jantung')` = `None`, jadi view jatuh ke `poliklinik__icontains` dan menampilkan **0 pasien**, padahal pill "Poli Jantung & Pembuluh Darah" di halaman yang sama menghitung **1**. | `templates/includes/sidebar.html:306`, `pasien/views.py:1409-1416` |
| 2 | Aksi lama (modal SOAP, Penunjang, Pulang) masih tampil untuk episode POLI-JANTUNG karena `POLI_JANTUNG_WORKFLOW_ENABLED` default `false`. Saat flag menyala pun, dropdown tetap memuat "SOAP cepat (jalur lama)", "Order penunjang (modal lama)", "Pulang / SKDP (modal lama)". | `config/settings.py:52`, `templates/pasien/rajal_dashboard.html:379-395` |
| 3 | Kolom "Poliklinik" antrean mencetak `kunjungan.poliklinik` mentah (`POLI_ANAK`) untuk episode ber-unit POLI-JANTUNG (kunjungan 196). | screenshot `.playwright-mcp/rajal-jtg-1366.png` |
| 4 | Tabel antrean melebar di 1366 px: kolom Aksi terpotong, tanpa kolom identitas sticky (spec F butir 1). Di 390 px hanya kolom Pasien + No. Antrean terlihat. | `.playwright-mcp/rajal-1366.png`, `rajal-390.png` |
| 5 | Modul 10 langkah: semua field satu kolom selebar 36rem, tanpa pemisah Lapis 1/Lapis 2, tanpa toggle "Mode Tampilan" (wireframe §E). Di ponsel, daftar 10 langkah memenuhi layar pertama sebelum form. | `.playwright-mcp/poli-1366.png`, `poli-390.png` |
| 6 | Panel kanan menampilkan kunci internal "step_3, step_4, ..." kepada pengguna. | `templates/pasien/poli_workflow.html` panel "Belum lengkap" |
| 7 | Penanda anatomi Langkah 6 diisi lewat textarea JSON mentah (placeholder `[{"side":"FRONT",...}]`). Spec meminta diagram jantung + ekstremitas dengan Zoom In/Out. | `templates/pasien/poli_workflow.html:152` |
| 8 | Em dash di salinan UI: 48 di `poli_workflow.html`, 29 di `rajal_dashboard.html`, 6 di `_poli_right_panel.html`, 3 di `rajal_longitudinal.html`, 1 di `_poli_input_toolbar.html` (antislop R-02). | `grep -c "—"` |
| 9 | Selisih v2.1 ke v2.2 hampir seluruhnya notasi (`≤ ≥ → ×`) dan penghapusan ekstra (WA pasien, detail stylus, tindakan manual, hover tarif kamar). Butir fungsional yang **belum** ada di kode: lihat §0b. | diff teks kedua docx |

### 0b. Celah fungsional v2.2 terhadap kode

| ID matriks | Spec v2.2 | Kode hari ini |
|---|---|---|
| S1-L1-05 | Kunjungan Baru, Kontrol Rutin, Konsultasi Antar-Poli, Kunjungan Pasca-Rawat Inap (Kontrol Post-Op/Cath Lab) | `('BARU','LAMA','KONTROL')` |
| S1-L1-07 | + Perusahaan / Kerja Sama | `TIPE_PENJAMIN` hanya UMUM/BPJS/ASURANSI |
| S2-L1-01 | Cara Datang = Jalan Kaki Mandiri / Kursi Roda / Brankar | ada sebagai `mobilitas_datang`; `cara_datang` F1 (SENDIRI/AMBULANS/RUJUKAN) bukan dari spec |
| S3-L2-06 | Dropdown alergi + nama zat + reaksi wajib, badge merah permanen di header & antrean | tidak ada di modul |
| S4-L2 | Delta berat badan terhadap kunjungan sebelumnya | tidak ada |
| S4-L2-03 | NRS ≥ 4 membuka kolom PQRST + rencana evaluasi ulang | hanya label alert |
| S5-L1-01/03 | Risiko jatuh & MST sebagai dropdown kategori | hanya skor angka |
| S6-L1-01 | Keadaan umum dropdown 4 opsi + GCS bila perlu | teks bebas |
| S6-L1-05, S6-L2-03 | Diagram jantung & ekstremitas, Zoom In/Out, penanda + label | textarea JSON |
| Wireframe §E | Mode Tampilan [Lapis 1] [Lapis 1 + 2] | tidak ada |

## 1. Asumsi yang harus dikonfirmasi pengguna

Gambar #1 dan #2 di pesan pengguna tidak terbaca oleh agen perencana. Plan ini memakai tafsiran berikut, berdasarkan baris pembuka docx v2.1 ("Solusi menu ini sebagai pengganti pada aksi klinisnya, antrean di polispesialis masih digunakan"):

- **Lokasi menu baru:** sidebar, grup "Poli Rawat Jalan", menggantikan baris "Poli Jantung" (`sidebar.html:306`) dengan "Poli Spesialis Jantung".
- **Menu lama yang diganti:** tombol aksi SOAP / Penunjang / Pulang (modal) di baris antrean. Antrean tetap.

Bila pengguna menunjuk lokasi lain, hanya Task 1 yang berubah.

## Global Constraints

- Bahasa UI Indonesia. **Tidak ada em dash (`—`) di teks UI** yang disentuh plan ini; pakai koma, titik dua, titik tengah `·`, atau tanda kurung. Placeholder select "— Pilih —" menjadi "Pilih".
- Notasi klinis v2.2: `≤ ≥ → × ±` dan `°C`, `mmHg`, `bpm`, `x/menit`, `%`, `kg/m²`. Tidak ada `<=`, `>=`, `->` di label.
- Token warna, tipografi, radius, spasi hanya dari `DESIGN.md` / `static/css/style.css :root` (`--ink-*`, `--canvas`, `--line*`, `--accent*`, `--success*`, `--warning*`, `--danger*`). Tidak ada hex baru di template.
- IBM Plex Sans untuk teks, IBM Plex Mono untuk No. RM, No. Kunjungan, angka TTV, MAP, IMT, skor, timestamp, kode ICD/EP.
- Radius: 4px badge, 6px kontrol, 8px tombol, 10px panel. Elevasi datar; bayangan hanya untuk dropdown, modal, toast, drawer.
- Tap target ≥ 44px di < 992px. Tidak ada scroll horizontal halaman di 375, 768, 1024, 1366 px (tabel boleh scroll di dalam wadahnya sendiri, dengan kolom identitas sticky).
- Fokus terlihat (`:focus-visible` outline 2px `--accent`), semua kontrol bisa dioperasikan keyboard, `prefers-reduced-motion` dihormati.
- Perilaku IGD tidak berubah: `pasien.tests_igd_*` hijau tanpa mengubah ekspektasi.
- Tidak ada angka, nama, atau status karangan: semua yang dirender berasal dari basis data atau skema (antislop R-17, R-38).
- Kode sub-standar EP tidak di-hardcode (ADR-7). Status FINAL tetap read-only; addendum hanya DPJP (ADR-11).

## Design Read & keputusan desain (antislop R-31, R-37)

> Reading this as: **lembar kerja dokumentasi klinis** untuk perawat poli dan dokter Sp.JP yang mengisi cepat di meja poli dan tablet, dalam bahasa visual "register mutu" ARIMA (`DESIGN.md`), dial **ENERGY 1 / RHYTHM 2 / MOTION 1**.

| Keputusan | Alasan satu baris |
|---|---|
| Header identitas kunjungan sticky (nama, No. RM mono, No. Kunjungan mono, penjamin, DPJP, badge alergi, red flag) | Identifikasi pasien (SKP 1) harus terlihat di setiap langkah tanpa menggulir. |
| Fokus satu per layar: form langkah aktif; panel kanan setengah bobot | `DESIGN.md`: satu elemen fokus per layar. |
| Navigasi langkah: rail kiri ≥ 1200px, strip horizontal scroll 768–1199px, tombol "Langkah 4 dari 10" yang membuka daftar `<details>` < 768px | Di ponsel form harus muncul di layar pertama. |
| Lapis 2 sebagai `<fieldset>` berjudul "Lapis 2: Asesmen mendalam", disembunyikan saat Mode Tampilan "Lapis 1" | Wireframe §E meminta toggle; perawat mengisi Lapis 1 dulu. |
| Grid field 2 kolom ≥ 992px untuk number/select pendek, 1 kolom untuk teks panjang | Mengurangi tinggi halaman TTV dari ±10 baris menjadi ±5. |
| Nilai turunan (MAP, IMT, delta BB, Brinkman) tampil inline tepat di bawah input sumbernya, mono, dengan label status teks | Perawat melihat hasil saat mengetik; status tidak hanya warna. |
| Warna status hanya untuk status (red flag, alergi, nilai kritis, FINAL); aksen indigo hanya untuk aksi + langkah aktif | Palet 2 core + 1 aksen (R-29). |
| Antrean: tabel di ≥ 768px dengan kolom identitas sticky; daftar baris kartu < 768px | Spec F butir 1 + R-03. |
| Hapus banner hero indigo dasbor rawat jalan; judul halaman sudah di header | `DESIGN.md` "What was removed": hero tanpa hierarki. |
| **Motif identitas:** nomor langkah mono dalam kotak 24px (`01`…`10`) yang dipakai di rail, strip, judul langkah, dan tombol aksi antrean ("Buka 02 Skrining") | Satu gestur berulang yang mengikat antrean ke modul. |
| Diagram anatomi: SVG skematik inline, berlabel "Diagram skematik" | Spec meminta gambar; tanpa aset resmi dari RS, dipakai skematik jujur (R-23). Bila RS memberi gambar, ganti file SVG saja. |
| Ikon: Bootstrap Icons yang sudah dimuat, hanya bila memberi makna (alergi `bi-exclamation-octagon`, red flag `bi-heart-pulse`, kritis `bi-droplet-half`) | Tidak ada ikon dekoratif (R-04). |

## Review Focus

1. **Draft lama dengan kode yang sudah tidak ditawarkan** (`jenis_kunjungan_klinis='LAMA'`, `keadaan_umum` teks bebas, `cara_datang='AMBULANS'`, penanda `side='FRONT'`): halaman harus tetap terbuka, nilai lama tampil sebagai "(kode lama)", dan menyimpan langkah lain tidak gagal validasi. Uji di Task 3 dan Task 6.
2. **Episode FINAL / akun VIEWER**: toggle Lapis, widget anatomi, PQRST, dan alergi tetap terkunci; tidak ada request tulis yang terkirim. Uji di Task 5 dan Task 6.
3. **Flag dimatikan lewat env** (`POLI_JANTUNG_WORKFLOW_ENABLED=false`): antrean kembali ke modal lama, tanpa tautan mati ke modul. Uji di Task 2.
4. **Pasien tanpa kunjungan jantung sebelumnya**: delta BB menulis "Kunjungan jantung pertama, belum ada pembanding", bukan `0 kg`. Uji di Task 4.
5. **Nama pasien/DPJP panjang di 375px**: tidak ada overflow; pemilih langkah dan tombol simpan terjangkau. Uji di Task 8 (bukti browser).

---

## Peta berkas

| Berkas | Tanggung jawab | Task |
|---|---|---|
| `templates/includes/sidebar.html` | entri menu Poli Spesialis Jantung | 1 |
| `akreditasi/context_processors.py` | `sidebar_poli_active` (kode unit dari `?poli=`) | 1 |
| `config/settings.py` | default flag `POLI_JANTUNG_WORKFLOW_ENABLED` | 2 |
| `pasien/views.py` (`rajal_dashboard`) | label unit per baris, penanda legacy modal | 2, 7 |
| `pasien/workflow_schemas.py` | `StepField.layer`, `legacy`, `legacy_choices`; field v2.2 | 3, 4, 5 |
| `pasien/models.py` + migrasi baru | `TIPE_PENJAMIN` + PERUSAHAAN | 3 |
| `pasien/anatomy_markers.py` | `validate_markers(value, sides=..., kinds=...)` | 6 |
| `pasien/services/poli_weight.py` (baru) | `previous_weight(visit)` | 4 |
| `pasien/services/poli_allergy.py` (baru) | `record_step3_allergy(visit, values, user)` | 4 |
| `pasien/poli_workflow_views.py` | konteks: lapis, label langkah belum lengkap, delta BB, alergi, kardio markers | 4, 5, 6 |
| `static/css/poli.css` (baru) | seluruh gaya modul + antrean; menggantikan `<style>` inline | 5, 7 |
| `templates/pasien/poli_workflow.html`, `_poli_right_panel.html`, `_poli_input_toolbar.html` | markup baru | 5 |
| `templates/pasien/_poli_step_nav.html`, `_poli_field.html`, `_poli_anatomy.html` (baru) | potongan markup yang dipakai ulang | 5, 6 |
| `static/js/poli-workflow.js` | toggle Lapis, PQRST show-min, nav ponsel | 5 |
| `static/js/poli-anatomy.js` (baru) | diagram, zoom, penanda | 6 |
| `static/img/poli/jantung.svg`, `ekstremitas.svg` (baru) | diagram skematik | 6 |
| `templates/pasien/rajal_dashboard.html`, `rajal_longitudinal.html` | antrean responsif | 7 |
| `pasien/tests_poli_v22.py` (baru) | uji Task 1 sampai 7 | 1-7 |
| `.github/workflows/clinical-regression.yml` | tambah `pasien.tests_poli_v22` | 8 |

---

### Task 1: Menu sidebar "Poli Spesialis Jantung"

**Files:**
- Modify: `templates/includes/sidebar.html:303-315`
- Modify: `akreditasi/context_processors.py` (`sidebar_context`)
- Test: `pasien/tests_poli_v22.py` (baru)

**Interfaces:**
- Produces: konteks template `sidebar_poli_active: str` (kode unit, mis. `'POLI-JANTUNG'`, atau `''`).

- [ ] **Step 1: Tulis uji gagal** `SidebarPoliMenuTests` di `pasien/tests_poli_v22.py` (pola fixture: salin pembuatan user/unit/kunjungan dari `pasien/tests_poli_dashboard_f8.py`):
  - `test_sidebar_link_targets_unit_code`: GET `/pasien/rajal/` sebagai perawat POLI-JANTUNG; `assertContains(resp, 'href="/pasien/rajal/?poli=POLI_JANTUNG"')` dan `assertContains(resp, '>Poli Spesialis Jantung<')`; `assertNotContains(resp, '?poli=Jantung"')`.
  - `test_sidebar_link_lists_same_rows_as_pill`: satu kunjungan RAJAL ber-unit POLI-JANTUNG dengan `poliklinik='POLI_ANAK'`; GET `?poli=POLI_JANTUNG` → `len(resp.context['pasien_rajal_list']) == resp.context['poli_counts']['POLI_JANTUNG']['count'] == 1`.
  - `test_sidebar_active_state_for_every_alias`: untuk `?poli=POLI_JANTUNG` dan `?poli=Poli%20Jantung%20%26%20Pembuluh%20Darah`, tautan menu memuat `aria-current="page"`.
  - `test_other_poli_links_use_codes`: tujuh tautan poli lain memakai kode `POLIKLINIK_CHOICES` (`?poli=POLI_PARU`, dst.), dan setiap kode lolos `resolve_code`.
- [ ] **Step 2: Jalankan, pastikan gagal.** `python manage.py test pasien.tests_poli_v22.SidebarPoliMenuTests -v 2` → FAIL (href masih `?poli=Jantung`).
- [ ] **Step 3: Implementasi.** `sidebar_context` menambah `sidebar_poli_active = resolve_code(request.GET.get('poli',''), None, alias_index()) or ''` (impor dari `akreditasi.layanan_unit`; bungkus try/except agar halaman non-pasien tidak gagal). Di sidebar, delapan tautan poli ditulis ulang memakai kode (`POLI_JANTUNG`, `POLI_PARU`, `POLI_DALAM`, `POLI_BEDAH`, `POLI_ANAK`, `POLI_OBGYN`, `POLI_MATA`, `POLI_SARAF`; ambil kode persis dari `POLIKLINIK_CHOICES`), label baris jantung "Poli Spesialis Jantung", status aktif `{% if sidebar_poli_active == 'POLI-JANTUNG' %} active" aria-current="page{% endif %}` (pola sama untuk poli lain via `POLI_UNIT_CODE`). Collapse grup terbuka bila `u == 'rajal_dashboard'` atau `u` diawali `poli_workflow`.
- [ ] **Step 4: Jalankan uji** → PASS. Lalu `python manage.py test pasien.tests_poli_dashboard_f8 pasien.tests_poli_routing` → PASS.
- [ ] **Step 5: Commit** `feat(poli): menu sidebar Poli Spesialis Jantung memakai kode unit`.

### Task 2: Aksi klinis lama diganti modul 10 langkah

**Files:**
- Modify: `config/settings.py:52`
- Modify: `pasien/views.py:1471-1490`
- Modify: `templates/pasien/rajal_dashboard.html:343-400, 453-600`
- Test: `pasien/tests_poli_v22.py`, `pasien/tests_poli_flag.py`

**Interfaces:**
- Produces: atribut baris `kunjungan.legacy_actions: bool` (True hanya bila baris **tidak** `poli_deep_link`).

- [ ] **Step 1: Tulis uji gagal** `LegacyActionReplacementTests`:
  - `test_flag_defaults_on`: dengan env `POLI_JANTUNG_WORKFLOW_ENABLED` tidak ada, `importlib.reload(config.settings)`… cukup assert `settings.POLI_JANTUNG_WORKFLOW_ENABLED is True` dalam proses uji tanpa override (pastikan `os.environ.pop` di `setUpClass` bila CI menyetelnya).
  - `test_poli_row_has_no_legacy_modals`: flag on, perawat POLI-JANTUNG → `assertNotContains(resp, 'modalSoap%d' % visit.pk)`, `modalOrderR`, `modalPulangR`, dan teks `jalur lama` / `modal lama`; `assertContains` empat tautan `asesmen-poli/?step=1|2|7|10` (step SOAP sesuai `poli_completeness`).
  - `test_non_jantung_row_keeps_legacy_modals`: kunjungan POLI_PARU di halaman `/pasien/rajal/` tetap memuat `modalSoap<pk>`.
  - `test_flag_off_restores_legacy`: `@override_settings(POLI_JANTUNG_WORKFLOW_ENABLED=False)` → baris jantung memuat `modalSoap<pk>` dan **tidak** memuat `asesmen-poli/`.
- [ ] **Step 2: Jalankan** → FAIL.
- [ ] **Step 3: Implementasi.** Default env di `settings.py:52` menjadi `'true'`. Di view set `kunjungan.legacy_actions = not kunjungan.poli_deep_link`. Template: blok tiga tombol modal dan tiga item dropdown "jalur lama" dirender hanya `{% if k.legacy_actions %}`; tiga `<div class="modal">` per baris (`modalSoap`, `modalOrderR`, `modalPulangR`) juga dibungkus kondisi yang sama. Item dropdown Ranap/Booking/Konsul/Consent/Cetak tetap untuk semua baris. Perbarui uji di `pasien/tests_poli_flag.py` yang mengasumsikan default `False` agar memakai `override_settings` eksplisit (jangan hapus uji).
- [ ] **Step 4: Jalankan** `python manage.py test pasien.tests_poli_v22 pasien.tests_poli_flag pasien.tests_poli_dashboard_f8 pasien.tests_poli_admin_viewer` → PASS.
- [ ] **Step 5: Commit** `feat(poli): modul 10 langkah menggantikan aksi modal lama di antrean jantung`.

### Task 3: Penyelarasan field v2.2 (kode, label, notasi)

**Files:**
- Modify: `pasien/workflow_schemas.py` (`StepField`, konstanta pilihan, `RAJAL_JANTUNG_STEPS`, `STEP_LABELS`)
- Modify: `pasien/models.py:448-452` (`TIPE_PENJAMIN`)
- Create: migrasi `pasien/migrations/00xx_tipe_penjamin_perusahaan.py` via `makemigrations pasien`
- Modify: `pasien/poli_workflow_views.py` (`_field_view`)
- Test: `pasien/tests_poli_v22.py`

**Interfaces:**
- Produces: `StepField.legacy: bool = False` (diterima `clean`, tidak pernah ditawarkan kosong; dirender read-only hanya bila bernilai), `StepField.legacy_choices: tuple = ()` (kode yang lolos `clean` tetapi tidak muncul sebagai `<option>` baru; nilai tersimpan dirender sebagai `"<label> (kode lama)"`), `StepField.layer: int = 1`.

- [ ] **Step 1: Tulis uji gagal** `V22FieldAlignmentTests`:
  - `test_jenis_kunjungan_options_v22`: `field('jenis_kunjungan_klinis').choices == ('BARU','KONTROL_RUTIN','KONSUL_ANTAR_POLI','PASCA_RANAP')`; label persis `Kunjungan Baru`, `Kontrol Rutin`, `Konsultasi Antar-Poli`, `Kunjungan Pasca-Rawat Inap (Kontrol Post-Op/Cath Lab)`.
  - `test_legacy_code_still_valid`: `field.clean('LAMA') == ('LAMA', None)`; GET langkah 1 pada draft ber-`LAMA` → 200 dan memuat `(kode lama)`; `<option value="LAMA">` tidak ada kecuali sebagai opsi terpilih yang `disabled`.
  - `test_penjamin_perusahaan`: `('PERUSAHAAN','Perusahaan / Kerja Sama') in KunjunganPasien.TIPE_PENJAMIN`; `PENJAMIN_CHOICES` skema memuatnya; `get_tarif_tindakan` untuk kunjungan PERUSAHAAN memakai `tarif_umum` (spec: tarif master RS untuk non-BPJS).
  - `test_cara_datang_is_mobilitas`: label `mobilitas_datang` = `Cara datang`, opsi `Jalan Kaki Mandiri`, `Kursi Roda`, `Brankar / Dibantu Petugas`; `cara_datang` F1 `legacy=True` (tidak dirender pada draft kosong).
  - `test_step5_kategori_fields`: langkah 5 punya `risiko_jatuh_kategori` (`RENDAH`/`SEDANG`/`TINGGI`, label `Tidak Berisiko (Rendah)`, `Risiko Sedang`, `Risiko Tinggi`) dan `skrining_gizi_kategori` (`TIDAK_BERISIKO`/`BERISIKO`, label `Tidak Berisiko Malnutrisi`, `Berisiko Malnutrisi`); skor angka lama tetap ada sebagai field opsional.
  - `test_step6_keadaan_umum_select`: field baru `keadaan_umum_kardio` select 4 opsi verbatim S6-L1-01 + `gcs_total` number 3–15; `keadaan_umum` lama `legacy=True`.
  - `test_no_ascii_comparators_in_labels`: untuk semua label di `STEP_LABELS` dan `StepField.label` RAJAL_JANTUNG: tidak memuat `<=`, `>=`, `->`, `—`.
  - `test_layer_metadata`: setiap field langkah 1–10 punya `layer in (1,2)`; spot-check `asal_rujukan.layer == 2`, `onset_gejala.layer == 2`, `riwayat_jantung.layer == 2`, `berat_badan.layer == 2`, `fisik_kardio.layer == 2`, `ttv_sistole.layer == 1`.
- [ ] **Step 2: Jalankan** → FAIL.
- [ ] **Step 3: Implementasi.** Tambah tiga atribut `StepField`; `clean` untuk `select` menerima `choices + legacy_choices`. Tetapkan `layer` per field mengikuti kolom Lapis matriks (`S<n>-L2-*` → 2). Ganti/ tambah konstanta di atas; `STEP_LABELS` diperbarui dengan label verbatim v2.2 dan notasi `≥ ≤ →`. `_field_view` mengeluarkan `layer`, `legacy`, dan untuk select: `choices` hanya yang aktif + satu opsi terpilih `disabled` bila nilai tersimpan ada di `legacy_choices`. Jalankan `python manage.py makemigrations pasien -n tipe_penjamin_perusahaan` (AlterField choices saja). Penyimpanan langkah 1 tetap menolak perubahan penjamin ≠ kunjungan (aturan yang ada), jadi PERUSAHAAN masuk lewat pendaftaran.
- [ ] **Step 4: Jalankan** `python manage.py test pasien.tests_poli_v22 pasien.tests_poli_layer1 pasien.tests_poli_layer2 pasien.tests_poli_workflow pasien.tests_igd_workflow` → PASS. Perbarui ekspektasi uji poli lama **hanya** bila menguji label/kode yang memang diganti v2.2; catat tiap perubahan di pesan commit.
- [ ] **Step 5: Commit** `feat(poli): selaraskan kode, label, dan notasi field dengan spesifikasi v2.2`.

### Task 4: Nilai turunan dan skrining v2.2 (PQRST, delta BB, alergi)

**Files:**
- Modify: `pasien/workflow_schemas.py` (langkah 3, 4)
- Create: `pasien/services/poli_weight.py`, `pasien/services/poli_allergy.py`
- Modify: `pasien/services/igd_assessment_workflow.py:_save_rajal_step` (panggil `record_step3_allergy` setelah simpan langkah 3 berhasil)
- Modify: `pasien/poli_workflow_views.py:_clinical_context`
- Test: `pasien/tests_poli_v22.py`

**Interfaces:**
- Produces: `previous_weight(visit) -> tuple[Decimal | None, datetime | None]` (dari `IgdAssessmentRevision.snapshot['draft_payload']['4']['berat_badan']` revisi terakhir pasien yang sama, `workflow__service_line='RAJAL_JANTUNG'`, mengecualikan kunjungan ini, urut `-signed_at`); `record_step3_allergy(visit, values: dict, user) -> bool` (True bila master pasien berubah); konteks `clinical.delta_bb: dict | None` = `{'value': Decimal, 'previous': Decimal, 'previous_at': datetime}`.

- [ ] **Step 1: Tulis uji gagal** `V22DerivedValueTests`:
  - `test_pqrst_fields_exist`: langkah 4 punya `nyeri_p`, `nyeri_q`, `nyeri_r`, `nyeri_s`, `nyeri_t` (text, max 500, layer 2) dan `nyeri_evaluasi_ulang` (text, max 500); render memuat `data-poli-show-min="4"` + `data-poli-show-source="ttv_skala_nyeri"` pada fieldset PQRST, dan atribut `hidden` saat skala < 4 atau kosong.
  - `test_delta_bb_against_last_final_revision`: kunjungan A FINAL dengan BB 58; kunjungan B draft BB 60.5 → `clinical.delta_bb == {'value': Decimal('2.5'), 'previous': Decimal('58'), ...}`; teks render `+2,5 kg dibanding 58 kg`.
  - `test_delta_bb_first_visit`: tanpa revisi sebelumnya → `delta_bb is None` dan render `Kunjungan jantung pertama, belum ada pembanding`.
  - `test_allergy_requires_substance_and_reaction`: simpan langkah 3 `alergi_status='OBAT'` tanpa `alergi_zat` → 400 dengan error `alergi_zat` dan `alergi_reaksi` ("Wajib diisi bila memilih alergi.").
  - `test_allergy_written_to_patient_master_once`: dua kali simpan `alergi_status='KONTRAS', alergi_zat='Iodium', alergi_reaksi='Urtikaria'` → `pasien.alergi_obat` memuat `Iodium (Urtikaria)` tepat sekali; `pasien.has_alergi is True`; header modul dan baris antrean memuat badge `Alergi`.
  - `test_allergy_none_does_not_touch_master`: `alergi_status='TIDAK_ADA'` → `alergi_obat` tidak berubah.
- [ ] **Step 2: Jalankan** → FAIL.
- [ ] **Step 3: Implementasi.** Langkah 3: `alergi_status` select (`TIDAK_ADA`,`OBAT`,`KONTRAS`,`MAKANAN_LAIN`; label verbatim S3-L2-06), `alergi_zat` text max 200, `alergi_reaksi` text max 200, semua layer 2; validasi wajib bersyarat ditambahkan di jalur validasi langkah 3 (fungsi murni berpola `validate_disposisi_rajal`). `record_step3_allergy`: OBAT/KONTRAS → `alergi_obat`, MAKANAN_LAIN → `alergi_lain`; tambahkan `"<zat> (<reaksi>)"` dipisah `; ` hanya bila belum termuat (case-insensitive); simpan dengan `update_fields`. Langkah 4: field PQRST. `_clinical_context` menambah `delta_bb`. Teks angka memakai koma desimal (`floatformat` + `localize`).
- [ ] **Step 4: Jalankan** `python manage.py test pasien.tests_poli_v22 pasien.tests_poli_layer1 pasien.tests_poli_layer2 pasien.tests_clinical_thresholds` → PASS.
- [ ] **Step 5: Commit** `feat(poli): PQRST, delta berat badan, dan alergi langkah 3 sesuai v2.2`.

### Task 5: Remake UI modul 10 langkah (shell, navigasi, field, panel)

**Files:**
- Create: `static/css/poli.css`, `templates/pasien/_poli_step_nav.html`, `templates/pasien/_poli_field.html`
- Modify: `templates/pasien/poli_workflow.html` (hapus `<style>` inline baris 6-51; `{% block extra_css %}` memuat `poli.css`), `_poli_right_panel.html`, `_poli_input_toolbar.html`, `static/js/poli-workflow.js`, `pasien/poli_workflow_views.py` (konteks)
- Test: `pasien/tests_poli_v22.py`

**Interfaces:**
- Consumes: `StepField.layer`, `legacy` (Task 3); `clinical.delta_bb`, alergi (Task 4).
- Produces: konteks `missing_steps: list[dict(number:int, title:str)]` (pengganti string `step_3, ...`), `layer_mode: 'L1' | 'L12'` (dari `?lapis=1|12`, default `L12` untuk DPJP, `L1` untuk PERAWAT), `step_total: int = 10`; markup hook `data-poli-layer="2"` pada fieldset Lapis 2, `data-poli-layer-toggle` pada dua tombol mode.

Susunan layar (≥ 1200px): header identitas sticky selebar konten → grid 3 kolom `220px | minmax(0,1fr) | 300px` (rail langkah | form | panel). 768–1199px: header sticky → strip langkah horizontal (scroll-snap, langkah aktif `scrollIntoView` saat load) → form → panel di bawah form, dua kolom `dl`. < 768px: header ringkas 2 baris (nama + badge; RM · kunjungan) → tombol pemilih "`04` Tanda-Tanda Vital · Langkah 4 dari 10" membuka `<details>` daftar langkah → form satu kolom → panel → bilah aksi bawah sticky (Simpan draft, Langkah berikutnya) setinggi 56px dengan `padding-bottom: env(safe-area-inset-bottom)`.

- [ ] **Step 1: Tulis uji gagal** `PoliShellMarkupTests` (uji markup, bukan piksel):
  - `test_identity_header`: memuat `data-poli-identity`, nama pasien, No. RM dalam elemen `class="mono"`, penjamin label (bukan kode), DPJP; badge alergi hanya bila `has_alergi`.
  - `test_missing_steps_humanized`: `assertNotContains(resp, 'step_3')`; memuat tautan `?step=3` berteks `03 Anamnesis & Riwayat`.
  - `test_layer_toggle`: dua tombol `aria-pressed`; `?lapis=1` → fieldset `data-poli-layer="2"` punya `hidden`; `?lapis=12` → tidak `hidden`. Field Lapis 2 yang punya nilai tetap tampil ringkas read-only di mode L1 (tidak hilang diam-diam).
  - `test_step_nav_single_source`: rail, strip, dan daftar ponsel dirender dari satu include `_poli_step_nav.html` (assert `resp.content.count(b'data-poli-step-link') == 30`), langkah aktif `aria-current="step"`.
  - `test_no_em_dash_in_module`: `'—' not in resp.content.decode()` untuk langkah 1, 4, 8, 9, 10 (DPJP) dan untuk akun VIEWER.
  - `test_readonly_final_disables_new_controls`: episode FINAL → toggle Lapis tetap aktif (hanya tampilan), semua `input/select/textarea` dalam `#poli-step-form` `disabled`, tombol simpan tidak dirender.
- [ ] **Step 2: Jalankan** → FAIL.
- [ ] **Step 3: Implementasi markup + CSS.** `poli.css` memakai token `:root` saja; kelas berawalan `.pj-` (header `.pj-id`, rail `.pj-steps`, field `.pj-field`, grid `.pj-grid` dengan `grid-template-columns: repeat(auto-fit, minmax(14rem, 1fr))` untuk number/select dan `grid-column: 1/-1` untuk text/multiselect/group). Input tinggi 44px di < 992px, 38px di atasnya. Nilai turunan `.pj-derived` (mono, `--ink-700`, status sebagai teks + warna). Banner: red flag (`--danger-bg`/`--danger-ink`, ikon + teks + tombol "Transfer ke IGD"), draft berversi (netral `--subtle`, satu baris), FINAL (`--warning-bg`). Multiselect jadi daftar checkbox 2 kolom ≥ 768px. Salinan baru tanpa em dash: "Draft berversi: setiap simpan menaikkan versi dan membatalkan tanda tangan sebelumnya." Panel kanan "Status evaluasi" diganti judul "Ringkasan kunjungan" dengan `dl` berisi versi, status, peran, langkah belum lengkap (tautan), door-to-ECG, nilai turunan.
- [ ] **Step 4: Implementasi JS** di `poli-workflow.js`: (a) toggle Lapis mengubah `hidden` + `aria-pressed` + `history.replaceState` `?lapis=`; (b) `data-poli-show-min` menampilkan fieldset bila nilai sumber ≥ angka; (c) strip langkah menggulir item aktif ke tengah; (d) `beforeunload` peringatan bila form berubah dan belum disimpan. Tanpa animasi selain transisi warna 120ms, dimatikan di `prefers-reduced-motion`.
- [ ] **Step 5: Jalankan** `python manage.py test pasien.tests_poli_v22 pasien.tests_poli_workflow pasien.tests_poli_layer1 pasien.tests_poli_layer2 pasien.tests_poli_langkah8_f5 pasien.tests_poli_langkah9_f6 pasien.tests_poli_langkah10_f7 pasien.tests_poli_admin_viewer pasien.tests_poli_rbac` → PASS. Ekspektasi string lama yang memuat em dash diperbarui ke salinan baru.
- [ ] **Step 6: Commit** `feat(poli): remake tata letak modul 10 langkah responsif dengan mode Lapis`.

### Task 6: Diagram anatomi jantung & ekstremitas (pengganti textarea JSON)

**Files:**
- Modify: `pasien/anatomy_markers.py` (parameter `sides`, `kinds`; default = nilai IGD sekarang)
- Modify: `pasien/workflow_schemas.py` (`StepField('penanda_anatomi', 'markers', ...)` memakai sisi kardio)
- Create: `templates/pasien/_poli_anatomy.html`, `static/js/poli-anatomy.js`, `static/img/poli/jantung.svg`, `static/img/poli/ekstremitas.svg`
- Test: `pasien/tests_poli_v22.py`

**Interfaces:**
- Produces: `validate_markers(value, sides=SIDES, kinds=KINDS)`; `KARDIO_SIDES = ('JANTUNG', 'EKSTREMITAS')`, `KARDIO_KINDS = ('IKTUS', 'MURMUR', 'EDEMA', 'PULSASI_LEMAH', 'ISKEMIA', 'LAINNYA')`; poli menerima `KARDIO_SIDES + ('FRONT','BACK')` (legacy) dan `KARDIO_KINDS + ('LUKA','NYERI')` (legacy).

- [ ] **Step 1: Tulis uji gagal** `AnatomyWidgetTests`:
  - `test_igd_validator_unchanged`: `validate_markers([{'side':'JANTUNG',...}])` (default) → error; IGD suite `pasien.tests_igd_physical_exam` tetap hijau.
  - `test_poli_accepts_kardio_and_legacy`: simpan langkah 6 dengan satu penanda `JANTUNG/MURMUR` dan satu `FRONT/NYERI` → 200; penanda `side='PUNGGUNG'` → 400.
  - `test_widget_replaces_json_textarea`: render langkah 6 tidak memuat `placeholder='[{"side"`; memuat `data-poli-anatomy`, dua `<img ... width= height= alt=>` diagram, tombol `Perbesar`, `Perkecil`, `Ukuran awal` (aria-label), daftar penanda `<ul>` yang bisa diubah via keyboard, dan `<input type="hidden" name="penanda_anatomi">`.
- [ ] **Step 2: Jalankan** → FAIL.
- [ ] **Step 3: Implementasi.** Diagram: tab "Jantung" / "Ekstremitas kanan-kiri" (`role="tablist"`). Klik/ketuk gambar → koordinat 0–1 relatif terhadap gambar (bukan wadah zoom) → formulir kecil jenis + label → tambah ke daftar. Zoom: skala CSS 1, 1.5, 2, 3 pada wadah `overflow:auto` (tanpa pustaka). Keyboard: fokus gambar + panah memindah kursor silang 2%, Enter menaruh penanda. Penanda dirender sebagai tombol bernomor 28px (bukan sekadar titik warna) dengan `aria-label` "Penanda 2: Murmur, apeks". Penanda legacy FRONT/BACK tampil di daftar dengan catatan "(diagram tubuh lama)" tanpa titik di gambar. SVG skematik: garis `--ink-700`, isian `--canvas`, label area (Aorta, Pulmonal, Trikuspid, Mitral/apeks; tungkai kanan/kiri, pergelangan) sebagai teks SVG; keterangan "Diagram skematik" di bawahnya.
- [ ] **Step 4: Jalankan** `python manage.py test pasien.tests_poli_v22 pasien.tests_poli_layer2 pasien.tests_igd_physical_exam pasien.tests_igd_workflow` → PASS.
- [ ] **Step 5: Commit** `feat(poli): diagram anatomi jantung dan ekstremitas dengan zoom dan penanda`.

### Task 7: Remake dasbor antrean rawat jalan

**Files:**
- Modify: `templates/pasien/rajal_dashboard.html` (hapus `<style>` inline dan banner hero; pakai `poli.css`), `templates/pasien/rajal_longitudinal.html`, `pasien/views.py:rajal_dashboard`
- Test: `pasien/tests_poli_v22.py`

**Interfaces:**
- Consumes: `legacy_actions` (Task 2), `.pj-` token kelas (Task 5).
- Produces: atribut baris `kunjungan.unit_label: str` (label unit dari `visit_unit_code` + `POLIKLINIK_CHOICES`, fallback `poliklinik`).

Susunan: judul di header base (banner hero dihapus); tombol "Pendaftaran Baru" pindah ke bilah alat di atas tabel. Pill poli → bilah filter scroll horizontal dengan hitungan mono; pill aktif `aria-current="page"`. ≥ 768px: tabel dengan kolom Pasien sticky (`position: sticky; left: 0`, latar `--surface`, garis kanan `--line`), kolom: Pasien (nama, RM mono, umur/jenis kelamin, ikon alergi/kritis + teks), No. Antrean (mono), Penjamin, Status, DPJP (nama satu baris + `title` lengkap; pemilih DPJP sebagai `<select>` + tombol "Tetapkan" berlabel), Waktu daftar, Aksi. Aksi episode jantung: empat tombol bermotif nomor langkah (`01` Registrasi, `02`/`08` SOAP, `07` Penunjang, `10` Disposisi) + menu "Lainnya". < 768px: setiap baris jadi `<article>` kartu: baris 1 nama + badge, baris 2 RM · antrean · penjamin, baris 3 status + DPJP, baris 4 tombol aksi 44px dalam grid 2×2.

- [ ] **Step 1: Tulis uji gagal** `QueueRedesignTests`:
  - `test_unit_label_column`: kunjungan unit POLI-JANTUNG ber-`poliklinik='POLI_ANAK'` → sel poliklinik memuat `Poli Jantung & Pembuluh Darah`, tidak memuat `POLI_ANAK`.
  - `test_no_hero_banner`: `assertNotContains(resp, 'Dasbor Poli Rawat Jalan (Spesialis)')`; tombol `Pendaftaran Baru` tetap ada dengan `href="/pasien/pendaftaran/"`.
  - `test_sticky_identity_column`: sel pasien memuat kelas `pj-sticky`; `poli.css` memuat `position: sticky` dan `left: 0` pada `.pj-sticky`.
  - `test_safety_indicator_has_text`: pasien beralergi → memuat ikon dengan `aria-hidden="true"` **dan** teks `Alergi`; nilai kritis belum read-back → teks `Nilai kritis belum dibaca`.
  - `test_empty_state_names_cause`: tanpa kunjungan → teks `Belum ada pasien aktif di Poli Jantung & Pembuluh Darah hari ini.` + tautan `Daftarkan pasien`.
  - `test_no_dead_hash_links`: tidak ada `href="#"` tanpa `data-bs-toggle` di halaman.
  - `test_no_em_dash_dashboard`: `'—' not in` halaman dasbor dan `rajal_longitudinal`.
- [ ] **Step 2: Jalankan** → FAIL.
- [ ] **Step 3: Implementasi** sesuai susunan di atas. Status antrean memakai chip 4px radius dengan teks (Menunggu / Dilayani), warna semantik saja. Pemuatan: tidak ada fetch di halaman ini (server-render), jadi state loading tidak berlaku; state error = pesan Django `messages` yang sudah ada dirender di atas tabel.
- [ ] **Step 4: Jalankan** `python manage.py test pasien.tests_poli_v22 pasien.tests_poli_dashboard_f8 pasien.tests_poli_dpjp pasien.tests_pendaftaran_integrasi` → PASS.
- [ ] **Step 5: Commit** `feat(rajal): antrean responsif dengan kolom identitas sticky dan kartu ponsel`.

### Task 8: Gerbang regresi, bukti browser, dan Delivery Gate antislop

**Files:**
- Modify: `.github/workflows/clinical-regression.yml` (tambah `pasien.tests_poli_v22`, `pasien.tests_poli_flag`, `pasien.tests_poli_dashboard_f8` bila belum)
- Create: `docs/superpowers/evidence/poli-jantung-v22/` (screenshot + `verification.md`)

- [ ] **Step 1: Regresi penuh.** `python manage.py test 2>&1 | tail -5` → `OK` (catat jumlah tes dan skipped). Bila ada yang gagal, perbaiki sebelum lanjut; jangan melonggarkan ekspektasi IGD.
- [ ] **Step 2: Data uji browser.** Jalankan server dengan `POLI_JANTUNG_WORKFLOW_ENABLED=true python manage.py runserver 127.0.0.1:8913` (port 8765 dipakai aplikasi lain di mesin ini). Login sebagai akun `demo.dokter.*` (sandi di `sdm/management/commands/seed_dokter_demo.py`, `seed_dokter_demo` bila belum ada) dan sebagai perawat POLI-JANTUNG.
- [ ] **Step 3: Screenshot** di 375, 768, 1024, 1366 px untuk: dasbor `?poli=POLI_JANTUNG`, langkah 1, 4 (dengan TTV terisi + PQRST terbuka), 6 (diagram dengan 2 penanda, zoom 2×), 7, 8, 9, 10, dan mode Lapis 1. Simpan ke folder evidence. Ukur `document.documentElement.scrollWidth === innerWidth` per halaman dan catat.
- [ ] **Step 4: Click-through tercatat** (R-35), satu baris per kontrol: menu sidebar → antrean jantung; tiap tombol aksi antrean → langkah benar; toggle Lapis; pemilih langkah ponsel buka/tutup + Escape; simpan draft → versi naik; red flag → Transfer ke IGD; zoom in/out/reset; tambah/hapus penanda via mouse dan keyboard; Tab melalui seluruh form langkah 4 dengan fokus terlihat; konsol tanpa error.
- [ ] **Step 5: Delivery Gate antislop** (Block 1 sampai 4) ditulis di `verification.md`, setiap PASS dengan bukti. Ada FAIL → perbaiki, ulangi.
- [ ] **Step 6: Commit** `test(poli): gerbang regresi v2.2 dan bukti browser responsif`.

---

## Di luar cakupan plan ini

- **F9 (Bantuan AI Langkah 8/9)**: tetap di plan lama §F9. Toolbar AI tetap menolak simpan dengan pesan yang sudah ada.
- Bridging VClaim nyata, notifikasi DPJP real-time, pengenalan tulisan tangan stylus (v2.2 menyebutnya, tetapi tidak ada sumber pengenalan di repo; tetap ditunda seperti ADR plan lama).
- Aktivasi formularium GDMT (prasyarat data, `165de24`).
