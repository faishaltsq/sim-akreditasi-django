# Nilai ulang Modul PMKP Program Kerja v5 (2026-12-24)

Dokumen yang dinilai: `Modul_Lengkap pmkp _Perencanaan_Proker_Insiden_ARima_RS_Monsiska-v5.docx`.
Pembanding: kode cabang `feat/pmkp-fase3` (`34e0fea`), `origin/master` (`5bb41cd`), dan data produksi yang dibaca dengan SELECT pada 2026-12-24.
Analisis awal: `2026-12-12-gap-pmkp-proker-v5.md`. Plan lanjutan: `../superpowers/plans/2026-12-24-pmkp-proker-v5-lanjutan.md`.

## Kesimpulan

1. **Dokumennya sama dengan yang dianalisis 2026-12-12.** Perbandingan kata per kata hanya menemukan satu tautan Gemini yang waktu itu sengaja tidak disalin. Spec dan plan 11 fase tetap berlaku.
2. **Fase 0-2 sudah di produksi, Fase 3 selesai tetapi masih draf (PR #42).** Dari 10 tahap di layar, tahap 1, 4, 5, dan 6 sudah ada isinya. Tahap 2, 3, 7, 8, 9, dan 10 masih menampilkan "Segera tersedia".
3. **Modul yang sudah di produksi belum bisa dipakai siapa pun.** Tidak satu pun dari 162 unit aktif punya jenjang perencanaan, padahal program hanya bisa dibuat untuk unit berjenjang. Plan lama baru memetakannya di Fase 10.
4. **Setelah dipetakan pun persetujuan belum bisa berjalan.** Tidak ada akun kepala unit di Direktur Utama, bidang pelayanan, Instalasi Rawat Inap, dan Instalasi Rawat Jalan.
5. **Ada 12 permintaan dokumen yang belum tertampung atau keliru di plan lama.** Semuanya dimasukkan ke plan lanjutan.

## Status per bagian dokumen

| Bagian dokumen | Status | Yang sudah ada | Yang kurang | Plan |
|---|---|---|---|---|
| Penyempurnaan menu: program kerja kanan atas | Sudah | Dropdown "Program Kerja" di topbar | - | - |
| Penyempurnaan menu: dokumen kanan atas, unduh PDF | Sudah | Dropdown "Dokumen" di topbar | - | - |
| Panel kiri: dropdown SK, panduan, prosedur; unggah banyak; lihat dan unduh | Sebagian | Daftar dokumen, filter Regulasi dan SPO, pencarian | Filter Panduan, tombol lihat dan unduh, unggah banyak dari layar unit | 3C.2 |
| Menu dan grafik TT, BOR, AvLOS, TOI, BTO, volume | Sebagian | Angka dihitung otomatis di Tahap 1 | Menu dan grafik | 3C.6 |
| Capaian indikator mutu | Sudah | Dasbor indikator | Tautan dari menu Program Kerja | 3C.6 |
| Bab 1 peran PMKP unit (PJ, pengumpul, validator) | Sebagian | Model dan aturan hak akses | Layar penugasan; sekarang hanya lewat admin Django | 3B.3 |
| Bab 2 Tahap 1: lima kelompok data | Sebagian | Kapasitas, 10 diagnosis, SDM, insiden, risiko, 9 isian manual | Pasien risiko tinggi, alur masuk/keluar, kepatuhan CP/SAK/SPO, pelatihan, absensi/turnover, obat high-alert, kegagalan edukasi, indeks kepuasan | 3C.5 |
| Tahap 1: unggah multi-dokumen PDF/video | Sebagian | Satu berkas per unggahan, tanpa video | Banyak berkas, video, berkas di atas 4,5 MB | 3C.1, 3C.2 |
| Tahap 1-2: N masalah per dokumen terbaca otomatis | Belum | - | Ekstraksi PDF dengan AI | Fase 9 |
| Tahap 2: validasi, grading, berita acara, RCA 45 hari | Belum | - | Seluruh tahap | Fase 4 (dikoreksi) |
| Tahap 3: histogram, Pareto, tren, benchmarking, efisiensi | Belum | - | Seluruh tahap | Fase 7 |
| Tahap 4: pendahuluan, latar belakang, tujuan | Sebagian | Isian manual dan warisan tujuan induk | Bantuan AI, tarikan data ke draf | Fase 8, 9 |
| Tahap 5: 10 masalah, USG, risiko, RCA, FMEA, risk register | Sebagian | Kandidat masalah otomatis, USG, peringkat, risk register, tautan RCA/FMEA | Tautan EP per masalah; tabel masalah, indikator, target | 3C.3, 3C.4 |
| Tahap 6: indikator, 20 elemen, target, persetujuan atasan | Sebagian (PR #42) | Profil 20 elemen, target tahunan dan TW, persetujuan atasan | Kolom nomor dan jenis, isian capaian tahunan manual, SK dan Kamus Indikator | 3C.4, Fase 8 |
| Tahap 7: BSC, kegiatan, jadwal 12 bulan, RAB, TOR, Gantt | Belum | - | Seluruh tahap, termasuk usulan mitigasi dan jadwal otomatis tanpa AI | Fase 5 (ditambah) |
| Tahap 8-9: pelaksanaan, UANG, lampu, RTL, roll-up | Belum | Rumus lampu sudah ada (`lampu.py`) | Seluruh tahap | Fase 6 |
| Tahap 10: penilaian kinerja | Belum | - | Seluruh tahap | Fase 7 |
| Bab 3: hierarki L1-L4 dan persetujuan tanpa komite | Sebagian | Model, dropdown bertingkat, alur persetujuan | Pemetaan unit nyata, pejabat penyetuju | 3B |
| Bab 4: matriks BSC dan rubrik USG | Sebagian | Rubrik USG | Matriks BSC | Fase 5 |
| Bab 5: dokumen 11 Bab dan lembar RK-UNIT | Belum | Penomoran dokumen | Generator PDF, docx, dan xlsx | Fase 8 |
| Bab 6: layar 3 zona, palet, penguncian Ajukan | Sebagian | Tata letak, palet, kunci USG | Kunci validasi dan Merah 2 bulan | Fase 4, 6 |
| Bab 8: daftar dokumen wajib bangsal | Belum | Pusat Berkas; pola kelengkapan khusus Poli Bedah | Daftar periksa per bangsal | Fase 8 (ditambah) |
| Master Kamus Indikator (5 contoh) | Sudah (PR #42) | Perintah seed | Dijalankan di produksi | Fase 10 |
| Survei kepuasan 16 butir | Belum | - | Seluruh fitur | Fase 9 |

## Keadaan produksi

| Hal | Nilai |
|---|---|
| Unit aktif / yang punya jenjang | 162 / 0 |
| Program kerja, masalah, data unit, bukti, penugasan PMKP | 0 |
| Indikator / catatan bulanan | 379 / 4.428 (semua tahun 2026) |
| Insiden / tanpa unit | 6 / 3 |
| Risiko | 398 |
| Bed; ruangan dengan unit | 46; Bangsal Dewasa 3, IGD 2, Bangsal VIP 1, ICU 1, IBS 1 |
| Renstra | 2026-2030 terisi |
| Dokumen Pusat Berkas | 9 (2 regulasi, 3 pedoman, 4 SPO) |
| AI umum / AI Program Kerja | menyala / mati |

Akibatnya BOR, AvLOS, TOI, dan BTO hanya bisa muncul untuk Bangsal Dewasa, Bangsal VIP, dan ICU, juga unit di atasnya. Bangsal lain tampil "Tidak tersedia" sampai ruangannya dihubungkan ke unit.

### Simulasi pemetaan jenjang

Aturan di `proker_services/struktur.py` dijalankan terhadap pohon unit produksi, di luar database dan tanpa menulis apa pun.

| | Aturan sekarang | Dengan koreksi poli (3B.1) |
|---|---|---|
| L1 / L2 / L3 / L4 | 1 / 11 / 27 / 46 | 1 / 11 / 27 / 56 |
| Tidak dipetakan | 77 | 67 |

Sepuluh poli tidak mendapat jenjang karena induk organisasinya poli lain, bukan instalasi: Jantung, Endokrin, Paru, THT, Mata, Kulit, Saraf, Jiwa, Ortopedi, dan Bedah Saraf. Poli Jantung dan THT sudah punya kepala unit, jadi keduanya akan langsung terhalang. Sisa 67 unit adalah ruang di dalam bangsal, area bed, KSM, komite, dan seksi. Data ruang dan bed tetap terhitung di bangsal induknya.

### Kesiapan pejabat penyetuju

| Peran dalam alur | Unit | Akun kepala aktif |
|---|---|---|
| Menetapkan (L1) | DIRUT | 0 |
| Meneruskan (L2) | BID-YANMED, BID-KEP, BID-PENJMED, KMKP | 0 |
| Menyetujui bangsal (L3) | IRIN | 0 |
| Menyetujui poli (L3) | IRJ | 0 |
| Menyusun (L4) | Bangsal Anak, Bedah, Dewasa; Poli Bedah; Depo Rajal; Pendaftaran | ada |

Hanya Pendaftaran yang atasannya (Rekam Medis) sudah punya kepala unit. Tidak ada satu unit pun yang rantainya lengkap sampai penetapan Direktur Utama. Super admin sengaja tidak bisa menyetujui.

## Koreksi terhadap plan lama

1. Pemetaan jenjang, pejabat penyetuju, dan penugasan PMKP dijadwalkan di Fase 10. Ketiganya dimajukan, karena Fase 4 membutuhkan validator dan Fase 5-9 membutuhkan program nyata untuk diuji.
2. Panel kiri belum bisa melihat, mengunduh, atau mengunggah dokumen, dan kepala unit tidak berhak mengunggah ke Pusat Berkas.
3. **Batas unggah 25 MB tidak tercapai di produksi.** Vercel secara bawaan menolak permintaan di atas 4,5 MB (galat 413, menurut [dokumentasi Vercel](https://vercel.com/docs/functions/limitations)); belum diuji langsung di aplikasi ini. Unggah banyak berkas dan video tidak akan berjalan tanpa jalur unggah langsung ke penyimpanan.
4. Dokumen meminta tiga cara validasi yang berbeda, sedangkan plan lama memakai aturan sampel yang sama untuk semuanya:

   | Pemicu | Cara menurut dokumen | Syarat lulus |
   |---|---|---|
   | Indikator baru | Sampel acak, minimal 10% atau 30 berkas | kesesuaian >= 90% |
   | Perubahan definisi | Audit silang satu bulan penuh | kesesuaian >= 90% |
   | Lonjakan > 15% | Setiap kasus numerator diverifikasi | 100% kasus terjelaskan, lalu disahkan Kepala Instalasi |

5. EP terkait sudah ada di model masalah tetapi tidak ada di formulir, dan panel "Elemen penilaian terkait" selalu kosong.
6. Daftar dokumen wajib bangsal (Bab 8) belum direncanakan.
7. SK dan Kamus Indikator, paket bukti telusur, serta penerusan ke tahun perencanaan berikutnya belum direncanakan.
8. Usulan mitigasi, kegiatan, dan jadwal 12 bulan hanya direncanakan lewat AI. Bila AI mati, tidak ada draf otomatis sama sekali.
9. Tabel Tahap 5 dan 6 belum mengikuti susunan kolom yang diminta.
10. Isian manual belum mencakup seluruh lima kelompok data.
11. Menu kapasitas ada di bagian paling awal dokumen, tetapi baru dibangun di Fase 7 tanpa butir menu.
12. Capaian tahunan manual punya tabel tetapi tidak punya layar isian.

Rincian usang di plan lama: nomor migrasi berikutnya `akreditasi` 0081, berkas `insiden.py` dan `lampu.py` sudah ada sehingga Fase 4 dan 6 menambah isinya, bukan membuat ulang.

## Kesiapan merge Fase 3

- Pemeriksaan PR, uji peramban (49252215181), dan regresi SQLite (49251227253) lulus.
- Regresi Postgres (49251232505) berstatus gagal, tetapi 85 tes yang gagal sama persis dengan baseline master (49084884858).
- Tidak ada konflik dengan master maupun dengan PR #53 dan #54.
- Master sudah maju 23 commit sejak cabang dibuat, jadi CI perlu diulang setelah master digabung.

## Butir spec yang masih memakai nilai bawaan

Tidak menghalangi pekerjaan, tetapi perlu dilihat tim mutu: pita ideal Depkes, rubrik USG, bobot kinerja 40/30/15/15, tenggat investigasi 7/14/45/45 hari, `BID-YANMED` dan `BID-KEP` sebagai dua bidang terpisah, dimensi mutu lima indikator contoh, dan persetujuan "Komite Mutu" yang masih ada di Laporan Mutu lama.
