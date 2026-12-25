"""Task 3.1: model sumber regulasi, tautan regulasi eksternal, kelengkapan unit."""
from io import StringIO

from django.core.management import call_command
from django.db import IntegrityError, transaction
from django.test import TestCase

from django.contrib.messages import get_messages
from django.urls import reverse

from akreditasi import pusat_berkas as pb
from akreditasi import pusat_berkas_regulasi as pbr
from akreditasi.models import (
    EvidenceFile, EvidenceReq, StandardItem, TautanKelengkapanUnit, TautanRegulasiEksternal,
)
from akreditasi.tests_pusat_berkas import PusatBerkasBase, berkas


class ModelRegulasiTest(TestCase):
    def _berkas(self, nama='a.pdf', **kw):
        return EvidenceFile.objects.create(file_name=nama, **kw)

    def test_sumber_regulasi_bawaan_kosong_dan_pilihan_dua(self):
        berkas = self._berkas(kelompok='REGULASI')
        self.assertEqual(berkas.sumber_regulasi, '')
        pilihan = EvidenceFile._meta.get_field('sumber_regulasi').choices
        self.assertEqual(
            list(pilihan),
            [('', 'Belum dikelompokkan'), ('EKSTERNAL', 'Eksternal'), ('INTERNAL', 'Internal')],
        )

    def test_tautan_regulasi_dicabut_boleh_menunjuk_pengganti(self):
        baru = TautanRegulasiEksternal.objects.create(
            judul='UU Baru', nomor='UU 17/2023', status='BERLAKU', urutan=2)
        lama = TautanRegulasiEksternal.objects.create(
            judul='UU Lama', nomor='UU 36/2009', status='DICABUT', pengganti=baru, urutan=1)
        self.assertEqual(lama.pengganti, baru)
        self.assertEqual(list(baru.menggantikan.all()), [lama])
        self.assertEqual(
            list(TautanRegulasiEksternal.objects.values_list('pk', flat=True)),
            [lama.pk, baru.pk])
        baru.delete()
        lama.refresh_from_db()
        self.assertIsNone(lama.pengganti)

    def test_kelengkapan_unik_per_unit_kategori_berkas(self):
        berkas = self._berkas()
        TautanKelengkapanUnit.objects.create(
            unit_kode='POLI-BEDAH', kategori='FORMULIR_RM', berkas=berkas)
        with self.assertRaises(IntegrityError), transaction.atomic():
            TautanKelengkapanUnit.objects.create(
                unit_kode='POLI-BEDAH', kategori='FORMULIR_RM', berkas=berkas)
        TautanKelengkapanUnit.objects.create(
            unit_kode='POLI-BEDAH', kategori='KREDENSIAL', berkas=berkas)
        self.assertEqual(berkas.kelengkapan_unit.count(), 2)
        self.assertEqual(
            # Kategori bangsal (Task 8.7) menyusul sesudah empat kategori Poli Bedah.
            [k for k, _ in TautanKelengkapanUnit._meta.get_field('kategori').choices][:4],
            ['KREDENSIAL', 'FORMULIR_RM', 'LOGBOOK_INVENTARIS', 'MUTU_KESELAMATAN'])

    def test_migrasi_aditif_berkas_lama_tidak_berubah(self):
        lama = self._berkas(nama='lama.pdf', kelompok='SOP')
        lama.refresh_from_db()
        self.assertEqual(lama.sumber_regulasi, '')
        self.assertEqual(lama.kelompok, 'SOP')
        self.assertEqual(lama.status, 'VALID')


class TabUnggahTest(PusatBerkasBase):
    """Task 3.2: empat tab Pusat Berkas dan sumber regulasi pada unggahan."""

    def _unggah_tab(self, tab, nama='uji.pdf', user=None):
        c = self.masuk(user or self.admin)
        return c.post(reverse('akreditasi:pusat_berkas_unggah'),
                      {'tab': tab, 'berkas': [berkas(nama)]}, follow=True)

    def _daftar(self, query):
        return self.masuk(self.admin).get(reverse('akreditasi:pusat_berkas') + query)

    def test_unggah_ke_tab_eksternal_menyimpan_kelompok_regulasi_sumber_eksternal(self):
        self._unggah_tab('REGULASI_EKSTERNAL', 'ext.pdf')
        f = EvidenceFile.objects.get(file_name='ext.pdf')
        self.assertEqual((f.kelompok, f.sumber_regulasi), ('REGULASI', 'EKSTERNAL'))

    def test_unggah_ke_tab_internal_menyimpan_sumber_internal(self):
        r = self._unggah_tab('REGULASI_INTERNAL', 'int.pdf')
        f = EvidenceFile.objects.get(file_name='int.pdf')
        self.assertEqual((f.kelompok, f.sumber_regulasi), ('REGULASI', 'INTERNAL'))
        self.assertContains(r, 'int.pdf')

    def test_tab_internal_menampilkan_berkas_lama_bersumber_kosong(self):
        EvidenceFile.objects.create(file_name='lama-kosong.pdf', kelompok='REGULASI')
        EvidenceFile.objects.create(file_name='baru-internal.pdf', kelompok='REGULASI',
                                    sumber_regulasi='INTERNAL')
        r = self._daftar('?tab=REGULASI_INTERNAL')
        self.assertContains(r, 'lama-kosong.pdf')
        self.assertContains(r, 'baru-internal.pdf')

    def test_tab_eksternal_tidak_menampilkan_berkas_internal(self):
        EvidenceFile.objects.create(file_name='lama-kosong.pdf', kelompok='REGULASI')
        EvidenceFile.objects.create(file_name='baru-internal.pdf', kelompok='REGULASI',
                                    sumber_regulasi='INTERNAL')
        EvidenceFile.objects.create(file_name='baru-eksternal.pdf', kelompok='REGULASI',
                                    sumber_regulasi='EKSTERNAL')
        r = self._daftar('?tab=REGULASI_EKSTERNAL')
        self.assertContains(r, 'baru-eksternal.pdf')
        self.assertNotContains(r, 'baru-internal.pdf')
        self.assertNotContains(r, 'lama-kosong.pdf')

    def test_tab_pedoman_dan_sop_tidak_menyimpan_sumber(self):
        self._unggah_tab('PEDOMAN', 'ped.pdf')
        self._unggah_tab('SOP', 'sop.pdf')
        ped = EvidenceFile.objects.get(file_name='ped.pdf')
        sop = EvidenceFile.objects.get(file_name='sop.pdf')
        self.assertEqual((ped.kelompok, ped.sumber_regulasi), ('PEDOMAN', ''))
        self.assertEqual((sop.kelompok, sop.sumber_regulasi), ('SOP', ''))

    def test_tab_tidak_dikenal_jatuh_ke_bawaan(self):
        self.assertEqual(pb.tab_valid('NGAWUR'), 'REGULASI_INTERNAL')
        self.assertEqual(pb.tab_valid(None), 'REGULASI_INTERNAL')
        self.assertEqual(pb.tab_valid('SOP'), 'SOP')
        r = self._daftar('?tab=NGAWUR')
        self.assertEqual(r.context['tab'], 'REGULASI_INTERNAL')
        self.assertEqual([t[0] for t in pb.TAB], [
            'REGULASI_EKSTERNAL', 'REGULASI_INTERNAL', 'PEDOMAN', 'SOP'])

    def test_post_lama_kelompok_regulasi_tetap_berfungsi(self):
        self.unggah([berkas('lama.pdf')], kelompok='REGULASI')
        f = EvidenceFile.objects.get(file_name='lama.pdf')
        self.assertEqual((f.kelompok, f.sumber_regulasi), ('REGULASI', ''))

    def test_hanya_pengelola_dapat_mengunggah(self):
        r = self.masuk(self.staf).post(
            reverse('akreditasi:pusat_berkas_unggah'),
            {'tab': 'REGULASI_EKSTERNAL', 'berkas': [berkas('x.pdf')]})
        self.assertEqual(r.status_code, 403)
        self.assertFalse(EvidenceFile.objects.filter(file_name='x.pdf').exists())


class _Respons:
    def __init__(self, status_code=200, text=''):
        self.status_code = status_code
        self.text = text


def ambil_palsu(peta, default=None):
    """Pengambil URL palsu: peta url -> (status, judul) atau Exception."""
    panggilan = []

    def ambil(url, timeout=None):
        panggilan.append((url, timeout))
        hasil = peta.get(url, default)
        if isinstance(hasil, Exception):
            raise hasil
        if hasil is None:
            return _Respons(404, '<title>Halaman tidak ditemukan</title>')
        status, judul = hasil
        return _Respons(status, f'<html><head><title>\n  {judul}\n</title></head></html>')
    ambil.panggilan = panggilan
    return ambil


URL_PP47 = 'https://peraturan.bpk.go.id/Details/161982/pp-no-47-tahun-2021'
URL_PP28 = 'https://peraturan.bpk.go.id/Details/294077/pp-no-28-tahun-2024'
URL_KMK1128 = 'https://keslan.kemkes.go.id/view_unduhan/59/kepmenkes-nomor-1128-tahun-2022'
URL_UJI_1596 = 'https://contoh.invalid/kmk-1596'

PETA_LOLOS = {
    URL_PP47: (200, 'PP No 47 Tahun 2021 tentang Perumahsakitan'),
    URL_PP28: (200, 'PP No 28 Tahun 2024 tentang Kesehatan'),
    URL_KMK1128: (200, 'Kepmenkes Nomor 1128 Tahun 2022'),
    URL_UJI_1596: (200, 'KMK 1596 Tahun 2024 Standar Akreditasi'),
}


class SeedTautanRegulasiTest(TestCase):
    """Task 3.3: verifikasi URL dan seed tautan regulasi eksternal."""

    def test_url_lolos_bila_judul_memuat_semua_token(self):
        ambil = ambil_palsu({URL_PP47: (200, 'PP No 47 Tahun 2021 tentang X')})
        ok, judul = pbr.periksa_tautan(URL_PP47, ('47', '2021'), ambil=ambil)
        self.assertTrue(ok)
        self.assertEqual(judul, 'PP No 47 Tahun 2021 tentang X')
        self.assertEqual(ambil.panggilan, [(URL_PP47, 15)])

    def test_judul_tanpa_token_gagal(self):
        ambil = ambil_palsu({URL_PP47: (200, 'Halaman tidak ditemukan')})
        ok, judul = pbr.periksa_tautan(URL_PP47, ('47', '2021'), ambil=ambil)
        self.assertFalse(ok)
        self.assertEqual(judul, 'Halaman tidak ditemukan')

    def test_status_bukan_200_dan_galat_jaringan_gagal(self):
        ok, _ = pbr.periksa_tautan(
            URL_PP47, ('47',), ambil=ambil_palsu({URL_PP47: (404, 'PP 47 2021')}))
        self.assertFalse(ok)
        ok, alasan = pbr.periksa_tautan(
            URL_PP47, ('47',), ambil=ambil_palsu({URL_PP47: OSError('putus')}))
        self.assertFalse(ok)
        self.assertIn('putus', alasan)

    def test_seed_menulis_empat_baris_dan_pengganti_terikat(self):
        hasil = pbr.seed_tautan_regulasi(
            ambil=ambil_palsu(PETA_LOLOS), url_kmk_1596=URL_UJI_1596)
        self.assertEqual(len(hasil), 4)
        self.assertEqual(TautanRegulasiEksternal.objects.count(), 4)
        t = {x.nomor: x for x in TautanRegulasiEksternal.objects.all()}
        pp47, pp28 = t['PP 47/2021'], t['PP 28/2024']
        k1128, k1596 = t['HK.01.07/MENKES/1128/2022'], t['HK.01.07/MENKES/1596/2024']
        self.assertEqual((pp47.status, pp28.status), ('DICABUT', 'BERLAKU'))
        self.assertEqual((k1128.status, k1596.status), ('DICABUT', 'BERLAKU'))
        self.assertEqual(pp47.pengganti, pp28)
        self.assertEqual(k1128.pengganti, k1596)
        self.assertIsNone(pp28.pengganti)
        self.assertEqual(pp47.judul, 'PP 47/2021 tentang Penyelenggaraan Bidang Perumahsakitan')
        self.assertEqual(pp47.url, URL_PP47)
        self.assertEqual(k1596.url, URL_UJI_1596)
        self.assertEqual(pp47.keterangan, '')
        self.assertEqual(
            list(TautanRegulasiEksternal.objects.values_list('nomor', flat=True)),
            ['PP 47/2021', 'PP 28/2024', 'HK.01.07/MENKES/1128/2022',
             'HK.01.07/MENKES/1596/2024'])

    def test_url_gagal_disimpan_kosong_dengan_keterangan(self):
        peta = dict(PETA_LOLOS)
        peta[URL_PP28] = (200, 'Halaman tidak ditemukan')
        peta[URL_KMK1128] = OSError('timeout')
        pbr.seed_tautan_regulasi(ambil=ambil_palsu(peta), url_kmk_1596=URL_UJI_1596)
        pp28 = TautanRegulasiEksternal.objects.get(nomor='PP 28/2024')
        k1128 = TautanRegulasiEksternal.objects.get(nomor='HK.01.07/MENKES/1128/2022')
        for gagal in (pp28, k1128):
            self.assertEqual(gagal.url, '')
            self.assertEqual(gagal.keterangan, 'tautan belum diverifikasi')
        pp47 = TautanRegulasiEksternal.objects.get(nomor='PP 47/2021')
        self.assertEqual((pp47.url, pp47.keterangan), (URL_PP47, ''))

    def test_kmk_1596_tanpa_argumen_kosong_dan_tidak_ada_url_bawaan(self):
        ambil = ambil_palsu(PETA_LOLOS)
        pbr.seed_tautan_regulasi(ambil=ambil)
        k = TautanRegulasiEksternal.objects.get(nomor='HK.01.07/MENKES/1596/2024')
        self.assertEqual((k.url, k.keterangan), ('', 'tautan belum diverifikasi'))
        self.assertEqual(len(ambil.panggilan), 3)
        self.assertNotIn('1596', ''.join(u for u, _ in ambil.panggilan))

    def test_kmk_1596_dengan_argumen_diverifikasi_dulu(self):
        peta = dict(PETA_LOLOS)
        peta[URL_UJI_1596] = (200, 'Beranda Kemenkes')
        ambil = ambil_palsu(peta)
        pbr.seed_tautan_regulasi(ambil=ambil, url_kmk_1596=URL_UJI_1596)
        self.assertIn(URL_UJI_1596, [u for u, _ in ambil.panggilan])
        k = TautanRegulasiEksternal.objects.get(nomor='HK.01.07/MENKES/1596/2024')
        self.assertEqual((k.url, k.keterangan), ('', 'tautan belum diverifikasi'))
        pbr.seed_tautan_regulasi(
            ambil=ambil_palsu(PETA_LOLOS), url_kmk_1596=URL_UJI_1596)
        k.refresh_from_db()
        self.assertEqual((k.url, k.keterangan), (URL_UJI_1596, ''))

    def test_idempoten(self):
        for _ in range(2):
            pbr.seed_tautan_regulasi(
                ambil=ambil_palsu(PETA_LOLOS), url_kmk_1596=URL_UJI_1596)
        self.assertEqual(TautanRegulasiEksternal.objects.count(), 4)
        pp47 = TautanRegulasiEksternal.objects.get(nomor='PP 47/2021')
        self.assertEqual(pp47.pengganti.nomor, 'PP 28/2024')

    def test_tanpa_jaringan_menyimpan_semua_url_kosong(self):
        ambil = ambil_palsu(PETA_LOLOS)
        pbr.seed_tautan_regulasi(
            ambil=ambil, url_kmk_1596=URL_UJI_1596, tanpa_jaringan=True)
        self.assertEqual(ambil.panggilan, [])
        self.assertEqual(TautanRegulasiEksternal.objects.count(), 4)
        for t in TautanRegulasiEksternal.objects.all():
            self.assertEqual((t.url, t.keterangan), ('', 'tautan belum diverifikasi'))

    def _seed_lulus(self):
        pbr.seed_tautan_regulasi(ambil=ambil_palsu(PETA_LOLOS), url_kmk_1596=URL_UJI_1596)

    def test_seed_ulang_gagal_mempertahankan_url_yang_pernah_lulus(self):
        self._seed_lulus()
        hasil = pbr.seed_tautan_regulasi(
            ambil=ambil_palsu({}), url_kmk_1596=URL_UJI_1596)
        for t in TautanRegulasiEksternal.objects.all():
            self.assertNotEqual(t.url, '', t.nomor)
            self.assertEqual(t.keterangan, '', t.nomor)
        pp47 = TautanRegulasiEksternal.objects.get(nomor='PP 47/2021')
        self.assertEqual(pp47.url, URL_PP47)
        baris = {h['nomor']: h for h in hasil}['PP 47/2021']
        self.assertFalse(baris['terverifikasi'])
        self.assertIn('URL lama dipertahankan', baris['catatan'])

    def test_seed_ulang_tanpa_jaringan_mempertahankan_url(self):
        self._seed_lulus()
        pbr.seed_tautan_regulasi(url_kmk_1596=URL_UJI_1596, tanpa_jaringan=True)
        pp28 = TautanRegulasiEksternal.objects.get(nomor='PP 28/2024')
        self.assertEqual((pp28.url, pp28.keterangan), (URL_PP28, ''))

    def test_belum_pernah_lulus_lalu_gagal_tetap_kosong_dengan_keterangan(self):
        pbr.seed_tautan_regulasi(ambil=ambil_palsu({}), url_kmk_1596=URL_UJI_1596)
        pbr.seed_tautan_regulasi(ambil=ambil_palsu({}), url_kmk_1596=URL_UJI_1596)
        for t in TautanRegulasiEksternal.objects.all():
            self.assertEqual((t.url, t.keterangan), ('', 'tautan belum diverifikasi'))

    def test_seed_ulang_tetap_memperbarui_judul_status_dan_pengganti(self):
        self._seed_lulus()
        TautanRegulasiEksternal.objects.filter(nomor='PP 47/2021').update(
            judul='lama', status='BERLAKU', pengganti=None)
        pbr.seed_tautan_regulasi(ambil=ambil_palsu({}), url_kmk_1596=URL_UJI_1596)
        pp47 = TautanRegulasiEksternal.objects.get(nomor='PP 47/2021')
        self.assertEqual(pp47.judul, 'PP 47/2021 tentang Penyelenggaraan Bidang Perumahsakitan')
        self.assertEqual(pp47.status, 'DICABUT')
        self.assertEqual(pp47.pengganti.nomor, 'PP 28/2024')
        self.assertEqual(pp47.url, URL_PP47)

    def test_url_isian_admin_tidak_dihapus_seed_ulang_gagal(self):
        TautanRegulasiEksternal.objects.create(
            nomor='HK.01.07/MENKES/1596/2024', judul='x', url='https://admin.invalid/k',
            keterangan='')
        pbr.seed_tautan_regulasi(ambil=ambil_palsu({}))
        k = TautanRegulasiEksternal.objects.get(nomor='HK.01.07/MENKES/1596/2024')
        self.assertEqual((k.url, k.keterangan), ('https://admin.invalid/k', ''))

    def test_perintah_tanpa_jaringan_tidak_menyentuh_jaringan(self):
        out = StringIO()
        call_command('seed_tautan_regulasi_eksternal', '--tanpa-jaringan', stdout=out)
        self.assertEqual(TautanRegulasiEksternal.objects.count(), 4)
        self.assertIn('PP 47/2021', out.getvalue())


class TampilanTautanTest(PusatBerkasBase):
    """Task 3.3: panel tautan di tab Regulasi Eksternal."""

    def _daftar(self, tab):
        return self.masuk(self.admin).get(
            reverse('akreditasi:pusat_berkas') + f'?tab={tab}')

    def test_halaman_menampilkan_lencana_dicabut_dan_tautan_pengganti(self):
        pbr.seed_tautan_regulasi(
            ambil=ambil_palsu(PETA_LOLOS), url_kmk_1596=URL_UJI_1596)
        r = self._daftar('REGULASI_EKSTERNAL')
        self.assertContains(r, 'PP 47/2021 tentang Penyelenggaraan Bidang Perumahsakitan')
        self.assertContains(r, 'Dicabut', count=2)
        self.assertContains(r, 'Digantikan oleh')
        self.assertContains(r, f'href="{URL_PP47}"')
        self.assertContains(r, 'rel="noopener noreferrer"')
        pengganti = TautanRegulasiEksternal.objects.get(nomor='PP 28/2024')
        self.assertContains(r, f'href="#tautan-{pengganti.pk}"')
        self.assertContains(r, f'id="tautan-{pengganti.pk}"')

    def test_tautan_tanpa_url_menampilkan_keterangan_bukan_tautan(self):
        pbr.seed_tautan_regulasi(ambil=ambil_palsu({}), tanpa_jaringan=True)
        r = self._daftar('REGULASI_EKSTERNAL')
        self.assertContains(r, 'tautan belum diverifikasi', count=4)
        self.assertNotContains(r, 'peraturan.bpk.go.id')
        self.assertNotContains(r, 'keslan.kemkes.go.id')

    def test_panel_tidak_muncul_di_tab_lain(self):
        pbr.seed_tautan_regulasi(ambil=ambil_palsu({}), tanpa_jaringan=True)
        for tab in ('REGULASI_INTERNAL', 'PEDOMAN', 'SOP'):
            r = self._daftar(tab)
            self.assertNotContains(r, 'PP 47/2021')
            self.assertNotContains(r, 'Tautan regulasi eksternal')


class KelengkapanUnitTest(PusatBerkasBase):
    """Task 3.5: halaman Kelengkapan Dokumen Unit Poli Bedah."""

    def _induk(self, nama='dok.pdf', status='VALID', **kw):
        kw.setdefault('kelompok', 'SOP')
        return EvidenceFile.objects.create(file_name=nama, status=status, **kw)

    def _status(self):
        return {b['kode']: b for b in pbr.status_kelengkapan()}

    def _tautkan(self, user, kategori, berkas_id, aksi='tautkan'):
        return self.masuk(user).post(
            reverse('akreditasi:pusat_berkas_kelengkapan_tautkan'),
            {'kategori': kategori, 'berkas_id': berkas_id, 'aksi': aksi})

    def test_tanpa_tautan_semua_kategori_belum(self):
        hasil = pbr.status_kelengkapan()
        self.assertEqual(len(hasil), 4)
        self.assertEqual({b['status'] for b in hasil}, {'BELUM'})
        self.assertTrue(all(b['berkas'] == [] for b in hasil))

    def _konfirmasi(self, f):
        r = self.masuk(self.admin).post(
            reverse('akreditasi:pusat_berkas_sunting', args=[f.pk]),
            {'aksi': 'konfirmasi', 'nomor_dokumen': '1/I/2026'})
        self.assertEqual(r.status_code, 302)

    def test_berkas_dikonfirmasi_lewat_sunting_menghasilkan_ada(self):
        f = self._induk(status='DRAFT', status_metadata='PERLU_KONFIRMASI')
        pbr.tautkan_kelengkapan('POLI-BEDAH', 'KREDENSIAL', f, self.admin)
        self.assertEqual(self._status()['KREDENSIAL']['status'], 'DRAF')
        self._konfirmasi(f)
        self.assertEqual(self._status()['KREDENSIAL']['status'], 'ADA')

    def test_perlu_konfirmasi_menghasilkan_draf(self):
        f = self._induk(status='DRAFT', status_metadata='PERLU_KONFIRMASI')
        pbr.tautkan_kelengkapan('POLI-BEDAH', 'KREDENSIAL', f, self.admin)
        self.assertEqual(self._status()['KREDENSIAL']['status'], 'DRAF')

    def test_review_tanpa_konfirmasi_menghasilkan_draf(self):
        f = self._induk(status='REVIEW', status_metadata='PERLU_KONFIRMASI')
        pbr.tautkan_kelengkapan('POLI-BEDAH', 'KREDENSIAL', f, self.admin)
        self.assertEqual(self._status()['KREDENSIAL']['status'], 'DRAF')

    def test_valid_walau_perlu_konfirmasi_menghasilkan_ada(self):
        f = self._induk(status='VALID', status_metadata='PERLU_KONFIRMASI')
        pbr.tautkan_kelengkapan('POLI-BEDAH', 'KREDENSIAL', f, self.admin)
        self.assertEqual(self._status()['KREDENSIAL']['status'], 'ADA')

    def test_satu_draf_satu_dikonfirmasi_menghasilkan_ada(self):
        a = self._induk('a.pdf', 'DRAFT', status_metadata='PERLU_KONFIRMASI')
        b = self._induk('b.pdf', 'DRAFT', status_metadata='PERLU_KONFIRMASI')
        pbr.tautkan_kelengkapan('POLI-BEDAH', 'KREDENSIAL', a, self.admin)
        pbr.tautkan_kelengkapan('POLI-BEDAH', 'KREDENSIAL', b, self.admin)
        self._konfirmasi(b)
        self.assertEqual(self._status()['KREDENSIAL']['status'], 'ADA')

    def test_halaman_memuat_baris_bantuan_status(self):
        r = self.masuk(self.admin).get(reverse('akreditasi:pusat_berkas_kelengkapan'))
        self.assertContains(
            r, 'Ada: berkas tertaut sudah dikonfirmasi lewat Sunting. Draf: berkas tertaut '
               'belum dikonfirmasi. Belum: belum ada berkas tertaut.')

    def test_lepas_tautan_yang_tidak_ada_menampilkan_info_bukan_sukses(self):
        f = self._induk()
        r = self._tautkan(self.admin, 'KREDENSIAL', f.pk, aksi='lepas')
        pesan = [(m.level_tag, str(m)) for m in get_messages(r.wsgi_request)]
        self.assertEqual(pesan, [('info', 'Tidak ada tautan untuk dilepas.')])

    def test_lepas_tautan_yang_ada_menampilkan_sukses(self):
        f = self._induk()
        self._tautkan(self.admin, 'KREDENSIAL', f.pk)
        r = self._tautkan(self.admin, 'KREDENSIAL', f.pk, aksi='lepas')
        pesan = [(m.level_tag, str(m)) for m in get_messages(r.wsgi_request)]
        self.assertEqual(pesan[-1], ('success', 'Tautan dilepas.'))

    def test_berkas_draft_menghasilkan_draf(self):
        pbr.tautkan_kelengkapan('POLI-BEDAH', 'KREDENSIAL', self._induk(status='DRAFT'), self.admin)
        hasil = self._status()
        self.assertEqual(hasil['KREDENSIAL']['status'], 'DRAF')
        self.assertEqual(hasil['FORMULIR_RM']['status'], 'BELUM')

    def test_berkas_valid_menghasilkan_ada(self):
        pbr.tautkan_kelengkapan('POLI-BEDAH', 'FORMULIR_RM', self._induk(), self.admin)
        self.assertEqual(self._status()['FORMULIR_RM']['status'], 'ADA')

    def test_campuran_draft_dan_valid_menghasilkan_ada(self):
        pbr.tautkan_kelengkapan('POLI-BEDAH', 'LOGBOOK_INVENTARIS', self._induk('a.pdf', 'DRAFT'), self.admin)
        pbr.tautkan_kelengkapan('POLI-BEDAH', 'LOGBOOK_INVENTARIS', self._induk('b.pdf', 'VALID'), self.admin)
        hasil = self._status()['LOGBOOK_INVENTARIS']
        self.assertEqual(hasil['status'], 'ADA')
        self.assertEqual(len(hasil['berkas']), 2)

    def test_label_dan_contoh_isi_persis_docx(self):
        hasil = {b['kode']: b for b in pbr.status_kelengkapan()}
        self.assertEqual(hasil['KREDENSIAL']['label'], 'Dokumen Kredensial & Legalitas SDM')
        self.assertIn('Bukti STR, SIP, SPK, dan RKK aktif', hasil['KREDENSIAL']['contoh'])
        self.assertEqual(
            [b['label'] for b in pbr.status_kelengkapan()],
            [lbl for _k, lbl in TautanKelengkapanUnit.KATEGORI_CHOICES])
        self.assertEqual(
            pbr.KATEGORI_KELENGKAPAN[3]['contoh'],
            'Rekap indikator mutu unit (misalnya waktu tunggu rawat jalan, kepatuhan identifikasi, '
            'kepatuhan informed consent atau site marking), laporan insiden keselamatan pasien, '
            'dan evaluasi kepatuhan SPO.')

    def test_hanya_pengelola_dapat_menautkan(self):
        f = self._induk()
        self.assertEqual(self._tautkan(self.staf, 'KREDENSIAL', f.pk).status_code, 403)
        self.assertEqual(TautanKelengkapanUnit.objects.count(), 0)
        url = reverse('akreditasi:pusat_berkas_kelengkapan')
        self.assertEqual(self.masuk(self.staf).get(url).status_code, 200)
        self.assertEqual(self.masuk(self.tanpa_profil).get(url).status_code, 403)
        r = self._tautkan(self.admin, 'KREDENSIAL', f.pk)
        self.assertEqual(r.status_code, 302)
        self.assertEqual(TautanKelengkapanUnit.objects.count(), 1)
        self.assertEqual(self.masuk(self.admin).get(
            reverse('akreditasi:pusat_berkas_kelengkapan_tautkan')).status_code, 405)

    def test_tautan_ke_berkas_ep_salinan_ditolak(self):
        salinan = self._induk(requirement=self.req)
        self.assertEqual(self._tautkan(self.admin, 'KREDENSIAL', salinan.pk).status_code, 404)
        self.assertEqual(TautanKelengkapanUnit.objects.count(), 0)
        self.assertEqual(self._tautkan(self.admin, 'NGAWUR', self._induk().pk).status_code, 404)

    def test_tautan_ganda_tidak_digandakan(self):
        f = self._induk()
        _t, baru = pbr.tautkan_kelengkapan('POLI-BEDAH', 'KREDENSIAL', f, self.admin)
        _t, baru2 = pbr.tautkan_kelengkapan('POLI-BEDAH', 'KREDENSIAL', f, self.admin)
        self.assertTrue(baru)
        self.assertFalse(baru2)
        self.assertEqual(TautanKelengkapanUnit.objects.count(), 1)

    def test_lepas_tautan_mengembalikan_belum(self):
        f = self._induk()
        self._tautkan(self.admin, 'KREDENSIAL', f.pk)
        self._tautkan(self.admin, 'KREDENSIAL', f.pk, aksi='lepas')
        self.assertEqual(self._status()['KREDENSIAL']['status'], 'BELUM')
        self.assertTrue(EvidenceFile.objects.filter(pk=f.pk).exists())

    def test_halaman_menampilkan_tiga_status_dengan_lencana(self):
        pbr.tautkan_kelengkapan('POLI-BEDAH', 'KREDENSIAL', self._induk('sk.pdf', 'VALID'), self.admin)
        pbr.tautkan_kelengkapan('POLI-BEDAH', 'FORMULIR_RM', self._induk('form.pdf', 'DRAFT'), self.admin)
        r = self.masuk(self.admin).get(reverse('akreditasi:pusat_berkas_kelengkapan'))
        self.assertContains(r, 'badge-status-ada', count=1)
        self.assertContains(r, 'badge-status-draf', count=1)
        self.assertContains(r, 'badge-status-belum', count=2)
        self.assertContains(r, 'Dokumen Kredensial &amp; Legalitas SDM')
        self.assertContains(r, 'sk.pdf')
        self.assertContains(r, 'name="aksi" value="tautkan"', count=4)
        r2 = self.masuk(self.staf).get(reverse('akreditasi:pusat_berkas_kelengkapan'))
        self.assertNotContains(r2, 'name="aksi"')


class UsulanEpTest(PusatBerkasBase):
    """Task 3.6: usulan EP setelah unggah. Hanya lewat POST; tautan hanya
    setelah konfirmasi lewat POST req_id yang sudah ada."""

    def setUp(self):
        super().setUp()
        from akreditasi import ep_sync
        ep_sync.clear_ep_index()
        self.addCleanup(ep_sync.clear_ep_index)
        # EP dengan kata langka agar tidak kalah oleh katalog seed.
        self.ep = StandardItem.objects.create(
            category=self.ep.category, sub_standard='TKRS 1', sub_title='Kriopreservasi',
            code='TKRS-PB-U1',
            description='Rumah sakit menetapkan kebijakan kriopreservasi zigot xenotransplantasi.')
        self.req = EvidenceReq.objects.create(
            standard_item=self.ep, category_type='R', title='SK Direktur uji')
        self.induk = EvidenceFile.objects.create(
            file_name='Kebijakan Kriopreservasi Zigot Xenotransplantasi.pdf', kelompok='REGULASI',
            sumber_regulasi='INTERNAL', status='DRAFT')
        self.url = reverse('akreditasi:pusat_berkas_tautan', args=[self.induk.pk])

    def _usul(self, user=None):
        return self.masuk(user or self.admin).post(self.url, {'aksi': 'usulkan'})

    def test_usulan_leksikal_saat_ai_mati(self):
        hasil = pb.usulkan_ep(self.induk, self.admin)
        self.assertTrue(hasil)
        self.assertIn(self.ep.code, [h['code'] for h in hasil])
        for h in hasil:
            self.assertEqual(h['sumber'], 'LEXICAL')
            self.assertIsInstance(h['skor'], float)
            self.assertTrue(h['alasan'])
        self.assertEqual(EvidenceFile.objects.filter(induk=self.induk).count(), 0)

    def test_usulan_memakai_ai_bila_menyala_dan_tetap_leksikal_saat_gagal(self):
        from unittest.mock import patch
        ai = {'success': True, 'ai_terpakai': True, 'error': None, 'data': {
            'sumber': 'AI', 'rekomendasi': [
                {'ep_code': self.ep.code, 'confidence': 0.8, 'alasan': 'Isi dokumen sejalan.'},
                {'ep_code': 'KODE-TIDAK-ADA', 'confidence': 0.9, 'alasan': 'palsu'},
            ]}}
        with patch('akreditasi.ai_service.generate_ep_rekomendasi', return_value=ai) as m:
            hasil = pb.usulkan_ep(self.induk, self.admin)
        self.assertEqual(m.call_count, 1)
        self.assertEqual([h['code'] for h in hasil], [self.ep.code])
        self.assertEqual(hasil[0]['sumber'], 'AI')
        self.assertEqual(hasil[0]['skor'], 0.8)
        self.assertEqual(hasil[0]['alasan'], 'Isi dokumen sejalan.')
        self.assertEqual(hasil[0]['ep'], self.ep)
        # Layanan AI melempar galat: tetap leksikal, tidak pecah.
        with patch('akreditasi.ai_service.generate_ep_rekomendasi', side_effect=RuntimeError('mati')):
            hasil = pb.usulkan_ep(self.induk, self.admin)
        self.assertIn(self.ep.code, [h['code'] for h in hasil])
        self.assertEqual({h['sumber'] for h in hasil}, {'LEXICAL'})

    def test_galat_ai_dicatat_di_log_dan_usulan_tetap_leksikal(self):
        from unittest.mock import patch
        with patch('akreditasi.ai_service.generate_ep_rekomendasi', side_effect=RuntimeError('mati')):
            with self.assertLogs('akreditasi.pusat_berkas', level='ERROR') as cm:
                hasil = pb.usulkan_ep(self.induk, self.admin)
        self.assertIn('RuntimeError', '\n'.join(cm.output))
        self.assertTrue(hasil)
        self.assertEqual({h['sumber'] for h in hasil}, {'LEXICAL'})

    def _ep_peringkat_bawah(self):
        from akreditasi import ep_sync
        for i in range(9):
            StandardItem.objects.create(
                category=self.ep.category, sub_standard='TKRS 1', code=f'TKRS-PB-X{i}',
                sub_title='Kriopreservasi', description=(
                    'Kebijakan kriopreservasi zigot xenotransplantasi '
                    + 'tambahan ' * i))
        ep_sync.clear_ep_index()
        ind = pb._indikator_pengganti(self.induk)
        urut = [k['code'] for k in ep_sync.lexical_top(ind, 50)]
        self.assertGreater(len(urut), 6)
        return urut[7]

    def test_cakupan_disaring_sebelum_dipangkas_ke_lima(self):
        target = self._ep_peringkat_bawah()
        hasil = pb.usulkan_ep(self.induk, self.admin,
                              boleh=lambda ep: ep.code == target)
        self.assertEqual([h['code'] for h in hasil], [target])

    def test_view_menampilkan_ep_dalam_cakupan_yang_peringkatnya_di_bawah_lima(self):
        from unittest.mock import patch
        target = self._ep_peringkat_bawah()
        with patch('akreditasi.pusat_berkas_views._can_modify_ep',
                   side_effect=lambda user, ep: ep.code == target):
            r = self._usul()
        self.assertContains(r, target)

    def test_get_usulan_tidak_membuat_tautan_tidak_memanggil_ai_dan_tidak_mencatat(self):
        from unittest.mock import patch
        from akreditasi.models import AuditLog
        sebelum = AuditLog.objects.count()
        with patch('akreditasi.ai_service.generate_ep_rekomendasi') as m:
            r = self.masuk(self.admin).get(self.url, {'usulan': '1', 'aksi': 'usulkan'})
        self.assertEqual(r.status_code, 200)
        m.assert_not_called()
        self.assertEqual(EvidenceFile.objects.filter(induk=self.induk).count(), 0)
        self.assertEqual(AuditLog.objects.count(), sebelum)
        self.assertNotContains(r, self.ep.code)

    def test_post_usulan_menampilkan_ep_skor_dan_tombol_tautkan_tanpa_membuat_tautan(self):
        r = self._usul()
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, self.ep.code)
        self.assertContains(r, 'SK Direktur uji')
        self.assertContains(r, f'name="req_id" value="{self.req.pk}"')
        self.assertContains(r, 'Tautkan')
        self.assertContains(r, 'Kecocokan kata')
        self.assertEqual(EvidenceFile.objects.filter(induk=self.induk).count(), 0)

    def test_usulan_hanya_ep_dalam_cakupan_unit_pengguna(self):
        from unittest.mock import patch
        with patch('akreditasi.pusat_berkas_views._can_modify_ep', return_value=False):
            r = self._usul()
        self.assertEqual(r.status_code, 200)
        self.assertNotContains(r, self.ep.code)
        self.assertContains(r, 'Tidak ada usulan EP')

    def test_pengguna_non_pengelola_tidak_dapat_meminta_usulan(self):
        self.assertEqual(self._usul(self.staf).status_code, 403)
        self.assertEqual(self._usul(self.tanpa_profil).status_code, 403)

    def test_usulan_ai_dicatat_di_audit_hanya_lewat_post(self):
        from akreditasi.models import AuditLog
        sebelum = AuditLog.objects.filter(model_name='EvidenceFile', detail__icontains='usulan').count()
        self._usul()
        sesudah = AuditLog.objects.filter(model_name='EvidenceFile', detail__icontains='usulan').count()
        self.assertEqual(sesudah, sebelum + 1)

    def test_tautan_baru_hanya_setelah_post_konfirmasi(self):
        self._usul()
        self.assertEqual(EvidenceFile.objects.filter(induk=self.induk).count(), 0)
        r = self.masuk(self.admin).post(self.url, {'req_id': self.req.pk})
        self.assertEqual(r.status_code, 302)
        salinan = EvidenceFile.objects.filter(induk=self.induk)
        self.assertEqual(salinan.count(), 1)
        self.assertEqual(salinan.get().requirement, self.req)

    def test_berkas_tanpa_teks_tetap_diusulkan_dari_nama(self):
        kosong = EvidenceFile.objects.create(
            file_name='Kriopreservasi Zigot Xenotransplantasi.docx', kelompok='SOP', status='DRAFT')
        hasil = pb.usulkan_ep(kosong, self.admin)
        self.assertIn(self.ep.code, [h['code'] for h in hasil])

    def test_unggahan_pdf_rusak_tetap_tersimpan_dan_usulan_tidak_galat(self):
        r = self.unggah([berkas('Regulasi Rusak.pdf', isi=b'%PDF-1.4 bukan pdf sungguhan')])
        self.assertEqual(r.status_code, 200)
        f = EvidenceFile.objects.get(file_name='Regulasi Rusak.pdf')
        self.assertEqual(f.nomor_dokumen, '')
        r2 = self.masuk(self.admin).post(
            reverse('akreditasi:pusat_berkas_tautan', args=[f.pk]), {'aksi': 'usulkan'})
        self.assertEqual(r2.status_code, 200)
        self.assertEqual(EvidenceFile.objects.filter(induk=f).count(), 0)

    def test_tombol_usulkan_ep_ada_di_halaman_tautan_dan_daftar_sebagai_form_post(self):
        r = self.masuk(self.admin).get(self.url)
        self.assertContains(r, 'name="aksi" value="usulkan"')
        self.assertContains(r, 'Usulkan EP')
        daftar = self.masuk(self.admin).get(reverse('akreditasi:pusat_berkas') + '?tab=REGULASI_INTERNAL')
        self.assertContains(daftar, 'name="aksi" value="usulkan"')


class AdminTautanRegulasiTest(TestCase):
    """Temuan 3: admin tautan regulasi; URL isian admin dianggap terverifikasi."""

    @classmethod
    def setUpTestData(cls):
        from django.contrib.auth.models import User
        cls.su = User.objects.create_superuser('su_reg', 'su@rs.id', 'pass123')

    def setUp(self):
        self.client.force_login(self.su)
        self.t = TautanRegulasiEksternal.objects.create(
            nomor='HK.01.07/MENKES/1596/2024', judul='KMK 1596', url='',
            keterangan=pbr.KETERANGAN_BELUM, urutan=4)

    def _simpan(self, **data):
        isi = {'judul': 'KMK 1596', 'nomor': self.t.nomor, 'url': '', 'status': 'BERLAKU',
               'pengganti': '', 'keterangan': self.t.keterangan, 'urutan': 4}
        isi.update(data)
        url = reverse('admin:akreditasi_tautanregulasieksternal_change', args=[self.t.pk])
        r = self.client.post(url, isi)
        self.assertEqual(r.status_code, 302, getattr(r, 'context', None) and r.context['adminform'].errors)
        self.t.refresh_from_db()

    def test_changelist_dapat_dibuka(self):
        r = self.client.get(reverse('admin:akreditasi_tautanregulasieksternal_changelist'))
        self.assertEqual(r.status_code, 200)

    def test_mengisi_url_mengosongkan_catatan_belum_diverifikasi(self):
        self._simpan(url='https://contoh.invalid/k')
        self.assertEqual((self.t.url, self.t.keterangan), ('https://contoh.invalid/k', ''))

    def test_mengosongkan_url_mengembalikan_catatan(self):
        self.t.url = 'https://contoh.invalid/k'
        self.t.keterangan = ''
        self.t.save()
        self._simpan(url='', keterangan='')
        self.assertEqual((self.t.url, self.t.keterangan), ('', pbr.KETERANGAN_BELUM))

    def test_seed_ulang_gagal_tidak_menghapus_url_isian_admin(self):
        self._simpan(url='https://contoh.invalid/k')
        pbr.seed_tautan_regulasi(ambil=ambil_palsu({}))
        self.t.refresh_from_db()
        self.assertEqual((self.t.url, self.t.keterangan), ('https://contoh.invalid/k', ''))
