import json
import re
from unittest import mock

from django.contrib.auth.models import User
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from akreditasi.proker_models import DataUnitTahunan
from akreditasi.tests_utils import make_unit, make_user

TT_CATATAN = 'Riwayat jumlah tempat tidur tidak disimpan'


def _angka(nilai, alasan=''):
    return {'nilai': nilai, 'alasan': alasan}


def _baris(sampai, **ubah):
    baris = {
        'tt': 10, 'bor': _angka(70.5), 'avlos': _angka(7.0), 'toi': _angka(2.0),
        'bto': _angka(3.5), 'volume_kunjungan': 12, 'sampai': sampai,
    }
    baris.update(ubah)
    return baris


def _setahun(tahun):
    return [_baris(f'{tahun}-{b:02d}-{28 if b == 2 else 30 if b in (4, 6, 9, 11) else 31}')
            for b in range(1, 13)]


def _belum_berjalan():
    kosong = _angka(None, 'Periode belum berjalan')
    return _baris(None, bor=kosong, avlos=kosong, toi=kosong, bto=kosong, volume_kunjungan=0)


class DasborKapasitasTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.unit = make_unit('DSB-A', 'Bangsal Dasbor A', level=4)
        cls.lain = make_unit('DSB-B', 'Bangsal Dasbor B', level=4)
        cls.kepala = make_user('d36_kepala', 'KEPALA_UNIT', unit=cls.unit)
        cls.staf = make_user('d36_staf', 'STAF_NAKES', unit=cls.unit)
        cls.tanpa_unit = make_user('d36_tanpa', 'STAF_NAKES')
        cls.super = User.objects.create_superuser('d36_super', 'd36@rs.test', 'x')
        cls.tahun = timezone.localdate().year - 1

    def url(self, unit=None, tahun=None):
        url = reverse('akreditasi:proker_kapasitas')
        if unit is None:
            return url
        return f'{url}?unit={unit.pk}&tahun={tahun or self.tahun}'

    def url_segarkan(self, unit):
        return reverse('akreditasi:proker_kapasitas_segarkan', args=[unit.pk])

    def buat_data(self, bulanan=None, tahunan=None, **otomatis):
        kapasitas = {
            'tahunan': tahunan or _baris(f'{self.tahun}-12-31'),
            'bulanan': _setahun(self.tahun) if bulanan is None else bulanan,
        }
        return DataUnitTahunan.objects.create(
            unit=self.unit, tahun=self.tahun, disegarkan_at=timezone.now(),
            otomatis=otomatis or {'kapasitas': kapasitas})

    def buka(self, user=None, url=None):
        self.client.force_login(user or self.kepala)
        return self.client.get(url or self.url(self.unit))

    def grafik(self, resp):
        cocok = re.search(
            r'<script id="data-grafik-kapasitas" type="application/json">(.*?)</script>',
            resp.content.decode(), re.S)
        return json.loads(cocok.group(1))

    def tabel(self, resp, kunci):
        cocok = re.search(rf'<table[^>]*data-tabel="{kunci}".*?</table>',
                          resp.content.decode(), re.S)
        return re.findall(r'<tr data-bulan="\d+".*?</tr>', cocok.group(0), re.S)

    # -- akses

    def test_unit_lain_403(self):
        self.assertEqual(self.buka(url=self.url(self.lain)).status_code, 403)

    def test_unit_tidak_dikenal_atau_bukan_angka_404(self):
        for nilai in ('999999', 'abc', '-1', '9' * 40):
            resp = self.buka(url=reverse('akreditasi:proker_kapasitas') + f'?unit={nilai}')
            self.assertEqual(resp.status_code, 404, nilai)

    def test_bawaan_unit_profil_dan_tahun_berjalan(self):
        resp = self.buka(url=self.url())
        self.assertEqual(resp.context['unit'], self.unit)
        self.assertEqual(resp.context['tahun'], timezone.localdate().year)
        self.assertEqual(list(resp.context['daftar_unit']), [self.unit])

    def test_tahun_di_luar_rentang_memakai_bawaan(self):
        for nilai in ('2019', str(timezone.localdate().year + 1), 'abc'):
            resp = self.buka(url=reverse('akreditasi:proker_kapasitas') + f'?tahun={nilai}')
            self.assertEqual(resp.context['tahun'], timezone.localdate().year, nilai)

    def test_pengguna_tanpa_unit_tidak_500(self):
        for user in (self.tanpa_unit, self.super):
            resp = self.buka(user, self.url())
            self.assertContains(resp, 'data-pilih-unit')
            self.assertNotContains(resp, '<canvas')

    # -- data tersimpan

    def test_get_tidak_membuat_baris(self):
        with mock.patch('akreditasi.proker_services.data_unit.kapasitas_unit') as hitung:
            self.assertEqual(self.buka().status_code, 200)
        hitung.assert_not_called()
        self.assertEqual(DataUnitTahunan.objects.count(), 0)

    def test_belum_disegarkan_menampilkan_ajakan(self):
        DataUnitTahunan.objects.create(unit=self.unit, tahun=self.tahun)
        resp = self.buka()
        self.assertContains(resp, 'data-belum-tersedia')
        self.assertContains(resp, 'Segarkan data')
        self.assertNotContains(resp, '<canvas')

    def test_bentuk_lama_dihitung_tidak_tersedia(self):
        tanpa_sampai = _setahun(self.tahun)
        del tanpa_sampai[3]['sampai']
        bentuk = (
            {'kapasitas': {'tahunan': {'tt': 3}}},
            {'kapasitas': {'bulanan': _setahun(self.tahun)[:11]}},
            {'kapasitas': {'bulanan': tanpa_sampai}},
            {'kapasitas': {'bulanan': [None] * 12, 'tahunan': 'x'}},
            {'kapasitas': []},
            {'sdm': {}},
        )
        data = DataUnitTahunan.objects.create(
            unit=self.unit, tahun=self.tahun, disegarkan_at=timezone.now())
        for otomatis in bentuk:
            data.otomatis = otomatis
            data.save()
            resp = self.buka()
            self.assertContains(resp, 'data-belum-tersedia')
            self.assertNotContains(resp, '<canvas')

    def test_waktu_penyegaran_dan_enam_grafik_bertabel(self):
        data = self.buat_data()
        resp = self.buka()
        self.assertContains(
            resp, timezone.localtime(data.disegarkan_at).strftime('%d/%m/%Y %H:%M'))
        self.assertContains(resp, '<canvas', count=6)
        self.assertEqual(resp.content.decode().count('role="img"'), 6)
        for kunci in ('tt', 'bor', 'avlos', 'toi', 'bto', 'volume_kunjungan'):
            self.assertEqual(len(self.tabel(resp, kunci)), 12, kunci)
        for teks in ('Pita Depkes 60-85%', 'Pita Depkes 6-9 hari', 'Pita Depkes 1-3 hari',
                     TT_CATATAN):
            self.assertContains(resp, teks)
        data_grafik = self.grafik(resp)
        self.assertEqual(data_grafik['label'], [
            'Jan', 'Feb', 'Mar', 'Apr', 'Mei', 'Jun', 'Jul', 'Agu', 'Sep', 'Okt', 'Nov', 'Des'])
        pita = {g['kunci']: g['pita'] for g in data_grafik['grafik']}
        self.assertEqual(pita, {
            'tt': None, 'bor': [60, 85], 'avlos': [6, 9], 'toi': [1, 3], 'bto': None,
            'volume_kunjungan': None})

    def test_nilai_none_tampil_tidak_tersedia_bukan_0(self):
        bulanan = _setahun(self.tahun)
        bulanan[1]['avlos'] = _angka(None, 'Tidak ada pasien keluar pada periode ini')
        self.buat_data(bulanan)
        resp = self.buka()
        februari = self.tabel(resp, 'avlos')[1]
        self.assertIn('Tidak tersedia', februari)
        self.assertIn('Tidak ada pasien keluar pada periode ini', februari)
        self.assertNotRegex(februari, r'>\s*0([,.]0+)?\s*<')
        nilai = self.grafik(resp)['grafik'][2]['nilai']
        self.assertEqual(nilai[:3], [7.0, None, 7.0])

    def test_metrik_tanpa_satu_pun_nilai_tidak_digambar_kosong(self):
        bulanan = _setahun(self.tahun)
        for baris in bulanan:
            baris['bor'] = _angka(None, 'Tidak ada tempat tidur aktif')
            baris['tt'] = 0
        self.buat_data(bulanan)
        resp = self.buka()
        self.assertNotContains(resp, 'data-grafik="bor"')
        self.assertContains(resp, 'data-tanpa-nilai', count=1)
        self.assertContains(resp, 'data-grafik="tt"')  # 0 adalah nilai, bukan kosong
        self.assertEqual(len(self.tabel(resp, 'bor')), 12)

    def test_bulan_belum_berjalan_dan_bulan_berjalan(self):
        bulanan = _setahun(self.tahun)
        bulanan[10] = _baris(f'{self.tahun}-11-15')
        bulanan[11] = _belum_berjalan()
        self.buat_data(bulanan)
        resp = self.buka()
        for kunci, nilai_grafik in zip(
                ('tt', 'bor', 'avlos', 'toi', 'bto', 'volume_kunjungan'),
                self.grafik(resp)['grafik']):
            baris = self.tabel(resp, kunci)
            self.assertIn(f's.d. 15/11/{self.tahun}', baris[10])
            self.assertNotIn('s.d.', baris[9])
            self.assertIn('Belum berjalan', baris[11])
            self.assertNotIn('Tidak tersedia', baris[11])
            self.assertIsNone(nilai_grafik['nilai'][11])
            self.assertIsNotNone(nilai_grafik['nilai'][10])

    def test_badge_di_luar_pita_hanya_bor_avlos_toi(self):
        bulanan = _setahun(self.tahun)
        bulanan[0].update(bor=_angka(95.0), avlos=_angka(2.0), toi=_angka(9.0), bto=_angka(0.1))
        self.buat_data(bulanan)
        resp = self.buka()
        for kunci in ('bor', 'avlos', 'toi'):
            self.assertIn('di luar pita', self.tabel(resp, kunci)[0])
            self.assertNotIn('di luar pita', self.tabel(resp, kunci)[1])
        for kunci in ('tt', 'bto', 'volume_kunjungan'):
            self.assertNotIn('di luar pita', self.tabel(resp, kunci)[0])
        self.assertIn('95,0', self.tabel(resp, 'bor')[0])

    def test_ringkasan_tahunan_memuat_bto_dengan_pita(self):
        self.buat_data()
        ringkas = {m['kunci']: m for m in self.buka().context['ringkasan']}
        self.assertIs(ringkas['bto']['luar_pita'], True)
        self.assertEqual(ringkas['bto']['pita'], '40-50')

    def kepala_ringkasan(self, sampai, tahun):
        DataUnitTahunan.objects.create(
            unit=self.unit, tahun=tahun, disegarkan_at=timezone.now(),
            otomatis={'kapasitas': {'tahunan': _baris(sampai), 'bulanan': _setahun(tahun)}})
        html = self.buka(url=self.url(self.unit, tahun)).content.decode()
        return html.split(f'Ringkasan tahun {tahun}')[1].split('data-tabel-ringkasan')[0]

    def test_ringkasan_tahun_berjalan_menyebut_sampai_tanggal(self):
        tahun = self.tahun + 1
        self.assertIn(f's.d. 15/03/{tahun}', self.kepala_ringkasan(f'{tahun}-03-15', tahun))

    def test_ringkasan_setahun_penuh_tanpa_sampai_tanggal(self):
        self.assertNotIn('s.d.', self.kepala_ringkasan(f'{self.tahun}-12-31', self.tahun))

    # -- segarkan

    def test_segarkan_butuh_hak_catat(self):
        self.client.force_login(self.staf)
        resp = self.client.post(self.url_segarkan(self.unit), {'tahun': self.tahun})
        self.assertEqual(resp.status_code, 403)
        self.assertEqual(DataUnitTahunan.objects.count(), 0)
        self.assertNotContains(self.buka(self.staf), 'Segarkan data</button>')

    def test_segarkan_unit_lain_403(self):
        self.client.force_login(self.kepala)
        resp = self.client.post(self.url_segarkan(self.lain), {'tahun': self.tahun})
        self.assertEqual(resp.status_code, 403)
        self.assertEqual(DataUnitTahunan.objects.count(), 0)

    def test_segarkan_menghitung_dan_kembali_ke_dasbor(self):
        self.client.force_login(self.kepala)
        resp = self.client.post(
            self.url_segarkan(self.unit), {'tahun': self.tahun}, follow=True)
        self.assertRedirects(resp, self.url(self.unit))
        self.assertContains(resp, f'Data tahun {self.tahun} berhasil disegarkan.')
        data = DataUnitTahunan.objects.get()
        self.assertEqual((data.unit, data.tahun), (self.unit, self.tahun))
        # Unit tanpa tempat tidur: hanya TT dan volume kunjungan yang punya nilai (0).
        self.assertContains(resp, '<canvas', count=2)

    def test_segarkan_tahun_tidak_sah_400(self):
        self.client.force_login(self.kepala)
        for nilai in ('', 'abc', '2019', str(timezone.localdate().year + 1)):
            resp = self.client.post(self.url_segarkan(self.unit), {'tahun': nilai})
            self.assertEqual(resp.status_code, 400, nilai)
        self.assertEqual(DataUnitTahunan.objects.count(), 0)

    def test_segarkan_hanya_post(self):
        self.client.force_login(self.kepala)
        self.assertEqual(self.client.get(self.url_segarkan(self.unit)).status_code, 405)

    # -- menu

    def test_menu_memuat_dua_tautan(self):
        self.client.force_login(self.staf)
        html = self.client.get(reverse('akreditasi:dashboard')).content.decode()
        menu = html[html.index('aria-labelledby="prokerMenu"'):]
        menu = menu[:menu.index('</ul>')]
        for url, teks in (
                (reverse('akreditasi:proker_kapasitas'), 'TT, BOR, AvLOS, TOI, BTO, Kunjungan'),
                (reverse('akreditasi:indikator_dashboard'), 'Capaian Indikator Mutu')):
            self.assertRegex(menu, rf'href="{url}">{teks}</a>')
