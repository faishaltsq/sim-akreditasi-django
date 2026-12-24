"""Task 6.6: bukti Program Kerja dicerminkan ke halaman EP, dan penghapusan bukti."""
import os
from unittest import mock

from django.db import connection
from django.test import override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import reverse

from akreditasi.models import (
    AuditLog, Category, EvidenceFile, EvidenceReq, Framework, StandardItem,
)
from akreditasi.proker_models import (
    BuktiProker, DataUnitTahunan, KegiatanProker, PelaksanaanKegiatan, ProgramKerja,
    RapatMonev, TorKegiatan,
)
from akreditasi.proker_services import bukti as layanan
from akreditasi.storage import SupabaseMediaStorage
from akreditasi.tests_proker_views_data import PDF, DataViewDasar
from akreditasi.tests_utils import make_user
from akreditasi.unggah_langsung import BerkasTersimpan, HapusGagal

AWAN = 'https://berkas.example/storage/v1/object/public/bucket/'
BELUM_EP = 'EP belum memiliki kebutuhan bukti'


class BuktiEpDasar(DataViewDasar):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        Framework.objects.update(is_active=False, lifecycle='ARCHIVED')
        katalog = Framework.objects.create(name='Aktif', version='9999')
        lama = Framework.objects.create(
            name='Lama', version='0001', lifecycle='ARCHIVED', is_active=False)
        pokja = Category.objects.create(framework=katalog, code='UJI', name='Uji')
        luar = Category.objects.create(framework=katalog, code='LUAR', name='Luar')
        pokja_lama = Category.objects.create(framework=lama, code='UJI', name='Uji')
        cls.ep_satu = cls.ep(pokja, 'UJI 1 EP a', 1)
        cls.ep_dua = cls.ep(pokja, 'UJI 1 EP b', 2)
        cls.ep_kosong = cls.ep(pokja, 'UJI 1 EP c', 0)
        cls.ep_luar = cls.ep(luar, 'LUAR 1 EP a', 1)
        cls.ep_lama = cls.ep(pokja_lama, 'LAMA 1 EP a', 1)
        for unit in (cls.unit_a, cls.unit_b):
            unit.standar_terkait = {'UJI': []}
            unit.save(update_fields=['standar_terkait'])
        ProgramKerja.objects.filter(pk=cls.prog_a.pk).update(status='DISETUJUI')
        ProgramKerja.objects.filter(pk=cls.prog_b.pk).update(status='DISETUJUI')
        cls.prog_a.refresh_from_db()
        cls.prog_b.refresh_from_db()
        cls.kegiatan = KegiatanProker.objects.create(
            program=cls.prog_a, rincian='Audit', jadwal_bulan=[1], urutan=1)
        cls.pelaksanaan = PelaksanaanKegiatan.objects.create(
            kegiatan=cls.kegiatan, bulan=1, status='DILAKUKAN', dicatat_oleh=cls.kepala_a)

    @staticmethod
    def ep(pokja, kode, jumlah_req):
        item = StandardItem.objects.create(
            category=pokja, sub_standard='S', sub_title='T', code=kode, description=f'Uji {kode}')
        for n in range(jumlah_req):
            EvidenceReq.objects.create(standard_item=item, category_type='D', title=f'Dokumen {n + 1}')
        return item

    def setUp(self):
        self.client.force_login(self.kepala_a)
        unggah = mock.patch.object(layanan, 'upload_to_supabase_storage', side_effect=self._simpan)
        self.unggah = unggah.start()
        self.addCleanup(unggah.stop)
        hapus = mock.patch.object(layanan, 'hapus_objek')
        self.hapus_objek = hapus.start()
        self.addCleanup(hapus.stop)

    @staticmethod
    def _simpan(berkas, nama, folder='bukti'):
        return {'success': True, 'path': f'{folder}/{nama}', 'url': f'{AWAN}{folder}/{nama}',
                'is_cloud': True}

    def bukti_a(self, nama='notulen.pdf', **kw):
        kw.setdefault('pelaksanaan', self.pelaksanaan)
        path = f'proker-bukti/{nama}'
        return BuktiProker.objects.create(
            jenis='NOTULEN', nama=nama, path=path, file_url=AWAN + path, ukuran=2048, **kw)

    def berkas(self, nama='notulen.pdf'):
        from django.core.files.uploadedfile import SimpleUploadedFile
        return SimpleUploadedFile(nama, PDF, content_type='application/pdf')

    def pos_ep(self, bukti, **data):
        return self.client.post(reverse('akreditasi:proker_bukti_ep', args=[bukti.pk]), data)

    def pos_hapus(self, bukti):
        return self.client.post(reverse('akreditasi:proker_bukti_hapus', args=[bukti.pk]))


class CerminTests(BuktiEpDasar):
    def test_cermin_satu_requirement_dipilih_otomatis(self):
        bukti = self.bukti_a()
        salinan = layanan.cerminkan_bukti(bukti, self.ep_satu, self.kepala_a)
        req = self.ep_satu.evidence_reqs.get()
        self.assertEqual(
            (salinan.requirement, salinan.file_url, salinan.file_name, salinan.file_size,
             salinan.status, salinan.sumber_dihapus),
            (req, bukti.file_url, 'notulen.pdf', '2 KB', 'VALID', False))
        self.assertFalse(salinan.file)
        self.unggah.assert_not_called()
        self.assertEqual(list(req.files.all()), [salinan])
        bukti.refresh_from_db()
        self.assertEqual((bukti.ep_terkait, bukti.salinan_ep), (self.ep_satu, salinan))
        log = AuditLog.objects.get(aksi='UPLOAD', model_name='EvidenceFile')
        self.assertEqual((log.user, log.object_repr), (self.kepala_a, 'UJI 1 EP a - notulen.pdf'))

    def test_cermin_bukti_lokal_memakai_path_yang_sama(self):
        bukti = BuktiProker.objects.create(
            jenis='NOTULEN', nama='lokal.pdf', path='bukti/lokal.pdf', pelaksanaan=self.pelaksanaan)
        salinan = layanan.cerminkan_bukti(bukti, self.ep_satu, self.kepala_a)
        self.assertEqual((salinan.file.name, salinan.file_url), ('bukti/lokal.pdf', ''))

    def test_cermin_banyak_requirement_wajib_pilih(self):
        bukti = self.bukti_a()
        with self.assertRaises(layanan.PilihRequirement) as tangkap:
            layanan.cerminkan_bukti(bukti, self.ep_dua, self.kepala_a)
        self.assertEqual(tangkap.exception.pilihan, list(self.ep_dua.evidence_reqs.order_by('pk')))
        self.assertFalse(EvidenceFile.objects.exists())

        resp = self.pos_ep(bukti, ep='uji 1 ep b')
        self.assertEqual(resp.status_code, 200)
        self.assertTemplateUsed(resp, 'akreditasi/proker/bukti_pilih_requirement.html')
        html = resp.content.decode()
        for req in self.ep_dua.evidence_reqs.all():
            self.assertIn(f'name="requirement" value="{req.pk}"', html)
        self.assertEqual(html.count('name="requirement"'), 2)
        self.assertIn(f'name="ep" value="{self.ep_dua.pk}"', html)
        self.assertFalse(EvidenceFile.objects.exists())

        asing = self.ep_satu.evidence_reqs.get()
        with self.assertRaises(layanan.BuktiDitolak):
            layanan.cerminkan_bukti(bukti, self.ep_dua, self.kepala_a, asing)
        resp = self.pos_ep(bukti, ep=self.ep_dua.pk, requirement=asing.pk)
        self.assertEqual(resp.status_code, 302)
        self.assertFalse(EvidenceFile.objects.exists())

        kedua = self.ep_dua.evidence_reqs.order_by('pk')[1]
        resp = self.pos_ep(bukti, ep=self.ep_dua.pk, requirement=kedua.pk)
        self.assertEqual(resp.status_code, 302)
        self.assertIn(f'kegiatan={self.kegiatan.pk}&bulan=1', resp.url)
        self.assertEqual(EvidenceFile.objects.get().requirement, kedua)

    def test_cermin_idempoten_dan_ganti_ep_ditolak(self):
        bukti = self.bukti_a()
        pertama = layanan.cerminkan_bukti(bukti, self.ep_satu, self.kepala_a)
        self.assertEqual(layanan.cerminkan_bukti(bukti, self.ep_satu, self.kepala_a), pertama)
        self.assertEqual(layanan.cerminkan_bukti(
            bukti, self.ep_satu, self.kepala_a, pertama.requirement), pertama)
        with self.assertRaises(layanan.BuktiDitolak):
            layanan.cerminkan_bukti(bukti, self.ep_dua, self.kepala_a)
        self.assertEqual(EvidenceFile.objects.count(), 1)
        self.assertEqual(AuditLog.objects.filter(model_name='EvidenceFile').count(), 1)

    def test_ep_tanpa_requirement_ditolak(self):
        bukti = self.bukti_a()
        with self.assertRaisesMessage(layanan.BuktiDitolak, BELUM_EP):
            layanan.cerminkan_bukti(bukti, self.ep_kosong, self.kepala_a)
        resp = self.pos_ep(bukti, ep=self.ep_kosong.code)
        self.assertEqual(self.pesan(resp), [BELUM_EP])
        self.assertFalse(EvidenceFile.objects.exists())

    def test_kode_salah_atau_katalog_lama_ditolak_dan_disebut(self):  # RL-4
        bukti = self.bukti_a()
        for isian in ('XXX 9', 'LAMA 1 EP a', str(self.ep_lama.pk)):
            with self.subTest(isian=isian):
                resp = self.pos_ep(bukti, ep=isian)
                self.assertEqual(resp.status_code, 302)
                self.assertIn(isian, self.pesan(resp)[-1])
        self.assertFalse(EvidenceFile.objects.exists())

    def test_cermin_dan_hapus_bukti_unit_lain_403(self):  # RF-1
        bukti_b = self.bukti_a('b.pdf', pelaksanaan=None, program=self.prog_b)
        self.assertEqual(self.pos_ep(bukti_b, ep=self.ep_satu.code).status_code, 403)
        self.assertEqual(self.pos_hapus(bukti_b).status_code, 403)
        with self.assertRaises(layanan.PermissionDenied):
            layanan.cerminkan_bukti(bukti_b, self.ep_satu, self.kepala_a)
        with self.assertRaises(layanan.PermissionDenied):
            layanan.hapus_bukti(bukti_b, self.kepala_a)
        # Bukti sendiri, tetapi EP di luar cakupan unit.
        bukti = self.bukti_a()
        self.assertEqual(self.pos_ep(bukti, ep=self.ep_luar.code).status_code, 403)
        self.assertFalse(EvidenceFile.objects.exists())
        self.assertEqual(BuktiProker.objects.count(), 2)
        self.hapus_objek.assert_not_called()

    def test_get_tidak_membuat_salinan(self):  # RF-5
        bukti = self.bukti_a()
        for nama in ('proker_bukti_ep', 'proker_bukti_hapus'):
            resp = self.client.get(
                reverse(f'akreditasi:{nama}', args=[bukti.pk]), {'ep': self.ep_satu.code})
            self.assertEqual(resp.status_code, 405)
        self.assertFalse(EvidenceFile.objects.exists())
        self.assertTrue(BuktiProker.objects.filter(pk=bukti.pk).exists())


class UnggahDenganEpTests(BuktiEpDasar):
    def url_bukti(self):
        return self.url('proker_pelaksanaan_bukti', self.prog_a, self.pelaksanaan.pk)

    def unggah_form(self, ep, nama='notulen.pdf', **header):
        return self.client.post(self.url_bukti(), {
            'pemilik': 'pelaksanaan', 'pemilik_id': self.pelaksanaan.pk, 'jenis': 'NOTULEN',
            'berkas': self.berkas(nama), 'ep': ep}, **header)

    def test_unggah_dengan_ep_langsung_tercermin(self):
        resp = self.unggah_form(self.ep_satu.code)
        self.assertEqual(resp.status_code, 302)
        bukti, salinan = BuktiProker.objects.get(), EvidenceFile.objects.get()
        self.assertEqual((bukti.ep_terkait, bukti.salinan_ep), (self.ep_satu, salinan))
        self.assertEqual(self.unggah.call_count, 1)

    def test_unggah_ep_banyak_requirement_bukti_tersimpan_lalu_dipilih(self):
        resp = self.unggah_form(self.ep_dua.code)
        bukti = BuktiProker.objects.get()
        self.assertEqual((bukti.ep_terkait, bukti.salinan_ep), (self.ep_dua, None))
        self.assertFalse(EvidenceFile.objects.exists())
        self.assertIn('pilih kebutuhan bukti', ' '.join(self.pesan(resp)))
        html = self.client.get(resp.url).content.decode()
        self.assertIn(reverse('akreditasi:proker_bukti_ep', args=[bukti.pk]), html)
        self.assertIn(f'name="ep" value="{self.ep_dua.pk}"', html)

    def test_unggah_dengan_ep_tidak_sah_tidak_menyimpan_apa_pun(self):
        for ep, teks in (('XXX 9', 'XXX 9'), (self.ep_kosong.code, BELUM_EP),
                         (self.ep_luar.code, 'LUAR 1 EP a')):
            with self.subTest(ep=ep):
                resp = self.unggah_form(ep, HTTP_X_REQUESTED_WITH='XMLHttpRequest')
                self.assertEqual(resp.status_code, 400)
                self.assertIn(teks, resp.json()['error'])
                tiket = self.client.post(self.url('proker_unggah_tiket', self.prog_a), {
                    'pemilik': 'pelaksanaan', 'pemilik_id': self.pelaksanaan.pk,
                    'jenis': 'NOTULEN', 'nama': 'v.mp4', 'ukuran': 100, 'ep': ep})
                self.assertEqual(tiket.status_code, 400)
                self.assertIn(teks, tiket.json()['error'])
        self.assertFalse(BuktiProker.objects.exists())
        self.unggah.assert_not_called()

    def test_unggah_langsung_dengan_ep_tercermin_sekali_walau_tiket_diulang(self):
        tersimpan = BerkasTersimpan(
            path='proker-bukti/v.mp4', url=AWAN + 'proker-bukti/v.mp4', nama='v.mp4',
            ukuran=5 * 1024 * 1024, content_type='video/mp4')
        data = {'pemilik': 'pelaksanaan', 'pemilik_id': self.pelaksanaan.pk, 'jenis': 'LAPORAN',
                'tiket': 't', 'ep': self.ep_satu.code}
        with mock.patch('akreditasi.unggah_langsung.selesaikan', return_value=tersimpan):
            for _ in range(2):
                resp = self.client.post(self.url('proker_unggah_selesai', self.prog_a), data)
                self.assertEqual(resp.status_code, 200)
        salinan = EvidenceFile.objects.get()
        self.assertEqual(BuktiProker.objects.get().salinan_ep, salinan)
        self.assertEqual(salinan.file_size, '5.0 MB')

    def test_pilihan_ep_hanya_yang_boleh_diubah_dan_punya_kebutuhan(self):  # F6-R35
        layar = self.url('proker_program_layar', self.prog_a)
        html = self.client.get(
            layar, {'tahap': 8, 'kegiatan': self.kegiatan.pk, 'bulan': 1}).content.decode()
        daftar = html.split('<datalist id="ep-bukti">')[1].split('</datalist>')[0]
        for ep in (self.ep_satu, self.ep_dua):
            self.assertIn(f'value="{ep.code}"', daftar)
        for ep in (self.ep_kosong, self.ep_luar, self.ep_lama):
            self.assertNotIn(f'value="{ep.code}"', daftar)
        self.assertIn('name="ep" list="ep-bukti"', html)


class HapusTests(BuktiEpDasar):
    def test_hapus_bukti_salinan_tetap_dan_ditandai(self):
        bukti = self.bukti_a()
        salinan = layanan.cerminkan_bukti(bukti, self.ep_satu, self.kepala_a)
        req = salinan.requirement
        # Klon lewat "tautkan dokumen" di halaman EP berbagi objek yang sama.
        klon = EvidenceFile.objects.create(
            requirement=self.ep_dua.evidence_reqs.first(), file_name='notulen.pdf',
            file_url=salinan.file_url)
        layanan.hapus_bukti(bukti, self.kepala_a)
        self.assertFalse(BuktiProker.objects.exists())
        for berkas in (salinan, klon):
            berkas.refresh_from_db()
            self.assertIs(berkas.sumber_dihapus, True)
        self.assertEqual(salinan.requirement, req)
        self.hapus_objek.assert_not_called()

    def test_hapus_tanpa_salinan_menghapus_objek_dulu(self):  # F6-R9, F6-R36
        bukti = self.bukti_a()
        self.hapus_objek.side_effect = lambda path: self.assertTrue(
            BuktiProker.objects.filter(pk=bukti.pk).exists())
        resp = self.pos_hapus(bukti)
        self.assertEqual(resp.status_code, 302)
        self.hapus_objek.assert_called_once_with('proker-bukti/notulen.pdf')
        self.assertFalse(BuktiProker.objects.exists())
        log = AuditLog.objects.get(aksi='DELETE', model_name='BuktiProker')
        for teks in ('notulen.pdf', 'NOTULEN'):
            self.assertIn(teks, log.object_repr)
        self.assertIn(f'pelaksanaan #{self.pelaksanaan.pk}', log.detail)

    @override_settings(MEDIA_URL='/media/')
    def test_hapus_bukti_lokal_lewat_penyimpanan_lokal(self):
        bukti = BuktiProker.objects.create(
            jenis='NOTULEN', nama='l.pdf', path='bukti/l.pdf', file_url='/media/bukti/l.pdf',
            pelaksanaan=self.pelaksanaan)
        with mock.patch.object(layanan.default_storage, 'delete') as lokal:
            layanan.hapus_bukti(bukti, self.kepala_a)
        lokal.assert_called_once_with('bukti/l.pdf')
        self.hapus_objek.assert_not_called()

    def test_path_dipakai_dua_bukti_objek_tetap(self):
        satu, dua = self.bukti_a(), self.bukti_a()
        layanan.hapus_bukti(satu, self.kepala_a)
        self.hapus_objek.assert_not_called()
        layanan.hapus_bukti(dua, self.kepala_a)
        self.hapus_objek.assert_called_once_with('proker-bukti/notulen.pdf')

    def test_galat_penyimpanan_membiarkan_baris(self):
        bukti = self.bukti_a()
        self.hapus_objek.side_effect = HapusGagal('status 500')
        resp = self.pos_hapus(bukti)
        self.assertEqual(self.pesan(resp), [layanan.PESAN_HAPUS_GAGAL])
        self.assertTrue(BuktiProker.objects.filter(pk=bukti.pk).exists())
        self.assertFalse(AuditLog.objects.filter(aksi='DELETE').exists())

    def test_menghapus_salinan_di_halaman_ep_tidak_menghapus_objek(self):  # F6-R34
        bukti = self.bukti_a()
        salinan = layanan.cerminkan_bukti(bukti, self.ep_satu, self.kepala_a)
        resp = self.client.post(reverse('akreditasi:unlink_doc', args=[salinan.pk]))
        self.assertEqual(resp.status_code, 200)
        self.hapus_objek.assert_not_called()
        bukti.refresh_from_db()
        self.assertIsNone(bukti.salinan_ep)
        baru = layanan.cerminkan_bukti(bukti, self.ep_dua, self.kepala_a,
                                       self.ep_dua.evidence_reqs.first())
        self.assertEqual(bukti.salinan_ep, baru)

    def test_hapus_pelaksanaan_hanya_saat_pencatatan_diizinkan(self):  # F6-R36
        bukti = self.bukti_a()
        ProgramKerja.objects.filter(pk=self.prog_a.pk).update(status='DRAF')
        resp = self.pos_hapus(bukti)
        self.assertEqual(resp.status_code, 302)
        with self.assertRaises(layanan.PermissionDenied):
            layanan.hapus_bukti(bukti, self.kepala_a)
        self.assertTrue(BuktiProker.objects.exists())

    def test_hapus_oleh_bukan_pencatat_403(self):
        bukti = self.bukti_a()
        self.client.force_login(self.staf_a)
        self.assertEqual(self.pos_hapus(bukti).status_code, 403)
        self.assertTrue(BuktiProker.objects.exists())

    def test_program_ditetapkan_hanya_kepala_unit(self):  # F6-R9
        bukti = self.bukti_a()
        rapat = RapatMonev.objects.create(
            program=self.prog_a, jenis='BULANAN', tahun=self.prog_a.tahun, bulan=1,
            tanggal=f'{self.prog_a.tahun}-01-01')
        bukti_rapat = self.bukti_a('r.pdf', pelaksanaan=None, rapat=rapat)
        ProgramKerja.objects.filter(pk=self.prog_a.pk).update(status='DITETAPKAN')
        for obj in (bukti, bukti_rapat):
            with self.assertRaises(layanan.PermissionDenied):
                layanan.hapus_bukti(obj, self.pengumpul)
            layanan.hapus_bukti(obj, self.kepala_a)
        self.assertFalse(BuktiProker.objects.exists())

    def test_bukti_tor_masalah_data_hanya_selama_dapat_disunting(self):  # F6-R16
        ProgramKerja.objects.filter(pk=self.prog_a.pk).update(status='DRAF')
        tor = TorKegiatan.objects.create(kegiatan=self.kegiatan)
        data = DataUnitTahunan.objects.create(unit=self.unit_a, tahun=self.prog_a.tahun - 1)
        pemilik = {'tor': tor, 'masalah': self.masalah(self.prog_a), 'data_unit': data}
        for n, (kolom, obj) in enumerate(pemilik.items()):
            with self.subTest(kolom=kolom):
                bukti = self.bukti_a(f'{n}.pdf', pelaksanaan=None, **{kolom: obj})
                ProgramKerja.objects.filter(pk=self.prog_a.pk).update(status='DIAJUKAN')
                self.assertEqual(self.pos_hapus(bukti).status_code, 403)
                ProgramKerja.objects.filter(pk=self.prog_a.pk).update(status='DRAF')
                self.assertEqual(self.pos_hapus(bukti).status_code, 302)
                self.assertFalse(BuktiProker.objects.filter(pk=bukti.pk).exists())

    def test_hapus_masalah_menandai_salinan(self):
        ProgramKerja.objects.filter(pk=self.prog_a.pk).update(status='DRAF')
        masalah = self.masalah(self.prog_a)
        bukti = self.bukti_a(pelaksanaan=None, masalah=masalah)
        salinan = layanan.cerminkan_bukti(bukti, self.ep_satu, self.kepala_a)
        hapus_masalah = self.url('proker_masalah_hapus', self.prog_a, masalah.pk)
        self.client.post(hapus_masalah)  # V5: ditolak selama masih berbukti
        self.assertTrue(BuktiProker.objects.filter(pk=bukti.pk).exists())
        salinan.refresh_from_db()
        self.assertIs(salinan.sumber_dihapus, False)
        self.assertEqual(self.pos_hapus(bukti).status_code, 302)
        self.client.post(hapus_masalah)
        self.assertFalse(type(masalah).objects.filter(pk=masalah.pk).exists())
        self.hapus_objek.reset_mock()
        salinan.refresh_from_db()
        self.assertIs(salinan.sumber_dihapus, True)
        self.hapus_objek.assert_not_called()

    def test_tombol_hapus_berkonfirmasi_hanya_bagi_yang_berhak(self):
        bukti = self.bukti_a()
        url = reverse('akreditasi:proker_bukti_hapus', args=[bukti.pk])
        layar = self.url('proker_program_layar', self.prog_a)
        isian = {'tahap': 8, 'kegiatan': self.kegiatan.pk, 'bulan': 1}
        html = self.client.get(layar, isian).content.decode()
        blok = html.split(f'action="{url}"')[1].split('</form>')[0]
        self.assertIn('data-konfirmasi="Hapus bukti', blok)
        self.client.force_login(self.staf_a)
        html = self.client.get(layar, isian).content.decode()
        self.assertNotIn(url, html)
        self.assertNotIn(reverse('akreditasi:proker_bukti_ep', args=[bukti.pk]), html)

    def test_kueri_tetap_saat_bukti_bertambah(self):
        isian = {'tahap': 8, 'kegiatan': self.kegiatan.pk, 'bulan': 1}
        layar = self.url('proker_program_layar', self.prog_a)

        def tambah(nama):
            layanan.cerminkan_bukti(self.bukti_a(nama), self.ep_satu, self.kepala_a)
            self.bukti_a(f'menunggu-{nama}', ep_terkait=self.ep_dua)

        def hitung():
            self.client.get(layar, isian)
            with CaptureQueriesContext(connection) as kueri:
                self.assertEqual(self.client.get(layar, isian).status_code, 200)
            return len(kueri)

        tambah('1.pdf')
        sedikit = hitung()
        for n in range(2, 6):
            tambah(f'{n}.pdf')
        self.assertEqual(hitung(), sedikit)


class HalamanEpTests(BuktiEpDasar):
    def test_halaman_ep_menampilkan_lencana_sumber_dihapus(self):
        bukti = self.bukti_a()
        layanan.cerminkan_bukti(bukti, self.ep_satu, self.kepala_a)
        url = reverse('akreditasi:ep_detail', args=[self.ep_satu.pk])
        html = self.client.get(url).content.decode()
        self.assertIn('notulen.pdf', html)
        self.assertNotIn('sumber dihapus', html)
        layanan.hapus_bukti(bukti, self.kepala_a)
        html = self.client.get(url).content.decode()
        self.assertIn('notulen.pdf', html)
        self.assertIn('sumber dihapus', html)


class HakCerminTests(BuktiEpDasar):
    """F6-R37: mencerminkan butuh hak tulis atas bukti proker, bukan hanya hak baca."""

    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.irin.standar_terkait = {'UJI': []}
        cls.irin.save(update_fields=['standar_terkait'])
        cls.asesor = make_user('t66_asesor', 'ASESOR')
        cls.kepala_b = make_user('t66_kepala_b', 'KEPALA_UNIT', unit=cls.unit_b)

    def tanpa_hak(self):
        # Semuanya lolos _can_modify_ep atas EP tujuan; yang kurang hanya hak tulis buktinya.
        return {'asesor': self.asesor, 'admin_rs': self.admin, 'staf_unit': self.staf_a,
                'kepala_induk': self.kepala_irin, 'unit_lain': self.kepala_b}

    def test_tanpa_hak_tulis_ditolak_di_layanan_dan_rute(self):
        bukti = self.bukti_a()
        for nama, user in self.tanpa_hak().items():
            with self.subTest(nama=nama):
                with self.assertRaises(layanan.PermissionDenied):
                    layanan.cerminkan_bukti(bukti, self.ep_satu, user)
                self.client.force_login(user)
                for isian in (self.ep_satu.code, 'XXX 9'):
                    self.assertEqual(self.pos_ep(bukti, ep=isian).status_code, 403)
        self.assertFalse(EvidenceFile.objects.exists())

    def test_pengumpul_data_boleh_mencerminkan_bukti_pelaksanaan(self):
        self.client.force_login(self.pengumpul)
        self.assertEqual(self.pos_ep(self.bukti_a(), ep=self.ep_satu.code).status_code, 302)
        self.assertEqual(EvidenceFile.objects.count(), 1)

    def bukti_per_pemilik(self):
        """(kolom, bukti, alamat layar daftarnya) untuk pemilik yang hak hapusnya ikut status."""
        tor = TorKegiatan.objects.create(kegiatan=self.kegiatan)
        data = DataUnitTahunan.objects.create(unit=self.unit_a, tahun=self.prog_a.tahun - 1)
        layar = self.url('proker_program_layar', self.prog_a)
        pemilik = {
            'tor': (tor, self.url('proker_tor', self.prog_a, self.kegiatan.pk)),
            'masalah': (self.masalah(self.prog_a), f'{layar}?tahap=5'),
            'data_unit': (data, f'{layar}?tahap=1'),
        }
        return [(kolom, self.bukti_a(f'{kolom}.pdf', pelaksanaan=None, **{kolom: obj}), url)
                for kolom, (obj, url) in pemilik.items()]

    def test_dicerminkan_setelah_program_diajukan_disetujui_atau_ditetapkan(self):
        daftar = self.bukti_per_pemilik()
        for status in ('DIAJUKAN', 'DISETUJUI', 'DITETAPKAN'):
            ProgramKerja.objects.filter(pk=self.prog_a.pk).update(status=status)
            for kolom, bukti, url in daftar:
                with self.subTest(status=status, kolom=kolom):
                    EvidenceFile.objects.all().delete()
                    bukti.refresh_from_db()
                    html = self.client.get(url).content.decode()
                    self.assertIn(f'data-bukti-cermin="{bukti.pk}"', html)
                    self.assertIn('<datalist id="ep-bukti">', html)
                    self.assertNotIn(
                        reverse('akreditasi:proker_bukti_hapus', args=[bukti.pk]), html)
                    isi = BuktiProker.objects.values(
                        'nama', 'path', 'file_url', 'jenis').get(pk=bukti.pk)
                    self.assertEqual(self.pos_ep(bukti, ep=self.ep_satu.code).status_code, 302)
                    self.assertEqual(EvidenceFile.objects.get().file_url, bukti.file_url)
                    self.assertEqual(BuktiProker.objects.values(
                        'nama', 'path', 'file_url', 'jenis').get(pk=bukti.pk), isi)
                    self.assertEqual(
                        ProgramKerja.objects.get(pk=self.prog_a.pk).status, status)
                    self.assertEqual(self.pos_hapus(bukti).status_code, 403)

    def test_program_ditetapkan_tetap_403_tanpa_hak_catat(self):
        daftar = self.bukti_per_pemilik()
        ProgramKerja.objects.filter(pk=self.prog_a.pk).update(status='DITETAPKAN')
        for nama, user in self.tanpa_hak().items():
            self.client.force_login(user)
            for kolom, bukti, _ in daftar:
                with self.subTest(nama=nama, kolom=kolom):
                    with self.assertRaises(layanan.PermissionDenied):
                        layanan.cerminkan_bukti(bukti, self.ep_satu, user)
                    self.assertEqual(self.pos_ep(bukti, ep=self.ep_satu.code).status_code, 403)
        self.assertFalse(EvidenceFile.objects.exists())

    def test_unggah_data_unit_dengan_ep_tercermin_walau_program_disetujui(self):
        layar = self.url('proker_program_layar', self.prog_a)
        self.assertIn('name="ep"', self.client.get(layar, {'tahap': 1}).content.decode())
        resp = self.client.post(self.url('proker_bukti_unggah', self.prog_a), {
            'pemilik': 'data_unit', 'jenis': 'DATA_SUMBER', 'sumber_data': '1',
            'berkas': self.berkas('data.pdf'), 'ep': self.ep_satu.code},
            HTTP_X_REQUESTED_WITH='XMLHttpRequest')
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(EvidenceFile.objects.count(), 1)

    def test_tombol_pilih_kebutuhan_tampil_setelah_program_ditetapkan(self):
        bukti = self.bukti_a(ep_terkait=self.ep_dua)
        ProgramKerja.objects.filter(pk=self.prog_a.pk).update(status='DITETAPKAN')
        html = self.client.get(
            self.url('proker_program_layar', self.prog_a),
            {'tahap': 8, 'kegiatan': self.kegiatan.pk, 'bulan': 1}).content.decode()
        self.assertIn(f'data-bukti-ep-tertunda="{bukti.pk}"', html)

    def test_tombol_ep_tertunda_hanya_bagi_yang_boleh_mengubah_ep(self):  # X4
        bukti = self.bukti_a(ep_terkait=self.ep_luar)
        layar = self.url('proker_program_layar', self.prog_a)
        isian = {'tahap': 8, 'kegiatan': self.kegiatan.pk, 'bulan': 1}
        html = self.client.get(layar, isian).content.decode()
        self.assertIn(f'Belum tampil di halaman EP {self.ep_luar.code}', html)
        self.assertNotIn(f'data-bukti-ep-tertunda="{bukti.pk}"', html)
        bukti.ep_terkait = self.ep_dua
        bukti.save(update_fields=['ep_terkait'])
        html = self.client.get(layar, isian).content.decode()
        self.assertIn(f'data-bukti-ep-tertunda="{bukti.pk}"', html)


class PerbaikanHapusTests(BuktiEpDasar):
    def bukti_tanpa_url(self):
        return BuktiProker.objects.create(
            jenis='NOTULEN', nama='t.pdf', path='proker-bukti/t.pdf', pelaksanaan=self.pelaksanaan)

    def test_tanpa_url_objek_masih_ada_baris_dipertahankan(self):  # X2
        bukti = self.bukti_tanpa_url()
        with mock.patch.object(layanan, 'default_storage') as simpanan:
            simpanan.exists.return_value = True  # delete() menelan galatnya
            with self.assertRaisesMessage(layanan.BuktiDitolak, layanan.PESAN_HAPUS_GAGAL):
                layanan.hapus_bukti(bukti, self.kepala_a)
        simpanan.delete.assert_called_once_with('proker-bukti/t.pdf')
        self.assertTrue(BuktiProker.objects.filter(pk=bukti.pk).exists())

    def test_tanpa_url_pada_penyimpanan_supabase_memakai_hapus_objek(self):  # X2
        bukti = self.bukti_tanpa_url()
        self.hapus_objek.side_effect = HapusGagal('status 500')
        tiruan = mock.MagicMock(spec=SupabaseMediaStorage)
        with mock.patch.object(layanan, 'default_storage', tiruan):
            with self.assertRaises(layanan.BuktiDitolak):
                layanan.hapus_bukti(bukti, self.kepala_a)
        self.hapus_objek.assert_called_once_with('proker-bukti/t.pdf')
        tiruan.delete.assert_not_called()
        self.assertTrue(BuktiProker.objects.filter(pk=bukti.pk).exists())

    def test_kegiatan_tidak_dilakukan_tidak_dapat_dicerminkan(self):  # X5
        bukti = self.bukti_a(ep_terkait=self.ep_satu)
        PelaksanaanKegiatan.objects.filter(pk=self.pelaksanaan.pk).update(
            status='TIDAK_DILAKUKAN', alasan='Ditunda')
        with self.assertRaisesMessage(layanan.BuktiDitolak, 'tidak dilakukan'):
            layanan.cerminkan_bukti(bukti, self.ep_satu, self.kepala_a)
        resp = self.pos_ep(bukti, ep=self.ep_satu.code)
        self.assertEqual(resp.status_code, 302)
        self.assertFalse(EvidenceFile.objects.exists())
        html = self.client.get(resp.url).content.decode()
        self.assertIn('notulen.pdf', html)
        self.assertNotIn(reverse('akreditasi:proker_bukti_ep', args=[bukti.pk]), html)

    def test_setelah_bukti_tor_terakhir_dihapus_kegiatan_dapat_dihapus(self):  # X6
        ProgramKerja.objects.filter(pk=self.prog_a.pk).update(status='DRAF')
        kegiatan = KegiatanProker.objects.create(
            program=self.prog_a, rincian='Latihan', jadwal_bulan=[2], urutan=2)
        tor = TorKegiatan.objects.create(kegiatan=kegiatan)
        bukti = self.bukti_a(pelaksanaan=None, tor=tor)
        url = self.url('proker_kegiatan_hapus', self.prog_a, kegiatan.pk)
        self.client.post(url)
        self.assertTrue(KegiatanProker.objects.filter(pk=kegiatan.pk).exists())
        self.pos_hapus(bukti)
        self.client.post(url)
        self.assertFalse(KegiatanProker.objects.filter(pk=kegiatan.pk).exists())


class HapusTanpaKunciLayananTests(BuktiEpDasar):
    """V1: tanpa kunci layanan, "tidak ada" dari Storage tidak dapat dipercaya."""

    def setUp(self):
        super().setUp()
        mock.patch.stopall()  # hapus_objek yang asli
        self.client.force_login(self.kepala_a)
        hapus = mock.patch('akreditasi.unggah_langsung.requests.delete')
        self.delete = hapus.start()
        self.addCleanup(hapus.stop)
        self.delete.return_value = mock.Mock(
            status_code=400, json=mock.Mock(return_value={'message': 'Object not found'}))

    def hapus_dengan(self, kunci):
        bukti = self.bukti_a()
        env = {'SUPABASE_STORAGE_SERVICE_KEY': kunci, 'HC_PRIVATE_STORAGE_SERVICE_KEY': ''}
        with mock.patch.dict(os.environ, env), override_settings(
                SUPABASE_URL='https://berkas.example', SUPABASE_KEY='eyJ.anon.x',
                SUPABASE_BUCKET='bucket'):
            resp = self.client.post(
                reverse('akreditasi:proker_bukti_hapus', args=[bukti.pk]), follow=True)
        return bukti, resp

    def test_tanpa_kunci_layanan_baris_tetap_tanpa_permintaan(self):
        bukti, resp = self.hapus_dengan('')
        self.delete.assert_not_called()
        self.assertTrue(BuktiProker.objects.filter(pk=bukti.pk).exists())
        self.assertIn(layanan.PESAN_HAPUS_GAGAL, self.pesan(resp))

    def test_dengan_kunci_layanan_tidak_ada_dianggap_terhapus(self):
        bukti, _ = self.hapus_dengan('kunci-layanan')
        self.delete.assert_called_once()
        self.assertFalse(BuktiProker.objects.filter(pk=bukti.pk).exists())
