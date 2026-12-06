"""Task 1.3-1.5: Poli Bedah Langkah 3 sampai 6 (anamnesis, TTV, skrining, fisik)."""
from django.test import SimpleTestCase, override_settings
from django.urls import reverse

from pasien.models import indeks_brinkman
from pasien.services import bedah_klinis as bk
from pasien.services.igd_assessment_workflow import WorkflowValidation, save_step
from pasien.tests_bedah_step12 import BedahFixture
from pasien.tests_poli_workflow import TEST_STORAGES

BEDAH = 'RAJAL_BEDAH'


class BedahLangkah3Test(BedahFixture):
    def simpan(self, payload, version=0, step=3, user=None):
        return save_step(self.visit_b.pk, user or self.nurse_b, step, payload, version,
                         service_line=BEDAH)

    def galat(self, payload, version=0, step=3):
        with self.assertRaises(WorkflowValidation) as ctx:
            self.simpan(payload, version, step)
        return ctx.exception.errors

    def test_alergi_mewajibkan_zat_dan_reaksi(self):
        galat = self.galat({'alergi_status_bedah': 'OBAT'})
        self.assertIn('alergi_zat', galat)
        self.assertIn('alergi_reaksi', galat)

    def test_alergi_plester_antiseptik_juga_mewajibkan_zat(self):
        self.assertIn('alergi_zat', self.galat({'alergi_status_bedah': 'PLESTER_ANTISEPTIK'}))

    def test_tidak_ada_alergi_tidak_menuntut_zat(self):
        self.simpan({'alergi_status_bedah': 'TIDAK_ADA'})

    def test_alergi_obat_masuk_master_pasien_dan_menyalakan_badge(self):
        self.simpan({'alergi_status_bedah': 'OBAT', 'alergi_zat': 'Ceftriaxone',
                     'alergi_reaksi': 'Urtikaria'})
        self.patient_b.refresh_from_db()
        self.assertIn('Ceftriaxone (Urtikaria)', self.patient_b.alergi_obat)
        self.assertTrue(self.patient_b.has_alergi)

    def test_alergi_plester_masuk_alergi_lain(self):
        self.simpan({'alergi_status_bedah': 'PLESTER_ANTISEPTIK', 'alergi_zat': 'Povidone-Iodine',
                     'alergi_reaksi': 'Ruam'})
        self.patient_b.refresh_from_db()
        self.assertIn('Povidone-Iodine (Ruam)', self.patient_b.alergi_lain)

    def test_simpan_ulang_tidak_menggandakan_entri_alergi(self):
        data = {'alergi_status_bedah': 'OBAT', 'alergi_zat': 'Ceftriaxone',
                'alergi_reaksi': 'Urtikaria'}
        self.simpan(data)
        self.simpan({**data, 'catatan_tambahan': 'cek ulang'}, version=1)
        self.patient_b.refresh_from_db()
        self.assertEqual(self.patient_b.alergi_obat.count('Ceftriaxone'), 1)

    def test_antikoagulan_mewajibkan_nama_obat_dan_waktu_dosis_terakhir(self):
        galat = self.galat({'antikoagulan_status': 'ADA_PATUH'})
        self.assertIn('obat_pengencer', galat)
        self.assertIn('obat_pengencer_terakhir', galat)

    def test_antikoagulan_lengkap_tersimpan(self):
        self.simpan({'antikoagulan_status': 'ADA_TIDAK_PATUH',
                     'obat_pengencer': ['WARFARIN', 'ASPIRIN'],
                     'obat_pengencer_terakhir': 'Kemarin pagi'})
        draf = self.visit_b.igd_workflow.draft_payload['3']
        self.assertEqual(draf['obat_pengencer'], ['WARFARIN', 'ASPIRIN'])

    def test_tanpa_antikoagulan_tidak_menuntut_obat(self):
        self.simpan({'antikoagulan_status': 'TIDAK_ADA'})

    def test_perokok_aktif_mewajibkan_batang_dan_tahun(self):
        galat = self.galat({'status_merokok_bedah': 'AKTIF'})
        self.assertIn('batang_per_hari', galat)
        self.assertIn('tahun_merokok', galat)

    def test_nilai_merokok_negatif_ditolak(self):
        self.assertIn('batang_per_hari', self.galat({'batang_per_hari': -1}))
        self.assertIn('tahun_merokok', self.galat({'tahun_merokok': -5}, version=0))

    def test_indeks_brinkman_memakai_rumus_yang_sama_dengan_jantung(self):
        self.assertEqual(indeks_brinkman(20, 15), 300)

    def test_pilihan_di_luar_daftar_ditolak(self):
        self.assertIn('karakteristik_lesi', self.galat({'karakteristik_lesi': 'LAIN'}))

    def test_catatan_tambahan_bebas_tersimpan(self):
        self.simpan({'catatan_tambahan': 'Pasien membawa hasil lab luar.'})
        self.assertEqual(self.visit_b.igd_workflow.draft_payload['3']['catatan_tambahan'],
                         'Pasien membawa hasil lab luar.')


class BedahLangkah6Test(BedahFixture):
    def simpan(self, payload, version=0):
        return save_step(self.visit_b.pk, self.nurse_b, 6, payload, version, service_line=BEDAH)

    def galat(self, payload, version=0):
        with self.assertRaises(WorkflowValidation) as ctx:
            self.simpan(payload, version)
        return ctx.exception.errors

    def test_dimensi_lesi_harus_positif(self):
        for nama in ('lesi_panjang_cm', 'lesi_lebar_cm', 'lesi_kedalaman_cm'):
            with self.subTest(nama):
                self.assertIn(nama, self.galat({nama: 0}))
                self.assertIn(nama, self.galat({nama: -1}))

    def test_dimensi_lesi_pecahan_tersimpan(self):
        self.simpan({'lesi_panjang_cm': 2.5, 'lesi_lebar_cm': 1.2, 'lesi_kedalaman_cm': 0.4})
        draf = self.visit_b.igd_workflow.draft_payload['6']
        self.assertEqual((draf['lesi_panjang_cm'], draf['lesi_lebar_cm']), (2.5, 1.2))

    def test_luka_bakar_mewajibkan_persen_tbsa(self):
        self.assertIn('luka_bakar_tbsa', self.galat({'klasifikasi_luka': 'LUKA_BAKAR'}))

    def test_tbsa_hanya_untuk_luka_bakar(self):
        self.assertIn('luka_bakar_tbsa',
                      self.galat({'klasifikasi_luka': 'BERSIH', 'luka_bakar_tbsa': 10}))

    def test_tbsa_batas_nol_sampai_seratus(self):
        self.simpan({'klasifikasi_luka': 'LUKA_BAKAR', 'luka_bakar_tbsa': 100})
        self.assertIn('luka_bakar_tbsa', self.galat({'luka_bakar_tbsa': 100.1}, version=1))
        self.assertIn('luka_bakar_tbsa', self.galat({'luka_bakar_tbsa': -1}, version=1))

    def test_kgb_regional_mewajibkan_detail(self):
        self.assertIn('pemeriksaan_khusus_detail',
                      self.galat({'pemeriksaan_khusus': 'KGB_REGIONAL'}))

    def test_gcs_di_luar_tiga_sampai_lima_belas_ditolak(self):
        self.assertIn('gcs_total', self.galat({'gcs_total': 2}))
        self.assertIn('gcs_total', self.galat({'gcs_total': 16}))


class BedahKlinisTest(SimpleTestCase):
    def kode(self, **nilai):
        return [a['code'] for a in bk.alert_ttv(nilai)]

    def test_suhu_demam_dan_hipotermia_di_batas(self):
        self.assertNotIn('SUHU_ABNORMAL', self.kode(ttv_suhu=37.9))
        self.assertIn('SUHU_ABNORMAL', self.kode(ttv_suhu=38.0))
        self.assertNotIn('SUHU_ABNORMAL', self.kode(ttv_suhu=36.0))
        self.assertIn('SUHU_ABNORMAL', self.kode(ttv_suhu=35.9))

    def test_alert_dasar_mengikuti_ambang_yang_ada(self):
        self.assertIn('KRISIS_HIPERTENSI', self.kode(ttv_sistole=180, ttv_diastole=90))
        self.assertIn('KRISIS_HIPERTENSI', self.kode(ttv_sistole=120, ttv_diastole=120))
        self.assertIn('HIPOTENSI', self.kode(ttv_sistole=89, ttv_diastole=60))
        self.assertNotIn('HIPOTENSI', self.kode(ttv_sistole=90, ttv_diastole=60))
        self.assertIn('TAKIKARDIA', self.kode(ttv_nadi=101))
        self.assertNotIn('TAKIKARDIA', self.kode(ttv_nadi=100))
        self.assertIn('BRADIKARDIA', self.kode(ttv_nadi=49))
        self.assertNotIn('BRADIKARDIA', self.kode(ttv_nadi=50))
        self.assertIn('HIPOKSIA', self.kode(ttv_spo2=91))
        self.assertNotIn('HIPOKSIA', self.kode(ttv_spo2=92))

    def test_tanpa_nilai_tidak_ada_alert(self):
        self.assertEqual(bk.alert_ttv({}), [])

    def test_kategori_imt_di_tiap_batas_asia_pasifik(self):
        kasus = [(18.4, 'UNDERWEIGHT'), (18.5, 'NORMAL'), (22.9, 'NORMAL'),
                 (23.0, 'OVERWEIGHT'), (24.9, 'OVERWEIGHT'), (25.0, 'OBESITAS_I'),
                 (29.9, 'OBESITAS_I'), (30.0, 'OBESITAS_II')]
        for imt, harapan in kasus:
            with self.subTest(imt):
                self.assertEqual(bk.kategori_imt(imt), harapan)

    def test_kategori_imt_kosong_tanpa_nilai(self):
        self.assertEqual(bk.kategori_imt(None), '')

    def test_kategori_nyeri_di_tiap_batas(self):
        kasus = [(0, 'TIDAK_NYERI'), (1, 'RINGAN'), (3, 'RINGAN'), (4, 'SEDANG'),
                 (6, 'SEDANG'), (7, 'BERAT'), (10, 'BERAT')]
        for skor, harapan in kasus:
            with self.subTest(skor):
                self.assertEqual(bk.kategori_nyeri(skor), harapan)
        self.assertEqual(bk.kategori_nyeri(None), '')

    def test_pqrst_terbuka_mulai_nrs_empat(self):
        self.assertFalse(bk.pqrst_terbuka(3))
        self.assertTrue(bk.pqrst_terbuka(4))
        self.assertFalse(bk.pqrst_terbuka(None))

    def test_peringatan_kehamilan_menyebut_radiologi(self):
        self.assertEqual(bk.peringatan_kehamilan('TIDAK_BERLAKU'), '')
        self.assertIn('radiologi', bk.peringatan_kehamilan('HAMIL').lower())
        self.assertIn('radiologi', bk.peringatan_kehamilan('MENYUSUI').lower())

    def test_instruksi_risiko_jatuh_tinggi(self):
        self.assertIn('pita kuning', bk.instruksi_jatuh('TINGGI'))
        self.assertEqual(bk.instruksi_jatuh('RENDAH'), '')


@override_settings(STORAGES=TEST_STORAGES)
class BedahTampilanTurunanTest(BedahFixture):
    def buka(self, step):
        self.client.force_login(self.nurse_b)
        return self.client.get(reverse('pasien:poli_workflow', args=[self.visit_b.pk]),
                               {'step': step})

    def test_langkah_4_menampilkan_map_dan_alert_suhu(self):
        save_step(self.visit_b.pk, self.nurse_b, 4,
                  {'ttv_sistole': 120, 'ttv_diastole': 80, 'ttv_suhu': 38.4}, 0,
                  service_line=BEDAH)
        resp = self.buka(4)
        self.assertContains(resp, '93,3 mmHg')
        codes = [a['code'] for a in resp.context['clinical']['alerts']]
        self.assertIn('SUHU_ABNORMAL', codes)

    def test_imt_memakai_label_dokumen_bedah(self):
        save_step(self.visit_b.pk, self.nurse_b, 4, {'berat_badan': 80, 'tinggi_badan': 170}, 0,
                  service_line=BEDAH)
        resp = self.buka(4)
        self.assertIn('Obesitas I (25,0 – 29,9)', resp.context['clinical']['derived']['imt'])

    def test_red_flag_bedah_tampil_di_banner_tanpa_door_to_ecg(self):
        save_step(self.visit_b.pk, self.nurse_b, 2, {'red_flag_bedah': 'PERITONITIS'}, 0,
                  service_line=BEDAH)
        resp = self.buka(2)
        self.assertContains(resp, 'Peritonitis')
        self.assertIsNone(resp.context['clinical']['door_to_ecg'])
        self.assertNotContains(resp, 'EKG belum diorder')

    def test_kehamilan_bedah_menyalakan_peringatan_radiologi(self):
        save_step(self.visit_b.pk, self.nurse_b, 3, {'kehamilan_bedah': 'HAMIL'}, 0,
                  service_line=BEDAH)
        resp = self.buka(3)
        self.assertIn('radiologi', resp.context['clinical']['kehamilan_peringatan'].lower())

    def test_antikoagulan_tampil_di_panel_klinis(self):
        save_step(self.visit_b.pk, self.nurse_b, 3,
                  {'antikoagulan_status': 'ADA_PATUH', 'obat_pengencer': ['WARFARIN'],
                   'obat_pengencer_terakhir': 'Tadi pagi'}, 0, service_line=BEDAH)
        resp = self.buka(3)
        panel = resp.context['clinical']
        self.assertEqual(panel['antikoagulan_labels'], ['Warfarin'])
        self.assertEqual(panel['obat_pengencer_terakhir'], 'Tadi pagi')
        self.assertContains(resp, 'data-safety-badge="antikoagulan"')

    def test_jantung_tidak_mendapat_badge_antikoagulan(self):
        self.client.force_login(self.nurse)
        resp = self.client.get(reverse('pasien:poli_workflow', args=[self.visit.pk]), {'step': 3})
        self.assertNotContains(resp, 'data-safety-badge="antikoagulan"')

    def test_pqrst_tersembunyi_di_bawah_nrs_empat_dan_terbuka_di_atasnya(self):
        save_step(self.visit_b.pk, self.nurse_b, 4, {'ttv_skala_nyeri': 3}, 0, service_line=BEDAH)
        resp = self.buka(4)
        pqrst = [f for f in resp.context['fields_l2'] if f['name'] == 'nyeri_p']
        self.assertTrue(pqrst[0]['show_hidden'])
        save_step(self.visit_b.pk, self.nurse_b, 4, {'ttv_skala_nyeri': 5}, 1, service_line=BEDAH)
        pqrst = [f for f in self.buka(4).context['fields_l2'] if f['name'] == 'nyeri_p']
        self.assertFalse(pqrst[0]['show_hidden'])

    def test_risiko_jatuh_tinggi_menampilkan_instruksi_penanda(self):
        save_step(self.visit_b.pk, self.nurse_b, 5, {'risiko_jatuh_bedah': 'TINGGI'}, 0,
                  service_line=BEDAH)
        resp = self.buka(5)
        self.assertContains(resp, 'pita kuning')

    def test_langkah_1_sampai_6_terbuka_untuk_bedah(self):
        for step in range(1, 7):
            with self.subTest(step):
                self.assertEqual(self.buka(step).status_code, 200)


@override_settings(STORAGES=TEST_STORAGES)
class BedahDeltaBeratBadanTest(BedahFixture):
    """Pembanding berat badan adalah kunjungan poli yang sama, bukan poli lain."""

    def buka(self, step=4):
        self.client.force_login(self.nurse_b)
        return self.client.get(reverse('pasien:poli_workflow', args=[self.visit_b.pk]), {'step': step})

    def tandatangani(self, visit, user, berat, service_line, hari_lalu=14):
        from django.utils import timezone

        from pasien.models import IgdAssessmentRevision, KunjunganPasien
        from pasien.services.igd_finalization import clinical_snapshot

        KunjunganPasien.objects.filter(pk=visit.pk).update(
            tanggal_masuk=timezone.now() - timezone.timedelta(days=hari_lalu))
        visit.refresh_from_db()
        save_step(visit.pk, user, 4, {'berat_badan': berat}, 0, service_line=service_line)
        workflow = visit.igd_workflow
        workflow.status = 'FINAL'
        workflow.save(update_fields=['status'])
        IgdAssessmentRevision.objects.create(
            workflow=workflow, revision=1, snapshot=clinical_snapshot(visit, workflow),
            signed_by=self.dpjp_b)

    def test_kunjungan_bedah_pertama_menyebut_bedah_bukan_jantung(self):
        save_step(self.visit_b.pk, self.nurse_b, 4, {'berat_badan': 70}, 0, service_line=BEDAH)
        resp = self.buka()
        self.assertContains(resp, 'Kunjungan bedah pertama, belum ada pembanding')
        self.assertNotContains(resp, 'Kunjungan jantung pertama')

    def test_selisih_dibandingkan_dengan_kunjungan_bedah_sebelumnya(self):
        lama = self.visit_bedah('QA-BDH-LAMA')
        self.tandatangani(lama, self.nurse_b, 58, BEDAH)
        save_step(self.visit_b.pk, self.nurse_b, 4, {'berat_badan': 60.5}, 0, service_line=BEDAH)
        resp = self.buka()
        self.assertContains(resp, '+2,5 kg dibanding 58 kg')

    def test_revisi_jantung_pasien_yang_sama_bukan_pembanding_bedah(self):
        from pasien.models import KunjunganPasien

        jantung = KunjunganPasien.objects.create(
            pasien=self.patient_b, no_kunjungan='QA-JTG-LAMA', jenis_kunjungan='RAJAL',
            tanggal_masuk=self.visit_b.tanggal_masuk, unit_kerja=self.unit,
            poliklinik='POLI-JANTUNG')
        self._assign_dpjp(jantung, self.dpjp_user)
        self.tandatangani(jantung, self.nurse, 58, 'RAJAL_JANTUNG')
        save_step(self.visit_b.pk, self.nurse_b, 4, {'berat_badan': 60.5}, 0, service_line=BEDAH)
        resp = self.buka()
        self.assertIsNone(resp.context['clinical']['delta_bb'])
        self.assertContains(resp, 'Kunjungan bedah pertama')
