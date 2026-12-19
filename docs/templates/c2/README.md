# Template data milik RS untuk Poli Bedah (plan C2)

Dua berkas Excel kosong (baris judul saja) untuk diisi pihak RS. Tidak ada nilai contoh di dalamnya: angka tarif, nilai rujukan, dan daftar obat tidak boleh dikarang (ruling G12 dan S5).

## 1. `template_nilai_rujukan.xlsx`

Lembar aktif `NilaiRujukan`, kolom:

| Kolom | Isi |
|---|---|
| `kode_item` | kode item penunjang di master, mis. `bedah-darah-lengkap` (lihat admin Item Penunjang) |
| `parameter` | nama parameter hasil, mis. `Kalium` |
| `satuan` | mis. `mmol/L` |
| `jk` | `L`, `P`, atau kosong untuk keduanya |
| `usia_min_hari` / `usia_maks_hari` | batas usia dalam hari, kosongkan bila tidak dibatasi |
| `batas_bawah` / `batas_atas` | angka batas bawah dan atas |
| `sumber` | dokumen resmi lab yang menjadi acuan (wajib diisi) |

Impor (baris masuk berstatus belum disahkan; pengesahan oleh kepala lab lewat admin):

```bash
python manage.py impor_nilai_rujukan docs/templates/c2/berkas_terisi.xlsx --dry-run
python manage.py impor_nilai_rujukan docs/templates/c2/berkas_terisi.xlsx
```

## 2. `template_paket_cbg.xlsx`

Dua lembar wajib:

- `Paket`: `kode`, `deskripsi`, `tarif`, `kelas`, `regional`, `versi_tarif`, `berlaku_dari`, `berlaku_sampai`.
- `Aturan`: `icd10_awalan`, `icd9_awalan`, `paket_kode`, `kelas`, `regional`, `versi_tarif`, `prioritas`. Kolom `icd10_awalan` dan `icd9_awalan` wajib berformat **Teks** (sel angka menurunkan `47.10` menjadi `47.1` dan ditolak).

Impor:

```bash
python manage.py impor_paket_cbg docs/templates/c2/berkas_terisi.xlsx --dry-run
python manage.py impor_paket_cbg docs/templates/c2/berkas_terisi.xlsx
```

## 3. Data lain yang diisi lewat admin (bukan Excel)

- `ItemPenunjang.butuh_consent = True` untuk CT-Scan kontras, FNAB, biopsi.
- `ProdukFarmasi.flags` daftar LASA / High Alert formularium.
- Kuota `JadwalDokterPoli` per dokter untuk booking kontrol.
- `ItemPenunjang` harga tindakan: tanpa tarif master, tindakan ditandai "tarif belum ditetapkan" dan tidak menagih.

## Verifikasi template kosong

Kedua template lolos importer tanpa menulis baris:

```
Lembar Paket: dibuat 0, diperbarui 0, cacat 0
Lembar Aturan: dibuat 0, diperbarui 0, cacat 0
Dry run: tidak ada data ditulis.
DRY-RUN: 0 baris diimpor (belum disahkan), 0 dilewati.
```
