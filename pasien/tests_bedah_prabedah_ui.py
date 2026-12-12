"""Task 2.3: form dan layar asesmen pra-bedah (DOC-BED-01) di Langkah 9 Poli Bedah."""
import re
from datetime import datetime, timedelta

from django.test import override_settings
from django.utils import timezone

from pasien.ibs_models import AsesmenPraBedah
from pasien.models import PenugasanDpjpEpisode
from pasien.services.asesmen_pra_bedah import simpan_asesmen
from pasien.tests_ibs_form import IbsHttpBase
from pasien.tests_poli_workflow import TEST_STORAGES


def data_asesmen(**tambahan):
    data = {
        'riwayat_operasi_ada': 'false', 'jalan_napas_paten': 'true', 'riwayat_perdarahan': 'false',
        'gcs_e': '4', 'gcs_v': '5', 'gcs_m': '6', 'mallampati': 'II', 'asa': 'II',
        'komorbid': ['HIPERTENSI', 'DM'], 'kesimpulan': 'LAIK', 'mets': 'GTE4',
        'puasa_memenuhi': 'unknown',
    }
    data.update(tambahan)
    return data


@override_settings(POLI_BEDAH_WORKFLOW_ENABLED=True, STORAGES=TEST_STORAGES)
class AsesmenPraBedahHttp(IbsHttpBase):
    def setUp(self):
        super().setUp()
        self.jadwal = self.jadwal_siap()

    def simpan(self, data=None, user=None):
        return self.kirim(data if data is not None else data_asesmen(), user, 'ibs_asesmen_pra_bedah')

    def tanda_tangan(self, peran, user=None):
        self.client.force_login(user or self.dpjp_b)
        return self.client.post(self.url('ibs_asesmen_tanda_tangan', peran))

    def lepas_dpjp(self):
        PenugasanDpjpEpisode.objects.filter(visit=self.visit_b).update(is_active=False)

    def test_dpjp_menyimpan_asesmen_lewat_form(self):
        res = self.simpan()
        self.assertEqual(res.status_code, 302)
        self.assertIn('step=9', res['Location'])
        a = AsesmenPraBedah.objects.get(jadwal=self.jadwal)
        self.assertEqual((a.mallampati, a.asa, a.gcs_e, a.kesimpulan), ('II', 'II', 4, 'LAIK'))
        self.assertEqual(a.komorbid, ['HIPERTENSI', 'DM'])
        self.assertIs(a.jalan_napas_paten, True)
        self.assertIs(a.riwayat_operasi_ada, False)
        self.assertIsNone(a.puasa_memenuhi)

    def test_waktu_puasa_disimpan_aware_zona_lokal(self):
        self.simpan(data_asesmen(puasa_padat_terakhir='2026-03-01T22:30', puasa_cair_terakhir='2026-03-02T05:00'))
        a = AsesmenPraBedah.objects.get(jadwal=self.jadwal)
        self.assertTrue(timezone.is_aware(a.puasa_padat_terakhir))
        self.assertEqual(timezone.localtime(a.puasa_padat_terakhir).strftime('%Y-%m-%d %H:%M'), '2026-03-01 22:30')

    def test_layar_menampilkan_usulan_puasa_dan_centang_manual(self):
        rencana = timezone.make_aware(datetime.combine(self.jadwal.tanggal_operasi, self.jadwal.jam_mulai))
        simpan_asesmen(self.jadwal, self.dpjp_b, {
            'puasa_padat_terakhir': rencana - timedelta(hours=8),
            'puasa_cair_terakhir': rencana - timedelta(hours=1)})
        halaman = self.langkah9()
        self.assertIn('data-poli-asesmen-prabedah', halaman)
        self.assertIn('Usulan sistem', halaman)
        self.assertIn('Cairan bening terakhir kurang dari 2 jam', halaman)
        self.assertIn('name="puasa_memenuhi"', halaman)
        self.assertIn('datetime-local', halaman)
        self.assertIn('name="komorbid"', halaman)
        self.assertIsNone(AsesmenPraBedah.objects.get(jadwal=self.jadwal).puasa_memenuhi)

    def test_layar_tanpa_asesmen_tetap_memuat_form(self):
        halaman = self.langkah9()
        self.assertIn('data-poli-asesmen-prabedah', halaman)
        self.assertNotIn('Usulan sistem', halaman)

    def test_layar_tanpa_jadwal_tidak_memuat_form_asesmen(self):
        self.client.force_login(self.dpjp_b)
        self.client.post(self.url('ibs_batal'), {'alasan': 'Uji'})
        self.assertNotIn('data-poli-asesmen-prabedah', self.langkah9())

    def test_perawat_dapat_menyimpan_tetapi_tidak_menandatangani_sebagai_dpjp(self):
        self.assertEqual(self.simpan(user=self.nurse_b).status_code, 302)
        self.assertEqual(AsesmenPraBedah.objects.filter(jadwal=self.jadwal).count(), 1)
        self.assertEqual(self.tanda_tangan('pengkaji', self.nurse_b).status_code, 302)
        self.assertEqual(self.tanda_tangan('dpjp', self.nurse_b).status_code, 403)
        a = AsesmenPraBedah.objects.get(jadwal=self.jadwal)
        self.assertEqual(a.pengkaji, self.nurse_b)
        self.assertIsNone(a.dpjp_at)

    def test_dpjp_menandatangani_dan_mengunci(self):
        self.simpan()
        self.assertEqual(self.tanda_tangan('dpjp').status_code, 302)
        a = AsesmenPraBedah.objects.get(jadwal=self.jadwal)
        self.assertEqual(a.dpjp, self.dpjp_b)
        res = self.simpan(data_asesmen(asa='III'))
        self.assertEqual(res.status_code, 302)
        a.refresh_from_db()
        self.assertEqual(a.asa, 'II')
        self.assertIn('terkunci', self.client.get(res['Location']).content.decode())

    def test_peran_tanda_tangan_tidak_dikenal_404(self):
        self.simpan()
        for segmen in ('DPJP', 'admin', 'pengkajix'):
            with self.subTest(segmen):
                self.assertEqual(self.tanda_tangan(segmen).status_code, 404)
        self.assertIsNone(AsesmenPraBedah.objects.get(jadwal=self.jadwal).dpjp_at)

    def test_tanda_tangan_tanpa_asesmen_404(self):
        self.assertEqual(self.tanda_tangan('pengkaji').status_code, 404)

    def test_tanda_tangan_dpjp_tanpa_kesimpulan_memberi_pesan(self):
        self.simpan(data_asesmen(kesimpulan=''))
        res = self.tanda_tangan('dpjp')
        self.assertEqual(res.status_code, 302)
        self.assertIn('Kesimpulan wajib diisi', self.client.get(res['Location']).content.decode())
        self.assertIsNone(AsesmenPraBedah.objects.get(jadwal=self.jadwal).dpjp_at)

    def test_pengguna_di_luar_lingkup_ditolak_403(self):
        luar = self._account('perawat_luar_prabedah', 'PERAWAT', self.other_unit)
        self.assertEqual(self.simpan(user=luar).status_code, 403)
        self.assertEqual(AsesmenPraBedah.objects.count(), 0)
        self.simpan()
        self.assertEqual(self.tanda_tangan('pengkaji', luar).status_code, 403)
        self.assertIsNone(AsesmenPraBedah.objects.get(jadwal=self.jadwal).pengkaji_at)

    def test_kunjungan_tanpa_dpjp_aktif_ditolak(self):
        self.lepas_dpjp()
        self.assertEqual(self.simpan().status_code, 403)
        self.assertEqual(AsesmenPraBedah.objects.count(), 0)

    def test_tanda_tangan_tanpa_dpjp_aktif_ditolak(self):
        self.simpan()
        self.lepas_dpjp()
        self.assertEqual(self.tanda_tangan('pengkaji').status_code, 403)
        self.assertEqual(self.tanda_tangan('dpjp').status_code, 403)
        a = AsesmenPraBedah.objects.get(jadwal=self.jadwal)
        self.assertIsNone(a.pengkaji_at)
        self.assertIsNone(a.dpjp_at)

    def test_kunjungan_jantung_ditolak(self):
        from django.urls import reverse
        self.client.force_login(self.dpjp_user)
        for nama, args in (('ibs_asesmen_pra_bedah', []), ('ibs_asesmen_tanda_tangan', ['dpjp'])):
            res = self.client.post(reverse(f'pasien:{nama}', args=[self.visit.pk, *args]), data_asesmen())
            self.assertIn(res.status_code, (403, 404))
        self.assertEqual(AsesmenPraBedah.objects.count(), 0)

    def test_metode_get_ditolak_405(self):
        self.client.force_login(self.dpjp_b)
        self.assertEqual(self.client.get(self.url('ibs_asesmen_pra_bedah')).status_code, 405)
        self.assertEqual(self.client.get(self.url('ibs_asesmen_tanda_tangan', 'dpjp')).status_code, 405)

    def test_data_tidak_sah_memberi_pesan_dan_tidak_menyimpan(self):
        res = self.simpan(data_asesmen(asa='V'))
        self.assertEqual(res.status_code, 302)
        self.assertEqual(AsesmenPraBedah.objects.count(), 0)
        self.assertIn('asa', self.client.get(res['Location']).content.decode().lower())

    def test_gcs_di_luar_rentang_ditolak(self):
        res = self.simpan(data_asesmen(gcs_e='9'))
        self.assertEqual(AsesmenPraBedah.objects.count(), 0)
        self.assertEqual(res.status_code, 302)

    def test_pesan_galat_memakai_label_field_bukan_nama_mentah(self):
        res = self.simpan(data_asesmen(gcs_e='5'))
        halaman = self.client.get(res['Location']).content.decode()
        self.assertIn('GCS E:', halaman)
        self.assertNotIn('gcs_e:', halaman)

    def test_input_gcs_memuat_batas_min_max(self):
        halaman = self.langkah9()
        for nama, maks in (('gcs_e', 4), ('gcs_v', 5), ('gcs_m', 6)):
            tag = re.search(r'<input[^>]*name="%s"[^>]*>' % nama, halaman).group(0)
            self.assertIn('min="1"', tag)
            self.assertIn('max="%d"' % maks, tag)

    def test_komorbid_di_luar_pilihan_ditolak(self):
        self.simpan(data_asesmen(komorbid=['KARANGAN']))
        self.assertEqual(AsesmenPraBedah.objects.count(), 0)

    def test_instruksi_puasa_jadwal_tidak_berubah(self):
        self.simpan(data_asesmen(puasa_memenuhi='true'))
        self.jadwal.refresh_from_db()
        self.assertEqual(self.jadwal.puasa_padat_jam, '')
        self.assertEqual(self.jadwal.daftar_periksa, {})
