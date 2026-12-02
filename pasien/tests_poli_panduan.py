"""Task 16: panel fokus per profesi, PDF contoh CPPT, dan tombol cetak surat kontrol."""
from io import BytesIO

from django.test import override_settings
from django.urls import reverse
from pypdf import PdfReader

from pasien.pdf_utils import generate_contoh_cppt_pdf
from pasien.services import cppt_panduan
from pasien.tests_poli_workflow import TEST_STORAGES, PoliFixture


def _teks_pdf(data):
    return '\n'.join(halaman.extract_text() or '' for halaman in PdfReader(BytesIO(data)).pages)


@override_settings(STORAGES=TEST_STORAGES, POLI_JANTUNG_WORKFLOW_ENABLED=True)
class PanduanCpptTest(PoliFixture):
    def _buka_langkah9(self):
        self.client.force_login(self.dpjp_user)
        return self.client.get(reverse('pasien:poli_workflow', args=[self.visit.pk]), {'step': 9})

    def test_panel_memuat_lima_profesi(self):
        tanggapan = self._buka_langkah9()
        self.assertContains(tanggapan, 'Fokus catatan per profesi')
        for profesi, fokus, ketentuan in cppt_panduan.FOKUS_PROFESI:
            self.assertContains(tanggapan, profesi)
            self.assertContains(tanggapan, fokus.split(',')[0])
        self.assertEqual(len(cppt_panduan.FOKUS_PROFESI), 5)

    def test_tabel_fokus_sama_dengan_spesifikasi(self):
        profesi = [baris[0] for baris in cppt_panduan.FOKUS_PROFESI]
        self.assertEqual(profesi, [
            'Dokter (DPJP / Umum)', 'Perawat dan Ners', 'Apoteker',
            'Nutrisionis / Dietisien', 'Fisioterapis / Nakes Lain',
        ])

    def test_pdf_contoh_berlabel_contoh(self):
        teks = _teks_pdf(generate_contoh_cppt_pdf())
        self.assertIn('CONTOH PENGISIAN, BUKAN DATA PASIEN', teks)
        self.assertIn('Ny. Arima', teks)
        self.assertIn('I50.9', teks)
        self.assertIn('perlu konfirmasi koder', teks)

    def test_unduh_pdf_contoh_butuh_akses_episode(self):
        alamat = reverse('pasien:poli_cppt_contoh_pdf', args=[self.visit.pk])
        self.client.force_login(self.dpjp_user)
        tanggapan = self.client.get(alamat)
        self.assertEqual(tanggapan.status_code, 200)
        self.assertEqual(tanggapan['Content-Type'], 'application/pdf')
        self.assertTrue(tanggapan.content.startswith(b'%PDF'))
        self.client.logout()
        self.assertNotEqual(self.client.get(alamat).status_code, 200)

    def test_tautan_contoh_pdf_ada_di_halaman(self):
        tanggapan = self._buka_langkah9()
        self.assertContains(tanggapan, reverse('pasien:poli_cppt_contoh_pdf', args=[self.visit.pk]))
        self.assertContains(tanggapan, 'Contoh pengisian CPPT (PDF)')


@override_settings(STORAGES=TEST_STORAGES, POLI_JANTUNG_WORKFLOW_ENABLED=True)
class Lapis2TindakanLangkah9Test(PoliFixture):
    """Task 17: rencana tindakan Lapis 2 tersedia dan tervalidasi di Langkah 9."""

    def _simpan(self, user, baris, versi=0):
        from pasien.services.igd_assessment_workflow import save_step
        return save_step(self.visit.pk, user, 9, {'rencana_tindakan': baris}, versi,
                         service_line='RAJAL_JANTUNG')

    def test_lapis2_langkah9_tersedia(self):
        self.client.force_login(self.dpjp_user)
        tanggapan = self.client.get(reverse('pasien:poli_workflow', args=[self.visit.pk]),
                                    {'step': 9, 'lapis': 'L12'})
        self.assertContains(tanggapan, 'data-poli-lapis2')
        self.assertContains(tanggapan, 'Tindakan Invasif')
        self.assertContains(tanggapan, 'Nakes Lain')
        self.assertContains(tanggapan, 'poli-lapis2.js')

    def test_dpjp_menyimpan_lebih_dari_satu_baris(self):
        from pasien.models import IgdAssessmentWorkflow
        self._simpan(self.dpjp_user, [
            {'kategori': 'NON_INVASIF', 'subjenis': 'IMAGING', 'pelaksana': 'DOKTER',
             'detail': {'jenis_pemeriksaan': ['TTE'], 'status_hasil': 'LANGSUNG_DIBACA'}},
            {'kategori': 'NON_FARMAKOLOGIS', 'subjenis': 'KONSELING_NUTRISI', 'pelaksana': 'NAKES_LAIN',
             'detail': {}},
        ])
        tersimpan = IgdAssessmentWorkflow.objects.get(kunjungan=self.visit).draft_payload['9']
        self.assertEqual(len(tersimpan['rencana_tindakan']), 2)

    def test_invasif_tanpa_consent_ditolak_server(self):
        from pasien.services.igd_assessment_workflow import WorkflowValidation
        with self.assertRaises(WorkflowValidation) as ctx:
            self._simpan(self.dpjp_user, [
                {'kategori': 'INVASIF', 'subjenis': 'PCI', 'pelaksana': 'DOKTER',
                 'detail': {'status_pelaksanaan': 'DIJADWALKAN_CATH_LAB', 'informed_consent': False}},
            ])
        self.assertIn('informed consent', str(ctx.exception.errors).lower())

    def test_perawat_tidak_boleh_mengubah_rencana_tindakan(self):
        from django.core.exceptions import PermissionDenied
        from pasien.services.igd_assessment_workflow import WorkflowValidation
        with self.assertRaises((PermissionDenied, WorkflowValidation)):
            self._simpan(self.nurse, [
                {'kategori': 'NON_FARMAKOLOGIS', 'subjenis': 'RUJUKAN', 'pelaksana': 'PERAWAT', 'detail': {}},
            ])


@override_settings(STORAGES=TEST_STORAGES, POLI_JANTUNG_WORKFLOW_ENABLED=True)
class PanelKananKontekstualTest(PoliFixture):
    """Task 18: panel pendukung kanan mengikuti jenis tindakan, lampiran aman."""

    PNG = (b'\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01\x00\x00\x00\x01\x08\x02\x00\x00\x00'
           b'\x90wS\xde\x00\x00\x00\x0cIDATx\x9cc\xf8\xff\xff?\x00\x05\xfe\x02\xfe\xa7\x9a\xa0\xa0\x00'
           b'\x00\x00\x00IEND\xaeB`\x82')

    def _unggah(self, nama, isi, user=None):
        import hashlib
        from django.core.files.uploadedfile import SimpleUploadedFile
        self.client.force_login(user or self.dpjp_user)
        return self.client.post(reverse('pasien:poli_lampiran_upload', args=[self.visit.pk]), {
            'jenis': 'PENUNJANG', 'filename': nama, 'size': str(len(isi)),
            'sha256': hashlib.sha256(isi).hexdigest(), 'file': SimpleUploadedFile(nama, isi),
        })

    def _rencana(self, baris):
        from pasien.services.igd_assessment_workflow import save_step
        save_step(self.visit.pk, self.dpjp_user, 9, {'rencana_tindakan': baris}, 0,
                  service_line='RAJAL_JANTUNG')

    def test_unggah_dua_berkas(self):
        from pasien.models import LampiranAsesmen
        self.assertEqual(self._unggah('ekg.pdf', b'%PDF-1.4\n%a\n').status_code, 200)
        self.assertEqual(self._unggah('foto.png', self.PNG).status_code, 200)
        self.assertEqual(
            sorted(LampiranAsesmen.objects.values_list('nama_asli', flat=True)),
            ['ekg.pdf', 'foto.png'])

    def test_pdf_dilihat_apa_adanya_dan_gambar_diekspor_ke_pdf(self):
        from pasien.models import LampiranAsesmen
        self._unggah('ekg.pdf', b'%PDF-1.4\n%a\n')
        self._unggah('foto.png', self.PNG)
        pdf = LampiranAsesmen.objects.get(nama_asli='ekg.pdf')
        gambar = LampiranAsesmen.objects.get(nama_asli='foto.png')
        lihat = self.client.get(reverse('pasien:poli_lampiran_unduh', args=[self.visit.pk, pdf.pk]))
        self.assertEqual(lihat.status_code, 200)
        self.assertEqual(lihat['Content-Type'], 'application/pdf')
        self.assertTrue(lihat['Content-Disposition'].startswith('inline'))
        self.assertEqual(lihat.content, b'%PDF-1.4\n%a\n')
        unduh = self.client.get(
            reverse('pasien:poli_lampiran_unduh', args=[self.visit.pk, gambar.pk]), {'mode': 'unduh'})
        self.assertEqual(unduh.status_code, 200)
        self.assertTrue(unduh.content.startswith(b'%PDF'))
        self.assertTrue(unduh['Content-Disposition'].startswith('attachment'))
        self.assertIn('foto.pdf', unduh['Content-Disposition'])

    def test_unduh_lampiran_kunjungan_lain_ditolak(self):
        from pasien.models import LampiranAsesmen
        lain = self.make_visit('QA-LAIN-001')
        milik_lain = LampiranAsesmen.objects.create(
            kunjungan=lain, jenis='LAINNYA', file='asesmen/x.pdf', nama_asli='rahasia.pdf', ukuran=1)
        self.client.force_login(self.dpjp_user)
        tanggapan = self.client.get(
            reverse('pasien:poli_lampiran_unduh', args=[self.visit.pk, milik_lain.pk]))
        self.assertEqual(tanggapan.status_code, 404)

    def test_unduh_butuh_login_dan_akses_episode(self):
        from pasien.models import LampiranAsesmen
        self._unggah('ekg.pdf', b'%PDF-1.4\n%a\n')
        lampiran = LampiranAsesmen.objects.get()
        alamat = reverse('pasien:poli_lampiran_unduh', args=[self.visit.pk, lampiran.pk])
        self.client.logout()
        self.assertNotEqual(self.client.get(alamat).status_code, 200)

    def test_consent_memuat_jenis_tindakan(self):
        self._rencana([{
            'kategori': 'INVASIF', 'subjenis': 'PCI', 'pelaksana': 'DOKTER',
            'detail': {'status_pelaksanaan': 'DIJADWALKAN_CATH_LAB', 'informed_consent': True},
        }])
        self.client.force_login(self.dpjp_user)
        tanggapan = self.client.get(reverse('pasien:poli_consent_cetak', args=[self.visit.pk]))
        self.assertContains(tanggapan, 'Rencana tindakan (Lapis 2)')
        self.assertContains(tanggapan, 'Intervensi Koroner Perkutan (PCI)')
        self.assertContains(tanggapan, self.visit.pasien.nama_lengkap)

    def test_panel_menegaskan_consent_untuk_tindakan_invasif(self):
        self._rencana([{
            'kategori': 'INVASIF', 'subjenis': 'PCI', 'pelaksana': 'DOKTER',
            'detail': {'status_pelaksanaan': 'DIJADWALKAN_CATH_LAB', 'informed_consent': True},
        }])
        self.client.force_login(self.dpjp_user)
        tanggapan = self.client.get(reverse('pasien:poli_workflow', args=[self.visit.pk]), {'step': 9})
        self.assertContains(tanggapan, 'data-poli-consent-wajib')
        self.assertContains(tanggapan, 'Mengikuti rencana tindakan')


@override_settings(STORAGES=TEST_STORAGES, POLI_JANTUNG_WORKFLOW_ENABLED=True)
class ResepHalamanPoliTest(PoliFixture):
    """Task 21: keterangan aturan interaksi tampil di komposer e-resep Langkah 9."""

    def test_keterangan_aturan_interaksi_kosong_tampil(self):
        from klinis.models import MedicationPolicy
        MedicationPolicy.objects.update(active=False)
        self.client.force_login(self.dpjp_user)
        tanggapan = self.client.get(reverse('pasien:poli_workflow', args=[self.visit.pk]), {'step': 9})
        self.assertContains(tanggapan, 'Aturan interaksi obat belum diisi')
        self.assertContains(tanggapan, 'data-poli-interaksi-kosong')

