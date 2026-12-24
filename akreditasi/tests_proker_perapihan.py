"""Perapihan layar program (Task 3C.7): unit dan tahun program, jalur unit penugasan, label aksi,
peringatan indikator usulan, konfirmasi penetapan, pilihan kosong, dan judul halaman."""
import html as html_lib
import re

from django.contrib.messages import get_messages
from django.contrib.staticfiles import finders
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from akreditasi import proker_akses
from akreditasi.models import UnitKerja
from akreditasi.proker_models import MasalahUnit, PenugasanPMKP, ProgramIndikator, ProgramKerja
from akreditasi.proker_services.program import buat_program
from akreditasi.risiko_models import IndikatorMutu
from akreditasi.tests_utils import make_unit, make_user


def _select(html, id_):
    """Daftar (nilai, teks, terpilih) tiap <option> pada <select id=...>, beserta tag pembukanya."""
    cocok = re.search(rf'(<select[^>]*\bid="{id_}"[^>]*>)(.*?)</select>', html, re.S)
    assert cocok, f'select #{id_} tidak ditemukan'
    opsi = [
        (nilai, html_lib.unescape(teks).strip(), 'selected' in sisa)
        for nilai, sisa, teks in re.findall(
            r'<option value="([^"]*)"([^>]*)>(.*?)</option>', cocok.group(2), re.S)]
    return cocok.group(1), opsi


def _tombol(html):
    """{(name, value): teks} semua tombol bernama."""
    return {
        (nama, nilai): teks.strip()
        for nama, nilai, teks in re.findall(
            r'<button[^>]*name="(\w+)" value="(\w+)"[^>]*>(.*?)</button>', html, re.S)}


class Dasar(TestCase):
    @classmethod
    def setUpTestData(cls):
        UnitKerja.objects.update(jenjang_proker=None, induk_proker=None, jenjang_proker_manual=False)
        cls.tahun = timezone.localdate().year
        cls.rs = make_unit('P37-RS', 'RS Uji', level=1, jenjang_proker=1)
        cls.bidang = make_unit('P37-BID', 'Bidang Uji', level=2, jenjang_proker=2, induk_proker=cls.rs)
        cls.irin = make_unit('P37-IRIN', 'Instalasi Uji', jenjang_proker=3, induk_proker=cls.bidang)
        cls.bangsal_a = make_unit('P37-BA', 'Bangsal A Uji', jenjang_proker=4, induk_proker=cls.irin)
        cls.bangsal_b = make_unit('P37-BB', 'Bangsal B Uji', jenjang_proker=4, induk_proker=cls.irin)
        cls.bidang2 = make_unit('P37-BID2', 'Bidang Lain', level=2, jenjang_proker=2, induk_proker=cls.rs)
        cls.irin2 = make_unit('P37-INS2', 'Instalasi Lain', jenjang_proker=3, induk_proker=cls.bidang2)
        cls.poli = make_unit('P37-POLI', 'Unit Lain', jenjang_proker=4, induk_proker=cls.irin2)
        cls.admin = make_user('p37_admin', 'ADMIN_RS', unit=cls.rs)
        cls.kepala_a = make_user('p37_kepala_a', 'KEPALA_UNIT', unit=cls.bangsal_a)
        cls.kepala_irin = make_user('p37_kepala_irin', 'KEPALA_UNIT', unit=cls.irin)
        cls.kepala_bidang = make_user('p37_kepala_bid', 'KEPALA_UNIT', unit=cls.bidang)
        cls.pj = make_user('p37_pj', 'STAF', unit=cls.poli)
        PenugasanPMKP.objects.create(user=cls.pj, unit=cls.bangsal_a, peran='PJ_PMKP_UNIT')
        cls.prog_a = buat_program(cls.bangsal_a, cls.tahun, cls.admin)

    def layar(self, program, **params):
        resp = self.client.get(reverse('akreditasi:proker_program_layar', args=[program.pk]), params)
        self.assertEqual(resp.status_code, 200)
        return resp

    def html(self, program, **params):
        return self.layar(program, **params).content.decode()

    def daftar(self):
        resp = self.client.get(reverse('akreditasi:proker_program_daftar'))
        self.assertEqual(resp.status_code, 200)
        return resp

    def anak(self, induk, jenjang):
        resp = self.client.get(reverse('akreditasi:proker_struktur_anak'),
                               {'induk': induk.pk, 'jenjang': jenjang})
        self.assertEqual(resp.status_code, 200)
        return [u['id'] for u in resp.json()['unit']]

    def usulan(self, program, kode, **kw):
        indikator = IndikatorMutu.objects.create(
            nama_indikator=f'Indikator {kode}', kode_indikator=kode, unit=program.unit, jenis='IMU',
            dimensi_mutu='AMAN', numerator='Patuh', denominator='Peluang', target_nilai=85,
            satuan='%')
        return ProgramIndikator.objects.create(program=program, indikator=indikator, **kw)


def _terpilih(resp):
    return [t['terpilih'] for t in resp.context['cascading']['tingkat']]


def _opsi(resp):
    return [[u.pk for u in t['opsi']] for t in resp.context['cascading']['tingkat']]


class ZonaSatuTests(Dasar):
    def test_zona1_memakai_unit_dan_tahun_program(self):
        program = buat_program(self.bangsal_b, self.tahun + 1, self.admin)
        self.client.force_login(self.kepala_irin)
        resp = self.layar(program)
        self.assertEqual(_terpilih(resp), [self.rs.pk, self.bidang.pk, self.irin.pk, self.bangsal_b.pk])
        _, opsi = _select(resp.content.decode(), 'proker-tahun')
        self.assertEqual([n for n, _, s in opsi if s], [str(self.tahun + 1)])

    def test_tahun_program_lama_tetap_tersedia(self):
        program = buat_program(self.bangsal_b, self.tahun - 3, self.admin)
        self.client.force_login(self.kepala_irin)
        _, opsi = _select(self.html(program), 'proker-tahun')
        self.assertEqual(
            [n for n, _, _ in opsi],
            ['', str(self.tahun - 3), str(self.tahun), str(self.tahun + 1)])
        self.assertEqual([n for n, _, s in opsi if s], [str(self.tahun - 3)])

    def test_daftar_mewajibkan_tahun(self):
        self.client.force_login(self.kepala_a)
        tag, opsi = _select(self.daftar().content.decode(), 'proker-tahun')
        self.assertIn('required', tag)
        self.assertEqual(opsi[0], ('', 'Pilih tahun', False))
        self.assertEqual([s for _, _, s in opsi if s], [])

    def test_server_menolak_tahun_kosong_atau_tidak_sah(self):
        self.client.force_login(self.kepala_a)
        sebelum = ProgramKerja.objects.count()
        for tahun in ('', 'abc', '9' * 5000):
            resp = self.client.post(reverse('akreditasi:proker_program_buat'),
                                    {'unit': self.bangsal_a.pk, 'tahun': tahun})
            self.assertEqual(resp.status_code, 400)
            self.assertEqual(resp.content.decode(), 'Tahun tidak valid.')
        self.assertEqual(ProgramKerja.objects.count(), sebelum)


class UnitPenugasanTests(Dasar):
    def test_pj_lintas_unit_dapat_memilih_unit_tugas(self):
        self.client.force_login(self.pj)
        opsi = _opsi(self.daftar())
        self.assertIn(self.bidang.pk, opsi[1])
        self.assertIn(self.bidang2.pk, opsi[1])
        # pemuatan jenjang bawah (proker_cascading.js) menawarkan jalur yang sama
        self.assertEqual(self.anak(self.rs, 2), [self.bidang.pk, self.bidang2.pk])
        self.assertEqual(self.anak(self.bidang, 3), [self.irin.pk])
        self.assertEqual(self.anak(self.irin, 4), [self.bangsal_a.pk])
        # layar program unit tugas: jalur terpilih milik program
        resp = self.layar(self.prog_a)
        self.assertEqual(_terpilih(resp), [self.rs.pk, self.bidang.pk, self.irin.pk, self.bangsal_a.pk])
        self.assertIn(self.bidang2.pk, _opsi(resp)[1], 'jalur unit sendiri tetap bisa dipilih')

    def test_leluhur_unit_tugas_tidak_menambah_hak_baca(self):
        program_irin = buat_program(self.irin, self.tahun, self.admin)
        program_bidang = buat_program(self.bidang, self.tahun, self.admin)
        lingkup = proker_akses.unit_lingkup_baca(self.pj)
        self.assertEqual(lingkup, {self.poli.pk, self.bangsal_a.pk})
        self.client.force_login(self.pj)
        for program in (program_irin, program_bidang):
            resp = self.client.get(reverse('akreditasi:proker_program_layar', args=[program.pk]))
            self.assertEqual(resp.status_code, 403)
        resp = self.client.post(reverse('akreditasi:proker_program_buat'),
                                {'unit': self.irin.pk, 'tahun': self.tahun + 1})
        self.assertEqual(resp.status_code, 403)

    def test_penugasan_berakhir_tidak_menampilkan_jalur(self):
        PenugasanPMKP.objects.filter(user=self.pj).update(aktif=False)
        self.client.force_login(self.pj)
        self.assertNotIn(self.bidang.pk, _opsi(self.daftar())[1])
        self.assertEqual(self.anak(self.rs, 2), [self.bidang2.pk])
        self.assertEqual(self.anak(self.bidang, 3), [])

    def test_jalur_pengguna_memakai_kueri_tetap(self):
        with self.assertNumQueries(3):
            ids = proker_akses.ids_jalur_unit(self.pj)
        self.assertEqual(ids, {
            u.pk for u in (self.rs, self.bidang, self.irin, self.bangsal_a,
                           self.bidang2, self.irin2, self.poli)})
        PenugasanPMKP.objects.create(user=self.pj, unit=self.bangsal_b, peran='PENGUMPUL_DATA')
        PenugasanPMKP.objects.create(user=self.pj, unit=self.irin2, peran='VALIDATOR_DATA')
        with self.assertNumQueries(3):
            proker_akses.ids_jalur_unit(self.pj)


class LabelAksiTests(Dasar):
    def test_label_tombol_membedakan_indikator_dan_program(self):
        self.usulan(self.prog_a, 'P37-1')
        MasalahUnit.objects.create(program=self.prog_a, judul='Masalah uji')
        self.client.force_login(self.kepala_a)
        self.assertEqual(_tombol(self.html(self.prog_a))[('aksi', 'AJUKAN')], 'Ajukan program')
        resp = self.client.post(reverse('akreditasi:proker_program_aksi', args=[self.prog_a.pk]),
                                {'aksi': 'AJUKAN'})
        self.assertEqual([str(m) for m in get_messages(resp.wsgi_request)],
                         ['Aksi Ajukan program berhasil dijalankan.'])
        self.client.force_login(self.kepala_irin)
        html = self.html(self.prog_a, tahap=6)
        tombol = _tombol(html)
        self.assertEqual(tombol[('aksi', 'SETUJUI')], 'Setujui program')
        self.assertEqual(tombol[('aksi', 'KEMBALIKAN')], 'Kembalikan program')
        self.assertEqual(tombol[('keputusan', 'SETUJUI')], 'Setujui indikator')
        self.assertEqual(tombol[('keputusan', 'TOLAK')], 'Tolak indikator')
        self.assertIn('placeholder="Catatan (wajib untuk Kembalikan program dan Buka revisi program)"', html)

    def test_label_teruskan_tetapkan_buka_revisi(self):
        program = buat_program(self.irin, self.tahun, self.admin)
        kepala_rs = make_user('p37_dirut', 'KEPALA_UNIT', unit=self.rs)
        for status, pengguna, kode, label in (
                ('DIAJUKAN', self.kepala_bidang, 'TERUSKAN', 'Teruskan program'),
                ('DIREVIEW', kepala_rs, 'TETAPKAN', 'Tetapkan program'),
                ('DITETAPKAN', kepala_rs, 'BUKA_REVISI', 'Buka revisi program')):
            ProgramKerja.objects.filter(pk=program.pk).update(status=status)
            self.client.force_login(pengguna)
            self.assertEqual(_tombol(self.html(program))[('aksi', kode)], label)

    def test_konfirmasi_hanya_pada_tetapkan(self):
        program = buat_program(self.irin, self.tahun, self.admin)
        ProgramKerja.objects.filter(pk=program.pk).update(status='DIREVIEW')
        self.client.force_login(make_user('p37_dirut', 'KEPALA_UNIT', unit=self.rs))
        html = self.html(program)
        konfirmasi = re.findall(r'<button[^>]*value="(\w+)"[^>]*data-konfirmasi="([^"]*)"', html)
        self.assertEqual(konfirmasi, [(
            'TETAPKAN',
            f'Tetapkan program {program.nomor}? Setelah ditetapkan, isi program terkunci.')])
        self.assertIn('js/proker_stepper', html)
        with open(finders.find('js/proker_stepper.js'), encoding='utf-8') as f:
            skrip = f.read()
        # peristiwa submit (bukan klik) agar kirim lewat tombol Enter ikut dikonfirmasi
        self.assertRegex(skrip, r"addEventListener\('submit'")
        self.assertIn('e.submitter', skrip)


PESAN_USULAN = ('{} indikator masih berstatus Usulan; belum disetujui, sehingga tidak ditawarkan '
                'sebagai usulan kegiatan baru di Tahap 7.')


class PeringatanUsulanTests(Dasar):
    def peringatan(self, program, pengguna):
        self.client.force_login(pengguna)
        return [p for p in self.layar(program).context['peringatan'] if 'berstatus Usulan' in p]

    def test_peringatan_indikator_usulan(self):
        self.usulan(self.prog_a, 'P37-1')
        self.usulan(self.prog_a, 'P37-2')
        self.usulan(self.prog_a, 'P37-3', status_penetapan='DISETUJUI')
        self.assertEqual(self.peringatan(self.prog_a, self.kepala_a), [PESAN_USULAN.format(2)])
        ProgramKerja.objects.filter(pk=self.prog_a.pk).update(status='DIAJUKAN')
        self.assertEqual(self.peringatan(self.prog_a, self.kepala_irin), [PESAN_USULAN.format(2)])
        self.assertIn(PESAN_USULAN.format(2), self.html(self.prog_a))

    def test_peringatan_prg_inst_di_tiap_langkah(self):
        program = buat_program(self.irin, self.tahun, self.admin)
        self.usulan(program, 'P37-9')
        dirut = make_user('p37_dirut', 'KEPALA_UNIT', unit=self.rs)
        for status, pengguna in (('DRAF', self.kepala_irin), ('DIAJUKAN', self.kepala_bidang),
                                 ('DIREVIEW', dirut)):
            ProgramKerja.objects.filter(pk=program.pk).update(status=status)
            self.assertEqual(self.peringatan(program, pengguna), [PESAN_USULAN.format(1)], status)

    def test_tanpa_usulan_tanpa_peringatan(self):
        self.usulan(self.prog_a, 'P37-3', status_penetapan='DITOLAK')
        self.assertEqual(self.peringatan(self.prog_a, self.kepala_a), [])

    def test_jenis_lain_tanpa_peringatan(self):
        program = buat_program(self.bidang, self.tahun, self.admin)
        self.usulan(program, 'P37-8')
        self.assertEqual(self.peringatan(program, self.kepala_bidang), [])


class PilihanKosongTests(Dasar):
    def test_pilihan_kosong_berbahasa_indonesia(self):
        masalah = MasalahUnit.objects.create(program=self.prog_a, judul='Masalah uji')
        self.client.force_login(self.admin)
        penugasan = self.client.get(reverse('akreditasi:proker_penugasan')).content.decode()
        self.assertEqual(_select(penugasan, 'id_user')[1][0][:2], ('', 'Pilih pengguna'))
        self.assertEqual(_select(penugasan, 'id_unit')[1][0][:2], ('', 'Pilih unit'))
        self.client.force_login(self.kepala_a)
        tahap5 = self.html(self.prog_a, tahap=5)
        self.assertEqual(_select(tahap5, 'baru_sumber_data')[1][0][:2], ('', 'Pilih sumber data'))
        baru = self.client.get(reverse(
            'akreditasi:proker_indikator_dari_masalah',
            args=[self.prog_a.pk, masalah.pk])).content.decode()
        self.assertEqual(_select(baru, 'id_dimensi_mutu')[1][0][:2], ('', 'Pilih dimensi mutu'))
        tahap1 = self.html(self.prog_a, tahap=1)
        self.assertIn('<option value="">Pilih sumber data</option>', tahap1)
        for html in (penugasan, tahap5, baru, tahap1):
            self.assertNotIn('Select an option', html)


class JudulHalamanTests(Dasar):
    def test_tidak_ada_layar_modul_berjudul_dashboard(self):
        masalah = MasalahUnit.objects.create(program=self.prog_a, judul='Masalah uji')
        pi = self.usulan(self.prog_a, 'P37-1')
        self.client.force_login(self.admin)
        layar = [
            (self.kepala_a, 'proker_program_daftar', [], 'Program Kerja'),
            (self.kepala_a, 'proker_program_layar', [self.prog_a.pk], self.prog_a.nomor),
            (self.admin, 'proker_struktur', [], 'Struktur Perencanaan'),
            (self.admin, 'proker_penugasan', [], 'Penugasan PMKP'),
            (self.kepala_a, 'proker_kapasitas', [], 'Kapasitas Unit'),
            (self.kepala_a, 'proker_indikator_profil', [self.prog_a.pk, pi.indikator_id],
             'Profil Indikator'),
            (self.kepala_a, 'proker_indikator_dari_masalah', [self.prog_a.pk, masalah.pk],
             'Profil Indikator'),
        ]
        for pengguna, nama, args, judul in layar:
            with self.subTest(nama):
                self.client.force_login(pengguna)
                resp = self.client.get(reverse(f'akreditasi:{nama}', args=args))
                self.assertEqual(resp.status_code, 200)
                html = resp.content.decode()
                h1 = re.findall(r'<h1[^>]*>(.*?)</h1>', html, re.S)
                self.assertEqual([t.strip() for t in h1], [judul])
                self.assertIn('<h1 class="page-title">', html)
                self.assertIn(f'<title>{judul} | ARIMA</title>', html)
                remah = re.search(r'<ol class="v3-breadcrumb">(.*?)</ol>', html, re.S).group(1)
                self.assertNotIn('Dashboard', remah)
                self.assertIn('Program Kerja', remah)
                if nama != 'proker_program_daftar':
                    self.assertIn(f'href="{reverse("akreditasi:proker_program_daftar")}"', remah)
