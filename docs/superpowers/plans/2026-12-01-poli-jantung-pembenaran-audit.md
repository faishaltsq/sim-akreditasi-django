# Pembenaran Audit Poli Jantung (Langkah 01, 07, 08, 09, 10): Rencana Implementasi

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Modul asesmen rawat jalan jantung memenuhi dokumen pembenaran 1 Desember 2026, dimulai dari cacat yang membuat fitur yang sudah ada terlihat mati.

**Architecture:** Memakai mesin 10 langkah yang ada (`workflow_schemas`, `igd_assessment_workflow`, `perform_action`) dan modul penunjang, CPPT, tagihan, serta bukti edukasi yang sudah ada. Tambahan baru hanya untuk hal yang tidak ditemukan di repo. Fase 0 dapat dirilis sendiri.

**Tech Stack:** Django 6.1, Python 3.12, template Django, JavaScript tanpa framework, reportlab.

**Spec:** `Pembenaran_Aplikasi_RS_MonsisKami_ARIMA_Poli_Jantung.docx` (1 Desember 2026). Bila berbeda dengan `docs/plans/2026-11-24-poli-jantung-matriks-spesifikasi.md`, dokumen 1 Desember yang dipakai.

## Global Constraints

- Branch baru dari `origin/master` di worktree. Commit, push, merge, deploy, dan perintah ke database produksi hanya setelah disetujui.
- Repo publik: tidak ada path lokal, nama pengguna, atau rahasia di berkas.
- Tidak ada nominal tarif atau ambang klinis yang dikarang di kode. Data contoh diberi label contoh.
- Bantuan AI tetap nonaktif sampai K3 diputuskan.
- Isian draf lama pada `draft_payload` tidak boleh hilang saat field dipindah atau dihapus.
- Alur IGD tidak berubah.
- Teks antarmuka berbahasa Indonesia, tanpa tanda pisah panjang.
- Perubahan di `static/` diikuti `collectstatic` (repo menyimpan `staticfiles/`).
- Tes: `PYTHONUTF8=1 PYTHONPATH= <python venv proyek> manage.py test <label>`. Kegagalan unggah berkas di `sdm` pada worktree tanpa `.env` sudah ada pada commit dasar; bandingkan sebelum menyimpulkan.

## Review Focus

1. Draf lama berisi isian Langkah 01 atau rencana di Langkah 08: tetap terbaca, ikut resume, dan tidak menghalangi finalisasi.
2. Kunjungan tanpa DPJP atau penugasan yang sudah lewat 30 hari: layar menyebut sebabnya dan server menolak semua penulisan.
3. Penjamin diubah di pendaftaran setelah order dibuat: tagihan lama tidak berubah diam-diam.
4. Nilai kritis diketik dengan koma ("2,7") atau satuan ikut terketik: terdeteksi atau ditolak dengan pesan, tidak dianggap normal.
5. CPPT disimpan berulang atau dari dua tab: satu catatan, konflik versi terlihat.

---

# Bagian A. Analisis

## A1. Temuan yang tidak ada di dokumen audit

Diuji pada kode `origin/master` dengan database tes lokal (probe sementara, tidak masuk repo). Akun dan data produksi tidak diperiksa.

| No | Temuan | Dasar |
|----|--------|-------|
| T1 | Tanpa DPJP aktif, perawat tetap melihat tombol Simpan. Server membalas 403 berupa halaman HTML, sehingga skrip menampilkan "Gagal menghubungi server". | Probe (403 `text/html`) dan `static/js/poli-workflow.js` |
| T2 | Superadmin, admin RS, dan dokter yang bukan DPJP melihat kontrol Langkah 08 (13 dari 15), Langkah 10 (12 dari 12), dan toolbar metode input dalam keadaan mati, tanpa penjelasan. | Probe |
| T3 | DPJP yang ditugaskan melihat semua kontrol Langkah 01, 08, 09, 10 aktif, beserta tombol Simpan dan Finalisasi. | Probe |
| T4 | Pada kunjungan baru, formulir CPPT Langkah 09 tidak tampil, juga untuk DPJP. Ia muncul setelah ada langkah yang disimpan. | Probe; `professional_presentation.py` (`rajal_line`), `professional_cppt.py` (`_writable`) |
| T5 | CPPT hanya dapat dibuat bila ada Layanan Profesional yang sudah ditinjau dan SPK atau grant untuk akun. Tanpa itu muncul "belum punya SPK/pemetaan layanan". Isi data produksi belum diketahui. | Probe dan `actor_services` |
| T6 | "Simpan draft CPPT" dan "Tanda tangani" sama-sama membuat catatan baru, sehingga simpan lalu tanda tangan menyisakan draf ganda. | Pembacaan `static/js/poli-cppt.js`, belum direproduksi |
| T7 | Formulir CPPT hanya punya kolom S, O, A, P, padahal server mewajibkan ADIME untuk gizi. | Pembacaan template dan `create_care_note`, belum direproduksi |

**Dugaan (belum terbukti):** keluhan "tidak berfungsi / belum tersimpan" pada Langkah 08 dan 10 berasal dari T1 dan T2, yaitu akun penguji bukan DPJP kunjungan tersebut atau DPJP belum ditetapkan. Cara memastikan: tanyakan akun yang dipakai auditor, atau ulangi dengan akun dokter yang ditetapkan sebagai DPJP.

## A2. Kondisi tiap permintaan

Status: **Ada**, **Sebagian**, **Belum**.

### Langkah 01

| Permintaan | Status | Catatan |
|---|---|---|
| Header read-only (nama, RM, REG, DPJP, unit, penjamin, alergi, red flag) | Ada | `poli_workflow.html` bagian identitas |
| Hapus input registrasi dan dropdown penjamin | Belum | Masih 4 dropdown. Penjamin di sini hanya tersimpan di draf; tidak ditemukan kode tagihan yang membacanya |

Risiko: finalisasi menuntut tiap langkah punya minimal satu nilai (`missing_rajal_sections`). Menghapus input tanpa mengubah aturan itu membuat kunjungan tidak pernah bisa difinalisasi. Tabel kunjungan juga tidak punya kolom "jenis kunjungan klinis"; yang tersedia `rujukan` dan `no_sep`.

### Langkah 07

| Permintaan | Status | Catatan |
|---|---|---|
| Layar order Lapis 1 dan Lapis 2 | Belum | Hanya kotak `penunjang_catatan` |
| Katalog 3 tingkat | Sebagian | Model dan 94 item ada, tingkat 1 hanya Laboratorium dan Penunjang Diagnostik. Pencarian nama tidak menemukan ApoB, Lipoprotein(a), hs-CRP, Calcium Score, Cardiac MRI, ABPM, ABI, pacu jantung. Item perlu diaktifkan, dan EKG diarahkan ke unit IGD |
| Status, interpretasi, LVEF | Sebagian | Kolom `status`, `interpretasi`, `lvef` ada di `OrderPenunjang` |
| Unggah bukti per order | Sebagian | Unggah ada di Langkah 09, tidak tertaut ke order |
| Tarif otomatis ke kasir | Sebagian | `penunjang_billing` per penjamin; item tanpa tarif tidak ditagih; jasa dan alat tidak dipisah |
| Nilai kritis: deteksi, badge, notifikasi | Belum | Penandaan manual saja, tidak ditemukan model notifikasi |
| Log nilai kritis dan read-back | Ada | Kolom dan validasi sudah ada |
| Door-to-ECG | Ada | Panel kanan dan banner red flag |
| Routing LIS, RIS/PACS | Sebagian | Unit tujuan dan daftar kerja ada; integrasi sistem luar tidak ditemukan |

### Langkah 08

| Permintaan | Status | Catatan |
|---|---|---|
| Judul "Penetapan Diagnosis" | Belum | Masih "Penetapan Diagnosis & Rencana" |
| Metode input Manual dan Master | Sebagian | Aktif untuk DPJP, tetapi hanya mencatat asal isian; tidak mengubah cara input |
| Metode AI | Belum | Sengaja nonaktif |
| ICD-10 dropdown dan autocomplete | Sebagian | Dropdown kategori ada, kolom kode berupa teks biasa. `api_icd10` memakai daftar tertanam, bukan `MasterIcd10` |
| Diagnosis sekunder | Ada | Satu utama, selebihnya sekunder |
| Tab keperawatan (SDKI) dan gizi (IDNT) | Belum | `DiagnosisKunjungan` tidak punya kolom ranah; master IDNT tidak ditemukan; hanya DPJP boleh mengisi |
| Wajib Langkah 1 sampai 7 sebelum dikunci | Belum | Daftar data wajib tidak disebut dokumen |
| Tindak lanjut, e-resep, edukasi, jadwal kontrol | Ada | Lihat konflik K1 |
| Interaksi obat | Sebagian | Alergi, zat ganda, kelas ganda, kehamilan, PPRA. Pemeriksaan interaksi antar obat tidak ditemukan |
| Tanda tangan pasien pada bukti edukasi | Sebagian | PDF dan nama penerima ada, tanda tangan elektronik pasien tidak |

### Langkah 09

| Permintaan | Status |
|---|---|
| Judul "Rencana dan Pelaksanaan (CPPT)" | Belum |
| SOAP, pilihan keluhan, kepatuhan, O otomatis, TTV, MAP | Ada |
| Verifikasi DPJP 24 jam, koreksi tanpa menghapus asli | Ada (hitung mundur belum) |
| Kanvas tanda tangan | Ada |
| ADIME, dropdown profesi, nomor SIP/STR di header | Belum (data izin ada di `accounts`) |
| Tarik otomatis anamnesis, diagnosis ICD-10, NYHA, obat, edukasi ke S, A, P | Belum |
| Viewer anatomi di Langkah 09 | Sebagian (hanya jumlah penanda) |
| QR atau barcode pengesahan | Belum (pembuat QR reportlab sudah dipakai di APM) |
| Panel fokus profesi dan contoh pengisian | Belum |
| Smart phrases, dikte suara, tulisan tangan ke teks | Belum |
| Lapis 2: Jenis Tindakan bertingkat, kolom dinamis, consent wajib | Belum |
| Master tindakan, ICD-9-CM, tarif per penjamin | Ada (perlu data tarif diisi) |
| Pembagian insentif dan sewa alat | Belum |
| Panel regulasi, consent, brosur, unggah | Ada (pratinjau saat disorot dan bantuan AI belum) |

### Langkah 10

| Permintaan | Status |
|---|---|
| Kondisi akhir, respons, TTV pulang, disposisi, tanda tangan, finalisasi, addendum | Ada untuk DPJP |
| Disposisi "Dijadwalkan Tindakan Elektif" | Belum |
| Ringkasan mutu otomatis (door-to-ECG, selisih BB, status CPPT, GDMT) | Sebagian (dua pertama tampil di panel kanan) |
| Resume otomatis dan kesiapan klaim | Belum (kotak teks bebas) |
| Validasi Langkah 01 sampai 10 | Sebagian (satu nilai per langkah) |

## A3. Hal di dokumen yang perlu diputuskan atau dikoreksi

K1 sampai K6 dijalankan memakai kolom Rekomendasi (pemilik meminta dokumen dipenuhi tanpa mengubah rekomendasi). Dapat diubah kemudian.

| Kode | Persoalan | Rekomendasi |
|---|---|---|
| K1 | Dokumen menyatakan semua rencana pindah ke Langkah 09, tetapi rincian Langkah 08 masih memuat tindak lanjut, e-resep, edukasi, dan jadwal kontrol. | Pindahkan keempatnya ke Langkah 09; Langkah 08 hanya diagnosis |
| K2 | Troponin "meningkat bermakna" dan "ST elevasi akut" tidak punya ambang angka. | Deteksi otomatis untuk K (<2,8 atau >6,0) dan INR (>4,5); troponin dan ST elevasi ditandai petugas sampai laboratorium memberi ambang |
| K3 | Dikte suara, pengenalan tulisan tangan, dan AI mengirim data klinis ke pihak ketiga. | Pakai dulu dikte dan tulisan tangan bawaan perangkat (misalnya Scribble, S Pen, Gboard) pada kolom teks biasa; integrasi sendiri dan AI ditunda |
| K4 | Katalog kardio, SPK/layanan CPPT, tarif jasa dan alat, serta master IDNT belum tersedia atau belum diketahui isinya. | Karena data web dummy, isi data contoh berlabel contoh; ganti dengan data resmi RS kemudian |
| K5 | "Data wajib" Langkah 1 sampai 7 belum didefinisikan. | L2: keluhan utama, red flag, alur awal. L3: riwayat penyakit sekarang, status alergi (pindah ke Lapis 1). L4: TD, nadi, napas, suhu, SpO2. L5: risiko jatuh, skrining gizi. L6: keadaan umum, bunyi jantung, bunyi napas. L7: ada order atau catatan tidak diperlukan. Pengecualian beralasan untuk kegawatan |
| K6 | Dokumen tidak menyebut "Rujuk Antar-Poli" yang sekarang ada. | Pertahankan |

Koreksi klinis dan teknis untuk dikonfirmasi penulis dokumen:

- Interpretasi EKG dan TTE sebaiknya pilihan ganda: AF, LVH, dan iskemia dapat terjadi bersamaan; disfungsi diastolik tidak saling meniadakan dengan kategori LVEF.
- Contoh CPPT memberi gagal jantung kongestif kode I50.9. Pada ICD-10 WHO, I50.0 adalah gagal jantung kongestif dan I50.9 tidak spesifik. Minta koder memastikan.
- Kenaikan berat 2 kg dalam 2 sampai 3 hari tidak dapat dihitung dari data kunjungan berjarak 30 hari. Tampilkan selisih terhadap kunjungan sebelumnya beserta tanggalnya.
- Badge berkedip dibatasi dan berhenti bila perangkat meminta gerak dikurangi.
- Tarif paket INA-CBGs membutuhkan grouper; sampai ada, gunakan master tarif per penjamin.

## A4. Pendekatan

| Pendekatan | Untung | Rugi |
|---|---|---|
| **Dipilih sebagai rekomendasi:** perbaiki penyebab dulu (Fase 0), lalu per langkah | Keluhan "mati" cepat teruji ulang; tiap fase dapat dirilis | Beberapa kali rilis |
| Bangun semua permintaan sekaligus | Sekali rilis | Perubahan besar sulit diperiksa; keputusan K1 sampai K6 menahan semuanya |
| Hanya ganti judul dan buka kontrol | Cepat | Tidak memenuhi dokumen; membuka kontrol bagi non-DPJP melanggar aturan kewenangan |

---

# Bagian B. Rencana

Urutan: Fase 0 lalu Fase 1 sampai 6. Pelaksana: Hermes Agent, model `mv/deepseek-v4-1-flash-1017`, satu run per kelompok task; hasil tiap run diperiksa dan dites ulang sebelum run berikutnya.

## Fase 0: perbaiki cacat yang membuat fitur terlihat mati

### Task 1: Penolakan simpan menyebut sebabnya

**Files:** Modify `pasien/poli_workflow_views.py` (`poli_workflow_draft`, `poli_workflow_action`). Create `pasien/tests_poli_pembenaran.py`.

**Interfaces:** Produces balasan `403 {"success": false, "error": <pesan PermissionDenied>}`. Skrip yang ada sudah membaca `error`.

- [ ] **Step 1: Tes gagal**

```python
import json
import uuid

from django.test import override_settings
from django.urls import reverse

from .tests_poli_workflow import TEST_STORAGES, PoliFixture


@override_settings(STORAGES=TEST_STORAGES, POLI_JANTUNG_WORKFLOW_ENABLED=True)
class PenolakanSimpanTest(PoliFixture):
    def _post(self, url, body):
        return self.client.post(url, json.dumps(body), content_type='application/json')

    def test_simpan_draf_tanpa_dpjp_dibalas_json_beralasan(self):
        visit = self.make_visit('QA-BENAR-01', dpjp=False)
        self.client.force_login(self.nurse)
        res = self._post(reverse('pasien:poli_workflow_draft', args=[visit.pk, 2]),
                         {'fields': {'keluhan_utama': 'x'}, 'version': 0})
        self.assertEqual(res.status_code, 403)
        self.assertIn('DPJP', res.json()['error'])

    def test_aksi_tanpa_dpjp_dibalas_json_beralasan(self):
        visit = self.make_visit('QA-BENAR-02', dpjp=False)
        self.client.force_login(self.nurse)
        res = self._post(reverse('pasien:poli_workflow_action', args=[visit.pk]),
                         {'operation': 'sign', 'fields': {'section': 'MEDIS'},
                          'version': 0, 'request_id': str(uuid.uuid4())})
        self.assertEqual(res.status_code, 403)
        self.assertIn('DPJP', res.json()['error'])
```

- [ ] **Step 2:** Jalankan `manage.py test pasien.tests_poli_pembenaran`. Harapan: 2 gagal (balasan bukan JSON).
- [ ] **Step 3:** Tambahkan cabang `except PermissionDenied` pada kedua view.
- [ ] **Step 4:** Jalankan ulang. Harapan: lulus.

### Task 2: Mode baca menjelaskan diri

**Files:** Modify `pasien/services/poli_rbac.py`, `pasien/poli_workflow_views.py`, `pasien/services/professional_presentation.py`, `templates/pasien/poli_workflow.html`.

**Interfaces:** Produces `alasan_hanya_baca(user, visit, step: int, workflow) -> str` (kosong berarti boleh mengisi), satu-satunya sumber untuk `can_fill`, `can_finalize`, `can_fill_step9`, dan banner.

Pesan: penampil "Akun ini hanya dapat membaca modul (administrator atau asesor)."; tanpa DPJP "DPJP belum ditetapkan untuk kunjungan ini. Tetapkan DPJP di antrean rawat jalan."; dokter lain "Anda bukan DPJP kunjungan ini."; peran di luar matriks "Langkah {n} diisi oleh {daftar peran}."; final dan kunjungan tertutup memakai pesan yang ada. Tautan ke antrean ditampilkan bila DPJP belum ada.

- [ ] **Step 1: Tes gagal** (kelas baru di berkas Task 1)

```python
@override_settings(STORAGES=TEST_STORAGES, POLI_JANTUNG_WORKFLOW_ENABLED=True)
class ModeBacaTest(PoliFixture):
    def _buka(self, visit, step):
        return self.client.get(reverse('pasien:poli_workflow', args=[visit.pk]), {'step': step})

    def test_tanpa_dpjp_tidak_menawarkan_simpan(self):
        visit = self.make_visit('QA-BENAR-03', dpjp=False)
        self.client.force_login(self.nurse)
        res = self._buka(visit, 2)
        self.assertFalse(res.context['can_fill'])
        self.assertContains(res, 'DPJP belum ditetapkan')
        self.assertNotContains(res, 'Simpan langkah 2')

    def test_admin_melihat_alasan_hanya_baca(self):
        self.client.force_login(self.admin)
        self.assertContains(self._buka(self.visit, 10), 'hanya dapat membaca')

    def test_dokter_lain_melihat_alasan(self):
        self.client.force_login(self.other_doctor)
        self.assertContains(self._buka(self.visit, 8), 'bukan DPJP')

    def test_dpjp_tidak_melihat_banner(self):
        self.client.force_login(self.dpjp_user)
        res = self._buka(self.visit, 10)
        self.assertTrue(res.context['can_fill'])
        self.assertNotContains(res, 'data-poli-readonly')
```

- [ ] **Step 2:** Jalankan; harapan 3 gagal pertama (yang keempat boleh lulus).
- [ ] **Step 3:** Implementasikan fungsi dan banner beratribut `data-poli-readonly`.
- [ ] **Step 4:** Jalankan berkas ini dan seluruh `pasien.tests_poli_*`.

### Task 3: CPPT tersedia pada kunjungan baru

**Files:** Modify `pasien/services/professional_cppt.py` (`_writable`), `pasien/services/professional_presentation.py` (`professional_panel_context`).

**Interfaces:** `_writable(visit, workflow)` menerima `workflow=None` hanya untuk RAJAL pada unit POLI-JANTUNG, dan pada jalur jantung selalu memanggil `episode_dpjp(visit)`.

- [ ] **Step 1: Tes gagal**, memakai fixture layanan dan grant dari `pasien/tests_poli_langkah9_f6.py`:
  - `test_form_cppt_tampil_pada_episode_baru`: GET langkah 9 sebagai DPJP, `assertContains(res, 'data-poli-cppt-form')`.
  - `test_cppt_create_pada_episode_baru`: POST `cppt_create` versi 0 membalas 200, `CPPT.objects.filter(kunjungan=visit).count() == 1`, workflow ber-`service_line='RAJAL_JANTUNG'`.
  - `test_cppt_tanpa_dpjp_ditolak`: `make_visit(..., dpjp=False)`, balasan 403, jumlah CPPT 0. Tes ini penting: sekarang larangan itu hanya terjaga secara tidak langsung oleh syarat workflow.
  - `test_rajal_unit_lain_tetap_ditolak`: unit POLI-PD, jumlah CPPT 0.
- [ ] **Step 2:** Jalankan; dua tes pertama gagal.
- [ ] **Step 3:** Implementasikan.
- [ ] **Step 4:** Jalankan berkas ini, `pasien.tests_poli_langkah9_f6`, dan tes CPPT IGD.

### Task 4: Satu draf CPPT per penulisan

**Files:** Modify `static/js/poli-cppt.js`.

**Interfaces:** Setelah `cppt_create`, skrip menyimpan `{id, version}` draf pada formulir. Simpan berikutnya hanya `cppt_save`; tanda tangan menyimpan lalu `cppt_sign` pada draf yang sama. Mengganti layanan mengosongkan pegangan draf.

- [ ] **Step 1:** Reproduksi di peramban terhadap server lokal berdata contoh: simpan, simpan, tanda tangan. Catat jumlah CPPT (dugaan: 3).
- [ ] **Step 2:** Perbaiki, lalu `collectstatic`.
- [ ] **Step 3:** Ulangi. Harapan: 1 catatan berstatus `SIGNED`, isi sama dengan ketikan terakhir.

### Task 5: Pemeriksaan kesiapan data

**Files:** Create `pasien/management/commands/cek_kesiapan_poli_jantung.py`.

**Interfaces:** Hanya membaca. Mencetak satu baris `nama: jumlah` untuk akun dokter aktif, kunjungan jantung aktif tanpa DPJP, layanan profesional aktif ditinjau, grant CPPT di unit, item penunjang dapat diorder, tarif penunjang, tarif tindakan poli, dan depo farmasi.

- [ ] **Step 1: Tes gagal** `test_kesiapan_melaporkan_nol_dan_tidak_menulis`: pada database tanpa data klinis, keluaran memuat `layanan profesional aktif: 0`, dan jumlah baris tabel terkait tidak berubah.
- [ ] **Step 2 sampai 4:** gagal, implementasi, lulus.
- [ ] **Step 5:** Menjalankannya terhadap produksi memerlukan persetujuan dan akses database dari pemilik.

**Gerbang Fase 0:** minta auditor mengulang Langkah 08, 09, 10 dengan akun DPJP.

## Aturan bersama Fase 1 sampai 6

- Setiap task: tulis tes di `pasien/tests_poli_pembenaran_<fase>.py`, lihat gagal, implementasikan, lihat lulus.
- Fixture: `PoliFixture` dan `TEST_STORAGES` dari `pasien/tests_poli_workflow.py`.
- Kewenangan ditegakkan di server. Memindah atau menambah field tidak boleh memperluas siapa yang boleh menulisnya.
- Kolom baru memakai migrasi baru (lanjut dari `0049`), boleh kosong, tanpa menghapus data lama.
- Teks pilihan disalin persis dari spec.
- Tes lama yang berubah karena perilaku yang memang diminta spec disesuaikan dan disebutkan di laporan. Tes lain tidak dilemahkan.

## Fase 1: Langkah 01 dan 08

### Task 6: Langkah 01 hanya baca

**Files:** `pasien/workflow_schemas.py`, `pasien/services/poli_completeness.py`, `pasien/services/igd_finalization.py`, `templates/pasien/poli_workflow.html`.

**Kontrak:** Langkah 1 tidak punya field input. Layar menampilkan nama, No. RM, No. Kunjungan, DPJP, unit, penjamin, tanggal masuk, nomor antrean, rujukan, No. SEP, badge alergi dan red flag, semuanya dari data pendaftaran. Nilai kosong ditulis "Belum tercatat". Langkah tanpa field dihitung terpenuhi pada finalisasi dan kelengkapan SOAP.

**Tes:** `langkah1_tanpa_dropdown_penjamin`; `finalisasi_tidak_menuntut_langkah1`; `draf_lama_langkah1_tidak_rusak`.

### Task 7: Judul 08 dan 09, rencana pindah ke 09 (K1)

**Files:** `workflow_schemas.py`, `poli_rbac.py`, `igd_assessment_workflow.py`, `edukasi_kardio.py`, `poli_workflow_views.py`, `poli_workflow.html`, skrip poli.

**Kontrak:** Judul "Penetapan Diagnosis" dan "Rencana dan Pelaksanaan (CPPT)". Field `rencana_tindak_lanjut`, `terapi_status`, `edukasi`, `edukasi_penerima`, `jadwal_kontrol`, `rencana_terapi`, komposer e-resep, bukti edukasi, dan e-SKDP pindah ke Langkah 9. `StepField` mendapat atribut `roles` (kosong berarti mengikuti matriks langkah); keenam field itu `roles={DPJP}`. Pembaca isian rencana mencari draf Langkah 9 lalu draf Langkah 8 lama.

**Tes:** `judul_langkah_8_dan_9`; `perawat_tidak_bisa_menulis_field_rencana_di_langkah9`; `edukasi_lama_di_langkah8_tetap_terbaca`; `jadwal_kontrol_di_langkah9_menerbitkan_skdp`.

### Task 8: ICD-10 dan diagnosis pendamping

**Files:** `pasien/views.py`, `pasien/urls.py`, `pasien/models.py` (kolom `DiagnosisKunjungan.ranah` + migrasi), `poli_rbac.py`, template, `poli-prescription.js`.

**Kontrak:** `GET api/icd10-master/?q=` membaca `klinis.MasterIcd10` (maksimum 10 baris `{kode, nama}`, minimum 2 huruf, perlu login). Kolom kode di Langkah 8 memakai autocomplete itu; memilih kategori utama (`I10`, `I20_I25`, `I50`, `I48_I49`, `I34_I38`) menyaring saran. Ranah `MEDIS`, `KEPERAWATAN`, `GIZI`, `FARMASI`; tab per ranah. KEPERAWATAN memakai master SDKI; GIZI teks kode dan nama IDNT (master belum ada, tulis keterangannya di layar); FARMASI teks. DPJP boleh MEDIS; perawat, gizi, farmasi hanya ranahnya. Satu diagnosis utama hanya MEDIS.

**Tes:** `cari_icd10_master`; `perawat_isi_keperawatan_tidak_bisa_medis`; `diagnosis_utama_hanya_medis_dan_tunggal`.

### Task 9: Syarat Langkah 1 sampai 7 sebelum diagnosis dikunci (K5)

**Files:** `workflow_schemas.py`, `poli_completeness.py`, `igd_finalization.py`, template.

**Kontrak:** `data_wajib_kurang(workflow) -> list[tuple[int, str]]`. L2: `keluhan_utama`, `red_flag_kardio`, `alur_awal`. L3: `anamnesis_rps`, `alergi_status` (dipindah ke Lapis 1). L4: `ttv_sistole`, `ttv_diastole`, `ttv_nadi`, `ttv_rr`, `ttv_suhu`, `ttv_spo2`. L5: `risiko_jatuh_kategori`, `skrining_gizi_kategori`. L6: `keadaan_umum_kardio`, `bunyi_jantung`, `bunyi_napas`. L7: ada order penunjang atau `penunjang_catatan`. Tanda tangan dan finalisasi ditolak selama daftar tidak kosong, kecuali langkah ada di `exemptions` dengan alasan. Layar Langkah 8 menampilkan daftar kekurangan dengan tautan.

**Tes:** `tanda_tangan_ditolak_saat_ttv_kosong`; `pengecualian_beralasan_meloloskan`; `daftar_kekurangan_tampil_di_langkah8`.

## Fase 2: Langkah 07

### Task 10: Katalog penunjang kardiovaskular

**Files:** berkas data baru di `klinis/data/`, `klinis/management/commands/seed_poli_jantung_penunjang.py`, migrasi data bila diperlukan.

**Kontrak:** Tiga tingkat persis seperti tabel Lapis 2 pada spec (Laboratorium, Radiologi & Pencitraan, Penunjang Kardiologi, Tindakan Invasif) beserta seluruh itemnya. Unit tujuan: laboratorium dan radiologi ke unit yang sudah dipakai berkas aktivasi; penunjang kardiologi dan invasif ke `POLI-JANTUNG`. Perintah idempoten, mencatat peninjau lewat `--reviewer`, `source_version` menyebut spec 1 Desember 2026. Tidak membuat tarif.

**Tes:** `impor_dua_kali_tanpa_duplikat`; `seluruh_item_tabel_spec_ada`; `ekg_jantung_tidak_ke_igd`.

### Task 11: Layar order Lapis 1 dan Lapis 2

**Files:** `poli_workflow_views.py`, `templates/pasien/_poli_penunjang.html`, `static/js/poli-penunjang.js`, `poli.css`.

**Kontrak:** Lapis 1: dropdown kategori `Laboratorium | Radiologi | Kardiologi | EKG | TTE | Tindakan Invasif`; kartu EKG 12-Sadapan dengan status `Belum Diorder | Diorder / Menunggu | Selesai Terbaca | Dibatalkan` dan interpretasi `Sinus Rhythm Normal | Sinus Takikardia / Bradikardia | Atrial Fibrilasi (AF) | Iskemia / Infark (ST-T Changes / Q Patologis) | Hipertrofi Ventrikel / BBB`; kartu TTE dengan status `Belum Diorder | Dijadwalkan / Diproses | Selesai Terbaca` dan interpretasi `Normal / LVEF Baik (≥ 50%) | Disfungsi Sistolik Ringan (HFmrEF 41–49%) | Disfungsi Sistolik Berat (HFrEF ≤ 40%) | Disfungsi Diastolik / Kelainan Katup`. Interpretasi boleh lebih dari satu. Status diturunkan dari `OrderPenunjang`, bukan disimpan ulang. Lapis 2: tiga dropdown bertingkat. Order memakai operasi `order_batch` yang sudah ada (hanya dokter). Door-to-ECG di panel kanan mengikuti order EKG.

**Tes:** `order_membuat_orderpenunjang_dan_tagihan_sesuai_penjamin`; `tanpa_tarif_tidak_menagih`; `perawat_tidak_bisa_order`; `status_ekg_mengikuti_order`.

### Task 12: Hasil, bukti unggah, nilai kritis (K2)

**Files:** `penunjang_results.py`, `forms_igd_operations.py`, `pasien/services/nilai_kritis.py` (baru), `pasien/models.py` (`LampiranAsesmen.order`, boleh kosong), template.

**Kontrak:** `deteksi_nilai_kritis(parameter: str, nilai: str) -> str | None` menerima koma desimal; `KALIUM` kritis bila `< 2.8` atau `> 6.0`; `INR` bila `> 4.5`; teks tak terbaca menimbulkan `ValueError`. Troponin dan ST elevasi ditandai petugas. Nilai terstruktur disimpan di `OrderPenunjang.parameter_list`. Kolom kesimpulan hasil, persentase LVEF untuk TTE, unggah PDF/JPG/PNG tertaut ke order (batas dan pemeriksaan berkas sama dengan lampiran yang ada). Hasil kritis wajib: Jam Temuan, Jam Lapor ke DPJP, Nama Penerima Laporan, checkbox Konfirmasi Read-Back (mengisi `critical_readback_at` dan `critical_readback_by`).

**Tes:** `kalium_2_7_koma_kritis`; `kalium_2_8_tidak`; `inr_4_6_kritis`; `teks_tak_terbaca_ditolak`; `kritis_tanpa_readback_ditolak`; `unggahan_tertaut_ke_order`.

### Task 13: Badge dan notifikasi DPJP

**Files:** `pasien/models.py` (`OrderPenunjang.critical_ack_at`, `critical_ack_by` + migrasi), view baru, template antrean dan modul, `poli.css`, JS.

**Kontrak:** `GET rajal/notifikasi-kritis/` mengembalikan hasil kritis belum diakui untuk kunjungan yang DPJP-nya akun itu; skrip memeriksa tiap 30 detik dan menampilkan badge merah berkedip serta tombol "Saya sudah menerima". Animasi maksimal 1 kali per detik dan mati pada `prefers-reduced-motion`. Tidak ada kiriman ke layanan luar.

**Tes:** `dpjp_melihat_kritis_miliknya`; `dokter_lain_tidak_melihat`; `setelah_diakui_hilang`.

### Task 14: Komponen tarif dan alokasi

**Files:** `klinis/expansion_models.py` (`TarifPenunjang.jasa_tindakan`, `biaya_alat`, boleh kosong), `pasien/models.py` (`AlokasiTagihan`), `pasien/services/alokasi_tagihan.py` (baru), `penunjang_billing.py`, tindakan poli.

**Kontrak:** Bila komponen diisi, jumlahnya harus sama dengan nominal. Saat baris tagihan dibuat: alokasi `INSENTIF_PELAKSANA` (penerima pelaksana, bila diketahui) dan `SEWA_ALAT`. Void membatalkan alokasi. Tanpa komponen: tidak ada alokasi, dan layar menyebut "komponen belum diatur". Tampilan tagihan menunjukkan tarif per penjamin.

**Tes:** `komponen_tidak_sama_nominal_ditolak`; `tagihan_membuat_dua_alokasi`; `void_membatalkan_alokasi`.

## Fase 3: Langkah 09

### Task 15: Formulir CPPT lengkap

**Files:** `templates/pasien/_poli_cppt.html` (dipisah dari template utama), `professional_presentation.py`, `professional_cppt.py`, `workflow_schemas.py`, `poli-cppt.js`.

**Kontrak:** Dropdown profesi `Dokter (DPJP / Dokter Ruangan) | Perawat / Ners | Apoteker | Nutrisionis / Dietisien | Fisioterapis | Nakes Lain sesuai SPK/RKK` yang menyaring layanan milik akun; tanpa layanan, tampilkan cara mengaturnya. Format SOAP atau ADIME mengikuti layanan. Header: hari dan tanggal format "Selasa, 01 Desember 2026", jam WIB terkunci saat simpan, nama dan gelar, profesi, nomor SIP/STR dari data izin di `accounts` atau "Belum tercatat". Status `Draft | Menunggu Verifikasi DPJP | Terverifikasi / Final` dengan hitung mundur 24 jam. Isian awal yang dapat disunting: S dari Langkah 3 (keluhan, kepatuhan, diet, efek samping); O dari TTV, MAP, irama nadi, BB dan selisih BB (peringatan bila naik 2 kg atau lebih, sebut tanggal pembanding), JVP, bunyi jantung, ronki, hepatomegali (field baru di Langkah 6), edema, hasil penunjang terbaru termasuk LVEF, troponin, eGFR, Kalium, INR dengan penanda merah bila kritis; A dari diagnosis Langkah 8, NYHA, respons terapi (membaik, menetap, memburuk); P dari e-resep (obat, dosis, frekuensi, rute), order, edukasi, jadwal kontrol. Viewer anatomi jantung dan ekstremitas dapat ditandai dengan sentuh atau stylus, memakai komponen Langkah 6.

**Tes:** `ahli_gizi_menyimpan_adime`; `isian_awal_a_memuat_icd10_utama`; `isian_awal_o_menandai_kritis`; `header_memuat_sip_atau_belum_tercatat`.

### Task 16: Fokus profesi, contoh CPPT, cetak surat kontrol

**Files:** template, `pasien/services/cppt_panduan.py` (baru), `pdf_utils.py`, urls.

**Kontrak:** Di samping judul SOAP: tombol "Fokus catatan per profesi" (isi persis tabel spec) dan "Contoh pengisian CPPT (PDF)" (isi persis tabel contoh spec, diberi label contoh; diagnosis ditulis sesuai spec dengan catatan "kode perlu konfirmasi koder"). Tombol cetak surat kontrol dan bukti edukasi di bagian P.

**Tes:** `pdf_contoh_berlabel_contoh`; `panel_memuat_lima_profesi`.

### Task 17: Lapis 2 Jenis Tindakan

**Files:** `pasien/poli_tindakan_schema.py` (baru), `workflow_schemas.py`, `klinis` seed tindakan, `pasien/models.py` (`execution_team` tambah `LAIN` + migrasi), template, JS.

**Kontrak:** Dropdown pelaksana `Dokter | Perawat | Nakes Lain`. Master Tindakan Poli: `Rekam EKG 12-Lead | Ekokardiografi Transtorakal | Pemasangan Holter / ABPM | Konseling & Edukasi Kardiologi | Pemberian Oksigen / Obat Injeksi | Tidak Ada Tindakan Tambahan`, dengan ICD-9-CM dari master; tarif tidak dikarang. Dropdown Jenis Tindakan 4 kategori, sub-jenis, dan kolom dinamis persis tabel spec: `validasi_rencana_tindakan(rows: list) -> tuple[list, dict]`. Disimpan di draf Langkah 9 sebagai daftar (boleh lebih dari satu). Invasif wajib centang informed consent. Resep Lapis 2 menaut ke komposer e-resep, bukan formulir obat kedua.

**Tes:** `invasif_tanpa_consent_ditolak`; `subjenis_beda_kategori_ditolak`; `lapis2_langkah9_tersedia`; `nakes_lain_dapat_dipilih`.

### Task 18: Panel pendukung kanan

**Files:** `_poli_right_panel.html`, `professional_presentation.py`, `poli_consent_cetak.html`, template brosur, JS, `poli.css`.

**Kontrak:** Isi mengikuti jenis tindakan terpilih. Regulasi PDF dengan ringkasan saat disorot atau difokus keyboard (judul, nomor standar, versi, nama berkas). Consent terisi identitas dan jenis tindakan. Brosur edukasi siap cetak. Unggah banyak berkas sekaligus, nama berkas menjadi judul, tiap berkas dapat dilihat, dicetak, dan diunduh (PDF apa adanya; gambar diekspor ke PDF) lewat jalur unduh yang memeriksa hak akses.

**Tes:** `unggah_dua_berkas`; `unduh_lampiran_kunjungan_lain_ditolak`; `consent_memuat_jenis_tindakan`.

### Task 19: QR pengesahan

**Files:** `pasien/services/cppt_pengesahan.py` (baru), view dan template verifikasi, `poli-cppt.js`, `professional_presentation.py`.

**Kontrak:** Tombol "Simpan & Tanda Tangani" (alur TTE yang ada) menampilkan QR berisi tautan bertanda tangan `django.core.signing` yang memuat id catatan, versi, dan digest, tanpa data pasien di dalam QR. Halaman verifikasi perlu login dan hak baca kunjungan, menampilkan penanda tangan, SIP/STR, waktu simpan, No. Kunjungan, dan kecocokan digest. Verifikasi DPJP ("Verifikasi & Tanda Tangan DPJP") membuat QR kedua beserta waktunya.

**Tes:** `token_diubah_ditolak`; `halaman_menampilkan_penanda_tangan`; `tanpa_hak_baca_ditolak`.

### Task 20: Banyak perangkat

**Files:** `poli.css`, `poli-cppt.js`, `static/js/poli-input.js` (baru), `workflow_schemas.py` atau data frasa, `pasien/models.py` (goresan tinta, migrasi), `config/settings.py`.

**Kontrak:** Sasaran sentuh minimal 48 x 48 px dan satu kolom pada layar tegak. Frasa cepat kardiologi dan kamus istilah (datalist atau saran saat mengetik), daftar frasa diambil dari istilah dalam spec. Chip cepat keluhan dan pemeriksaan fisik. Kanvas tinta di tiap kolom S, O, A, P memakai Pointer Events; goresan disimpan bersama revisi catatan untuk audit. Tombol "Konversi ke Teks" hanya muncul bila peramban menyediakan `navigator.createHandwritingRecognizer`; bila tidak, layar menyarankan tulisan tangan bawaan perangkat. Dikte suara bahasa Indonesia hanya bila `POLI_DIKTE_ENABLED` (bawaan mati) dan peramban mendukung, dengan pemberitahuan bahwa suara diproses penyedia peramban.

**Tes:** `tinta_tersimpan_di_revisi`; `dikte_mati_secara_bawaan`; uji peramban 375, 768, 1024, 1366 px.

## Fase 4: resep dan edukasi

### Task 21: Kelengkapan e-resep

**Files:** `medication_safety.py`, `professional_presentation.py`, view e-resep, template.

**Kontrak:** Aturan interaksi dibaca dari `MedicationPolicy.rules['interactions']` berbentuk `[{"a": kode_zat, "b": kode_zat, "message": str, "blocking": bool}]`. Tidak ada aturan klinis bawaan; bila kosong, layar menyebut "Aturan interaksi obat belum diisi". Tampilkan waktu order, waktu serah terima farmasi (dari data resep yang ada, kolom baru bila tidak ada), tarif satuan, dan total yang masuk tagihan.

**Tes:** `interaksi_sesuai_aturan_dilaporkan`; `tanpa_aturan_ada_keterangan`; `total_resep_sama_dengan_tagihan`.

### Task 22: Bukti edukasi bertanda tangan

**Files:** `edukasi_kardio.py`, `pdf_utils.py`, view, template, model bukti (migrasi bila perlu).

**Kontrak:** Dua kanvas tanda tangan: pasien/keluarga dan edukator (validasi gambar sama dengan TTE CPPT). Tombol "Ekspor PDF Bukti Edukasi" memuat keduanya beserta waktu, dan menyimpan PDF ke repositori bukti KE yang sudah ada (`akreditasi.EvidenceFile` atau tautan `KorelasiEpAsesmen`; pilih yang sudah dipakai alur EP Poli Jantung) dengan akses terbatas karena memuat data pasien. Tanpa tanda tangan, PDF tetap dinyatakan belum lengkap.

**Tes:** `pdf_memuat_dua_tanda_tangan`; `tersimpan_di_bukti_ke`; `tanda_tangan_tidak_sah_ditolak`.

## Fase 5: Langkah 10

### Task 23: Disposisi

**Files:** `workflow_schemas.py`, `igd_finalization.py`, template.

**Kontrak:** Label: "Pulang dengan Jadwal Kontrol", "Dirawat Inap (Transfer ke Bangsal / ICCU / HCU)", "Dijadwalkan Tindakan Elektif (Cath Lab / TTE / Treadmill)", "Dirujuk ke Fasilitas Kesehatan Tingkat Lanjut / RS Jejaring", serta "Rujuk Antar-Poli" yang dipertahankan (K6). Kode baru `TINDAKAN_ELEKTIF` wajib jenis tindakan dan tanggal. Dokumen tiap cabang ditampilkan.

**Tes:** `elektif_tanpa_tanggal_ditolak`; `elektif_menutup_kunjungan_pulang_terjadwal`; `rujuk_antar_poli_tetap_berfungsi`.

### Task 24: Mutu, resume, kesiapan klaim, penguncian

**Files:** `pasien/services/poli_mutu.py` (baru), `igd_finalization.py`, template.

**Kontrak:** `ringkasan_mutu(visit, workflow) -> list[dict]`: door-to-ECG (target 10 menit pada nyeri dada atau red flag), selisih BB, status verifikasi CPPT, GDMT (daftar kelompok obat GDMT yang ada pada resep; tidak menilai kepatuhan klinis di luar itu). `susun_resume(visit, workflow) -> str`: diagnosis utama ICD-10, tindakan ICD-9-CM, obat pulang, edukasi, status tagihan; isian awal yang dapat disunting. `kesiapan_klaim(visit, workflow) -> list[str]` berisi kekurangan. Tombol "Finalisasi & Kunci Kunjungan" memvalidasi Langkah 01 sampai 10, mencatat tanda tangan DPJP dan waktu, dan revisi final menjadi arsip rekam medis.

**Tes:** `resume_memuat_icd10_icd9_obat_edukasi`; `data_kosong_tertulis_belum_tercatat`; `kesiapan_klaim_menyebut_diagnosis_kosong`; `setelah_final_semua_tulis_ditolak`.

## Fase 6: Bantuan AI

### Task 25: Bantuan AI opsional

**Files:** `klinis/services/ai_poli.py` (baru), `akreditasi/system_models.py` (`ai_enable_poli`, bawaan mati, migrasi), view, template, JS.

**Kontrak:** Mengikuti pola `klinis/services/ai_igd.py`: aktif hanya bila `ai_enabled` dan `ai_enable_poli`; konteks tanpa identitas dan tanpa teks bebas pasien (kelompok umur, jenis kelamin, kode dan istilah katalog, angka TTV); jawaban hanya boleh memilih kode dari kandidat katalog; dicatat di `AuditLog`; hasil berstatus saran untuk ditinjau, tidak tersimpan tanpa tindakan petugas, dengan `mode='AI'`. Dipakai untuk saran diagnosis (Langkah 8) dan saran evaluasi A (Langkah 9). Brosur berbantuan AI memakai materi edukasi terpilih saja. Bila mati, tombol menyebut "belum diaktifkan administrator". Tes memakai mock; tidak ada panggilan jaringan.

**Tes:** `mati_secara_bawaan`; `konteks_tanpa_identitas`; `kode_di_luar_kandidat_ditolak`.

## Penutup

- [ ] Regresi `pasien`, `akreditasi`, `klinis`, `accounts`, `config`, `sdm`; `makemigrations --check`; `collectstatic`.
- [ ] Uji peramban dengan akun perawat, DPJP, dan admin pada 375, 768, 1024, 1366 px.
- [ ] Laporkan hasil, lalu minta persetujuan sebelum commit, push, dan merge.

## Cakupan spec

| Bagian spec | Task |
|---|---|
| Cacat yang membuat fitur terlihat mati (tidak disebut spec) | 1 sampai 5 |
| Langkah 01 | 6 |
| Langkah 07 Lapis 1, Lapis 2, katalog | 10, 11 |
| Langkah 07 nilai kritis, read-back, unggah, notifikasi | 12, 13 |
| Tarif per penjamin, jasa dan alat, insentif, sewa alat | 14 |
| Langkah 08 judul, metode input, ICD-10, multiprofesi, syarat 1 sampai 7 | 7, 8, 9, 25 |
| Langkah 08 e-resep, interaksi, edukasi bertanda tangan, jadwal kontrol | 7, 21, 22 |
| Langkah 09 CPPT SOAP/ADIME, header, isian otomatis, verifikasi | 3, 4, 15 |
| Langkah 09 fokus profesi, contoh PDF | 16 |
| Langkah 09 banyak perangkat, stylus, dikte | 20 |
| Langkah 09 Lapis 2, panel kanan | 17, 18 |
| Langkah 09 QR | 19 |
| Langkah 10 | 23, 24 |
| Bantuan AI | 25 |

## Bergantung pada sistem atau data luar

Tidak dapat dipenuhi dari repo ini saja, dan layar harus mengatakannya apa adanya: grouper tarif INA-CBGs (dipakai tarif master per penjamin); integrasi nyata LIS dan RIS/PACS (order masuk daftar kerja unit tujuan); mesin pengenalan tulisan tangan pada peramban yang tidak menyediakannya; isi resmi tarif, aturan interaksi obat, ambang troponin, master IDNT, SPK/RKK, dan dokumen regulasi.
