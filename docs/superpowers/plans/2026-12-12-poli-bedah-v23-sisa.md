# Poli Spesialis Bedah v2.3: Sisa Celah Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Menutup 24 butir SEBAGIAN/BELUM pada analisis gap Modul RME Poli Spesialis Bedah v2.3 (indikator mutu unit, asesmen pra-bedah, Pusat Berkas, asuhan terstruktur, penunjang, keselamatan perangkat, alur lanjutan Langkah 9, kerangka shadow billing) tanpa mengubah perilaku Poli Jantung.

**Architecture:** Semua tambahan memakai mesin yang sudah ada: registri poli (`poli_for_pk`), skema `StepField`/`StepSpec`, `perform_action`, `bedah_dokumen`, Pusat Berkas, `ep_sync`. Cabang Bedah ditambahkan di titik yang sudah memisahkan Bedah dari Jantung (`_is_bedah`, `poli.service_line == 'RAJAL_BEDAH'`); Jantung hanya dilewati, tidak dimodifikasi. Data milik RS (tarif CBG, nilai rujukan lab, daftar LASA/High Alert) tidak di-seed: hanya kerangka, impor, dan tampilan "belum ditetapkan".

**Tech Stack:** Django 6.1, Python 3.12, Bootstrap 5, JS biasa di `static/js/`, reportlab untuk PDF, pypdf untuk uji PDF, openpyxl untuk impor Excel, Playwright untuk uji peramban.

**Spec:** `docs/superpowers/specs/2026-12-12-poli-bedah-v23-sisa-design.md` (keputusan B1 sampai B14 mengikat; ruling manajer S1 sampai S17 pada bagian 6a mengikat atas temuan penulisan plan ini). Analisis gap: `docs/analisis/2026-12-12-gap-poli-bedah-v23.md`. Konteks pola: `docs/superpowers/plans/2026-12-06-poli-bedah-v23.md` (sudah di master, fase 0 sampai 8).

## Global Constraints

- Perilaku Poli Jantung tidak boleh berubah. Tes Jantung (`pasien.tests_poli_*`, `pasien.tests_tindakan_*`, `klinis.tests_*`) tetap hijau pada tiap commit.
- Batasan plan 2026-12-06 tetap berlaku: registri poli (`poli_for_pk`), skema `StepField`/`StepSpec`, pilihan dikunci tes terhadap docx, em dash diganti titik dua, RBAC per peran (`tests_bedah_rbac.py`), RLS untuk tabel baru, tes per aplikasi berurutan dengan `PYTHONUTF8=1`.
- Tidak mengarang data klinis atau tarif: nilai rujukan lab, tarif CBG, daftar LASA/High Alert RS, ambang nilai kritis (G6 dan G12 plan lama tetap berlaku). Teks dokumen disalin persis dari `docs/sumber/2026-12-12-kutipan-bedah-v23.md` (kutipan docx; tabel Bab V baris 569 dst, DOC-BED-01 baris 882, DOC-BED-02 baris 918, SPO baris 723 sampai 736, kelengkapan dokumen unit baris 739 sampai 743, bagian Regulasi baris 508 sampai 521).
- Tidak ada pekerja latar atau push notifikasi perangkat (Vercel). Semua tenggat dihitung saat dibaca; pengingat WhatsApp hanya kirim massal manual lewat gateway yang ada.
- Bahasa Indonesia, tanpa em dash di UI baru, notasi `≤ ≥ → ± × °C µL`, istilah baku (RME, EP, Informed Consent, Site Marking, Cetak PDF).
- Tiap migrasi baru diikuti migrasi RLS (pola `pasien/migrations/0063_rls_tindakan_poli_bedah.py`, `akreditasi/migrations/0065_rls_cp_audit.py`, `klinis/migrations/0006_professional_configuration_rls.py`) untuk tabel baru; migrasi harus bisa dibalik (`migrate <app> <nomor_sebelumnya>` bersih).
- Merge ke `master` menjalankan `migrate` produksi saat cold start: merge, push, dan seed produksi hanya atas izin pengguna. Semua data di web adalah dummy.
- Baris terakhir pesan commit: `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`; pesan commit berbahasa Indonesia.
- Nomor migrasi terakhir di master 79fe2db: pasien `0064_label_poli_spesialis_bedah`, klinis `0011_ep_rule_bedah`, akreditasi `0067_hapus_cp_audit`, accounts `0009_dental_professional_identity`. Rencana: pasien 0065 sampai 0074, klinis 0012 sampai 0015, akreditasi 0069 sampai 0071 (0068 milik TB-1), accounts tidak ada. **Semua nomor migrasi di plan ini bersifat sementara (S1):** pelaksana menomori ulang ke nomor bebas berikutnya di master saat eksekusi (plan PMKP dan TB-1 juga memakai nomor sementara) dan memperbarui `dependencies`, nama berkas, dan perintah `migrate <app> <nomor_sebelumnya>` di plan ini.
- Field profil `IndikatorMutu` (13 field profil dan `definisi_diubah_at`) dimiliki plan PMKP sebagai "Task bersama TB-1". Plan ini tidak menulis migrasi untuk field itu; lihat langkah awal Fase 1 (S1).
- Penerima tiket IBS dan dokter jaga memakai konstanta settings, bukan kode keras di layanan: `IBS_UNIT_KONSUL_ANESTESI` (bawaan `KSM-ANESTESI`) dan `IBS_UNIT_PERMINTAAN_DARAH` (bawaan `LAB-BDRS`) di `config/settings.py` (S15).
- Bila ruling S mensyaratkan nilai [konfirmasi], ia tetap dikerjakan dengan nilai ruling dan dicatat di pesan commit.

### Perintah baku

```bash
# satu modul tes
PYTHONUTF8=1 python manage.py test pasien.tests_bedah_indikator -v 2
# regresi per aplikasi, berurutan (jangan paralel), di akhir tiap fase
PYTHONUTF8=1 python manage.py test pasien --noinput
PYTHONUTF8=1 python manage.py test klinis --noinput
PYTHONUTF8=1 python manage.py test akreditasi --noinput
PYTHONUTF8=1 python manage.py test accounts --noinput
# migrasi bisa dibalik (ganti nomor sesuai fase)
python manage.py makemigrations --check --dry-run
python manage.py migrate pasien 0064 && python manage.py migrate pasien
```

Helper fixture tes yang dipakai ulang: `pasien.tests_bedah_step12.BedahFixture` (unit `POLI-BEDAH`, `dpjp_b`, `nurse_b`, `visit_b`, `visit_bedah(nomor)`), `pasien.tests_ibs_models.IbsBase` (`klasifikasi`, `jadwalkan`, `pasien_lain`, `data_jadwal`), `pasien.tests_ibs_form.IbsHttpBase`, `pasien.tests_tindakan_poli_master.TindakanBase` (`catat`, `TIMEOUT`), `pasien.tests_bedah_step10.Langkah10Bedah` (`isi_langkah_1_sampai_9`, `simpan10`, `finalkan`), `pasien.tests_poli_workflow.TEST_STORAGES`, `pasien.tests_bedah_kritis.BedahKritisFixture`.

## Review Focus

Lima butir bagian 7 spec; tiap butir punya tes di task pemilik (nomor task di kanan).

1. Cabang Bedah tidak mengubah Jantung (indikator, dokumen, RBAC): `pasien.tests_poli_langkah10_f7` tetap hijau dan tes baru memastikan `IMU-POLJAN-*` tidak tersentuh (Task 1.3), `dokumen_bukti_bab` Jantung tidak berubah (Task 1.5), halaman Jantung tidak memuat kunci idle atau kunci draf (Task 6.2 dan 6.3), `brosur_ai` Jantung tetap (Task 5.6).
2. Nilai rujukan dan tren tidak menampilkan H/L tanpa rujukan yang disahkan: Task 5.1 dan 5.3.
3. Kunci idle dan draf lokal: kunci draf hilang saat logout; tidak ada data klinis tanpa enkripsi di peramban: Task 6.3 (tes server) dan Task 9.2 (pemeriksaan IndexedDB di peramban).
4. Shadow billing tidak tampil sebagai tarif resmi: Task 8.2.
5. Consent penunjang dan kanvas TTE tidak bisa dilewati lewat POST langsung: Task 5.5 dan 6.4.

Tambahan yang diminta analisis namun tak ada di spec bagian 7 (tes ada di task pemilik): pengiriman ganda pengingat H-1 (Task 7.2), slot kontrol penuh tidak menggagalkan penyimpanan Langkah 9 (Task 7.1), PDF yang gagal dibaca tetap tersimpan (Task 3.6), nomor surat operasi tidak ganda dan tidak dipakai ulang (Task 2.5).

---

## Peta file

| Area | File baru | File diubah |
|---|---|---|
| F1 | `pasien/services/indikator_bedah.py`, `akreditasi/management/commands/seed_indikator_unit_bedah.py` | `pasien/services/igd_finalization.py`, `pasien/services/bedah_dokumen.py`, `pasien/bedah_dokumen_views.py`, `pasien/urls.py`, `pasien/tindakan_models.py`, `pasien/services/tindakan_poli.py`, `pasien/tindakan_bedah_views.py`, `akreditasi/risiko_models.py`, `templates/pasien/_rajal_row_modals.html` |
| F2 | `pasien/services/asesmen_pra_bedah.py` | `pasien/ibs_models.py`, `pasien/services/ibs.py`, `pasien/forms_ibs.py`, `pasien/ibs_views.py`, `pasien/services/bedah_dokumen.py`, `templates/pasien/_poli_ibs.html`, `templates/pasien/cetak_surat_pengantar_operasi.html` |
| F3 | `akreditasi/pusat_berkas_regulasi.py`, `akreditasi/management/commands/seed_tautan_regulasi_eksternal.py`, `akreditasi/management/commands/seed_draf_spo_poli_bedah.py`, `fixtures/draf_spo_poli_bedah.json`, `templates/akreditasi/pusat_berkas_kelengkapan.html` | `akreditasi/models.py`, `akreditasi/pusat_berkas.py`, `akreditasi/pusat_berkas_views.py`, `akreditasi/urls.py`, `templates/akreditasi/pusat_berkas.html`, `templates/akreditasi/pusat_berkas_tautan.html` |
| F4 | `pasien/services/asuhan_bedah.py`, `klinis/management/commands/seed_master_idnt.py`, `klinis/management/commands/seed_master_drp.py`, `fixtures/master_idnt.json`, `fixtures/master_drp.json` | `klinis/models.py`, `klinis/admin.py`, `pasien/workflow_schemas.py`, `templates/pasien/poli_workflow.html`, `pasien/services/bedah_dokumen.py`, `static/js/poli-prescription.js` |
| F5 | `pasien/services/nilai_rujukan.py`, `klinis/management/commands/impor_nilai_rujukan.py`, `pasien/services/penunjang_eksternal.py`, `pasien/services/consent_penunjang.py` | `klinis/models.py`/`klinis/expansion_models.py`, `pasien/models.py`, `pasien/services/penunjang_orders.py`, `pasien/services/penunjang_results.py`, `pasien/services/poli_penunjang.py`, `pasien/services/igd_actions.py`, `pasien/poli_workflow_views.py`, `klinis/services/ai_poli.py`, `static/js/poli-penunjang.js`, `static/js/poli-bedah.js` |
| F6 | `pasien/services/eskalasi_kritis.py`, `pasien/peringatan_kritis_views.py`, `templates/pasien/peringatan_kritis.html`, `static/js/poli-kunci.js`, `static/js/poli-draf-lokal.js`, `static/js/poli-ttd-consent.js`, `pasien/services/ttd_consent.py` | `pasien/models.py`, `pasien/ibs_models.py`, `akreditasi/system_models.py`, `pasien/services/ibs.py`, `pasien/ibs_views.py`, `pasien/poli_workflow_views.py`, `pasien/urls.py`, `templates/base.html`, `templates/pasien/poli_workflow.html`, `templates/pasien/poli_consent_cetak.html` |
| F7 | `pasien/services/kontrol_slot.py`, `pasien/services/pengingat_kontrol.py`, `pasien/services/ibs_tiket.py`, `pasien/kontrol_views.py`, `templates/pasien/pengingat_kontrol.html`, `templates/pasien/ibs_daftar.html`, `templates/pasien/ibs_tiket.html` | `pasien/models.py`, `pasien/ibs_models.py`, `pasien/services/igd_assessment_workflow.py`, `pasien/services/penunjang_orders.py`, `pasien/ibs_views.py`, `pasien/urls.py`, `templates/pasien/poli_workflow.html` |
| F8 | `pasien/casemix_models.py`, `pasien/services/shadow_billing.py`, `pasien/management/commands/impor_paket_cbg.py` | `pasien/models.py`, `pasien/admin.py`, `pasien/poli_workflow_views.py`, `templates/pasien/poli_workflow.html` |

---

## Fase 1: Indikator unit Bedah, bukti tindakan dan insiden, label (B1, B3, B4, B14)

Migrasi: `pasien/migrations/0065_tindakan_informed_consent.py` (sementara). Migrasi field profil `IndikatorMutu` bukan milik fase ini: ia dibuat oleh TB-1 (plan PMKP). Tidak ada tabel baru, jadi tidak ada RLS fase ini.

### Langkah awal Fase 1: pastikan TB-1 ada di master (S1)

- [ ] **Step 1:** Cek `akreditasi/risiko_models.py` kelas `IndikatorMutu` di master: ada 13 field profil `dasar_pemikiran, tujuan, definisi_operasional, kriteria_inklusi, kriteria_eksklusi, metode_pengumpulan, sumber_data, instrumen, populasi_sampel, periode_pengumpulan, periode_analisis, penyajian_data, rujukan_regulasi` (semua `TextField(blank=True, default='')`) dan `definisi_diubah_at` (DateTime null)? Perintah: `grep -n "definisi_diubah_at\|dasar_pemikiran" akreditasi/risiko_models.py`.
- [ ] **Step 2:** Bila belum ada, kerjakan "Task bersama TB-1: Field profil IndikatorMutu" persis seperti tertulis di `docs/superpowers/plans/2026-12-12-pmkp-program-kerja-unit.md`, sebagai commit terpisah dan lebih dulu (migrasi dinomori ulang ke nomor bebas berikutnya). Jangan menulis migrasi atau field setara di plan ini.
- [ ] **Step 3:** Bila sudah ada (PMKP lebih dulu masuk master), lanjut ke Task 1.1 tanpa perubahan.

### Task 1.1: Seed indikator mutu unit Bedah (IMU-POLBED-01 sampai 08)

**Files:**
- Create: `akreditasi/management/commands/seed_indikator_unit_bedah.py`
- Test: `akreditasi/tests_seed_indikator_bedah.py`

**Interfaces:**
- Consumes: `IndikatorMutu`, `CatatanIndikator` (`akreditasi/risiko_models.py`), `UnitKerja` kode `POLI-BEDAH`; field profil `IndikatorMutu` dari TB-1 (`definisi_operasional`, `sumber_data`, `metode_pengumpulan`, `populasi_sampel`; semua `TextField(blank=True, default='')`) dan `definisi_diubah_at` (diisi `IndikatorMutu.save()` milik TB-1, bukan oleh seed).
- Produces: tidak ada kolom atau migrasi baru; perintah `seed_indikator_unit_bedah`; konstanta `INDIKATOR_BEDAH` (tuple 8 dict) di modul perintah, dibaca Task 1.3 hanya lewat kode (`IMU-POLBED-02`, `-04`, `-05`).

Data yang disalin persis dari tabel Bab V pada `docs/sumber/2026-12-12-kutipan-bedah-v23.md` baris 569 dst (nama, definisi operasional, periode dan sumber) dan spec B1 (target, arah). Target dokumen berbentuk rentang `[...]`; bawaan memakai batas paling minimal [konfirmasi]:

| Kode | `nama_indikator` | `definisi_operasional` | `sumber_data` | target | arah | tipe |
|---|---|---|---|---|---|---|
| IMU-POLBED-01 | Ketepatan Jam Buka Pelayanan Rawat Jalan | Persentase poliklinik/layanan rawat jalan yang buka tepat waktu sesuai jadwal yang ditetapkan. | Bulanan / Log kehadiran & jadwal layanan | 80 | MIN | persen |
| IMU-POLBED-02 | Waktu Tunggu Rawat Jalan | Rata-rata waktu tunggu pasien sejak mendaftar/check-in hingga diperiksa dokter spesialis sesuai ketentuan unit. | Bulanan / SIMRS & rekam medis | 60 | MAX | rate_absolut, faktor 1, satuan `menit` |
| IMU-POLBED-03 | Kepatuhan Identifikasi Pasien | Persentase pelaksanaan identifikasi pasien (minimal 2 identitas) sebelum pemberian obat, tindakan/prosedur, atau pemeriksaan. | Bulanan / Observasi & ceklis mutu | 100 | MIN | persen |
| IMU-POLBED-04 | Kepatuhan Informed Consent Tindakan Bedah Minor | Persentase tindakan bedah minor/invasif yang memiliki dokumen informed consent lengkap dan terisi sebelum tindakan. | Bulanan / Audit rekam medis & status tindakan | 100 | MIN | persen |
| IMU-POLBED-05 | Kepatuhan Kelengkapan CPPT & Rekam Medis | Persentase catatan asuhan/kunjungan pasien yang terisi lengkap, jelas, dan tepat waktu oleh PPA. | Bulanan / Audit rekam medis/RME | 80 | MIN | persen |
| IMU-POLBED-06 | Kepatuhan Kebersihan Tangan (Hand Hygiene) & PPI | Persentase peluang kebersihan tangan yang dilakukan sesuai 5 momen dan prosedur PPI oleh petugas di area rawat jalan/tindakan. | Bulanan / Surveilans PPI & observasi unit | 85 | MIN | persen |
| IMU-POLBED-07 | Kejadian Tidak Diharapkan / Infeksi Luka Pasca-Tindakan Minor | Angka kejadian komplikasi/infeksi luka atau insiden keselamatan pasien terkait tindakan bedah minor rawat jalan. | Bulanan / Laporan insiden & evaluasi kontrol | 0 | MAX | persen |
| IMU-POLBED-08 | Kepuasan Pasien Rawat Jalan | Persentase pasien rawat jalan yang menyatakan puas terhadap layanan pendaftaran, klinis, dan fasilitas unit. | Bulanan / Triwulanan: Survei kepuasan pasien | 80 | MIN | persen |

Em dash pada sumber data 08 di docx diganti titik dua (Global Constraints). Semua: `jenis='IMU'`, `unit=POLI-BEDAH`, `aktif=True`, `pj='Kepala Unit Poli Spesialis Bedah'`. Indikator 04 mengisi `metode_pengumpulan` dengan batasan S2: "Consent dan tindakan dicatat pada pengiriman yang sama, sehingga urutan waktunya (consent sebelum tindakan) tidak dapat dibuktikan lebih jauh." Indikator 02 mengisi `populasi_sampel` dengan penyebut S3: kunjungan selesai yang waktu tunggunya terukur. `dimensi_mutu` (ruling S17; seluruh nilainya sudah ada di `IndikatorMutu.DIMENSI_CHOICES` pada `akreditasi/risiko_models.py`: `EFEKTIF, EFISIEN, AKSESIBEL, AMAN, BERPUSAT_PASIEN, TEPAT_WAKTU, ADIL`):

| Kode | Dimensi mutu |
|---|---|
| 01 | TEPAT_WAKTU |
| 02 | TEPAT_WAKTU |
| 03 | AMAN |
| 04 | BERPUSAT_PASIEN |
| 05 | EFEKTIF |
| 06 | AMAN |
| 07 | AMAN |
| 08 | BERPUSAT_PASIEN |

Perhatikan: 04 `BERPUSAT_PASIEN` (bukan `AMAN`). `numerator` dan `denominator` ditulis dari definisi (untuk 02, 04, 05 persis spec B1: 02 "Σ menit registrasi selesai sampai CPPT pertama SIGNED" / "Kunjungan POLI-BEDAH selesai dengan waktu tunggu terukur"; 04 "Tindakan invasif dengan informed consent tercatat" / "Seluruh tindakan invasif"; 05 "CPPT terverifikasi DPJP ≤ 24 jam" / "Seluruh CPPT kunjungan selesai").

- [ ] **Step 1: Write the failing test** `akreditasi/tests_seed_indikator_bedah.py`

```python
class SeedIndikatorBedahTest(TestCase):
    def setUp(self):
        self.unit = UnitKerja.objects.create(code='POLI-BEDAH', name='Poliklinik Spesialis Bedah', level=3)
    def test_delapan_indikator_dengan_target_dan_arah_spec(self):
        call_command('seed_indikator_unit_bedah', verbosity=0)
        baris = {i.kode_indikator: (i.target_nilai, i.arah_target, i.jenis, i.unit_id)
                 for i in IndikatorMutu.objects.filter(kode_indikator__startswith='IMU-POLBED-')}
        self.assertEqual(len(baris), 8)
        harapan = {'01': (80, 'MIN'), '02': (60, 'MAX'), '03': (100, 'MIN'), '04': (100, 'MIN'),
                   '05': (80, 'MIN'), '06': (85, 'MIN'), '07': (0, 'MAX'), '08': (80, 'MIN')}
        for nomor, (target, arah) in harapan.items():
            t, a, jenis, unit_id = baris[f'IMU-POLBED-{nomor}']
            self.assertEqual((t, a, jenis, unit_id), (Decimal(target), arah, 'IMU', self.unit.pk))
    def test_waktu_tunggu_rate_absolut_faktor_satu(self):  # tipe_pengukuran == 'rate_absolut', faktor_pengali == 1
    def test_definisi_dan_sumber_disalin_dari_docx(self):  # IMU-POLBED-03: definisi_operasional persis tabel; sumber_data == 'Bulanan / Observasi & ceklis mutu'
    def test_dimensi_mutu_sesuai_ruling_s17(self):  # {'01':'TEPAT_WAKTU','02':'TEPAT_WAKTU','03':'AMAN','04':'BERPUSAT_PASIEN','05':'EFEKTIF','06':'AMAN','07':'AMAN','08':'BERPUSAT_PASIEN'}; semua nilai ada di DIMENSI_CHOICES
    def test_profil_04_mencatat_batasan_urutan_waktu_consent(self):  # 'tidak dapat dibuktikan' ada di metode_pengumpulan IMU-POLBED-04
    def test_seed_tidak_menimpa_ubahan_definisi_pengguna(self):  # ubah definisi_operasional 05, seed ulang: ubahan tetap (target dan arah hanya diisi saat dibuat)
    def test_idempoten_dan_target_manual_tidak_ditimpa(self):  # dua kali panggil: count 8; ubah target 02 ke 45, seed ulang: tetap 45
    def test_catatan_indikator_tidak_terhapus_saat_seed_ulang(self):
    def test_unit_tidak_ada_menghentikan_perintah(self):  # CommandError, tidak ada baris tertulis
    def test_tidak_menyentuh_indikator_jantung(self):  # jumlah IMU-POLJAN-* sebelum == sesudah
```

- [ ] **Step 2: Run test to verify it fails**

Run: `PYTHONUTF8=1 python manage.py test akreditasi.tests_seed_indikator_bedah -v 2`
Expected: FAIL (perintah `seed_indikator_unit_bedah` tidak dikenal).

- [ ] **Step 3: Implement**
  - `seed_indikator_unit_bedah.py`: `Command.handle()` memakai pola `seed_poli_jantung_ep` (`update_or_create` per `kode_indikator`), tetapi seed idempoten: `target_nilai`, `arah_target`, `tipe_pengukuran`, `faktor_pengali`, dan isi profil (definisi, sumber, `metode_pengumpulan`, `populasi_sampel`) hanya diisi saat indikator dibuat (`get_or_create`); pada eksekusi ulang hanya melengkapi field profil yang masih kosong dan tidak menimpa ubahan pengguna. Unit tak ada: `CommandError('Unit kerja POLI-BEDAH belum ada.')` sebelum menulis apa pun. Tulis dalam `transaction.atomic`.

- [ ] **Step 4: Run test to verify it passes**

Run: `PYTHONUTF8=1 python manage.py test akreditasi.tests_seed_indikator_bedah -v 2` lalu `python manage.py makemigrations --check --dry-run`
Expected: PASS; "No changes detected".

- [ ] **Step 5: Commit**

```bash
git add akreditasi/management/commands/seed_indikator_unit_bedah.py akreditasi/tests_seed_indikator_bedah.py
git commit -m "feat(akreditasi): seed delapan indikator mutu unit Poli Bedah

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

### Task 1.2: Consent tindakan bedah minor tercatat dan wajib per tindakan invasif (S2)

Prasyarat indikator 04: `TindakanBedahPoli` belum menyimpan `informed_consent` (field itu hanya ada pada skema rencana tindakan Jantung di `pasien/poli_tindakan_schema.py:112`). Diputuskan S2.

**Files:**
- Modify: `pasien/tindakan_models.py` (kelas `TindakanBedahPoli`)
- Create: `pasien/migrations/0065_tindakan_informed_consent.py` (nomor sementara)
- Modify: `pasien/services/tindakan_poli.py` (`catat_tindakan`, sekitar baris 286; validasi dekat baris 130 sampai 142)
- Modify: `pasien/tindakan_bedah_views.py` (`_data_dari_post`)
- Modify: `templates/pasien/_poli_tindakan_bedah.html` (dekat fieldset `data-poli-timeout`, baris 106)
- Modify (tes lama): `pasien/tests_tindakan_poli_master.py` (`TindakanBase.data()` menambah `'informed_consent': True` pada data bawaan); periksa juga `pasien/tests_tindakan_poli_timeout_billing.py`, `pasien/tests_poli_panduan.py`, `pasien/tests_poli_tindakan_schema.py`, dan tes UI tindakan yang mengirim POST tindakan invasif lewat form
- Test: `pasien/tests_bedah_indikator.py` (kelas `ConsentTindakanTest`)

**Interfaces:**
- Consumes: `tindakan_poli.catat_tindakan(visit, actor, data)`; helper `TindakanBase.catat(**kw)` dan `TindakanBase.data()` dari `pasien.tests_tindakan_poli_master`.
- Produces: `TindakanBedahPoli.informed_consent: BooleanField(default=False)` dan `TindakanBedahPoli.informed_consent_at: DateTimeField(null=True, blank=True)` (diisi `timezone.now()` saat tindakan dicatat dengan consent); kunci `data['informed_consent']` (bool) pada `catat_tindakan`; galat validasi `_galat('Informed consent wajib untuk tindakan invasif.', 'informed_consent')` bila `master.invasif` dan consent tidak dicentang; dibaca Task 1.3 dan PDF Task 1.4.

Aturan (S2): tindakan invasif ditolak di form (centang wajib) dan di layanan (`catat_tindakan`, sehingga POST langsung juga ditolak). Tindakan non-invasif tidak memerlukan consent dan boleh tanpa centang. Consent dan tindakan dicatat pada pengiriman yang sama; urutan waktu tidak dapat dibuktikan lebih jauh, dan batasan ini dicatat pada profil indikator 04 (Task 1.1).

- [ ] **Step 1: Write the failing test**

```python
class ConsentTindakanTest(TindakanBase):
    def test_consent_tersimpan_beserta_waktu_bila_dicentang(self):
        t = self.catat(informed_consent=True, **INVASIF)
        self.assertTrue(t.informed_consent); self.assertIsNotNone(t.informed_consent_at)
    def test_invasif_tanpa_consent_ditolak_di_layanan(self):   # informed_consent=False dan kunci tidak ada: ValidationError pada 'informed_consent'; tidak ada baris tersimpan
    def test_invasif_tanpa_centang_ditolak_di_form_dan_post_langsung(self):  # POST tindakan_bedah_simpan tanpa 'informed_consent' -> pesan galat, count tetap
    def test_non_invasif_tanpa_consent_tetap_tersimpan(self):  # informed_consent False, informed_consent_at None
    def test_checkbox_form_dibaca_view(self):  # POST dengan informed_consent='on' -> True
    def test_tes_lama_yang_membuat_tindakan_invasif_memakai_consent(self):  # TindakanBase.data() bawaan memuat informed_consent True
```

- [ ] **Step 2: Run** `PYTHONUTF8=1 python manage.py test pasien.tests_bedah_indikator.ConsentTindakanTest -v 2` → Expected: FAIL (field belum ada).
- [ ] **Step 3: Implement** field dan migrasi aditif; `catat_tindakan` mengisi `informed_consent=bool(data.get('informed_consent'))` dan `informed_consent_at` (hanya bila True); tolak simpan untuk `master.invasif` tanpa consent; `_data_dari_post` menambah `'informed_consent': post.get('informed_consent') == 'on'`; checkbox "Informed consent diberikan sebelum tindakan" tampil untuk semua master dan wajib (atribut `required` melalui JS) hanya untuk master invasif. Perbarui `TindakanBase.data()` dan tes lama lain yang membuat tindakan invasif agar mengirim consent.
- [ ] **Step 4: Run** modul di atas plus `PYTHONUTF8=1 python manage.py test pasien.tests_tindakan_poli_master pasien.tests_tindakan_poli_timeout_billing pasien.tests_tindakan_ui pasien.tests_poli_panduan pasien.tests_poli_tindakan_schema` → Expected: PASS.
- [ ] **Step 5: Commit** `feat(pasien): informed consent wajib per tindakan invasif bedah minor` (trailer wajib).

### Task 1.3: Pengumpan indikator Bedah (02, 04, 05) pada finalisasi

**Files:**
- Create: `pasien/services/indikator_bedah.py`
- Modify: `pasien/services/igd_finalization.py` (`_finished_rajal_visits` baris 393, `_write_indicator` baris 408, cabang Bedah baris ~436)
- Test: `pasien/tests_bedah_indikator.py` (kelas `PengumpanIndikatorBedahTest`)

**Interfaces:**
- Consumes: `_waiting_minutes(visit)`, `_month_bounds(now)` (`igd_finalization`), `IndikatorMutu.kode_indikator`, `VerifikasiCppt`, `CpptRevision`, `verification_state_at` (`pasien/services/professional_cppt.py:119`), `TindakanBedahPoli.informed_consent` (Task 1.2; indikator 04 memakai field ini).
- Produces: `indikator_bedah.hitung_indikator_bedah(visit, now) -> dict[str, int]` (kode indikator ke pk `CatatanIndikator`); `igd_finalization._write_indicator_angka(kode, now, numerator, denominator, catatan) -> CatatanIndikator | None`; `_finished_rajal_visits(unit_id, now, service_line=RAJAL_JANTUNG_SERVICE_LINE)` (parameter ketiga baru, bawaan menjaga Jantung).

Aturan hitung (per bulan berjalan, hitung ulang seluruh bulan, bukan tambah buta; kunjungan FINAL service_line `RAJAL_BEDAH`):
- **IMU-POLBED-02**: N = Σ menit `_waiting_minutes` kunjungan yang terukur, D = jumlah kunjungan terukur (rerata menit; `nilai_capaian` = N/D × 1). Diputuskan S3: penyebut adalah kunjungan selesai yang waktu tunggunya terukur; kunjungan dengan waktu tunggu tidak terukur (nilai kosong) dilewati, sama dengan pola Jantung.
- **IMU-POLBED-04**: N = `TindakanBedahPoli(invasif=True, informed_consent=True)`, D = semua `TindakanBedahPoli(invasif=True)` pada kunjungan itu. Batasan "sebelum tindakan" tidak dapat dibuktikan (S2) dan dicatat di profil indikator (`metode_pengumpulan`, Task 1.1) serta di `catatan` `CatatanIndikator`.
- **IMU-POLBED-05**: N = CPPT kunjungan itu yang punya `VerifikasiCppt` dengan `verification_state_at(note.verifikasi_due_at, performed_at) == 'TEPAT'`, D = semua CPPT kunjungan itu. CPPT lama tanpa baris verifikasi dihitung tidak patuh.
- Indikator 01, 03, 06, 07, 08 tidak diumpan (diisi manual lewat form `CatatanIndikator`). Baris indikator tidak ada atau D = 0 → dilewati (pola Jantung).

- [ ] **Step 1: Write the failing tests** (`call_command('seed_indikator_unit_bedah')` di `setUp`; helper `selesaikan(menit, ...)` membuat `KunjunganPasien` + `IgdAssessmentWorkflow(service_line='RAJAL_BEDAH', status='FINAL')` + `CPPT(status='SIGNED', tanggal=registrasi + menit)`):

```python
def test_waktu_tunggu_rerata_menit(self):
    self.selesaikan(30); self.selesaikan(50)
    hasil = _record_unit_indicators(self.visit_b, timezone.now())
    rec = CatatanIndikator.objects.get(indikator__kode_indikator='IMU-POLBED-02', bulan=m, tahun=y)
    self.assertEqual((rec.nilai_numerator, rec.nilai_denominator), (Decimal('80'), Decimal('2')))
    self.assertEqual(rec.nilai_capaian, Decimal('40'))
    self.assertEqual(hasil['IMU-POLBED-02'], rec.pk)
def test_kunjungan_tanpa_cppt_signed_tidak_dihitung(self)        # D tetap 2
def test_consent_tindakan_invasif_satu_dari_dua(self)            # N=1, D=2, capaian 50; baris tanpa consent dibuat lewat ORM langsung (layanan menolaknya sejak Task 1.2)
def test_tindakan_non_invasif_tidak_masuk_penyebut(self)
def test_cppt_terverifikasi_dalam_24_jam(self)                   # 1 TEPAT, 1 TERLAMBAT, 1 tanpa verifikasi: N=1, D=3
def test_dihitung_ulang_bukan_ditambah(self)                     # panggil dua kali: D tidak berlipat
def test_indikator_manual_tidak_diumpan(self)                    # 01,03,06,07,08 tidak punya CatatanIndikator
def test_tanpa_seed_dilewati_dan_hasil_kosong(self)              # hasil == {}
def test_jantung_tidak_berubah(self)                             # kunjungan Jantung: kunci IMU-POLJAN-*, tidak ada IMU-POLBED-*
```

- [ ] **Step 2: Run** `PYTHONUTF8=1 python manage.py test pasien.tests_bedah_indikator.PengumpanIndikatorBedahTest -v 2` → Expected: FAIL (cabang Bedah mengembalikan `{}`).
- [ ] **Step 3: Implement**
  - Di `igd_finalization.py`: `_write_indicator_angka` memuat inti `update_or_create` (D ≤ 0 → `None`); `_write_indicator` dipertahankan dan memanggilnya (`numerator=sum(patuh)`, `denominator=len(patuh)`), perilaku Jantung identik. `_finished_rajal_visits` menerima `service_line`.
  - Ganti `return {}` pada cabang Bedah `_record_unit_indicators` dengan impor lokal `from pasien.services.indikator_bedah import hitung_indikator_bedah` (impor lokal mencegah siklus) dan `return hitung_indikator_bedah(visit, now)`.
  - `indikator_bedah.py`: tiga fungsi privat `_waktu_tunggu`, `_consent`, `_cppt` + `hitung_indikator_bedah`; konstanta `KODE_WAKTU_TUNGGU='IMU-POLBED-02'`, `KODE_CONSENT='IMU-POLBED-04'`, `KODE_CPPT='IMU-POLBED-05'`; catatan indikator menyebut dasar hitung dan batasan consent.
- [ ] **Step 4: Run** modul baru + `PYTHONUTF8=1 python manage.py test pasien.tests_poli_langkah10_f7 pasien.tests_bedah_step10 -v 1` → Expected: PASS (Jantung tidak berubah).
- [ ] **Step 5: Commit** `feat(pasien): umpan indikator mutu unit Poli Bedah saat finalisasi`.

### Task 1.4: Laporan Tindakan Bedah Minor (PDF bukti PAB)

**Files:**
- Modify: `pasien/services/bedah_dokumen.py` (tambah `bangun_laporan_tindakan`, `DOKUMEN_TAMBAHAN`, perluas `dokumen_bukti_bab`)
- Modify: `pasien/bedah_dokumen_views.py` (view `bedah_laporan_tindakan_pdf`)
- Modify: `pasien/urls.py` (setelah baris 56)
- Modify: `templates/pasien/_poli_tindakan_bedah.html` (tautan "Laporan PDF" per baris tindakan)
- Test: `pasien/tests_bedah_laporan_tindakan.py`

**Interfaces:**
- Consumes: `bedah_dokumen._bangun`, `_identitas`, `_kosong`, `_tgl`, `profil_rs_bedah`; `TindakanBedahPoli`, `PemakaianBmhp`; `pasien.ibs_views._kunjungan_bedah(request, pk, tulis=False)`.
- Produces: `bedah_dokumen.bangun_laporan_tindakan(tindakan: TindakanBedahPoli, visit, rs) -> bytes`; URL name `pasien:bedah_laporan_tindakan_pdf` (`kunjungan/<int:pk>/tindakan-bedah/<int:tid>/laporan/pdf/`); `bedah_dokumen.DOKUMEN_TAMBAHAN` (tuple dict `kode`, `judul`, `bab: tuple`); `dokumen_bukti_bab` ikut memuat judul dokumen tambahan yang tersedia (dipakai Task 1.5).

Isi PDF (spec B3): identitas pasien, tindakan dan kode ICD-9, sisi/regio, jumlah lesi, mini time-out 4 butir beserta waktu dan petugas (`timeout_at`, `timeout_oleh`), pelaksana dan supervisor, BMHP terpakai, pesanan PA (`pesanan_pa`), catatan. Isian kosong tertulis `Tidak dicatat` (bukan `-`). Tidak ada nomor EP dalam teks. `tindakan.pk` milik kunjungan lain → 404.

- [ ] **Step 1: Write the failing test**

```python
class LaporanTindakanTest(TindakanBase):
    def test_pdf_memuat_semua_isian_spec(self):
        t = self.catat(**INVASIF)
        res = self.client.get(reverse('pasien:bedah_laporan_tindakan_pdf', args=[self.visit_b.pk, t.pk]))
        self.assertEqual(res.status_code, 200); isi = teks(res.content)
        for butir in ('86.04', 'Benar Pasien', 'Benar Tindakan', 'Benar Sisi', 'Kesiapan Alat', 'Pelaksana'):
            self.assertIn(butir, isi)
    def test_isian_kosong_bertuliskan_tidak_dicatat(self):   # regio '' -> 'Tidak dicatat'
    def test_pesanan_pa_dan_bmhp_tampil_bila_ada(self):
    def test_tindakan_kunjungan_lain_404(self):
    def test_kunjungan_jantung_ditolak(self):                # 403/404
    def test_terindeks_ke_bab_pab(self):                     # dokumen_bukti_bab(visit, wf)['PAB'] memuat 'Laporan Tindakan Bedah Minor' hanya bila ada tindakan
```

- [ ] **Step 2: Run** `PYTHONUTF8=1 python manage.py test pasien.tests_bedah_laporan_tindakan -v 2` → Expected: FAIL (route belum ada).
- [ ] **Step 3: Implement** signature di atas; `DOKUMEN_TAMBAHAN` entri pertama `{'kode': 'LAPORAN_TINDAKAN', 'judul': 'Laporan Tindakan Bedah Minor', 'bab': ('PAB',)}`; fungsi privat `_tersedia_tambahan(kode, visit, workflow) -> bool` (`LAPORAN_TINDAKAN`: ada `visit.tindakan_bedah_poli`). `dokumen_bukti_bab` menambahkan judul ke tiap bab entri yang tersedia setelah loop 7 dokumen yang ada. `DOKUMEN_BEDAH` (tujuh dokumen) dan `daftar_dokumen` tidak diubah (tes `test_tujuh_dokumen_terdaftar...` tetap).
- [ ] **Step 4: Run** modul + `PYTHONUTF8=1 python manage.py test pasien.tests_bedah_dokumen pasien.tests_tindakan_ui pasien.tests_poli_langkah10_f7` → Expected: PASS (S16: tes dokumen Bedah dan tes f7 Jantung dijalankan ulang tanpa mengubah harapan Jantung).
- [ ] **Step 5: Commit** `feat(pasien): laporan tindakan bedah minor sebagai bukti PAB`.

### Task 1.5: PDF Laporan Insiden Unit dan dokumen terindeks e-Consent dan Bukti Edukasi

**Files:**
- Modify: `pasien/services/bedah_dokumen.py` (`bangun_laporan_insiden`, entri `DOKUMEN_TAMBAHAN`, `_tersedia_tambahan`)
- Modify: `pasien/bedah_dokumen_views.py` (view `bedah_insiden_pdf`)
- Modify: `pasien/urls.py`, `pasien/poli_workflow_views.py` (`_step10_context` memuat tautan dokumen tambahan), `templates/pasien/poli_workflow.html` (daftar dokumen Langkah 10)
- Test: `pasien/tests_bedah_dokumen_bukti.py`

**Interfaces:**
- Consumes: `InsidenKeselamatan` lewat `visit.insiden_otomatis` (dibuat `igd_finalization._record_incident`), `JadwalOperasi.consent`, langkah 9 `edukasi_topik_bedah`.
- Produces: `bedah_dokumen.bangun_laporan_insiden(insiden, visit, rs) -> bytes`; URL `pasien:bedah_insiden_pdf` (`kunjungan/<int:pk>/dokumen-bedah/insiden/pdf/`, 404 bila kunjungan belum punya insiden otomatis); `DOKUMEN_TAMBAHAN` bertambah tiga entri: `LAPORAN_INSIDEN` bab `('PMKP','SKP')`, `E_CONSENT_OPERASI` bab `('PAB','HPK')` (tersedia bila `jadwal.consent.exists()`), `BUKTI_EDUKASI` bab `('KE',)` (tersedia bila `edukasi_topik_bedah` terisi; tautan memakai `pasien:poli_edukasi_pdf`).

Perlu diperhatikan (S16): `sumber_ada('PAB'|'HPK'|'KE'|'SKP')` bergantung pada `dokumen_bukti_bab`; setelah perluasan, aturan EP kondisional PAB ikut aktif bila ada tindakan. Ini perilaku yang dimaksud spec dan dikunci tesnya.

- [ ] **Step 1: Write the failing test**

```python
def test_pdf_insiden_memuat_kronologi_dan_identitas_kunjungan_ini(self)
def test_insiden_kunjungan_lain_tidak_pernah_tercetak(self)       # nama pasien lain tidak ada di teks
def test_tanpa_insiden_404(self)
def test_bukti_bab_pmkp_dan_skp_memuat_laporan_insiden(self)
def test_bukti_bab_pab_dan_hpk_memuat_e_consent_bila_ada_consent(self)
def test_bukti_bab_ke_memuat_bukti_edukasi_bila_ada_topik(self)
def test_tanpa_sumber_bab_tidak_muncul(self)                       # 'PMKP' not in dokumen_bukti_bab(...) tanpa insiden
def test_jantung_tidak_berubah(self)                               # tes tests_poli_langkah10_f7 hijau; bedah_dokumen hanya dipanggil untuk Bedah
```

- [ ] **Step 2: Run** `PYTHONUTF8=1 python manage.py test pasien.tests_bedah_dokumen_bukti -v 2` → Expected: FAIL.
- [ ] **Step 3: Implement** sesuai Interfaces; isi PDF insiden: jenis, tanggal/waktu, lokasi, deskripsi, tindakan segera, keparahan, status investigasi (dari `InsidenKeselamatan`).
- [ ] **Step 4: Run** modul + `PYTHONUTF8=1 python manage.py test pasien.tests_bedah_dokumen pasien.tests_poli_langkah10_f7` → Expected: PASS tanpa mengubah harapan Jantung (S16). Efek samping sah: `sumber_ada(...)` dan `dokumen_bukti_bab` Bedah berubah karena dokumen terindeks bertambah; harapan tes Bedah yang bergantung padanya diperbarui, harapan Jantung tidak.
- [ ] **Step 5: Commit** `feat(pasien): PDF laporan insiden unit dan dokumen bukti terindeks e-Consent dan edukasi`.

### Task 1.6: Seragamkan label modal konsul (B14)

Di kode dropdown modal konsul memakai "Poli Bedah" (bukan "Poli Bedah Umum"); label `POLIKLINIK_CHOICES` sudah "Poli Spesialis Bedah" (migrasi 0064). Diputuskan S6: hanya label tampilan yang diubah, nilai opsi tetap.

**Files:**
- Modify: `templates/pasien/_rajal_row_modals.html:225`
- Test: `pasien/tests_bedah_dasbor.py` (tambah satu tes)

**Interfaces:** Consumes `layanan_unit.resolve_code('Poli Bedah', ...)` (nilai opsi `Poli Bedah` tetap supaya alias terselesaikan). Produces: tidak ada.

- [ ] **Step 1: Write the failing test** `test_modal_konsul_memakai_label_poli_spesialis_bedah`: render dasbor rawat jalan dengan satu kunjungan, `assertContains(resp, '<option value="Poli Bedah">Poli Spesialis Bedah</option>', html=False)`; `assertNotContains(resp, '>Poli Bedah</option>')`; opsi Bedah Saraf dan Orthopedi tidak berubah.
- [ ] **Step 2: Run** `PYTHONUTF8=1 python manage.py test pasien.tests_bedah_dasbor -v 2` → Expected: FAIL.
- [ ] **Step 3: Implement** ganti teks opsi, nilai tetap `Poli Bedah`.
- [ ] **Step 4: Run** modul sama + `pasien.tests_poli_rme_antrean` → Expected: PASS.
- [ ] **Step 5: Commit** `fix(pasien): label modal konsul Poli Spesialis Bedah`.

### Penutup Fase 1

- [ ] Regresi berurutan: `pasien`, `klinis`, `akreditasi`, `accounts` (perintah baku) → Expected: hijau (kegagalan sdm di luar cakupan).
- [ ] `python manage.py migrate pasien 0064 && python manage.py migrate` bersih (nomor sementara; migrasi TB-1 diverifikasi pada commit TB-1).
- [ ] Uji peramban: buka Langkah 9 Bedah kelas Bedah Minor, catat tindakan invasif dengan checkbox consent, buka "Laporan PDF"; buka Langkah 10 dan unduh PDF insiden (setelah finalisasi dengan insiden KNC).

---

## Fase 2: Asesmen Pra-Bedah terstruktur dan Surat Pengantar Operasi (B2)

Migrasi: `pasien/migrations/0066_asesmen_pra_bedah.py`, `pasien/migrations/0067_rls_asesmen_pra_bedah.py`.

### Task 2.1: Model `AsesmenPraBedah` dan kolom surat pada `JadwalOperasi`

**Files:**
- Modify: `pasien/ibs_models.py` (kelas `AsesmenPraBedah` baru; kolom baru pada `JadwalOperasi`)
- Modify: `pasien/models.py:2485` (impor `AsesmenPraBedah`)
- Create: `pasien/migrations/0066_asesmen_pra_bedah.py`, `pasien/migrations/0067_rls_asesmen_pra_bedah.py`
- Test: `pasien/tests_bedah_prabedah_model.py`

**Interfaces:**
- Consumes: `JadwalOperasi`, `settings.AUTH_USER_MODEL`.
- Produces: konstanta pilihan di `ibs_models` (`MALLAMPATI_CHOICES` I sampai IV, `ASA_CHOICES` I sampai IV, `CAPRINI_CHOICES` `RENDAH/SEDANG/TINGGI`, `KESIMPULAN_PRABEDAH_CHOICES` `LAIK/LAIK_CATATAN/TUNDA`, `METS_CHOICES` `LT4/GTE4`, `KOMORBID_CHOICES`, `KOMPLIKASI_ANESTESI_CHOICES`, `KATEGORI_OPERASI_CHOICES` `MAYOR/SEDANG/MINOR`); model `AsesmenPraBedah` (OneToOne `jadwal`, related_name `asesmen_pra_bedah`); kolom `JadwalOperasi.nomor_surat` (`CharField(30, blank, default='')`, unik bersyarat bila tidak kosong), `kategori_operasi` (blank), `asisten_operator` (150), `dokter_anestesi` (150).

Kolom `AsesmenPraBedah` (isian formulir DOC-BED-01 bagian B sampai D): `riwayat_operasi_ada`, `riwayat_operasi_jenis`, `riwayat_operasi_tahun`, `riwayat_komplikasi` (`TIDAK/MUAL_MUNTAH/SULIT_JALAN_NAPAS/LAINNYA`), `riwayat_komplikasi_lain`; `komorbid` (JSON daftar kode: `HIPERTENSI, DM, JANTUNG, ASMA_PPOK, GINJAL_HEPAR, KOAGULASI, LAINNYA`), `komorbid_lain`; `puasa_padat_terakhir`, `puasa_cair_terakhir` (DateTime null), `puasa_memenuhi` (Boolean null); `gcs_e` 1 sampai 4, `gcs_v` 1 sampai 5, `gcs_m` 1 sampai 6, `jalan_napas_paten`, `mallampati`, `gigi_palsu_perhiasan` (`TIDAK/YA_DILEPAS`); `bunyi_jantung` (`NORMAL/BISING`), `suara_napas` (`VESIKULER/RONKI/WHEEZING`), `mets`; `riwayat_perdarahan`, `caprini` (kategori saja, tanpa kalkulator skor); `lab_hb`, `lab_leukosit`, `lab_trombosit`, `lab_gds`, `lab_pt_aptt_inr`, `lab_ur_cr`, `lab_penunjang_teks` (CharField, teks bebas agar tidak mengarang rentang); `asa`, `kesimpulan`, `rencana_persiapan`; `pengkaji`/`pengkaji_at`, `dpjp`/`dpjp_at` (FK user null + waktu); `created_at`, `updated_at`.

- [ ] **Step 1: Write the failing test**

```python
def test_satu_asesmen_per_jadwal(self)                 # buat dua untuk jadwal sama -> IntegrityError
def test_rentang_gcs(self)                             # full_clean menolak gcs_e=5, gcs_v=6, gcs_m=7
def test_pilihan_mallampati_asa_caprini_kesimpulan_persis_docx(self)
    # asa == ('I','II','III','IV'); caprini == ('RENDAH','SEDANG','TINGGI'); kesimpulan == ('LAIK','LAIK_CATATAN','TUNDA')
def test_nomor_surat_unik_bila_terisi(self)            # dua jadwal nomor kosong boleh; dua nomor sama IntegrityError
def test_rls_migrasi_bisa_dibalik(self)                # migrate pasien 0065 lalu maju kembali tidak error (dijalankan di langkah verifikasi)
```

- [ ] **Step 2: Run** `PYTHONUTF8=1 python manage.py test pasien.tests_bedah_prabedah_model -v 2` → Expected: FAIL (model belum ada).
- [ ] **Step 3: Implement** model dan `makemigrations pasien -n asesmen_pra_bedah`; salin pola `0063_rls_tindakan_poli_bedah.py` dengan `TABEL = ('AsesmenPraBedah',)` untuk `0067_rls_asesmen_pra_bedah.py` (dependensi `0066_asesmen_pra_bedah`).
- [ ] **Step 4: Run** modul + `python manage.py makemigrations --check --dry-run` → Expected: PASS.
- [ ] **Step 5: Commit** `feat(pasien): model asesmen pra-bedah dan kolom surat pengantar operasi`.

### Task 2.2: Layanan asesmen pra-bedah dan usulan status puasa

**Files:**
- Create: `pasien/services/asesmen_pra_bedah.py`
- Test: `pasien/tests_bedah_prabedah_service.py`

**Interfaces:**
- Consumes: `AsesmenPraBedah`, `JadwalOperasi`, `ibs._boleh_menulis`-setara (peran `DPJP`/`PERAWAT` lewat `poli_rbac.resolve_role`), `AuditLog`.
- Produces:
  - `simpan_asesmen(jadwal, user, data: dict) -> AsesmenPraBedah` (`@transaction.atomic`; kunci tak dikenal ditolak `ValidationError`; pilihan divalidasi terhadap konstanta Task 2.1; ditolak bila `dpjp_at` sudah terisi).
  - `tandatangani(asesmen, user, peran: str) -> AsesmenPraBedah` (`peran` `'PENGKAJI'` untuk perawat atau DPJP, `'DPJP'` hanya DPJP episode dan hanya bila `kesimpulan` terisi; mengisi user dan `timezone.now()`).
  - `usulan_puasa(jadwal, padat_terakhir: datetime | None, cair_terakhir: datetime | None) -> dict` dengan kunci `padat_jam`, `cair_jam` (float atau `None`), `memenuhi` (bool atau `None`), `alasan` (list str).
  - Konstanta `PUASA_CAIR_MIN_JAM = 2` dan `PUASA_PADAT_MIN_JAM = 6` ("sesuai pedoman puasa praoperasi ASA", [konfirmasi]).

Algoritma `usulan_puasa` (tidak ditentukan tanda tangan):

```python
rencana = timezone.make_aware(datetime.combine(jadwal.tanggal_operasi, jadwal.jam_mulai))
def selisih(waktu): return (rencana - waktu).total_seconds() / 3600 if waktu else None
cair, padat = selisih(cair_terakhir), selisih(padat_terakhir)
alasan = []
if cair is not None and cair < PUASA_CAIR_MIN_JAM: alasan.append(f'Cairan bening terakhir kurang dari {PUASA_CAIR_MIN_JAM} jam sebelum jadwal.')
if padat is not None and padat < PUASA_PADAT_MIN_JAM: alasan.append(f'Makan padat terakhir kurang dari {PUASA_PADAT_MIN_JAM} jam sebelum jadwal.')
memenuhi = None if cair is None or padat is None else not alasan   # ≥ inklusif
```

Centang `puasa_memenuhi` tetap manual: `simpan_asesmen` tidak menimpanya dari usulan.

- [ ] **Step 1: Write the failing tests**

```python
def test_usulan_puasa_batas_tepat_memenuhi(self)        # padat tepat 6 jam, cair tepat 2 jam -> memenuhi True
def test_usulan_puasa_padat_kurang_enam_jam(self)       # 5 jam 59 menit -> False, alasan memuat 'Makan padat'
def test_usulan_puasa_cair_kurang_dua_jam(self)
def test_usulan_puasa_tanpa_waktu_none(self)            # salah satu waktu None -> memenuhi None
def test_centang_memenuhi_tetap_manual(self)            # usulan False tetapi data puasa_memenuhi True tersimpan True
def test_perawat_dan_dpjp_boleh_menyimpan_kasir_tidak(self)
def test_pilihan_di_luar_docx_ditolak(self)             # mallampati 'V', asa 'V', caprini 'SANGAT_TINGGI', kesimpulan 'BATAL'
def test_tanda_tangan_dpjp_mengunci_asesmen(self)       # setelah DPJP ttd, simpan_asesmen -> ValidationError
def test_ttd_dpjp_butuh_kesimpulan(self)
def test_ttd_dpjp_hanya_dpjp_episode(self)              # perawat PermissionDenied
def test_jadwal_batal_tidak_dapat_diubah(self)
```

- [ ] **Step 2: Run** `PYTHONUTF8=1 python manage.py test pasien.tests_bedah_prabedah_service -v 2` → Expected: FAIL.
- [ ] **Step 3: Implement** sesuai Interfaces; catat `AuditLog` (`CREATE`/`UPDATE` `AsesmenPraBedah`).
- [ ] **Step 4: Run** modul sama → Expected: PASS.
- [ ] **Step 5: Commit** `feat(pasien): layanan asesmen pra-bedah dengan usulan status puasa`.

### Task 2.3: Form dan layar asesmen pra-bedah di Langkah 9

**Files:**
- Modify: `pasien/forms_ibs.py` (`AsesmenPraBedahForm`)
- Modify: `pasien/ibs_views.py` (`ibs_asesmen_pra_bedah`, `ibs_asesmen_tanda_tangan`)
- Modify: `pasien/urls.py` (setelah baris 53)
- Modify: `pasien/poli_workflow_views.py` (`_ibs_context` memuat `asesmen`, `usulan_puasa`)
- Modify: `templates/pasien/_poli_ibs.html`
- Test: `pasien/tests_bedah_prabedah_ui.py`

**Interfaces:**
- Consumes: `simpan_asesmen`, `tandatangani`, `usulan_puasa` (Task 2.2); `IbsHttpBase.url()`.
- Produces: URL `pasien:ibs_asesmen_pra_bedah` (`kunjungan/<pk>/ibs/asesmen-pra-bedah/`, POST) dan `pasien:ibs_asesmen_tanda_tangan` (`.../ibs/asesmen-pra-bedah/tanda-tangan/<peran>/`, POST, `peran` ∈ `pengkaji|dpjp`); bagian layar bertanda `data-poli-asesmen-prabedah` di `_poli_ibs.html` yang menampilkan usulan puasa sebagai teks "Usulan sistem" di sebelah centang manual.

- [ ] **Step 1: Write the failing tests**

```python
def test_dpjp_menyimpan_asesmen_lewat_form(self)            # POST -> 302, AsesmenPraBedah ada, mallampati 'II'
def test_layar_menampilkan_usulan_puasa_dan_centang_manual(self)
def test_perawat_dapat_menyimpan_tetapi_tidak_menandatangani_sebagai_dpjp(self)   # POST peran dpjp -> 403
def test_kunjungan_jantung_ditolak(self)                    # 403/404, tidak ada baris
def test_metode_get_ditolak_405(self)
def test_data_tidak_sah_memberi_pesan_dan_tidak_menyimpan(self)  # asa='V'
```

- [ ] **Step 2: Run** `PYTHONUTF8=1 python manage.py test pasien.tests_bedah_prabedah_ui -v 2` → Expected: FAIL.
- [ ] **Step 3: Implement** mengikuti pola `ibs_simpan`/`_aksi` (`_kunjungan_bedah(request, pk, tulis=True)`, `_pesan_galat`, `_kembali`); checkbox komorbid multi; waktu puasa memakai `datetime-local`.
- [ ] **Step 4: Run** modul sama + `pasien.tests_ibs_form` → Expected: PASS.
- [ ] **Step 5: Commit** `feat(pasien): layar asesmen pra-bedah terstruktur di Langkah 9`.

### Task 2.4: PDF asesmen pra-bedah membaca model

**Files:**
- Modify: `pasien/services/bedah_dokumen.py` (`_asesmen_pra_bedah` baris 318, `_bangun` menerima `ttd_isi` opsional)
- Test: `pasien/tests_bedah_dokumen.py` (tambah kelas `AsesmenPraBedahPdfTest`)

**Interfaces:**
- Consumes: `AsesmenPraBedah`, `_jadwal(visit)`.
- Produces: `_asesmen_pra_bedah(visit, workflow, rs) -> bytes` yang memakai model bila ada; bila belum ada, perilaku lama ditambah baris `Asesmen pra-bedah belum diisi`.

Isi PDF mengikuti DOC-BED-01: bagian B (riwayat operasi/anestesi, komorbid, status puasa tiga isian, TTV), C (GCS E/V/M, jalan napas, Mallampati, gigi palsu/perhiasan, bunyi jantung, suara napas, METs, riwayat perdarahan, Caprini), D (Hb, Leukosit, Trombosit, GDS, PT/APTT/INR, Ur/Cr, EKG/Ro/USG, ASA, kesimpulan, rencana persiapan), blok tanda tangan: `Nama pengkaji`/`DPJP` dengan `Timestamp` dari `pengkaji_at`/`dpjp_at`.

- [ ] **Step 1: Write the failing tests**

```python
def test_pdf_memuat_isian_model(self)                   # 'Mallampati', 'II', 'ASA III', 'Laik dengan catatan', 'Hb', nama pengkaji
def test_tanda_tangan_memuat_nama_dan_waktu_penandatangan(self)
def test_tanpa_model_memakai_data_langkah_dan_tanda_belum_diisi(self)  # 'Asesmen pra-bedah belum diisi'
def test_ketersediaan_dokumen_tidak_berubah(self)       # gerbang _tersedia ASESMEN_PRA_BEDAH sama seperti sebelumnya
```

- [ ] **Step 2: Run** `PYTHONUTF8=1 python manage.py test pasien.tests_bedah_dokumen.AsesmenPraBedahPdfTest -v 2` → Expected: FAIL.
- [ ] **Step 3: Implement** cabang model vs fallback di `_asesmen_pra_bedah`; label pilihan lewat peta konstanta Task 2.1.
- [ ] **Step 4: Run** `PYTHONUTF8=1 python manage.py test pasien.tests_bedah_dokumen` → Expected: PASS (26 tes lama tetap hijau).
- [ ] **Step 5: Commit** `feat(pasien): PDF asesmen pra-bedah membaca model terstruktur`.

### Task 2.5: Surat Pengantar Operasi (DOC-BED-02): nomor surat, kategori, tim, checklist 7 butir

**Files:**
- Modify: `pasien/services/ibs.py` (`_bersihkan` baris 52, `buat_jadwal` baris 129, `butir_daftar_periksa` baris 265; fungsi `nomor_surat_berikut(tahun)`)
- Modify: `pasien/forms_ibs.py` (`kategori_operasi`, `asisten_operator`, `dokter_anestesi`)
- Modify: `pasien/ibs_views.py` (`ibs_surat_pengantar`), `templates/pasien/cetak_surat_pengantar_operasi.html`, `templates/pasien/_poli_ibs.html`
- Modify (tes lama): `pasien/tests_ibs_form.py` (`lengkapi` mengisi asesmen final)
- Test: `pasien/tests_bedah_surat_operasi.py`

**Interfaces:**
- Consumes: `AsesmenPraBedah` (Task 2.1) dan `tandatangani`/`simpan_asesmen` (Task 2.2).
- Produces: `ibs.nomor_surat_berikut(tahun: int) -> str` (`SPO-BED-{TAHUN}-{NNNN}`); `JadwalOperasi.nomor_surat` terisi otomatis saat `buat_jadwal`; butir daftar periksa baru `ASESMEN_PRA_BEDAH` (otomatis, terpenuhi bila asesmen ada dan `dpjp_at` terisi), `AKSES_IV` ("Akses IV terpasang", manual), `PROTESA_DILEPAS` ("Pelepasan protesa/perhiasan", manual). Tujuh butir checklist surat: `CONSENT_BEDAH`, `ASESMEN_PRA_BEDAH`, `HASIL_PRAOP`, `PUASA_DIPENUHI`, `AKSES_IV`, `DARAH_SIAP` (bersyarat), `PROTESA_DILEPAS`.

Penomoran (algoritma tidak ditentukan tes):

```python
def nomor_surat_berikut(tahun):
    awalan = f'SPO-BED-{tahun}-'
    terakhir = (JadwalOperasi.objects.filter(nomor_surat__startswith=awalan)
                .order_by('-nomor_surat').values_list('nomor_surat', flat=True).first())
    return f'{awalan}{(int(terakhir[len(awalan):]) + 1) if terakhir else 1:04d}'
```

`buat_jadwal`: tetapkan nomor di dalam `transaction.atomic` yang sudah ada; bungkus `JadwalOperasi.objects.create` dalam loop maksimal 5 kali dengan savepoint (`transaction.atomic()` bersarang), tangkap `IntegrityError` pada `nomor_surat` lalu hitung ulang. Baris `BATAL` tetap menyimpan nomornya sehingga nomor tidak dipakai ulang. `kategori_operasi` boleh kosong (surat menulis "Belum ditetapkan"), supaya POST lama tanpa kategori tetap sah.

- [ ] **Step 1: Write the failing tests**

```python
def test_nomor_surat_berurutan_per_tahun(self)             # 'SPO-BED-%d-0001', lalu '-0002'
def test_nomor_tidak_dipakai_ulang_setelah_jadwal_batal(self)
def test_nomor_tidak_terbit_bila_validasi_gagal(self)
def test_tahun_berbeda_mulai_dari_0001(self)               # nomor_surat_berikut(2027) == 'SPO-BED-2027-0001' bila tidak ada baris 2027
def test_nomor_ganda_ditolak_basis_data(self)
def test_surat_memuat_nomor_kategori_asisten_dan_anestesi(self)   # 'Bedah Mayor', nama asisten, 'Dokter Anestesi'
def test_checklist_surat_tujuh_butir_cocok_daftar_periksa(self)
def test_butir_asesmen_pra_bedah_otomatis_menunggu_ttd_dpjp(self)
def test_finalisasi_ditolak_tanpa_asesmen_final(self)
def test_butir_otomatis_asesmen_tidak_dapat_dicentang_manual(self)
```

- [ ] **Step 2: Run** `PYTHONUTF8=1 python manage.py test pasien.tests_bedah_surat_operasi -v 2` → Expected: FAIL.
- [ ] **Step 3: Implement**; perbarui `tests_ibs_form.IbsHttpBase.lengkapi` agar membuat asesmen dan menandatanganinya (pengkaji dan DPJP) sebelum `finalkan_daftar_periksa` (S9: checklist baru boleh menahan finalisasi daftar periksa jadwal aktif karena data produksi masih dummy; `kategori_operasi` opsional).
- [ ] **Step 4: Run** `PYTHONUTF8=1 python manage.py test pasien.tests_bedah_surat_operasi pasien.tests_ibs_form pasien.tests_ibs_models pasien.tests_bedah_dokumen pasien.tests_bedah_rbac` → Expected: PASS.
- [ ] **Step 5: Commit** `feat(pasien): surat pengantar operasi bernomor SPO-BED dengan checklist tujuh butir`.

### Penutup Fase 2

- [ ] Regresi berurutan `pasien`, `klinis`, `akreditasi`, `accounts`; `python manage.py migrate pasien 0065` lalu `migrate` bersih.
- [ ] Uji peramban: DPJP menjadwalkan operasi, perawat mengisi asesmen pra-bedah, usulan puasa tampil, DPJP menandatangani, daftar periksa final, buka PDF asesmen dan cetak surat pengantar (nomor `SPO-BED-...`).

---

## Fase 3: Pusat Berkas (regulasi eksternal/internal, tautan, draf SPO, kelengkapan, usulan EP) (B5)

Migrasi (nomor sementara): `akreditasi/migrations/0069_regulasi_eksternal_kelengkapan.py`, `akreditasi/migrations/0070_rls_regulasi_kelengkapan.py`. Fase ini tidak bergantung pada Fase 1 dan 2.

### Task 3.1: Model `sumber_regulasi`, `TautanRegulasiEksternal`, `TautanKelengkapanUnit`

**Files:**
- Modify: `akreditasi/models.py` (kelas `EvidenceFile` baris 417; dua model baru)
- Create: `akreditasi/migrations/0069_regulasi_eksternal_kelengkapan.py`, `akreditasi/migrations/0070_rls_regulasi_kelengkapan.py`
- Test: `akreditasi/tests_pusat_berkas_regulasi.py` (kelas `ModelRegulasiTest`)

**Interfaces:**
- Consumes: `EvidenceFile`, model user.
- Produces:
  - `EvidenceFile.sumber_regulasi` (`CharField(max_length=10, blank=True, choices=[('', 'Belum dikelompokkan'), ('EKSTERNAL','Eksternal'), ('INTERNAL','Internal')])`), bermakna hanya untuk `kelompok='REGULASI'`.
  - `TautanRegulasiEksternal(judul CharField(300), nomor CharField(100), url URLField(500, blank), status BERLAKU|DICABUT, pengganti FK self null SET_NULL related_name 'menggantikan', keterangan CharField(200, blank), urutan PositiveInteger)`; `ordering = ['urutan', 'pk']`.
  - `TautanKelengkapanUnit(unit_kode CharField(30), kategori CharField(40, 4 pilihan), berkas FK EvidenceFile CASCADE related_name 'kelengkapan_unit', ditautkan_oleh FK user null, ditautkan_at auto_now_add)`, unik `(unit_kode, kategori, berkas)`.
  - Empat kategori (nilai dan label persis kutipan baris 739 sampai 743, kolom "Kategori Dokumen"): `KREDENSIAL` "Dokumen Kredensial & Legalitas SDM", `FORMULIR_RM` "Formulir & Rekam Medis", `LOGBOOK_INVENTARIS` "Logbook & Daftar Inventaris", `MUTU_KESELAMATAN` "Pencatatan Mutu & Keselamatan".

- [ ] **Step 1: Write the failing test**

```python
def test_sumber_regulasi_bawaan_kosong_dan_pilihan_dua(self)
def test_tautan_regulasi_dicabut_boleh_menunjuk_pengganti(self)
def test_kelengkapan_unik_per_unit_kategori_berkas(self)    # IntegrityError pada duplikat
def test_migrasi_aditif_berkas_lama_tidak_berubah(self)     # EvidenceFile lama: sumber_regulasi == ''
```

- [ ] **Step 2: Run** `PYTHONUTF8=1 python manage.py test akreditasi.tests_pusat_berkas_regulasi.ModelRegulasiTest -v 2` → Expected: FAIL.
- [ ] **Step 3: Implement** model dan `makemigrations akreditasi -n regulasi_eksternal_kelengkapan`; RLS `TABEL = ('TautanRegulasiEksternal', 'TautanKelengkapanUnit')` dengan pola `0065_rls_cp_audit.py` (dependensi `0069_...`).
- [ ] **Step 4: Run** modul + `python manage.py makemigrations --check --dry-run` → Expected: PASS.
- [ ] **Step 5: Commit** `feat(akreditasi): model sumber regulasi, tautan regulasi eksternal, kelengkapan dokumen unit`.

### Task 3.2: Empat tab Pusat Berkas (Regulasi Eksternal, Regulasi Internal, Pedoman, SOP)

**Files:**
- Modify: `akreditasi/pusat_berkas.py` (`TAB`, `tab_valid`, `unggah_berkas`)
- Modify: `akreditasi/pusat_berkas_views.py` (`pusat_berkas` baris 41, `pusat_berkas_unggah` baris 71)
- Modify: `templates/akreditasi/pusat_berkas.html`
- Test: `akreditasi/tests_pusat_berkas_regulasi.py` (`TabUnggahTest`); `akreditasi/tests_pusat_berkas.py` tidak diubah

**Interfaces:**
- Consumes: `pb.unggah_berkas(file_obj, kelompok, user)`.
- Produces: `pb.TAB` tuple `(kode_tab, label, kelompok, sumber)` = `('REGULASI_EKSTERNAL','Regulasi Eksternal','REGULASI','EKSTERNAL')`, `('REGULASI_INTERNAL','Regulasi Internal','REGULASI','INTERNAL')`, `('PEDOMAN','Pedoman','PEDOMAN','')`, `('SOP','SOP','SOP','')`; `pb.tab_valid(nilai, bawaan='REGULASI_INTERNAL') -> str`; `unggah_berkas(file_obj, kelompok, user, sumber_regulasi='')` (parameter keempat opsional); parameter GET dan POST `tab`; POST lama `kelompok=REGULASI` tetap sah (sumber kosong).

Keputusan tampilan: tab "Regulasi Internal" juga memuat berkas REGULASI bersumber kosong (berkas lama dan draf seed belum dikelompokkan; S7). Tab "Regulasi Eksternal" memuat berkas `sumber_regulasi='EKSTERNAL'` ditambah panel tautan (Task 3.3).

- [ ] **Step 1: Write the failing test**

```python
def test_unggah_ke_tab_eksternal_menyimpan_kelompok_regulasi_sumber_eksternal(self)
def test_unggah_ke_tab_internal_menyimpan_sumber_internal(self)
def test_tab_internal_menampilkan_berkas_lama_bersumber_kosong(self)
def test_tab_eksternal_tidak_menampilkan_berkas_internal(self)
def test_tab_pedoman_dan_sop_tidak_menyimpan_sumber(self)    # sumber_regulasi == ''
def test_tab_tidak_dikenal_jatuh_ke_bawaan(self)
def test_post_lama_kelompok_regulasi_tetap_berfungsi(self)
def test_hanya_pengelola_dapat_mengunggah(self)              # staf biasa 403 seperti sebelumnya
```

- [ ] **Step 2: Run** `PYTHONUTF8=1 python manage.py test akreditasi.tests_pusat_berkas_regulasi.TabUnggahTest -v 2` → Expected: FAIL.
- [ ] **Step 3: Implement**; navigasi tab memakai `TAB` menggantikan `kelompok_pilihan`.
- [ ] **Step 4: Run** `PYTHONUTF8=1 python manage.py test akreditasi.tests_pusat_berkas akreditasi.tests_pusat_berkas_regulasi` → Expected: PASS.
- [ ] **Step 5: Commit** `feat(akreditasi): tab regulasi eksternal dan internal pada Pusat Berkas`.

### Task 3.3: Seed tautan regulasi eksternal dengan verifikasi URL

**Files:**
- Create: `akreditasi/pusat_berkas_regulasi.py` (`periksa_tautan`, `seed_tautan_regulasi`; modul ini juga dipakai Task 3.5)
- Create: `akreditasi/management/commands/seed_tautan_regulasi_eksternal.py`
- Modify: `templates/akreditasi/pusat_berkas.html` (panel tautan di tab Regulasi Eksternal; lencana "Dicabut" dan tautan ke pengganti)
- Test: `akreditasi/tests_pusat_berkas_regulasi.py` (`SeedTautanRegulasiTest`, `TampilanTautanTest`)

**Interfaces:**
- Consumes: `TautanRegulasiEksternal` (Task 3.1); `requests` (sudah di `requirements.txt`).
- Produces: `periksa_tautan(url: str, token_wajib: tuple[str, ...], ambil=requests.get) -> tuple[bool, str]` (GET, timeout 15 detik, status 200, judul dari `<title>`, sah bila semua token ada pada judul setelah normalisasi huruf kecil); `seed_tautan_regulasi(ambil=requests.get, url_kmk_1596='', tanpa_jaringan=False) -> list[dict]`; perintah `seed_tautan_regulasi_eksternal [--url-kmk-1596 URL] [--tanpa-jaringan]`.

Data (spec B5; judul, nomor, status, URL disalin dari spec):

| judul | nomor | status | pengganti | URL | token wajib |
|---|---|---|---|---|---|
| PP 47/2021 tentang Penyelenggaraan Bidang Perumahsakitan | PP 47/2021 | DICABUT | PP 28/2024 | https://peraturan.bpk.go.id/Details/161982/pp-no-47-tahun-2021 | `47`, `2021` |
| PP 28/2024 | PP 28/2024 | BERLAKU | | https://peraturan.bpk.go.id/Details/294077/pp-no-28-tahun-2024 | `28`, `2024` |
| KMK HK.01.07/MENKES/1128/2022 tentang Standar Akreditasi RS | HK.01.07/MENKES/1128/2022 | DICABUT | KMK HK.01.07/MENKES/1596/2024 | https://keslan.kemkes.go.id/view_unduhan/59/kepmenkes-nomor-1128-tahun-2022 | `1128`, `2022` |
| KMK HK.01.07/MENKES/1596/2024 | HK.01.07/MENKES/1596/2024 | BERLAKU | | tidak ditulis di kode (B5, S7): diterima lewat argumen `--url-kmk-1596`, lalu judul halamannya diverifikasi (`periksa_tautan`) sebelum disimpan | `1596`, `2024` |

Aturan: setiap URL dibuka dan judulnya diperiksa; URL yang gagal (galat jaringan, status bukan 200, judul tanpa semua token) disimpan kosong dengan `keterangan='tautan belum diverifikasi'`; yang lolos disimpan dengan `keterangan=''`. Dokumen yang dicabut tetap ditampilkan dengan lencana "Dicabut" dan tautan ke pengganti. Idempoten (`update_or_create` per `nomor`); relasi `pengganti` diikat setelah keempat baris ada.

Langkah verifikasi manual KMK 1596/2024 (dijalankan pelaksana, hasilnya jadi argumen perintah, bukan teks di kode):
1. Buka situs resmi Keslan (`https://keslan.kemkes.go.id`) atau JDIH Kemenkes, cari "Keputusan Menteri Kesehatan Nomor HK.01.07/MENKES/1596/2024 tentang Standar Akreditasi Rumah Sakit".
2. Buka halaman hasil dan pastikan judul halaman memuat "1596" dan "2024".
3. Jalankan `python manage.py seed_tautan_regulasi_eksternal --url-kmk-1596 <URL>`. Bila tidak ditemukan atau judul tidak memuat nomor, jalankan tanpa argumen: baris tersimpan kosong dengan keterangan "tautan belum diverifikasi".

- [ ] **Step 1: Write the failing tests** (tanpa jaringan: `ambil` palsu mengembalikan objek berisi `.status_code` dan `.text`):

```python
def test_url_lolos_bila_judul_memuat_semua_token(self)         # <title>PP No 47 Tahun 2021 ...</title> -> (True, judul)
def test_judul_tanpa_token_gagal(self)                        # 'Halaman tidak ditemukan' -> False
def test_status_bukan_200_dan_galat_jaringan_gagal(self)
def test_seed_menulis_empat_baris_dan_pengganti_terikat(self) # PP 47 -> PP 28; KMK 1128 -> KMK 1596
def test_url_gagal_disimpan_kosong_dengan_keterangan(self)    # url == '' dan keterangan == 'tautan belum diverifikasi'
def test_kmk_1596_tanpa_argumen_kosong_dan_tidak_ada_url_bawaan(self)
def test_kmk_1596_dengan_argumen_diverifikasi_dulu(self)
def test_idempoten(self)                                      # dua kali: tetap 4 baris
def test_halaman_menampilkan_lencana_dicabut_dan_tautan_pengganti(self)
def test_tanpa_jaringan_menyimpan_semua_url_kosong(self)      # --tanpa-jaringan
```

- [ ] **Step 2: Run** `PYTHONUTF8=1 python manage.py test akreditasi.tests_pusat_berkas_regulasi.SeedTautanRegulasiTest akreditasi.tests_pusat_berkas_regulasi.TampilanTautanTest -v 2` → Expected: FAIL.
- [ ] **Step 3: Implement** sesuai Interfaces dan tabel; judul diambil dengan regex `<title[^>]*>(.*?)</title>` (DOTALL, IGNORECASE), spasi dinormalisasi.
- [ ] **Step 4: Run** modul sama → Expected: PASS. Jalankan manual `python manage.py seed_tautan_regulasi_eksternal` di dev yang berjaringan dan catat hasil verifikasi tiap URL pada pesan commit.
- [ ] **Step 5: Commit** `feat(akreditasi): seed tautan regulasi eksternal dengan lencana dicabut dan verifikasi URL`.

### Task 3.4: Draf SPO poli Bedah (tiga kelompok SPO)

**Files:**
- Create: `fixtures/draf_spo_poli_bedah.json`
- Create: `akreditasi/management/commands/seed_draf_spo_poli_bedah.py`
- Modify: `akreditasi/management/commands/seed_draf_regulasi_bedah.py` (ekstrak `muat_dokumen(command, path)` dipakai kedua perintah; perilaku lama tetap)
- Test: `akreditasi/tests_pusat_berkas_seed_spo.py`

**Interfaces:**
- Consumes: `buat_pdf(judul, paragraf)` dan `CATATAN` dari `seed_draf_regulasi_bedah`; `EvidenceFile`.
- Produces: perintah `seed_draf_spo_poli_bedah`; tiga `EvidenceFile` `kelompok='SOP'`, `requirement=None`, `status='DRAFT'`, `status_metadata='PERLU_KONFIRMASI'`, nomor dokumen kosong; `seed_draf_regulasi_bedah.muat_dokumen(command, path) -> tuple[int, int]` (dibuat, dilewati).

Isi fixture: tiga dokumen, `judul` persis kepala kelompok pada `docs/sumber/2026-12-12-kutipan-bedah-v23.md` baris 723 sampai 736, `paragraf` = kalimat pengantar ("SPO di poliklinik spesialis bedah disusun agar setiap langkah asuhan klinis, keselamatan pasien, dan dukungan operasional berjalan seragam dan terukur.") lalu tiga butir kelompok itu, disalin persis dari berkas kutipan itu:

| `judul` | `file_name` |
|---|---|
| Alur Pasien & Asuhan Klinis | SPO Alur Pasien dan Asuhan Klinis Poli Bedah.pdf |
| Tindakan Bedah Minor & Keselamatan Pasien | SPO Tindakan Bedah Minor dan Keselamatan Pasien Poli Bedah.pdf |
| PPI, Alat Kesehatan, Logistik & Kondisi Darurat | SPO PPI, Alat Kesehatan, Logistik dan Kondisi Darurat Poli Bedah.pdf |

- [ ] **Step 1: Write the failing test**

```python
def test_tiga_draf_spo_dibuat_kelompok_sop_status_draft(self)
def test_teks_pdf_memuat_kalimat_docx_persis(self)       # 'Penerimaan dan pemanggilan pasien sesuai nomor antrean serta verifikasi identitas pasien.' ada di teks PDF (pypdf)
def test_idempoten_dilewati_bukan_ditimpa(self)          # dua kali: 3 baris; pk tidak berubah
def test_nomor_dokumen_kosong_dan_perlu_konfirmasi(self)
def test_seed_regulasi_lama_tetap_berfungsi(self)        # call_command('seed_draf_regulasi_bedah') sama seperti tes lama
```

- [ ] **Step 2: Run** `PYTHONUTF8=1 python manage.py test akreditasi.tests_pusat_berkas_seed_spo -v 2` → Expected: FAIL.
- [ ] **Step 3: Implement** fixture dan ekstraksi fungsi (bentuk JSON sama dengan `fixtures/draf_regulasi_bedah.json`).
- [ ] **Step 4: Run** `PYTHONUTF8=1 python manage.py test akreditasi.tests_pusat_berkas_seed_spo akreditasi.tests_pusat_berkas_seed` → Expected: PASS.
- [ ] **Step 5: Commit** `feat(akreditasi): seed draf SPO poli Bedah tiga kelompok`.

### Task 3.5: Halaman "Kelengkapan Dokumen Unit Poli Bedah"

**Files:**
- Modify: `akreditasi/pusat_berkas_regulasi.py` (`KATEGORI_KELENGKAPAN`, `status_kelengkapan`, `tautkan_kelengkapan`, `lepas_kelengkapan`)
- Modify: `akreditasi/pusat_berkas_views.py` (`pusat_berkas_kelengkapan`, `pusat_berkas_kelengkapan_tautkan`), `akreditasi/urls.py`, `templates/akreditasi/pusat_berkas.html` (tautan menu)
- Create: `templates/akreditasi/pusat_berkas_kelengkapan.html`
- Test: `akreditasi/tests_pusat_berkas_regulasi.py` (`KelengkapanUnitTest`)

**Interfaces:**
- Consumes: `TautanKelengkapanUnit`, `pb.bisa_lihat`, `pb.bisa_kelola`, `EvidenceFile.status`.
- Produces: `KATEGORI_KELENGKAPAN` (empat entri `kode`, `label`, `contoh`; `contoh` dari kolom "Contoh Isi / Fungsi di Poli Bedah" persis docx); `status_kelengkapan(unit_kode='POLI-BEDAH') -> list[dict]` (`kode`, `label`, `contoh`, `status` ∈ `ADA|DRAF|BELUM`, `berkas`); `tautkan_kelengkapan(unit_kode, kategori, berkas, user) -> tuple[TautanKelengkapanUnit, bool]`; URL `akreditasi:pusat_berkas_kelengkapan` (GET) dan `akreditasi:pusat_berkas_kelengkapan_tautkan` (POST: `kategori`, `berkas_id`, `aksi` `tautkan|lepas`).

Aturan status: `ADA` bila ada berkas tertaut dengan `EvidenceFile.status != 'DRAFT'`; `DRAF` bila ada berkas tertaut tetapi semuanya `DRAFT`; `BELUM` bila tidak ada. Status tidak pernah dihitung dari kemiripan nama; hanya tautan manual. Hanya berkas induk Pusat Berkas (`requirement` kosong, `kelompok` di `KELOMPOK`) yang boleh ditautkan.

- [ ] **Step 1: Write the failing test**

```python
def test_tanpa_tautan_semua_kategori_belum(self)                 # 4 baris 'BELUM'
def test_berkas_draft_menghasilkan_draf(self)
def test_berkas_valid_menghasilkan_ada(self)
def test_campuran_draft_dan_valid_menghasilkan_ada(self)
def test_label_dan_contoh_isi_persis_docx(self)                  # 'Dokumen Kredensial & Legalitas SDM'; contoh memuat 'Bukti STR, SIP, SPK, dan RKK aktif'
def test_hanya_pengelola_dapat_menautkan(self)                   # staf biasa 403; staf boleh GET
def test_tautan_ke_berkas_ep_salinan_ditolak(self)               # requirement terisi: 404
def test_tautan_ganda_tidak_digandakan(self)
def test_halaman_menampilkan_tiga_status_dengan_lencana(self)
```

- [ ] **Step 2: Run** `PYTHONUTF8=1 python manage.py test akreditasi.tests_pusat_berkas_regulasi.KelengkapanUnitTest -v 2` → Expected: FAIL.
- [ ] **Step 3: Implement** halaman dan menu "Kelengkapan Dokumen Unit Poli Bedah" pada barisan tab Pusat Berkas.
- [ ] **Step 4: Run** modul sama + `akreditasi.tests_pusat_berkas` → Expected: PASS.
- [ ] **Step 5: Commit** `feat(akreditasi): halaman kelengkapan dokumen unit Poli Bedah`.

### Task 3.6: Usulan EP setelah unggah (leksikal; AI bila menyala; tautan hanya setelah konfirmasi)

**Files:**
- Modify: `akreditasi/pusat_berkas.py` (`usulkan_ep`)
- Modify: `akreditasi/pusat_berkas_views.py` (`pusat_berkas_tautan` baris 178 menerima `?usulan=1`)
- Modify: `templates/akreditasi/pusat_berkas_tautan.html`, `templates/akreditasi/pusat_berkas.html` (tombol "Usulkan EP")
- Test: `akreditasi/tests_pusat_berkas_regulasi.py` (`UsulanEpTest`)

**Interfaces:**
- Consumes: `ep_sync.lexical_top(ind, n)` (`akreditasi/ep_sync.py:303`), `ai_service.generate_ep_rekomendasi(user, ind)` (`akreditasi/ai_service.py:630`, sudah jatuh ke leksikal bila AI mati), `pb.tautkan_ke_requirement`.
- Produces: `pb.usulkan_ep(berkas, user, n=5) -> list[dict]` (`ep` objek StandardItem, `code`, `skor` float, `alasan` str, `sumber` `LEXICAL|AI`). Objek indikator pengganti: `types.SimpleNamespace(nama_indikator=<nama berkas>, numerator='', denominator='', unit=None, jenis='', kode_indikator='')`. Usulan tidak membuat `EvidenceFile` salinan; tautan hanya lewat POST konfirmasi yang sudah ada (`req_id`).

- [ ] **Step 1: Write the failing test**

```python
def test_usulan_leksikal_saat_ai_mati(self)                       # sumber 'LEXICAL'; kode EP yang cocok ada di hasil
def test_usulan_memakai_ai_bila_menyala_dan_tetap_leksikal_saat_gagal(self)   # mock generate_ep_rekomendasi -> sumber 'AI'
def test_get_usulan_tidak_membuat_tautan(self)                    # EvidenceFile.objects.filter(induk=berkas).count() == 0
def test_usulan_hanya_ep_dalam_cakupan_unit_pengguna(self)
def test_tautan_baru_hanya_setelah_post_konfirmasi(self)
def test_berkas_tanpa_teks_tetap_diusulkan_dari_nama(self)
def test_unggahan_pdf_rusak_tetap_tersimpan_dengan_nomor_kosong(self)    # unggah_berkas dengan bytes bukan PDF: berkas ada, nomor_dokumen == ''
```

- [ ] **Step 2: Run** `PYTHONUTF8=1 python manage.py test akreditasi.tests_pusat_berkas_regulasi.UsulanEpTest -v 2` → Expected: FAIL.
- [ ] **Step 3: Implement**; tiap usulan menampilkan kode EP, skor, daftar `EvidenceReq` EP itu, dan tombol "Tautkan" (form POST yang sudah ada).
- [ ] **Step 4: Run** modul sama + `PYTHONUTF8=1 python manage.py test akreditasi.tests_pusat_berkas` → Expected: PASS.
- [ ] **Step 5: Commit** `feat(akreditasi): usulan EP untuk berkas Pusat Berkas dengan konfirmasi pengguna`.

### Penutup Fase 3

- [ ] Regresi berurutan `pasien`, `klinis`, `akreditasi`, `accounts`; `python manage.py migrate akreditasi 0068 && python manage.py migrate` bersih.
- [ ] Uji peramban: buka Pusat Berkas, empat tab tampil, unggah berkas ke tab Regulasi Eksternal, panel tautan menampilkan PP 47 berlencana "Dicabut", buka "Kelengkapan Dokumen Unit Poli Bedah", tautkan berkas, klik "Usulkan EP".

---

## Fase 4: Asuhan terstruktur SDKI-SLKI-SIKI, IDNT, DRP, High Alert/LASA, jejak sumber (B6)

Migrasi: `klinis/migrations/0012_master_idnt_drp.py`, `klinis/migrations/0013_rls_master_idnt_drp.py`.

Keputusan penempatan: payload asuhan terstruktur disimpan di Langkah 9 (`FILL_ROLES[9]` = perawat, DPJP, farmasi, gizi, fisioterapi), bukan Langkah 8 (`FILL_ROLES[8]` hanya DPJP). Diputuskan S4: SDKI/SLKI/SIKI, IDNT, dan DRP disimpan di payload Langkah 9 dengan `roles` per kelompok (perawat, dietisien, apoteker); Langkah 8 tetap hanya untuk DPJP dan skemanya tidak diubah.

### Task 4.1: Master `MasterIdnt` dan `MasterDrp` dengan seed dari sumber resmi berlabel "perlu verifikasi" (S5)

**Files:**
- Modify: `klinis/models.py` (dua model baru setelah `Pemetaan3S`), `klinis/admin.py`
- Create: `klinis/migrations/0012_master_idnt_drp.py`, `klinis/migrations/0013_rls_master_idnt_drp.py`
- Create: `klinis/management/commands/seed_master_idnt.py`, `klinis/management/commands/seed_master_drp.py`
- Create: `fixtures/master_idnt.json`, `fixtures/master_drp.json`
- Test: `klinis/tests_master_asuhan.py`

**Interfaces:**
- Consumes: pola `SdkiDiagnosis` (`klinis/models.py:139`).
- Produces:
  - `MasterIdnt(kode CharField(12, unique), domain CharField(2, NI|NC|NB), label CharField(300), sumber CharField(200), perlu_verifikasi BooleanField(default=True), aktif BooleanField(default=True))`, `ordering=['kode']`.
  - `MasterDrp(jenis CharField(8, MASALAH|PENYEBAB), kode CharField(12), label CharField(300), sumber CharField(200), perlu_verifikasi BooleanField(default=True), aktif BooleanField(default=True))`, unik `(jenis, kode)`.
  - Perintah `seed_master_idnt` dan `seed_master_drp` (idempoten, `update_or_create` per kunci, tidak menimpa `aktif`; `perlu_verifikasi=True` saat membuat).

Isi seed (ruling S5, mengikat):
- **Sumber yang boleh:** `master_idnt.json` hanya dari Pedoman PAGT Kemenkes/AsDI (terminologi IDNT); `master_drp.json` hanya dari dokumen PCNE Classification for Drug-Related Problems V9.1. Pelaksana membuka dokumen resmi itu saat eksekusi dan hanya memuat baris yang dapat dikutipnya dari dokumen yang terbuka. Tiap baris mencatat `sumber` (judul, edisi atau versi, halaman atau bagian, dan URL bila ada) dan `perlu_verifikasi=True`.
- **Larangan:** daftar kode dan label tidak boleh ditulis dari ingatan, tidak boleh disalin dari ringkasan pihak ketiga, dan plan ini sengaja tidak memuat daftarnya.
- **Bila sumber tidak dapat diakses saat eksekusi:** berkas fixture yang bersangkutan berisi `[]`; perintah seed tetap sukses dengan 0 baris dan mencetak peringatan "master kosong"; UI pengisian manual tetap tersedia (Task 4.2 dan 4.3); keadaan ini dilaporkan pada laporan eksekusi dan pesan commit sebagai hal yang menunggu pengguna. Tidak ada tebakan pengganti.
- Nama baris DRP dari PCNE ditulis dengan nama resmi (Inggris) dan terjemahan Indonesia dalam kurung hanya bila terjemahan itu ada pada dokumen sumber yang dibuka; selain itu nama resmi saja.
- Tes hanya mengunci bentuk dan aturan, bukan isi atau jumlah baris.

- [ ] **Step 1: Write the failing tests**

```python
def test_bentuk_baris_idnt_sah_bila_ada(self)
    # untuk setiap MasterIdnt hasil seed: domain in {'NI','NC','NB'}; kode tidak kosong dan unik; perlu_verifikasi True; sumber tidak kosong
def test_bentuk_baris_drp_sah_bila_ada(self)
    # jenis in {'MASALAH','PENYEBAB'}; perlu_verifikasi True; sumber tidak kosong dan memuat 'PCNE'
def test_fixture_kosong_menghasilkan_nol_baris_tanpa_galat(self)     # S5: patch jalur fixture ke berkas '[]': call_command sukses, count 0, keluaran memuat 'master kosong'
def test_seed_idempoten(self)                                       # dua kali: jumlah sama
def test_seed_tidak_menimpa_aktif_manual(self)                      # aktif=False dipertahankan setelah seed ulang
def test_kode_duplikat_ditolak(self)
def test_admin_terdaftar_dan_dapat_menambah_baris_manual(self)
def test_fixture_tidak_memuat_baris_tanpa_sumber(self)              # semua entri JSON punya 'sumber' tidak kosong
```

- [ ] **Step 2: Run** `PYTHONUTF8=1 python manage.py test klinis.tests_master_asuhan -v 2` → Expected: FAIL.
- [ ] **Step 3: Implement** model, migrasi (RLS tabel `MasterIdnt`, `MasterDrp` dengan pola `klinis/migrations/0006_professional_configuration_rls.py`, dependensi `0012_master_idnt_drp`), fixture dan seed. Isi fixture mengikuti S5 di atas (kosong bila sumber resmi tidak dapat diakses).
- [ ] **Step 4: Run** modul sama + `python manage.py makemigrations --check --dry-run` → Expected: PASS.
- [ ] **Step 5: Commit** `feat(klinis): master IDNT dan DRP dari sumber resmi dengan seed perlu verifikasi` (pesan commit menyebut sumber yang dipakai, atau bahwa seed dikosongkan karena sumber tidak dapat diakses).

### Task 4.2: Skema asuhan terstruktur Langkah 9 dan layanan `asuhan_bedah`

**Files:**
- Create: `pasien/services/asuhan_bedah.py`
- Modify: `pasien/workflow_schemas.py` (`RAJAL_BEDAH_STEPS[9]`, `validate_bedah_rules` baris 1206)
- Test: `pasien/tests_bedah_asuhan.py`

**Interfaces:**
- Consumes: `SdkiDiagnosis`, `SlkiLuaran`, `SikiIntervensi`, `Pemetaan3S`, `MasterIdnt`, `MasterDrp`; `ai_poli.ai_poli_aktif()`.
- Produces:
  - `asuhan_bedah.usulan_3s(sdki_kode: str) -> dict` (`{'sdki': {'kode','nama'} | None, 'slki': [{'kode','nama','prioritas'}], 'siki': [...]}` dari `Pemetaan3S` terurut `prioritas`; kode tak dikenal memberi `sdki=None` dan daftar kosong).
  - `asuhan_bedah.pernyataan_pes(problem: str, etiologi: str, tanda_gejala: str) -> str` memberi `"{problem} berkaitan dengan {etiologi} ditandai dengan {tanda_gejala}"`; bagian kosong memunculkan `ValueError`.
  - `asuhan_bedah.validasi(values: dict) -> dict[str, list[str]]` (galat per field; dipanggil `validate_bedah_rules` untuk `step == 9`).
  - Field Langkah 9 baru (`kind='group'`, `roles` per kelompok): `asuhan_keperawatan` (children teks `sdki_kode`, `slki_kode`, `siki_kode`; `roles=frozenset({'PERAWAT','DPJP'})`), `asuhan_gizi` (children `idnt_kode`, `idnt_etiologi`, `idnt_tanda_gejala`, `idnt_pes`; `roles=frozenset({'GIZI','DPJP'})`), `asuhan_farmasi` (children `drp_masalah`, `drp_penyebab`, `drp_catatan`; `roles=frozenset({'FARMASI','DPJP'})`), `sumber_isian` (group; tiap child select `MANUAL|MASTER|AI`, nama child = nama isian yang dicatat sumbernya, mis. `sdki_kode`, `idnt_kode`, `drp_masalah`).

Aturan `validasi`: kode SDKI/SLKI/SIKI harus ada di master; `idnt_kode` di `MasterIdnt(aktif=True)`; `drp_masalah` di `MasterDrp(jenis='MASALAH')`, `drp_penyebab` di `MasterDrp(jenis='PENYEBAB')`; **bila master yang bersangkutan kosong (seed S5 dikosongkan), isian itu diterima sebagai teks bebas dengan `sumber_isian` `MANUAL` saja (pengisian manual tetap tersedia), dan begitu master berisi, kode wajib ada di master**; bila `idnt_kode` terisi maka `idnt_etiologi` dan `idnt_tanda_gejala` wajib dan `idnt_pes` dihitung server dari `pernyataan_pes` (nilai kiriman klien diabaikan); `sumber_isian.<x> == 'AI'` ditolak bila `ai_poli_aktif()` False (pola penolakan `INPUT_MODE_UNAVAILABLE`); `sumber_isian` untuk isian yang tidak diisi ditolak.

- [ ] **Step 1: Write the failing tests**

```python
def test_usulan_3s_dari_pemetaan_terurut_prioritas(self)
def test_usulan_3s_kode_tak_dikenal_kosong(self)
def test_pes_tersusun_dari_tiga_bagian(self)
def test_pes_bagian_kosong_valueerror(self)
def test_kode_sdki_tak_ada_di_master_ditolak(self)                      # save_step langkah 9 -> WorkflowValidation memuat 'sdki_kode'
def test_master_kosong_menerima_isian_manual_dan_menolak_sumber_master(self)   # S5: MasterIdnt kosong: idnt_kode teks bebas + sumber MANUAL sah; sumber MASTER ditolak
def test_langkah_8_tetap_hanya_dpjp(self)                              # S4: FILL_ROLES[8] tidak berubah; perawat/gizi/farmasi tidak dapat menulis Langkah 8
def test_idnt_butuh_etiologi_dan_tanda_gejala(self)
def test_pes_server_menimpa_kiriman_klien(self)
def test_drp_masalah_dan_penyebab_dari_master_yang_benar(self)          # kode penyebab di kolom masalah ditolak
def test_sumber_ai_ditolak_saat_ai_poli_mati(self)
def test_hanya_perawat_menulis_keperawatan_hanya_gizi_menulis_idnt(self) # PermissionDenied antar-profesi
def test_payload_tersimpan_dan_terbaca_ulang(self)
def test_skema_jantung_tidak_berubah(self)                              # RAJAL_JANTUNG_STEPS tidak memuat 'asuhan_keperawatan'
```

- [ ] **Step 2: Run** `PYTHONUTF8=1 python manage.py test pasien.tests_bedah_asuhan -v 2` → Expected: FAIL.
- [ ] **Step 3: Implement** sesuai Interfaces; `validate_bedah_rules` memanggil `asuhan_bedah.validasi` hanya untuk `step == 9` (impor lokal).
- [ ] **Step 4: Run** modul sama + `PYTHONUTF8=1 python manage.py test pasien.tests_bedah_step9 pasien.tests_bedah_schema` → Expected: PASS.
- [ ] **Step 5: Commit** `feat(pasien): skema asuhan terstruktur SDKI-SLKI-SIKI, IDNT, dan DRP di Langkah 9 Bedah`.

### Task 4.3: Panel asuhan terstruktur dan cetak di RM lengkap

**Files:**
- Create: `templates/pasien/_poli_bedah_asuhan.html`, `static/js/poli-asuhan.js`
- Modify: `templates/pasien/poli_workflow.html` (Langkah 9 Bedah; ganti petunjuk "Master IDNT belum tersedia" khusus Bedah), `pasien/poli_workflow_views.py`, `pasien/urls.py`
- Modify: `pasien/services/bedah_dokumen.py` (`bangun_rm_lengkap`: bagian "Asuhan Terstruktur" bernama, bukan hanya kode)
- Test: `pasien/tests_bedah_asuhan_ui.py`

**Interfaces:**
- Consumes: `asuhan_bedah.usulan_3s`, `pernyataan_pes`; `pasien:api_sdki`, `pasien:api_3s_cascade`; `MasterIdnt`, `MasterDrp`.
- Produces: URL `pasien:poli_asuhan_master` (GET `kunjungan/<pk>/asuhan/master/?jenis=idnt|drp_masalah|drp_penyebab&q=`, JSON maksimal 15 baris, hak baca Langkah 9); panel `data-poli-asuhan` dengan tiga kelompok; teks "Master IDNT belum diisi" (dan "Master DRP belum diisi") bila master kosong, disertai isian manual.

- [ ] **Step 1: Write the failing tests**

```python
def test_panel_tampil_di_langkah_9_bedah_dan_tidak_di_jantung(self)
def test_pilih_sdki_memunculkan_usulan_slki_siki(self)           # konteks memuat kode luaran dan intervensi dari Pemetaan3S
def test_master_idnt_kosong_menampilkan_pesan_belum_diisi(self)
def test_endpoint_master_membaca_saja_dan_menghormati_hak_langkah_9(self)    # kasir 403
def test_rm_lengkap_mencetak_asuhan_terstruktur_dengan_nama(self)             # teks PDF memuat nama SDKI, bukan hanya kode
def test_pes_tampil_dalam_satu_kalimat_di_rm_lengkap(self)
```

- [ ] **Step 2: Run** `PYTHONUTF8=1 python manage.py test pasien.tests_bedah_asuhan_ui -v 2` → Expected: FAIL.
- [ ] **Step 3: Implement** panel (kelompok sesuai peran terbuka, lainnya hanya baca); `poli-asuhan.js` memuat usulan 3S lewat `api_3s_cascade` dan menyusun PES di layar (server tetap menghitung ulang).
- [ ] **Step 4: Run** modul sama + `pasien.tests_bedah_dokumen pasien.tests_bedah_step9` → Expected: PASS.
- [ ] **Step 5: Commit** `feat(pasien): panel asuhan terstruktur dan cetak RM lengkap`.

### Task 4.4: Penanda High Alert dan LASA di e-resep poli

**Files:**
- Modify: `templates/pasien/poli_workflow.html` (daftar item resep draf), `static/js/poli-prescription.js` (hasil pencarian produk), `static/css/poli.css`
- Test: `pasien/tests_bedah_resep_flag.py`

**Interfaces:**
- Consumes: `ProdukFarmasi.flags` (`klinis/expansion_models.py:150`; nilai sah `HIGH_ALERT`, `LASA`), `klinis/services/medication_catalogue.py:12` (sudah mengirim `flags`), `product_snapshot.flags` pada item resep.
- Produces: lencana `<span class="pj-flag pj-flag--high-alert" data-flag="HIGH_ALERT">High Alert</span>` dan `data-flag="LASA"` berlabel "LASA"; tidak ada daftar bawaan (daftar milik RS lewat admin `ProdukFarmasi`).

- [ ] **Step 1: Write the failing tests**

```python
def test_item_resep_high_alert_menampilkan_lencana(self)         # draf resep produk flags=['HIGH_ALERT'] -> 'data-flag="HIGH_ALERT"'
def test_item_lasa_menampilkan_lencana_lasa(self)
def test_produk_tanpa_flag_tanpa_lencana(self)
def test_tidak_ada_daftar_obat_bawaan_di_kode(self)              # tidak ada migrasi atau seed yang menandai obat bernama tertentu
def test_tes_resep_jantung_tidak_regresi(self)
```

- [ ] **Step 2: Run** `PYTHONUTF8=1 python manage.py test pasien.tests_bedah_resep_flag -v 2` → Expected: FAIL.
- [ ] **Step 3: Implement** lencana; bila tampilan baru ikut muncul di Jantung (template bersama) batasi dengan `{% if poli_slug == 'bedah' %}` dan catat keputusan di pesan commit.
- [ ] **Step 4: Run** modul sama + `PYTHONUTF8=1 python manage.py test pasien.tests_poli_resep` → Expected: PASS.
- [ ] **Step 5: Commit** `feat(pasien): lencana High Alert dan LASA di e-resep poli`.

### Penutup Fase 4

- [ ] Regresi berurutan `pasien`, `klinis`, `akreditasi`, `accounts`; `python manage.py migrate klinis 0011 && python manage.py migrate` bersih.
- [ ] Uji peramban: perawat memilih SDKI (usulan SLKI/SIKI tampil), ahli gizi mengisi PES, apoteker memilih DRP, lencana High Alert pada resep, cetak RM lengkap memuat bagian asuhan.

---

## Fase 5: Penunjang: nilai rujukan, tren, order non-katalog, hasil eksternal, consent, pratinjau dan brosur (B7)

Migrasi: `pasien/migrations/0068_penunjang_eksternal_consent.py`, `pasien/migrations/0069_rls_consent_penunjang.py`, `klinis/migrations/0014_nilai_rujukan_consent_item.py`, `klinis/migrations/0015_rls_nilai_rujukan.py`.

### Task 5.1: `NilaiRujukan` dan pemilihan rujukan menurut usia dan jenis kelamin

**Files:**
- Modify: `klinis/expansion_models.py` (model `NilaiRujukan`; kolom `ItemPenunjang.butuh_consent`)
- Create: `klinis/migrations/0014_nilai_rujukan_consent_item.py`, `klinis/migrations/0015_rls_nilai_rujukan.py`
- Create: `pasien/services/nilai_rujukan.py`, `klinis/management/commands/impor_nilai_rujukan.py`
- Test: `pasien/tests_bedah_nilai_rujukan.py`

**Interfaces:**
- Consumes: `ItemPenunjang`, `Pasien.tanggal_lahir`/`jenis_kelamin`, model user.
- Produces:
  - `NilaiRujukan(item FK ItemPenunjang related_name 'nilai_rujukan', parameter CharField(100, blank; kosong berarti item tunggal), satuan CharField(30), jenis_kelamin CharField(7, SEMUA|L|P default SEMUA), usia_min_hari PositiveInteger default 0, usia_maks_hari PositiveInteger null (null berarti tanpa batas atas), batas_bawah DecimalField(12,4, null), batas_atas DecimalField(12,4, null), disahkan_oleh FK user null, disahkan_at DateTimeField null, sumber CharField(200, blank))`. Baris berstatus resmi hanya bila `disahkan_at` dan `disahkan_oleh` terisi.
  - `nilai_rujukan.pilih_rujukan(item, parameter, pasien, pada: date) -> NilaiRujukan | None`.
  - `nilai_rujukan.bendera(nilai: Decimal, rujukan: NilaiRujukan | None) -> str | None` (`'H'`, `'L'`, atau `None`).
  - Perintah `impor_nilai_rujukan <berkas.xlsx> [--dry-run]` (kolom: `kode_item`, `parameter`, `satuan`, `jk`, `usia_min_hari`, `usia_maks_hari`, `batas_bawah`, `batas_atas`, `sumber`; baris diimpor belum disahkan; kode item tak dikenal dilaporkan dan dilewati).
  - `ItemPenunjang.butuh_consent: BooleanField(default=False)` (dipakai Task 5.5).

Algoritma `pilih_rujukan` (tidak ditentukan tes):

```python
usia = (pada - pasien.tanggal_lahir).days
calon = [r for r in item.nilai_rujukan.filter(parameter=parameter, disahkan_at__isnull=False)
         if r.usia_min_hari <= usia and (r.usia_maks_hari is None or usia <= r.usia_maks_hari)
         and r.jenis_kelamin in ('SEMUA', pasien.jenis_kelamin)]
# urut: jenis kelamin spesifik menang atas SEMUA; rentang usia lebih sempit menang;
# seri: disahkan_at terbaru. Kosong -> None.
```

`bendera`: `None` bila `rujukan` tidak ada atau batas terkait kosong; `'L'` bila `nilai < batas_bawah`; `'H'` bila `nilai > batas_atas`; sama dengan batas berarti tanpa bendera.

- [ ] **Step 1: Write the failing tests**

```python
def test_jk_spesifik_menang_atas_semua(self)
def test_rentang_usia_lebih_sempit_menang(self)
def test_seri_dimenangkan_disahkan_terbaru(self)
def test_baris_belum_disahkan_tidak_pernah_dipilih(self)             # -> None
def test_pasien_di_luar_semua_rentang_none(self)
def test_batas_usia_inklusif_pada_hari_ke_min_dan_maks(self)
def test_bendera_h_l_dan_nilai_sama_batas_tanpa_bendera(self)
def test_bendera_none_tanpa_rujukan_walau_nilai_ekstrem(self)        # Review Focus 2
def test_impor_excel_dry_run_tidak_menulis_dan_baris_masuk_belum_disahkan(self)
def test_impor_kode_item_tak_dikenal_dilewati_dan_dilaporkan(self)
```

- [ ] **Step 2: Run** `PYTHONUTF8=1 python manage.py test pasien.tests_bedah_nilai_rujukan -v 2` → Expected: FAIL.
- [ ] **Step 3: Implement** model, migrasi (RLS `NilaiRujukan` pola `klinis/migrations/0006_...`), layanan, perintah (openpyxl `read_only=True, data_only=True`).
- [ ] **Step 4: Run** modul sama + `python manage.py makemigrations --check --dry-run` → Expected: PASS.
- [ ] **Step 5: Commit** `feat(klinis): nilai rujukan laboratorium berdasar usia dan jenis kelamin dengan impor Excel`.

### Task 5.2: Pengesahan nilai rujukan oleh peran berwenang

**Files:**
- Modify: `klinis/admin.py` (admin `NilaiRujukan` dengan aksi "Sahkan terpilih")
- Create: `pasien/services/nilai_rujukan.py` tambah `sahkan(rujukan, user)`
- Test: `pasien/tests_bedah_nilai_rujukan.py` (kelas `PengesahanTest`)

**Interfaces:** Consumes `NilaiRujukan`. Produces `nilai_rujukan.sahkan(rujukan, user) -> NilaiRujukan` (hanya pengguna `is_superuser` atau profil `role` kepala unit laboratorium; mengisi `disahkan_oleh`/`disahkan_at`; `PermissionDenied` bagi lainnya; rujukan yang sudah disahkan tidak dapat diubah batasnya, harus dibuat baris baru).

- [ ] **Step 1: Write the failing tests**

```python
def test_pengguna_biasa_tidak_dapat_mengesahkan(self)
def test_pengesahan_mengisi_penandatangan_dan_waktu(self)
def test_batas_baris_tersahkan_tidak_dapat_diubah(self)            # simpan ulang dengan batas lain -> ValidationError
def test_aksi_admin_mengesahkan_massal_hanya_bagi_berwenang(self)
```

- [ ] **Step 2: Run** `PYTHONUTF8=1 python manage.py test pasien.tests_bedah_nilai_rujukan.PengesahanTest -v 2` → Expected: FAIL.
- [ ] **Step 3: Implement** `sahkan` dan penjaga di `NilaiRujukan.save` (bandingkan batas lama pada baris tersahkan).
- [ ] **Step 4: Run** modul sama → Expected: PASS.
- [ ] **Step 5: Commit** `feat(klinis): pengesahan nilai rujukan oleh peran berwenang`.

### Task 5.3: Bendera H/L, tren lima hasil, dan tooltip pada panel hasil

**Files:**
- Modify: `pasien/services/nilai_rujukan.py` (`tren`, `tampilan_hasil`), `pasien/services/poli_penunjang.py` (konteks hasil Bedah), `templates/pasien/_poli_penunjang.html`, `static/js/poli-penunjang.js`
- Test: `pasien/tests_bedah_nilai_rujukan.py` (kelas `TrenDanTampilanTest`)

**Interfaces:**
- Consumes: `OrderPenunjang.parameter_list` (JSON daftar `{nama, nilai, satuan}` hasil `record_result`), `pilih_rujukan`, `bendera`.
- Produces:
  - `nilai_rujukan.tren(pasien, item_kode: str, parameter: str, sampai: datetime, n: int = 5) -> dict` (`{'titik': [{'tanggal','nilai'}...terlama ke terbaru], 'arah': 'NAIK'|'TURUN'|'TETAP'|None}`; hanya hasil SELESAI pasien itu untuk item dan parameter yang sama; `arah` dari dua titik terakhir; kurang dari dua titik memberi `None`).
  - `nilai_rujukan.tampilan_hasil(order) -> list[dict]` (per parameter: `nama`, `nilai`, `satuan`, `rujukan_teks` (mis. `"3.5 sampai 5.0 mmol/L"` atau `"Nilai rujukan belum ditetapkan lab"`), `bendera` (`H|L|None`), `tren`).

- [ ] **Step 1: Write the failing tests**

```python
def test_tren_lima_hasil_terbaru_urut_waktu(self)                     # enam hasil: hanya lima terbaru
def test_tren_arah_naik_turun_tetap(self)
def test_tren_hanya_pasien_dan_parameter_sama(self)                   # hasil pasien lain/parameter lain tidak ikut
def test_tren_kurang_dari_dua_titik_arah_none(self)
def test_tampilan_tanpa_rujukan_tersahkan_menulis_belum_ditetapkan_tanpa_bendera(self)   # Review Focus 2
def test_tampilan_dengan_rujukan_menampilkan_rentang_dan_bendera(self)
def test_panel_hasil_bedah_menampilkan_tooltip_dan_tren(self)         # GET Langkah 7 Bedah memuat 'data-rujukan' dan 'data-tren'
def test_panel_jantung_tidak_berubah(self)
```

- [ ] **Step 2: Run** `PYTHONUTF8=1 python manage.py test pasien.tests_bedah_nilai_rujukan.TrenDanTampilanTest -v 2` → Expected: FAIL.
- [ ] **Step 3: Implement**; tooltip memakai atribut `title` + `data-rujukan`, tren sebagai teks panah (`↑ ↓ →`) tanpa pustaka grafik.
- [ ] **Step 4: Run** modul sama + `pasien.tests_poli_penunjang_f4 pasien.tests_bedah_step7` → Expected: PASS.
- [ ] **Step 5: Commit** `feat(pasien): bendera H/L, tren, dan tooltip nilai rujukan pada hasil penunjang`.

### Task 5.4: Order non-katalog dan hasil eksternal (tanpa tagihan)

**Files:**
- Modify: `pasien/models.py` (`OrderPenunjang`: `non_katalog` Boolean default False, `hasil_eksternal` Boolean default False, `asal_eksternal` CharField(200, blank), `lampiran_eksternal` FK `LampiranAsesmen` null)
- Create: `pasien/migrations/0068_penunjang_eksternal_consent.py`, `pasien/services/penunjang_eksternal.py`
- Modify: `pasien/services/penunjang_orders.py` (`order_batch`), `pasien/services/penunjang_results.py`, `pasien/poli_workflow_views.py`, `pasien/urls.py`, `templates/pasien/_poli_penunjang.html`
- Test: `pasien/tests_bedah_penunjang_eksternal.py`

**Interfaces:**
- Consumes: `order_batch(visit, actor, entries, ...)`, `penunjang_billing.charge_batch`, `igd_attachments.store_attachment`.
- Produces:
  - `penunjang_eksternal.buat_order_non_katalog(visit, actor, nama: str, jenis: str, alasan: str) -> OrderPenunjang` (`non_katalog=True`, tanpa `billing_item`, `status=DIPROSES`; `nama`/`alasan` wajib; hanya dokter pemilik episode).
  - `penunjang_eksternal.catat_hasil_eksternal(visit, actor, nama, asal, tanggal, ringkasan, berkas) -> OrderPenunjang` (`hasil_eksternal=True`, `status=SELESAI`, lampiran disimpan di penyimpanan privat lewat `store_attachment`; bukan hasil lab RS, tidak ada nilai kritis otomatis, tidak ditagih).
  - URL `pasien:poli_penunjang_non_katalog` dan `pasien:poli_penunjang_eksternal` (POST).
  - `charge_batch` melewati order `non_katalog` dan `hasil_eksternal` (tidak membuat `BillingItem`).

- [ ] **Step 1: Write the failing tests**

```python
def test_order_non_katalog_tersimpan_tanpa_tagihan(self)               # billing_item None; BillingItem count tidak bertambah
def test_nama_dan_alasan_wajib(self)
def test_hanya_dokter_dpjp_episode(self)                               # perawat PermissionDenied
def test_hasil_eksternal_selesai_dengan_lampiran_privat(self)          # file di prefix PRIVATE_PREFIX; tidak dapat diakses tanpa login
def test_hasil_eksternal_tidak_memicu_nilai_kritis_dan_tidak_ditagih(self)
def test_berkas_bukan_pdf_atau_gambar_ditolak(self)
def test_ukuran_berkas_di_atas_batas_ditolak(self)
def test_charge_batch_melewati_order_eksternal(self)
def test_jantung_tidak_mendapat_endpoint(self)                          # kunjungan Jantung 403/404
```

- [ ] **Step 2: Run** `PYTHONUTF8=1 python manage.py test pasien.tests_bedah_penunjang_eksternal -v 2` → Expected: FAIL.
- [ ] **Step 3: Implement**; validasi berkas memakai pemeriksaan tipe dan batas ukuran yang sama dengan `LampiranAsesmen`.
- [ ] **Step 4: Run** modul sama + `pasien.tests_poli_penunjang_f4 pasien.tests_penunjang_billing` → Expected: PASS.
- [ ] **Step 5: Commit** `feat(pasien): order penunjang non-katalog dan hasil eksternal tanpa tagihan`.

### Task 5.5: Consent penunjang berisiko (gerbang order DRAFT ke DIPROSES)

**Files:**
- Modify: `pasien/models.py` (model `ConsentPenunjang`), `pasien/migrations/0068_...` dan `0069_rls_consent_penunjang.py`
- Create: `pasien/services/consent_penunjang.py`
- Modify: `pasien/services/penunjang_orders.py` (order item `butuh_consent` dibuat DRAFT), `pasien/services/penunjang_results.py` (penjaga), `pasien/services/penunjang_billing.py` (tidak menagih DRAFT), `pasien/poli_workflow_views.py`, `pasien/urls.py`, `templates/pasien/_poli_penunjang.html`
- Test: `pasien/tests_bedah_consent_penunjang.py`

**Interfaces:**
- Consumes: `ItemPenunjang.butuh_consent` (Task 5.1), `OrderPenunjang.status`.
- Produces:
  - `ConsentPenunjang(order OneToOne OrderPenunjang related_name 'consent', pemberi CharField(150), hubungan CharField(50, blank), saksi CharField(150, blank), diberikan_at, dicatat_oleh FK user)`.
  - `consent_penunjang.catat_consent(order, actor, pemberi, hubungan='', saksi='') -> ConsentPenunjang` (memindahkan order DRAFT ke DIPROSES dalam satu transaksi; konsen ganda ditolak; order bukan DRAFT atau tanpa `butuh_consent` ditolak).
  - URL `pasien:poli_penunjang_consent` (POST).
  - Gerbang: `record_result` menolak order berstatus DRAFT dengan `ValidationError('Consent penunjang belum dicatat.')`; `charge_batch` tidak menagih DRAFT.

- [ ] **Step 1: Write the failing tests**

```python
def test_order_item_butuh_consent_dibuat_draft_tanpa_tagihan(self)
def test_catat_consent_memindahkan_ke_diproses(self)
def test_hasil_ditolak_selama_draft_walau_post_langsung(self)           # Review Focus 5: record_result -> ValidationError
def test_post_langsung_ke_endpoint_hasil_tanpa_consent_ditolak(self)
def test_consent_ganda_ditolak(self)
def test_item_tanpa_butuh_consent_berjalan_seperti_biasa(self)           # status awal DIPROSES
def test_pemberi_wajib(self)
def test_billing_menunggu_consent(self)
def test_jantung_tidak_terpengaruh(self)                                 # item Jantung tanpa butuh_consent
```

- [ ] **Step 2: Run** `PYTHONUTF8=1 python manage.py test pasien.tests_bedah_consent_penunjang -v 2` → Expected: FAIL.
- [ ] **Step 3: Implement** sesuai Interfaces; daftar item `butuh_consent` diatur lewat admin (tidak di-seed; contoh umum seperti media kontras ditetapkan dokter RS).
- [ ] **Step 4: Run** modul sama + `pasien.tests_poli_penunjang_f4 pasien.tests_penunjang_billing pasien.tests_bedah_kritis` → Expected: PASS.
- [ ] **Step 5: Commit** `feat(pasien): consent penunjang berisiko menahan order sebelum diproses`.

### Task 5.6: Pratinjau berkas Pusat Berkas di Langkah 9 dan brosur AI untuk Bedah

**Files:**
- Modify: `pasien/poli_workflow_views.py` (`poli_pratinjau_berkas`), `pasien/urls.py`, `templates/pasien/_poli_right_panel.html`, `static/js/poli-bedah.js`
- Modify: `klinis/services/ai_poli.py` (`brosur_ai` memilih set topik menurut `service_line`)
- Test: `pasien/tests_bedah_pratinjau.py`

**Interfaces:**
- Consumes: `EvidenceFile` (kelompok SOP/PEDOMAN/REGULASI), `pb.bisa_lihat(user)`, `ai_poli.ai_poli_aktif()`, `ai_poli.brosur_ai(visit, workflow, user)`.
- Produces: URL `pasien:poli_pratinjau_berkas` (GET `kunjungan/<pk>/pratinjau-berkas/?q=`; JSON maksimal 8 baris: `nama`, `nomor`, `berlaku_sampai`, `ringkasan` (300 karakter pertama teks berkas; tanpa AI), `url_unduh`); `brosur_ai` untuk Bedah memakai konstanta `EDUKASI_BEDAH_TOPIK` dari `pasien/schemas_bedah.py` (opsi `edukasi_topik_bedah`), sedangkan perilaku Jantung (`EDUKASI_KARDIO_*`) tidak berubah.

- [ ] **Step 1: Write the failing tests**

```python
def test_pratinjau_memuat_nama_nomor_masa_berlaku_dan_300_karakter(self)
def test_pratinjau_tanpa_hak_lihat_403(self)
def test_pratinjau_tidak_memanggil_ai(self)                              # mock ai_service: tidak dipanggil
def test_pratinjau_berkas_tanpa_teks_ringkasan_kosong(self)
def test_brosur_bedah_memakai_topik_bedah_saat_ai_menyala(self)          # mock panggilan AI: prompt memuat topik Bedah, tanpa kata 'kardio'
def test_brosur_bedah_mati_saat_ai_poli_mati(self)
def test_brosur_jantung_tidak_berubah(self)                              # perilaku dan prompt Jantung sama
```

- [ ] **Step 2: Run** `PYTHONUTF8=1 python manage.py test pasien.tests_bedah_pratinjau -v 2` → Expected: FAIL.
- [ ] **Step 3: Implement**; ringkasan dari teks yang sudah diekstrak saat unggah (kolom teks `EvidenceFile` bila ada; bila tidak, pypdf dengan batas halaman 3).
- [ ] **Step 4: Run** modul sama + `pasien.tests_poli_ai klinis.tests_ai_poli` → Expected: PASS.
- [ ] **Step 5: Commit** `feat(pasien): pratinjau berkas dan brosur edukasi AI untuk Poli Bedah`.

### Penutup Fase 5

- [ ] Regresi berurutan; `python manage.py migrate pasien 0067 && python manage.py migrate klinis 0011 && python manage.py migrate` bersih.
- [ ] Uji peramban: impor Excel rujukan lalu sahkan; hasil lab pasien menunjukkan tooltip dan bendera hanya setelah sah; order item `butuh_consent` tertahan sampai consent dicatat; pratinjau berkas muncul saat mengetik di panel kanan.

---

## Fase 6: Keselamatan perangkat dan alur lanjut: eskalasi nilai kritis, kunci idle, draf lokal terenkripsi, TTE kanvas, SOAP tanpa DPJP, cek rujukan (B8, B9, B12, B13)

Migrasi: `pasien/migrations/0070_followup_kritis_ttd_consent.py`, `akreditasi/migrations/0071_systemconfig_idle_lock.py`. `TandaTanganConsent` ikut RLS dalam `pasien/migrations/0070_...` (tambahkan operasi `RunPython protect_tables`).

### Task 6.1: Eskalasi nilai kritis lanjutan: panel dokter jaga dan tindak lanjut

**Files:**
- Modify: `pasien/models.py` (`OrderPenunjang.critical_followup_at` DateTimeField null, `critical_followup_by` FK user null), `pasien/migrations/0070_followup_kritis_ttd_consent.py`
- Create: `pasien/services/eskalasi_kritis.py`, `pasien/peringatan_kritis_views.py`, `templates/pasien/peringatan_kritis.html`
- Modify: `pasien/services/nilai_kritis.py` (`perlu_eskalasi`), `pasien/urls.py`, `templates/base.html`, `templates/pasien/_poli_kritis_badge.html`
- Test: `pasien/tests_bedah_eskalasi_kritis.py`

**Interfaces:**
- Consumes: `nilai_kritis.MENIT_ESKALASI = 15`, `perlu_eskalasi(order, sekarang)`, `notifikasi_kritis.kritis_belum_diakui`, `akui_kritis`, `PenugasanDpjpEpisode` (`pasien/professional_care_models.py`: `visit`, `doctor`, `assignment_type` `PRIMARY|SUBSTITUTE`, `is_active`, `valid_from`/`valid_until`), `UserProfile.unit_kerja` dan rantai `UnitKerja.parent` (pola penelusuran leluhur di `accounts/models.py` sekitar baris 249).
- Produces:
  - `eskalasi_kritis.dokter_jaga(user, visit=None) -> bool` (ruling S10 [konfirmasi]: dokter jaga adalah pengguna profesi dokter yang unit kerjanya berkode `IGD` atau turunan `IGD` (kode `IGD` ada pada rantai `unit_kerja` sampai `parent`; unit `IGD` ada di `seed_struktur_monsiskami`), atau pemegang `PenugasanDpjpEpisode(assignment_type='SUBSTITUTE', is_active=True)` pada episode `visit` itu bila `visit` diberikan; konstanta modul `UNIT_DOKTER_JAGA = 'IGD'`).
  - `eskalasi_kritis.antrean_eskalasi(user, sekarang) -> list[OrderPenunjang]` (kritis POLI-BEDAH belum diakui, `perlu_eskalasi` True, belum `critical_followup_at`; kosong bila bukan `dokter_jaga(user, order.kunjungan)` untuk order itu).
  - `eskalasi_kritis.tindak_lanjuti(order, actor, sekarang) -> OrderPenunjang` (mengisi `critical_followup_at/by`; actor harus `dokter_jaga`; hanya order yang memang masuk antrean).
  - URL `pasien:peringatan_kritis` (GET panel), `pasien:peringatan_kritis_tindak` (POST, `order_id`), `pasien:peringatan_kritis_hitung` (GET JSON `{jumlah}` untuk lencana topbar). Tidak ada WhatsApp atau notifikasi dorong.

- [ ] **Step 1: Write the failing tests**

```python
def test_dokter_unit_igd_atau_turunannya_adalah_dokter_jaga(self)   # S10: unit anak IGD sah; unit lain tidak
def test_pengganti_episode_adalah_dokter_jaga_hanya_untuk_episode_itu(self)   # assignment_type SUBSTITUTE aktif; episode lain: bukan
def test_belum_15_menit_tidak_masuk_antrean_dokter_jaga(self)
def test_lewat_15_menit_belum_diakui_masuk_antrean(self)
def test_sudah_diakui_dokter_pemilik_tidak_masuk_antrean(self)
def test_tindak_lanjut_mengisi_waktu_dan_petugas_dan_mengeluarkan_dari_antrean(self)
def test_bukan_dokter_jaga_antrean_kosong_dan_tindak_lanjut_ditolak(self)
def test_order_unit_lain_tidak_pernah_tampil(self)                         # kritis Jantung tidak masuk antrean Bedah
def test_lencana_topbar_menghitung_hanya_antrean_dokter_jaga(self)
def test_tidak_ada_pengiriman_whatsapp(self)                                # mock kirim_pesan_wa: tidak dipanggil
def test_tindak_lanjut_ganda_idempoten(self)
```

- [ ] **Step 2: Run** `PYTHONUTF8=1 python manage.py test pasien.tests_bedah_eskalasi_kritis -v 2` → Expected: FAIL.
- [ ] **Step 3: Implement**; lencana topbar memanggil `peringatan_kritis_hitung` secara berkala dari `poli-kritis.js` (pola lencana yang ada).
- [ ] **Step 4: Run** modul sama + `pasien.tests_bedah_kritis pasien.tests_notifikasi_kritis` → Expected: PASS.
- [ ] **Step 5: Commit** `feat(pasien): eskalasi nilai kritis ke dokter jaga dengan tindak lanjut tercatat`.

### Task 6.2: Kunci layar idle (pengaturan menit, verifikasi sandi)

**Files:**
- Modify: `akreditasi/system_models.py` (`SystemConfig.idle_lock_menit` PositiveSmallInteger default 10, 0 menonaktifkan), `akreditasi/migrations/0071_systemconfig_idle_lock.py`
- Create: `static/js/poli-kunci.js`
- Modify: `pasien/poli_workflow_views.py` (`poli_kunci_buka`), `pasien/urls.py`, `templates/pasien/poli_workflow.html` (`extra_js`, atribut `data-idle-menit` hanya pada halaman Bedah)
- Test: `pasien/tests_bedah_kunci_idle.py`

**Interfaces:**
- Consumes: `SystemConfig.get_solo()`, `pasien.services.throttle.cek(scope, key, *, limit, window_detik)` (argumen `limit` dan `window_detik` keyword-only).
- Produces: URL `pasien:poli_kunci_buka` (POST `password`; sukses `{'ok': true}`, salah `{'ok': false}` status 400; batas 5 percobaan per 5 menit per pengguna lewat `throttle.cek('poli-kunci', str(user.pk), limit=5, window_detik=300)`, lebih dari batas status 429). JS: tanpa aktivitas selama `idle_lock_menit` menit, tampilkan lapisan penuh yang menyembunyikan isi dan meminta sandi; halaman tidak memuat ulang. Hanya diaktifkan pada halaman RME Poli Bedah (S11).

- [ ] **Step 1: Write the failing tests**

```python
def test_halaman_bedah_memuat_atribut_idle_menit_sesuai_pengaturan(self)     # data-idle-menit="10"
def test_halaman_jantung_tidak_memuat_kunci_idle(self)                       # Review Focus 1
def test_pengaturan_nol_menonaktifkan(self)
def test_sandi_benar_membuka(self)
def test_sandi_salah_ditolak_dan_dibatasi_setelah_lima_kali(self)            # percobaan ke-6: 429
def test_tamu_tidak_dapat_memakai_endpoint(self)                              # redirect/403
def test_metode_get_ditolak(self)
```

- [ ] **Step 2: Run** `PYTHONUTF8=1 python manage.py test pasien.tests_bedah_kunci_idle -v 2` → Expected: FAIL.
- [ ] **Step 3: Implement**; verifikasi sandi dengan `request.user.check_password`; JS menyimpan nilai formulir tetap di DOM (tidak dikosongkan) dan hanya menutupinya.
- [ ] **Step 4: Run** modul sama + `python manage.py makemigrations --check --dry-run` → Expected: PASS.
- [ ] **Step 5: Commit** `feat(pasien): kunci layar idle dengan verifikasi sandi pada Poli Bedah`.

### Task 6.3: Draf lokal terenkripsi (IndexedDB, AES-GCM, kunci sesi)

**Files:**
- Create: `static/js/poli-draf-lokal.js`
- Modify: `pasien/poli_workflow_views.py` (kunci draf per sesi), `templates/pasien/poli_workflow.html`, `pasien/services/` (tidak ada), logout (`accounts` view logout memakai sinyal `user_logged_out`)
- Test: `pasien/tests_bedah_draf_lokal.py`

**Interfaces:**
- Consumes: sesi Django.
- Produces:
  - Batasan S11 (dicatat di docstring modul dan komentar JS): draf lokal hanya melindungi data di peramban setelah logout atau sesi berakhir; ia tidak melindungi dari skrip di halaman yang sama, karena kunci per sesi terlihat oleh JS halaman (kelas paparan sama dengan token CSRF). Cakupan hanya halaman RME Poli Bedah.
  - Kunci draf: `request.session['poli_draf_kunci']` = `secrets.token_urlsafe(32)`, dibuat saat pertama halaman Bedah dimuat dan ditulis ke atribut `data-draf-kunci` pada elemen akar halaman (hanya Bedah); dihapus pada logout dan `user_logged_out` (`request.session.pop`).
  - JS `poli-draf-lokal.js`: turunkan kunci AES-GCM 256 bit dari `data-draf-kunci` dengan PBKDF2 (`crypto.subtle`, SHA-256, 100000 iterasi, garam acak per rekaman); simpan hanya cipher teks (`{iv, garam, data}`) di IndexedDB `poli-draf`, kunci rekaman `kunjungan:{pk}:langkah:{n}`; tawarkan pemulihan saat peristiwa `online` ketika simpan ke server gagal; hapus rekaman setelah simpan sukses; tidak ada data klinis di `localStorage`, `sessionStorage`, atau cookie.

Algoritma yang tidak ditentukan tes (JS):

```js
async function turunkanKunci(rahasia, garam) {
  const bahan = await crypto.subtle.importKey('raw', new TextEncoder().encode(rahasia), 'PBKDF2', false, ['deriveKey']);
  return crypto.subtle.deriveKey({name: 'PBKDF2', salt: garam, iterations: 100000, hash: 'SHA-256'},
    bahan, {name: 'AES-GCM', length: 256}, false, ['encrypt', 'decrypt']);
}
```

- [ ] **Step 1: Write the failing tests**

```python
def test_halaman_bedah_memuat_kunci_draf_dan_menyimpannya_di_sesi(self)
def test_kunci_berbeda_antar_sesi(self)
def test_kunci_dihapus_saat_logout(self)                                    # Review Focus 3: sesi baru tidak memuat kunci lama
def test_halaman_jantung_tanpa_kunci_draf(self)                             # Review Focus 1
def test_kunci_tidak_muncul_di_cookie_atau_header(self)
def test_berkas_js_tidak_memakai_localstorage_untuk_data_klinis(self)       # baca isi static/js/poli-draf-lokal.js: tidak ada 'localStorage.setItem' dan 'sessionStorage.setItem'
```

- [ ] **Step 2: Run** `PYTHONUTF8=1 python manage.py test pasien.tests_bedah_draf_lokal -v 2` → Expected: FAIL.
- [ ] **Step 3: Implement** server dan JS. Pemeriksaan peramban (Task 9.2): setelah mengetik lalu offline, `indexedDB` hanya berisi cipher teks (nama pasien tidak ditemukan dalam dump), dan setelah logout kunci tidak lagi ada di sesi sehingga rekaman tidak dapat dibuka.
- [ ] **Step 4: Run** modul sama → Expected: PASS.
- [ ] **Step 5: Commit** `feat(pasien): draf lokal terenkripsi AES-GCM dengan kunci sesi pada Poli Bedah`.

### Task 6.4: TTE kanvas untuk consent (`TandaTanganConsent`)

**Files:**
- Modify: `pasien/ibs_models.py` (model `TandaTanganConsent`), `pasien/migrations/0070_followup_kritis_ttd_consent.py`, `config/settings.py` (`POLI_CONSENT_TTD_WAJIB`, bawaan False)
- Create: `pasien/services/ttd_consent.py`, `static/js/poli-ttd-consent.js`
- Modify: `pasien/services/ibs.py` (`catat_consent`), `pasien/ibs_views.py`, `templates/pasien/_poli_ibs.html`, `templates/pasien/poli_consent_cetak.html`, `pasien/urls.py`
- Test: `pasien/tests_bedah_ttd_consent.py`

**Interfaces:**
- Consumes: `igd_attachments.private_storage()`, `PRIVATE_PREFIX`, `ConsentOperasi`, pola kanvas `static/js/poli-input.js`.
- Produces:
  - `TandaTanganConsent(consent FK ConsentOperasi related_name 'ttd', penanda CharField(10, PASIEN|WALI|SAKSI), berkas_path CharField(300), sha256 CharField(64), ukuran PositiveInteger, dicatat_oleh FK user, dicatat_at auto_now_add)` dengan `UniqueConstraint(fields=['consent', 'penanda'])`. Spec B12 meminta tanda tangan pasien/wali **dan saksi**; `ConsentOperasi` sudah punya `saksi_nama`, jadi satu consent memuat paling banyak satu PASIEN atau WALI ditambah satu SAKSI (PASIEN dan WALI tidak boleh keduanya ada).
  - `ttd_consent.simpan_ttd(consent, actor, penanda, data_url: str) -> TandaTanganConsent` (terima `data:image/png;base64,...`; tolak selain PNG, ukuran lebih dari 200 KB setelah dekode, atau PNG yang magic byte `\x89PNG\r\n\x1a\n` tidak cocok; hitung SHA-256 atas byte; simpan di `consent-ttd/{consent.pk}-{penanda}-{sha256[:12]}.png` pada `private_storage()`).
  - `ttd_consent.baca_ttd(consent, penanda) -> bytes | None`.
  - `settings.POLI_CONSENT_TTD_WAJIB` (`config/settings.py`, bawaan `False`, dibaca dari env seperti `POLI_BEDAH_WORKFLOW_ENABLED`). S12: kanvas tanda tangan (dua kanvas: pasien/wali dan saksi) selalu tersedia di layar consent, tetapi baru wajib bila flag dinyalakan, supaya alur consent yang ada tidak putus; bila flag True, `ibs.catat_consent` menolak consent yang tidak membawa tanda tangan pasien/wali dan tanda tangan saksi. Tes baru memakai `override_settings(POLI_CONSENT_TTD_WAJIB=True)`. PDF consent menyertakan gambar tanda tangan bila ada.

- [ ] **Step 1: Write the failing tests**

```python
def test_png_valid_tersimpan_dengan_sha256_dan_di_penyimpanan_privat(self)
def test_bukan_png_ditolak_walau_data_url_mengaku_png(self)                   # Review Focus 5
def test_ukuran_di_atas_200kb_ditolak(self)
def test_base64_rusak_ditolak(self)
def test_tanpa_ttd_ditolak_saat_pengaturan_wajib_aktif_termasuk_post_langsung(self)   # Review Focus 5
def test_ttd_pasien_tanpa_saksi_ditolak_saat_pengaturan_wajib_aktif(self)     # spec B12: pasien/wali dan saksi
def test_pasien_dan_wali_bersamaan_ditolak(self)
def test_tanpa_ttd_diterima_saat_pengaturan_nonaktif(self)                    # bawaan False: tes catat_consent lama tetap hijau; kanvas tetap tersedia di layar
def test_bawaan_pengaturan_false(self)                                        # settings.POLI_CONSENT_TTD_WAJIB is False tanpa override
def test_ttd_tidak_dapat_dibaca_pengguna_tanpa_hak_kunjungan(self)
def test_pdf_consent_memuat_gambar_tanda_tangan(self)                         # pypdf: halaman memuat XObject gambar
def test_ttd_ganda_penanda_sama_untuk_consent_sama_ditolak(self)
```

- [ ] **Step 2: Run** `PYTHONUTF8=1 python manage.py test pasien.tests_bedah_ttd_consent -v 2` → Expected: FAIL.
- [ ] **Step 3: Implement**; tambahkan `TandaTanganConsent` pada `protect_tables` (RLS); kanvas memakai Pointer Events.
- [ ] **Step 4: Run** modul sama + `pasien.tests_ibs_form pasien.tests_ibs_models pasien.tests_bedah_dokumen` → Expected: PASS.
- [ ] **Step 5: Commit** `feat(pasien): tanda tangan kanvas pada consent operasi dengan penyimpanan privat`.

### Task 6.5: Kunci blokir SOAP Bedah tanpa DPJP dan tombol "Cek rujukan" (B13)

**Files:**
- Modify: `pasien/poli_workflow_views.py` (view `poli_cek_rujukan`), `pasien/urls.py`, `templates/pasien/poli_workflow.html`, `static/js/poli-bedah.js`
- Tidak diubah: `pasien/services/igd_actions.py` dan `pasien/services/igd_assessment_workflow.py` (blokir DPJP sudah ada; lihat aturan di bawah)
- Test: `pasien/tests_bedah_soap_rujukan.py`

**Interfaces:**
- Consumes: `bpjs_vclaim.validasi_rujukan(no_rujukan, kode_ppk_rs='', tanggal_kunjungan=None)`, `bpjs_vclaim.simulation_allowed()`, `bpjs_vclaim._is_live_mode()`, `pasien.services.throttle.cek(scope, key, *, limit, window_detik)`, `poli_rbac.episode_dpjp(visit)` (melempar `PermissionDenied('Episode belum memiliki DPJP aktif; langkah klinis tidak dapat dimulai.')` atau `PermissionDenied('Penugasan DPJP ambigu; ...')`).
- Produces: URL `pasien:poli_cek_rujukan` (POST `no_rujukan`; mengembalikan JSON `{'ok','pesan','data'}`; tombol terlihat hanya bila `_is_live_mode() or simulation_allowed()`, predikat yang sama dengan APM; dibatasi `throttle.cek('cek-rujukan', str(user.pk), limit=10, window_detik=60)`; data hasil hanya ditampilkan, tidak disimpan otomatis ke kunjungan).

Aturan SOAP (spec B13, ruling S13): SOAP Bedah **wajib ditolak** bila episode belum punya DPJP aktif. Kode di master sudah menolaknya: `perform_action` memanggil `episode_dpjp(visit)` untuk operasi profesional jalur rawat jalan (`pasien/services/igd_actions.py:265`), dan penyimpanan langkah memanggilnya lewat `_authorize_rajal_visit` (`pasien/services/igd_assessment_workflow.py:130`, ADR-11 butir 4, dikunci `pasien.tests_poli_no_doctor` untuk Jantung). Task ini mengunci aturan itu untuk Bedah dengan tes dan **tidak boleh melonggarkannya**. Kalimat spec "perawat tetap bisa mengisi Lapis 1" bertentangan dengan ADR-11 butir 4; diputuskan S13: ADR-11 tetap (semua langkah klinis, termasuk Lapis 1, ditolak tanpa DPJP aktif), dan pengecualian Lapis 1 menunggu keputusan pengguna (spec bagian 6).

- [ ] **Step 1: Write the failing tests**

```python
def test_soap_bedah_ditolak_tanpa_dpjp_aktif(self)                             # PermissionDenied 'Episode belum memiliki DPJP aktif'; tidak ada CPPT dan workflow baru
def test_soap_bedah_ditolak_bila_dpjp_ambigu(self)                             # dua penugasan aktif: 'Penugasan DPJP ambigu'
def test_soap_bedah_tersimpan_setelah_dpjp_ditetapkan(self)
def test_simpan_langkah_bedah_ditolak_tanpa_dpjp_aktif(self)                   # POST simpan Langkah 1 Bedah tanpa DPJP: 403
def test_cek_rujukan_tombol_tampil_hanya_saat_mode_aktif(self)
def test_cek_rujukan_memakai_validasi_rujukan_dan_tidak_menyimpan(self)       # mock validasi_rujukan; kunjungan.no_rujukan tidak berubah
def test_cek_rujukan_dibatasi_sepuluh_per_menit(self)                          # permintaan ke-11 429
def test_cek_rujukan_nomor_kosong_atau_tidak_valid_400(self)
def test_cek_rujukan_tamu_dan_peran_non_klinis_ditolak(self)
def test_cek_rujukan_galat_bpjs_memberi_pesan_ramah_bukan_500(self)            # mock raise
```

- [ ] **Step 2: Run** `PYTHONUTF8=1 python manage.py test pasien.tests_bedah_soap_rujukan -v 2` → Expected: tes cek rujukan FAIL; empat tes SOAP/langkah LULUS sejak awal karena aturannya sudah ada, sehingga menjadi tes pengunci tanpa perubahan kode (S13); catat hal itu di pesan commit dan laporan eksekusi. Bila salah satu tes SOAP/langkah gagal, perbaiki kodenya agar Bedah **menolak** tanpa DPJP aktif; jangan pernah melonggarkan blokir.
- [ ] **Step 3: Implement** endpoint cek rujukan (nomor rujukan diinput manual pada panel, S13).
- [ ] **Step 4: Run** modul sama + `pasien.tests_poli_no_doctor pasien.tests_bedah_rbac pasien.tests_professional_cppt` → Expected: PASS.
- [ ] **Step 5: Commit** `feat(pasien): kunci blokir SOAP Bedah tanpa DPJP dan tombol cek rujukan`.

### Penutup Fase 6

- [ ] Regresi berurutan; `python manage.py migrate pasien 0069 && python manage.py migrate akreditasi 0070 && python manage.py migrate` bersih.
- [ ] Uji peramban (Playwright, Task 9.2 mengulang): idle 10 menit (setel `idle_lock_menit=1` di dev), lapisan kunci tampil, sandi salah ditolak; matikan jaringan lalu simpan Langkah, cek IndexedDB hanya cipher teks, nyalakan jaringan lalu tawaran pemulihan; kanvas TTE pada consent; logout lalu kunci draf hilang.

---

## Fase 7: Alur lanjutan Langkah 9: booking kontrol, pengingat H-1, order pra-kontrol, hambatan KE 2, tiket Sp.An/UTD, daftar IBS lintas pasien (B10, B11)

Migrasi: `pasien/migrations/0071_booking_kontrol_tiket.py`, `pasien/migrations/0072_rls_booking_kontrol.py`.

### Task 7.1: `BookingKontrol` dan kapasitas dari `JadwalDokterPoli`

**Files:**
- Modify: `pasien/models.py` (model `BookingKontrol`)
- Create: `pasien/services/kontrol_slot.py`, `pasien/migrations/0071_booking_kontrol_tiket.py`, `pasien/migrations/0072_rls_booking_kontrol.py`
- Modify: `pasien/services/igd_assessment_workflow.py` (`_terbitkan_skdp_bedah` menerima `user`; pemanggil diperbarui)
- Test: `pasien/tests_bedah_booking_kontrol.py`

**Interfaces:**
- Consumes: `JadwalDokterPoli.kuota_maksimal`, `praktik_pada(tanggal)`, `is_tersedia`; `skdp.apply_jadwal_kontrol`.
- Produces:
  - `BookingKontrol(kunjungan_asal FK KunjunganPasien, pasien FK, unit FK UnitKerja, dokter FK user null, tanggal DateField, jam_estimasi TimeField null, status BOOKED|TANPA_SLOT|BATAL|HADIR, dibuat_oleh FK user, dibuat_at, catatan CharField(200, blank))`, unik aktif `(pasien, unit, tanggal)` bersyarat `status in (BOOKED, HADIR)`.
  - `kontrol_slot.sisa_kuota(unit, dokter, tanggal) -> int | None` (`kuota_maksimal` dikurangi booking aktif dan kunjungan terdaftar hari itu; `None` bila dokter tidak praktik).
  - `kontrol_slot.booking_dari_rencana(visit, user, tanggal) -> BookingKontrol` (status `BOOKED` bila kuota > 0, selain itu `TANPA_SLOT` dengan catatan "Kuota penuh atau dokter tidak praktik"; tidak pernah melempar karena kapasitas).
  - `_terbitkan_skdp_bedah(visit, draft, user)` (S14: hook menerima parameter `user`; saat ini `igd_assessment_workflow.py:404` bertanda tangan `(visit, draft)` dan satu pemanggil di baris 397) memanggil `booking_dari_rencana` setelah SKDP; kegagalan kapasitas tidak membatalkan penyimpanan Langkah 9.

- [ ] **Step 1: Write the failing tests**

```python
def test_booking_dibuat_booked_bila_kuota_tersedia(self)
def test_kuota_penuh_menghasilkan_tanpa_slot_dan_langkah_9_tetap_tersimpan(self)
def test_dokter_tidak_praktik_menghasilkan_tanpa_slot(self)
def test_sisa_kuota_memperhitungkan_booking_aktif(self)
def test_booking_ganda_pasien_unit_tanggal_ditolak_basis_data(self)
def test_status_batal_tidak_menghitung_kuota(self)
def test_simpan_langkah_9_memicu_booking_dan_skdp_tetap_terbit(self)
def test_jantung_tidak_memicu_booking(self)
```

- [ ] **Step 2: Run** `PYTHONUTF8=1 python manage.py test pasien.tests_bedah_booking_kontrol -v 2` → Expected: FAIL.
- [ ] **Step 3: Implement**; RLS `BookingKontrol` pola `0063_rls_...`.
- [ ] **Step 4: Run** modul sama + `pasien.tests_bedah_step9 pasien.tests_skdp` → Expected: PASS.
- [ ] **Step 5: Commit** `feat(pasien): booking kontrol Bedah dengan kapasitas dari jadwal dokter`.

### Task 7.2: Halaman pengingat H-1 dan kirim massal WhatsApp

**Files:**
- Create: `pasien/services/pengingat_kontrol.py`, `pasien/kontrol_views.py`, `templates/pasien/pengingat_kontrol.html`
- Modify: `pasien/urls.py`
- Test: `pasien/tests_bedah_pengingat_kontrol.py`

**Interfaces:**
- Consumes: `BookingKontrol`, `whatsapp.kirim_pesan_wa(nomor, pesan, jenis_pesan, kunjungan, idempotency_key)`, `WhatsAppLog.JENIS 'REMINDER_H1'`.
- Produces: `pengingat_kontrol.daftar_h1(unit, tanggal_kontrol) -> list[BookingKontrol]` (status `BOOKED` pada `tanggal_kontrol`; pasien tanpa nomor telepon ditandai); `pengingat_kontrol.kirim_massal(daftar, user) -> dict` (`{'terkirim','dilewati','gagal'}`; `idempotency_key=f'REMINDER_H1:{booking.pk}:{booking.tanggal}'`; pengiriman kedua dengan kunci sama dilewati); URL `pasien:pengingat_kontrol` (GET, `tanggal` bawaan besok) dan `pasien:pengingat_kontrol_kirim` (POST). Tidak ada penjadwal latar.

- [ ] **Step 1: Write the failing tests**

```python
def test_daftar_h1_memuat_booking_besok_saja(self)
def test_pasien_tanpa_telepon_ditandai_dan_tidak_dikirim(self)
def test_kirim_massal_menulis_log_reminder_h1(self)
def test_kirim_ganda_tidak_mengirim_dua_kali(self)                           # idempoten per booking
def test_booking_batal_dan_tanpa_slot_tidak_masuk_daftar(self)
def test_galat_gateway_dihitung_gagal_tanpa_menghentikan_sisanya(self)
def test_hanya_peran_pelayanan_unit_bedah_yang_mengakses(self)
```

- [ ] **Step 2: Run** `PYTHONUTF8=1 python manage.py test pasien.tests_bedah_pengingat_kontrol -v 2` → Expected: FAIL.
- [ ] **Step 3: Implement** (gateway di tes dipalsukan lewat `mock.patch('pasien.services.pengingat_kontrol.kirim_pesan_wa')`).
- [ ] **Step 4: Run** modul sama + `pasien.tests_whatsapp` → Expected: PASS.
- [ ] **Step 5: Commit** `feat(pasien): pengingat kontrol H-1 dengan kirim massal WhatsApp idempoten`.

### Task 7.3: Order penunjang pra-kontrol (`tanggal_rencana`)

**Files:**
- Modify: `pasien/models.py` (`OrderPenunjang.tanggal_rencana` DateField null), `pasien/migrations/0071_...`
- Modify: `pasien/services/penunjang_orders.py` (`order_batch` menerima kunci `tanggal_rencana`), `pasien/services/penunjang_billing.py` (tidak menagih sebelum `tanggal_rencana`), `templates/pasien/_poli_penunjang.html`
- Test: `pasien/tests_bedah_order_prakontrol.py`

**Interfaces:**
- Consumes: `order_batch` (kunci entri yang diizinkan), `charge_batch`.
- Produces: kunci `tanggal_rencana` (ISO `YYYY-MM-DD`, tidak boleh lampau, maksimal 90 hari ke depan; kosong berarti hari ini); order berstatus `DIPROSES` dengan `tanggal_rencana` di masa depan muncul pada daftar kerja unit penunjang hanya mulai hari rencana (`service_orders` memfilter `tanggal_rencana__lte=hari_ini` atau kosong) dan ditagih saat hasil dicatat.

- [ ] **Step 1: Write the failing tests**

```python
def test_order_dengan_tanggal_rencana_tersimpan(self)
def test_tanggal_lampau_dan_lebih_dari_90_hari_ditolak(self)
def test_order_masa_depan_tidak_tampil_di_antrean_penunjang_sebelum_harinya(self)
def test_order_tanpa_tanggal_rencana_berjalan_seperti_biasa(self)
def test_tagihan_tidak_dibuat_sebelum_hari_rencana(self)
def test_jantung_tidak_berubah(self)
```

- [ ] **Step 2: Run** `PYTHONUTF8=1 python manage.py test pasien.tests_bedah_order_prakontrol -v 2` → Expected: FAIL.
- [ ] **Step 3: Implement** sesuai Interfaces.
- [ ] **Step 4: Run** modul sama + `pasien.tests_poli_penunjang_f4 pasien.tests_penunjang_billing` → Expected: PASS.
- [ ] **Step 5: Commit** `feat(pasien): order penunjang pra-kontrol dengan tanggal rencana`.

### Task 7.4: Tarik hambatan komunikasi KE 2 otomatis

**Files:**
- Modify: `pasien/services/asuhan_bedah.py` atau `pasien/services/poli_context.py` bila ada (fungsi `hambatan_pasien`), `pasien/poli_workflow_views.py`, `templates/pasien/poli_workflow.html` (Langkah 9, ringkasan KE 2)
- Test: `pasien/tests_bedah_hambatan_ke2.py`

**Interfaces:**
- Consumes: `Pasien.pendidikan_terakhir`, `KunjunganPasien.hambatan_komunikasi`, `KunjunganPasien.hambatan_edukasi`.
- Produces: `hambatan_pasien(visit) -> list[dict]` (`{'butir','nilai'}` untuk `Pendidikan`, `Hambatan komunikasi`, `Hambatan edukasi`; nilai kosong tampil `Tidak dicatat`); butir bahasa, pendengaran, dan penglihatan tidak dibuat dan tidak ditambahkan diam-diam ke skema karena skema Langkah 5 Bedah tidak memuatnya (S14); ketiga butir itu dilaporkan pada laporan eksekusi sebagai celah yang menunggu keputusan; ringkasan dibaca saja (tidak mengubah payload Langkah 9).

- [ ] **Step 1: Write the failing tests**

```python
def test_ringkasan_memuat_tiga_butir_dari_data_kunjungan(self)
def test_nilai_kosong_ditulis_tidak_dicatat(self)
def test_tiga_butir_bahasa_pendengaran_penglihatan_tidak_ada(self)     # S14: tidak ada butir itu pada hasil dan skema Langkah 5 tidak bertambah
def test_ringkasan_tidak_mengubah_payload_langkah_9(self)
def test_ringkasan_tampil_di_langkah_9_bedah_bukan_jantung(self)
```

- [ ] **Step 2: Run** `PYTHONUTF8=1 python manage.py test pasien.tests_bedah_hambatan_ke2 -v 2` → Expected: FAIL.
- [ ] **Step 3: Implement** sesuai Interfaces.
- [ ] **Step 4: Run** modul sama + `pasien.tests_bedah_step9` → Expected: PASS.
- [ ] **Step 5: Commit** `feat(pasien): tarik hambatan komunikasi otomatis untuk edukasi KE 2`.

### Task 7.5: Layar penerima tiket Sp.An dan UTD serta daftar IBS lintas pasien

**Files:**
- Modify: `pasien/ibs_models.py` (`KonsulPraAnestesi` dan `PermintaanDarah`: `status_tiket` BARU|DITERIMA|SELESAI|DITOLAK, `diproses_oleh` FK user null, `diproses_at` DateTime null, `jawaban` CharField(300, blank)), `pasien/migrations/0071_...`
- Create: `pasien/services/ibs_tiket.py`, `templates/pasien/ibs_tiket.html`, `templates/pasien/ibs_daftar.html`
- Modify: `pasien/ibs_views.py`, `pasien/urls.py`, `config/settings.py` (`IBS_UNIT_KONSUL_ANESTESI`, `IBS_UNIT_PERMINTAAN_DARAH`)
- Test: `pasien/tests_bedah_ibs_tiket.py`

**Interfaces:**
- Consumes: `KonsulPraAnestesi`, `PermintaanDarah`, `JadwalOperasi`, `antrean_ibs`; konstanta settings (S15 [konfirmasi]) `IBS_UNIT_KONSUL_ANESTESI = 'KSM-ANESTESI'` dan `IBS_UNIT_PERMINTAAN_DARAH = 'LAB-BDRS'` di `config/settings.py` (kode unit ada di `seed_struktur_monsiskami`; `BANK-DARAH-BDRS` adalah unit anak `LAB-BDRS`, jadi tercakup sebagai turunan).
- Produces:
  - `ibs_tiket.tiket_masuk(user, jenis: str) -> QuerySet` (`jenis` `ANESTESI|DARAH`; Konsul Pra-Anestesi hanya untuk pengguna dengan unit `settings.IBS_UNIT_KONSUL_ANESTESI`; Permintaan Darah hanya untuk pengguna dengan unit `settings.IBS_UNIT_PERMINTAAN_DARAH` atau turunannya, ditelusuri lewat rantai `UnitKerja.parent`; selain itu kosong).
  - `ibs_tiket.ubah_status(tiket, user, status, jawaban='') -> tiket` (transisi sah `BARU→DITERIMA→SELESAI`, `BARU|DITERIMA→DITOLAK` dengan `jawaban` wajib; `SELESAI` memenuhi butir daftar periksa `KONSUL_ANESTESI`/`DARAH_SIAP` bila belum).
  - `ibs_tiket.daftar_ibs(tanggal, ruang=None) -> QuerySet[JadwalOperasi]` (lintas pasien, urut `jam_mulai`, hanya jadwal aktif).
  - URL `pasien:ibs_tiket` (GET daftar + POST ubah status) dan `pasien:ibs_daftar` (GET, `tanggal`, `ruang`).

- [ ] **Step 1: Write the failing tests**

```python
def test_unit_penerima_dibaca_dari_settings_bukan_kode_keras(self)    # override_settings(IBS_UNIT_KONSUL_ANESTESI='X') mengubah penerima
def test_pengguna_unit_turunan_lab_bdrs_menerima_permintaan_darah(self)   # mis. BANK-DARAH-BDRS
def test_penerima_anestesi_hanya_melihat_konsul_anestesi(self)
def test_penerima_darah_hanya_melihat_permintaan_darah(self)
def test_pengguna_poli_bedah_tidak_melihat_tiket_unit_lain(self)
def test_transisi_sah_dan_tidak_sah(self)                                   # SELESAI -> BARU ditolak
def test_penolakan_wajib_jawaban(self)
def test_selesai_memenuhi_butir_daftar_periksa_terkait(self)
def test_daftar_ibs_lintas_pasien_urut_jam_dan_dapat_difilter_ruang(self)
def test_jadwal_batal_tidak_tampil_di_daftar(self)
def test_post_langsung_oleh_peran_tidak_berwenang_ditolak(self)
```

- [ ] **Step 2: Run** `PYTHONUTF8=1 python manage.py test pasien.tests_bedah_ibs_tiket -v 2` → Expected: FAIL.
- [ ] **Step 3: Implement**; RLS tidak perlu (kolom pada tabel yang sudah dilindungi, tabel IBS tercakup migrasi lama; periksa bahwa `0072_rls_booking_kontrol` tidak menggandakan).
- [ ] **Step 4: Run** modul sama + `pasien.tests_ibs_models pasien.tests_ibs_form pasien.tests_bedah_rbac` → Expected: PASS.
- [ ] **Step 5: Commit** `feat(pasien): layar penerima tiket Sp.An dan UTD serta daftar IBS lintas pasien`.

### Penutup Fase 7

- [ ] Regresi berurutan; `python manage.py migrate pasien 0070 && python manage.py migrate` bersih.
- [ ] Uji peramban: finalkan Langkah 9 dengan rencana kontrol lalu lihat status booking; buka halaman pengingat H-1; login sebagai penerima Sp.An, terima tiket, tandai selesai; buka daftar IBS tanggal tertentu.

---

## Fase 8: Kerangka shadow billing INA-CBG (B11 sisi tagihan; Review Focus 4)

Migrasi: `pasien/migrations/0073_paket_inacbg.py`, `pasien/migrations/0074_rls_paket_inacbg.py`.

### Task 8.1: `PaketInaCbg`, `AturanPemetaanCbg`, impor Excel

**Files:**
- Create: `pasien/casemix_models.py`, `pasien/services/shadow_billing.py`, `pasien/management/commands/impor_paket_cbg.py`, `pasien/migrations/0073_paket_inacbg.py`, `pasien/migrations/0074_rls_paket_inacbg.py`
- Modify: `pasien/models.py` (impor), `pasien/admin.py`
- Test: `pasien/tests_bedah_shadow_billing.py`

**Interfaces:**
- Consumes: `openpyxl`, kode ICD-9 tindakan (`TindakanBedahPoli.icd9`) dan ICD-10 diagnosis kunjungan.
- Produces:
  - `PaketInaCbg(kode CharField(20), deskripsi CharField(300), tarif DecimalField(14,2), kelas CharField(10, blank), regional CharField(20, blank), versi_tarif CharField(40), berlaku_dari DateField, berlaku_sampai DateField null)`, unik `(kode, kelas, regional, versi_tarif)`.
  - `AturanPemetaanCbg(icd10_awalan CharField(10), icd9_awalan CharField(10, blank), paket FK PaketInaCbg, prioritas PositiveSmallInteger)`.
  - `shadow_billing.cari_paket(icd10: str, icd9_daftar: list[str], pada: date) -> PaketInaCbg | None` (aturan awalan terpanjang menang, lalu prioritas terkecil; paket di luar masa berlaku tidak dipakai).
  - Perintah `impor_paket_cbg <berkas.xlsx> [--dry-run]` (dua lembar `Paket` dan `Aturan`; baris cacat dilaporkan, baris sah tetap masuk; tidak ada seed tarif apa pun).

- [ ] **Step 1: Write the failing tests**

```python
def test_awalan_terpanjang_menang_lalu_prioritas(self)
def test_paket_di_luar_masa_berlaku_tidak_dipakai(self)
def test_tanpa_aturan_cocok_none(self)
def test_impor_dry_run_tidak_menulis(self)
def test_impor_baris_cacat_dilaporkan_dan_baris_sah_masuk(self)
def test_tidak_ada_data_tarif_bawaan_di_migrasi(self)                     # PaketInaCbg.objects.count() == 0 setelah migrate
```

- [ ] **Step 2: Run** `PYTHONUTF8=1 python manage.py test pasien.tests_bedah_shadow_billing -v 2` → Expected: FAIL.
- [ ] **Step 3: Implement**; RLS dua tabel.
- [ ] **Step 4: Run** modul sama + `python manage.py makemigrations --check --dry-run` → Expected: PASS.
- [ ] **Step 5: Commit** `feat(pasien): kerangka paket INA-CBG dan aturan pemetaan dengan impor Excel`.

### Task 8.2: Panel estimasi BPJS vs tagihan rumah sakit

**Files:**
- Modify: `pasien/services/shadow_billing.py` (`estimasi_kunjungan`), `pasien/poli_workflow_views.py`, `templates/pasien/poli_workflow.html` (panel pada Langkah 10 untuk penjamin BPJS), `pasien/services/bedah_dokumen.py` (tidak mencetak estimasi)
- Test: `pasien/tests_bedah_shadow_billing.py` (kelas `PanelEstimasiTest`)

**Interfaces:**
- Consumes: `BillingItem` (total tagihan kunjungan), `cari_paket`, `KunjunganPasien.penjamin`.
- Produces: `shadow_billing.estimasi_kunjungan(visit) -> dict` (`{'tersedia': bool, 'paket': PaketInaCbg|None, 'tarif_cbg': Decimal|None, 'total_rs': Decimal, 'selisih': Decimal|None, 'label': str, 'catatan': str}`); `label` selalu `"Estimasi, bukan hasil grouper E-Klaim"`; tanpa paket: `tersedia=False`, `catatan="Tarif paket belum diimpor"`; hanya untuk penjamin BPJS; angka tidak pernah ditulis ke PDF, nota, atau `BillingItem`.

- [ ] **Step 1: Write the failing tests**

```python
def test_panel_memuat_label_estimasi_bukan_grouper(self)                       # Review Focus 4
def test_tanpa_paket_menampilkan_tarif_paket_belum_diimpor_dan_tanpa_angka_cbg(self)
def test_selisih_tarif_cbg_dikurangi_total_rs(self)
def test_panel_hanya_untuk_penjamin_bpjs(self)                                 # umum: tidak tampil
def test_estimasi_tidak_masuk_pdf_dan_tidak_membuat_billing_item(self)
def test_panel_tidak_tampil_di_jantung(self)
def test_kasir_dan_klinisi_tanpa_hak_lihat_tagihan_tidak_melihat_angka(self)    # peran tanpa hak billing hanya melihat label
```

- [ ] **Step 2: Run** `PYTHONUTF8=1 python manage.py test pasien.tests_bedah_shadow_billing.PanelEstimasiTest -v 2` → Expected: FAIL.
- [ ] **Step 3: Implement** sesuai Interfaces.
- [ ] **Step 4: Run** modul sama + `pasien.tests_bedah_dokumen pasien.tests_billing` → Expected: PASS.
- [ ] **Step 5: Commit** `feat(pasien): panel estimasi tarif BPJS bayangan dengan label bukan hasil grouper`.

### Penutup Fase 8

- [ ] Regresi berurutan; `python manage.py migrate pasien 0072 && python manage.py migrate` bersih.
- [ ] Uji peramban: impor Excel contoh dummy, buka Langkah 10 kunjungan BPJS (estimasi tampil dengan label), kunjungan umum (tidak tampil), tanpa paket ("Tarif paket belum diimpor").

---

## Fase 9: Verifikasi akhir dan operasi produksi

### Task 9.1: Regresi penuh dan reversibilitas migrasi

**Files:** tidak ada perubahan kode; hanya bila regresi menemukan galat.

- [ ] **Step 1:** Jalankan berurutan, satu per satu, dan simpan log:

```bash
PYTHONUTF8=1 python manage.py test pasien --noinput
PYTHONUTF8=1 python manage.py test klinis --noinput
PYTHONUTF8=1 python manage.py test akreditasi --noinput
PYTHONUTF8=1 python manage.py test accounts --noinput
```
Expected: semua hijau (14 kegagalan `sdm` bawaan lingkungan di luar cakupan).
- [ ] **Step 2:** Mundurkan dan majukan kembali pada basis data uji kosong: `python manage.py migrate pasien 0064 && python manage.py migrate klinis 0011 && python manage.py migrate akreditasi <nomor_sebelum_0069> && python manage.py migrate` (nomor akreditasi sebelum migrasi pertama plan ini, setelah TB-1); `python manage.py makemigrations --check --dry-run` → "No changes detected".
- [ ] **Step 3:** `python manage.py check` dan `python manage.py check --deploy` tanpa peringatan baru.
- [ ] **Step 4:** Commit hanya bila ada perbaikan: `fix: perbaikan hasil regresi penuh Poli Bedah v2.3 sisa`.

### Task 9.2: Uji peramban Playwright (Langkah 1 sampai 10 Bedah dan regresi Jantung)

**Files:** skrip uji lokal di `scratchpad` (tidak di-commit) memakai server dev dengan basis data uji.

- [ ] **Step 1:** Mulai server dev (`python manage.py runserver 8765`) dengan data dummy dan seed lokal (`seed_indikator_unit_bedah`, `seed_master_idnt`, `seed_master_drp`, `seed_draf_spo_poli_bedah`, `seed_tautan_regulasi_eksternal --tanpa-jaringan`).
- [ ] **Step 2:** Jalankan Bedah Langkah 1 sampai 10 sebagai DPJP, perawat, gizi, farmasi: asesmen pra-bedah, surat operasi `SPO-BED-...`, asuhan terstruktur, hasil lab dengan rujukan sah, consent penunjang, tiket anestesi, booking kontrol, estimasi BPJS; unduh dokumen Langkah 10 (laporan tindakan, insiden, RM lengkap).
- [ ] **Step 3:** Review Focus 3: simulasikan offline, ketik pada Langkah 9, baca `indexedDB.databases()` dan dump isi: nama pasien tidak ditemukan sebagai teks; logout; muat ulang: kunci draf tidak ada, rekaman tidak terbuka.
- [ ] **Step 4:** Regresi Jantung: buka satu kunjungan Jantung Langkah 1 sampai 10, pastikan tidak ada kunci idle, tidak ada kunci draf, lencana High Alert tidak merusak resep, dan indikator `IMU-POLJAN-*` tetap tercatat saat finalisasi.
- [ ] **Step 5:** Periksa konsol peramban bebas galat JS; simpan tangkapan layar di scratchpad untuk laporan.

### Task 9.3: Operasi produksi (hanya atas izin pengguna)

- [ ] **Step 1:** Setelah semua fase digabung ke `master` atas izin pengguna: Vercel menjalankan `migrate` saat cold start; periksa log (lihat catatan "Cek produksi").
- [ ] **Step 2:** Seed produksi satu kali: `seed_indikator_unit_bedah`, `seed_master_idnt`, `seed_master_drp` (kosong bila sumber resmi tidak dapat diakses, S5; laporkan), `seed_draf_spo_poli_bedah`, `seed_tautan_regulasi_eksternal` (dengan `--url-kmk-1596` hanya bila terverifikasi manual). Pengaturan produksi: `IBS_UNIT_KONSUL_ANESTESI` dan `IBS_UNIT_PERMINTAAN_DARAH` dikonfirmasi pengguna (S15).
- [ ] **Step 3:** Pengaturan: `SystemConfig.idle_lock_menit` (bawaan 10), `POLI_CONSENT_TTD_WAJIB` (mulai False; aktifkan setelah pelatihan petugas), tandai `ItemPenunjang.butuh_consent` dan `ProdukFarmasi.flags` lewat admin oleh pihak RS.
- [ ] **Step 4:** Data milik RS (tidak boleh diisi pelaksana): nilai rujukan lab (impor Excel lalu disahkan kepala lab), tarif paket CBG (impor Excel), daftar LASA/High Alert, kuota `JadwalDokterPoli`.

---

## Self-Review

1. **Spec coverage:** B1 (T1.1 sampai T1.3), B2 (F2: T2.1 sampai T2.5), B3 dan B4 (T1.4, T1.5), B5 (F3), B6 (F4), B7 (F5), B8 (T6.1), B9 (T6.2, T6.3), B10 dan B11 (F7 dan F8), B12 (T6.4), B13 (T6.5), B14 (T1.6). Ruling S1 sampai S17 dipetakan pada daftar "Diputuskan" di bawah. Fase 9 menutup verifikasi akhir.
2. **Step scan:** tiap task memuat tes bernama dengan asersi spec, tanda tangan fungsi dan parameter, lokasi berkas. Badan fungsi hanya untuk tiga algoritma yang tidak ditentukan tes (`usulan_puasa`, `nomor_surat_berikut`, `pilih_rujukan`) dan penurunan kunci AES-GCM. Nilai yang bergantung data RS atau sumber resmi (rujukan, tarif, ambang, daftar IDNT/DRP) tidak ada isinya di plan.
3. **Konsistensi nama dan tipe (diperiksa terhadap kode):** `IndikatorMutu.DIMENSI_CHOICES` memuat semua dimensi S17 (`TEPAT_WAKTU, AMAN, BERPUSAT_PASIEN, EFEKTIF`); `PenugasanDpjpEpisode.assignment_type` (bukan `peran`) dipakai T6.1; `_terbitkan_skdp_bedah(visit, draft)` saat ini tanpa `user` dan ditambah di T7.1; unit `IGD`, `KSM-ANESTESI`, `LAB-BDRS`, `BANK-DARAH-BDRS` ada di `seed_struktur_monsiskami`. Antar task: `ItemPenunjang.butuh_consent` (T5.1) dipakai T5.5; `TindakanBedahPoli.informed_consent` dan `informed_consent_at` (T1.2) dipakai T1.3 dan T1.4; `AsesmenPraBedah` (T2.1) dipakai T2.2 sampai T2.5; `BookingKontrol` (T7.1) dipakai T7.2; `DOKUMEN_TAMBAHAN` (T1.4) diperluas T1.5; `muat_dokumen` (T3.4) dipakai dua perintah seed. Nomor migrasi sementara dan berurutan: pasien 0065 sampai 0074; klinis 0012 sampai 0015; akreditasi 0069 sampai 0071 (nomor TB-1 di luar plan ini). Berkas `0070_*` pasien dan akreditasi beda aplikasi, tidak bentrok.
4. **Review Focus:** lima butir punya tes pada task pemilik (1: T1.3 dan T6.2/T6.3; 2: T5.1 dan T5.3; 3: T6.3 dan T9.2; 4: T8.2; 5: T5.5 dan T6.4).
5. **Proporsi:** 42 task (Fase 1: 6, 2: 5, 3: 6, 4: 4, 5: 6, 6: 5, 7: 5, 8: 2, 9: 3) ditambah langkah awal TB-1 di Fase 1; plan menetapkan antarmuka, tes, dan keputusan, bukan badan kode.

---

## Diputuskan (ruling manajer, spec bagian 6a)

Tiap temuan penulisan plan sebelumnya sudah dijawab. Pemetaan temuan ke ruling:

- **Temuan 1 (consent indikator 04): Diputuskan S2** (T1.2: `informed_consent` dan `informed_consent_at`, invasif ditolak tanpa consent di form dan layanan, tes lama diperbarui, batasan urutan waktu di profil indikator 04).
- **Temuan 2 (`definisi_operasional` dan `sumber_data`): Diputuskan S1** (field itu milik TB-1 plan PMKP; plan ini tidak membuat migrasi; langkah awal Fase 1 mengerjakan TB-1 bila belum ada di master; semua nomor migrasi sementara).
- **Temuan 3 (penyebut indikator 02): Diputuskan S3** (kunjungan selesai dengan waktu tunggu terukur; T1.3).
- **Temuan 4 (hak isian asuhan): Diputuskan S4** (payload di Langkah 9 dengan `roles` per kelompok; Langkah 8 tetap hanya DPJP; T4.2).
- **Temuan 5 (seed IDNT dan DRP): Diputuskan S5** (hanya dari sumber resmi yang dapat dikutip, `perlu_verifikasi=True`; bila sumber tidak dapat diakses seed kosong dan dilaporkan; dilarang dari ingatan; T4.1).
- **Temuan 6 (label B14): Diputuskan S6** (hanya label tampilan; T1.6).
- **Temuan 7 (KMK 1596/2024 dan berkas lama): Diputuskan S7** (`--url-kmk-1596` lalu verifikasi judul; berkas bersumber kosong di Regulasi Internal; T3.2 dan T3.3).
- **Temuan 8 (`NilaiRujukan.parameter` dan gerbang consent): Diputuskan S8** (T5.1 dan T5.5).
- **Temuan 9 (checklist pra-operasi): Diputuskan S9** (boleh menahan finalisasi jadwal aktif; `kategori_operasi` opsional; helper `lengkapi` diperbarui; T2.5).
- **Temuan 10 (dokter jaga): Diputuskan S10** (unit `IGD` atau turunannya, atau `SUBSTITUTE` pada episode itu, [konfirmasi]; T6.1).
- **Temuan 11 (cakupan kunci idle dan draf): Diputuskan S11** (hanya RME Poli Bedah; kunci per sesi; batasan dicatat; T6.2 dan T6.3).
- **Temuan 12 (TTE kanvas): Diputuskan S12** (flag `POLI_CONSENT_TTD_WAJIB` bawaan False; T6.4).
- **Temuan 13 (SOAP tanpa DPJP dan cek rujukan): Diputuskan S13** (blokir SOAP tanpa DPJP sudah ada di master lewat ADR-11 butir 4 dan dikunci dengan tes, tidak dilonggarkan; pengecualian Lapis 1 menunggu pengguna; nomor rujukan manual; T6.5).
- **Temuan 14 (hambatan KE 2 dan hook SKDP): Diputuskan S14** (tiga butir yang tidak ada dilaporkan, tidak ditambahkan; hook menerima `user`; T7.1 dan T7.4).
- **Temuan 15 (penerima tiket): Diputuskan S15** (`KSM-ANESTESI`; `LAB-BDRS` atau turunannya; konstanta `IBS_UNIT_KONSUL_ANESTESI` dan `IBS_UNIT_PERMINTAAN_DARAH` di settings, [konfirmasi]; T7.5).
- **Temuan 16 (efek samping dokumen terindeks): Diputuskan S16** (tes dokumen Bedah dan f7 Jantung dijalankan ulang tanpa mengubah harapan Jantung; T1.4 dan T1.5).
- **Temuan 17 (dimensi mutu): Diputuskan S17** (tabel persis; 04 `BERPUSAT_PASIEN`; seed idempoten, target dan arah hanya saat dibuat; T1.1).
- **Tinjauan manajer: Diputuskan S18** (TTE kanvas menyimpan tanda tangan pasien/wali dan saksi sesuai spec B12: `TandaTanganConsent` FK dengan `UniqueConstraint(consent, penanda)`, penanda `PASIEN|WALI|SAKSI`; T6.4). Perbaikan lain: `throttle.cek` dipanggil dengan argumen keyword-only `limit=` dan `window_detik=` (T6.2, T6.5); Task 6.5 mengunci blokir SOAP tanpa DPJP, bukan melonggarkannya (S13).

Sisa yang menunggu pengguna atau klinisi (bukan temuan plan): spec bagian 6, dan dua nilai bertanda [konfirmasi] (S10 definisi dokter jaga, S15 kode unit penerima).
