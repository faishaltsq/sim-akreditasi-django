"""Task 1.6: diagram anatomi tubuh utuh Poli Bedah (jenis penanda, sisi, tampilan)."""
import json

from django.test import SimpleTestCase, override_settings
from django.urls import reverse

from pasien.services.igd_assessment_workflow import WorkflowValidation, save_step
from pasien.tests_bedah_step12 import BedahFixture
from pasien.tests_poli_workflow import TEST_STORAGES
from pasien.workflow_schemas import RAJAL_BEDAH_STEPS, RAJAL_JANTUNG_STEPS

BEDAH = 'RAJAL_BEDAH'


def penanda(kind='LESI', side='FRONT', label='Benjolan inguinal kanan', x=0.4, y=0.6):
    return {'side': side, 'x': x, 'y': y, 'label': label, 'kind': kind}


def lapangan(steps):
    return {f.name: f for f in steps[6].fields}['penanda_anatomi']


class ValidasiPenandaBedahTest(SimpleTestCase):
    def bersih(self, nilai, steps=RAJAL_BEDAH_STEPS):
        return lapangan(steps).clean(nilai)

    def test_empat_jenis_bedah_dan_dua_sisi_diterima(self):
        for kind in ('LESI', 'BENJOLAN', 'LUKA', 'SITE_MARKING'):
            for side in ('FRONT', 'BACK'):
                with self.subTest(kind=kind, side=side):
                    nilai, galat = self.bersih([penanda(kind=kind, side=side)])
                    self.assertIsNone(galat)
                    self.assertEqual(len(nilai), 1)

    def test_jenis_kardio_ditolak_pada_bedah(self):
        _, galat = self.bersih([penanda(kind='MURMUR')])
        self.assertIsNotNone(galat)

    def test_sisi_jantung_ditolak_pada_bedah(self):
        _, galat = self.bersih([penanda(side='JANTUNG')])
        self.assertIsNotNone(galat)

    def test_jenis_bedah_ditolak_pada_jantung(self):
        for kind in ('LESI', 'BENJOLAN', 'SITE_MARKING'):
            with self.subTest(kind):
                _, galat = self.bersih([penanda(kind=kind, side='JANTUNG')], RAJAL_JANTUNG_STEPS)
                self.assertIsNotNone(galat)

    def test_jenis_kardio_tetap_diterima_pada_jantung(self):
        _, galat = self.bersih([penanda(kind='MURMUR', side='JANTUNG')], RAJAL_JANTUNG_STEPS)
        self.assertIsNone(galat)

    def test_label_kosong_koordinat_di_luar_rentang_dan_batas_jumlah_ditolak(self):
        self.assertIsNotNone(self.bersih([penanda(label='')])[1])
        self.assertIsNotNone(self.bersih([penanda(x=1.01)])[1])
        self.assertIsNotNone(self.bersih([penanda(y=-0.1)])[1])
        self.assertIsNotNone(self.bersih([penanda()] * 101)[1])
        self.assertIsNone(self.bersih([penanda()] * 100)[1])

    def test_tanpa_penanda_menjadi_daftar_kosong(self):
        self.assertEqual(self.bersih(None), (None, None))


@override_settings(STORAGES=TEST_STORAGES)
class DiagramBedahTampilTest(BedahFixture):
    def buka(self, user, visit):
        self.client.force_login(user)
        return self.client.get(reverse('pasien:poli_workflow', args=[visit.pk]), {'step': 6})

    def test_langkah_6_bedah_memakai_diagram_tubuh_depan_belakang(self):
        resp = self.buka(self.nurse_b, self.visit_b)
        self.assertContains(resp, 'data-poli-anatomy-tab="FRONT"')
        self.assertContains(resp, 'data-poli-anatomy-tab="BACK"')
        self.assertContains(resp, 'tubuh-depan.svg')
        self.assertContains(resp, 'tubuh-belakang.svg')
        self.assertNotContains(resp, 'data-poli-anatomy-tab="JANTUNG"')

    def test_pilihan_jenis_bedah_dan_label_sisi_untuk_pengguna(self):
        resp = self.buka(self.nurse_b, self.visit_b)
        self.assertContains(resp, 'Site marking')
        self.assertContains(resp, 'Benjolan')
        self.assertNotContains(resp, 'Iktus kordis')
        view = next(f for f in resp.context['fields_l1'] if f['name'] == 'penanda_anatomi')
        self.assertEqual(json.loads(view['side_labels'])['FRONT'], 'Tubuh depan')

    def test_jantung_tetap_memakai_diagram_jantung(self):
        resp = self.buka(self.nurse, self.visit)
        self.assertContains(resp, 'data-poli-anatomy-tab="JANTUNG"')
        self.assertNotContains(resp, 'tubuh-depan.svg')

    def test_penanda_bedah_tersimpan_dan_dibaca_kembali(self):
        save_step(self.visit_b.pk, self.nurse_b, 6,
                  {'penanda_anatomi': [penanda(kind='SITE_MARKING', label='Hernia kanan')]}, 0,
                  service_line=BEDAH)
        resp = self.buka(self.nurse_b, self.visit_b)
        self.assertContains(resp, 'Hernia kanan')
        view = next(f for f in resp.context['fields_l1'] if f['name'] == 'penanda_anatomi')
        self.assertEqual(view['rows'][0]['kind_label'], 'Site marking')
        self.assertEqual(view['rows'][0]['side_label'], 'Tubuh depan')

    def test_penanda_kardio_ditolak_saat_menyimpan_langkah_bedah(self):
        with self.assertRaises(WorkflowValidation) as ctx:
            save_step(self.visit_b.pk, self.nurse_b, 6,
                      {'penanda_anatomi': [penanda(kind='MURMUR', side='JANTUNG')]}, 0,
                      service_line=BEDAH)
        self.assertIn('penanda_anatomi', ctx.exception.errors)
