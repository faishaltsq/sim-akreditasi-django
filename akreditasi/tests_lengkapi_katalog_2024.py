"""Uji ``lengkapi_katalog_2024``: meniru keadaan produksi (Desember 2026).

Katalog aktif 794 EP berkode biasa; framework arsip memuat EP lama, termasuk EP
berkode ``... [2024]`` yang membawa penilaian. Perintah harus menambah 6 EP yang
absen sampai 800 tanpa menyentuh satu pun baris arsip.
"""
import json
from io import StringIO
from pathlib import Path

from django.conf import settings
from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase

from akreditasi.management.commands import lengkapi_katalog_2024 as cmd
from akreditasi.models import (
    Category, EvidenceFile, EvidenceReq, Framework, QualityRecord, StandardItem, UnitKerja,
)

FIXTURE = Path(settings.BASE_DIR) / 'fixtures' / 'standar_akreditasi_2024.json'
#: Enam EP yang "dilewatkan parser" pada katalog aktif tiruan produksi.
ABSEN = [
    'AKP 1 EP a', 'HPK 4.1 EP b', 'PP 1.1 EP a', 'PAB 7 EP b', 'SKP 1 EP 1', 'KE 4 EP a',
]


def _semua_ep():
    data = json.loads(FIXTURE.read_text(encoding='utf-8'))
    out = []
    for rec in data:
        for ep in rec['eps']:
            out.append((rec['bab_code'], rec['standard_code'], f"{rec['standard_code']} EP {ep['letter']}", ep))
    return out


def _bab_meta(kode):
    from akreditasi.instrumen_2024 import BAB_META
    return BAB_META[kode]


class ProduksiTiruan(TestCase):
    @classmethod
    def setUpTestData(cls):
        eps = _semua_ep()
        kode_ep = {e[2] for e in eps}
        for kode in ABSEN:
            assert kode in kode_ep, kode

        # Migrasi data menanam framework bawaan; produksi tiruan harus mulai dari kosong.
        Framework.objects.all().delete()
        cls.aktif = Framework.objects.create(
            name='STARKES Edisi 2024 / KMK HK.01.07/MENKES/1596/2024', version='2024',
            edition='2024', lifecycle='ACTIVE', is_active=True)
        cls.arsip = Framework.objects.create(
            name='STARKES Edisi 2022 (arsip)', version='2022', edition='2022',
            lifecycle='ARCHIVED', is_active=False)

        kat_aktif, kat_arsip = {}, {}
        for i, bab in enumerate(sorted({e[0] for e in eps}), start=1):
            meta = _bab_meta(bab)
            kat_aktif[bab] = Category.objects.create(
                framework=cls.aktif, code=bab, name=meta['name'], order=i, kelompok=meta['kelompok'])
            kat_arsip[bab] = Category.objects.create(
                framework=cls.arsip, code=bab, name=meta['name'], order=i, kelompok=meta['kelompok'])

        aktif_items = []
        for n, (bab, std, kode, ep) in enumerate(eps):
            if kode in ABSEN:
                continue
            aktif_items.append(StandardItem(
                category=kat_aktif[bab], sub_standard=std, code=kode, sub_title='',
                description=ep['description'], order=n))
        StandardItem.objects.bulk_create(aktif_items)

        # Arsip: tiap EP fixture kembali sebagai "<kode> [2024]" + satu EP lama tanpa padanan.
        suffix_items = [StandardItem(
            category=kat_arsip[bab], sub_standard=std, code=f'{kode} [2024]', sub_title='',
            description=ep['description'], order=n) for n, (bab, std, kode, ep) in enumerate(eps)]
        suffix_items.append(StandardItem(
            category=kat_arsip['AKP'], sub_standard='AKP 99', code='AKP 99 EP 1 [2024]',
            sub_title='', description='EP tanpa padanan 2024', order=999))
        StandardItem.objects.bulk_create(suffix_items)
        StandardItem.objects.bulk_create([StandardItem(
            category=kat_arsip['AKP'], sub_standard='AKP 1', code='AKP 1 EP 1', sub_title='',
            description='EP 2022', order=1000)])

        cls.unit = UnitKerja.objects.create(code='UJI-KAT', name='Unit Uji')
        cls.dinilai = {}
        # Penilaian pada EP "[2024]" yang padanannya absen, yang padanannya ada, dan tanpa padanan.
        for kode in ABSEN[:3] + ['AKP 2 EP a', 'AKP 99 EP 1']:
            item = StandardItem.objects.get(category__framework=cls.arsip, code=f'{kode} [2024]')
            QualityRecord.objects.create(
                standard_item=item, unit=cls.unit, score=10, eval_notes=f'nilai {kode}')
            req = EvidenceReq.objects.create(standard_item=item, category_type='D', title='Bukti')
            EvidenceFile.objects.create(requirement=req, file_name=f'{kode}.pdf', status='VALID')
            cls.dinilai[kode] = item.pk

    def jalankan(self, **opsi):
        out = StringIO()
        call_command('lengkapi_katalog_2024', stdout=out, **opsi)
        return out.getvalue()

    def hitung(self):
        return {
            'item': StandardItem.objects.count(),
            'arsip': StandardItem.objects.filter(category__framework=self.arsip).count(),
            'aktif': StandardItem.objects.filter(category__framework=self.aktif).count(),
            'record': QualityRecord.objects.count(),
            'req': EvidenceReq.objects.count(),
            'berkas': EvidenceFile.objects.count(),
            'kategori': Category.objects.count(),
        }


class DryRunTest(ProduksiTiruan):
    def test_dry_run_tidak_menulis_dan_melaporkan_enam_ep_absen(self):
        sebelum = self.hitung()
        self.assertEqual(sebelum['aktif'], 794)
        out = self.jalankan(dry_run=True)
        self.assertEqual(self.hitung(), sebelum)
        self.assertIn('DRY RUN', out)
        for kode in ABSEN:
            self.assertIn(f'+ {kode}', out)
        self.assertIn('absen: 6', out)
        self.assertIn('AKP', out)

    def test_dry_run_menjelaskan_tiga_kelompok(self):
        out = self.jalankan(dry_run=True)
        self.assertIn(f'framework id={self.aktif.pk} AKTIF', out)
        self.assertIn(f'framework id={self.arsip.pk} arsip', out)
        self.assertIn('801 berkode "[2024]"', out)
        self.assertIn('1 kode biasa', out)
        # 5 EP "[2024]" bernilai: 3 padanan absen, 1 padanan aktif, 1 tanpa padanan.
        self.assertIn('berisi penilaian/bukti 5', out)
        self.assertIn('aktif 1, absen 3, tanpa padanan 1', out)
        self.assertIn('~ AKP 99 EP 1 [2024]', out)

    def test_dry_run_per_bab_menampilkan_hitungan(self):
        out = self.jalankan(dry_run=True)
        baris = [b for b in out.splitlines() if b.strip().startswith('AKP ')]
        self.assertTrue(baris)
        kolom = baris[0].split()
        n = sum(1 for e in _semua_ep() if e[0] == 'AKP')
        self.assertEqual(kolom[1:5], [str(n), str(n - 1), '1', '0'])


class ApplyTest(ProduksiTiruan):
    def test_menambah_enam_ep_hingga_800(self):
        self.jalankan()
        self.assertEqual(self.hitung()['aktif'], 800)
        baru = StandardItem.objects.filter(category__framework=self.aktif, code__in=ABSEN)
        self.assertEqual(baru.count(), 6)
        for item in baru:
            self.assertEqual(item.category.framework_id, self.aktif.pk)
            self.assertTrue(item.description)
            self.assertTrue(item.sub_standard)
            tipe = next(ep['evidence_types'] for _, _, k, ep in _semua_ep() if k == item.code)
            self.assertEqual(
                sorted(EvidenceReq.objects.filter(standard_item=item).values_list('category_type', flat=True)),
                sorted(set(tipe)))

    def test_target_ep_per_bab_mengikuti_fixture(self):
        self.jalankan()
        akp = Category.objects.get(framework=self.aktif, code='AKP')
        self.assertEqual(akp.target_ep_count, sum(1 for e in _semua_ep() if e[0] == 'AKP'))

    def test_arsip_dan_penilaian_tidak_tersentuh(self):
        sebelum = self.hitung()
        pks = set(StandardItem.objects.filter(category__framework=self.arsip).values_list('pk', flat=True))
        self.jalankan()
        sesudah = self.hitung()
        for kunci in ('arsip', 'record', 'berkas'):
            self.assertEqual(sesudah[kunci], sebelum[kunci], kunci)
        self.assertEqual(set(StandardItem.objects.filter(
            category__framework=self.arsip).values_list('pk', flat=True)), pks)
        for kode, pk in self.dinilai.items():
            item = StandardItem.objects.get(pk=pk)
            self.assertEqual(item.record.eval_notes, f'nilai {kode}')
            self.assertEqual(item.category.framework_id, self.arsip.pk)
            self.assertTrue(EvidenceFile.objects.filter(requirement__standard_item=item).exists())

    def test_idempoten(self):
        self.jalankan()
        setelah_pertama = self.hitung()
        out = self.jalankan()
        self.assertEqual(self.hitung(), setelah_pertama)
        self.assertIn('tidak ada perubahan', out)

    def test_dry_run_setelah_selesai_melaporkan_nol_absen(self):
        self.jalankan()
        out = self.jalankan(dry_run=True)
        self.assertIn('absen: 0', out)
        self.assertIn('(tidak ada)', out)

    def test_seed_bedah_lolos_setelahnya(self):
        # Seed Bedah butuh sub-standar yang dipakai aturannya ada di katalog aktif.
        # (Seed Jantung memakai penjaga 800 yang sama, tetapi juga butuh INM-06 dari data produksi.)
        self.jalankan()
        call_command('seed_poli_bedah_ep', stdout=StringIO(), verbosity=0)

    def test_seed_bedah_menolak_sebelumnya(self):
        with self.assertRaisesMessage(CommandError, '794 EP'):
            call_command('seed_poli_bedah_ep', stdout=StringIO(), verbosity=0)

    def test_bab_hilang_dibuat_di_katalog_aktif(self):
        Category.objects.filter(framework=self.aktif, code='KE').delete()
        # EP KE ikut terhapus bersama kategorinya; 'KE 4 EP a' sudah absen -> 5 + jumlah KE.
        ke = sum(1 for e in _semua_ep() if e[0] == 'KE')
        out = self.jalankan(dry_run=True)
        self.assertIn(f'absen: {5 + ke}', out)
        self.jalankan()
        self.assertEqual(self.hitung()['aktif'], 800)
        self.assertTrue(Category.objects.filter(framework=self.aktif, code='KE').exists())


class PengamanTest(ProduksiTiruan):
    def test_ep_ekstra_di_katalog_aktif_menghentikan_tanpa_menulis(self):
        StandardItem.objects.create(
            category=Category.objects.get(framework=self.aktif, code='AKP'),
            sub_standard='AKP 1', code='AKP 1 EP zz', description='ekstra', order=5000)
        sebelum = self.hitung()
        out = self.jalankan(dry_run=True)
        self.assertIn('BLOKIR', out)
        self.assertIn('AKP 1 EP zz', out)
        with self.assertRaisesMessage(CommandError, 'tidak ada di instrumen 2024'):
            self.jalankan()
        self.assertEqual(self.hitung(), sebelum)

    def test_katalog_aktif_bukan_2024_ditolak(self):
        Framework.objects.filter(pk=self.aktif.pk).update(version='2022')
        with self.assertRaisesMessage(CommandError, 'bukan 2024'):
            self.jalankan()

    def test_dua_katalog_aktif_ditolak(self):
        Framework.objects.filter(pk=self.arsip.pk).update(is_active=True)
        with self.assertRaisesMessage(CommandError, 'lebih dari satu katalog aktif'):
            self.jalankan()

    def test_tanpa_katalog_aktif_ditolak(self):
        Framework.objects.update(is_active=False)
        with self.assertRaisesMessage(CommandError, 'Tidak ada katalog'):
            self.jalankan()

    def test_perubahan_di_arsip_membatalkan_transaksi(self):
        """Kalau tulisan menyentuh baris arsip, semuanya dibatalkan (aturan: jangan hapus EP bernilai)."""
        asli = cmd.Command._tulis
        pk = self.dinilai['AKP 2 EP a']

        def merusak(inst, *a, **k):
            asli(inst, *a, **k)
            StandardItem.objects.filter(pk=pk).delete()

        sebelum = self.hitung()
        cmd.Command._tulis = merusak
        try:
            with self.assertRaisesMessage(CommandError, 'di luar katalog aktif berubah'):
                self.jalankan()
        finally:
            cmd.Command._tulis = asli
        self.assertEqual(self.hitung(), sebelum)
        self.assertTrue(QualityRecord.objects.filter(standard_item_id=pk).exists())
