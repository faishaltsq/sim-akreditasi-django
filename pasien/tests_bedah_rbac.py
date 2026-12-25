"""Task 8.2: matriks peran Poli Bedah di tingkat HTTP dan layanan, satu kunjungan per skenario."""
import json
import re
import uuid

from django.contrib.auth.models import User
from django.core.exceptions import PermissionDenied
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone

from accounts.models import UserProfile
from akreditasi.models import UnitKerja
from pasien.models import CPPT, IgdAssessmentWorkflow, KunjunganPasien
from pasien.services.igd_actions import perform_action
from pasien.services.poli_rbac import (
    DPJP, FARMASI, FISIOTERAPI, GIZI, KASIR, PERAWAT, PSIKOLOG, ROHANIAWAN, fill_roles, resolve_role,
)
from pasien.services.bedah_dokumen import DOKUMEN_BARU
from pasien.tests_bedah_step10 import Langkah10Bedah
from pasien.tests_ibs_form import POST_JADWAL
from pasien.ibs_models import JadwalOperasi
from pasien.services.ibs import buat_jadwal
from pasien.services.igd_assessment_workflow import save_step
from pasien.tests_ibs_models import data_jadwal
from pasien.tests_poli_workflow import TEST_STORAGES

BEDAH = 'RAJAL_BEDAH'
SEMUA = range(1, 11)
#: Ditulis ulang dari ADR-11 + dokumen v2.3 (bukan dibaca dari kode). Perawat juga mengisi Langkah 7
#: (order penunjang) dan Langkah 9 (CPPT dan edukasi); keduanya sudah menjadi keputusan ADR-11.
#: Langkah 8 dan 10: isian non-medis oleh perawat dan PPA lain; isian medis dijaga per field.
HARAPAN_ISI = {
    PERAWAT: set(SEMUA),
    DPJP: set(SEMUA),
    FARMASI: {8, 9},
    GIZI: {5, 8, 9},
    FISIOTERAPI: {8, 9},
    PSIKOLOG: {8, 9},
    ROHANIAWAN: {8, 9},
    KASIR: set(),
}


class BedahRbacBase(Langkah10Bedah):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.farmasi_b = cls._account('apoteker_bedah', 'APOTEKER', cls.unit_b)
        cls.gizi_b = cls._account('gizi_bedah', 'NUTRISIONIS', cls.unit_b)
        cls.fisio_b = cls._account('fisio_bedah', 'FISIOTERAPIS', cls.unit_b)
        cls.kasir_b = cls._account('rekam_medis_bedah', 'PEREKAM_MEDIS', cls.unit_b)
        cls.psikolog_b = cls._account('psikolog_rbac', 'PSIKOLOG', cls.unit_b)
        cls.rohaniawan_b = cls._account('rohaniawan_rbac', 'ROHANIAWAN', cls.unit_b)
        cls.dokter_lain_b = cls._account('dokter_lain_bedah', 'DOKTER_SPESIALIS', cls.unit_b)
        cls.nurse_pd = cls._account('perawat_pd_uji', 'PERAWAT', cls.other_unit)
        cls.admin_rs = User.objects.create_user('admin_rs_bedah', password='fixture-only')
        UserProfile.objects.update_or_create(
            user=cls.admin_rs, defaults={'role': 'ADMIN_RS', 'unit_kerja': cls.unit_b})

    def klasifikasi(self, kode):
        wf = IgdAssessmentWorkflow.objects.filter(kunjungan=self.visit_b).first()
        save_step(self.visit_b.pk, self.dpjp_b, 8,
                  {'klasifikasi_urgensi_bedah': kode, 'indikasi_klasifikasi': 'Indikasi uji.'},
                  wf.version if wf else 0, service_line=BEDAH)

    def jadwalkan(self):
        return buat_jadwal(self.visit_b, self.dpjp_b, data_jadwal())

    def akun(self, peran):
        return {
            PERAWAT: self.nurse_b, DPJP: self.dpjp_b, FARMASI: self.farmasi_b, GIZI: self.gizi_b,
            FISIOTERAPI: self.fisio_b, KASIR: self.kasir_b,
            PSIKOLOG: self.psikolog_b, ROHANIAWAN: self.rohaniawan_b,
        }[peran]

    def masuk(self, user):
        self.client.force_login(user)
        return self.client

    def post_langkah(self, user, langkah, visit=None):
        visit = visit or self.visit_b
        wf = IgdAssessmentWorkflow.objects.filter(kunjungan=visit).first()
        return self.masuk(user).post(
            reverse('pasien:poli_workflow_draft', args=[visit.pk, langkah]),
            data=json.dumps({'fields': {}, 'version': wf.version if wf else 0}),
            content_type='application/json')


@override_settings(POLI_BEDAH_WORKFLOW_ENABLED=True, STORAGES=TEST_STORAGES)
class MatriksIsiBedahTest(BedahRbacBase):
    def test_matriks_fill_bedah_sama_dengan_keputusan(self):
        nyata = {p: {s for s in SEMUA if p in fill_roles(s, self.visit_b)} for p in HARAPAN_ISI}
        self.assertEqual(nyata, HARAPAN_ISI)

    def test_peran_diurai_per_kunjungan_bedah(self):
        for peran in HARAPAN_ISI:
            self.assertEqual(resolve_role(self.akun(peran), self.visit_b), peran)

    def cek(self, peran):
        for langkah in SEMUA:
            status = self.post_langkah(self.akun(peran), langkah).status_code
            if langkah in HARAPAN_ISI[peran]:
                self.assertNotEqual(status, 403, f'{peran} langkah {langkah}')
            else:
                self.assertEqual(status, 403, f'{peran} langkah {langkah}')

    def test_perawat_bedah_langkah_1_sampai_10(self):
        self.cek(PERAWAT)

    def test_dpjp_sp_b_langkah_1_sampai_10(self):
        self.cek(DPJP)

    def test_farmasi_gizi_fisioterapi_hanya_langkah_sesuai_profesi(self):
        for peran in (FARMASI, GIZI, FISIOTERAPI, PSIKOLOG, ROHANIAWAN):
            with self.subTest(peran):
                self.cek(peran)

    def test_kasir_rekam_medis_tidak_menulis_langkah_apa_pun(self):
        self.cek(KASIR)

    def test_dokter_non_dpjp_dan_admin_tidak_menulis(self):
        for user in (self.dokter_lain_b, self.admin_rs):
            for langkah in SEMUA:
                self.assertEqual(self.post_langkah(user, langkah).status_code, 403,
                                 f'{user.username} langkah {langkah}')

    def test_semua_peran_unit_ini_dan_admin_membaca_semua_langkah(self):
        for user in (self.nurse_b, self.dpjp_b, self.farmasi_b, self.gizi_b, self.fisio_b,
                     self.kasir_b, self.admin_rs):
            self.masuk(user)
            for langkah in SEMUA:
                res = self.client.get(
                    reverse('pasien:poli_workflow', args=[self.visit_b.pk]), {'step': langkah})
                self.assertEqual(res.status_code, 200, f'{user.username} baca langkah {langkah}')


@override_settings(POLI_BEDAH_WORKFLOW_ENABLED=True, STORAGES=TEST_STORAGES)
class CpptPerProfesiBedahTest(BedahRbacBase):
    def cppt(self, user):
        return perform_action(
            self.visit_b.pk, user, 'cppt', {'subjektif': 'Catatan uji profesi.'}, self.versi(),
            str(uuid.uuid4()), service_line=BEDAH)

    def test_profesi_catatan_mengikuti_profesi_penulis(self):
        harapan = {
            self.dpjp_b: 'DOKTER', self.nurse_b: 'PERAWAT', self.farmasi_b: 'FARMASI',
            self.gizi_b: 'GIZI', self.fisio_b: 'REHAB',
        }
        for user, profesi in harapan.items():
            with self.subTest(user.username):
                hasil = self.cppt(user)
                self.assertEqual(CPPT.objects.get(pk=hasil['cppt_id']).profesi, profesi)

    def test_kasir_dan_admin_tidak_menulis_cppt(self):
        for user in (self.kasir_b, self.admin_rs, self.nurse_pd, self.nurse):
            with self.subTest(user.username), self.assertRaises(PermissionDenied):
                self.cppt(user)
        self.assertEqual(CPPT.objects.filter(kunjungan=self.visit_b).count(), 0)

    def test_cppt_jantung_tetap_memakai_pemetaan_lama(self):
        hasil = perform_action(
            self.visit.pk, self.pharmacist, 'cppt', {'subjektif': 'Uji Jantung.'}, 0,
            str(uuid.uuid4()), service_line='RAJAL_JANTUNG')
        self.assertEqual(CPPT.objects.get(pk=hasil['cppt_id']).profesi, 'BIDAN')


@override_settings(POLI_BEDAH_WORKFLOW_ENABLED=True, STORAGES=TEST_STORAGES)
class TulisIbsDanTindakanBedahTest(BedahRbacBase):
    def setUp(self):
        self.klasifikasi('OPERASI_ELEKTIF')

    def tulis(self, user):
        """Status HTTP untuk setiap penulisan IBS dan tindakan oleh satu akun."""
        c = self.masuk(user)
        v = self.visit_b.pk
        hasil = {}
        for nama, data in (
            ('ibs_simpan', POST_JADWAL), ('ibs_consent', {}), ('ibs_site_marking', {}),
            ('ibs_daftar_periksa', {}), ('tindakan_bedah_simpan', {'permintaan_id': str(uuid.uuid4())}),
            ('ibs_batal', {'alasan': 'Uji'}),
        ):
            args = [v, 'BEDAH'] if nama == 'ibs_consent' else [v]
            hasil[nama] = c.post(reverse(f'pasien:{nama}', args=args), data).status_code
        return hasil

    def test_dpjp_menjadwalkan_dan_tidak_ditolak_di_mana_pun(self):
        hasil = self.tulis(self.dpjp_b)
        self.assertNotIn(403, hasil.values(), hasil)
        self.assertTrue(JadwalOperasi.objects.filter(kunjungan=self.visit_b).exists())

    def test_peran_bukan_dpjp_tidak_menjadwalkan_atau_membatalkan(self):
        self.jadwalkan()
        for user in (self.nurse_b, self.farmasi_b, self.gizi_b, self.fisio_b, self.kasir_b,
                     self.psikolog_b, self.rohaniawan_b, self.admin_rs, self.dokter_lain_b):
            with self.subTest(user.username):
                hasil = self.tulis(user)
                self.assertEqual(hasil['ibs_simpan'], 403, hasil)
                self.assertEqual(hasil['ibs_batal'], 403, hasil)
                self.assertEqual(hasil['ibs_consent'], 403, hasil)
        self.assertEqual(JadwalOperasi.objects.get(kunjungan=self.visit_b).status, 'TERJADWAL')

    def test_kasir_admin_dan_profesi_penunjang_tidak_menulis_tindakan_dan_persiapan_ibs(self):
        self.jadwalkan()
        for user in (self.farmasi_b, self.gizi_b, self.fisio_b, self.kasir_b, self.psikolog_b,
                     self.rohaniawan_b, self.admin_rs, self.dokter_lain_b):
            with self.subTest(user.username):
                hasil = self.tulis(user)
                for nama in ('tindakan_bedah_simpan', 'ibs_site_marking', 'ibs_daftar_periksa'):
                    self.assertEqual(hasil[nama], 403, f'{nama}: {hasil}')

    def test_perawat_boleh_persiapan_tetapi_tidak_jadwal(self):
        self.jadwalkan()
        hasil = self.tulis(self.nurse_b)
        for nama in ('ibs_site_marking', 'ibs_daftar_periksa', 'tindakan_bedah_simpan'):
            self.assertNotEqual(hasil[nama], 403, f'{nama}: {hasil}')

    def test_kasir_rekam_medis_dan_admin_mengekspor_surat_dan_dokumen(self):
        self.jadwalkan()
        self.isi_langkah_1_sampai_9(klasifikasi='OPERASI_ELEKTIF', rencana='ELEKTIF_BOOKING_IBS')
        for user in (self.kasir_b, self.admin_rs):
            with self.subTest(user.username):
                c = self.masuk(user)
                self.assertEqual(c.get(reverse('pasien:ibs_surat_pengantar', args=[self.visit_b.pk])).status_code, 200)
                self.assertEqual(c.get(reverse('pasien:bedah_rm_lengkap_pdf', args=[self.visit_b.pk])).status_code, 200)


@override_settings(POLI_BEDAH_WORKFLOW_ENABLED=True, STORAGES=TEST_STORAGES)
class UnitLainBedahTest(BedahRbacBase):
    """Pengguna unit lain (Jantung, Penyakit Dalam) ditolak di seluruh jalur Bedah."""

    def setUp(self):
        self.isi_langkah_1_sampai_9(klasifikasi='OPERASI_ELEKTIF', rencana='ELEKTIF_BOOKING_IBS')
        self.jadwalkan()

    def semua_jalur(self, pk):
        a = [pk]
        return [
            ('get', reverse('pasien:poli_workflow', args=a), None),
            ('json', reverse('pasien:poli_workflow_draft', args=[pk, 3]), {'fields': {}, 'version': 0}),
            ('get', reverse('pasien:ibs_surat_pengantar', args=a), None),
            ('get', reverse('pasien:ibs_consent_cetak', args=[pk, 'BEDAH']), None),
            ('get', reverse('pasien:bedah_rm_lengkap_pdf', args=a), None),
            ('get', reverse('pasien:bedah_dokumen_pdf', args=[pk, DOKUMEN_BARU[0]]), None),
            ('post', reverse('pasien:ibs_simpan', args=a), POST_JADWAL),
            ('post', reverse('pasien:ibs_batal', args=a), {'alasan': 'x'}),
            ('post', reverse('pasien:ibs_consent', args=[pk, 'BEDAH']), {}),
            ('post', reverse('pasien:ibs_site_marking', args=a), {}),
            ('post', reverse('pasien:ibs_daftar_periksa', args=a), {}),
            ('post', reverse('pasien:tindakan_bedah_simpan', args=a), {}),
            ('post', reverse('pasien:tindakan_bedah_batal', args=[pk, 1]), {}),
            ('post', reverse('pasien:poli_tindakan_tambah', args=a), {}),
        ]

    def test_perawat_jantung_dan_penyakit_dalam_ditolak_di_semua_jalur(self):
        self.assertTrue(DOKUMEN_BARU)
        for user in (self.nurse, self.dpjp_user, self.nurse_pd, self.records):
            c = self.masuk(user)
            for metode, url, data in self.semua_jalur(self.visit_b.pk):
                if metode == 'json':
                    res = c.post(url, json.dumps(data), content_type='application/json')
                else:
                    res = getattr(c, metode)(url, data) if data is not None else getattr(c, metode)(url)
                self.assertEqual(res.status_code, 403, f'{user.username} {metode} {url}: {res.status_code}')

    def test_aksi_asesmen_unit_lain_ditolak(self):
        for user in (self.nurse, self.nurse_pd):
            with self.assertRaises(PermissionDenied):
                perform_action(self.visit_b.pk, user, 'cppt', {'subjektif': 'x'}, self.versi(),
                               str(uuid.uuid4()), service_line=BEDAH)

    def test_perawat_bedah_ditolak_di_jalur_jantung(self):
        for nama in ('poli_workflow', 'poli_edukasi_pdf', 'poli_bukti_ep_pdf', 'poli_consent_cetak'):
            res = self.masuk(self.nurse_b).get(reverse(f'pasien:{nama}', args=[self.visit.pk]))
            self.assertEqual(res.status_code, 403, nama)


@override_settings(POLI_BEDAH_WORKFLOW_ENABLED=True, STORAGES=TEST_STORAGES)
class PemisahanAntreanDokumenTest(BedahRbacBase):
    def baris(self, user, poli):
        self.masuk(user)
        res = self.client.get(reverse('pasien:rajal_dashboard'), {'poli': poli})
        self.assertEqual(res.status_code, 200)
        return set(int(x) for x in re.findall(r'<tr data-visit="(\d+)">', res.content.decode()))

    def test_antrean_bedah_dan_jantung_tidak_saling_memuat(self):
        for user in (self.admin_rs, self.admin):
            self.assertEqual(self.baris(user, 'POLI_BEDAH') & {self.visit.pk}, set(), user.username)
            self.assertEqual(self.baris(user, 'POLI_JANTUNG') & {self.visit_b.pk}, set(), user.username)
        self.assertIn(self.visit_b.pk, self.baris(self.admin_rs, 'POLI_BEDAH'))
        self.assertIn(self.visit.pk, self.baris(self.admin, 'POLI_JANTUNG'))

    def test_dokumen_cetak_bedah_tidak_terbaca_perawat_jantung_dan_sebaliknya(self):
        self.isi_langkah_1_sampai_9()
        res = self.masuk(self.nurse).get(reverse('pasien:bedah_rm_lengkap_pdf', args=[self.visit_b.pk]))
        self.assertEqual(res.status_code, 403)
        res = self.masuk(self.nurse_b).get(reverse('pasien:bedah_rm_lengkap_pdf', args=[self.visit.pk]))
        self.assertIn(res.status_code, (403, 404))

    def test_unit_bedah_saraf_dan_ortho_tidak_ikut_terseret(self):
        from pasien.services.igd_assessment_workflow import poli_for_pk
        for kode, nama, poli in (('POLI-BSARAF', 'Poliklinik Bedah Saraf', 'POLI_BSARAF'),
                                 ('POLI-ORTHO', 'Poliklinik Ortopedi', 'POLI_ORTHO')):
            with self.subTest(kode):
                unit = UnitKerja.objects.get_or_create(code=kode, defaults={'name': nama, 'level': 3})[0]
                visit = KunjunganPasien.objects.create(
                    pasien=self.patient_b, no_kunjungan=f'QA-{kode}', jenis_kunjungan='RAJAL',
                    tanggal_masuk=timezone.now(), unit_kerja=unit, poliklinik=poli)
                with self.assertRaises(PermissionDenied):
                    poli_for_pk(visit.pk)
                self.assertNotIn(visit.pk, self.baris(self.admin_rs, 'POLI_BEDAH'))
                self.assertEqual(self.masuk(self.dpjp_b).get(
                    reverse('pasien:poli_workflow', args=[visit.pk])).status_code, 403)
                self.assertEqual(self.masuk(self.dpjp_b).get(
                    reverse('pasien:bedah_rm_lengkap_pdf', args=[visit.pk])).status_code, 403)
