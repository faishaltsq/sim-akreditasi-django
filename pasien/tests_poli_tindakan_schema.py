"""Tes modul skema Lapis 2 Jenis Tindakan Poli Jantung."""

from django.test import SimpleTestCase

from pasien import poli_tindakan_schema as skema


def _baris_invasif(detail):
    return {
        'kategori': 'INVASIF',
        'subjenis': 'PCI',
        'pelaksana': 'DOKTER',
        'detail': detail,
    }


def _baris_non_invasif(detail):
    return {
        'kategori': 'NON_INVASIF',
        'subjenis': 'EKG_MONITORING',
        'pelaksana': 'PERAWAT',
        'detail': detail,
    }


class SkemaTindakanPoliJantungTests(SimpleTestCase):
    def test_invasif_tanpa_consent_ditolak(self):
        rows = [_baris_invasif({
            'status_pelaksanaan': 'DILAKUKAN_DI_POLI',
            'informed_consent': False,
        })]
        bersih, galat = skema.validasi_rencana_tindakan(rows)
        self.assertEqual(bersih, [])
        self.assertIn(0, galat)
        self.assertEqual(
            galat[0].get('informed_consent'),
            'Tindakan invasif wajib informed consent.',
        )

        rows_tanpa_kunci = [_baris_invasif({
            'status_pelaksanaan': 'DILAKUKAN_DI_POLI',
        })]
        bersih2, galat2 = skema.validasi_rencana_tindakan(rows_tanpa_kunci)
        self.assertEqual(bersih2, [])
        self.assertEqual(
            galat2[0].get('informed_consent'),
            'Tindakan invasif wajib informed consent.',
        )

    def test_invasif_dengan_consent_lolos(self):
        rows = [_baris_invasif({
            'status_pelaksanaan': 'DIJADWALKAN_CATH_LAB',
            'kode_icd9': ' 00.66 ',
            'catatan_risiko': '  Alergi kontras, eGFR 40  ',
            'informed_consent': True,
        })]
        bersih, galat = skema.validasi_rencana_tindakan(rows)
        self.assertEqual(galat, {})
        self.assertEqual(len(bersih), 1)
        self.assertEqual(
            set(bersih[0]),
            {'kategori', 'subjenis', 'pelaksana', 'detail'},
        )
        self.assertEqual(bersih[0]['kategori'], 'INVASIF')
        self.assertEqual(bersih[0]['subjenis'], 'PCI')
        self.assertEqual(bersih[0]['pelaksana'], 'DOKTER')
        detail = bersih[0]['detail']
        self.assertEqual(detail['status_pelaksanaan'], 'DIJADWALKAN_CATH_LAB')
        self.assertEqual(detail['kode_icd9'], '00.66')
        self.assertEqual(detail['catatan_risiko'], 'Alergi kontras, eGFR 40')
        self.assertTrue(detail['informed_consent'])

    def test_subjenis_beda_kategori_ditolak(self):
        rows = [{
            'kategori': 'INVASIF',
            'subjenis': 'IMAGING',
            'pelaksana': 'DOKTER',
            'detail': {
                'status_pelaksanaan': 'DILAKUKAN_DI_POLI',
                'informed_consent': True,
            },
        }]
        bersih, galat = skema.validasi_rencana_tindakan(rows)
        self.assertEqual(bersih, [])
        self.assertIn('subjenis', galat[0])
        self.assertIn('IMAGING', galat[0]['subjenis'])

    def test_kolom_asing_ditolak(self):
        rows = [{
            'kategori': 'RESEP',
            'subjenis': 'TERAPI_KRONIS',
            'pelaksana': 'DOKTER',
            'detail': {
                'tipe_resep': 'RESEP_BARU',
                'obat': 'Bisoprolol 5 mg',
            },
        }]
        bersih, galat = skema.validasi_rencana_tindakan(rows)
        self.assertEqual(bersih, [])
        self.assertIn('obat', galat[0])
        self.assertNotIn('tipe_resep', galat[0])

    def test_non_invasif_butuh_minimal_satu_pemeriksaan(self):
        rows = [_baris_non_invasif({
            'jenis_pemeriksaan': [],
            'status_hasil': 'LANGSUNG_DIBACA',
        })]
        bersih, galat = skema.validasi_rencana_tindakan(rows)
        self.assertEqual(bersih, [])
        self.assertIn('jenis_pemeriksaan', galat[0])

        rows_hilang = [_baris_non_invasif({'status_hasil': 'LANGSUNG_DIBACA'})]
        bersih2, galat2 = skema.validasi_rencana_tindakan(rows_hilang)
        self.assertEqual(bersih2, [])
        self.assertIn('jenis_pemeriksaan', galat2[0])

        rows_sah = [_baris_non_invasif({
            'jenis_pemeriksaan': ['EKG', 'HOLTER'],
            'status_hasil': 'LANGSUNG_DIBACA',
        })]
        bersih3, galat3 = skema.validasi_rencana_tindakan(rows_sah)
        self.assertEqual(galat3, {})
        self.assertEqual(
            bersih3[0]['detail']['jenis_pemeriksaan'],
            ['EKG', 'HOLTER'],
        )

    def test_resep_hanya_tipe_resep(self):
        rows = [{
            'kategori': 'RESEP',
            'subjenis': 'ANTITROMBOTIK',
            'pelaksana': 'DOKTER',
            'detail': {'tipe_resep': 'RESEP_CITO'},
        }]
        bersih, galat = skema.validasi_rencana_tindakan(rows)
        self.assertEqual(galat, {})
        self.assertEqual(bersih[0]['detail'], {'tipe_resep': 'RESEP_CITO'})

        rows_obat = [{
            'kategori': 'RESEP',
            'subjenis': 'ANTITROMBOTIK',
            'pelaksana': 'DOKTER',
            'detail': {
                'tipe_resep': 'RESEP_CITO',
                'obat': 'Aspirin 80 mg',
            },
        }]
        bersih2, galat2 = skema.validasi_rencana_tindakan(rows_obat)
        self.assertEqual(bersih2, [])
        self.assertIn('obat', galat2[0])

    def test_icd9_diperiksa_lewat_callable(self):
        rows = [_baris_invasif({
            'status_pelaksanaan': 'RUJUK_RAWAT_INAP',
            'kode_icd9': '37.22',
            'informed_consent': True,
        })]

        bersih_tidak_ada, galat_tidak_ada = skema.validasi_rencana_tindakan(
            rows, icd9_ada=lambda kode: False,
        )
        self.assertEqual(bersih_tidak_ada, [])
        self.assertIn('kode_icd9', galat_tidak_ada[0])

        bersih_tanpa_cek, galat_tanpa_cek = skema.validasi_rencana_tindakan(rows)
        self.assertEqual(galat_tanpa_cek, {})
        self.assertEqual(bersih_tanpa_cek[0]['detail']['kode_icd9'], '37.22')

        bersih_ada, galat_ada = skema.validasi_rencana_tindakan(
            rows, icd9_ada=lambda kode: kode == '37.22',
        )
        self.assertEqual(galat_ada, {})
        self.assertEqual(len(bersih_ada), 1)
        self.assertEqual(bersih_ada[0]['detail']['kode_icd9'], '37.22')

    def test_lebih_dari_satu_baris_diterima(self):
        rows = [
            _baris_invasif({
                'status_pelaksanaan': 'DILAKUKAN_DI_POLI',
                'informed_consent': True,
            }),
            _baris_non_invasif({
                'jenis_pemeriksaan': ['EKG'],
                'status_hasil': 'LANGSUNG_DIBACA',
            }),
        ]
        bersih, galat = skema.validasi_rencana_tindakan(rows)
        self.assertEqual(galat, {})
        self.assertEqual(len(bersih), 2)
        self.assertEqual(
            [baris['kategori'] for baris in bersih],
            ['INVASIF', 'NON_INVASIF'],
        )

    def test_bukan_list_ditolak(self):
        bersih, galat = skema.validasi_rencana_tindakan({
            'kategori': 'INVASIF',
        })
        self.assertEqual(bersih, [])
        self.assertIn('__all__', galat)
        self.assertTrue(galat['__all__'])

    def test_ringkas_rencana_memakai_label(self):
        rows = [
            _baris_invasif({
                'status_pelaksanaan': 'DILAKUKAN_DI_POLI',
                'kode_icd9': '00.66',
                'informed_consent': True,
            }),
            _baris_non_invasif({
                'jenis_pemeriksaan': ['EKG', 'HOLTER'],
                'status_hasil': 'LANGSUNG_DIBACA',
                'ringkasan_hasil': 'LVEF 55%, irama sinus',
            }),
        ]
        bersih, galat = skema.validasi_rencana_tindakan(rows)
        self.assertEqual(galat, {})

        ringkas = skema.ringkas_rencana(bersih)
        self.assertEqual(len(ringkas), 2)

        invasif = ringkas[0]
        self.assertEqual(invasif['kategori'], 'Tindakan Invasif')
        self.assertEqual(
            invasif['subjenis'],
            'Intervensi Koroner Perkutan (PCI)',
        )
        self.assertEqual(invasif['pelaksana'], 'Dokter')
        self.assertIn(
            ('Status Pelaksanaan', 'Dilakukan di Poli'),
            invasif['detail'],
        )
        self.assertIn(
            ('Kode ICD-9-CM', '00.66'),
            invasif['detail'],
        )
        self.assertIn(
            ('Informed consent dilakukan', 'Ya'),
            invasif['detail'],
        )

        non_invasif = ringkas[1]
        self.assertEqual(non_invasif['kategori'], 'Tindakan Non-Invasif')
        self.assertEqual(
            non_invasif['subjenis'],
            'Elektrokardiografi & Monitoring',
        )
        self.assertEqual(non_invasif['pelaksana'], 'Perawat')
        self.assertIn(
            ('Jenis Pemeriksaan Spesifik', 'EKG, Holter'),
            non_invasif['detail'],
        )
        self.assertIn(
            ('Status Hasil', 'Langsung Dibaca'),
            non_invasif['detail'],
        )
