"""Pusat Berkas (Fase 7 Poli Bedah): metadata dokumen, unggah banyak berkas,
usulan "perlu dikonfirmasi", akses berkas, tautan ke EP, dan menu header."""
import datetime
import io
import tempfile

from django.contrib.auth.models import User
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import Client, TestCase, override_settings
from django.urls import reverse

from accounts.models import UserProfile
from akreditasi.models import (
    Category, EvidenceFile, EvidenceReq, Framework, StandardItem, UnitKerja,
)


def pdf_bytes(*baris):
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    y = 780
    for teks in baris:
        c.drawString(60, y, teks)
        y -= 18
    c.showPage()
    c.save()
    return buf.getvalue()


def berkas(nama, isi=None, tipe='application/pdf'):
    return SimpleUploadedFile(nama, isi if isi is not None else pdf_bytes('Halo'), content_type=tipe)


class PusatBerkasBase(TestCase):
    @classmethod
    def setUpTestData(cls):
        fw = Framework.objects.create(name='STARKES UJI PUSAT BERKAS')
        cat = Category.objects.create(framework=fw, code='TKRS', name='Tata Kelola', order=1)
        cls.ep = StandardItem.objects.create(
            category=cat, sub_standard='TKRS 1', sub_title='Uji', code='TKRS-PB-1',
            description='Rumah sakit menetapkan regulasi.')
        cls.req = EvidenceReq.objects.create(
            standard_item=cls.ep, category_type='R', title='SK Direktur uji')
        cls.unit = UnitKerja.objects.create(code='UPB', name='Unit Uji Pusat Berkas')
        cls.admin = cls._user('pb_admin', 'ADMIN_RS')
        cls.pokja = cls._user('pb_pokja', 'KOORDINATOR_POKJA')
        cls.staf = cls._user('pb_staf', 'STAF_NAKES', cls.unit)
        cls.asesor = cls._user('pb_asesor', 'ASESOR')
        cls.tanpa_profil = User.objects.create_user('pb_tanpa', 'x@rs.id', 'pass123')

    @staticmethod
    def _user(username, role, unit=None):
        user = User.objects.create_user(username, f'{username}@rs.id', 'pass123')
        profile, _ = UserProfile.objects.get_or_create(user=user)
        profile.role = role
        profile.unit_kerja = unit
        profile.save()
        return user

    def setUp(self):
        media = override_settings(MEDIA_ROOT=tempfile.mkdtemp())
        media.enable()
        self.addCleanup(media.disable)

    def masuk(self, user):
        c = Client()
        c.force_login(user)
        return c

    def unggah(self, daftar, kelompok='REGULASI', user=None):
        c = self.masuk(user or self.admin)
        return c.post(reverse('akreditasi:pusat_berkas_unggah'),
                      {'kelompok': kelompok, 'berkas': daftar}, follow=True)


class MetadataModelTest(PusatBerkasBase):
    def test_berkas_pusat_tanpa_requirement_dan_nilai_bawaan(self):
        f = EvidenceFile.objects.create(file_name='x.pdf', kelompok='SOP')
        f.refresh_from_db()
        self.assertIsNone(f.requirement)
        self.assertEqual(f.nomor_dokumen, '')
        self.assertIsNone(f.berlaku_sampai)
        self.assertEqual(f.sumber_pembacaan, '')
        self.assertEqual(f.status_metadata, '')

    def test_berkas_bukti_lama_tidak_terpengaruh(self):
        f = EvidenceFile.objects.create(requirement=self.req, file_name='lama.pdf')
        self.assertEqual(f.kelompok, '')
        self.assertEqual(f.status_metadata, '')

    def test_pencarian_tidak_gagal_oleh_berkas_pusat(self):
        EvidenceFile.objects.create(file_name='Pedoman Bedah Uji.pdf', kelompok='PEDOMAN')
        r = self.masuk(self.admin).get(reverse('akreditasi:pencarian'), {'q': 'Pedoman Bedah'})
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, 'Pedoman Bedah Uji.pdf')

    def test_modal_bukti_menampilkan_berkas_pusat_sebagai_repositori(self):
        EvidenceFile.objects.create(file_name='Repo Pusat.pdf', kelompok='SOP')
        r = self.masuk(self.admin).get(reverse('akreditasi:modal_bukti_data', args=[self.ep.pk]))
        self.assertEqual(r.status_code, 200)
        nama = [x['file_name'] for x in r.json()['repo_files']]
        self.assertIn('Repo Pusat.pdf', nama)


class UnggahBanyakBerkasTest(PusatBerkasBase):
    def test_satu_dokumen_per_berkas_nama_dari_nama_berkas(self):
        r = self.unggah([berkas('Kebijakan Pelayanan Bedah.pdf'), berkas('SOP Cito.pdf'),
                         berkas('Pedoman Unit.pdf')])
        self.assertEqual(r.status_code, 200)
        qs = EvidenceFile.objects.filter(kelompok='REGULASI')
        self.assertEqual(qs.count(), 3)
        self.assertEqual(
            sorted(qs.values_list('file_name', flat=True)),
            ['Kebijakan Pelayanan Bedah.pdf', 'Pedoman Unit.pdf', 'SOP Cito.pdf'])
        for f in qs:
            self.assertIsNone(f.requirement)
            self.assertEqual(f.status, 'DRAFT')

    def test_metadata_dari_nama_tampil_sebagai_usulan_perlu_konfirmasi(self):
        self.unggah([berkas('SK 012_DIR_XII_2026 Penetapan Unit.pdf')])
        f = EvidenceFile.objects.get(kelompok='REGULASI')
        self.assertEqual(f.nomor_dokumen, '012/DIR/XII/2026')
        self.assertEqual(f.sumber_pembacaan, 'nama')
        self.assertEqual(f.status_metadata, 'PERLU_KONFIRMASI')
        r = self.masuk(self.admin).get(reverse('akreditasi:pusat_berkas'))
        self.assertContains(r, '012/DIR/XII/2026')
        self.assertContains(r, 'Perlu dikonfirmasi')

    def test_metadata_dari_isi_pdf_halaman_pertama(self):
        isi = pdf_bytes('PEDOMAN PELAYANAN', 'Nomor: 045/SK/RS-ARIMA/I/2025',
                        'Dokumen ini berlaku sampai 01-12-2029')
        self.unggah([berkas('Pedoman.pdf', isi)], kelompok='PEDOMAN')
        f = EvidenceFile.objects.get(kelompok='PEDOMAN')
        self.assertEqual(f.nomor_dokumen, '045/SK/RS-ARIMA/I/2025')
        self.assertEqual(f.berlaku_sampai, datetime.date(2029, 12, 1))
        self.assertEqual(f.sumber_pembacaan, 'isi')
        self.assertEqual(f.status_metadata, 'PERLU_KONFIRMASI')

    def test_tanggal_tidak_pernah_dikarang(self):
        self.unggah([berkas('Tanpa Pola.pdf', pdf_bytes('Rapat koordinasi unit'))])
        f = EvidenceFile.objects.get()
        self.assertEqual(f.nomor_dokumen, '')
        self.assertIsNone(f.berlaku_sampai)
        self.assertEqual(f.status_metadata, 'PERLU_KONFIRMASI')

    def test_berkas_gagal_dibaca_tetap_tersimpan_dengan_nomor_kosong(self):
        self.unggah([berkas('Rusak.pdf', b'%PDF-1.4 rusak total tanpa struktur'),
                     berkas('Bagus.pdf')])
        self.assertEqual(EvidenceFile.objects.filter(kelompok='REGULASI').count(), 2)
        rusak = EvidenceFile.objects.get(file_name='Rusak.pdf')
        self.assertEqual(rusak.nomor_dokumen, '')
        self.assertIsNone(rusak.berlaku_sampai)
        self.assertEqual(rusak.status_metadata, 'PERLU_KONFIRMASI')

    def test_berkas_non_pdf_tersimpan_tanpa_pembacaan_isi(self):
        self.unggah([berkas('Daftar.docx', b'PK\x03\x04 dummy', 'application/octet-stream')])
        f = EvidenceFile.objects.get()
        self.assertEqual(f.nomor_dokumen, '')

    def test_tipe_terlarang_ditolak_yang_lain_tetap_diproses(self):
        r = self.unggah([berkas('jahat.exe', b'MZ', 'application/octet-stream'),
                         berkas('Baik.pdf')])
        self.assertEqual(EvidenceFile.objects.count(), 1)
        self.assertEqual(EvidenceFile.objects.get().file_name, 'Baik.pdf')
        self.assertContains(r, 'jahat.exe')

    def test_berkas_kosong_ditolak(self):
        self.unggah([berkas('Kosong.pdf', b'')])
        self.assertEqual(EvidenceFile.objects.count(), 0)

    def test_kelompok_tidak_valid_ditolak(self):
        self.unggah([berkas('A.pdf')], kelompok='LAIN')
        self.assertEqual(EvidenceFile.objects.count(), 0)

    def test_tanpa_berkas_tidak_membuat_apa_pun(self):
        r = self.unggah([])
        self.assertEqual(r.status_code, 200)
        self.assertEqual(EvidenceFile.objects.count(), 0)

    def test_nama_berkas_panjang_dipotong_agar_muat_kolom(self):
        self.unggah([berkas('A' * 400 + '.pdf')])
        f = EvidenceFile.objects.get()
        self.assertLessEqual(len(f.file_name), 250)
        self.assertTrue(f.file_name.endswith('.pdf'))

    def test_nama_sama_dua_kali_menjadi_dua_dokumen(self):
        self.unggah([berkas('Sama.pdf')])
        self.unggah([berkas('Sama.pdf')])
        self.assertEqual(EvidenceFile.objects.filter(file_name='Sama.pdf').count(), 2)


class AksesPusatBerkasTest(PusatBerkasBase):
    def test_tanpa_profil_403_di_semua_halaman(self):
        c = self.masuk(self.tanpa_profil)
        self.assertEqual(c.get(reverse('akreditasi:pusat_berkas')).status_code, 403)
        f = EvidenceFile.objects.create(file_name='a.pdf', kelompok='SOP')
        self.assertEqual(c.get(reverse('akreditasi:pusat_berkas_unduh', args=[f.pk])).status_code, 403)
        self.assertEqual(c.get(reverse('akreditasi:pusat_berkas_sunting', args=[f.pk])).status_code, 403)

    def test_belum_login_diarahkan_ke_login(self):
        r = Client().get(reverse('akreditasi:pusat_berkas'))
        self.assertEqual(r.status_code, 302)
        self.assertIn('/login', r['Location'])

    def test_staf_dan_asesor_boleh_membaca_tetapi_tidak_mengunggah(self):
        for user in (self.staf, self.asesor):
            c = self.masuk(user)
            self.assertEqual(c.get(reverse('akreditasi:pusat_berkas')).status_code, 200)
            r = c.post(reverse('akreditasi:pusat_berkas_unggah'),
                       {'kelompok': 'SOP', 'berkas': [berkas('X.pdf')]})
            self.assertEqual(r.status_code, 403)
        self.assertEqual(EvidenceFile.objects.count(), 0)

    def test_staf_tidak_boleh_menyunting_atau_menautkan(self):
        f = EvidenceFile.objects.create(file_name='a.pdf', kelompok='SOP',
                                        status_metadata='PERLU_KONFIRMASI')
        c = self.masuk(self.staf)
        self.assertEqual(c.get(reverse('akreditasi:pusat_berkas_sunting', args=[f.pk])).status_code, 403)
        r = c.post(reverse('akreditasi:pusat_berkas_sunting', args=[f.pk]),
                   {'aksi': 'konfirmasi', 'nomor_dokumen': '1/I/2026'})
        self.assertEqual(r.status_code, 403)
        r = c.post(reverse('akreditasi:pusat_berkas_tautan', args=[f.pk]), {'req_id': self.req.pk})
        self.assertEqual(r.status_code, 403)
        f.refresh_from_db()
        self.assertEqual(f.status_metadata, 'PERLU_KONFIRMASI')
        self.assertEqual(f.nomor_dokumen, '')

    def test_koordinator_pokja_boleh_mengunggah(self):
        self.unggah([berkas('Pokja.pdf')], user=self.pokja)
        self.assertEqual(EvidenceFile.objects.count(), 1)

    def test_unduh_berkas_pdf_untuk_yang_berhak(self):
        self.unggah([berkas('Unduh Saya.pdf', pdf_bytes('isi rahasia'))])
        f = EvidenceFile.objects.get()
        r = self.masuk(self.staf).get(reverse('akreditasi:pusat_berkas_unduh', args=[f.pk]))
        self.assertEqual(r.status_code, 200)
        data = b''.join(r.streaming_content)
        self.assertTrue(data.startswith(b'%PDF'))
        self.assertIn('attachment', r['Content-Disposition'])
        self.assertEqual(r['X-Content-Type-Options'], 'nosniff')

    def test_cetak_membuka_pdf_secara_inline(self):
        self.unggah([berkas('Cetak.pdf')])
        f = EvidenceFile.objects.get()
        r = self.masuk(self.staf).get(
            reverse('akreditasi:pusat_berkas_unduh', args=[f.pk]), {'inline': '1'})
        self.assertEqual(r.status_code, 200)
        self.assertIn('inline', r['Content-Disposition'])
        self.assertEqual(r['Content-Type'], 'application/pdf')

    def test_berkas_bukan_pdf_tidak_pernah_inline(self):
        self.unggah([berkas('Daftar.docx', b'PK\x03\x04 dummy', 'application/octet-stream')])
        f = EvidenceFile.objects.get()
        r = self.masuk(self.staf).get(
            reverse('akreditasi:pusat_berkas_unduh', args=[f.pk]), {'inline': '1'})
        self.assertIn('attachment', r['Content-Disposition'])

    def test_unduh_berkas_cloud_mengalihkan_ke_url(self):
        f = EvidenceFile.objects.create(
            file_name='Cloud.pdf', kelompok='SOP', file_url='https://contoh.test/bukti/Cloud.pdf')
        r = self.masuk(self.staf).get(reverse('akreditasi:pusat_berkas_unduh', args=[f.pk]))
        self.assertEqual(r.status_code, 302)
        self.assertEqual(r['Location'], 'https://contoh.test/bukti/Cloud.pdf')

    def test_berkas_tanpa_isi_404(self):
        f = EvidenceFile.objects.create(file_name='Kosong.pdf', kelompok='SOP')
        r = self.masuk(self.staf).get(reverse('akreditasi:pusat_berkas_unduh', args=[f.pk]))
        self.assertEqual(r.status_code, 404)

    def test_unduh_hanya_untuk_berkas_pusat(self):
        f = EvidenceFile.objects.create(requirement=self.req, file_name='bukti.pdf')
        r = self.masuk(self.staf).get(reverse('akreditasi:pusat_berkas_unduh', args=[f.pk]))
        self.assertEqual(r.status_code, 404)


class SuntingKonfirmasiTest(PusatBerkasBase):
    def setUp(self):
        super().setUp()
        self.unggah([berkas('SK 012_DIR_XII_2026 Penetapan.pdf')])
        self.f = EvidenceFile.objects.get()
        self.url = reverse('akreditasi:pusat_berkas_sunting', args=[self.f.pk])

    def test_form_menampilkan_usulan_yang_dapat_disunting(self):
        r = self.masuk(self.admin).get(self.url)
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, 'value="012/DIR/XII/2026"')
        self.assertContains(r, 'Perlu dikonfirmasi')
        self.assertContains(r, 'Nama berkas')

    def test_simpan_tanpa_konfirmasi_tetap_perlu_konfirmasi(self):
        self.masuk(self.admin).post(self.url, {
            'aksi': 'simpan', 'nomor_dokumen': '012/DIR/XII/2026', 'berlaku_sampai': ''})
        self.f.refresh_from_db()
        self.assertEqual(self.f.status_metadata, 'PERLU_KONFIRMASI')

    def test_konfirmasi_menyimpan_nilai_dan_menandai_sudah_dikonfirmasi(self):
        self.masuk(self.admin).post(self.url, {
            'aksi': 'konfirmasi', 'nomor_dokumen': '012/DIR/XII/2026',
            'berlaku_sampai': '2029-12-01'})
        self.f.refresh_from_db()
        self.assertEqual(self.f.status_metadata, 'DIKONFIRMASI')
        self.assertEqual(self.f.berlaku_sampai, datetime.date(2029, 12, 1))
        # nomor dari nama tidak diubah, tanggal diisi pengguna
        self.assertEqual(self.f.sumber_pembacaan, 'manual')

    def test_ubah_nomor_menandai_sumber_manual(self):
        self.masuk(self.admin).post(self.url, {
            'aksi': 'konfirmasi', 'nomor_dokumen': '999/XI/2026', 'berlaku_sampai': ''})
        self.f.refresh_from_db()
        self.assertEqual(self.f.nomor_dokumen, '999/XI/2026')
        self.assertEqual(self.f.sumber_pembacaan, 'manual')

    def test_konfirmasi_tanpa_perubahan_mempertahankan_sumber_pembacaan(self):
        self.masuk(self.admin).post(self.url, {
            'aksi': 'konfirmasi', 'nomor_dokumen': '012/DIR/XII/2026', 'berlaku_sampai': ''})
        self.f.refresh_from_db()
        self.assertEqual(self.f.sumber_pembacaan, 'nama')
        self.assertEqual(self.f.status_metadata, 'DIKONFIRMASI')

    def test_tanggal_tidak_valid_ditolak(self):
        r = self.masuk(self.admin).post(self.url, {
            'aksi': 'konfirmasi', 'nomor_dokumen': 'x', 'berlaku_sampai': '31-02-2029'})
        self.assertEqual(r.status_code, 200)
        self.f.refresh_from_db()
        self.assertEqual(self.f.status_metadata, 'PERLU_KONFIRMASI')

    def test_nomor_terlalu_panjang_ditolak(self):
        r = self.masuk(self.admin).post(self.url, {
            'aksi': 'konfirmasi', 'nomor_dokumen': 'N' * 150, 'berlaku_sampai': ''})
        self.assertEqual(r.status_code, 200)
        self.f.refresh_from_db()
        self.assertEqual(self.f.status_metadata, 'PERLU_KONFIRMASI')

    def test_nama_dokumen_dapat_diubah_dan_tidak_boleh_kosong(self):
        c = self.masuk(self.admin)
        c.post(self.url, {'aksi': 'simpan', 'file_name': 'Nama Baru.pdf',
                          'nomor_dokumen': '', 'berlaku_sampai': ''})
        self.f.refresh_from_db()
        self.assertEqual(self.f.file_name, 'Nama Baru.pdf')
        c.post(self.url, {'aksi': 'simpan', 'file_name': '  ',
                          'nomor_dokumen': '', 'berlaku_sampai': ''})
        self.f.refresh_from_db()
        self.assertEqual(self.f.file_name, 'Nama Baru.pdf')

    def test_berkas_bukan_pusat_tidak_dapat_disunting(self):
        f = EvidenceFile.objects.create(requirement=self.req, file_name='b.pdf')
        r = self.masuk(self.admin).get(reverse('akreditasi:pusat_berkas_sunting', args=[f.pk]))
        self.assertEqual(r.status_code, 404)


class DaftarDanMenuTest(PusatBerkasBase):
    def test_tiga_kelompok_dan_penyaringan(self):
        EvidenceFile.objects.create(file_name='Reg1.pdf', kelompok='REGULASI')
        EvidenceFile.objects.create(file_name='Ped1.pdf', kelompok='PEDOMAN')
        EvidenceFile.objects.create(file_name='Sop1.pdf', kelompok='SOP')
        c = self.masuk(self.admin)
        r = c.get(reverse('akreditasi:pusat_berkas'), {'kelompok': 'PEDOMAN'})
        self.assertContains(r, 'Ped1.pdf')
        self.assertNotContains(r, 'Reg1.pdf')
        self.assertNotContains(r, 'Sop1.pdf')
        for nama in ('Regulasi', 'Pedoman', 'SOP'):
            self.assertContains(r, nama)

    def test_kelompok_bawaan_regulasi_dan_tidak_valid_jatuh_ke_bawaan(self):
        EvidenceFile.objects.create(file_name='Reg1.pdf', kelompok='REGULASI')
        r = self.masuk(self.admin).get(reverse('akreditasi:pusat_berkas'), {'kelompok': 'ASAL'})
        self.assertContains(r, 'Reg1.pdf')

    def test_tombol_cetak_hanya_untuk_pdf_dan_ada_unduh(self):
        EvidenceFile.objects.create(file_name='A.pdf', kelompok='SOP', file_url='https://c.test/A.pdf')
        EvidenceFile.objects.create(file_name='B.docx', kelompok='SOP', file_url='https://c.test/B.docx')
        r = self.masuk(self.admin).get(reverse('akreditasi:pusat_berkas'), {'kelompok': 'SOP'})
        self.assertContains(r, 'inline=1', count=1)
        self.assertContains(r, 'Unduh')

    def test_formulir_unggah_banyak_berkas_hanya_untuk_pengelola(self):
        url = reverse('akreditasi:pusat_berkas')
        r = self.masuk(self.admin).get(url)
        self.assertContains(r, 'multiple')
        r = self.masuk(self.asesor).get(url)
        self.assertNotContains(r, 'multiple')

    def test_menu_pusat_berkas_di_header_dengan_tiga_kelompok(self):
        r = self.masuk(self.staf).get(reverse('akreditasi:dashboard'))
        self.assertContains(r, 'Pusat Berkas')
        base = reverse('akreditasi:pusat_berkas')
        for k in ('REGULASI', 'PEDOMAN', 'SOP'):
            self.assertContains(r, f'{base}?kelompok={k}')

    def test_menu_tidak_tampil_untuk_pengguna_tanpa_profil(self):
        r = self.masuk(self.tanpa_profil).get(reverse('akreditasi:dashboard'))
        self.assertNotContains(r, 'pusat-berkas')


class TautanEpTest(PusatBerkasBase):
    def setUp(self):
        super().setUp()
        self.unggah([berkas('SK 012_DIR_XII_2026 Penetapan.pdf')])
        self.f = EvidenceFile.objects.get()
        self.url = reverse('akreditasi:pusat_berkas_tautan', args=[self.f.pk])

    def test_cari_ep_dari_kode(self):
        r = self.masuk(self.admin).get(self.url, {'q': 'TKRS-PB-1'})
        self.assertEqual(r.status_code, 200)
        self.assertContains(r, 'SK Direktur uji')

    def test_tautkan_membuat_salinan_dengan_metadata_dan_induk(self):
        r = self.masuk(self.admin).post(self.url, {'req_id': self.req.pk}, follow=True)
        self.assertEqual(r.status_code, 200)
        salinan = EvidenceFile.objects.get(requirement=self.req)
        self.assertEqual(salinan.induk_id, self.f.pk)
        self.assertEqual(salinan.nomor_dokumen, '012/DIR/XII/2026')
        self.assertEqual(salinan.file_name, self.f.file_name)
        self.assertEqual(salinan.kelompok, '')
        self.assertEqual(salinan.status, 'DRAFT')
        # induk tetap satu-satunya berkas Pusat Berkas
        self.assertEqual(EvidenceFile.objects.filter(kelompok='REGULASI').count(), 1)

    def test_tautan_ganda_ke_requirement_sama_tidak_digandakan(self):
        c = self.masuk(self.admin)
        c.post(self.url, {'req_id': self.req.pk})
        c.post(self.url, {'req_id': self.req.pk})
        self.assertEqual(EvidenceFile.objects.filter(requirement=self.req).count(), 1)

    def test_tautan_tampil_di_daftar(self):
        self.masuk(self.admin).post(self.url, {'req_id': self.req.pk})
        r = self.masuk(self.admin).get(reverse('akreditasi:pusat_berkas'))
        self.assertContains(r, 'TKRS-PB-1')

    def test_requirement_tidak_ada_404(self):
        r = self.masuk(self.admin).post(self.url, {'req_id': 999999})
        self.assertEqual(r.status_code, 404)

    def test_link_existing_doc_menyalin_metadata_berkas_pusat(self):
        r = self.masuk(self.admin).post(
            reverse('akreditasi:link_existing_doc'),
            data='{"req_id": %d, "file_id": %d}' % (self.req.pk, self.f.pk),
            content_type='application/json')
        self.assertEqual(r.status_code, 200)
        salinan = EvidenceFile.objects.get(requirement=self.req)
        self.assertEqual(salinan.nomor_dokumen, '012/DIR/XII/2026')
        self.assertEqual(salinan.induk_id, self.f.pk)
