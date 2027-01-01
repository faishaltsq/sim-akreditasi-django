"""Tombol lapis Poli Bedah benar-benar membedakan isi layar."""
import re
from html.parser import HTMLParser

from django.test import override_settings
from django.urls import reverse

from pasien.tests_bedah_step8 import Langkah8Bedah
from pasien.tests_poli_workflow import TEST_STORAGES

KALIMAT_LAMA = 'tidak memiliki isian Lapis 2'
ISIAN_L2_LANGKAH_7 = (
    'status_radiologi_bedah', 'interpretasi_radiologi_bedah', 'status_pa_bedah',
    'interpretasi_pa_bedah', 'nomor_sediaan_pa', 'lokasi_pengambilan_pa',
)
KOSONG = {'area', 'base', 'br', 'col', 'embed', 'hr', 'img', 'input', 'link', 'meta', 'source', 'wbr'}


class PetaLapis(HTMLParser):
    """Untuk tiap isian dan penanda: lapis pembungkusnya dan apakah ia tersembunyi."""

    PENANDA = ('data-poli-cppt', 'data-poli-tindakan', 'data-poli-tindakan-bedah',
               'data-poli-support', 'data-poli-layer2-read', 'data-poli-layer3-read')

    def __init__(self, html):
        super().__init__()
        self.tumpukan = []
        self.letak = {}
        self.induk = {}
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        sendiri = (attrs.get('data-poli-layer'), 'hidden' in attrs)
        rantai = [*(isi for _, isi in self.tumpukan), sendiri]
        hasil = (
            max((int(lapis) for lapis, _ in rantai if lapis), default=1),
            any(tersembunyi for _, tersembunyi in rantai),
        )
        for kunci in (attrs.get('name'), *(p for p in self.PENANDA if p in attrs)):
            if kunci:
                self.letak.setdefault(kunci, hasil)
                self.induk.setdefault(kunci, self.tumpukan[-1][0] if self.tumpukan else '')
        if tag not in KOSONG:
            self.tumpukan.append((tag, sendiri))

    def handle_endtag(self, tag):
        for i in range(len(self.tumpukan) - 1, -1, -1):
            if self.tumpukan[i][0] == tag:
                del self.tumpukan[i:]
                return


@override_settings(POLI_BEDAH_WORKFLOW_ENABLED=True, STORAGES=TEST_STORAGES)
class LapisBedahTest(Langkah8Bedah):
    def buka(self, user, step, lapis=None, visit=None):
        self.client.force_login(user)
        query = {'step': step}
        if lapis is not None:
            query['lapis'] = lapis
        res = self.client.get(
            reverse('pasien:poli_workflow', args=[(visit or self.visit_b).pk]), query)
        self.assertEqual(res.status_code, 200)
        return res

    def peta(self, res):
        return PetaLapis(res.content.decode()).letak

    def mode(self, res):
        return [m['value'] for m in res.context['layer_modes']]

    def test_langkah_7_lapis_1_hanya_catatan(self):
        satu = self.peta(self.buka(self.dpjp_b, 7, '1'))
        self.assertEqual(satu['penunjang_catatan'], (1, False))
        for nama in ISIAN_L2_LANGKAH_7:
            self.assertEqual(satu[nama], (2, True), nama)
        dua = self.peta(self.buka(self.dpjp_b, 7, '12'))
        for nama in ISIAN_L2_LANGKAH_7:
            self.assertEqual(dua[nama], (2, False), nama)

    def test_kalimat_tanpa_isian_lapis_2_hilang_di_langkah_7_sampai_10(self):
        for step in (7, 8, 9, 10):
            with self.subTest(step):
                self.assertNotContains(self.buka(self.dpjp_b, step), KALIMAT_LAMA)

    def test_langkah_8_punya_tiga_mode(self):
        for step in (8, 9):
            with self.subTest(step):
                self.assertEqual(self.mode(self.buka(self.dpjp_b, step)), ['L1', 'L12', 'L123'])
        for lapis, tersembunyi in (('1', True), ('12', True), ('123', False)):
            letak = self.peta(self.buka(self.dpjp_b, 8, lapis))
            for nama in ('klasifikasi_urgensi_bedah', 'indikasi_klasifikasi'):
                self.assertEqual(letak[nama], (3, tersembunyi), f'{nama} {lapis}')

    def test_langkah_7_punya_dua_mode(self):
        for step in (7, 10):
            with self.subTest(step):
                res = self.buka(self.dpjp_b, step)
                self.assertEqual(self.mode(res), ['L1', 'L12'])
                self.assertEqual(res.context['layer_mode'], 'L12')

    def test_jantung_tetap_dua_mode(self):
        for step in (7, 8, 9):
            with self.subTest(step):
                res = self.buka(self.dpjp_user, step, '123', visit=self.visit)
                self.assertEqual(self.mode(res), ['L1', 'L12'])
                self.assertEqual(res.context['layer_mode'], 'L12')
        letak = self.peta(self.buka(self.dpjp_user, 9, '1', visit=self.visit))
        self.assertEqual(letak['data-poli-cppt'], (1, False))
        self.assertEqual(letak['data-poli-support'], (1, False))

    def test_lapis_tak_dikenal_jatuh_ke_bawaan_peran(self):
        gizi = self._account('gizi_bedah_lapis', 'NUTRISIONIS', self.unit_b)
        for user, step, harap in (
            (self.dpjp_b, 7, 'L12'), (self.dpjp_b, 8, 'L123'), (self.dpjp_b, 9, 'L123'),
            (self.nurse_b, 7, 'L1'), (self.nurse_b, 8, 'L12'), (self.nurse_b, 9, 'L123'),
            (gizi, 8, 'L12'), (gizi, 9, 'L123'),
        ):
            for lapis in (None, 'entah'):
                with self.subTest(user=user.username, step=step, lapis=lapis):
                    self.assertEqual(self.buka(user, step, lapis).context['layer_mode'], harap)

    def tautan(self, res):
        """Nilai ``lapis`` pada setiap tautan langkah, per langkah tujuan."""
        hasil = {}
        for nomor, lapis in re.findall(r'href="\?step=(\d+)(?:&amp;lapis=(\w+))?"(?! data-poli-lapis-tetap)', res.content.decode()):
            hasil.setdefault(int(nomor), set()).add(lapis)
        return hasil

    def test_tautan_langkah_membawa_semua_lapis_tujuan(self):
        penuh = self.tautan(self.buka(self.dpjp_b, 7, '12'))
        self.assertEqual(penuh[8], {'L123'})
        self.assertEqual(penuh[9], {'L123'})
        self.assertEqual(penuh[10], {'L12'})
        self.assertEqual(self.tautan(self.buka(self.dpjp_b, 8, '123'))[7], {'L12'})
        self.assertEqual(self.tautan(self.buka(self.dpjp_b, 8, '12'))[9], {'L12'})
        self.assertEqual(self.tautan(self.buka(self.dpjp_b, 7, '1'))[8], {'L1'})
        self.assertContains(self.buka(self.dpjp_b, 7, '12'), 'data-poli-lapis-maks="3"')

    def test_tanpa_pilihan_tautan_memakai_bawaan_langkah_tujuan(self):
        for query in (None, 'entah'):
            tautan = self.tautan(self.buka(self.nurse_b, 7, query))
            self.assertEqual((tautan[8], tautan[9]), ({''}, {''}), query)
        for step, harap in ((8, 'L12'), (9, 'L123')):
            res = self.client.get(
                reverse('pasien:poli_workflow', args=[self.visit_b.pk]) + f'?step={step}')
            self.assertEqual(res.context['layer_mode'], harap, step)

    def test_pilihan_dibawa_tautan_langkah(self):
        self.assertEqual(self.tautan(self.buka(self.nurse_b, 7, '1'))[8], {'L1'})
        self.assertEqual(self.tautan(self.buka(self.nurse_b, 7, '12'))[8], {'L123'})

    def test_redirect_setelah_simpan_mempertahankan_pilihan(self):
        self.client.force_login(self.dpjp_b)
        halaman = reverse('pasien:poli_workflow', args=[self.visit_b.pk])
        for nama, step in (('ibs_simpan', 9), ('poli_penunjang_non_katalog', 7)):
            url = reverse(f'pasien:{nama}', args=[self.visit_b.pk])
            for asal, ekor in (
                (f'?step={step}&lapis=1', '&lapis=1'), (f'?step={step}', ''),
                (f'?step={step}&lapis=%22x', ''),
            ):
                with self.subTest(nama=nama, asal=asal):
                    res = self.client.post(url, {}, HTTP_REFERER=f'http://testserver{halaman}{asal}')
                    self.assertEqual(res['Location'], f'{halaman}?step={step}{ekor}')

    def test_tautan_data_wajib_tidak_ikut_mode(self):
        self.simpan({'klasifikasi_urgensi_bedah': 'KONSERVATIF'})
        body = self.buka(self.dpjp_b, 8, '1').content.decode()
        bagian = body[body.index('data-poli-data-wajib'):]
        bagian = bagian[:bagian.index('</section>')]
        tautan = re.findall(r'<a [^>]*>', bagian)
        self.assertTrue(tautan)
        for tag in tautan:
            self.assertIn('data-poli-lapis-tetap', tag)

    def test_halaman_jantung_tanpa_penanda_lapis_bedah(self):
        res = self.buka(self.dpjp_user, 9, visit=self.visit)
        for penanda in ('data-poli-layer="3"', 'data-poli-lapis-maks', 'data-poli-lapis-tetap',
                        'pj-toggle--bedah'):
            self.assertNotContains(res, penanda)
        self.assertEqual(PetaLapis(res.content.decode()).induk['data-poli-support'], 'aside')
        self.assertContains(self.buka(self.dpjp_b, 9), 'pj-toggle--bedah')

    def test_lapis_123_di_langkah_7_dibaca_12(self):
        self.assertEqual(self.buka(self.nurse_b, 7, '123').context['layer_mode'], 'L12')
        self.assertEqual(self.buka(self.nurse_b, 8, 'L123').context['layer_mode'], 'L123')

    def test_isian_lapis_3_terisi_tampil_ringkas_di_lapis_1(self):
        self.simpan({'klasifikasi_urgensi_bedah': 'KONSERVATIF',
                     'indikasi_klasifikasi': 'Dasar uji ringkasan.'})
        res = self.buka(self.dpjp_b, 8, '1')
        self.assertEqual([r['text'] for r in res.context['layer3_filled']][-1],
                         'Dasar uji ringkasan.')
        self.assertContains(res, 'Lapis 3 sudah terisi')
        letak = self.peta(res)
        self.assertEqual(letak['data-poli-layer3-read'], (1, False))
        self.assertEqual(letak['klasifikasi_urgensi_bedah'], (3, True))
        penuh = self.peta(self.buka(self.dpjp_b, 8, '123'))
        self.assertEqual(penuh['data-poli-layer3-read'], (1, True))

    def test_panel_langkah_9_ikut_lapis(self):
        for lapis, cppt, lain in (('1', True, True), ('12', False, True), ('123', False, False)):
            letak = self.peta(self.buka(self.dpjp_b, 9, lapis))
            with self.subTest(lapis):
                self.assertEqual(letak['data-poli-cppt'], (2, cppt))
                self.assertEqual(letak['data-poli-tindakan-bedah'], (3, lain))
                self.assertEqual(letak['data-poli-support'], (3, lain))
