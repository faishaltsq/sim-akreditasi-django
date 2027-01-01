"""Asuhan PPA terstruktur Poli Bedah (Langkah 8): tabel dan layanan per profesi."""

from unittest import mock

from django.contrib.auth.models import User
from django.core.exceptions import PermissionDenied
from django.db import connection
from django.test.utils import CaptureQueriesContext

from accounts.models import UserProfile
from akreditasi.models import AuditLog
from akreditasi.system_models import SystemConfig
from klinis.models import MasterDrp
from pasien.models import AsuhanPpa, IgdAssessmentRevision, IgdAssessmentWorkflow, KunjunganPasien
from pasien.services import asuhan_ppa
from pasien.services.igd_assessment_workflow import (
    WorkflowConflict, WorkflowValidation, save_step,
)
from pasien.services.igd_diagnoses import set_diagnoses
from pasien.services.igd_finalization import clinical_snapshot
from pasien.services.poli_rbac import ranah_diagnosis_boleh
from pasien.tests_bedah_asuhan import Master3S, tulis_asuhan_lama
from pasien.tests_bedah_step10 import LANGKAH10, Langkah10Bedah

BEDAH = 'RAJAL_BEDAH'
SEMUA = ['PERAWAT', 'GIZI', 'FARMASI', 'FISIOTERAPI', 'PSIKOLOGI', 'ROHANI']


def data_perawat(**isi):
    return {
        'kode': 'D.0077', 'sumber': 'MASTER',
        'isi': {
            'data_mayor': 'Mengeluh nyeri', 'slki_kode': 'L.08066', 'ekspektasi': 'MENURUN',
            'target_waktu': '24 jam',
            'siki': [{'kode': 'I.08238', 'jenis': 'OBSERVASI'}],
            **isi,
        },
    }


def data_gizi(**isi):
    return {'kode': 'NI-1.2', 'nama': 'Asupan oral tidak adekuat',
            'isi': {'etiologi': 'nyeri', 'tanda_gejala': 'asupan 40 persen', **isi}}


def data_farmasi(**lain):
    return {'isi': {'masalah': 'Interaksi obat', 'rencana': 'Konfirmasi DPJP'}, **lain}


def data_umum(**lain):
    return {'nama': 'Keterbatasan gerak', 'isi': {'temuan': 'Kaku', 'intervensi': 'Latihan'}, **lain}


DATA = {'PERAWAT': data_perawat, 'GIZI': data_gizi, 'FARMASI': data_farmasi,
        'FISIOTERAPI': data_umum, 'PSIKOLOGI': data_umum, 'ROHANI': data_umum}


class AsuhanPpaFixture(Master3S, Langkah10Bedah):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.buat_3s()
        cls.gizi_b = cls._account('gizi_ppa', 'NUTRISIONIS', cls.unit_b)
        cls.farmasi_b = cls._account('farmasi_ppa', 'APOTEKER', cls.unit_b)
        cls.fisio_b = cls._account('fisio_ppa', 'FISIOTERAPIS', cls.unit_b)
        cls.psikolog_b = cls._account('psikolog_ppa', 'PSIKOLOG', cls.unit_b)
        cls.rohani_b = cls._account('rohani_ppa', 'ROHANIAWAN', cls.unit_b)
        cls.bidan_b = cls._account('bidan_ppa', 'BIDAN', cls.unit_b)
        cls.nurse2_b = cls._account('perawat2_ppa', 'PERAWAT', cls.unit_b)
        cls.kasir_b = cls._account('kasir_ppa', 'PEREKAM_MEDIS', cls.unit_b)
        cls.pemilik = {
            'PERAWAT': cls.nurse_b, 'GIZI': cls.gizi_b, 'FARMASI': cls.farmasi_b,
            'FISIOTERAPI': cls.fisio_b, 'PSIKOLOGI': cls.psikolog_b, 'ROHANI': cls.rohani_b,
        }

    def setUp(self):
        SystemConfig._solo_cache = None
        self.addCleanup(setattr, SystemConfig, '_solo_cache', None)

    def simpan_asuhan(self, profesi='PERAWAT', data=None, user=None, pk=None, visit=None):
        return asuhan_ppa.simpan(
            visit or self.visit_b, user or self.pemilik[profesi], profesi,
            DATA[profesi]() if data is None else data, pk=pk)

    def galat(self, profesi='PERAWAT', data=None, **kw):
        with self.assertRaises(WorkflowValidation) as ctx:
            self.simpan_asuhan(profesi, data, **kw)
        return ctx.exception.errors

    def workflow(self):
        return IgdAssessmentWorkflow.objects.filter(kunjungan=self.visit_b).first()


class SimpanTest(AsuhanPpaFixture):
    def test_tiap_profesi_menyimpan_miliknya(self):
        for profesi in SEMUA:
            with self.subTest(profesi):
                baris = self.simpan_asuhan(profesi)
                self.assertEqual((baris.profesi, baris.dicatat_oleh, baris.active, baris.status),
                                 (profesi, self.pemilik[profesi], True, 'AKTIF'))
                self.assertIsNone(baris.disetujui_oleh)
        daftar = asuhan_ppa.daftar(self.visit_b)
        self.assertEqual(list(daftar), SEMUA)
        self.assertTrue(all(len(baris) == 1 for baris in daftar.values()))

    def test_nama_dari_master_menggantikan_kiriman_klien(self):
        data = data_perawat(slki_nama='palsu',
                            siki=[{'kode': 'I.08238', 'nama': 'palsu', 'jenis': 'EDUKASI'}])
        data['nama'] = 'palsu'
        baris = self.simpan_asuhan(data=data)
        self.assertEqual(baris.nama, 'Nyeri Akut')
        self.assertEqual(baris.isi['slki_nama'], 'Tingkat Nyeri')
        self.assertEqual(baris.isi['siki'],
                         [{'kode': 'I.08238', 'nama': 'Manajemen Nyeri', 'jenis': 'EDUKASI'}])

    def test_bidan_menulis_asuhan_perawat(self):
        self.assertEqual(self.simpan_asuhan(user=self.bidan_b).dicatat_oleh, self.bidan_b)

    def test_dpjp_menulis_semua_kecuali_rohani(self):
        for profesi in SEMUA[:-1]:
            with self.subTest(profesi):
                self.simpan_asuhan(profesi, user=self.dpjp_b)
        with self.assertRaises(PermissionDenied):
            self.simpan_asuhan('ROHANI', user=self.dpjp_b)

    def test_ppa_lain_hanya_profesinya(self):
        for profesi, pemilik in self.pemilik.items():
            for lain in SEMUA:
                if lain == profesi:
                    continue
                with self.subTest(pemilik=profesi, menulis=lain), self.assertRaises(PermissionDenied):
                    self.simpan_asuhan(lain, user=pemilik)
        with self.assertRaises(PermissionDenied):
            self.simpan_asuhan(user=self.kasir_b)
        self.assertEqual(AsuhanPpa.objects.count(), 0)

    def test_profesi_tak_dikenal_dan_data_bukan_objek_ditolak(self):
        for profesi in ('DOKTER', '', None, ['PERAWAT']):
            with self.subTest(profesi=profesi), self.assertRaises(WorkflowValidation):
                asuhan_ppa.simpan(self.visit_b, self.dpjp_b, profesi, data_perawat())
        for data in (None, [], 'x'):
            with self.subTest(data=data), self.assertRaises(WorkflowValidation):
                asuhan_ppa.simpan(self.visit_b, self.nurse_b, 'PERAWAT', data)

    def test_isian_inti_kosong_ditolak_per_isian(self):
        self.assertEqual(set(self.galat('PERAWAT', {})),
                         {'kode', 'slki_kode', 'ekspektasi', 'target_waktu', 'siki'})
        # Master IDNT kosong: yang dapat diisi pengguna adalah nama.
        self.assertEqual(set(self.galat('GIZI', {})), {'nama', 'etiologi', 'tanda_gejala'})
        self.assertEqual(set(self.galat('FARMASI', {})), {'masalah', 'rencana'})
        for profesi in ('FISIOTERAPI', 'PSIKOLOGI', 'ROHANI'):
            with self.subTest(profesi):
                self.assertEqual(set(self.galat(profesi, {'isi': {'temuan': '   '}})),
                                 {'nama', 'temuan', 'intervensi'})

    def test_kriteria_cukup_tanpa_target_waktu(self):
        self.simpan_asuhan(data=data_perawat(target_waktu='', kriteria='Skala nyeri turun'))

    def test_kode_di_luar_master_ditolak(self):
        data = data_perawat(slki_kode='L.0', siki=[{'kode': 'I.0', 'jenis': 'OBSERVASI'}])
        data['kode'] = 'D.9999'
        self.assertEqual(set(self.galat(data=data)), {'kode', 'slki_kode', 'siki'})

    def test_master_3s_kosong_menerima_teks_manual_tetapi_bukan_sumber_master(self):
        from klinis.models import Pemetaan3S, SdkiDiagnosis, SikiIntervensi, SlkiLuaran
        for model in (Pemetaan3S, SdkiDiagnosis, SlkiLuaran, SikiIntervensi):
            model.objects.all().delete()
        data = {'nama': 'Nyeri akut', 'isi': {
            'slki_nama': 'Tingkat nyeri', 'ekspektasi': 'MENURUN', 'target_waktu': '24 jam',
            'siki': [{'nama': 'Manajemen nyeri', 'jenis': 'TERAPEUTIK'}]}}
        self.assertEqual(self.simpan_asuhan(data=data).nama, 'Nyeri akut')
        self.assertIn('sumber', self.galat(data={**data, 'sumber': 'MASTER'}))

    def test_master_kosong_galat_wajib_pada_isian_nama(self):
        from klinis.models import Pemetaan3S, SdkiDiagnosis, SlkiLuaran
        for model in (Pemetaan3S, SdkiDiagnosis, SlkiLuaran):
            model.objects.all().delete()
        galat = self.galat('PERAWAT', {})
        self.assertEqual(set(galat), {'nama', 'slki_nama', 'ekspektasi', 'target_waktu', 'siki'})

    def test_idnt_dan_drp_wajib_dari_master_bila_berisi(self):
        self.idnt_master()
        MasterDrp.objects.create(jenis='MASALAH', kode='P1.1', label='Efek tidak optimal', sumber='uji')
        MasterDrp.objects.create(jenis='PENYEBAB', kode='C1.1', label='Obat tidak tepat', sumber='uji')
        self.assertIn('kode', self.galat('GIZI', {**data_gizi(), 'kode': 'XX'}))
        self.assertEqual(
            set(self.galat('FARMASI', {'isi': {'masalah': 'X', 'penyebab': 'Y', 'rencana': 'r'}})),
            {'masalah', 'penyebab'})
        baris = self.simpan_asuhan('FARMASI', {'isi': {
            'masalah': 'P1.1', 'penyebab': 'C1.1', 'rencana': 'r'}})
        self.assertEqual((baris.kode, baris.nama, baris.isi['penyebab_nama']),
                         ('P1.1', 'Efek tidak optimal', 'Obat tidak tepat'))

    def idnt_master(self):
        from klinis.models import MasterIdnt
        MasterIdnt.objects.create(kode='NI-1.2', domain='NI', label='Asupan oral tidak adekuat',
                                  sumber='uji')

    def test_pes_dihitung_server(self):
        self.idnt_master()
        baris = self.simpan_asuhan('GIZI', data_gizi(pes='kiriman klien'))
        self.assertEqual(
            baris.isi['pes'],
            'Asupan oral tidak adekuat berkaitan dengan nyeri ditandai dengan asupan 40 persen')

    def test_nilai_tersimpan_tetap_diterima_setelah_master_berubah(self):
        from klinis.models import MasterDrp, SikiIntervensi
        manual = self.simpan_asuhan('FARMASI')  # master DRP masih kosong
        perawat = self.simpan_asuhan()
        MasterDrp.objects.create(jenis='MASALAH', kode='P1.1', label='Lain', sumber='uji')
        SikiIntervensi.objects.filter(kode='I.08238').delete()
        ubah = self.simpan_asuhan('FARMASI', {**data_farmasi(), 'status': 'TERATASI'}, pk=manual.pk)
        self.assertEqual((ubah.kode, ubah.nama), ('', 'Interaksi obat'))
        ubah = self.simpan_asuhan(data={**data_perawat(), 'status': 'BARU'}, pk=perawat.pk)
        self.assertEqual(ubah.isi['siki'][0]['nama'], 'Manajemen Nyeri')
        self.assertIn('siki', self.galat())  # butir baru tetap wajib ada di master
        self.assertIn('masalah', self.galat('FARMASI'))

    def test_status_berisiko_hanya_diagnosis_risiko(self):
        self.assertIn('status', self.galat(data={**data_perawat(), 'status': 'BERISIKO'}))
        self.assertIn('status', self.galat(data={**data_perawat(), 'status': 'SELESAI'}))
        self.simpan_asuhan('FISIOTERAPI', data_umum(nama='Risiko jatuh', status='BERISIKO'))

    def test_sumber_ai_selalu_ditolak(self):
        config = SystemConfig.get_solo()
        config.ai_enabled = config.ai_enable_poli = True
        config.save()
        SystemConfig._solo_cache = None
        for data in ({**data_perawat(), 'sumber': 'AI'},
                     {**data_perawat(), 'sumber': 'AI', 'ai_ticket': 'apa saja'}):
            self.assertIn('sumber', self.galat(data=data))
        self.assertIn('sumber', self.galat(data={**data_perawat(), 'sumber': 'LAIN'}))

    def test_paling_banyak_sepuluh_aktif_per_profesi(self):
        baris = [self.simpan_asuhan('FISIOTERAPI') for _ in range(10)]
        self.assertIn('__all__', self.galat('FISIOTERAPI'))
        self.simpan_asuhan('FISIOTERAPI', pk=baris[0].pk)  # mengubah tetap boleh
        self.simpan_asuhan('PSIKOLOGI')
        asuhan_ppa.hapus(self.visit_b, self.fisio_b, baris[0].pk, 'Salah pasien.')
        self.simpan_asuhan('FISIOTERAPI')

    def test_isi_dinormalkan(self):
        data = data_umum()
        data['nama'] = '  Gerak\x00 terbatas  '
        data['isi'] = {'temuan': '  Kaku  ', 'intervensi': 'Latihan', 'liar': 'x', 'tujuan': None}
        data['lain'] = 'x'
        baris = self.simpan_asuhan('FISIOTERAPI', data)
        self.assertEqual(baris.nama, 'Gerak terbatas')
        self.assertEqual(baris.isi, {'temuan': 'Kaku', 'tujuan': '', 'intervensi': 'Latihan',
                                     'evaluasi': ''})

    def test_tipe_salah_dan_terlalu_panjang_menjadi_galat_isian(self):
        for nama, nilai in (('temuan', 5), ('temuan', ['a']), ('temuan', {'a': 1}),
                            ('tujuan', 'x' * 2001), ('evaluasi', '\ud800')):
            with self.subTest(nama=nama, nilai=repr(nilai)[:20]):
                data = data_umum()
                data['isi'][nama] = nilai
                self.assertIn(nama, self.galat('FISIOTERAPI', data))
        self.assertIn('nama', self.galat('FISIOTERAPI', data_umum(nama='x' * 301)))
        self.assertIn('isi', self.galat('FISIOTERAPI', data_umum(isi=['a'])))
        self.assertIn('status', self.galat('FISIOTERAPI', data_umum(status=['AKTIF'])))
        self.assertIn('sumber', self.galat('FISIOTERAPI', data_umum(sumber={'a': 1})))

    def test_siki_berbentuk_salah_atau_lebih_dari_20_ditolak(self):
        satu = {'kode': 'I.08238', 'jenis': 'OBSERVASI'}
        for siki in ('I.08238', ['I.08238'], [{**satu, 'jenis': 'LAIN'}], [{**satu, 'jenis': []}],
                     [{**satu, 'kode': 7}], [satu] * 21):
            with self.subTest(siki=repr(siki)[:40]):
                self.assertIn('siki', self.galat(data=data_perawat(siki=siki)))
        self.assertIn('ekspektasi', self.galat(data=data_perawat(ekspektasi='NAIK')))


class UbahDanHapusTest(AsuhanPpaFixture):
    def test_pencatat_dan_dpjp_mengubah_dengan_audit(self):
        baris = self.simpan_asuhan()
        ubah = self.simpan_asuhan(data={**data_perawat(), 'status': 'TERATASI'}, pk=baris.pk,
                                  user=self.dpjp_b)
        self.assertEqual((ubah.pk, ubah.status, ubah.dicatat_oleh, ubah.diubah_oleh),
                         (baris.pk, 'TERATASI', self.nurse_b, self.dpjp_b))
        self.assertIsNotNone(ubah.diubah_at)
        log = AuditLog.objects.filter(model_name='AsuhanPpa').order_by('pk')
        self.assertEqual([x.aksi for x in log], ['CREATE', 'UPDATE'])
        self.assertIn('TERATASI', log[1].detail)

    def test_rekan_seprofesi_mengubah_dan_menarik_catatan(self):
        baris = self.simpan_asuhan()
        ubah = self.simpan_asuhan(data={**data_perawat(), 'status': 'TERATASI'}, pk=baris.pk,
                                  user=self.nurse2_b)
        self.assertEqual((ubah.status, ubah.dicatat_oleh, ubah.diubah_oleh),
                         ('TERATASI', self.nurse_b, self.nurse2_b))
        asuhan_ppa.hapus(self.visit_b, self.bidan_b, baris.pk, 'Salah isi.')
        baris.refresh_from_db()
        self.assertEqual((baris.active, baris.dicatat_oleh, baris.diubah_oleh),
                         (False, self.nurse_b, self.bidan_b))
        log = AuditLog.objects.filter(model_name='AsuhanPpa').order_by('pk')
        self.assertEqual([x.user for x in log], [self.nurse_b, self.nurse2_b, self.bidan_b])

    def teratasi_oleh_rekan(self):
        """Catatan dan penanda formulir yang dibuka sebelum rekan menandainya Teratasi."""
        baris = self.simpan_asuhan()
        dibuka = asuhan_ppa.penanda(baris)
        asuhan_ppa.simpan(self.visit_b, self.nurse2_b, 'PERAWAT',
                          {**data_perawat(), 'status': 'TERATASI'}, pk=baris.pk, versi=dibuka)
        return baris, dibuka

    def test_simpan_dari_formulir_usang_ditolak(self):
        baris, dibuka = self.teratasi_oleh_rekan()
        with self.assertRaisesMessage(WorkflowConflict, 'Catatan ini sudah diubah orang lain. '
                                                        'Muat ulang lalu periksa.'):
            asuhan_ppa.simpan(self.visit_b, self.nurse_b, 'PERAWAT', data_perawat(),
                              pk=baris.pk, versi=dibuka)
        baris.refresh_from_db()
        self.assertEqual(baris.status, 'TERATASI')

    def test_tarik_dari_formulir_usang_ditolak(self):
        baris, dibuka = self.teratasi_oleh_rekan()
        with self.assertRaisesMessage(WorkflowConflict, 'sudah diubah orang lain'):
            asuhan_ppa.hapus(self.visit_b, self.nurse_b, baris.pk, 'Salah isi.', versi=dibuka)
        baris.refresh_from_db()
        self.assertTrue(baris.active)
        asuhan_ppa.hapus(self.visit_b, self.nurse_b, baris.pk, 'Salah isi.',
                         versi=asuhan_ppa.penanda(baris))

    def test_profesi_lain_tidak_menarik_catatan(self):
        baris = self.simpan_asuhan()
        with self.assertRaises(PermissionDenied):
            asuhan_ppa.hapus(self.visit_b, self.gizi_b, baris.pk, 'Salah isi.')

    def test_dpjp_tidak_menarik_catatan_rohani(self):
        baris = self.simpan_asuhan('ROHANI')
        with self.assertRaises(PermissionDenied):
            asuhan_ppa.hapus(self.visit_b, self.dpjp_b, baris.pk, 'Salah isi.')

    def test_pk_milik_kunjungan_atau_profesi_lain_ditolak(self):
        baris = self.simpan_asuhan()
        lain = self.visit_bedah('QA-BDH-2')
        self.assertIn('pk', self.galat(pk=baris.pk, visit=lain))
        self.assertIn('pk', self.galat('GIZI', pk=baris.pk, user=self.dpjp_b))
        for pk in (999999, 'abc', True, -1, 10 ** 30):
            with self.subTest(pk=pk):
                self.assertIn('pk', self.galat(pk=pk))
        with self.assertRaises(WorkflowValidation):
            asuhan_ppa.hapus(lain, self.nurse_b, baris.pk, 'Salah isi.')

    def test_hapus_menonaktifkan_dengan_alasan(self):
        baris = self.simpan_asuhan()
        for alasan in ('', '   ', None, 5, 'x' * 501):
            with self.subTest(alasan=repr(alasan)[:10]), self.assertRaises(WorkflowValidation):
                asuhan_ppa.hapus(self.visit_b, self.nurse_b, baris.pk, alasan)
        asuhan_ppa.hapus(self.visit_b, self.nurse_b, baris.pk, 'Salah pilih diagnosis.')
        baris.refresh_from_db()
        self.assertEqual((baris.active, baris.diubah_oleh), (False, self.nurse_b))
        log = AuditLog.objects.filter(model_name='AsuhanPpa', aksi='DELETE').get()
        self.assertIn('Salah pilih diagnosis.', log.detail)
        self.assertEqual(asuhan_ppa.daftar(self.visit_b)['PERAWAT'], [])
        self.assertIn('pk', self.galat(pk=baris.pk))


class AksesTest(AsuhanPpaFixture):
    def test_tidak_menyentuh_versi_dan_draf_sehingga_tanpa_konflik(self):
        self.simpan(8, {'input_mode': 'MANUAL'})
        sebelum = IgdAssessmentWorkflow.objects.values().get(kunjungan=self.visit_b)
        a = self.simpan_asuhan()
        self.simpan_asuhan('GIZI')
        self.simpan_asuhan(pk=a.pk)
        asuhan_ppa.hapus(self.visit_b, self.nurse_b, a.pk, 'Salah isi.')
        self.assertEqual(IgdAssessmentWorkflow.objects.values().get(kunjungan=self.visit_b), sebelum)

    def test_tanpa_workflow_boleh_dan_tidak_membuatnya(self):
        self.simpan_asuhan()
        self.assertIsNone(self.workflow())

    def test_profesi_boleh(self):
        boleh = lambda user: asuhan_ppa.profesi_boleh(user, self.visit_b, self.workflow())
        self.assertEqual(boleh(self.dpjp_b), SEMUA[:-1])
        for profesi, user in self.pemilik.items():
            self.assertEqual(boleh(user), [profesi])
        for user in (self.kasir_b, self.other_doctor, self.admin, self.nurse):
            self.assertEqual(boleh(user), [])

    def test_unit_lain_dokter_non_dpjp_dan_admin_ditolak(self):
        for user in (self.nurse, self.admin, self.other_doctor):
            with self.subTest(user=user.username), self.assertRaises(PermissionDenied):
                self.simpan_asuhan(user=user)

    def test_dokter_bedah_bukan_dpjp_dan_superuser_ditolak(self):
        dokter = self._account('dokter_bedah_lain', 'DOKTER_SPESIALIS', self.unit_b)
        tanpa_profil = User.objects.create_superuser('super_tanpa', password='fixture-only')
        UserProfile.objects.filter(user=tanpa_profil).delete()
        tanpa_profil = User.objects.get(pk=tanpa_profil.pk)
        berprofil = self._account('super_berprofil', 'PERAWAT', self.unit_b)
        User.objects.filter(pk=berprofil.pk).update(is_superuser=True)
        berprofil = User.objects.get(pk=berprofil.pk)
        baris = self.simpan_asuhan()
        for user in (dokter, tanpa_profil, berprofil):
            with self.subTest(user=user.username):
                self.assertEqual(asuhan_ppa.profesi_boleh(user, self.visit_b, None), [])
                for panggil in (
                        lambda: self.simpan_asuhan(user=user),
                        lambda: self.simpan_asuhan(user=user, pk=baris.pk),
                        lambda: asuhan_ppa.hapus(self.visit_b, user, baris.pk, 'Salah isi.')):
                    with self.assertRaises(PermissionDenied):
                        panggil()

    def test_kunjungan_jantung_ditolak(self):
        for user in (self.nurse, self.dpjp_user):
            with self.assertRaises(PermissionDenied):
                self.simpan_asuhan(user=user, visit=self.visit)
        self.assertEqual(asuhan_ppa.profesi_boleh(self.nurse, self.visit, None), [])

    def test_tanpa_dpjp_ditolak(self):
        visit = self.visit_bedah('QA-BDH-3', dpjp=False)
        with self.assertRaises(PermissionDenied):
            self.simpan_asuhan(visit=visit)
        self.assertEqual(asuhan_ppa.profesi_boleh(self.nurse_b, visit, None), [])

    def test_kunjungan_ditutup_ditolak(self):
        baris = self.simpan_asuhan()
        KunjunganPasien.objects.filter(pk=self.visit_b.pk).update(status='PULANG')
        for panggil in (lambda: self.simpan_asuhan(),
                        lambda: asuhan_ppa.hapus(self.visit_b, self.nurse_b, baris.pk, 'Salah isi.')):
            with self.assertRaises(PermissionDenied):
                panggil()

    def test_workflow_final_menolak(self):
        self.simpan(8, {'input_mode': 'MANUAL'})
        baris = self.simpan_asuhan()
        IgdAssessmentWorkflow.objects.filter(kunjungan=self.visit_b).update(status='FINAL')
        with self.assertRaises(WorkflowConflict):
            self.simpan_asuhan()
        with self.assertRaises(WorkflowConflict):
            asuhan_ppa.hapus(self.visit_b, self.nurse_b, baris.pk, 'Salah isi.')
        self.assertEqual(asuhan_ppa.profesi_boleh(self.nurse_b, self.visit_b, self.workflow()), [])


class LayarTest(AsuhanPpaFixture):
    def isi_lama(self):
        tulis_asuhan_lama(self.visit_b, {
            'asuhan_keperawatan': {'sdki_kode': 'D.0077', 'slki_kode': 'L.08066',
                                   'siki_kode': 'I.08238'},
            'asuhan_gizi': {'idnt_kode': 'Asupan kurang', 'idnt_etiologi': 'nyeri',
                            'idnt_tanda_gejala': 'porsi sisa'},
            'asuhan_farmasi': {'drp_masalah': 'Interaksi', 'drp_catatan': 'Pantau'},
        })

    def test_asuhan_lama_langkah_9_terbaca_sebagai_warisan(self):
        self.isi_lama()
        hasil = asuhan_ppa.untuk_layar(self.visit_b, self.workflow())
        self.assertEqual(list(hasil), SEMUA)
        perawat, = hasil['PERAWAT']
        self.assertTrue(perawat['warisan'])
        self.assertIsNone(perawat['pk'])
        self.assertEqual((perawat['kode'], perawat['nama']), ('D.0077', 'Nyeri Akut'))
        self.assertEqual(perawat['isi']['slki_nama'], 'Tingkat Nyeri')
        self.assertEqual(perawat['isi']['siki'][0]['kode'], 'I.08238')
        self.assertEqual(hasil['GIZI'][0]['isi']['etiologi'], 'nyeri')
        self.assertEqual(hasil['FARMASI'][0]['isi']['catatan'], 'Pantau')
        self.assertEqual(hasil['ROHANI'], [])
        self.assertEqual(AsuhanPpa.objects.count(), 0)

    def test_catatan_baru_menggantikan_warisan_profesi_itu_saja(self):
        self.isi_lama()
        self.simpan_asuhan()
        hasil = asuhan_ppa.untuk_layar(self.visit_b, self.workflow())
        self.assertEqual([x['warisan'] for x in hasil['PERAWAT']], [False])
        self.assertEqual(hasil['PERAWAT'][0]['dicatat_oleh'], self.nurse_b.username)
        self.assertTrue(hasil['GIZI'][0]['warisan'])
        self.assertEqual(self.workflow().draft_payload['9']['asuhan_keperawatan']['sdki_kode'],
                         'D.0077')

    def test_warisan_tetap_tersembunyi_setelah_catatan_ditarik(self):
        self.isi_lama()
        baris = self.simpan_asuhan()
        asuhan_ppa.hapus(self.visit_b, self.nurse_b, baris.pk, 'Salah isi.')
        hasil = asuhan_ppa.untuk_layar(self.visit_b, self.workflow())
        self.assertEqual(hasil['PERAWAT'], [])
        self.assertTrue(hasil['GIZI'][0]['warisan'])

    def test_tanpa_data_semua_kosong(self):
        hasil = asuhan_ppa.untuk_layar(self.visit_b, None)
        self.assertEqual(hasil, {profesi: [] for profesi in SEMUA})

    def hitung(self, fungsi):
        with CaptureQueriesContext(connection) as ctx:
            fungsi()
        return len(ctx)

    def test_jumlah_query_tetap(self):
        self.isi_lama()
        workflow = self.workflow()
        self.simpan_asuhan()

        def daftar():
            for baris in asuhan_ppa.daftar(self.visit_b).values():
                for item in baris:
                    item.dicatat_oleh.get_full_name()
                    item.diubah_oleh

        def layar():
            asuhan_ppa.untuk_layar(self.visit_b, workflow)

        awal = self.hitung(daftar), self.hitung(layar)
        for profesi in ('PERAWAT', 'PERAWAT', 'FISIOTERAPI', 'PSIKOLOGI'):
            self.simpan_asuhan(profesi)
        baris = self.simpan_asuhan()
        self.simpan_asuhan(pk=baris.pk, data={**data_perawat(), 'status': 'BARU'}, user=self.dpjp_b)
        self.assertEqual(self.hitung(daftar), awal[0])
        self.assertLessEqual(self.hitung(layar), awal[1])
        self.assertEqual(self.hitung(daftar), 1)


class TandaTanganDanRevisiTest(AsuhanPpaFixture):
    def test_tanpa_asuhan_salinan_tidak_berubah_bentuk(self):
        self.simpan(8, {'input_mode': 'MANUAL'})
        self.assertNotIn('asuhan_ppa', clinical_snapshot(self.visit_b, self.workflow()))

    def test_asuhan_baru_membuat_tanda_tangan_usang_dan_revisi_final_memuatnya(self):
        self.isi_langkah_1_sampai_9()
        self.simpan10(LANGKAH10)
        self.aksi('sign', {'section': 'MEDIS'})
        aktif = self.simpan_asuhan()
        ditarik = self.simpan_asuhan('GIZI')
        asuhan_ppa.hapus(self.visit_b, self.gizi_b, ditarik.pk, 'Salah isi.')
        with self.assertRaises(WorkflowValidation):
            self.aksi('finalize', {'resume': 'Kontrol.'})
        self.finalkan()
        salinan = IgdAssessmentRevision.objects.get(workflow=self.workflow()).snapshot['asuhan_ppa']
        item, = salinan
        self.assertEqual((item['pk'], item['profesi'], item['nama'], item['dicatat_oleh']),
                         (aktif.pk, 'PERAWAT', 'Nyeri Akut', self.nurse_b.username))
        self.assertTrue(item['dicatat_at'])

    def test_salinan_berisian_tetap_terlepas_dari_kamus_layar(self):
        self.simpan_asuhan()
        item, = asuhan_ppa.salinan(self.visit_b)
        self.assertEqual(set(item), {
            'pk', 'profesi', 'kode', 'nama', 'status', 'isi', 'sumber', 'disetujui_oleh',
            'dicatat_oleh', 'dicatat_at', 'diubah_oleh', 'diubah_at'})
        asli = asuhan_ppa._butir
        with mock.patch.object(asuhan_ppa, '_butir',
                               lambda baris: {**asli(baris), 'kunci_layar_baru': 1}):
            self.assertEqual(asuhan_ppa.salinan(self.visit_b), [item])

    def test_salinan_poli_jantung_tidak_memuat_asuhan(self):
        workflow = IgdAssessmentWorkflow.objects.create(
            kunjungan=self.visit, origin_unit=self.unit, service_line='RAJAL_JANTUNG')
        AsuhanPpa.objects.create(kunjungan=self.visit, profesi='PERAWAT', nama='x',
                                 dicatat_oleh=self.nurse)
        self.assertNotIn('asuhan_ppa', clinical_snapshot(self.visit, workflow))


class RanahDiagnosisTest(AsuhanPpaFixture):
    def test_ranah_ppa_baru_di_bedah(self):
        self.simpan(8, {'input_mode': 'MANUAL'})
        for user, ranah in ((self.fisio_b, 'FISIOTERAPI'), (self.psikolog_b, 'PSIKOLOGI'),
                            (self.rohani_b, 'ROHANI')):
            with self.subTest(ranah):
                self.assertEqual(
                    [x['value'] for x in ranah_diagnosis_boleh(user, self.visit_b)], [ranah])
                workflow = self.workflow()
                set_diagnoses(self.visit_b, workflow, user, {'changes': [{
                    'op': 'upsert', 'temp_id': 't', 'ranah': ranah, 'mode': 'MANUAL',
                    'text': 'Catatan profesi', 'is_primary': False}]})
                self.assertTrue(self.visit_b.diagnoses.filter(ranah=ranah).exists())
        self.assertEqual(
            [x['value'] for x in ranah_diagnosis_boleh(self.dpjp_b, self.visit_b)], ['MEDIS'])

    def test_fisioterapi_jantung_tidak_berubah(self):
        self.assertEqual(ranah_diagnosis_boleh(self.physio, self.visit), [])
