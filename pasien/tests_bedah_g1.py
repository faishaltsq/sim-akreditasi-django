"""Poli Bedah: verifikasi CPPT pada penutupan, peran pencatat, antrean verifikasi DPJP,
persetujuan tindakan bertanda tangan, dan draf lokal CPPT."""
import json
import shutil
import tempfile
import uuid
from datetime import timedelta
from pathlib import Path

from django.conf import settings
from django.core.exceptions import PermissionDenied
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone

from pasien.models import CPPT, IgdAssessmentWorkflow
from pasien.services import bedah_dokumen, bedah_penutupan, tindakan_poli
from pasien.services.igd_actions import perform_action
from pasien.services.igd_assessment_workflow import WorkflowConflict, WorkflowValidation
from pasien.tests_bedah_dokumen import teks as teks_pdf
from pasien.tests_bedah_langkah10_hidup import Langkah10Hidup
from pasien.tests_bedah_langkah9_lapis23 import SOAP, beri_kewenangan
from pasien.tests_bedah_step10 import LANGKAH10
from pasien.tests_poli_langkah9_f6 import PNG_DATA_URL
from pasien.tests_poli_workflow import TEST_STORAGES

BEDAH = 'RAJAL_BEDAH'


@override_settings(POLI_BEDAH_WORKFLOW_ENABLED=True, POLI_JANTUNG_WORKFLOW_ENABLED=True,
                   STORAGES=TEST_STORAGES)
class G1Base(Langkah10Hidup):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.pendamping_b = cls._account('pendamping_g1', 'DOKTER_SPESIALIS', cls.unit_b)
        cls.gizi_g1 = cls._account('gizi_g1', 'NUTRISIONIS', cls.unit_b)
        cls.layanan = {
            'dpjp': beri_kewenangan(cls.dpjp_b, cls.admin, keluarga='MEDIS', kode_profesi='QA-MEDIS',
                                    verifikasi=True),
            'perawat': beri_kewenangan(cls.nurse_b, cls.admin, keluarga='KEPERAWATAN_KEBIDANAN',
                                       kode_profesi='QA-KEP'),
            'pendamping': beri_kewenangan(cls.pendamping_b, cls.admin, keluarga='MEDIS',
                                          kode_profesi='QA-MEDIS2'),
        }

    def setUp(self):
        super().setUp()
        media = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, media, True)
        ganti = override_settings(MEDIA_ROOT=media)
        ganti.enable()
        self.addCleanup(ganti.disable)

    def cppt(self, user, operasi, isi):
        self.client.force_login(user)
        return self.client.post(
            reverse('pasien:poli_workflow_action', args=[self.visit_b.pk]),
            json.dumps({'operation': operasi, 'fields': isi, 'version': self.versi(),
                        'request_id': str(uuid.uuid4())}),
            content_type='application/json')

    def buat(self, user=None, layanan='perawat', ttd=True, **payload):
        user = user or self.nurse_b
        res = self.cppt(user, 'cppt_create', {
            'service_id': self.layanan[layanan].pk, 'format_code': 'SOAP',
            'payload': {**SOAP, **payload}})
        self.assertEqual(res.status_code, 200, res.content)
        pk = res.json()['cppt_id']
        if ttd:
            res = self.cppt(user, 'cppt_sign', {
                'note_id': pk, 'note_version': 1, 'ttd_image': PNG_DATA_URL,
                'credential_confirmed': True})
            self.assertEqual(res.status_code, 200, res.content)
        return CPPT.objects.get(pk=pk)

    def verifikasi(self, note, user=None):
        note.refresh_from_db()
        res = self.cppt(user or self.dpjp_b, 'cppt_verify',
                        {'note_id': note.pk, 'note_version': note.version})
        self.assertEqual(res.status_code, 200, res.content)

    def koreksi(self, note, user=None, reason='Salah menulis rencana.', **payload):
        note.refresh_from_db()
        res = self.cppt(user or self.nurse_b, 'cppt_correct', {
            'note_id': note.pk, 'note_version': note.version, 'payload': {**SOAP, **payload},
            'reason': reason})
        self.assertEqual(res.status_code, 200, res.content)
        note.refresh_from_db()

    def teks_rm(self):
        self.client.force_login(self.dpjp_b)
        res = self.client.get(reverse('pasien:bedah_rm_lengkap_pdf', args=[self.visit_b.pk]))
        self.assertEqual(res.status_code, 200)
        return ' '.join(teks_pdf(res.content).split())


# ── 1. CPPT menunggu verifikasi menahan penutupan ────────────────────────────

class PenutupanCpptTest(G1Base):
    def menunggu(self):
        return [k for k in bedah_penutupan.kurang_penutupan(self.visit_b, self.workflow())
                if 'verifikasi DPJP' in k['teks']]

    def tanda(self):
        self.aksi('sign', {'section': 'MEDIS',
                           'asuhan': bedah_penutupan.penanda_asuhan(self.visit_b)})

    def test_masuk_daftar_kurang_dengan_tautan_ke_catatannya(self):
        self.isi_langkah_1_sampai_9()
        note = self.buat()
        butir, = self.menunggu()
        self.assertEqual((butir['langkah'], butir['url']),
                         (9, f'?step=9&lapis=12#cppt-note-{note.pk}'))
        self.assertIn('Perawat', butir['teks'])
        self.assertIn(f'id="cppt-note-{note.pk}"', self.html(step=9))
        self.verifikasi(note)
        self.assertEqual(self.menunggu(), [])

    def test_draf_belum_ditandatangani_tidak_menahan(self):
        self.isi_langkah_1_sampai_9()
        self.buat(ttd=False)
        self.assertEqual(self.menunggu(), [])

    def test_menahan_final_sampai_diverifikasi(self):
        self.isi_langkah_1_sampai_9()
        self.simpan10(LANGKAH10)
        note = self.buat()
        self.tanda()
        with self.assertRaises(WorkflowValidation) as ctx:
            self.aksi('finalize', {'resume': 'Kontrol.'})
        self.assertIn('menunggu verifikasi DPJP', ' '.join(ctx.exception.errors['finalisasi']))
        self.assertNotEqual(self.workflow().status, 'FINAL')
        self.verifikasi(note)
        self.tanda()
        self.aksi('finalize', {'resume': 'Kontrol.'})
        self.assertEqual(self.workflow().status, 'FINAL')


# ── 2. Rekam medis lengkap tidak membuang catatan beraddendum ────────────────

class RekamMedisAddendumTest(G1Base):
    def test_beraddendum_tercetak_dengan_isi_asal_alasan_dan_penanda(self):
        self.isi_langkah_1_sampai_9()
        note = self.buat(plan='Rawat luka asal.')
        self.verifikasi(note)
        self.koreksi(note, plan='Ganti balutan baru.')
        isi = self.teks_rm()
        for teks in ('Rawat luka asal.', 'Ganti balutan baru.', 'Salah menulis rencana.',
                     'Belum diverifikasi ulang DPJP'):
            self.assertIn(teks, isi)
        self.verifikasi(note)
        isi = self.teks_rm()
        self.assertNotIn('Belum diverifikasi', isi)
        self.assertIn('Rawat luka asal.', isi)
        self.assertIn('Salah menulis rencana.', isi)

    def test_tanpa_verifikasi_dan_tanpa_addendum_tetap_tidak_dimuat(self):
        self.isi_langkah_1_sampai_9()
        self.buat(plan='Belum disahkan sama sekali.')
        self.assertNotIn('Belum disahkan sama sekali.', self.teks_rm())


# ── 3. Dokter bukan DPJP hanya menulis CPPT ──────────────────────────────────

class DokterBukanDpjpTest(G1Base):
    def test_menulis_cppt_dan_tetap_diverifikasi_dpjp(self):
        self.isi_langkah_1_sampai_9()
        note = self.buat(self.pendamping_b, 'pendamping')
        self.assertEqual((note.status, note.verifikasi_dpjp), ('SIGNED', False))
        res = self.cppt(self.pendamping_b, 'cppt_verify',
                        {'note_id': note.pk, 'note_version': note.version})
        self.assertEqual(res.status_code, 403, res.content)
        self.koreksi(note, user=self.pendamping_b, plan='Rencana dikoreksi.')
        self.verifikasi(note)
        note.refresh_from_db()
        self.assertTrue(note.verifikasi_dpjp)

    def test_isian_dan_tindakan_langkah_9_tetap_ditolak(self):
        self.isi_langkah_1_sampai_9()
        with self.assertRaises(PermissionDenied):
            self.simpan(9, {'cppt_ringkas': 'Ditulis dokter lain.'}, self.pendamping_b)
        with self.assertRaises(PermissionDenied):
            tindakan_poli.catat_tindakan(self.visit_b, self.pendamping_b,
                                         {'permintaan_id': str(uuid.uuid4())})
        html = self.html(self.pendamping_b, step=9)
        self.assertIn('data-poli-cppt-form', html)
        self.assertIn('CPPT tetap dapat ditulis', html)

    def test_tanpa_kewenangan_klinis_tetap_ditolak(self):
        self.isi_langkah_1_sampai_9()
        lain = self._account('dokter_tanpa_spk_g1', 'DOKTER_UMUM', self.unit_b)
        res = self.cppt(lain, 'cppt_create', {
            'service_id': self.layanan['pendamping'].pk, 'format_code': 'SOAP',
            'payload': dict(SOAP)})
        self.assertIn(res.status_code, (400, 403), res.content)
        self.assertEqual(CPPT.objects.count(), 0)


# ── 4. Peran pencatat ────────────────────────────────────────────────────────

class PeranPencatatTest(G1Base):
    def setUp(self):
        super().setUp()
        self.isi_langkah_1_sampai_9()

    def test_entri_atas_instruksi_tersimpan_dengan_nama_dan_tampil(self):
        note = self.buat(instruksi_dari=str(self.dpjp_b.pk))
        instruksi = note.structured_content['instruksi']
        self.assertEqual(instruksi['pemberi_id'], self.dpjp_b.pk)
        self.assertTrue(instruksi['pemberi_nama'])
        self.assertIn(f'Entri atas instruksi/delegasi: {instruksi["pemberi_nama"]}',
                      self.html(step=9))
        self.verifikasi(note)
        self.assertIn('Entri atas instruksi/delegasi', self.teks_rm())

    def test_tanpa_pilihan_berarti_pencatat_langsung(self):
        note = self.buat(instruksi_dari='')
        self.assertNotIn('instruksi', note.structured_content)
        self.assertIn('Pencatat langsung', self.html(step=9))

    def test_pemberi_di_luar_tim_atau_isian_bebas_ditolak(self):
        for isian in ({'instruksi_dari': str(self.pendamping_b.pk)},
                      {'instruksi_dari': str(self.nurse_b.pk)},
                      {'instruksi_dari': 'abc'},
                      {'instruksi': {'pemberi_id': self.dpjp_b.pk, 'pemberi_nama': 'Nama lain'}}):
            with self.subTest(isian=list(isian.values())):
                res = self.cppt(self.nurse_b, 'cppt_create', {
                    'service_id': self.layanan['perawat'].pk, 'format_code': 'SOAP',
                    'payload': {**SOAP, **isian}})
                self.assertEqual(res.status_code, 400, res.content)
        self.assertEqual(CPPT.objects.count(), 0)

    def test_tidak_menambah_kewenangan(self):
        res = self.cppt(self.gizi_g1, 'cppt_create', {
            'service_id': self.layanan['perawat'].pk, 'format_code': 'SOAP',
            'payload': {**SOAP, 'instruksi_dari': str(self.dpjp_b.pk)}})
        self.assertIn(res.status_code, (400, 403), res.content)
        self.assertEqual(CPPT.objects.count(), 0)

    def test_simpan_draf_mempertahankan_atau_menghapus_pilihan(self):
        note = self.buat(ttd=False, instruksi_dari=str(self.dpjp_b.pk))
        res = self.cppt(self.nurse_b, 'cppt_save', {
            'note_id': note.pk, 'note_version': 1, 'payload': dict(SOAP)})
        self.assertEqual(res.status_code, 200, res.content)
        note.refresh_from_db()
        self.assertEqual(note.structured_content['instruksi']['pemberi_id'], self.dpjp_b.pk)
        res = self.cppt(self.nurse_b, 'cppt_save', {
            'note_id': note.pk, 'note_version': 2, 'payload': {**SOAP, 'instruksi_dari': ''}})
        self.assertEqual(res.status_code, 200, res.content)
        note.refresh_from_db()
        self.assertNotIn('instruksi', note.structured_content)

    def test_addendum_tidak_mengubah_peran_pencatat(self):
        note = self.buat(instruksi_dari=str(self.dpjp_b.pk))
        asli = note.structured_content['instruksi']
        self.koreksi(note, plan='Rencana baru.',
                     instruksi={'pemberi_id': 999999, 'pemberi_nama': 'Nama lain'})
        self.assertEqual(note.structured_content['instruksi'], asli)
        self.koreksi(note, plan='Rencana ketiga.', instruksi_dari='')
        self.assertEqual(note.structured_content['instruksi'], asli)

    def test_formulir_memuat_tim_asuhan_dan_jantung_tidak_berubah(self):
        html = self.html(self.nurse_b, step=9)
        awal = html.index('data-cppt-pencatat')
        pilihan = html[awal:html.index('</select>', awal)]
        self.assertIn(f'<option value="{self.dpjp_b.pk}">', pilihan)
        self.assertNotIn(f'<option value="{self.nurse_b.pk}">', pilihan)
        jantung = self.html(self.dpjp_user, step=9, visit=self.visit)
        self.assertNotIn('data-cppt-pencatat', jantung)


# ── 5. Antrean verifikasi DPJP ───────────────────────────────────────────────

class AntreanVerifikasiTest(G1Base):
    def setUp(self):
        super().setUp()
        self.isi_langkah_1_sampai_9()
        self.note = self.buat()

    def antrean(self, user=None):
        self.client.force_login(user or self.dpjp_b)
        return self.client.get(reverse('pasien:poli_verifikasi_cppt'))

    def tautan(self):
        return (f'href="{reverse("pasien:poli_workflow", args=[self.visit_b.pk])}'
                f'?step=9&amp;lapis=12#cppt-note-{self.note.pk}"')

    def test_dpjp_melihat_hitung_mundur_dan_tautan_ke_catatan(self):
        res = self.antrean()
        self.assertEqual(res.status_code, 200)
        html = res.content.decode()
        self.assertIn(self.tautan(), html)
        self.assertIn('data-cppt-countdown="', html)
        self.assertIn('Sisa ', html)
        self.assertIn(self.patient_b.nama_lengkap, html)
        self.assertNotIn('data-poli-verify', html, 'verifikasi tetap satu per satu di catatannya')

    def test_lewat_batas_ditandai(self):
        CPPT.objects.filter(pk=self.note.pk).update(
            verifikasi_due_at=timezone.now() - timedelta(hours=1))
        self.assertIn('Lewat batas 24 jam', self.antrean().content.decode())

    def test_hanya_milik_dpjp_yang_masuk(self):
        lain = self.antrean(self.pendamping_b)
        self.assertEqual(lain.status_code, 200)
        self.assertNotIn(f'#cppt-note-{self.note.pk}', lain.content.decode())
        self.assertEqual(self.antrean(self.nurse_b).status_code, 403)

    def test_hilang_sesudah_diverifikasi(self):
        self.verifikasi(self.note)
        self.assertNotIn(f'#cppt-note-{self.note.pk}', self.antrean().content.decode())

    def test_dasbor_rawat_jalan_menautkan_antrean_dengan_jumlah(self):
        url = reverse('pasien:poli_verifikasi_cppt')
        self.client.force_login(self.dpjp_b)
        res = self.client.get(reverse('pasien:rajal_dashboard'))
        self.assertContains(res, f'href="{url}"')
        self.assertContains(res, 'CPPT menunggu verifikasi (1)')
        self.client.force_login(self.nurse_b)
        self.assertNotContains(self.client.get(reverse('pasien:rajal_dashboard')), url)


# ── 6. Persetujuan tindakan bertanda tangan ──────────────────────────────────

class ConsentTindakanTtdTest(G1Base):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        from pasien.tindakan_models import TindakanPoliMaster
        cls.master = TindakanPoliMaster.objects.create(
            kode='uji-ttd', nama='Eksisi uji', perawat_peran='ASISTENSI',
            tujuan='Mengangkat benjolan', risiko='Perdarahan <b>ringan</b>')

    def isian(self, **tambahan):
        data = {'master_kode': 'uji-ttd', 'jenis': 'persetujuan', 'pemberi': 'Pemberi Uji',
                'hubungan': '', 'saksi': '', 'alasan_penolakan': '', 'ttd_penanda': 'PASIEN',
                'ttd_pasien_wali': PNG_DATA_URL, 'ttd_saksi': '', 'ttd_dokter': PNG_DATA_URL}
        data.update(tambahan)
        return data

    def kirim(self, user=None, **tambahan):
        self.client.force_login(user or self.dpjp_b)
        return self.client.post(
            reverse('pasien:poli_consent_tindakan_simpan', args=[self.visit_b.pk]),
            self.isian(**tambahan))

    def cetak(self, user=None, visit=None, **param):
        self.client.force_login(user or self.dpjp_b)
        return self.client.get(
            reverse('pasien:poli_consent_cetak', args=[(visit or self.visit_b).pk]), param)

    def rekam(self):
        from pasien.tindakan_models import ConsentTindakanPoli
        return ConsentTindakanPoli.objects.order_by('pk')

    def test_persetujuan_tersimpan_dan_cetak_menampilkan_tanda_tangan(self):
        res = self.kirim()
        rekam, = self.rekam()
        self.assertRedirects(
            res, f'{reverse("pasien:poli_consent_cetak", args=[self.visit_b.pk])}?rekam={rekam.pk}',
            fetch_redirect_response=False)
        self.assertEqual(sorted(t.penanda for t in rekam.ttd.all()), ['DOKTER', 'PASIEN'])
        html = self.cetak(rekam=rekam.pk).content.decode()
        self.assertEqual(html.count('src="data:image/png;base64,'), 2)
        self.assertIn('PERSETUJUAN TINDAKAN KEDOKTERAN', html)
        self.assertIn('Perdarahan &lt;b&gt;ringan&lt;/b&gt;', html)
        self.assertIn('Pemberi Uji', html)
        self.assertNotIn('data-ttd-consent-kanvas', html)

    def test_penolakan_oleh_wali(self):
        self.kirim(jenis='penolakan', ttd_penanda='WALI', hubungan='Anak',
                   alasan_penolakan='Ingin berunding dulu.')
        rekam, = self.rekam()
        self.assertTrue(rekam.penolakan)
        html = self.cetak(rekam=rekam.pk).content.decode()
        self.assertIn('PENOLAKAN TINDAKAN KEDOKTERAN', html)
        self.assertIn('MENOLAK', html)
        self.assertIn('Ingin berunding dulu.', html)
        self.assertIn('Tanda tangan wali', html)

    def test_isi_yang_ditandatangani_dibekukan(self):
        self.kirim()
        rekam, = self.rekam()
        type(self.master).objects.filter(pk=self.master.pk).update(tujuan='Tujuan diubah kemudian')
        html = self.cetak(rekam=rekam.pk).content.decode()
        self.assertIn('Mengangkat benjolan', html)
        self.assertNotIn('Tujuan diubah kemudian', html)

    def test_isian_kurang_ditolak_tanpa_menyimpan(self):
        for tambahan in ({'ttd_pasien_wali': ''}, {'ttd_dokter': ''},
                         {'ttd_penanda': 'WALI'}, {'ttd_saksi': PNG_DATA_URL},
                         {'jenis': 'lain'}, {'pemberi': ' '}, {'master_kode': 'tidak-ada'},
                         {'ttd_dokter': 'data:image/png;base64,AAAA'}):
            with self.subTest(isian=list(tambahan)):
                res = self.kirim(**tambahan)
                self.assertEqual(res.status_code, 400)
        self.assertEqual(self.rekam().count(), 0)

    def test_saksi_wajib_bila_diatur(self):
        with override_settings(POLI_CONSENT_TTD_WAJIB=True):
            self.assertEqual(self.kirim().status_code, 400)
            res = self.kirim(ttd_saksi=PNG_DATA_URL, saksi='Saksi Uji')
        self.assertEqual(res.status_code, 302, res.content)
        rekam, = self.rekam()
        self.assertEqual(rekam.ttd.count(), 3)

    def test_hanya_dpjp_dan_sebelum_final(self):
        for user in (self.nurse_b, self.pendamping_b, self.kasir_b):
            with self.subTest(user.username):
                self.assertEqual(self.kirim(user).status_code, 403)
        IgdAssessmentWorkflow.objects.update_or_create(
            kunjungan=self.visit_b, defaults={'status': 'FINAL'})
        self.assertIn(self.kirim().status_code, (403, 409))
        self.assertEqual(self.rekam().count(), 0)

    def test_kunjungan_ditutup_ditolak(self):
        type(self.visit_b).objects.filter(pk=self.visit_b.pk).update(status='PULANG')
        self.assertIn(self.kirim().status_code, (403, 409))
        self.assertEqual(self.rekam().count(), 0)

    def test_kiriman_ganda_tidak_menggandakan(self):
        self.kirim()
        self.kirim()
        self.assertEqual(self.rekam().count(), 1)
        self.kirim(jenis='penolakan')
        self.assertEqual(self.rekam().count(), 2, 'keputusan baru adalah catatan baru')

    def test_cetak_tanpa_tanda_tangan_layar_tetap_bisa(self):
        dpjp = self.cetak(tindakan='uji-ttd', jenis='persetujuan').content.decode()
        self.assertIn('class="garis"', dpjp)
        self.assertEqual(dpjp.count('data-ttd-consent-kanvas'), 3)
        self.assertIn('js/poli-ttd-consent.js', dpjp)
        perawat = self.cetak(self.nurse_b, tindakan='uji-ttd', jenis='persetujuan').content.decode()
        self.assertIn('class="garis"', perawat)
        self.assertNotIn('data-ttd-consent-kanvas', perawat)

    def test_catatan_kunjungan_lain_tidak_terbuka(self):
        self.kirim()
        rekam, = self.rekam()
        lain = self.visit_bedah('QA-BDH-G1')
        self.assertEqual(self.cetak(visit=lain, rekam=rekam.pk).status_code, 404)
        self.assertEqual(self.cetak(rekam='abc').status_code, 404)

    def test_terarsip_di_panel_rekam_medis_dan_daftar_dokumen(self):
        self.isi_langkah_1_sampai_9()
        self.kirim()
        rekam, = self.rekam()
        url = f'{reverse("pasien:poli_consent_cetak", args=[self.visit_b.pk])}?rekam={rekam.pk}'
        self.assertIn(f'href="{url}"', self.html(step=9))
        self.assertIn('Eksisi uji', self.teks_rm())
        self.assertIn(url, [d['url'] for d in bedah_dokumen.tautan_tambahan(self.visit_b, self.workflow())])
        self.assertTrue(bedah_dokumen.sumber_ada('HPK', self.visit_b, self.workflow()))


# ── 7. Draf lokal CPPT ───────────────────────────────────────────────────────

class DrafLokalCpptTest(G1Base):
    def baca_js(self, nama):
        return Path(settings.BASE_DIR, 'static', 'js', nama).read_text(encoding='utf-8')

    def test_formulir_cppt_punya_penanda_status_draf(self):
        self.isi_langkah_1_sampai_9()
        html = self.html(self.nurse_b, step=9)
        form = html[html.index('data-poli-cppt-form'):]
        self.assertIn('data-cppt-draf-status', form[:form.index('</form>')])
        self.assertIn('js/poli-draf-lokal.js', html)

    def test_skrip_draf_mencakup_cppt_dan_simpan_memberi_tahu(self):
        self.assertIn('[data-poli-cppt-form]', self.baca_js('poli-draf-lokal.js'))
        cppt = self.baca_js('poli-cppt.js')
        for peristiwa in ('poli:draf-tersimpan', 'poli:draf-gagal-kirim'):
            self.assertIn(peristiwa, cppt)


# ── Temuan kecil tinjauan sebelumnya ─────────────────────────────────────────

class TemuanKecilTest(G1Base):
    def test_yang_sesuai_tidak_tampil_bila_daftarnya_kosong(self):
        # Kode klasifikasi yang tidak dikenal (draf lama) tidak punya disposisi yang sesuai.
        IgdAssessmentWorkflow.objects.create(
            kunjungan=self.visit_b, origin_unit=self.unit_b, service_line=BEDAH,
            draft_payload={'8': {'klasifikasi_urgensi_bedah': 'KODE_LAMA'},
                           '10': {'disposisi_bedah': 'PULANG'}})
        sebab = bedah_penutupan.konteks_langkah10(self.visit_b, self.workflow())['sebab']
        self.assertIn('KODE_LAMA', sebab)
        self.assertNotIn('Yang sesuai', sebab)
        self.assertIn('sesuai.length', self.baca_js('poli-bedah-langkah10.js'))

    def baca_js(self, nama):
        return Path(settings.BASE_DIR, 'static', 'js', nama).read_text(encoding='utf-8')

    def test_tanda_tangan_tanpa_penanda_asuhan_ditolak_dengan_pesan_muat_ulang(self):
        self.isi_langkah_1_sampai_9()
        self.simpan10(LANGKAH10)
        with self.assertRaises(WorkflowConflict) as ctx:
            perform_action(self.visit_b.pk, self.dpjp_b, 'sign', {'section': 'MEDIS'},
                           self.versi(), str(uuid.uuid4()), service_line=BEDAH)
        self.assertIn('Muat ulang', str(ctx.exception))
        self.assertEqual(self.workflow().signatures, {})

    def test_usulan_dan_konfirmasi_finalisasi_ikut_disegarkan(self):
        self.isi_langkah_1_sampai_9()
        self.assertIn('data-l10-kotak-usulan', self.html())
        js = self.baca_js('poli-bedah-langkah10.js')
        self.assertIn('data-l10-kotak-usulan', js)
        self.assertIn('data-poli-konfirmasi', js)

    def test_belum_ada_isian_tanpa_lapis(self):
        butir = [k for k in bedah_penutupan.kurang_penutupan(self.visit_b, None)
                 if k['teks'].endswith('belum ada isian')]
        self.assertTrue(butir)
        for item in butir:
            self.assertNotIn('lapis', item['url'])
            self.assertNotIn('Lapis', item['teks'])
            self.assertEqual(item['url'], f'?step={item["langkah"]}')
