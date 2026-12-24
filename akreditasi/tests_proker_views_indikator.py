"""Tes layar Tahap 6: profil indikator, target bertahap, usulan, dan keputusan atasan."""
from decimal import Decimal

from django.contrib.messages import get_messages
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from akreditasi.models import AuditLog, UnitKerja
from akreditasi.proker_models import CapaianTahunanManual, MasalahUnit, ProgramIndikator, TargetIndikator
from akreditasi.proker_services.program import TAHAP_TEMPLATE, buat_program
from akreditasi.risiko_models import CatatanIndikator, IndikatorMutu
from akreditasi.tests_utils import make_unit, make_user

PROFIL = {
    'dasar_pemikiran': 'Dasar', 'tujuan': 'Tujuan', 'definisi_operasional': 'Definisi',
    'kriteria_inklusi': 'Inklusi', 'kriteria_eksklusi': 'Eksklusi',
    'metode_pengumpulan': 'Metode', 'sumber_data': 'Sumber', 'instrumen': 'Instrumen',
    'populasi_sampel': 'Populasi', 'periode_pengumpulan': 'Bulanan',
    'periode_analisis': 'Triwulanan', 'penyajian_data': 'Grafik', 'rujukan_regulasi': 'PMK 30',
}


class IndikatorViewDasar(TestCase):
    @classmethod
    def setUpTestData(cls):
        UnitKerja.objects.update(jenjang_proker=None, induk_proker=None, jenjang_proker_manual=False)
        cls.tahun = timezone.localdate().year
        cls.rs = make_unit('T33-RS', 'RS Uji', level=1, jenjang_proker=1)
        cls.bidang = make_unit('T33-BID', 'Bidang Uji', level=2, jenjang_proker=2, induk_proker=cls.rs)
        cls.irin = make_unit('T33-IRIN', 'Instalasi Uji', jenjang_proker=3, induk_proker=cls.bidang)
        cls.unit_a = make_unit('T33-A', 'Bangsal A', jenjang_proker=4, induk_proker=cls.irin)
        cls.unit_b = make_unit('T33-B', 'Bangsal B', jenjang_proker=4, induk_proker=cls.irin)
        cls.admin = make_user('t33_admin', 'ADMIN_RS', unit=cls.rs)
        cls.kepala_a = make_user('t33_kepala_a', 'KEPALA_UNIT', unit=cls.unit_a)
        cls.kepala_b = make_user('t33_kepala_b', 'KEPALA_UNIT', unit=cls.unit_b)
        cls.kepala_irin = make_user('t33_kepala_irin', 'KEPALA_UNIT', unit=cls.irin)
        cls.prog_a = buat_program(cls.unit_a, cls.tahun, cls.admin)
        cls.prog_b = buat_program(cls.unit_b, cls.tahun, cls.admin)

    def url(self, nama, program, *args):
        return reverse(f'akreditasi:{nama}', args=[program.pk, *args])

    def layar(self, program, tahap=6):
        return self.client.get(self.url('proker_program_layar', program), {'tahap': tahap})

    def pesan(self, resp):
        return [str(m) for m in get_messages(resp.wsgi_request)]

    def ind(self, unit, kode, **kw):
        data = dict(
            nama_indikator='Kepatuhan Cuci Tangan', kode_indikator=kode, unit=unit, jenis='IMU',
            dimensi_mutu='AMAN', numerator='Patuh', denominator='Peluang',
            target_nilai=Decimal('85'), satuan='%')
        data.update(kw)
        return IndikatorMutu.objects.create(**data)

    def usulan(self, program, indikator, **kw):
        return ProgramIndikator.objects.create(program=program, indikator=indikator, **kw)


class AksesTests(IndikatorViewDasar):
    def test_indikator_dan_putusan_unit_lain_403(self):  # RF-1
        ind_b = self.ind(self.unit_b, 'T33-B1')
        pi_b = self.usulan(self.prog_b, ind_b)
        self.client.force_login(self.kepala_a)
        # unit lain, program unit lain
        self.assertEqual(self.client.post(
            self.url('proker_indikator_target', self.prog_b, ind_b.pk),
            {'tahunan': '90'}).status_code, 403)
        self.assertEqual(self.client.post(
            self.url('proker_indikator_putus', self.prog_b, pi_b.pk),
            {'keputusan': 'SETUJUI'}).status_code, 403)
        self.assertEqual(self.client.get(
            self.url('proker_indikator_profil', self.prog_b, ind_b.pk)).status_code, 403)
        # indikator unit lain lewat program sendiri
        for nama in ('proker_indikator_profil',):
            self.assertEqual(self.client.get(
                self.url(nama, self.prog_a, ind_b.pk)).status_code, 403)
        self.assertEqual(self.client.post(
            self.url('proker_indikator_target', self.prog_a, ind_b.pk),
            {'tahunan': '90'}).status_code, 403)
        self.assertEqual(self.client.post(
            self.url('proker_indikator_usul', self.prog_a), {'indikator': ind_b.pk}).status_code, 403)
        # piid milik program lain lewat program sendiri
        self.assertEqual(self.client.post(
            self.url('proker_indikator_putus', self.prog_a, pi_b.pk),
            {'keputusan': 'SETUJUI'}).status_code, 403)
        pi_b.refresh_from_db()
        self.assertEqual(pi_b.status_penetapan, 'USULAN')
        self.assertFalse(TargetIndikator.objects.exists())
        self.assertFalse(ProgramIndikator.objects.filter(program=self.prog_a).exists())

    def test_putus_hanya_atasan(self):
        ind = self.ind(self.unit_a, 'T33-A1')
        pi = self.usulan(self.prog_a, ind)
        url = self.url('proker_indikator_putus', self.prog_a, pi.pk)
        self.client.force_login(self.kepala_a)  # kepala unit sendiri bukan atasan
        self.assertEqual(self.client.post(url, {'keputusan': 'SETUJUI'}).status_code, 403)
        pi.refresh_from_db()
        self.assertEqual(pi.status_penetapan, 'USULAN')
        self.client.force_login(self.kepala_irin)
        resp = self.client.post(url, {'keputusan': 'SETUJUI'})
        self.assertEqual(resp.status_code, 302)
        self.assertTrue(resp['Location'].endswith('?tahap=6'))
        pi.refresh_from_db()
        self.assertEqual(pi.status_penetapan, 'DISETUJUI')

    def test_putus_tolak_tanpa_catatan_tidak_mengubah(self):
        pi = self.usulan(self.prog_a, self.ind(self.unit_a, 'T33-A1'))
        self.client.force_login(self.kepala_irin)
        resp = self.client.post(
            self.url('proker_indikator_putus', self.prog_a, pi.pk), {'keputusan': 'TOLAK'})
        self.assertEqual(resp.status_code, 302)
        self.assertTrue(resp['Location'].endswith('?tahap=6'))
        pi.refresh_from_db()
        self.assertEqual(pi.status_penetapan, 'USULAN')
        self.assertTrue(self.pesan(resp))

    def test_putus_tolak_dengan_catatan(self):
        pi = self.usulan(self.prog_a, self.ind(self.unit_a, 'T33-A1'))
        self.client.force_login(self.kepala_irin)
        self.client.post(self.url('proker_indikator_putus', self.prog_a, pi.pk),
                         {'keputusan': 'TOLAK', 'catatan': 'Tidak sesuai masalah unit'})
        pi.refresh_from_db()
        self.assertEqual(pi.status_penetapan, 'DITOLAK')

    def test_rute_tulis_hanya_post(self):
        ind = self.ind(self.unit_a, 'T33-A1')
        pi = self.usulan(self.prog_a, ind)
        self.client.force_login(self.kepala_a)
        self.assertEqual(self.client.get(self.url('proker_indikator_usul', self.prog_a)).status_code, 405)
        self.assertEqual(self.client.get(
            self.url('proker_indikator_target', self.prog_a, ind.pk)).status_code, 405)
        self.assertEqual(self.client.get(
            self.url('proker_indikator_putus', self.prog_a, pi.pk)).status_code, 405)

    def test_program_terkunci_menolak_tulis(self):
        ind = self.ind(self.unit_a, 'T33-A1')
        self.prog_a.status = 'DIAJUKAN'
        self.prog_a.save(update_fields=['status'])
        self.client.force_login(self.kepala_a)
        self.assertEqual(self.client.post(
            self.url('proker_indikator_usul', self.prog_a), {'indikator': ind.pk}).status_code, 403)
        self.assertEqual(self.client.post(
            self.url('proker_indikator_target', self.prog_a, ind.pk),
            {'tahunan': '90'}).status_code, 403)
        self.assertEqual(self.client.post(
            self.url('proker_indikator_profil', self.prog_a, ind.pk), PROFIL).status_code, 403)
        self.assertFalse(TargetIndikator.objects.exists())

    def test_tanpa_login_dialihkan(self):
        resp = self.client.get(self.url('proker_indikator_profil', self.prog_a, 1))
        self.assertEqual(resp.status_code, 302)


class ProfilDanTargetTests(IndikatorViewDasar):
    def test_profil_menyimpan_13_elemen_dan_label_imp_unit(self):
        ind = self.ind(self.unit_a, 'T33-A1')
        self.usulan(self.prog_a, ind)
        self.client.force_login(self.kepala_a)
        self.assertEqual(self.client.get(
            self.url('proker_indikator_profil', self.prog_a, ind.pk)).status_code, 200)
        resp = self.client.post(self.url('proker_indikator_profil', self.prog_a, ind.pk), PROFIL)
        self.assertEqual(resp.status_code, 302)
        self.assertTrue(resp['Location'].endswith('?tahap=6'))
        ind.refresh_from_db()
        for kolom, nilai in PROFIL.items():
            self.assertEqual(getattr(ind, kolom), nilai, kolom)
        elemen = dict(ind.profil_20_elemen())
        self.assertEqual(elemen['Jenis indikator'], 'IMP-Unit')
        self.assertEqual(elemen['Dasar pemikiran'], 'Dasar')
        self.assertEqual(ind.kelengkapan_profil()[1], 20)
        self.assertTrue(AuditLog.objects.filter(
            model_name='IndikatorMutu', object_repr__contains='T33-A1').exists())

    def test_profil_tidak_mengubah_kode_unit_dan_jenis(self):
        ind = self.ind(self.unit_a, 'T33-A1')
        self.usulan(self.prog_a, ind)
        self.client.force_login(self.kepala_a)
        self.client.post(self.url('proker_indikator_profil', self.prog_a, ind.pk),
                         {**PROFIL, 'kode_indikator': 'X', 'jenis': 'INM', 'unit': self.unit_b.pk})
        ind.refresh_from_db()
        self.assertEqual((ind.kode_indikator, ind.jenis, ind.unit_id), ('T33-A1', 'IMU', self.unit_a.pk))

    def test_target_tersimpan_5_baris(self):
        ind = self.ind(self.unit_a, 'T33-A1')
        self.usulan(self.prog_a, ind)
        self.client.force_login(self.kepala_a)
        resp = self.client.post(
            self.url('proker_indikator_target', self.prog_a, ind.pk),
            {'tahunan': '90', 'tw1': '80', 'tw2': '85', 'tw3': '88', 'tw4': '90'})
        self.assertEqual(resp.status_code, 302)
        self.assertTrue(resp['Location'].endswith('?tahap=6'))
        baris = TargetIndikator.objects.filter(indikator=ind, tahun=self.prog_a.tahun)
        self.assertEqual(baris.count(), 5)
        self.assertEqual(baris.get(triwulan=0).nilai, Decimal('90'))
        self.assertEqual(baris.get(triwulan=2).nilai, Decimal('85'))

    def test_target_kosong_menghapus_triwulan(self):
        ind = self.ind(self.unit_a, 'T33-A1')
        self.usulan(self.prog_a, ind)
        self.client.force_login(self.kepala_a)
        url = self.url('proker_indikator_target', self.prog_a, ind.pk)
        self.client.post(url, {'tahunan': '90', 'tw1': '80', 'tw2': '85'})
        self.client.post(url, {'tahunan': '90', 'tw1': '80', 'tw2': ''})
        self.assertEqual(TargetIndikator.objects.filter(indikator=ind).count(), 2)

    def test_tahunan_bukan_angka_tidak_500_dan_tidak_menyimpan(self):
        ind = self.ind(self.unit_a, 'T33-A1')
        self.usulan(self.prog_a, ind)
        self.client.force_login(self.kepala_a)
        resp = self.client.post(
            self.url('proker_indikator_target', self.prog_a, ind.pk), {'tahunan': 'abc', 'tw1': 'x'})
        self.assertEqual(resp.status_code, 302)
        self.assertTrue(self.pesan(resp))
        self.assertFalse(TargetIndikator.objects.exists())

    def test_target_tidak_valid_ditolak_dengan_pesan(self):
        ind = self.ind(self.unit_a, 'T33-A1')
        self.usulan(self.prog_a, ind)
        self.client.force_login(self.kepala_a)
        url = self.url('proker_indikator_target', self.prog_a, ind.pk)
        for isian in ({'tahunan': '150'}, {'tahunan': 'abc'}, {'tahunan': ''},
                      {'tahunan': '90', 'tw1': '-1'}):
            resp = self.client.post(url, isian)
            self.assertEqual(resp.status_code, 302, isian)
            self.assertTrue(self.pesan(resp), isian)
        self.assertFalse(TargetIndikator.objects.exists())


class UsulDanDariMasalahTests(IndikatorViewDasar):
    def test_usul_indikator_unit_sendiri(self):
        ind = self.ind(self.unit_a, 'T33-A1')
        self.client.force_login(self.kepala_a)
        resp = self.client.post(self.url('proker_indikator_usul', self.prog_a), {'indikator': ind.pk})
        self.assertEqual(resp.status_code, 302)
        pi = ProgramIndikator.objects.get(program=self.prog_a, indikator=ind)
        self.assertEqual(pi.status_penetapan, 'USULAN')

    def test_usul_ulang_yang_disetujui_memberi_info(self):
        ind = self.ind(self.unit_a, 'T33-A1')
        self.usulan(self.prog_a, ind, status_penetapan='DISETUJUI')
        self.client.force_login(self.kepala_a)
        resp = self.client.post(self.url('proker_indikator_usul', self.prog_a), {'indikator': ind.pk})
        self.assertEqual(resp.status_code, 302)
        self.assertIn('Indikator ini sudah disetujui.', self.pesan(resp))
        self.assertEqual(ProgramIndikator.objects.get(program=self.prog_a).status_penetapan, 'DISETUJUI')

    def test_usul_indikator_tidak_ada_404(self):
        self.client.force_login(self.kepala_a)
        self.assertEqual(self.client.post(
            self.url('proker_indikator_usul', self.prog_a), {'indikator': 99999}).status_code, 404)

    def test_dari_masalah_membuat_imu_dan_usulan(self):
        masalah = MasalahUnit.objects.create(program=self.prog_a, judul='Cuci tangan rendah')
        self.client.force_login(self.kepala_a)
        url = self.url('proker_indikator_dari_masalah', self.prog_a, masalah.pk)
        resp = self.client.post(url, {
            'nama_indikator': 'Kepatuhan cuci tangan', 'dimensi_mutu': 'AMAN',
            'numerator': 'Jumlah patuh', 'denominator': 'Jumlah peluang',
            'target_nilai': '85', 'satuan': '%', 'tipe_pengukuran': 'persen',
            'faktor_pengali': '100', 'arah_target': 'MIN',
            'kode_indikator': 'HARUS-DIABAIKAN', 'jenis': 'INM', 'unit': self.unit_b.pk})
        self.assertEqual(resp.status_code, 302)
        self.assertTrue(resp['Location'].endswith('?tahap=6'))
        ind = IndikatorMutu.objects.get(nama_indikator='Kepatuhan cuci tangan')
        self.assertEqual(ind.jenis, 'IMU')
        self.assertEqual(ind.unit_id, self.unit_a.pk)
        self.assertEqual(ind.kode_indikator, 'IMU-T33-A-001')
        pi = ProgramIndikator.objects.get(program=self.prog_a, indikator=ind)
        self.assertEqual(pi.status_penetapan, 'USULAN')
        self.assertEqual(pi.masalah_id, masalah.pk)

    def test_kode_berurutan_dan_lewati_yang_terpakai(self):
        self.ind(self.unit_a, 'IMU-T33-A-001')
        self.ind(self.unit_a, 'IMU-T33-A-003')
        masalah = MasalahUnit.objects.create(program=self.prog_a, judul='M')
        self.client.force_login(self.kepala_a)
        self.client.post(self.url('proker_indikator_dari_masalah', self.prog_a, masalah.pk), {
            'nama_indikator': 'Baru', 'dimensi_mutu': 'AMAN', 'numerator': 'N', 'denominator': 'D',
            'target_nilai': '85', 'satuan': '%', 'tipe_pengukuran': 'persen',
            'faktor_pengali': '100', 'arah_target': 'MIN'})
        self.assertTrue(IndikatorMutu.objects.filter(kode_indikator='IMU-T33-A-004').exists())

    def test_dari_masalah_tidak_valid_tidak_membuat_baris(self):
        masalah = MasalahUnit.objects.create(program=self.prog_a, judul='M')
        sebelum = IndikatorMutu.objects.count()
        self.client.force_login(self.kepala_a)
        resp = self.client.post(
            self.url('proker_indikator_dari_masalah', self.prog_a, masalah.pk), {'nama_indikator': ''})
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(IndikatorMutu.objects.count(), sebelum)
        self.assertFalse(ProgramIndikator.objects.exists())

    def test_get_form_dari_masalah_terisi_dan_tidak_membuat_baris(self):  # RF-5
        masalah = MasalahUnit.objects.create(program=self.prog_a, judul='Cuci tangan rendah')
        sebelum = IndikatorMutu.objects.count()
        self.client.force_login(self.kepala_a)
        resp = self.client.get(self.url('proker_indikator_dari_masalah', self.prog_a, masalah.pk))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'Cuci tangan rendah')
        self.assertEqual(IndikatorMutu.objects.count(), sebelum)
        self.assertFalse(ProgramIndikator.objects.exists())
        self.assertFalse(TargetIndikator.objects.exists())

    def test_dari_masalah_milik_program_lain_404(self):
        masalah_b = MasalahUnit.objects.create(program=self.prog_b, judul='M')
        self.client.force_login(self.kepala_a)
        self.assertEqual(self.client.get(
            self.url('proker_indikator_dari_masalah', self.prog_a, masalah_b.pk)).status_code, 404)

    def test_dari_masalah_unit_lain_403(self):
        masalah_b = MasalahUnit.objects.create(program=self.prog_b, judul='M')
        self.client.force_login(self.kepala_a)
        self.assertEqual(self.client.get(
            self.url('proker_indikator_dari_masalah', self.prog_b, masalah_b.pk)).status_code, 403)

    def test_tahap_5_memuat_tombol_buat_indikator(self):
        masalah = MasalahUnit.objects.create(program=self.prog_a, judul='M')
        self.client.force_login(self.kepala_a)
        html = self.layar(self.prog_a, 5).content.decode()
        self.assertIn(self.url('proker_indikator_dari_masalah', self.prog_a, masalah.pk), html)
        self.assertIn('Buat indikator', html)


class LayarTahap6Tests(IndikatorViewDasar):
    def test_tahap_6_terdaftar_dan_bukan_segera(self):
        self.assertIn(6, TAHAP_TEMPLATE)
        self.client.force_login(self.kepala_a)
        html = self.layar(self.prog_a).content.decode()
        self.assertIn('data-tahap-indikator', html)
        self.assertNotIn('Segera tersedia', html)
        self.assertNotIn('data-tahap-segera', html)

    def test_tahap_6_menampilkan_status_kelengkapan_target_dan_capaian(self):
        ind = self.ind(self.unit_a, 'T33-A1', dasar_pemikiran='Ada')
        self.usulan(self.prog_a, ind)
        tahun_data = self.prog_a.tahun - 1
        CatatanIndikator.objects.create(
            indikator=ind, bulan=1, tahun=tahun_data,
            nilai_numerator=Decimal('45'), nilai_denominator=Decimal('50'))
        TargetIndikator.objects.create(indikator=ind, tahun=self.prog_a.tahun, triwulan=0, nilai=Decimal('90'))
        TargetIndikator.objects.create(indikator=ind, tahun=self.prog_a.tahun, triwulan=2, nilai=Decimal('87'))
        self.client.force_login(self.kepala_a)
        html = self.layar(self.prog_a).content.decode()
        self.assertIn('Kepatuhan Cuci Tangan', html)
        self.assertIn('Usulan', html)
        self.assertIn('/20', html)
        self.assertIn(f'Capaian {tahun_data}', html)
        self.assertIn('90,00', html.replace('90.00', '90,00'))
        self.assertIn('data-capaian="DATA"', html)
        self.assertNotIn('manual', html.split('data-tahap-indikator', 1)[1].lower().split('capaian')[0])

    def test_tahap_6_capaian_manual_diberi_label(self):
        ind = self.ind(self.unit_a, 'T33-A1')
        self.usulan(self.prog_a, ind)
        CapaianTahunanManual.objects.create(
            indikator=ind, tahun=self.prog_a.tahun - 1, nilai=Decimal('70'))
        self.client.force_login(self.kepala_a)
        html = self.layar(self.prog_a).content.decode()
        self.assertIn('data-capaian="MANUAL"', html)
        self.assertIn('manual', html)

    def test_tombol_putus_hanya_untuk_atasan(self):
        self.usulan(self.prog_a, self.ind(self.unit_a, 'T33-A1'))
        self.client.force_login(self.kepala_a)
        self.assertNotIn('data-form-putus', self.layar(self.prog_a).content.decode())
        self.client.force_login(self.kepala_irin)
        self.assertIn('data-form-putus', self.layar(self.prog_a).content.decode())

    def test_get_tahap_6_tidak_membuat_baris(self):  # RF-5
        self.usulan(self.prog_a, self.ind(self.unit_a, 'T33-A1'))
        sebelum = (IndikatorMutu.objects.count(), ProgramIndikator.objects.count(),
                   TargetIndikator.objects.count())
        self.client.force_login(self.kepala_a)
        self.assertEqual(self.layar(self.prog_a).status_code, 200)
        self.assertEqual(sebelum, (IndikatorMutu.objects.count(), ProgramIndikator.objects.count(),
                                   TargetIndikator.objects.count()))

    def test_teks_pengguna_di_escape(self):
        self.usulan(self.prog_a, self.ind(self.unit_a, 'T33-A1', nama_indikator='<script>x</script>'))
        self.client.force_login(self.kepala_a)
        html = self.layar(self.prog_a).content.decode()
        self.assertNotIn('<script>x</script>', html)
        self.assertIn('&lt;script&gt;x&lt;/script&gt;', html)


class CalonIndikatorTests(IndikatorViewDasar):
    """Himpunan pilihan Tahap 6: INM, IMP-RS, dan IMP-Unit yang aktif dan dalam lingkup."""

    def opsi(self, resp):
        html = resp.content.decode()
        bagian = html.split('id="usul_indikator"', 1)[1].split('</select>', 1)[0]
        return bagian

    def test_dropdown_memuat_inm_nasional_imrs_imu_dengan_label(self):
        self.ind(self.unit_a, 'T33-INM', jenis='INM')
        self.ind(self.unit_a, 'T33-NAS', jenis='NASIONAL')
        self.ind(self.unit_a, 'T33-IMRS', jenis='IMRS')
        self.ind(self.unit_a, 'T33-IMU', jenis='IMU')
        self.client.force_login(self.kepala_a)
        opsi = self.opsi(self.layar(self.prog_a))
        self.assertIn('T33-INM - Kepatuhan Cuci Tangan (INM)', opsi)
        self.assertIn('T33-NAS - Kepatuhan Cuci Tangan (INM)', opsi)
        self.assertIn('T33-IMRS - Kepatuhan Cuci Tangan (IMP-RS)', opsi)
        self.assertIn('T33-IMU - Kepatuhan Cuci Tangan (IMP-Unit)', opsi)

    def test_dropdown_memuat_imp_legacy_dan_mengecualikan_sni(self):
        self.ind(self.unit_a, 'T33-IMPRS', jenis='IMP_RS')
        self.ind(self.unit_a, 'T33-IMPU', jenis='IMP_UNIT')
        self.ind(self.unit_a, 'T33-SNI', jenis='SNI')
        self.client.force_login(self.kepala_a)
        opsi = self.opsi(self.layar(self.prog_a))
        self.assertIn('T33-IMPRS - Kepatuhan Cuci Tangan (IMP-RS)', opsi)
        self.assertIn('T33-IMPU - Kepatuhan Cuci Tangan (IMP-Unit)', opsi)
        self.assertNotIn('T33-SNI', opsi)

    def test_dropdown_mengecualikan_nonaktif_dan_luar_lingkup(self):
        self.ind(self.unit_a, 'T33-ADA', jenis='INM')
        self.ind(self.unit_a, 'T33-MATI', jenis='INM', aktif=False)
        self.ind(self.unit_b, 'T33-LUAR', jenis='INM')
        self.client.force_login(self.kepala_a)
        opsi = self.opsi(self.layar(self.prog_a))
        self.assertIn('T33-ADA', opsi)
        self.assertNotIn('T33-MATI', opsi)
        self.assertNotIn('T33-LUAR', opsi)

    def test_dropdown_mengecualikan_yang_sudah_diusulkan_bukan_ditolak(self):
        ind = self.ind(self.unit_a, 'T33-PAKAI', jenis='INM')
        ditolak = self.ind(self.unit_a, 'T33-TOLAK', jenis='INM')
        self.ind(self.unit_a, 'T33-LAIN', jenis='INM')
        self.usulan(self.prog_a, ind)
        self.usulan(self.prog_a, ditolak, status_penetapan='DITOLAK')
        self.client.force_login(self.kepala_a)
        opsi = self.opsi(self.layar(self.prog_a))
        self.assertNotIn('T33-PAKAI', opsi)
        self.assertIn('T33-TOLAK', opsi)
        self.assertIn('T33-LAIN', opsi)

    def test_teks_kosong_baru(self):
        self.client.force_login(self.kepala_a)
        html = self.layar(self.prog_a).content.decode()
        self.assertIn('Tidak ada indikator aktif unit ini atau subunitnya yang dapat diusulkan.', html)

    def test_usul_inm_dalam_lingkup_membuat_baris(self):
        ind = self.ind(self.unit_a, 'T33-INM', jenis='INM')
        self.client.force_login(self.kepala_a)
        resp = self.client.post(self.url('proker_indikator_usul', self.prog_a), {'indikator': ind.pk})
        self.assertEqual(resp.status_code, 302)
        self.assertTrue(ProgramIndikator.objects.filter(program=self.prog_a, indikator=ind).exists())

    def test_usul_nonaktif_tidak_membuat_baris_dan_menampilkan_galat(self):
        ind = self.ind(self.unit_a, 'T33-MATI', jenis='INM', aktif=False)
        self.client.force_login(self.kepala_a)
        resp = self.client.post(self.url('proker_indikator_usul', self.prog_a), {'indikator': ind.pk})
        self.assertEqual(resp.status_code, 302)
        self.assertTrue(resp['Location'].endswith('?tahap=6'))
        self.assertIn('Indikator ini tidak dapat diusulkan untuk program ini.', self.pesan(resp))
        self.assertFalse(ProgramIndikator.objects.exists())

    def test_usul_jenis_sni_ditolak(self):
        ind = self.ind(self.unit_a, 'T33-SNI', jenis='SNI')
        self.client.force_login(self.kepala_a)
        resp = self.client.post(self.url('proker_indikator_usul', self.prog_a), {'indikator': ind.pk})
        self.assertIn('Indikator ini tidak dapat diusulkan untuk program ini.', self.pesan(resp))
        self.assertFalse(ProgramIndikator.objects.exists())


class PerubahanIndikatorDisetujuiTests(IndikatorViewDasar):
    """I2: baris usulan wajib ada; perubahan nyata mengembalikan indikator disetujui ke usulan."""

    INFO_KEMBALI = 'Perubahan disimpan. Indikator kembali menjadi usulan dan perlu disetujui ulang oleh atasan.'
    INFO_SAMA = 'Tidak ada perubahan yang disimpan.'

    def setUp(self):
        self.ind_a = self.ind(self.unit_a, 'T33-A1', **{k: v for k, v in PROFIL.items()})
        self.client.force_login(self.kepala_a)

    def setujui(self, status='DISETUJUI'):
        return self.usulan(
            self.prog_a, self.ind_a, status_penetapan=status, disetujui_oleh=self.kepala_irin,
            disetujui_at=timezone.now() if status == 'DISETUJUI' else None)

    def url_profil(self):
        return self.url('proker_indikator_profil', self.prog_a, self.ind_a.pk)

    def url_target(self):
        return self.url('proker_indikator_target', self.prog_a, self.ind_a.pk)

    def test_tanpa_baris_di_program_ini_404_foreign_tetap_403(self):
        self.assertEqual(self.client.get(self.url_profil()).status_code, 404)
        self.assertEqual(self.client.post(self.url_profil(), PROFIL).status_code, 404)
        self.assertEqual(self.client.post(self.url_target(), {'tahunan': '90'}).status_code, 404)
        self.assertFalse(TargetIndikator.objects.exists())
        foreign = self.ind(self.unit_b, 'T33-B1')
        self.assertEqual(self.client.get(
            self.url('proker_indikator_profil', self.prog_a, foreign.pk)).status_code, 403)
        self.assertEqual(self.client.post(
            self.url('proker_indikator_target', self.prog_a, foreign.pk), {'tahunan': '90'}).status_code, 403)

    def test_baris_di_program_lain_tidak_cukup(self):
        self.usulan(self.prog_b, self.ind_a)
        self.assertEqual(self.client.get(self.url_profil()).status_code, 404)

    def test_ubah_profil_disetujui_kembali_ke_usulan(self):
        pi = self.setujui()
        resp = self.client.post(self.url_profil(), {**PROFIL, 'tujuan': 'Tujuan baru'})
        self.assertEqual(resp.status_code, 302)
        self.assertTrue(resp['Location'].endswith('?tahap=6'))
        pi.refresh_from_db()
        self.assertEqual(pi.status_penetapan, 'USULAN')
        self.assertIsNone(pi.disetujui_oleh)
        self.assertIsNone(pi.disetujui_at)
        self.ind_a.refresh_from_db()
        self.assertEqual(self.ind_a.tujuan, 'Tujuan baru')
        self.assertTrue(AuditLog.objects.filter(
            model_name='ProgramIndikator', object_repr__contains='T33-A1',
            detail__contains='USULAN').exists())
        self.assertIn(self.INFO_KEMBALI, self.pesan(resp))

    def test_ubah_target_disetujui_kembali_ke_usulan(self):
        pi = self.setujui()
        resp = self.client.post(self.url_target(), {'tahunan': '90', 'tw1': '80'})
        self.assertEqual(resp.status_code, 302)
        pi.refresh_from_db()
        self.assertEqual(pi.status_penetapan, 'USULAN')
        self.assertIsNone(pi.disetujui_oleh)
        self.assertIsNone(pi.disetujui_at)
        self.assertEqual(TargetIndikator.objects.filter(indikator=self.ind_a).count(), 2)
        self.assertTrue(AuditLog.objects.filter(
            model_name='ProgramIndikator', object_repr__contains='T33-A1',
            detail__contains='USULAN').exists())
        self.assertIn(self.INFO_KEMBALI, self.pesan(resp))

    def test_ubah_profil_usulan_tetap_usulan_dan_pesan_biasa(self):
        pi = self.setujui('USULAN')
        resp = self.client.post(self.url_profil(), {**PROFIL, 'tujuan': 'Lain'})
        pi.refresh_from_db()
        self.assertEqual(pi.status_penetapan, 'USULAN')
        self.assertIn('Profil indikator berhasil disimpan.', self.pesan(resp))
        self.assertFalse(AuditLog.objects.filter(model_name='ProgramIndikator').exclude(
            detail__contains='diusulkan').exists())

    def test_ubah_ditolak_tetap_ditolak(self):
        pi = self.setujui('DITOLAK')
        self.client.post(self.url_profil(), {**PROFIL, 'tujuan': 'Lain'})
        self.client.post(self.url_target(), {'tahunan': '70'})
        pi.refresh_from_db()
        self.assertEqual(pi.status_penetapan, 'DITOLAK')
        self.assertEqual(TargetIndikator.objects.filter(indikator=self.ind_a).count(), 1)

    def test_profil_sama_tidak_mengubah_apa_pun(self):
        # nilai tersimpan memakai \n, peramban mengirim ulang dengan \r\n
        IndikatorMutu.objects.filter(pk=self.ind_a.pk).update(tujuan='Baris satu\nBaris dua')
        pi = self.setujui()
        awal = IndikatorMutu.objects.get(pk=self.ind_a.pk)
        log_awal = AuditLog.objects.count()
        resp = self.client.post(self.url_profil(), {**PROFIL, 'tujuan': 'Baris satu\r\nBaris dua'})
        self.assertEqual(resp.status_code, 302)
        pi.refresh_from_db()
        self.assertEqual(pi.status_penetapan, 'DISETUJUI')
        self.assertIsNotNone(pi.disetujui_at)
        self.assertEqual(AuditLog.objects.count(), log_awal)
        akhir = IndikatorMutu.objects.get(pk=self.ind_a.pk)
        self.assertEqual(akhir.tujuan, 'Baris satu\nBaris dua')
        self.assertEqual(akhir.definisi_diubah_at, awal.definisi_diubah_at)
        self.assertIn(self.INFO_SAMA, self.pesan(resp))

    def test_crlf_di_definisi_tidak_menandai_definisi_diubah(self):
        IndikatorMutu.objects.filter(pk=self.ind_a.pk).update(definisi_operasional='A\nB')
        self.setujui()
        self.client.post(self.url_profil(), {**PROFIL, 'definisi_operasional': 'A\r\nB'})
        self.assertIsNone(IndikatorMutu.objects.get(pk=self.ind_a.pk).definisi_diubah_at)

    def test_profil_disimpan_dinormalkan_ke_lf(self):
        self.setujui('USULAN')
        self.client.post(self.url_profil(), {**PROFIL, 'tujuan': 'A\r\nB\rC'})
        self.assertEqual(IndikatorMutu.objects.get(pk=self.ind_a.pk).tujuan, 'A\nB\nC')

    def test_target_sama_tidak_mengubah_apa_pun(self):
        TargetIndikator.objects.create(
            indikator=self.ind_a, tahun=self.prog_a.tahun, triwulan=0, nilai=Decimal('90.00'))
        TargetIndikator.objects.create(
            indikator=self.ind_a, tahun=self.prog_a.tahun, triwulan=2, nilai=Decimal('85'))
        pi = self.setujui()
        log_awal = AuditLog.objects.count()
        resp = self.client.post(self.url_target(), {'tahunan': '90', 'tw2': '85.00'})
        self.assertEqual(resp.status_code, 302)
        pi.refresh_from_db()
        self.assertEqual(pi.status_penetapan, 'DISETUJUI')
        self.assertEqual(AuditLog.objects.count(), log_awal)
        self.assertEqual(TargetIndikator.objects.filter(indikator=self.ind_a).count(), 2)
        self.assertIn(self.INFO_SAMA, self.pesan(resp))

    def test_target_hapus_triwulan_dihitung_berubah(self):
        TargetIndikator.objects.create(
            indikator=self.ind_a, tahun=self.prog_a.tahun, triwulan=0, nilai=Decimal('90'))
        TargetIndikator.objects.create(
            indikator=self.ind_a, tahun=self.prog_a.tahun, triwulan=2, nilai=Decimal('85'))
        pi = self.setujui()
        resp = self.client.post(self.url_target(), {'tahunan': '90'})
        pi.refresh_from_db()
        self.assertEqual(pi.status_penetapan, 'USULAN')
        self.assertIn(self.INFO_KEMBALI, self.pesan(resp))


class IndikatorTertautTests(IndikatorViewDasar):  # 7.F E1
    """Indikator yang sudah tertaut tetap dapat diurus walau unitnya keluar dari cakupan."""

    def setUp(self):
        poli = make_unit('T33-POLI', 'Poli Y', level=5, parent=self.unit_a, jenjang_proker=4)
        self.tertaut = self.ind(poli, 'T33-Y1')
        self.belum = self.ind(poli, 'T33-Y2')
        self.pi = self.usulan(self.prog_a, self.tertaut)
        UnitKerja.objects.filter(pk=poli.pk).update(induk_proker=self.irin)

    def profil(self, program, indikator):
        return self.client.get(
            self.url('proker_indikator_profil', program, indikator.pk)).status_code

    def test_atasan_membuka_dan_menolak(self):
        self.client.force_login(self.kepala_irin)
        self.assertEqual(self.profil(self.prog_a, self.tertaut), 200)
        resp = self.client.post(
            self.url('proker_indikator_putus', self.prog_a, self.pi.pk),
            {'keputusan': 'TOLAK', 'catatan': 'Indikator ini kini milik instalasi.'})
        self.assertEqual(resp.status_code, 302)
        self.pi.refresh_from_db()
        self.assertEqual(self.pi.status_penetapan, 'DITOLAK')

    def test_penyusun_tetap_dapat_mengubah(self):
        self.client.force_login(self.kepala_a)
        resp = self.client.post(
            self.url('proker_indikator_target', self.prog_a, self.tertaut.pk), {'tahunan': '90'})
        self.assertEqual(resp.status_code, 302)
        self.assertEqual(TargetIndikator.objects.get().nilai, 90)

    def test_usulan_baru_dan_unit_lain_tetap_ditolak(self):
        self.client.force_login(self.kepala_a)
        self.assertEqual(self.profil(self.prog_a, self.belum), 403)
        self.assertEqual(self.client.post(
            self.url('proker_indikator_usul', self.prog_a),
            {'indikator': self.belum.pk}).status_code, 403)
        self.client.force_login(self.kepala_b)
        self.assertEqual(self.profil(self.prog_a, self.tertaut), 403)
        self.assertEqual(self.profil(self.prog_b, self.tertaut), 403)
        self.assertFalse(ProgramIndikator.objects.filter(indikator=self.belum).exists())
