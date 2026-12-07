"""Task 6.3: pemetaan EP delapan bab untuk Poli Bedah (seed_poli_bedah_ep).

Katalog uji dibuat berversi 2024 dengan 800 EP supaya penjaga ADR-7 benar-benar diuji.
Kode sub-standar berasal dari katalog STARKES 2024 (fixtures/standar_akreditasi_2024.json);
tidak ada nomor EP huruf yang dikarang, pemetaan berhenti di tingkat standar.
"""
from decimal import Decimal
from io import StringIO

from django.core.management import call_command
from django.core.management.base import CommandError
from django.test import TestCase

from akreditasi.models import Category, Framework, StandardItem, UnitKerja
from akreditasi.risiko_models import IndikatorMutu
from klinis.management.commands import seed_poli_bedah_ep as cmd
from klinis.models import AturanEpAsesmen, AturanEpTindakan

DELAPAN_BAB = ('AKP', 'PP', 'PAB', 'HPK', 'KE', 'KPS', 'PMKP', 'SKP')
JANTUNG_SUB = ('AKP 3', 'AKP 3.1', 'AKP 5', 'AKP 5.1', 'AKP 5.4', 'PP 1.1', 'PP 2',
               'HPK 4.1', 'KE 4', 'KPS 4', 'PMKP 8', 'SKP 2', 'SKP 3', 'SKP 6', 'SKP 1')


def _bab_dari(sub):
    return sub.split(' ')[0]


class KatalogUji(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.framework = Framework.objects.create(
            name='STARKES Edisi 2024 (uji Bedah)', version='2024', edition='2022',
            lifecycle='ACTIVE', is_active=True)
        kategori = {kode: Category.objects.create(framework=cls.framework, code=kode,
                                                  name=f'Bab {kode}', order=i)
                    for i, kode in enumerate(DELAPAN_BAB + ('UJI',), start=1)}
        subs = set(JANTUNG_SUB) | {s for s, *_ in cmd.ATURAN_ASESMEN} | {t[2] for t in cmd.ATURAN_TINDAKAN}
        urut = 0
        item = []
        for sub in sorted(subs):
            urut += 1
            item.append(StandardItem(category=kategori[_bab_dari(sub)], sub_standard=sub,
                                     sub_title=f'Judul {sub}', code=f'{sub} EP a',
                                     description=f'EP {sub} a', order=urut))
        while len(item) < 800:
            urut += 1
            item.append(StandardItem(category=kategori['UJI'], sub_standard=f'UJI {urut}',
                                     sub_title=f'Sub {urut}', code=f'UJI {urut} EP a',
                                     description=f'EP uji {urut}', order=urut))
        StandardItem.objects.bulk_create(item)

    def seed(self, **opsi):
        out = StringIO()
        call_command('seed_poli_bedah_ep', stdout=out, verbosity=0, **opsi)
        return out.getvalue()


class SeedBedahEpTest(KatalogUji):
    def test_layanan_bedah_tersedia_pada_model(self):
        self.assertIn('RAJAL_BEDAH', dict(AturanEpAsesmen.LAYANAN))

    def test_delapan_bab_terpetakan(self):
        self.seed()
        bab = {_bab_dari(r.sub_standard)
               for r in AturanEpAsesmen.objects.filter(layanan='RAJAL_BEDAH')}
        self.assertEqual(bab, set(DELAPAN_BAB))

    def test_idempoten_tanpa_ganda(self):
        self.seed()
        awal = (AturanEpAsesmen.objects.filter(layanan='RAJAL_BEDAH').count(),
                AturanEpTindakan.objects.filter(layanan='RAJAL_BEDAH').count())
        self.seed()
        akhir = (AturanEpAsesmen.objects.filter(layanan='RAJAL_BEDAH').count(),
                 AturanEpTindakan.objects.filter(layanan='RAJAL_BEDAH').count())
        self.assertEqual(awal, akhir)
        subs = list(AturanEpAsesmen.objects.filter(layanan='RAJAL_BEDAH')
                    .values_list('sub_standard', flat=True))
        self.assertEqual(len(subs), len(set(subs)))
        self.assertEqual(awal[0], len(cmd.ATURAN_ASESMEN))

    def test_tiap_aturan_punya_sumber_data_dan_dokumen_bukti(self):
        self.seed()
        for rule in AturanEpAsesmen.objects.filter(layanan='RAJAL_BEDAH'):
            self.assertTrue(rule.sumber_data.strip(), rule.sub_standard)
            self.assertTrue(rule.dokumen_bukti.strip(), rule.sub_standard)
            self.assertTrue(rule.label.strip(), rule.sub_standard)

    def test_dokumen_bukti_hanya_menyebut_dokumen_yang_ada(self):
        from pasien.services.bedah_dokumen import JUDUL
        self.seed()
        sah = set(JUDUL.values()) | set(cmd.DOKUMEN_LAIN)
        for rule in AturanEpAsesmen.objects.filter(layanan='RAJAL_BEDAH'):
            for nama in [n.strip() for n in rule.dokumen_bukti.split(';') if n.strip()]:
                self.assertIn(nama, sah, (rule.sub_standard, nama))

    def test_pemetaan_pada_tingkat_standar_tanpa_huruf_ep(self):
        self.seed()
        for rule in AturanEpAsesmen.objects.filter(layanan='RAJAL_BEDAH'):
            self.assertNotRegex(rule.sub_standard, r'EP\s*[a-z]\b', rule.sub_standard)
            self.assertTrue(StandardItem.objects.filter(sub_standard=rule.sub_standard).exists())

    def test_dokumen_pasien_ke_bab_yang_benar(self):
        self.seed()
        akp = ' '.join(AturanEpAsesmen.objects.filter(
            layanan='RAJAL_BEDAH', sub_standard__startswith='AKP').values_list('dokumen_bukti', flat=True))
        for nama in ('Resume Rawat Jalan', 'Surat Pengantar Rawat Inap', 'Surat Rujukan Eksternal'):
            self.assertIn(nama, akp)
        pab = ' '.join(AturanEpAsesmen.objects.filter(
            layanan='RAJAL_BEDAH', sub_standard__startswith='PAB').values_list('dokumen_bukti', flat=True))
        for nama in ('Asesmen Pra-Bedah', 'Surat Pengantar Operasi'):
            self.assertIn(nama, pab)

    def test_aturan_tindakan_bedah_ditulis(self):
        self.seed()
        sub = set(AturanEpTindakan.objects.filter(layanan='RAJAL_BEDAH')
                  .values_list('sub_standard', flat=True))
        self.assertEqual(sub, {'HPK 4.1', 'SKP 1'})

    def test_dry_run_tidak_menulis(self):
        keluaran = self.seed(dry_run=True)
        self.assertFalse(AturanEpAsesmen.objects.filter(layanan='RAJAL_BEDAH').exists())
        self.assertIn('DRY RUN', keluaran)

    def test_laporan_menyebut_bab_dan_bab_tanpa_sumber(self):
        keluaran = self.seed()
        for bab in DELAPAN_BAB:
            self.assertIn(bab, keluaran)
        self.assertIn('Bab tanpa sumber: tidak ada', keluaran)

    def test_katalog_bukan_2024_ditolak(self):
        Framework.objects.update(version='2022')
        with self.assertRaises(CommandError):
            self.seed()
        self.assertFalse(AturanEpAsesmen.objects.filter(layanan='RAJAL_BEDAH').exists())

    def test_jumlah_ep_salah_ditolak(self):
        StandardItem.objects.filter(category__code='UJI').order_by('-order').first().delete()
        with self.assertRaises(CommandError) as ctx:
            self.seed()
        self.assertIn('799', str(ctx.exception))

    def test_sub_standar_tak_dikenal_menghentikan_seed_tanpa_tulis_sebagian(self):
        StandardItem.objects.filter(sub_standard='PAB 7').delete()
        # Jaga jumlah 800 supaya yang diuji penjaga sub-standar, bukan penjaga jumlah.
        StandardItem.objects.create(
            category=Category.objects.get(code='UJI'), sub_standard='UJI PENGGANTI',
            sub_title='x', code='UJI PENGGANTI EP a', description='x', order=9999)
        with self.assertRaises(CommandError) as ctx:
            self.seed()
        self.assertIn('PAB 7', str(ctx.exception))
        self.assertFalse(AturanEpAsesmen.objects.filter(layanan='RAJAL_BEDAH').exists())


class BerdampinganDenganJantungTest(KatalogUji):
    def setUp(self):
        IndikatorMutu.objects.create(
            kode_indikator='INM-06', nama_indikator='Waktu Tunggu Rawat Jalan (<= 60 Menit)',
            jenis='NASIONAL', dimensi_mutu='TEPAT_WAKTU', numerator='n', denominator='d',
            target_nilai=Decimal('80.00'))
        UnitKerja.objects.get_or_create(code='POLI-JANTUNG',
                                        defaults={'name': 'Poli Jantung', 'level': 3})

    def test_seed_jantung_dan_bedah_dapat_hidup_berdampingan_dua_arah(self):
        call_command('seed_poli_jantung_ep', verbosity=0)
        jantung = AturanEpAsesmen.objects.filter(layanan='RAJAL_JANTUNG').count()
        self.seed()
        self.assertEqual(AturanEpAsesmen.objects.filter(layanan='RAJAL_JANTUNG').count(), jantung)
        call_command('seed_poli_jantung_ep', verbosity=0)
        self.assertEqual(AturanEpAsesmen.objects.filter(layanan='RAJAL_JANTUNG').count(), jantung)
        self.assertEqual(AturanEpAsesmen.objects.filter(layanan='RAJAL_BEDAH').count(),
                         len(cmd.ATURAN_ASESMEN))
        # Satu sub-standar boleh dipakai dua poli, masing-masing satu baris.
        self.assertEqual(AturanEpAsesmen.objects.filter(sub_standard='AKP 5').count(), 2)

    def test_aturan_jantung_tidak_berubah_oleh_seed_bedah(self):
        call_command('seed_poli_jantung_ep', verbosity=0)
        sebelum = {r.sub_standard: (r.label, r.urutan) for r in
                   AturanEpAsesmen.objects.filter(layanan='RAJAL_JANTUNG')}
        self.seed()
        sesudah = {r.sub_standard: (r.label, r.urutan) for r in
                   AturanEpAsesmen.objects.filter(layanan='RAJAL_JANTUNG')}
        self.assertEqual(sebelum, sesudah)

    def test_aturan_global_igd_tidak_tersentuh(self):
        AturanEpAsesmen.objects.create(sub_standard='AKP 5', label='Global IGD', layanan='')
        self.seed()
        self.assertEqual(AturanEpAsesmen.objects.get(sub_standard='AKP 5', layanan='').label,
                         'Global IGD')
        self.assertEqual(AturanEpAsesmen.objects.filter(sub_standard='AKP 5',
                                                         layanan='RAJAL_BEDAH').count(), 1)
