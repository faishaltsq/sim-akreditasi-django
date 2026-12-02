"""Task 19: QR pengesahan CPPT dengan token bertanda tangan."""
import uuid

from django.core import signing
from django.test import override_settings
from django.urls import reverse

from pasien.models import CpptRevision
from pasien.services import cppt_pengesahan
from pasien.tests_poli_langkah9_f6 import Langkah9Fixture
from pasien.tests_poli_workflow import TEST_STORAGES


@override_settings(POLI_JANTUNG_WORKFLOW_ENABLED=True, STORAGES=TEST_STORAGES)
class PengesahanCpptTest(Langkah9Fixture):
    def _catatan_bertanda_tangan(self):
        note = self.create_note()
        self.sign_note(note)
        note.refresh_from_db()
        revisi = CpptRevision.objects.filter(note=note).order_by('-version').first()
        return note, revisi

    def _alamat(self, note, revisi):
        token = cppt_pengesahan.buat_token('TTE', note.pk, revisi.version, revisi.digest)
        return reverse('pasien:poli_cppt_pengesahan', args=[token]), token

    def test_halaman_menampilkan_penanda_tangan(self):
        note, revisi = self._catatan_bertanda_tangan()
        alamat, _ = self._alamat(note, revisi)
        self.client.force_login(self.doctor)
        tanggapan = self.client.get(alamat)
        self.assertEqual(tanggapan.status_code, 200)
        self.assertContains(tanggapan, 'Isi catatan cocok dengan revisi')
        self.assertContains(tanggapan, self.visit.no_kunjungan)
        self.assertContains(tanggapan, 'Belum tercatat')
        self.assertContains(tanggapan, revisi.digest[:16])

    def test_token_diubah_ditolak(self):
        note, revisi = self._catatan_bertanda_tangan()
        _, token = self._alamat(note, revisi)
        rusak = token[:-3] + ('AAA' if not token.endswith('AAA') else 'BBB')
        self.client.force_login(self.doctor)
        tanggapan = self.client.get(reverse('pasien:poli_cppt_pengesahan', args=[rusak]))
        self.assertEqual(tanggapan.status_code, 400)
        self.assertContains(tanggapan, 'tidak sah', status_code=400)
        self.assertNotContains(tanggapan, self.visit.no_kunjungan, status_code=400)

    def test_token_dengan_digest_lain_tidak_cocok(self):
        note, revisi = self._catatan_bertanda_tangan()
        token = cppt_pengesahan.buat_token('TTE', note.pk, revisi.version, 'f' * 64)
        self.client.force_login(self.doctor)
        tanggapan = self.client.get(reverse('pasien:poli_cppt_pengesahan', args=[token]))
        self.assertContains(tanggapan, 'TIDAK cocok')

    def test_token_tanda_tangan_fitur_lain_ditolak(self):
        token = signing.dumps({'j': 'TTE', 'n': 1, 'v': 1, 'd': 'x'}, salt='garam-lain')
        self.client.force_login(self.doctor)
        tanggapan = self.client.get(reverse('pasien:poli_cppt_pengesahan', args=[token]))
        self.assertEqual(tanggapan.status_code, 400)

    def test_tanpa_login_ditolak(self):
        note, revisi = self._catatan_bertanda_tangan()
        alamat, _ = self._alamat(note, revisi)
        self.client.logout()
        tanggapan = self.client.get(alamat)
        self.assertNotEqual(tanggapan.status_code, 200)

    def test_tanpa_hak_baca_ditolak(self):
        from django.contrib.auth.models import User
        from accounts.models import UserProfile
        from akreditasi.models import UnitKerja
        note, revisi = self._catatan_bertanda_tangan()
        alamat, _ = self._alamat(note, revisi)
        # POLI-PD adalah induk POLI-JANTUNG pada data seed, jadi bukan unit asing.
        unit_lain = UnitKerja.objects.create(code='QA-UNIT-LAIN', name='Unit Lain QA', level=3)
        asing = User.objects.create_user('asing-pengesahan', password='fixture-only')
        UserProfile.objects.update_or_create(user=asing, defaults={
            'role': 'STAF_NAKES', 'profesi': 'PERAWAT', 'unit_kerja': unit_lain})
        self.client.force_login(asing)
        tanggapan = self.client.get(alamat)
        self.assertEqual(tanggapan.status_code, 403)

    def test_token_tidak_memuat_data_pasien(self):
        note, revisi = self._catatan_bertanda_tangan()
        _, token = self._alamat(note, revisi)
        isi = cppt_pengesahan.baca_token(token)
        self.assertEqual(set(isi), {'j', 'n', 'v', 'd'})
        self.assertNotIn(self.visit.pasien.nama_lengkap, str(isi))
        self.assertNotIn(self.visit.pasien.no_rm, str(isi))

    def test_qr_svg_berisi_modul_hitam(self):
        svg = cppt_pengesahan.qr_svg('https://contoh.id/pengesahan/abc')
        self.assertTrue(svg.startswith('<svg'))
        self.assertIn('<path d="M', svg)

    def test_qr_tampil_di_daftar_cppt_dan_qr_dpjp_setelah_verifikasi(self):
        from pasien.services.professional_cppt import verify_cppt
        note, _revisi = self._catatan_bertanda_tangan()
        self.client.force_login(self.doctor)
        awal = self.client.get(reverse('pasien:poli_workflow', args=[self.visit.pk]), {'step': 9})
        self.assertContains(awal, 'QR penulis')
        self.assertNotContains(awal, 'QR verifikasi DPJP')
        verify_cppt(self.doctor, note.pk, note.version, uuid.uuid4())
        sesudah = self.client.get(reverse('pasien:poli_workflow', args=[self.visit.pk]), {'step': 9})
        self.assertContains(sesudah, 'QR verifikasi DPJP')

    def test_halaman_verifikasi_dpjp_menampilkan_pemverifikasi_dan_waktu(self):
        from pasien.models import VerifikasiCppt
        from pasien.services.professional_cppt import verify_cppt
        note, revisi = self._catatan_bertanda_tangan()
        verify_cppt(self.doctor, note.pk, note.version, uuid.uuid4())
        verifikasi = VerifikasiCppt.objects.get()
        token = cppt_pengesahan.buat_token('DPJP', note.pk, revisi.version, revisi.digest,
                                           verifikasi_id=verifikasi.pk)
        self.client.force_login(self.doctor)
        tanggapan = self.client.get(reverse('pasien:poli_cppt_pengesahan', args=[token]))
        self.assertContains(tanggapan, 'Diverifikasi oleh DPJP')
        self.assertContains(tanggapan, 'Waktu verifikasi')
