# Mode RME Poli Spesialis Jantung untuk Semua Antrean Implementation Plan

> **For agentic workers:** execute task by task. Steps use checkbox (`- [ ]`) syntax.

**Goal:** Setiap kunjungan rawat jalan jantung yang belum punya unit kerja mendapat mode RME (10 langkah) di antrean.

**Architecture:** Antrean menentukan mode RME hanya dari `unit_kerja.code == 'POLI-JANTUNG'` (`pasien/views.py`, `poli_visit_ids`). Kiosk APM dan pendaftaran tanpa unit petugas menyimpan `poliklinik` jantung tanpa `unit_kerja`, sehingga barisnya terhitung di pill jantung tetapi memakai aksi lama. Perbaikannya: `KunjunganPasien.save()` menstempel unit itu, dan satu data migration mengisi baris lama yang masih aktif.

**Tech Stack:** Django 6.1, SQLite, `manage.py test`.

**Spec:** `docs/superpowers/plans/2026-11-28-poli-jantung-v22-menu-dan-uiux.md` (modul v2.2 yang sudah dibangun).

## Global Constraints

- Hanya kunjungan `jenis_kunjungan == 'RAJAL'` tanpa `unit_kerja` yang disentuh. Unit yang sudah terisi tidak pernah ditimpa.
- Hanya Poli Jantung. Poli lain tidak distempel.
- Kecocokan nama harus persis setelah `normalize_label` (tidak memakai pencocokan awalan).
- Matriks kewenangan, template, dan `pasien/views.py` tidak diubah.
- Teks yang terlihat pengguna tidak memakai em dash.
- Perintah tes: `PYTHONUTF8=1 PYTHONPATH= <python venv proyek> manage.py test <label>`
- Jangan `git commit`, `git push`, atau membaca berkas `.env*`.

## Review Focus

- Petugas pendaftar yang punya unit sendiri: kunjungan tetap milik unit itu sampai diarahkan ke poli.
- Teks poliklinik ambigu seperti `Poli` tidak boleh menjadi kunjungan jantung.
- Unit `POLI-JANTUNG` belum ada atau nonaktif: simpan tetap berhasil, unit kosong.
- Kunjungan yang sudah selesai tidak diubah migration.
- Hak baca tidak berubah: pemilik hasil stempel sama dengan pemilik yang sebelumnya dihitung dari nama poliklinik.

---

### Task 1: Stempel unit saat kunjungan disimpan

**Files:**
- Create: `pasien/tests_poli_rme_antrean.py`
- Modify: `akreditasi/layanan_unit.py` (tambah fungsi setelah `visit_unit_code`)
- Modify: `pasien/models.py` (`KunjunganPasien.save`, cabang `elif not self.unit_kerja_id:`)

**Interfaces:**
- Produces: `unit_poli_jantung_untuk(poliklinik) -> UnitKerja | None` di `akreditasi/layanan_unit.py`.

- [ ] **Step 1: Tulis tes yang gagal**

Isi `pasien/tests_poli_rme_antrean.py`:

```python
"""Mode RME Poli Jantung berlaku untuk setiap kunjungan jantung di antrean.

Antrean menentukan mode RME dari unit kerja. Kiosk APM dan pendaftaran tanpa
unit petugas hanya menyimpan nama poliklinik, jadi unitnya harus distempel.
"""
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone

from pasien.models import KunjunganPasien

from .tests_poli_workflow import TEST_STORAGES, PoliFixture


@override_settings(POLI_JANTUNG_WORKFLOW_ENABLED=True, STORAGES=TEST_STORAGES)
class StempelUnitJantungTest(PoliFixture):
    def _visit(self, no, poliklinik, **extra):
        extra.setdefault('jenis_kunjungan', 'RAJAL')
        return KunjunganPasien.objects.create(
            pasien=self.patient, no_kunjungan=no, tanggal_masuk=timezone.now(),
            poliklinik=poliklinik, **extra)

    def test_kunjungan_jantung_tanpa_unit_distempel(self):
        nilai_jantung = (
            'POLI_JANTUNG', 'Poli Jantung & Pembuluh Darah', 'POLI-JANTUNG')
        for nomor, nilai in enumerate(nilai_jantung):
            with self.subTest(poliklinik=nilai):
                visit = self._visit(f'QA-RME-{nomor}', nilai)
                visit.refresh_from_db()
                self.assertEqual(visit.unit_kerja, self.unit)

    def test_poli_lain_dan_nama_ambigu_tidak_distempel(self):
        nilai_lain = (
            'POLI_PARU', 'Poli Penyakit Dalam (Interna)', 'POLI_UMUM', 'Poli', '')
        for nomor, nilai in enumerate(nilai_lain):
            with self.subTest(poliklinik=nilai):
                visit = self._visit(f'QA-RME-L{nomor}', nilai)
                visit.refresh_from_db()
                self.assertIsNone(visit.unit_kerja)

    def test_unit_yang_sudah_ada_tidak_ditimpa(self):
        visit = self._visit('QA-RME-U', 'POLI_JANTUNG', unit_kerja=self.other_unit)
        visit.refresh_from_db()
        self.assertEqual(visit.unit_kerja, self.other_unit)

    def test_unit_jantung_nonaktif_tidak_dipakai(self):
        self.unit.is_active = False
        self.unit.save(update_fields=['is_active'])
        visit = self._visit('QA-RME-N', 'POLI_JANTUNG')
        visit.refresh_from_db()
        self.assertIsNone(visit.unit_kerja)

    def test_antrean_memberi_mode_rme(self):
        visit = self._visit('QA-RME-A', 'Poli Jantung & Pembuluh Darah')
        self.client.force_login(self.nurse)
        response = self.client.get(reverse('pasien:rajal_dashboard'))
        self.assertEqual(response.status_code, 200)
        rows = {row.pk: row for row in response.context['pasien_rajal_list']}
        self.assertTrue(rows[visit.pk].poli_deep_link)
        self.assertContains(
            response,
            reverse('pasien:poli_workflow', args=[visit.pk]) + '?step=1')
```

- [ ] **Step 2: Jalankan, pastikan gagal**

Label: `pasien.tests_poli_rme_antrean`
Diharapkan: FAIL pada `test_kunjungan_jantung_tanpa_unit_distempel` dan `test_antrean_memberi_mode_rme` (unit `None`, atau baris tidak ada di antrean).

- [ ] **Step 3: Implementasi**

Di `akreditasi/layanan_unit.py`, setelah fungsi `visit_unit_code`:

```python
def unit_poli_jantung_untuk(poliklinik):
    """UnitKerja POLI-JANTUNG aktif bila ``poliklinik`` persis menunjuk poli jantung.

    Sengaja tanpa pencocokan awalan seperti ``resolve_code``: hasilnya disimpan
    permanen, jadi teks ambigu ('Poli') tidak boleh ditebak.
    """
    from .models import UnitKerja

    kunci = normalize_label(poliklinik)
    # Pemeriksaan kata dulu supaya poli lain tidak memicu query alias_index().
    if 'jantung' not in kunci or alias_index().get(kunci) != 'POLI-JANTUNG':
        return None
    return UnitKerja.objects.filter(code='POLI-JANTUNG', is_active=True).first()
```

Di `pasien/models.py`, `KunjunganPasien.save`, sisipkan cabang di antara cabang bed dan cabang `elif self.jenis_kunjungan:`:

```python
            elif self.jenis_kunjungan == 'RAJAL':
                # Mode RME poli jantung ditentukan dari unit kerja; tanpa stempel
                # ini kunjungan kiosk hanya mendapat aksi antrean lama.
                from akreditasi.layanan_unit import unit_poli_jantung_untuk
                self.unit_kerja = unit_poli_jantung_untuk(self.poliklinik)
```

- [ ] **Step 4: Jalankan, pastikan lulus**

Label: `pasien.tests_poli_rme_antrean`
Diharapkan: `OK`, 5 tes.

### Task 2: Isi baris lama yang masih di antrean

**Files:**
- Create: `pasien/migrations/0049_stempel_unit_poli_jantung.py`
- Modify: `pasien/tests_poli_rme_antrean.py`

**Interfaces:**
- Produces: `stempel_unit_poli_jantung(apps, schema_editor) -> None` di modul migration.

- [ ] **Step 1: Tulis tes yang gagal**

Tambahkan import di atas berkas tes:

```python
import importlib

from django.apps import apps as django_apps
```

Tambahkan metode pada `StempelUnitJantungTest`:

```python
    def test_migration_mengisi_baris_aktif_saja(self):
        aktif = self._visit('QA-RME-M1', 'Poli Jantung & Pembuluh Darah')
        selesai = self._visit('QA-RME-M2', 'POLI_JANTUNG', status='PULANG')
        lain = self._visit('QA-RME-M3', 'POLI_PARU')
        milik_lain = self._visit(
            'QA-RME-M4', 'POLI_JANTUNG', unit_kerja=self.other_unit)
        # Tiru baris yang dibuat sebelum stempel ada.
        KunjunganPasien.objects.filter(
            pk__in=[aktif.pk, selesai.pk, lain.pk]).update(unit_kerja=None)

        modul = importlib.import_module(
            'pasien.migrations.0049_stempel_unit_poli_jantung')
        modul.stempel_unit_poli_jantung(django_apps, None)

        hasil = dict(KunjunganPasien.objects.filter(
            pk__in=[aktif.pk, selesai.pk, lain.pk, milik_lain.pk],
        ).values_list('pk', 'unit_kerja_id'))
        self.assertEqual(hasil[aktif.pk], self.unit.pk)
        self.assertIsNone(hasil[selesai.pk])
        self.assertIsNone(hasil[lain.pk])
        self.assertEqual(hasil[milik_lain.pk], self.other_unit.pk)
```

- [ ] **Step 2: Jalankan, pastikan gagal**

Diharapkan: ERROR `ModuleNotFoundError` untuk modul `0049_stempel_unit_poli_jantung`.

- [ ] **Step 3: Buat migration**

```python
"""Isi unit kerja kunjungan rawat jalan jantung yang masih aktif dan tanpa unit."""
from django.db import migrations

from akreditasi.layanan_unit import normalize_label


def stempel_unit_poli_jantung(apps, schema_editor):
    UnitKerja = apps.get_model('akreditasi', 'UnitKerja')
    KunjunganPasien = apps.get_model('pasien', 'KunjunganPasien')
    unit = UnitKerja.objects.filter(code='POLI-JANTUNG', is_active=True).first()
    if unit is None:
        return
    nama_jantung = {
        normalize_label(nilai) for nilai in
        ('POLI_JANTUNG', 'Poli Jantung & Pembuluh Darah', unit.code, unit.name)
    }
    kandidat = KunjunganPasien.objects.filter(
        jenis_kunjungan='RAJAL', status__in=['DAFTAR', 'ASESMEN'],
        unit_kerja__isnull=True, bed__isnull=True,
    ).values_list('pk', 'poliklinik')
    pks = [pk for pk, nama in kandidat if normalize_label(nama) in nama_jantung]
    KunjunganPasien.objects.filter(pk__in=pks).update(unit_kerja_id=unit.pk)


class Migration(migrations.Migration):

    dependencies = [
        ('pasien', '0048_label_triage_tanpa_em_dash'),
        ('akreditasi', '0062_insidenkeselamatan_kunjungan'),
    ]

    operations = [
        migrations.RunPython(stempel_unit_poli_jantung, migrations.RunPython.noop),
    ]
```

- [ ] **Step 4: Jalankan, pastikan lulus**

Label: `pasien.tests_poli_rme_antrean`
Diharapkan: `OK`, 6 tes.

- [ ] **Step 5: Periksa tidak ada migration tertinggal dan jalur sekitar tetap lulus**

`manage.py makemigrations --check --dry-run` diharapkan `No changes detected`.
Label: `pasien.tests_poli_dashboard_f8 pasien.tests_poli_v22 pasien.tests_scope_pendaftaran pasien.tests_rajal_dashboard_hardening pasien.tests_poli_routing pasien.tests_poli_dpjp`
Diharapkan: `OK`.

## Keputusan saat eksekusi

- `pasien/tests_poli_routing.py::test_unknown_poli_key_keeps_previous_behaviour` memakai label jantung asli sebagai contoh nilai asing. Contohnya diganti dengan `Klinik Mitra Luar` (asersi tetap) dan ditambah `test_exact_cardiac_label_stamps_unit_for_rme_mode`. Bila salah, akibatnya: teks label jantung yang diketik bebas ikut masuk unit jantung.
- `pasien/tests_rajal_soap.py::test_template_mengirim_nama_field_yang_dibaca_view` memakai kunjungan jantung tanpa unit, yang kini masuk mode RME sehingga form SOAP lama tidak tampil. Asersinya tetap; tes dijalankan dengan `POLI_JANTUNG_WORKFLOW_ENABLED=False`, ditambah `test_antrean_jantung_mode_rme_tidak_menampilkan_form_soap_lama` (gagal pada `e19edab`, lulus sekarang). Bila salah, akibatnya: pengguna yang masih memakai form SOAP cepat di antrean jantung kehilangan form itu.

## Hasil verifikasi

Regresi dijalankan per bagian pada Windows, worktree tanpa `.env`.

| Bagian | Tes | Hasil |
|---|---|---|
| `pasien` (6 bagian) | 1359 | 2 gagal: tes SOAP di atas (sudah disesuaikan) dan satu tes subproses (kode keluar Windows `3221225794` saat memori kritis; lulus saat diulang) |
| `akreditasi` | 932 | OK |
| `accounts`, `config`, `klinis` | 136 | OK |
| `sdm` | 877 | 14 gagal pada unggah berkas (`PrivateStorageError` dan turunannya); 14 yang sama gagal pada salinan bersih `e19edab` |

Setelah penyesuaian: `tests_rajal_soap`, `tests_poli_rme_antrean`, `tests_poli_routing`, `tests_scope_pendaftaran` (29 tes) OK; `makemigrations --check` tanpa perubahan.

## Di luar cakupan (dilaporkan ke pengguna, tidak diubah)

- Konsul internal mengganti `poliklinik` tanpa memindahkan unit, sehingga pasien yang dikonsul ke jantung dari poli lain tidak masuk antrean jantung. Memindahkannya mengubah hak akses.
- Akun tanpa profesi klinis tidak mendapat tombol mode RME (matriks ADR-11).
