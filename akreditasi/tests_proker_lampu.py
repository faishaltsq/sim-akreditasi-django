"""Tes lampu lalu lintas bersama (P8): persen pencapaian dan warna."""
from django.test import SimpleTestCase

from akreditasi.proker_services.lampu import lampu, persen_pencapaian


class PersenPencapaianTests(SimpleTestCase):
    def test_arah_min(self):
        self.assertEqual(persen_pencapaian(80, 100, 'MIN'), 80.0)
        self.assertEqual(persen_pencapaian(120, 100, 'MIN'), 120.0)

    def test_arah_max(self):
        self.assertEqual(persen_pencapaian(5, 10, 'MAX'), 100.0)
        self.assertEqual(persen_pencapaian(10, 10, 'MAX'), 100.0)
        self.assertEqual(persen_pencapaian(20, 10, 'MAX'), 50.0)

    def test_target_nol(self):
        self.assertEqual(persen_pencapaian(0, 0, 'MAX'), 100.0)
        self.assertEqual(persen_pencapaian(3, 0, 'MAX'), 0.0)
        self.assertEqual(persen_pencapaian(0, 0, 'MIN'), 100.0)
        self.assertEqual(persen_pencapaian(3, 0, 'MIN'), 100.0)

    def test_tepat_85_persen_tidak_jatuh_karena_galat_float(self):
        self.assertEqual(persen_pencapaian(4.59, 5.4, 'MIN'), 85.0)
        self.assertEqual(persen_pencapaian(5.4, 4.59, 'MAX'), 85.0)
        self.assertEqual(lampu(persen_pencapaian(4.59, 5.4, 'MIN')), 'KUNING')
        self.assertEqual(lampu(persen_pencapaian(5.4, 4.59, 'MAX')), 'KUNING')
        self.assertEqual(lampu(persen_pencapaian(84.99, 100, 'MIN')), 'MERAH')
        self.assertEqual(lampu(persen_pencapaian(99.99, 100, 'MIN')), 'KUNING')

    def test_none(self):
        self.assertIsNone(persen_pencapaian(None, 100, 'MIN'))
        self.assertIsNone(persen_pencapaian(50, None, 'MAX'))


class LampuTests(SimpleTestCase):
    def test_batas(self):
        self.assertEqual(lampu(100), 'HIJAU')
        self.assertEqual(lampu(150), 'HIJAU')
        self.assertEqual(lampu(99.99), 'KUNING')
        self.assertEqual(lampu(85), 'KUNING')
        self.assertEqual(lampu(84.99), 'MERAH')
        self.assertEqual(lampu(0), 'MERAH')
        self.assertIsNone(lampu(None))
