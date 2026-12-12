"""Poli Bedah v2.3 Fase 1: bukti untuk indikator mutu unit (consent tindakan invasif)."""
import uuid

from django.core.exceptions import ValidationError
from django.urls import reverse

from pasien.tests_tindakan_poli_master import TindakanBase
from pasien.tindakan_models import TindakanBedahPoli

#: Tindakan invasif yang ada di seed seed_tindakan_poli_bedah (ICD-9-CM 86.04).
INVASIF = dict(master_kode='insisi-drainase-abses', kode_icd9='86.04')
NON_INVASIF = dict(master_kode='perawatan-luka-sederhana', kode_icd9='96.59')
KUNCI_TIMEOUT = {f'timeout_{n}': 'on' for n in ('pasien', 'tindakan', 'sisi', 'alat')}


class ConsentTindakanTest(TindakanBase):
    def post_simpan(self, **tambahan):
        data = {'permintaan_id': str(uuid.uuid4()), 'pelaksana': 'DPJP', 'sisi': 'KANAN',
                'regio': 'Lengan', 'jumlah_lesi': '1', **INVASIF, **KUNCI_TIMEOUT}
        data.update(tambahan)
        self.client.force_login(self.dpjp_b)
        return self.client.post(reverse('pasien:tindakan_bedah_simpan', args=[self.visit_b.pk]),
                                data, follow=True)

    def test_consent_tersimpan_beserta_waktu_bila_dicentang(self):
        t = self.catat(informed_consent=True, **INVASIF)
        t.refresh_from_db()
        self.assertTrue(t.informed_consent)
        self.assertIsNotNone(t.informed_consent_at)

    def test_invasif_tanpa_consent_ditolak_di_layanan(self):
        for tambahan in ({'informed_consent': False}, {}):
            with self.subTest(tambahan):
                data = self.data(**INVASIF)
                data.pop('informed_consent')
                data.update(tambahan)
                from pasien.services import tindakan_poli
                with self.assertRaises(ValidationError) as ctx:
                    tindakan_poli.catat_tindakan(self.visit_b, self.dpjp_b, data)
                self.assertIn('informed_consent', ctx.exception.message_dict)
                self.assertEqual(TindakanBedahPoli.objects.count(), 0)

    def test_invasif_tanpa_centang_ditolak_di_form_dan_post_langsung(self):
        res = self.post_simpan()
        self.assertContains(res, 'Informed consent wajib untuk tindakan invasif.')
        self.assertEqual(TindakanBedahPoli.objects.count(), 0)

    def test_non_invasif_tanpa_consent_tetap_tersimpan(self):
        t = self.catat(informed_consent=False, **NON_INVASIF)
        self.assertFalse(t.informed_consent)
        self.assertIsNone(t.informed_consent_at)

    def test_checkbox_form_dibaca_view(self):
        self.post_simpan(informed_consent='on')
        t = TindakanBedahPoli.objects.get()
        self.assertTrue(t.informed_consent)
        self.assertIsNotNone(t.informed_consent_at)

    def test_tes_lama_yang_membuat_tindakan_invasif_memakai_consent(self):
        self.assertIs(self.data()['informed_consent'], True)
