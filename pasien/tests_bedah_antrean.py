"""Task 8.1: tabel antrean Poli Bedah (kolom lekat, penanda keselamatan, Cito, DPJP, deep-link)."""
import re
from pathlib import Path

from django.conf import settings
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone

from pasien.models import IgdAssessmentWorkflow, OrderPenunjang
from pasien.tests_bedah_step12 import BedahFixture
from pasien.tests_poli_workflow import TEST_STORAGES


@override_settings(STORAGES=TEST_STORAGES)
class AntreanBedahTest(BedahFixture):
    def workflow(self, visit, draft, service_line='RAJAL_BEDAH'):
        wf, _ = IgdAssessmentWorkflow.objects.get_or_create(
            kunjungan=visit,
            defaults={'service_line': service_line, 'origin_unit': visit.unit_kerja})
        wf.draft_payload = draft
        wf.save()
        return wf

    def dasbor(self, user, poli='POLI_BEDAH'):
        self.client.force_login(user)
        resp = self.client.get(reverse('pasien:rajal_dashboard'), {'poli': poli})
        self.assertEqual(resp.status_code, 200)
        return resp

    def baris(self, resp, visit):
        """Potongan HTML baris tabel (bukan kartu ponsel) untuk satu kunjungan."""
        html = resp.content.decode()
        m = re.search(r'<tr data-visit="%d">(.*?)</tr>' % visit.pk, html, re.S)
        self.assertIsNotNone(m, 'baris antrean tidak ditemukan')
        return m.group(1)

    # -- kolom lekat
    def test_kolom_identitas_lekat(self):
        baris = self.baris(self.dasbor(self.nurse_b), self.visit_b)
        self.assertIn('class="pj-sticky', baris)
        css = (Path(settings.BASE_DIR) / 'static' / 'css' / 'poli.css').read_text(encoding='utf-8')
        blok = re.search(r'\.pj-sticky\s*\{([^}]*)\}', css).group(1)
        self.assertRegex(blok, r'position:\s*sticky')
        self.assertRegex(blok, r'left:\s*0')

    # -- ikon peringatan
    def test_antikoagulan_menyalakan_ikon(self):
        self.workflow(self.visit_b, {'3': {
            'antikoagulan_status': 'ADA_PATUH', 'obat_pengencer': ['WARFARIN']}})
        baris = self.baris(self.dasbor(self.nurse_b), self.visit_b)
        self.assertIn('data-safety-badge="anticoagulant"', baris)

    def test_tanpa_antikoagulan_tanpa_ikon(self):
        self.workflow(self.visit_b, {'3': {'antikoagulan_status': 'TIDAK_ADA'}})
        baris = self.baris(self.dasbor(self.nurse_b), self.visit_b)
        self.assertNotIn('data-safety-badge="anticoagulant"', baris)

    def test_nilai_kritis_belum_dibaca_menyalakan_ikon_dan_hilang_setelah_dibaca(self):
        order = OrderPenunjang.objects.create(
            kunjungan=self.visit_b, jenis='LAB', nama_pemeriksaan='Darah Lengkap',
            status='SELESAI', is_critical_value=True, critical_found_at=timezone.now())
        self.assertIn('data-safety-badge="critical-unread"',
                      self.baris(self.dasbor(self.nurse_b), self.visit_b))
        order.critical_readback_at = timezone.now()
        order.save()
        self.assertNotIn('data-safety-badge="critical-unread"',
                         self.baris(self.dasbor(self.nurse_b), self.visit_b))

    def test_alergi_menyalakan_ikon(self):
        self.patient_b.alergi_obat = 'Penisilin'
        self.patient_b.save()
        self.assertIn('data-safety-badge="allergy"',
                      self.baris(self.dasbor(self.nurse_b), self.visit_b))

    # -- badge Cito
    def test_klasifikasi_cito_menampilkan_badge_prioritas_tinggi(self):
        self.workflow(self.visit_b, {'8': {'klasifikasi_urgensi_bedah': 'OPERASI_CITO'}})
        baris = self.baris(self.dasbor(self.nurse_b), self.visit_b)
        self.assertIn('data-safety-badge="cito"', baris)
        self.assertIn('Cito', baris)

    def test_klasifikasi_elektif_tanpa_badge_cito(self):
        self.workflow(self.visit_b, {'8': {'klasifikasi_urgensi_bedah': 'OPERASI_ELEKTIF'}})
        self.assertNotIn('data-safety-badge="cito"',
                         self.baris(self.dasbor(self.nurse_b), self.visit_b))

    def test_badge_cito_tidak_muncul_di_baris_jantung(self):
        self.workflow(self.visit, {'8': {'klasifikasi_urgensi_bedah': 'OPERASI_CITO'}},
                      service_line='RAJAL_JANTUNG')
        resp = self.dasbor(self.nurse, 'POLI_JANTUNG')
        self.assertNotIn('data-safety-badge="cito"', self.baris(resp, self.visit))

    # -- DPJP
    def test_dpjp_tidak_kosong_saat_dilayani(self):
        self.visit_b.status_antrean = 'SEDANG_DILAYANI'
        self.visit_b.dpjp = ''
        self.visit_b.save()
        baris = self.baris(self.dasbor(self.nurse_b), self.visit_b)
        self.assertIn(self.dpjp_b.username, baris)
        self.assertNotIn('Belum ditetapkan', baris)

    def test_dpjp_belum_ada_ditandai_jelas_saat_dilayani(self):
        visit = self.visit_bedah('QA-BDH-TANPA-DPJP', dpjp=False)
        visit.status_antrean = 'SEDANG_DILAYANI'
        visit.save()
        baris = self.baris(self.dasbor(self.nurse_b), visit)
        self.assertIn('data-dpjp-kosong', baris)
        self.assertIn('Belum ditetapkan', baris)

    # -- deep-link tombol
    def test_tombol_soap_penunjang_disposisi_membuka_langkah(self):
        baris = self.baris(self.dasbor(self.nurse_b), self.visit_b)
        url = reverse('pasien:poli_workflow', args=[self.visit_b.pk])
        for langkah in (2, 7, 10):
            self.assertIn('%s?step=%d' % (url, langkah), baris)

    def test_jantung_tetap_tanpa_penanda_bedah(self):
        resp = self.dasbor(self.nurse, 'POLI_JANTUNG')
        baris = self.baris(resp, self.visit)
        self.assertNotIn('data-safety-badge="cito"', baris)
        url = reverse('pasien:poli_workflow', args=[self.visit.pk])
        self.assertIn(url + '?step=7', baris)


@override_settings(STORAGES=TEST_STORAGES)
class TemuanPeramban8Test(BedahFixture):
    """Temuan verifikasi peramban Fase 8: label peran dan id ganda di Langkah 9 Bedah."""

    def buka(self, user, visit, step):
        self.client.force_login(user)
        resp = self.client.get(reverse('pasien:poli_workflow', args=[visit.pk]), {'step': step})
        self.assertEqual(resp.status_code, 200)
        return resp

    def test_label_peran_dpjp_bedah_sp_b(self):
        resp = self.buka(self.dpjp_b, self.visit_b, 1)
        self.assertEqual(resp.context['role_label'], 'DPJP Sp.B')

    def test_label_peran_dpjp_jantung_tetap_sp_jp(self):
        resp = self.buka(self.dpjp_user, self.visit, 1)
        self.assertEqual(resp.context['role_label'], 'DPJP Sp.JP')

    def test_id_judul_tindakan_tidak_ganda_di_langkah_9_bedah(self):
        IgdAssessmentWorkflow.objects.create(
            kunjungan=self.visit_b, service_line='RAJAL_BEDAH', origin_unit=self.unit_b,
            draft_payload={'8': {'klasifikasi_urgensi_bedah': 'BEDAH_MINOR'}})
        html = self.buka(self.dpjp_b, self.visit_b, 9).content.decode()
        ids = re.findall(r'\bid="([^"]+)"', html)
        ganda = {i for i in ids if ids.count(i) > 1 and i.startswith('poli-')}
        self.assertEqual(ganda, set())
