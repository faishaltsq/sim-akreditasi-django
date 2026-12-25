from unittest import mock

from django.contrib.auth.models import User
from django.contrib.messages import get_messages
from django.core.exceptions import ValidationError
from django.db import connection
from django.test import RequestFactory, TestCase
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from akreditasi.models import EvidenceFile, UnitKerja
from akreditasi.proker_models import MasalahUnit, PersetujuanProker, ProgramKerja
from akreditasi.proker_services.program import TAHAP_STEPPER, TAHAP_TEMPLATE, buat_program
from akreditasi.templatetags.proker_tags import proker_menu_topbar
from akreditasi.tests_utils import make_unit, make_user

NAMA_TAHAP = [
    'Pengumpulan Data & Log Insiden',
    'Validasi Data & Grading Insiden',
    'Agregasi, Analisis Statistik, Benchmarking, & Efisiensi',
    'Penyusunan Profil Unit, Latar Belakang, & Tujuan Program',
    'Prioritas Masalah (USG & Risiko)',
    'Penetapan Indikator Mutu (IMUT) & 20 Elemen Profil',
    'Mitigasi Risiko, Perencanaan BSC, Program Kerja, Rincian Kegiatan & RAB',
    'Pelaksanaan',
    'Evaluasi dan Monitoring (Traffic Light & Evidence Vault), & RCA/RTL',
    'Penilaian Kinerja Unit; Bidang Manajemen',
]


class ProgramViewsDasar(TestCase):
    @classmethod
    def setUpTestData(cls):
        UnitKerja.objects.update(jenjang_proker=None, induk_proker=None, jenjang_proker_manual=False)
        cls.tahun = timezone.localdate().year
        cls.rs = make_unit('T14-RS', 'RS Uji', level=1, jenjang_proker=1)
        cls.bidang = make_unit('T14-BID', 'Bidang Uji', level=2, jenjang_proker=2, induk_proker=cls.rs)
        cls.irin = make_unit('T14-IRIN', 'Instalasi Uji', jenjang_proker=3, induk_proker=cls.bidang)
        cls.bangsal_a = make_unit('T14-BA', 'Bangsal A Uji', jenjang_proker=4, induk_proker=cls.irin)
        cls.bangsal_b = make_unit('T14-BB', 'Bangsal B Uji', jenjang_proker=4, induk_proker=cls.irin)
        cls.tanpa_jenjang = make_unit('T14-NOL', 'Unit Tanpa Jenjang')
        cls.admin = make_user('t14_admin', 'ADMIN_RS', unit=cls.rs)
        cls.kepala_a = make_user('t14_kepala_a', 'KEPALA_UNIT', unit=cls.bangsal_a)
        cls.kepala_irin = make_user('t14_kepala_irin', 'KEPALA_UNIT', unit=cls.irin)
        cls.prog_a = buat_program(cls.bangsal_a, cls.tahun, cls.admin)
        cls.prog_b = buat_program(cls.bangsal_b, cls.tahun, cls.admin)

    def layar(self, program, **params):
        return self.client.get(reverse('akreditasi:proker_program_layar', args=[program.pk]), params)

    def isian(self, program, **data):
        return self.client.post(reverse('akreditasi:proker_program_isian', args=[program.pk]), data)

    def aksi(self, program, **data):
        return self.client.post(reverse('akreditasi:proker_program_aksi', args=[program.pk]), data)

    def pesan(self, resp):
        return [str(m) for m in get_messages(resp.wsgi_request)]


class AksesDanBuatTests(ProgramViewsDasar):
    def test_program_unit_b_403(self):  # RF-1
        self.client.force_login(self.kepala_a)
        self.assertEqual(self.layar(self.prog_b).status_code, 403)
        self.assertEqual(self.isian(self.prog_b, pendahuluan='diubah').status_code, 403)
        self.assertEqual(self.aksi(self.prog_b, aksi='AJUKAN').status_code, 403)
        self.assertEqual(self.client.post(
            reverse('akreditasi:proker_program_regulasi', args=[self.prog_b.pk]), {}).status_code, 403)
        self.prog_b.refresh_from_db()
        self.assertEqual(self.prog_b.pendahuluan, '')
        self.assertEqual(self.prog_b.status, 'DRAF')

    def test_program_tidak_ada_404(self):
        self.client.force_login(self.admin)
        self.assertEqual(self.client.get(
            reverse('akreditasi:proker_program_layar', args=[999999])).status_code, 404)

    def test_login_wajib(self):
        resp = self.client.get(reverse('akreditasi:proker_program_daftar'))
        self.assertEqual(resp.status_code, 302)
        self.assertIn('login', resp.url)

    def test_buat_program_via_post_dan_get_tidak_membuat(self):  # RF-5
        baru = make_unit('T14-BC', 'Bangsal C Uji', jenjang_proker=4, induk_proker=self.irin)
        kepala_c = make_user('t14_kepala_c', 'KEPALA_UNIT', unit=baru)
        self.client.force_login(kepala_c)
        sebelum = ProgramKerja.objects.count()
        self.assertEqual(self.client.get(reverse('akreditasi:proker_program_daftar')).status_code, 200)
        self.assertEqual(ProgramKerja.objects.count(), sebelum)
        resp = self.client.post(reverse('akreditasi:proker_program_buat'),
                                {'unit': baru.pk, 'tahun': self.tahun})
        program = ProgramKerja.objects.get(unit=baru, tahun=self.tahun)
        self.assertEqual(program.nomor, f'RK-UNIT-T14-BC-{self.tahun}-01')
        self.assertEqual(program.status, 'DRAF')
        self.assertRedirects(resp, reverse('akreditasi:proker_program_layar', args=[program.pk])
                             + '?tahap=4', fetch_redirect_response=False)

    def test_buat_program_unit_lain_403(self):
        self.client.force_login(self.kepala_a)
        sebelum = ProgramKerja.objects.count()
        resp = self.client.post(reverse('akreditasi:proker_program_buat'),
                                {'unit': self.bangsal_b.pk, 'tahun': self.tahun + 1})
        self.assertEqual(resp.status_code, 403)
        self.assertEqual(ProgramKerja.objects.count(), sebelum)

    def test_buat_program_unit_tidak_valid_400(self):
        self.client.force_login(self.admin)
        url = reverse('akreditasi:proker_program_buat')
        sebelum = ProgramKerja.objects.count()
        for data in ({'unit': self.tanpa_jenjang.pk, 'tahun': self.tahun},
                     {'unit': 999999, 'tahun': self.tahun},
                     {'unit': 'abc', 'tahun': self.tahun},
                     {'tahun': self.tahun},
                     {'unit': self.bangsal_a.pk, 'tahun': 'x'}):
            self.assertEqual(self.client.post(url, data).status_code, 400, data)
        self.assertEqual(ProgramKerja.objects.count(), sebelum)

    def test_buat_program_ganda_mengarah_ke_program_ada(self):
        self.client.force_login(self.kepala_a)
        resp = self.client.post(reverse('akreditasi:proker_program_buat'),
                                {'unit': self.bangsal_a.pk, 'tahun': self.tahun})
        self.assertRedirects(resp, reverse('akreditasi:proker_program_layar', args=[self.prog_a.pk]),
                             fetch_redirect_response=False)
        self.assertEqual(ProgramKerja.objects.filter(unit=self.bangsal_a, tahun=self.tahun).count(), 1)
        self.assertTrue(self.pesan(resp))

    def test_buat_program_ganda_tanpa_pk_ke_daftar(self):
        self.client.force_login(self.kepala_a)
        galat = ValidationError('Sudah ada.', code='ganda', params={'pk': None})
        with mock.patch('akreditasi.proker_views.buat_program', side_effect=galat):
            resp = self.client.post(reverse('akreditasi:proker_program_buat'),
                                    {'unit': self.bangsal_a.pk, 'tahun': self.tahun + 3})
        self.assertRedirects(resp, reverse('akreditasi:proker_program_daftar'),
                             fetch_redirect_response=False)
        self.assertIn('Sudah ada.', self.pesan(resp))

    def test_daftar_dibatasi_lingkup_dan_filter_tahun(self):
        depan = buat_program(self.bangsal_a, self.tahun + 1, self.admin)
        self.client.force_login(self.kepala_a)
        resp = self.client.get(reverse('akreditasi:proker_program_daftar'))
        self.assertEqual({p.pk for p in resp.context['program']}, {self.prog_a.pk, depan.pk})
        resp = self.client.get(reverse('akreditasi:proker_program_daftar'), {'tahun': self.tahun + 1})
        self.assertEqual([p.pk for p in resp.context['program']], [depan.pk])


class IsianTests(ProgramViewsDasar):
    def test_isian_menyimpan_saat_draf(self):
        self.client.force_login(self.kepala_a)
        resp = self.isian(self.prog_a, pendahuluan='Pendahuluan uji', latar_belakang='Latar uji')
        self.assertEqual(resp.status_code, 302)
        self.prog_a.refresh_from_db()
        self.assertEqual(self.prog_a.pendahuluan, 'Pendahuluan uji')
        self.assertEqual(self.prog_a.latar_belakang, 'Latar uji')

    def test_isian_hanya_saat_draf_atau_dikembalikan(self):
        self.client.force_login(self.kepala_a)
        for status in ('DIAJUKAN', 'DITETAPKAN'):
            ProgramKerja.objects.filter(pk=self.prog_a.pk).update(status=status)
            # Penyunting mendapat halaman berpesan, bukan 403 (Task 9.F C1); tidak disimpan.
            self.assertContains(
                self.isian(self.prog_a, pendahuluan='x'), 'Tidak ada bab yang disimpan.')
            self.prog_a.refresh_from_db()
            self.assertEqual(self.prog_a.pendahuluan, '', status)
        ProgramKerja.objects.filter(pk=self.prog_a.pk).update(status='DIKEMBALIKAN')
        self.assertEqual(self.isian(self.prog_a, pendahuluan='ok').status_code, 302)
        self.prog_a.refresh_from_db()
        self.assertEqual(self.prog_a.pendahuluan, 'ok')

    def test_isian_menolak_field_tak_dikenal(self):
        self.client.force_login(self.kepala_a)
        resp = self.isian(self.prog_a, pendahuluan='baru', status='DITETAPKAN')
        self.assertEqual(resp.status_code, 400)
        self.prog_a.refresh_from_db()
        self.assertEqual(self.prog_a.status, 'DRAF')
        self.assertEqual(self.prog_a.pendahuluan, '')

    def test_sumber_isian_ai_berubah_manual_saat_diedit(self):
        ProgramKerja.objects.filter(pk=self.prog_a.pk).update(
            pendahuluan='Draf AI', latar_belakang='Latar AI',
            sumber_isian={'pendahuluan': 'AI', 'latar_belakang': 'AI'})
        self.client.force_login(self.kepala_a)
        self.isian(self.prog_a, pendahuluan='Diedit manusia', latar_belakang='Latar AI')
        self.prog_a.refresh_from_db()
        self.assertEqual(self.prog_a.sumber_isian['pendahuluan'], 'MANUAL')
        self.assertEqual(self.prog_a.sumber_isian['latar_belakang'], 'AI')

    def test_crlf_dari_peramban_tidak_mengubah_sumber_ai(self):
        teks = 'Baris satu\nBaris dua\nBaris tiga'
        ProgramKerja.objects.filter(pk=self.prog_a.pk).update(
            pendahuluan=teks, sumber_isian={'pendahuluan': 'AI'})
        self.client.force_login(self.kepala_a)
        self.isian(self.prog_a, pendahuluan=teks.replace('\n', '\r\n'))
        self.prog_a.refresh_from_db()
        self.assertEqual(self.prog_a.sumber_isian['pendahuluan'], 'AI')
        self.assertEqual(self.prog_a.pendahuluan, teks)
        self.isian(self.prog_a, pendahuluan='Baris satu\r\nBerubah\rlagi')
        self.prog_a.refresh_from_db()
        self.assertEqual(self.prog_a.sumber_isian['pendahuluan'], 'MANUAL')
        self.assertEqual(self.prog_a.pendahuluan, 'Baris satu\nBerubah\nlagi')

    def test_perbarui_sumber_helper(self):
        from akreditasi.proker_services.program import perbarui_sumber
        program = ProgramKerja(pendahuluan='a', sumber_isian={'pendahuluan': 'AI'})
        self.assertTrue(perbarui_sumber(program, 'pendahuluan', 'b'))
        self.assertEqual(program.sumber_isian['pendahuluan'], 'MANUAL')
        self.assertFalse(perbarui_sumber(program, 'tujuan_umum', 'c'))
        self.assertNotIn('tujuan_umum', program.sumber_isian)


class LayarTests(ProgramViewsDasar):
    def test_stepper_urutan_dan_nama_10_tahap_sesuai_dokumen(self):  # R15
        self.assertEqual(TAHAP_STEPPER, tuple((i, n) for i, n in enumerate(NAMA_TAHAP, 1)))
        self.client.force_login(self.kepala_a)
        html = self.layar(self.prog_a).content.decode()
        posisi = -1
        for nama in NAMA_TAHAP:
            ditemukan = html.index(nama.replace('&', '&amp;'), posisi + 1)
            self.assertGreater(ditemukan, posisi)
            posisi = ditemukan
        self.assertEqual(html.count('data-langkah="'), 10)

    def test_layar_memuat_tiga_zona(self):
        ProgramKerja.objects.filter(pk=self.prog_a.induk_id).update(tujuan_umum='Tujuan induk uji')
        induk = buat_program(self.irin, self.tahun, self.admin)
        ProgramKerja.objects.filter(pk=induk.pk).update(tujuan_umum='Tujuan induk uji')
        program = ProgramKerja.objects.get(pk=self.prog_a.pk)
        program.induk = induk
        program.save()
        self.client.force_login(self.kepala_a)
        html = self.layar(program).content.decode()
        for zona in ('1', '2a', '2b', '3'):
            self.assertIn(f'data-zona="{zona}"', html)
        self.assertEqual(html.count('data-langkah="'), 10)
        self.assertIn('Tujuan induk uji', html)
        self.assertIn('pmkp-panel-warisan', html)

    def test_tahap_4_memuat_isian_dan_semua_tahap_sudah_dibangun(self):
        self.assertEqual(set(TAHAP_TEMPLATE), set(range(1, 11)))
        self.client.force_login(self.kepala_a)
        html4 = self.layar(self.prog_a, tahap=4).content.decode()
        self.assertIn('name="pendahuluan"', html4)
        self.assertNotIn('data-tahap-segera', html4)
        html10 = self.layar(self.prog_a, tahap=10).content.decode()
        self.assertIn('data-tahap-kinerja', html10)
        self.assertNotIn('data-tahap-segera', html10)
        self.assertNotIn('name="pendahuluan"', html10)

    def test_tahap_tidak_valid_jatuh_ke_tahap_1(self):
        self.client.force_login(self.kepala_a)
        self.assertIn('data-tahap-data', self.layar(self.prog_a, tahap='99').content.decode())
        self.assertIn('data-tahap-data', self.layar(self.prog_a, tahap='abc').content.decode())

    def test_isian_hanya_tampil_bila_boleh_sunting(self):
        ProgramKerja.objects.filter(pk=self.prog_a.pk).update(status='DIAJUKAN')
        self.client.force_login(self.kepala_a)
        html = self.layar(self.prog_a, tahap=4).content.decode()
        self.assertNotIn('<textarea', html)

    def test_tombol_aksi_hanya_yang_diizinkan(self):
        self.client.force_login(self.kepala_a)
        html = self.layar(self.prog_a).content.decode()
        self.assertIn('value="AJUKAN"', html)
        self.assertNotIn('value="SETUJUI"', html)
        self.assertNotIn('Setujui', html)

    def test_aksi_ajukan_lalu_kepala_induk_setujui(self):
        # Pemeriksa USG (Tahap 5) menolak RK-UNIT tanpa masalah.
        MasalahUnit.objects.create(program=self.prog_a, judul='Masalah uji alur')
        self.client.force_login(self.kepala_a)
        resp = self.aksi(self.prog_a, aksi='AJUKAN')
        self.assertRedirects(resp, reverse('akreditasi:proker_program_layar', args=[self.prog_a.pk]),
                             fetch_redirect_response=False)
        self.prog_a.refresh_from_db()
        self.assertEqual(self.prog_a.status, 'DIAJUKAN')
        self.client.force_login(self.kepala_irin)
        self.assertIn('value="SETUJUI"', self.layar(self.prog_a).content.decode())
        self.aksi(self.prog_a, aksi='SETUJUI')
        self.prog_a.refresh_from_db()
        self.assertEqual(self.prog_a.status, 'DISETUJUI')
        self.assertEqual(PersetujuanProker.objects.filter(program=self.prog_a).count(), 2)

    def test_alur_ditolak_menjadi_pesan_bukan_500(self):
        self.client.force_login(self.kepala_a)
        resp = self.aksi(self.prog_a, aksi='SETUJUI')
        self.assertRedirects(resp, reverse('akreditasi:proker_program_layar', args=[self.prog_a.pk]),
                             fetch_redirect_response=False)
        self.assertTrue(self.pesan(resp))
        self.prog_a.refresh_from_db()
        self.assertEqual(self.prog_a.status, 'DRAF')
        resp = self.aksi(self.prog_a, aksi='NGAWUR')
        self.assertEqual(resp.status_code, 302)
        self.assertTrue(self.pesan(resp))

    def test_peringatan_ajukan_tampil_di_bilah_aksi(self):
        make_unit('T14-BD', 'Bangsal D Uji', jenjang_proker=4, induk_proker=self.irin)
        program = buat_program(self.irin, self.tahun, self.admin)
        self.client.force_login(self.kepala_irin)
        html = self.layar(program).content.decode()
        self.assertIn('belum memiliki RK-UNIT', html)


class RegulasiTests(ProgramViewsDasar):
    def setUp(self):
        self.sop = EvidenceFile.objects.create(file_name='sop-uji.pdf', kelompok='SOP')
        self.reg = EvidenceFile.objects.create(file_name='reg-uji.pdf', kelompok='REGULASI')
        self.bukti_ep = EvidenceFile.objects.create(file_name='bukti-ep.pdf', kelompok='')
        self.url = reverse('akreditasi:proker_program_regulasi', args=[self.prog_a.pk])

    def test_regulasi_tersimpan_dan_tampil_di_panel_kiri(self):
        self.client.force_login(self.kepala_a)
        resp = self.client.post(self.url, {'dokumen': [self.sop.pk, self.reg.pk]})
        self.assertEqual(resp.status_code, 302)
        self.assertEqual(set(self.prog_a.regulasi_acuan.values_list('pk', flat=True)),
                         {self.sop.pk, self.reg.pk})
        self.assertIn('sop-uji', self.layar(self.prog_a).content.decode())

    def test_id_di_luar_pusat_berkas_400_dan_tidak_tersimpan(self):
        self.client.force_login(self.kepala_a)
        for dokumen in ([self.sop.pk, self.bukti_ep.pk], [self.sop.pk, 999999], [self.sop.pk, 'x']):
            resp = self.client.post(self.url, {'dokumen': dokumen})
            self.assertEqual(resp.status_code, 400, dokumen)
        self.assertEqual(self.prog_a.regulasi_acuan.count(), 0)

    def test_regulasi_hanya_saat_boleh_sunting(self):
        ProgramKerja.objects.filter(pk=self.prog_a.pk).update(status='DIAJUKAN')
        self.client.force_login(self.kepala_a)
        self.assertEqual(self.client.post(self.url, {'dokumen': [self.sop.pk]}).status_code, 403)
        self.assertEqual(self.prog_a.regulasi_acuan.count(), 0)

    def test_filter_panel_kiri_sop_dan_regulasi(self):
        self.client.force_login(self.kepala_a)

        def nama(**params):
            return {f.file_name for f in self.layar(self.prog_a, **params).context['berkas_lain']}
        spo, regulasi, semua = nama(berkas='spo'), nama(berkas='regulasi'), nama()
        self.assertIn('sop-uji.pdf', spo)
        self.assertNotIn('reg-uji.pdf', spo)
        self.assertIn('reg-uji.pdf', regulasi)
        self.assertNotIn('sop-uji.pdf', regulasi)
        self.assertLessEqual({'sop-uji.pdf', 'reg-uji.pdf'}, semua)
        self.assertNotIn('bukti-ep.pdf', semua)


class RegulasiLanjutanTests(ProgramViewsDasar):
    def test_daftar_kandidat_terpotong_dapat_dicari(self):
        from akreditasi.proker_views import BATAS_BERKAS_PANEL
        EvidenceFile.objects.filter(kelompok__in=['REGULASI', 'PEDOMAN', 'SOP'],
                                    requirement__isnull=True).delete()
        for i in range(BATAS_BERKAS_PANEL + 1):
            EvidenceFile.objects.create(file_name=f'dok-{i:03d}.pdf', kelompok='SOP')
        terakhir = f'dok-{BATAS_BERKAS_PANEL:03d}.pdf'
        self.client.force_login(self.kepala_a)
        resp = self.layar(self.prog_a)
        self.assertNotIn(terakhir, {f.file_name for f in resp.context['berkas_lain']})
        self.assertContains(resp, f'Menampilkan {BATAS_BERKAS_PANEL} dari {BATAS_BERKAS_PANEL + 1} dokumen')
        resp = self.layar(self.prog_a, cari=f'{BATAS_BERKAS_PANEL:03d}')
        self.assertEqual([f.file_name for f in resp.context['berkas_lain']], [terakhir])
        self.assertNotContains(resp, 'Menampilkan')

    def test_lampiran_basi_tidak_memblokir_simpan(self):
        basi = EvidenceFile.objects.create(file_name='lama.pdf', kelompok='SOP')
        baru = EvidenceFile.objects.create(file_name='baru.pdf', kelompok='SOP')
        tersembunyi = EvidenceFile.objects.create(file_name='tersembunyi.pdf', kelompok='')
        self.prog_a.regulasi_acuan.add(basi)
        EvidenceFile.objects.filter(pk=basi.pk).update(kelompok='')
        url = reverse('akreditasi:proker_program_regulasi', args=[self.prog_a.pk])
        self.client.force_login(self.kepala_a)
        resp = self.client.post(url, {'dokumen': [basi.pk, baru.pk]})
        self.assertEqual(resp.status_code, 302)
        self.assertEqual(set(self.prog_a.regulasi_acuan.values_list('pk', flat=True)), {basi.pk, baru.pk})
        resp = self.client.post(url, {'dokumen': [basi.pk, baru.pk, tersembunyi.pk]})
        self.assertEqual(resp.status_code, 400)
        self.assertEqual(set(self.prog_a.regulasi_acuan.values_list('pk', flat=True)), {basi.pk, baru.pk})


class MenuProgramTests(ProgramViewsDasar):
    def render_tag(self, user):
        request = RequestFactory().get('/')
        request.user = user
        return proker_menu_topbar(request)

    def test_menu_topbar_mengelompokkan_program_per_jenis_tahun_ini_dan_depan(self):
        depan = buat_program(self.bangsal_a, self.tahun + 1, self.admin)
        jauh = buat_program(self.bangsal_a, self.tahun + 2, self.admin)  # di luar jendela
        buat_program(self.bangsal_a, self.tahun - 1, self.admin)
        buat_program(self.irin, self.tahun, self.admin)
        konteks = self.render_tag(self.admin)
        jenis = [k['jenis'] for k in konteks['kelompok']]
        self.assertEqual(jenis, ['Program Kerja Instalasi', 'Rencana Kerja Unit'])
        rk = konteks['kelompok'][1]['program']
        self.assertEqual(len(rk), 3)  # A+B tahun ini, A tahun depan
        self.assertTrue(all(p['url'].startswith('/') for p in rk))
        super_user = User.objects.create_superuser('t14_super', password='x')
        self.client.force_login(super_user)
        html = self.client.get(reverse('akreditasi:dashboard')).content.decode()
        self.assertIn(reverse('akreditasi:proker_program_layar', args=[depan.pk]), html)
        self.assertNotIn(reverse('akreditasi:proker_program_layar', args=[jauh.pk]), html)

    def test_menu_dibatasi_lingkup(self):
        konteks = self.render_tag(self.kepala_a)
        nama = [p['nama'] for k in konteks['kelompok'] for p in k['program']]
        self.assertEqual(len(nama), 1)
        self.assertIn(self.prog_a.nomor, nama[0])

    def test_menu_satu_kueri_program_dan_tetap(self):
        def hitung(user):
            with CaptureQueriesContext(connection) as ctx:
                self.render_tag(user)
            return [q['sql'] for q in ctx.captured_queries
                    if 'akreditasi_programkerja' in q['sql']]
        sedikit = hitung(self.admin)
        for i in range(5):
            buat_program(make_unit(f'T14-X{i}', f'Unit X{i}', jenjang_proker=4,
                                   induk_proker=self.irin), self.tahun, self.admin)
        banyak = hitung(self.admin)
        self.assertEqual(len(sedikit), 1)
        self.assertEqual(len(banyak), 1)


class IsianDiajukanRekanTest(ProgramViewsDasar):
    """Task 9.F C1: rekan mengajukan program selagi pengguna masih mengetik."""

    def test_ketikan_tetap_tampil_dengan_pesan(self):
        irin = buat_program(self.irin, self.tahun, self.admin)
        self.assertNotEqual(irin.jenis, 'RK_UNIT')  # Tahap 7 RK-UNIT tidak memuat bab
        for pengguna, program, tahap, bidang in (
                (self.kepala_a, self.prog_a, 4, 'pendahuluan'),
                (self.kepala_irin, irin, 7, 'cara_melaksanakan')):
            self.client.force_login(pengguna)
            ProgramKerja.objects.filter(pk=program.pk).update(status='DIAJUKAN')
            resp = self.isian(program, tahap=tahap, **{bidang: f'Ketikan <b>{tahap}</b>'})
            self.assertEqual(resp.status_code, 200, tahap)
            self.assertContains(resp, 'Tidak ada bab yang disimpan.')
            self.assertContains(resp, f'Ketikan &lt;b&gt;{tahap}&lt;/b&gt;</textarea>')
            self.assertContains(resp, 'belum tersimpan')
            program.refresh_from_db()
            self.assertEqual(getattr(program, bidang), '')

    def test_pembaca_yang_tak_pernah_berhak_tetap_403(self):
        self.client.force_login(self.admin)
        for status in ('DRAF', 'DIAJUKAN'):
            ProgramKerja.objects.filter(pk=self.prog_a.pk).update(status=status)
            resp = self.isian(self.prog_a, tahap=4, pendahuluan='x')
            self.assertEqual(resp.status_code, 403, status)
            self.assertEqual(self.layar(self.prog_a, tahap=4).status_code, 200)
