# Data DUMMY untuk demo C2 (bukan data RS)

Dua berkas ini berisi angka karangan untuk **demo dan uji**, bukan tarif atau nilai rujukan resmi. Semua label dan `sumber` ditulis "DUMMY" supaya tidak dikira data resmi. Jangan dipakai untuk klaim, tagihan, atau keputusan klinis.

## Isi

- `dummy_nilai_rujukan.xlsx` — 17 baris nilai rujukan untuk 8 item laboratorium Bedah (`bedah-darah-lengkap`, `bedah-gds`, `bedah-elektrolit`, `bedah-kreatinin`, `bedah-ureum`, `bedah-pt-aptt-inr`, `bedah-sgot-sgpt`, `bedah-amilase-lipase`); parameter Hb (L/P), Leukosit, Trombosit, GDS, Kalium, Natrium, Kreatinin (L/P), Ureum, INR, PT, APTT, SGOT, SGPT, Amilase, Lipase. `sumber` tiap baris: "DUMMY UJI — bukan nilai rujukan lab resmi; ganti dengan buku rujukan lab RS".
- `dummy_paket_cbg.xlsx` — 8 paket `UJI-CBG-BDH-01..08` (versi tarif `DUMMY-1`, tarif 1,25 juta sampai 7,5 juta) dan 11 aturan pemetaan ICD-10/ICD-9 (K35, K40, L72+D17/83.39, L03/86.04, K61/49.01, L97/86.22, E11.6/96.59, K64, N47/64.0, K80).

## Impor

```bash
python manage.py impor_nilai_rujukan docs/templates/c2/dummy/dummy_nilai_rujukan.xlsx --dry-run
python manage.py impor_nilai_rujukan docs/templates/c2/dummy/dummy_nilai_rujukan.xlsx
python manage.py impor_paket_cbg docs/templates/c2/dummy/dummy_paket_cbg.xlsx --dry-run
python manage.py impor_paket_cbg docs/templates/c2/dummy/dummy_paket_cbg.xlsx
```

Hasil uji 2026-12-19 di DB lokal: `17 baris diimpor (belum disahkan), 0 dilewati`; `Lembar Paket: dibuat 8, cacat 0`; `Lembar Aturan: dibuat 11, cacat 0`; `cari_paket('K35', [], hari)` → `UJI-CBG-BDH-01 4800000.00`.

## Catatan status

- Nilai rujukan hasil impor **belum disahkan** (`disahkan_at`/`disahkan_oleh` kosong) sehingga belum memberi bendera H/L. Pengesahan ada di admin Nilai Rujukan. Untuk demo, baris bisa disahkan oleh akun admin; untuk produksi nyata, ganti angka dulu lalu sahkan oleh kepala lab.
- Paket CBG tidak punya status pengesahan; panel estimasi di Langkah 10 tetap berlabel "Estimasi, bukan hasil grouper E-Klaim".
- Menghapus data dummy: `PaketInaCbg.objects.filter(kode__startswith='UJI-CBG-BDH-').delete()` (aturan ikut terhapus lewat cascade) dan `NilaiRujukan.objects.filter(sumber__startswith='DUMMY UJI').delete()`.
