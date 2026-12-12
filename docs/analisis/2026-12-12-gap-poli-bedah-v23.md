> Disalin dari laporan subagen pemeta gap (baca-saja, statis, master 79fe2db) pada 2026-12-12. Desain lanjutan: `docs/superpowers/specs/2026-12-12-poli-bedah-v23-sisa-design.md`.

# Gap analisis: Modul RME Polispesialis Bedah ARIMA v2.3 Final vs web ARima (master 79fe2db)

Tanggal: 2026-12-12. Mode baca-saja. Bukti dari kode di `.worktrees/cek-master` (path relatif ke sana), plan `docs/superpowers/plans/2026-12-06-poli-bedah-v23.md`, dan ledger `.worktrees/poli-bedah/.superpowers/sdd/2026-12-06-poli-bedah-v23/progress.md`. Tes TIDAK dijalankan ulang pada sesi ini; status "teruji" berarti ada berkas tes yang menyasar butir itu (`pasien/tests_bedah_*.py`, `klinis/tests_poli_bedah_*.py`, `akreditasi/tests_pusat_berkas*.py`) dan ledger mencatatnya hijau pada 2026-12-06 sampai 08.

## Ringkasan

Dari 61 butir kebutuhan yang saya pecah (tabel di bawah): **SUDAH 37 (61%)**, **SEBAGIAN 18 (30%)**, **BELUM 6 (10%)**.
Kerangka inti (10 langkah, Lapis 1/2, IBS, tindakan poli, 9 dokumen PDF, EP 8 bab, Pusat Berkas, RBAC, antrean) sudah ada dan teruji. Celah ada di fitur "pelengkap" (tooltip nilai normal, SDKI-SLKI-SIKI/IDNT/DRP terstruktur, INA-CBGs/shadow billing, indikator PDCA unit Bedah, eskalasi nilai kritis, AI) dan di beberapa item Pusat Berkas.

Catatan metodologi: "SUDAH" tidak berarti seluruh sub-butir mikro terbukti satu per satu; untuk langkah 1-6 saya mengandalkan skema `pasien/schemas_bedah.py`, `pasien/workflow_schemas.py`, plan, ledger, dan tes, bukan membaca tiap pilihan dropdown.

## Bagian dokumen yang BARU dibanding plan 2026-12-06

Hasil perbandingan teks docx hari ini dengan plan (yang mengutip G1-G12, tujuh+dua dokumen, Langkah 1-10, Pusat Dokumen): **tidak ada bagian besar yang tidak disebut sama sekali di plan**. Docx lama tidak tersedia untuk diff harfiah, jadi ini penilaian berdasarkan isi plan. Hal yang perlu dicek pengguna karena kecil/eksplisit di docx hari ini dan tidak dijabarkan di plan:

1. Permintaan "link ke PP 47/2021 dan KMK HK.01.07/MENKES/1128/2022" pada Regulasi Eksternal (baris 510-511) dan pemisahan tiga menu unggah (Eksternal / Internal / SOP): plan hanya memuat "tiga kelompok (Regulasi, Pedoman, SOP)". Ledger Task 7.3 mencatat tautan dan menu terpisah belum ada. Kemungkinan ini tambahan di versi unduhan baru atau terlewat sejak awal.
2. Bagian "Dokumen Aktifitas" kini memuat 9 dokumen (7 + Asesmen Pra-Bedah + Surat Pengantar Operasi); plan sudah 9, jadi bukan baru. Pertanyaan pengguna menyebut 7, yang benar 9 (dua terakhir ditambahkan penulis di bawah daftar).
3. Catatan kecil di baris 476-477 ("cetak lengkap RM pdf", "tambahkan SOAP") ditangani plan G8 (sudah ada).
4. Baris 164-178 (toolbar metode input Langkah 8 dan 9: Manual / Master / Bantuan AI + provenance) dan Langkah 8 Lapis 1 butir 2 (SDKI-SLKI-SIKI, IDNT, DRP) tidak muncul sebagai task di plan; ledger Fase 3 mencatatnya "belum dibuat". Ini celah, bukan bagian baru.

## Tabel butir

Legenda: S = SUDAH, P = SEBAGIAN, B = BELUM.

| # | Butir | Status | Bukti / kekurangan |
|---|---|---|---|
| A1 | Notasi klinis baku (≤ ≥ → ± × cm, TBSA) | S | `pasien/schemas_bedah.py:195` (TBSA), `workflow_schemas.py:1237` validasi TBSA; plan Global Constraints. Em dash sengaja diganti titik dua (ledger Ruling) |
| A2 | Istilah baku (RME, EP, Informed Consent, Site Marking, Cetak/Ekspor PDF) | S | Plan; label sidebar diganti "Poli Spesialis Bedah" (ledger Fase 8); dropdown modal masih "Poli Bedah Umum" (deferred) |
| B1 | Pola Lapis 1 / Lapis 1 + 2 (mode tampilan) | S | `pasien/poli_workflow_views.py:123,215`, `static/js/poli-workflow.js:141` |
| C1.1 | Langkah 1 Lapis 1: identitas, No. Kunjungan, jenis kunjungan, penjamin | S | `schemas_bedah.py`, `tests_bedah_step12.py` |
| C1.2 | Langkah 1 Lapis 2: asal rujukan, status SEP/surat kontrol, DPJP wajib sebelum "Dilayani" | P | Dropdown ada; DPJP wajib divalidasi lewat RBAC, bukan blok hard saat klik SOAP (ledger Task 8.1). Verifikasi VClaim real-time untuk status rujukan tidak terbukti terhubung di modul poli (bridging ada di `pasien/services/bpjs_vclaim.py` untuk APM) |
| C2.1 | Langkah 2: cara datang, 6 pilihan red flags, timestamp, banner merah, transfer ke IGD | S | `pasien/models.py:598,851` (`red_flag_at`), `pasien/services/poli_transfer`, `tests_bedah_step12.py` |
| C2.2 | Langkah 2 Lapis 2: onset dan mekanisme | S | `schemas_bedah.py:75` dst. |
| C3.1 | Langkah 3: keluhan, benjolan/luka, gejala penyerta | S | `tests_bedah_step36.py` |
| C3.2 | Langkah 3 Lapis 2: riwayat operasi, merokok + Indeks Brinkman, kehamilan (peringatan radiologi), antikoagulan + flag, alergi + badge | S | `pasien/models.py:389` (`indeks_brinkman`), `schemas_bedah.py:21,115`, `poli_allergy`. Catatan: Brinkman = batang/hari × tahun (plan menulis ÷20, ledger koreksi) |
| C4.1 | Langkah 4: TD + MAP + alert, nadi, RR, SpO2, suhu, indikator warna | S | `models.py:375-418` (`map_kategori`, `ttv_alerts`) |
| C4.2 | Langkah 4 Lapis 2: BB/TB, IMT + kategori Asia-Pasifik, selisih BB, NRS ≥ 4 membuka PQRST | S | `poli_workflow_views.py:585,607` (delta BB, kategori IMT) |
| C5 | Langkah 5: risiko jatuh, fungsional, MST, psikologis, sosial, spiritual (EP HPK) | S | `schemas_bedah.py:143`, `poli_workflow_views.py:601` |
| C6.1 | Langkah 6 Lapis 1: keadaan umum/GCS, generalis, lokalis Look-Feel-Move + dimensi cm | S | `schemas_bedah.py`, `tests_bedah_step36.py` |
| C6.2 | Diagram anatomi tubuh utuh depan/belakang, zoom, site marking, anotasi | S | `tests_bedah_anatomi.py`, ledger Fase 1 dan Task 8.3 (zoom diuji peramban) |
| C6.3 | Langkah 6 Lapis 2: klasifikasi luka (+TBSA), pemeriksaan khusus, perfusi | S | `schemas_bedah.py:195-204` |
| C-bebas | "Tambah Menu mengisi bebas" (Langkah 3-6, kosong di docx) | S | Ditafsir plan G1: kolom "Catatan tambahan (bebas)". Tafsir, bukan spesifikasi |
| C7.1 | Langkah 7: katalog 3 level (4 L1, L2, L3) + 4 bundel Quick Order | S | `klinis/services/poli_bedah_seed.py:135` (BUNDEL), `klinis/management/commands/seed_poli_bedah_penunjang.py`, `klinis/tests_poli_bedah_penunjang.py`. Bundel konstanta kode (ubah isi perlu deploy) |
| C7.2 | Status order terpisah dari interpretasi (radiologi, PA), nomor sediaan PA | S | `tests_bedah_step7.py`; interpretasi hanya bila "Selesai Terbaca" (Ruling) |
| C7.3 | Routing unit + 4 timestamp order (order, diterima, hasil tervalidasi) + prioritas Reguler/Cito | S | `pasien/services/penunjang_orders.py`, `penunjang_results.py` (dipakai bersama Jantung) |
| C7.4 | Nilai kritis: pemicu ambang, badge berkedip, log read-back SKP 2 | S | `pasien/services/nilai_kritis.py`, `tests_bedah_kritis.py`. Ambang perlu pengesahan klinis (G6) |
| C7.5 | Eskalasi 15 menit ke Dokter Jaga/Kepala Unit + notifikasi ke perangkat DPJP | P | `nilai_kritis.py:90-93` (`perlu_eskalasi`) hanya tampil sebagai badge DPJP; tidak ada pengiriman ke Dokter Jaga/Kepala Unit dan tidak ada dorongan perangkat (keputusan G11, ledger Fase 2) |
| C7.6 | Tooltip nilai normal per usia/jenis kelamin + tren naik/turun | B | BELUM DITEMUKAN (grep `nilai_rujukan`, `reference_range`, `rentang_normal`, `tooltip`, `tren` di pasien/klinis/templates/static kosong) |
| C7.7 | Pembagian tarif jasa pelaksana vs sewa alat/BHP + pembebanan per penjamin (INA-CBGs shadow billing vs kasir) | P | Penagihan penunjang ke kasir ada (`penunjang_billing.py`); pemetaan paket INA-CBGs dan shadow billing tidak ditemukan (grep `ina-cbg`, `shadow`, `paket_klaim` di pasien/klinis nihil) |
| C7.8 | Brosur edukasi penunjang (AI) + e-Consent penunjang berisiko (CT kontras, FNAB) | P | `klinis/services/ai_poli.py:184` (`brosur_ai`) ada tapi untuk poli jantung dan fitur AI poli dimatikan bawaan; consent penunjang berisiko khusus Bedah tidak ditemukan |
| C7.9 | Upload multi-file hasil penunjang + nama file jadi judul PDF; PACS viewer | P | Lampiran/ekspor ada (`pasien/services/lampiran_ekspor.py`, `igd_attachments.py`); tombol Buka PACS tidak ditemukan |
| C7.10 | Input bebas: order khusus/rujuk luar dan hasil eksternal tanpa tagihan | B | BELUM DITEMUKAN pada `poli_penunjang.py`, `penunjang_orders.py`, `poli-penunjang.js` (grep "rujuk luar", "eksternal", "non-katalog") |
| C8.1 | Langkah 8: diagnosis ICD-10 (8 pintasan, sisi, kepastian, sekunder) | S | `pasien/services/poli_bedah_diagnosis.py`, `tests_bedah_step8.py`; pintasan dicocokkan ke master, yang tak cocok dilaporkan (G5) |
| C8.2 | Diagnosis keperawatan SDKI-SLKI-SIKI terstruktur | P | Endpoint `api_sdki` dan master ada (`klinis/data/master_tarif.py:19-68`, `templates/pasien/poli_workflow.html:224`); rencana asuhan SIKI tertaut CPPT/serah terima tidak dibuat untuk Bedah (ledger Fase 3 deferred) |
| C8.3 | Diagnosis gizi IDNT (PES) dan DRP | B | `poli_workflow.html:256` menyatakan "Master IDNT belum tersedia"; DRP: nihil di kode |
| C8.4 | Toolbar input Manual / Master / Bantuan AI + provenance sumber isian | P | Toolbar ada (`_poli_input_toolbar.html`); AI poli mati bawaan (`config/settings.py`, `ai_enable_poli`); provenance per isian tidak terbukti |
| C8.5 | Klasifikasi urgensi 4 kelas + pemicu alur (cito = transfer) | S | `poli_bedah_alur.py`, `tests_bedah_urgensi.py` |
| C9.1 | Rencana tindak lanjut 7 pilihan, SPRI otomatis, resume rujukan | S | `schemas_bedah.py:259`, `tests_bedah_step9.py`, `igd_finalization.py:214` |
| C9.2 | E-Resep + CDSS (interaksi, alergi, duplikasi), audit trail, instruksi henti obat pra-op | P | Mesin resep dipakai bersama (`medication_safety.py`, `poli_workflow_views.py:397`); instruksi henti obat tampil di SPRI (ledger). Aturan interaksi bergantung data ("Aturan interaksi obat belum diisi" bila kosong); penanda High Alert/LASA tidak ditemukan; timestamp telaah/serah terima apoteker tidak diverifikasi |
| C9.3 | Penjadwalan operasi IBS: jenis OK, durasi, anestesi, tiket konsul pra-anestesi, bank darah, instruksi pra-bedah | S | `pasien/ibs_models.py:13-50`, `pasien/services/ibs.py`, `tests_ibs_*`. Tiket konsul anestesi/darah belum punya layar penerima (ledger) |
| C9.4 | Site marking, e-consent bedah dan anestesi, daftar periksa pra-bedah, surat pengantar operasi | P | Ada (ledger Task 4.2). TTE consent berupa catatan nama saksi + cetak, tanda tangan kanvas belum ada |
| C9.5 | Edukasi: topik, metode, teach-back, TTE pasien/edukator, PDF bukti ke repositori KE; auto-pull hambatan edukasi | P | Ada kecuali auto-pull hambatan KE 2 (ledger deferred) |
| C9.6 | Jadwal kontrol 6 pilihan, e-SKDP, order penunjang sebelum kontrol, booking slot antrean (APM/Mobile JKN) + pengingat | P | Pilihan + e-SKDP ada (`skdp.py`); order penunjang pra-kontrol, booking slot otomatis, pengingat WhatsApp belum (ledger deferred) |
| C9.7 | CPPT: PPA lintas profesi, status Draft/Menunggu/Final, SLA 24 jam, QR terenkripsi, verifikasi DPJP, addendum | S | `pasien/services/cppt_pengesahan.py`, `tests_bedah_rbac.py` (CPPT per profesi), mesin bersama Jantung |
| C9.8 | CPPT multi-perangkat: frasa cepat, kanvas stylus (Pointer Events), konversi ICR | P | `static/js/poli-input.js` (kanvas, frasa); ICR hanya bila peramban punya `createHandwritingRecognizer`; dikte suara mati bawaan (`POLI_DIKTE_ENABLED=false`) |
| C9.9 | Ketahanan: local draft queue terenkripsi, auto-lock idle di perangkat bersama | B | BELUM DITEMUKAN untuk RME poli (hanya `idle_timeout` di kiosk APM) |
| C9.10 | Tindakan poli: 8 master + "tanpa tindakan", RKK, ICD-9 (jika di master), laterality, jumlah lesi, mini time-out 4 butir | S | `pasien/services/tindakan_poli.py`, `pasien/tindakan_bedah_views.py`, `tests_tindakan_poli_*`, seed ICD-9 (`seed_icd9_poli_bedah.py`) |
| C9.11 | BMHP: pengurangan stok depo, tagihan per penjamin, trigger PA | S | `tindakan_poli.py:267,212` (`_kirim_pa`, tagihan); tanpa tarif master → ditandai "tarif belum ditetapkan" (G12) |
| C9.12 | Status billing Draft/Berjalan → Siap Bayar/Final saat tutup kunjungan | P | Tagihan terakumulasi (`BillingItem`); pemetaan INA-CBGs/shadow tidak ada (lihat C7.7) |
| C9.13 | Panel kanan: PPK/SOP + hover preview, consent otomatis, brosur AI, unggah multi-file (MRMIK) | P | Unggah dan consent ada; hover preview ringkasan PPK/SOP tidak ditemukan; brosur AI mati bawaan; tautan acuan Triase/SOP Cito di Langkah 2 ada (`_acuan_bedah`) |
| C10.1 | Langkah 10: versi, kondisi akhir, respons, TTV akhir (warning), 5 disposisi + dokumen | S | `tests_bedah_step10.py`, `templates/pasien/poli_workflow.html:802` |
| C10.2 | Manajemen bed real-time pada disposisi rawat inap | S | Dipakai bersama (bed manager IGD/ranap, plan 0c) |
| C10.3 | Insiden KNC/KTD/penundaan → form singkat + hubungan ke matriks PDCA unit | P | Form dan `INSIDEN_JENIS_MAP` ada (`igd_finalization.py:247`); **indikator PDCA unit Bedah tidak diumpan** (`_record_unit_indicators` mengembalikan `{}` untuk Bedah, `igd_finalization.py:~436`, ledger "belum ada indikator mutu unit Bedah"); ekspor PDF laporan insiden unit belum ada |
| C10.4 | Finalisasi Draft → Menunggu → Final Terkunci, addendum wajib alasan, cek kelengkapan sebelum final | S | `igd_finalization.py`, `poli_completeness.py`, `tests_bedah_step10.py` |
| D | Lampiran contoh CPPT apendektomi | S | Contoh, bukan fungsi (dipakai sebagai data uji format) |
| E | Wireframe + tombol "cetak lengkap RM PDF (+SOAP)" | S | `pasien/bedah_dokumen_views.py`, `bedah_dokumen.py:399` (CPPT SOAP/ADIME di RM lengkap), `tests_bedah_dokumen.py` |
| F1 | Antrean: kolom identitas lekat, ikon alergi/antikoagulan/nilai kritis, badge Cito, DPJP "Belum ditetapkan", deep-link SOAP/Penunjang/Disposisi, ikon Detail longitudinal | S | `tests_bedah_antrean.py`, `tests_bedah_dasbor.py`, `poli_longitudinal.py` |
| F2 | RBAC per peran (perawat, DPJP, farmasi/gizi/fisio, kasir/RM/admin IBS, unit lain 403) | S | `tests_bedah_rbac.py` (22 tes); 3 celah RBAC ditutup (ledger Task 8.2) |
| G1 | Matriks EP 8 bab (ARK, PP, PAB, HPK, KE, KPS, PMKP, SKP): seed aturan + dokumen bukti | P | `klinis/management/commands/seed_poli_bedah_ep.py` (16 aturan asesmen, 2 aturan tindakan), `klinis/tests_poli_bedah_ep.py`; dokumen terindeks ke bab AKP dan PAB (`bedah_dokumen.py:27 BAB_DOKUMEN`). Kurang: Laporan Tindakan Bedah Minor (bukti PAB) dan ekspor PDF laporan insiden (PMKP/SKP) belum menjadi dokumen; e-Consent dan Bukti Edukasi punya cetak sendiri tapi di luar daftar sembilan dokumen |
| H1 | Menu "Pusat Berkas" kanan atas (Regulasi, Pedoman, SOP) | S | `akreditasi/pusat_berkas*.py`, `akreditasi/tests_pusat_berkas.py` (48 tes), menu topbar |
| H2 | Unggah multi-dokumen; nama file = nama dokumen; baca nomor + masa berlaku (usulan "perlu dikonfirmasi"); unduh; cetak PDF | S | `akreditasi/dokumen_parser.py`, `EvidenceFile.nomor_dokumen` `akreditasi/models.py:455`, `tests_dokumen_parser.py` (20 tes). Pembacaan berbasis aturan, bukan AI; PDF bukan-teks (scan) tidak terbaca |
| H3 | Tautan otomatis ke EP standar akreditasi | P | Tautan manual lewat modal bukti/cari EP (ledger Task 7.2); "tautan EP otomatis tidak dibuat" (ledger Task 7.3) |
| H4 | Regulasi eksternal: menu upload sendiri + link PP 47/2021 dan KMK 1128/2022; internal terpisah | B | BELUM DITEMUKAN (grep "47 Tahun 2021" nihil; ledger: kelompok Regulasi memuat keduanya) |
| H5 | Seed draf Pedoman, Kebijakan, SK, SOP Cito, Triase (placeholder dipertahankan) | S | `akreditasi/management/commands/seed_draf_regulasi_bedah.py`, `fixtures/draf_regulasi_bedah.json`, `tests_pusat_berkas_seed`. Dokumen di PDF diratakan jadi paragraf; Uraian Tugas dipecah sendiri; seed produksi perlu dijalankan |
| H6 | SPO poli bedah (3 kelompok SPO + kelengkapan dokumen unit) sebagai dokumen | P | Hanya SOP Cito dan Triase yang di-seed; narasi SPO Alur Pasien, Tindakan Bedah Minor, PPI/Logistik/Darurat dan tabel kelengkapan unit (baris 719-739) tidak ada sebagai draf |
| H7 | Dokumen Aktifitas 9 PDF identitas pasien: Kontrol Pasca-Op, Disposisi Ranap, Rujukan Eksternal, Resume, Pengantar Ranap, Asesmen Pra-Bedah, Pengantar Operasi | S | `bedah_dokumen.py:39-47` (7 dokumen per kunjungan); Triase dan SOP Cito sebagai dokumen acuan tetap (keputusan G7); `tests_bedah_dokumen.py` (26 tes). Asesmen Pra-Bedah: Mallampati, ASA, Caprini, NPO tidak terlihat di `bedah_dokumen.py` lewat grep; perlu dicek isi PDF |
| H8 | Indikator mutu unit rawat jalan (Bab V: 7 indikator) | B | Tidak ada pengumpan indikator Bedah (`_record_unit_indicators` dilewati); definisi hanya ada di draf Pedoman |

Hitungan per status: S = 37, P = 18, B = 6 (C7.6, C7.10, C8.3, C9.9, H4, H8).

## Bergantung data / seed / flag produksi (kode ada, fungsi tergantung data)

- Flag `POLI_BEDAH_WORKFLOW_ENABLED`: dilaporkan sudah `true` di produksi (per pemberitahuan pengguna); tanpa itu seluruh modul tertutup.
- Seed penunjang (`seed_poli_bedah_penunjang`), master tindakan, aturan EP (`seed_poli_bedah_ep`), ICD-9 (`seed_icd9_poli_bedah`) dilaporkan terpasang 2026-12-08. `seed_draf_regulasi_bedah` belum terkonfirmasi dijalankan di produksi (ledger: "seed belum dijalankan di produksi").
- Pintasan diagnosis Bedah hanya muncul bila awalan ICD-10 ada di master; pintasan tak cocok dilewati (perintah `laporkan_pintasan_diagnosis_bedah`). ICD-9 hanya tampil bila ada di master (`laporkan_icd9_tindakan_bedah`).
- Tarif tindakan: tanpa tarif master, tagihan tidak dibuat ("tarif belum ditetapkan"). Stok BMHP: depo tanpa baris saldo dianggap belum diatur (tidak memotong).
- CDSS interaksi obat: butuh kebijakan aturan interaksi aktif.
- Ambang nilai kritis dan SLA berasal dari dokumen, perlu pengesahan klinis (G6).
- Fitur AI poli (`ai_enable_poli`) dan dikte suara (`POLI_DIKTE_ENABLED`) mati bawaan.
- Tidak ada pekerja latar di Vercel: SLA 24 jam, eskalasi, pengingat dihitung saat dibaca; tanpa push ke perangkat.

## Celah terpenting (urutan prioritas)

1. **Indikator mutu unit Bedah tidak diumpan ke Matriks PDCA** (`pasien/services/igd_finalization.py` `_record_unit_indicators` mengembalikan `{}` untuk Bedah; indikator `IMU-POLJAN-*` hanya Jantung). Docx G (PMKP, SKP) dan Bab V Pedoman menjanjikan data otomatis ke PDCA. Perlu definisi indikator Bedah (waktu tunggu, nilai kritis, kepatuhan consent, time-out) lalu seed + umpan.
2. **Billing BPJS: pemetaan INA-CBGs dan shadow billing tidak ada** (docx Langkah 7 dan 9). Penagihan Umum/Asuransi sudah jalan. Butuh tabel pemetaan ICD-10 + ICD-9 ke paket dan data tarif dari pihak RS (G12: tidak boleh dikarang).
3. **SDKI-SLKI-SIKI, diagnosis gizi IDNT, dan DRP belum terstruktur untuk Bedah** (Langkah 8 Lapis 1 butir 2, Langkah 9 rencana asuhan keperawatan). Master SDKI/SLKI/SIKI sudah ada di `klinis`; yang kurang panel Bedah, tautan ke CPPT/serah terima, master IDNT.
4. **Tooltip nilai normal (usia/jenis kelamin) dan tren hasil** pada penunjang, serta input bebas (order khusus/rujuk luar, hasil eksternal). Tidak ada sama sekali.
5. **Dokumen bukti belum lengkap**: Laporan Tindakan Bedah Minor (bukti PAB), ekspor PDF laporan insiden unit (PMKP/SKP), e-Consent dan bukti edukasi belum masuk daftar dokumen terindeks; tautan EP dari Pusat Berkas masih manual.
6. **Pusat Berkas: menu Regulasi Eksternal/Internal/SOP terpisah + link PP 47/2021 dan KMK 1128/2022**, serta draf SPO poli bedah (Alur Pasien, Tindakan Minor, PPI/Logistik/Darurat) dan tabel kelengkapan dokumen unit.
7. **Eskalasi nilai kritis** hanya badge DPJP; permintaan "peringatan ke Dokter Jaga / Kepala Unit" belum terpenuhi (bisa lewat daftar tugas dalam aplikasi atau Vercel Cron).
8. **Ketahanan perangkat**: local draft queue terenkripsi dan auto-lock idle belum ada; ICR dan dikte bergantung dukungan peramban / flag mati.
9. **Alur lanjutan Langkah 9**: booking slot antrean otomatis + pengingat WhatsApp, order penunjang pra-kontrol, auto-pull hambatan edukasi KE 2, layar penerima untuk tiket Sp.An dan UTD (status tiket tidak bergerak), layar daftar IBS lintas pasien.
10. **AI dan consent penunjang berisiko**: brosur edukasi AI, hover preview PPK/SOP, e-Consent CT kontras/FNAB/biopsi untuk penunjang (fitur AI mati bawaan, consent penunjang tidak ditemukan).

## Catatan keterbatasan

- Tidak menjalankan tes atau aplikasi; tidak membuka database produksi.
- Isi PDF Asesmen Pra-Bedah (apakah Mallampati, ASA, Caprini, NPO ada) belum diperiksa; grep di `bedah_dokumen.py` tidak menemukan kata kunci itu, kemungkinan field mengikuti data langkah yang ada, bukan lembar penuh seperti docx.
- Docx lama (2026-12-06) tidak tersedia untuk diff harfiah; penentuan "baru" memakai plan sebagai pembanding.
