"""Dokumen wajib bangsal: 14 kategori per unit jenjang 4 (Task 8.7)."""
from pathlib import Path

from django.conf import settings
from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from akreditasi import pusat_berkas_regulasi as pbr
from akreditasi.models import (
    AuditLog, EvidenceFile, EvidenceReq, StandardItem, TautanKelengkapanUnit,
)
from akreditasi.proker_services import dokumen_wajib as layanan
from akreditasi.proker_services.program import buat_program
from akreditasi.tests_utils import make_unit, make_user

SUMBER = Path(settings.BASE_DIR) / 'docs' / 'sumber' / '2026-12-12-kutipan-proker-v5.md'


class Dasar(TestCase):
    def setUp(self):
        self.l1 = make_unit('UJI-L1', 'RS Uji', level=1, jenjang_proker=1)
        self.irin = make_unit('UJI-IRIN', 'Instalasi Uji', level=3, jenjang_proker=3,
                              induk_proker=self.l1)
        self.ruang = make_unit('UJI-MELATI', 'Bangsal Melati', level=4, jenjang_proker=4,
                               induk_proker=self.irin)
        self.ruang2 = make_unit('UJI-MAWAR', 'Bangsal Mawar', level=4, jenjang_proker=4,
                                induk_proker=self.irin)
        self.lain = make_unit('UJI-LAIN', 'Instalasi Lain', level=3, jenjang_proker=3,
                              induk_proker=self.l1)
        self.kepala = make_user('kepala.ruang', 'KEPALA_UNIT', unit=self.ruang)
        self.kepala3 = make_user('kepala.irin', 'KEPALA_UNIT', unit=self.irin)
        self.asing = make_user('kepala.lain', 'KEPALA_UNIT', unit=self.lain)
        self.pembaca = make_user('asesor', 'ASESOR')

    def berkas(self, nama='sk.pdf', status='DRAFT', meta='PERLU_KONFIRMASI', kelompok='REGULASI',
               **lain):
        return EvidenceFile.objects.create(
            file_name=nama, kelompok=kelompok, status=status, status_metadata=meta,
            file_url=f'https://berkas.test/{nama}', **lain)

    def url(self, unit=None):
        return reverse('akreditasi:proker_dokumen_wajib', args=[(unit or self.ruang).pk])

    def get(self, user, unit=None, **params):
        self.client.force_login(user)
        return self.client.get(self.url(unit), params)

    def post(self, user, unit=None, **data):
        self.client.force_login(user)
        return self.client.post(self.url(unit), data)

    def taut(self, berkas, kategori='BGS_REG_PENGORGANISASIAN', user=None, unit=None):
        return self.post(user or self.kepala, unit, aksi='taut', kategori=kategori,
                         berkas=berkas.pk)

    def status(self, unit=None):
        return {b['kode']: b['status'] for b in layanan.status_bangsal((unit or self.ruang).code)}


class KategoriTest(Dasar):
    def test_empat_belas_kategori(self):
        daftar = layanan.KATEGORI_BANGSAL
        self.assertEqual(len(daftar), 14)
        self.assertEqual([len([k for k in daftar if k['kelompok'] == n])
                          for n, _ in layanan.KELOMPOK_DOKUMEN], [4, 3, 4, 3])
        baris = [b.strip() for b in SUMBER.read_text(encoding='utf-8').splitlines()]
        for k in daftar:
            # Judul persis baris sumber tanpa awalan nomor/huruf; contoh = butir di bawahnya.
            judul = [i for i, b in enumerate(baris) if k['label'] in (
                b.rstrip(':'), b.partition(' ')[2])]
            self.assertEqual(len(judul), 1, k['label'])
            i = judul[0]
            self.assertTrue(k['contoh'], k['kode'])
            self.assertEqual(list(k['contoh']), baris[i + 1:i + 1 + len(k['contoh'])])
        pilihan = dict(TautanKelengkapanUnit._meta.get_field('kategori').choices)
        self.assertTrue(all(k['kode'] in pilihan for k in daftar))

    def test_kelengkapan_poli_bedah_tidak_berubah(self):
        TautanKelengkapanUnit.objects.create(
            unit_kode='POLI-BEDAH', kategori='BGS_REG_SDM', berkas=self.berkas())
        hasil = pbr.status_kelengkapan()
        self.assertEqual([b['kode'] for b in hasil], [
            'KREDENSIAL', 'FORMULIR_RM', 'LOGBOOK_INVENTARIS', 'MUTU_KESELAMATAN'])
        self.assertEqual({b['status'] for b in hasil}, {'BELUM'})
        self.assertEqual(pbr.KODE_KELENGKAPAN, {b['kode'] for b in hasil})


class LayarTest(Dasar):
    def test_status_ada_draf_belum(self):
        self.taut(self.berkas('draf.pdf'), 'BGS_REG_PENGORGANISASIAN')
        self.taut(self.berkas('sah.pdf', status='VALID'), 'BGS_REG_SDM')
        self.taut(self.berkas('konfirmasi.pdf', meta='DIKONFIRMASI'), 'BGS_PDM_PELAYANAN')
        s = self.status()
        self.assertEqual(s['BGS_REG_PENGORGANISASIAN'], 'DRAF')
        self.assertEqual(s['BGS_REG_SDM'], 'ADA')
        self.assertEqual(s['BGS_PDM_PELAYANAN'], 'ADA')
        self.assertEqual(s['BGS_SPO_ALUR'], 'BELUM')
        r = self.get(self.kepala)
        self.assertContains(r, 'data-status="ADA">Ada<', count=2)
        self.assertContains(r, 'data-status="DRAF">Draf<', count=1)
        self.assertContains(r, 'data-status="BELUM">Belum<', count=11)
        self.assertContains(r, reverse('akreditasi:pusat_berkas_unduh',
                                       args=[EvidenceFile.objects.get(file_name='sah.pdf').pk]))

    def test_unit_lain_403(self):
        f = self.berkas()
        self.taut(f)
        self.assertEqual(self.get(self.asing).status_code, 403)
        self.assertEqual(self.get(self.asing, pilih='BGS_REG_SDM').status_code, 403)
        self.assertEqual(self.taut(f, 'BGS_REG_SDM', user=self.asing).status_code, 403)
        self.assertEqual(self.post(self.asing, aksi='lepas', kategori='BGS_REG_PENGORGANISASIAN',
                                   berkas=f.pk, konfirmasi='ya').status_code, 403)
        self.assertEqual(TautanKelengkapanUnit.objects.count(), 1)

    def test_pembaca_melihat_tanpa_formulir_dan_tidak_boleh_menulis(self):
        f = self.berkas()
        r = self.get(self.pembaca)
        self.assertEqual(r.status_code, 200)
        self.assertNotContains(r, 'pilih=')
        self.assertEqual(self.taut(f, user=self.pembaca).status_code, 403)
        self.assertEqual(self.get(self.pembaca, pilih='BGS_REG_SDM').status_code, 403)
        self.assertFalse(TautanKelengkapanUnit.objects.exists())

    def test_get_tidak_menulis(self):
        self.get(self.kepala)
        self.get(self.kepala, pilih='BGS_REG_SDM')
        self.assertFalse(TautanKelengkapanUnit.objects.exists())
        self.assertFalse(AuditLog.objects.filter(model_name='TautanKelengkapanUnit').exists())

    def test_taut_sekali_dengan_jejak(self):
        f = self.berkas()
        self.assertEqual(self.taut(f).status_code, 302)
        self.assertEqual(self.taut(f).status_code, 302)
        t = TautanKelengkapanUnit.objects.get()
        self.assertEqual((t.unit_kode, t.ditautkan_oleh), ('UJI-MELATI', self.kepala))
        self.assertEqual(AuditLog.objects.filter(
            model_name='TautanKelengkapanUnit', aksi='UPDATE').count(), 1)

    def test_berkas_luar_lingkup_atau_kategori_asing_404(self):
        req = EvidenceReq.objects.create(
            standard_item=StandardItem.objects.first(), category_type='R', title='Bukti uji')
        salinan = self.berkas('salinan.pdf', requirement=req)
        bukan_pusat = self.berkas('bukti.pdf', kelompok='')
        for f in (salinan, bukan_pusat):
            self.assertEqual(self.taut(f).status_code, 404)
        for nilai in ('999999', 'abc'):
            r = self.post(self.kepala, aksi='taut', kategori='BGS_REG_SDM', berkas=nilai)
            self.assertEqual(r.status_code, 404)
        f = self.berkas()
        self.assertEqual(self.taut(f, 'KREDENSIAL').status_code, 404)
        self.assertEqual(self.get(self.kepala, pilih='KREDENSIAL').status_code, 404)
        self.assertEqual(self.taut(f, unit=self.irin, user=self.kepala3).status_code, 404)
        self.assertFalse(TautanKelengkapanUnit.objects.exists())

    def test_lepas_minta_konfirmasi_dan_hanya_unit_sendiri(self):
        f = self.berkas()
        self.taut(f)
        TautanKelengkapanUnit.objects.create(
            unit_kode=self.ruang2.code, kategori='BGS_REG_PENGORGANISASIAN', berkas=f)
        data = {'aksi': 'lepas', 'kategori': 'BGS_REG_PENGORGANISASIAN', 'berkas': f.pk}
        r = self.post(self.kepala, **data)
        self.assertEqual(TautanKelengkapanUnit.objects.count(), 2)
        self.assertContains(self.client.get(r['Location']), 'name="konfirmasi"')
        self.assertEqual(self.post(self.kepala, konfirmasi='ya', **data).status_code, 302)
        self.assertEqual(self.post(self.kepala, konfirmasi='ya', **data).status_code, 302)
        self.assertEqual(list(TautanKelengkapanUnit.objects.values_list('unit_kode', flat=True)),
                         [self.ruang2.code])
        self.assertEqual(AuditLog.objects.filter(
            model_name='TautanKelengkapanUnit', aksi='DELETE').count(), 1)
        self.assertTrue(EvidenceFile.objects.filter(pk=f.pk).exists())

    def test_berkas_dihapus_tidak_merusak_layar(self):
        f = self.berkas()
        self.taut(f)
        pk = f.pk
        f.delete()
        self.assertContains(self.get(self.kepala), 'data-status="BELUM">Belum<', count=14)
        r = self.post(self.kepala, aksi='taut', kategori='BGS_REG_SDM', berkas=pk)
        self.assertEqual(r.status_code, 404)

    def test_pilihan_berkas_dicari_dan_berhalaman_dengan_kueri_tetap(self):
        for n in range(25):
            self.berkas(f'spo-{n:02d}.pdf', kelompok='SOP')
        self.get(self.kepala)

        def ukur():
            with CaptureQueriesContext(connection) as q:
                r = self.get(self.kepala, pilih='BGS_SPO_ALUR')
            return r, len(q)

        r, awal = ukur()
        self.assertContains(r, 'name="berkas" value=', count=20)
        self.assertContains(r, 'Halaman 1 dari 2')
        self.assertContains(self.get(self.kepala, pilih='BGS_SPO_ALUR', hal=2),
                            'name="berkas" value=', count=5)
        self.assertContains(self.get(self.kepala, pilih='BGS_SPO_ALUR', cari='spo-07'),
                            'name="berkas" value=', count=1)
        for n in range(30):
            self.berkas(f'tambah-{n}.pdf')
        self.assertEqual(ukur()[1], awal)
        # Berkas yang sudah tertaut tidak ditawarkan lagi.
        f = EvidenceFile.objects.get(file_name='spo-07.pdf')
        self.taut(f, 'BGS_SPO_ALUR')
        self.assertNotContains(self.get(self.kepala, pilih='BGS_SPO_ALUR', cari='spo-07'),
                               'name="berkas" value=')

    def test_kueri_layar_tetap(self):
        self.get(self.kepala)

        def ukur():
            with CaptureQueriesContext(connection) as q:
                self.get(self.kepala)
            return len(q)

        self.taut(self.berkas('a.pdf'))
        awal = ukur()
        for n, k in enumerate(layanan.KATEGORI_BANGSAL):
            TautanKelengkapanUnit.objects.create(
                unit_kode=self.ruang.code, kategori=k['kode'], berkas=self.berkas(f'b{n}.pdf'))
        self.assertEqual(ukur(), awal)

    def test_tautan_tempat_unggah(self):
        program = buat_program(self.ruang, 2027, self.kepala)
        tujuan = reverse('akreditasi:proker_program_layar', args=[program.pk]) + '?tahap=1#unggah-dokumen'
        self.assertContains(self.get(self.kepala), tujuan)
        self.assertNotContains(self.get(self.pembaca), '#unggah-dokumen')


class RingkasanTest(Dasar):
    def test_ringkasan_per_unit(self):
        self.taut(self.berkas(status='VALID'), 'BGS_REG_SDM')
        self.taut(self.berkas('d.pdf'), 'BGS_REG_PROGRAM')
        with self.assertNumQueries(2):
            hasil = layanan.ringkasan_dokumen_wajib([self.ruang.pk, self.ruang2.pk])
        self.assertEqual({k: hasil[self.ruang.pk][k] for k in ('ada', 'draf', 'belum')},
                         {'ada': 1, 'draf': 1, 'belum': 12})
        self.assertEqual(hasil[self.ruang.pk]['status']['BGS_REG_SDM'], 'ADA')
        self.assertEqual(hasil[self.ruang2.pk]['belum'], 14)

    def test_jenjang_di_atas_melihat_ringkasan_dengan_kueri_tetap(self):
        r = self.get(self.kepala3, self.irin)
        self.assertContains(r, 'Bangsal Melati')
        self.assertContains(r, self.url(self.ruang2))
        self.assertNotContains(r, 'name="kategori"')
        self.assertEqual(self.get(self.asing, self.irin).status_code, 403)

        def ukur():
            with CaptureQueriesContext(connection) as q:
                self.client.get(self.url(self.irin))
            return len(q)

        # Masuk kembali sesudah percobaan 403, di luar pengukuran.
        self.get(self.kepala3, self.irin)
        awal = ukur()
        for n in range(10):
            make_unit(f'UJI-R{n}', f'Ruang {n}', level=4, jenjang_proker=4, induk_proker=self.irin)
        self.assertEqual(ukur(), awal)

    def test_tanpa_tautan_ke_unit_yang_tidak_boleh_dibaca(self):
        # Ruang tanpa induk perencanaan ikut hitungan lewat parent, tetapi di luar lingkup baca.
        bayangan = make_unit('UJI-BAYANG', 'Ruang Bayangan', level=4, jenjang_proker=4,
                             parent=self.irin)
        r = self.get(self.kepala3, self.irin)
        self.assertContains(r, 'Ruang Bayangan')
        self.assertNotContains(r, self.url(bayangan))
        self.assertEqual(self.get(self.kepala3, bayangan).status_code, 403)


class PintuMasukTest(Dasar):
    def test_panel_kiri_dan_tahap_1_menautkan_ke_layar(self):
        rk = buat_program(self.ruang, 2027, self.kepala)
        prog = buat_program(self.irin, 2027, self.kepala3)
        for user, program, unit in ((self.kepala, rk, self.ruang), (self.kepala3, prog, self.irin)):
            self.client.force_login(user)
            layar = reverse('akreditasi:proker_program_layar', args=[program.pk])
            self.assertContains(self.client.get(layar + '?tahap=1'), self.url(unit), count=2)
            self.assertContains(self.client.get(layar + '?tahap=4'), self.url(unit), count=1)
