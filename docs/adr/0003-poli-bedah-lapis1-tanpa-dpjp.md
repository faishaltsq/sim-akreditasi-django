# ADR 0003 — Perawat Poli Bedah mengisi Lapis 1 sebelum DPJP ditetapkan (S13)

- **Status:** Diterima
- **Tanggal:** 2026-12-19
- **Konteks:** Modul RME Poli Spesialis Bedah v2.3, temuan S13 pada
  `docs/superpowers/specs/2026-12-12-poli-bedah-v23-sisa-design.md` bagian 6

## Masalah

ADR-11 butir 4 menolak seluruh penulisan langkah klinis rawat jalan selama episode
belum punya satu penugasan DPJP aktif (`poli_rbac.episode_dpjp`). Untuk Poli Bedah,
perawat poli mengisi Lapis 1 (identitas/penjamin, skrining red flags, anamnesis,
tanda vital, skrining keselamatan, pemeriksaan fisik) sebelum dokter spesialis bedah
tiba dan ditetapkan DPJP-nya di antrean. Dengan aturan lama, perawat tidak dapat
mencatat apa pun dan pelayanan tertahan sampai DPJP ditetapkan.

## Keputusan

**Pengecualian sempit, hanya untuk Poli Bedah, hanya Lapis 1 (Langkah 1–6), hanya
perawat.**

- `poli_rbac.LAPIS1_TANPA_DPJP = {1, 2, 3, 4, 5, 6}`.
- `poli_rbac.boleh_tanpa_dpjp(visit, step, user/role)` benar bila: kunjungan `RAJAL`,
  unit `POLI-BEDAH` (`service_line == 'RAJAL_BEDAH'`), `step` di Lapis 1, dan peran
  matriks `PERAWAT`.
- `_authorize_rajal_visit` (dipanggil `authorize_visit` → `get_visit`, kini membawa
  `step`) memakai `dpjp_tunggal(visit)` untuk pengecualian ini; `episode_dpjp` tetap
  dipakai untuk jalur lain.
- `alasan_hanya_baca` mengembalikan `READONLY_TANPA_DPJP` hanya bila pengecualian
  tidak berlaku, sehingga banner dan tombol simpan mengikuti aturan yang sama.

## Yang tetap ditolak tanpa DPJP aktif

- Langkah 7 sampai 10 (penunjang, diagnosis, rencana/CPPT, evaluasi akhir) untuk
  semua peran, termasuk perawat.
- Dokter yang belum ditugaskan (`DOKTER_NON_DPJP`) di langkah mana pun.
- Peran lain (farmasi, gizi, fisioterapi, kasir) di langkah mana pun.
- Penugasan DPJP ganda (ambigu) — `dpjp_tunggal` melempar penolakan yang sama.
- Semua aksi CPPT profesional (`cppt_create` dan seterusnya) lewat `igd_actions`,
  yang memanggil `episode_dpjp(visit)` langsung.
- Poli Jantung (`RAJAL_JANTUNG`) dan IGD: tidak ada perubahan perilaku.

## Konsekuensi

- Perawat dapat menyelesaikan Lapis 1 tanpa DPJP; DPJP tetap wajib sebelum SOAP,
  diagnosis, rencana, finalisasi, dan verifikasi.
- Verifikasi langkah (VERIFY_ROLES) tetap hanya DPJP, jadi Lapis 1 yang diisi perawat
  belum terverifikasi sampai DPJP menandatangani.
- Tes pengunci: `pasien/tests_bedah_soap_rujukan.py`
  (`test_perawat_boleh_isi_lapis1_bedah_tanpa_dpjp_aktif`,
  `test_lapis1_tanpa_dpjp_hanya_bedah_dan_hanya_perawat`,
  `test_perawat_ditolak_di_langkah_7_tanpa_dpjp_aktif`,
  `test_perawat_ditolak_tanpa_dpjp_bila_penugasan_ambigu`, dan tes SOAP yang tetap
  mengharapkan 403).
