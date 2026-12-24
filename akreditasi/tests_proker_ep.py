"""Tes EP terkait pada masalah: isian kode, kandidat EP_SKOR_0, dan panel warisan (Task 3C.3)."""
from unittest import mock

from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from akreditasi.models import Category, Framework, QualityRecord, StandardItem
from akreditasi.proker_models import MasalahUnit
from akreditasi.proker_services.kandidat import kandidat_masalah
from akreditasi.proker_services.program import warisan
from akreditasi.system_models import SystemConfig
from akreditasi.tests_proker_views_data import DataViewDasar

DESKRIPSI_PANJANG = 'Rumah sakit menetapkan tata kelola ' + 'yang baik ' * 20


class EpDasar(DataViewDasar):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        Framework.objects.update(is_active=False, lifecycle='ARCHIVED')
        cls.katalog = Framework.objects.create(name='Aktif', version='9999')
        cls.katalog_lama = Framework.objects.create(
            name='Lama', version='0001', lifecycle='ARCHIVED', is_active=False)
        cls.pokja = Category.objects.create(framework=cls.katalog, code='UJI', name='Uji')
        cls.pokja_2 = Category.objects.create(framework=cls.katalog, code='UJI2', name='Uji 2')
        cls.pokja_lama = Category.objects.create(framework=cls.katalog_lama, code='UJI', name='Uji')
        cls.ep_a = cls.ep(cls.pokja, 'UJI 1 EP a', DESKRIPSI_PANJANG)
        cls.ep_b = cls.ep(cls.pokja, 'UJI 1 EP b', 'Deskripsi B')
        cls.ep_lama = cls.ep(cls.pokja_lama, 'LAMA 9 EP z', 'Deskripsi lama')
        cls.ganda_1 = cls.ep(cls.pokja, 'GANDA 1 EP a', 'Satu')
        cls.ganda_2 = cls.ep(cls.pokja_2, 'GANDA 1 EP a', 'Dua')

    @staticmethod
    def ep(pokja, kode, deskripsi):
        return StandardItem.objects.create(
            category=pokja, sub_standard='S', sub_title='T', code=kode, description=deskripsi)

    def tambah(self, **kw):
        return self.client.post(
            self.url('proker_masalah_tambah', self.prog_a), self.isian_masalah(**kw))

    def ubah(self, masalah, **kw):
        return self.client.post(
            self.url('proker_masalah_ubah', self.prog_a, masalah.pk), self.isian_masalah(**kw))

    def tertaut(self, masalah):
        return set(masalah.ep_terkait.values_list('pk', flat=True))


class IsianKodeTests(EpDasar):
    def setUp(self):
        self.client.force_login(self.kepala_a)

    def test_dua_kode_tersimpan(self):
        resp = self.tambah(kode_ep='  uji   1 ep A , UJI 1 EP b,, uji 1 ep a,')
        self.assertEqual(resp.status_code, 302)
        self.assertEqual(self.tertaut(MasalahUnit.objects.get()), {self.ep_a.pk, self.ep_b.pk})

    def test_kode_tidak_dikenal_disebut_dan_isian_lain_tetap(self):  # RL-4
        lain = self.masalah(self.prog_a, judul='Tetangga')
        resp = self.tambah(judul='Judul diketik', uraian='Uraian diketik',
                           kode_ep='UJI 1 EP a, XXX 1, YYY 2')
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(MasalahUnit.objects.count(), 1)
        form = resp.context['form_masalah']
        self.assertEqual(len(form.errors['kode_ep']), 1)
        self.assertIn('XXX 1, YYY 2', form.errors['kode_ep'][0])
        self.assertNotIn('UJI 1 EP a', form.errors['kode_ep'][0])
        html = resp.content.decode()
        blok = html.split('data-form-masalah class')[1].split('</form>')[0]
        for teks in ('value="Judul diketik"', 'Uraian diketik', 'value="UJI 1 EP a, XXX 1, YYY 2"',
                     'data-galat="kode_ep"'):
            self.assertIn(teks, blok)
        self.assertFalse(resp.context['daftar_masalah'][0]['form'].is_bound)
        self.assertEqual(resp.context['daftar_masalah'][0]['masalah'], lain)
        # Halaman hasil POST: alamat dikembalikan ke layar agar muat ulang tidak mengirim ulang.
        alamat = reverse('akreditasi:proker_program_layar', args=[self.prog_a.pk])
        self.assertIn(f'data-url-layar="{alamat}?tahap=5"', html)
        self.assertNotIn('history.replaceState', html)  # skripnya di berkas statis

    def test_halaman_ditolak_tautan_panel_menuju_layar_program(self):
        alamat = reverse('akreditasi:proker_program_layar', args=[self.prog_a.pk])
        for resp in (self.tambah(kode_ep='XXX 1'), self.layar(self.prog_a, 5)):
            panel = resp.content.decode().split('data-zona="2a"')[1].split('</aside>')[0]
            self.assertNotIn('href="?', panel)
            self.assertEqual(panel.count(f'href="{alamat}?tahap=5&amp;berkas='), 4)
            self.assertIn(f'<form method="get" action="{alamat}"', panel)

    def test_layar_biasa_tanpa_alamat_pengganti(self):
        self.assertNotIn('data-url-layar', self.layar(self.prog_a, 5).content.decode())

    def test_ubah_tidak_valid_menjaga_isian_dan_form_lain(self):  # RL-4
        m = self.masalah(self.prog_a, judul='Asli')
        self.masalah(self.prog_a, judul='Tetangga')
        resp = self.ubah(m, judul='Diketik ulang', u=6, kode_ep='XXX 1')
        self.assertEqual(resp.status_code, 200)
        m.refresh_from_db()
        self.assertEqual(m.judul, 'Asli')
        daftar = resp.context['daftar_masalah']
        self.assertEqual([d['form'].is_bound for d in daftar], [True, False])
        self.assertEqual(set(daftar[0]['form'].errors), {'u', 'kode_ep'})
        self.assertFalse(resp.context['form_masalah'].is_bound)
        html = resp.content.decode()
        blok = html.split(f'data-form-masalah-ubah="{m.pk}"')[1].split('</form>')[0]
        self.assertIn('value="Diketik ulang"', blok)
        self.assertIn('value="XXX 1"', blok)
        self.assertIn('data-galat="u"', blok)
        self.assertIn(f'<details class="mt-1" data-ubah="{m.pk}" open>', html)

    def test_kode_katalog_lama_ditolak(self):  # RL-4
        resp = self.tambah(judul='Tetap ada', kode_ep='lama 9 ep z')
        self.assertEqual(resp.status_code, 200)
        self.assertFalse(MasalahUnit.objects.exists())
        galat = resp.context['form_masalah'].errors['kode_ep']
        self.assertEqual(len(galat), 1)
        self.assertIn('katalog lama', galat[0])
        self.assertIn('lama 9 ep z', galat[0])
        self.assertEqual(resp.context['form_masalah']['judul'].value(), 'Tetap ada')

    def test_kode_ganda_di_katalog_aktif_ditolak(self):
        resp = self.tambah(kode_ep='GANDA 1 EP a')
        self.assertEqual(resp.status_code, 200)
        self.assertFalse(MasalahUnit.objects.exists())
        galat = resp.context['form_masalah'].errors['kode_ep'][0]
        self.assertIn('lebih dari satu', galat)
        self.assertIn('GANDA 1 EP a', galat)

    def test_ubah_menerima_kode_lama_yang_sudah_tertaut(self):
        m = self.masalah(self.prog_a)
        m.ep_terkait.add(self.ep_lama)
        resp = self.ubah(m, judul='Baru', kode_ep='LAMA 9 EP z, UJI 1 EP b')
        self.assertEqual(resp.status_code, 302)
        self.assertEqual(self.tertaut(m), {self.ep_lama.pk, self.ep_b.pk})

    def test_ubah_masalah_mengosongkan_ep(self):
        m = self.masalah(self.prog_a)
        m.ep_terkait.add(self.ep_a, self.ep_lama)
        html = self.layar(self.prog_a, 5).content.decode()
        self.assertIn('value="LAMA 9 EP z, UJI 1 EP a"', html)
        self.assertEqual(self.ubah(m, kode_ep='').status_code, 302)
        self.assertEqual(self.tertaut(m), set())

    def test_gagal_menautkan_membatalkan_simpan_masalah(self):
        with mock.patch('akreditasi.proker_forms.MasalahForm._save_m2m',
                        side_effect=RuntimeError('putus')):
            with self.assertRaises(RuntimeError):
                self.tambah(kode_ep='UJI 1 EP a')
        self.assertFalse(MasalahUnit.objects.exists())


class LayarTests(EpDasar):
    def test_daftar_masalah_menampilkan_kode_dengan_deskripsi(self):
        self.masalah(self.prog_a).ep_terkait.add(self.ep_b)
        self.client.force_login(self.kepala_a)
        html = self.layar(self.prog_a, 5).content.decode()
        self.assertIn('<span class="me-2" title="Deskripsi B">UJI 1 EP b</span>', html)

    def test_datalist_sekali_hanya_katalog_aktif_dan_hanya_penulis(self):
        self.masalah(self.prog_a)
        self.client.force_login(self.kepala_a)
        html = self.layar(self.prog_a, 5).content.decode()
        self.assertEqual(html.count('<datalist id="daftar-kode-ep"'), 1)
        self.assertEqual(html.count('list="daftar-kode-ep"'), 2)
        isi = html.split('<datalist id="daftar-kode-ep">')[1].split('</datalist>')[0]
        self.assertIn('value="UJI 1 EP b"', isi)
        self.assertNotIn('LAMA 9', isi)
        self.assertNotIn(DESKRIPSI_PANJANG, isi)
        self.assertIn(f'label="{DESKRIPSI_PANJANG[:79]}…"', isi)
        self.assertNotIn('<datalist', self.layar(self.prog_a, 4).content.decode())
        self.client.force_login(self.staf_a)
        self.assertNotIn('<datalist', self.layar(self.prog_a, 5).content.decode())

    def test_katalog_aktif_dibaca_sekali_dan_kueri_tidak_per_masalah(self):
        self.client.force_login(self.kepala_a)
        with mock.patch.object(Framework, 'active', wraps=Framework.active) as aktif:
            self.layar(self.prog_a, 5)  # sidebar boleh ikut memanggilnya sekali di sini
            aktif.reset_mock()
            self.layar(self.prog_a, 5)
            self.assertEqual(aktif.call_count, 1)
            aktif.reset_mock()
            self.tambah(kode_ep='XXX 1')
            self.assertEqual(aktif.call_count, 1)
        self.masalah(self.prog_a, judul='Satu').ep_terkait.add(self.ep_a)
        SystemConfig._solo_cache = None
        SystemConfig.get_solo()  # singgahan 10 detik: jangan sampai terhitung
        with CaptureQueriesContext(connection) as satu:
            self.layar(self.prog_a, 5)
        for i in range(3):
            self.masalah(self.prog_a, judul=f'M{i}').ep_terkait.add(self.ep_b)
        SystemConfig._solo_cache = None
        SystemConfig.get_solo()  # singgahan 10 detik: jangan sampai terhitung
        with CaptureQueriesContext(connection) as empat:
            self.layar(self.prog_a, 5)
        kueri_ep = [[q for q in k.captured_queries if 'akreditasi_standarditem' in q['sql']]
                    for k in (satu, empat)]
        self.assertEqual(len(kueri_ep[0]), len(kueri_ep[1]))


class KandidatEpTests(EpDasar):
    def test_kandidat_ep_langsung_tertaut(self):
        QualityRecord.objects.create(
            standard_item=self.ep_b, unit=self.unit_a, score=0, assessment_state='ASSESSED')
        self.client.force_login(self.kepala_a)
        resp = self.client.post(
            self.url('proker_masalah_jadikan', self.prog_a),
            {'kunci': 'EP_SKOR_0|EP UJI 1 EP b belum terpenuhi', 'ep_id': self.ep_a.pk})
        self.assertEqual(resp.status_code, 302)
        self.assertEqual(self.tertaut(MasalahUnit.objects.get()), {self.ep_b.pk})

    def skor_0_dua_katalog(self):
        """Kode sama di dua katalog; rekaman katalog lama dibuat lebih dulu (pk terkecil)."""
        kembar_lama = self.ep(self.pokja_lama, 'UJI 1 EP b', 'Kembar lama')
        for item in (kembar_lama, self.ep_lama, self.ep_b):
            QualityRecord.objects.create(
                standard_item=item, unit=self.unit_a, score=0, assessment_state='ASSESSED')
        return kembar_lama

    def test_kandidat_ep_hanya_dari_katalog_aktif(self):
        self.skor_0_dua_katalog()
        hasil = [k for k in kandidat_masalah(self.prog_a) if k['jenis'] == 'EP_SKOR_0']
        self.assertEqual([(k['judul'], k['ep_id']) for k in hasil],
                         [('EP UJI 1 EP b belum terpenuhi', self.ep_b.pk)])
        self.client.force_login(self.kepala_a)
        self.client.post(self.url('proker_masalah_jadikan', self.prog_a),
                         {'kunci': 'EP_SKOR_0|EP UJI 1 EP b belum terpenuhi'})
        self.assertEqual(self.tertaut(MasalahUnit.objects.get()), {self.ep_b.pk})

    def test_kandidat_ep_tanpa_katalog_aktif_tetap_seperti_semula(self):
        kembar_lama = self.skor_0_dua_katalog()
        with mock.patch.object(Framework, 'active', return_value=None):
            hasil = [k for k in kandidat_masalah(self.prog_a) if k['jenis'] == 'EP_SKOR_0']
        self.assertEqual({k['ep_id'] for k in hasil},
                         {kembar_lama.pk, self.ep_lama.pk, self.ep_b.pk})


class WarisanEpTests(EpDasar):
    def test_warisan_menggabung_ep_induk_tanpa_ganda(self):
        prog_bidang = self.prog_irin.__class__.objects.create(
            jenis='PRG_BIDANG', unit=self.bidang, tahun=self.tahun, nomor='UJI/BID')
        type(prog_bidang).objects.filter(pk=self.prog_irin.pk).update(induk=prog_bidang)
        type(prog_bidang).objects.filter(pk=self.prog_a.pk).update(induk=self.prog_irin)
        self.prog_a.refresh_from_db()
        self.masalah(self.prog_a).ep_terkait.add(self.ep_b)
        self.masalah(self.prog_irin).ep_terkait.add(self.ep_b, self.ep_lama)
        self.masalah(prog_bidang).ep_terkait.add(self.ep_a)
        self.masalah(self.prog_b).ep_terkait.add(self.ganda_1)  # bukan rantai
        self.assertEqual(
            warisan(self.prog_a)['ep_terkait'], [self.ep_a, self.ep_b])  # katalog lama tidak ikut

        self.client.force_login(self.staf_a)
        html = self.layar(self.prog_a, 4).content.decode()
        aside = html.split('data-zona="2a"')[1].split('</aside>')[0]
        url = reverse('akreditasi:ep_detail', args=[self.ep_a.pk])
        self.assertIn(f'<a href="{url}">UJI 1 EP a</a>', aside)
        self.assertIn(DESKRIPSI_PANJANG[:79] + '…', aside)
        self.assertNotIn(DESKRIPSI_PANJANG, aside)
        self.assertNotIn('GANDA', aside)
        self.assertEqual(self.client.get(url).status_code, 200)
