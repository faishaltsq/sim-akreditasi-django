"""Penyempurnaan akhir Poli Bedah Langkah 7 sampai 10: penutupan, CPPT, persetujuan, dan cetak."""
import json
import uuid
from datetime import timedelta
from unittest import mock

from django.contrib.auth.models import User
from django.urls import reverse
from django.utils import timezone

from klinis.models import (LayananProfesional, MasterDrp, MasterIcd10, ProfessionalCareGrant)
from klinis.services import ai_bedah_draf, ai_poli
from pasien.models import CPPT, IgdAssessmentWorkflow, Pasien, PharmacyServiceGrant
from pasien.services import bedah_penutupan
from pasien.services.cppt_isian_awal import isian_awal
from pasien.services.igd_assessment_workflow import (WorkflowConflict, WorkflowValidation,
                                                     save_step)
from pasien.services.igd_finalization import clinical_snapshot
from pasien.tests_bedah_ai_draf import Draf
from pasien.tests_bedah_ai_langkah8 import Dasar
from pasien.tests_bedah_asuhan_ppa import data_farmasi
from pasien.tests_bedah_g1 import G1Base
from pasien.tests_bedah_langkah8_ui import Layar, Pohon
from pasien.tests_bedah_langkah9_lapis23 import CpptBase, beri_kewenangan
from pasien.tests_bedah_step10 import LANGKAH10
from pasien.tindakan_models import ConsentTindakanPoli, TindakanBedahPoli, TindakanPoliMaster
from sdm.models import MasterJenjangProfesi, MasterProfesiPegawai, Pegawai

SPIRITUAL = {'kondisi_psikospiritual': 'Cemas menunggu operasi.', 'pendampingan': 'Doa bersama.',
             'respon_pasien': 'Lebih tenang.'}


def tindakan_master(kode='uji-akhir', **lain):
    return TindakanPoliMaster.objects.create(
        kode=kode, nama=f'Eksisi {kode}', perawat_peran='ASISTENSI', tujuan='Mengangkat benjolan',
        risiko='Perdarahan ringan', **lain)


def tindakan(visit, master, **lain):
    return TindakanBedahPoli.objects.create(
        kunjungan=visit, permintaan_id=uuid.uuid4(), master=master, pelaksana='PERAWAT', **lain)


# ── Draf CPPT yang belum ditandatangani ──────────────────────────────────────

class DrafCpptPenutupanTest(G1Base):
    def test_peringatan_menyebut_jumlah_dan_penulis_tanpa_menahan(self):
        self.isi_langkah_1_sampai_9()
        self.simpan10(LANGKAH10)
        self.buat(ttd=False)
        self.buat(self.pendamping_b, 'pendamping', ttd=False)
        akar = Pohon(self.html(self.dpjp_b)).akar
        status = akar.satu('data-l10-status').teks()
        self.assertIn('2 catatan CPPT masih berupa draf', status)
        tanya = akar.satu('data-poli-action', 'finalize').attrs['data-poli-konfirmasi']
        self.assertIn('2 catatan CPPT masih berupa draf', tanya)
        self.assertTrue(tanya.endswith('Lanjutkan finalisasi?'), tanya)
        for nama in CPPT.objects.values_list('nama_ppa', flat=True):
            self.assertIn(nama, status)
            self.assertIn(nama, tanya)
        self.assertFalse([k for k in bedah_penutupan.kurang_penutupan(self.visit_b, self.workflow())
                          if 'CPPT' in k['teks']])

    def test_tanpa_draf_tidak_ada_peringatan(self):
        self.verifikasi(self.buat())
        akar = Pohon(self.html(self.dpjp_b)).akar
        self.assertNotIn('draf', akar.satu('data-l10-status').teks())
        self.assertNotIn('data-poli-konfirmasi', akar.satu('data-poli-action', 'finalize').attrs)

    def test_langkah_10_menyebut_urutan_verifikasi_lalu_tanda_tangan(self):
        for user in (self.dpjp_b, self.nurse_b):
            with self.subTest(user.username):
                status = Pohon(self.html(user)).akar.satu('data-l10-status').teks()
                self.assertIn('Verifikasi catatan CPPT lebih dulu; tanda tangan DPJP paling akhir.',
                              status)


# ── CPPT psikolog dan rohaniawan ─────────────────────────────────────────────

class PpaLainCpptTest(CpptBase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.psikolog = cls._account('psikolog_akhir', 'PSIKOLOG', cls.unit_b)
        cls.rohaniawan = cls._account('rohani_akhir', 'ROHANIAWAN', cls.unit_b)
        cls.layanan['psikolog'] = beri_kewenangan(
            cls.psikolog, cls.admin, keluarga='NAKES_LAIN', kode_profesi='QA-PSI')
        cls.layanan['rohani'] = cls._layanan_pendampingan(cls.rohaniawan)

    @classmethod
    def _layanan_pendampingan(cls, user):
        profesi = MasterProfesiPegawai.objects.create(
            code='QA-ROH', nama='Rohaniawan uji', keluarga='NON_KLINIS', reviewed_by=cls.admin,
            reviewed_at=timezone.now())
        jenjang = MasterJenjangProfesi.objects.create(
            profesi=profesi, kode='J-ROH', nama='Jenjang uji', urutan=1)
        Pegawai.objects.create(
            akun=user, nama_lengkap='Pegawai pendamping rohani', nomor_pegawai='PEG-ROH',
            kategori='NON_PPA', profesi_master=profesi, jenjang_master=jenjang,
            data_origin='MANUAL')
        layanan = LayananProfesional.objects.create(
            code='CPPT.ROH', name='Pendampingan rohani', group='OTHER_PPA', authority_kind='SUPPORT',
            note_format='SPIRITUAL', source_version='uji-1', reviewed_by=cls.admin,
            reviewed_at=timezone.now(), is_active=True)
        hari = timezone.localdate()
        ProfessionalCareGrant.objects.create(
            user=user, unit=user.profile.unit_kerja, service=layanan, capability='SUPPORT_SERVICE',
            valid_from=hari, valid_until=hari, source_version='uji-1',
            reviewed_by=User.objects.create_user('peninjau_rohani'), reviewed_at=timezone.now(),
            is_active=True)
        return layanan

    def tulis(self, user, layanan, format_code, payload):
        return self.aksi_cppt(user, 'cppt_create', {
            'service_id': self.layanan[layanan].pk, 'format_code': format_code, 'payload': payload})

    def test_psikolog_dan_rohaniawan_dapat_menulis_cppt(self):
        soap = {'subjektif': 'Cemas.', 'objektif': 'Tampak gelisah.', 'asesmen': 'Cemas sedang.',
                'plan': 'Konseling.'}
        for user, layanan, format_code, payload in (
                (self.psikolog, 'psikolog', 'SOAP', soap),
                (self.rohaniawan, 'rohani', 'SPIRITUAL', SPIRITUAL)):
            with self.subTest(layanan):
                res = self.tulis(user, layanan, format_code, payload)
                self.assertEqual(res.status_code, 200, res.content)
                note = CPPT.objects.get(pk=res.json()['cppt_id'])
                self.assertEqual((note.profesi, note.format_code, note.created_by),
                                 ('LAINNYA', format_code, user))

    def test_akun_tanpa_kewenangan_tetap_ditolak(self):
        # Profesi akun tidak cocok dengan sumber HC, dan layanan milik orang lain.
        for user, layanan, format_code in ((self.psikolog, 'perawat', 'SOAP'),
                                           (self.psikolog, 'rohani', 'SPIRITUAL')):
            with self.subTest(layanan):
                res = self.tulis(user, layanan, format_code, SPIRITUAL)
                self.assertEqual(res.status_code, 403, res.content)
        ProfessionalCareGrant.objects.all().delete()
        self.assertEqual(
            self.tulis(self.rohaniawan, 'rohani', 'SPIRITUAL', SPIRITUAL).status_code, 403)
        self.assertEqual(CPPT.objects.count(), 0)

    def test_formulir_rohaniawan_berisi_tiga_isian_dan_draf_dapat_dilanjutkan(self):
        akar = Pohon(self.halaman(self.rohaniawan)).akar
        bagian = akar.satu('data-cppt-format', 'SPIRITUAL')
        self.assertIsNotNone(bagian)
        isian = [n.attrs['data-cppt-field'] for n in bagian.semua('data-cppt-field')]
        self.assertEqual(isian, list(SPIRITUAL))
        for kotak in bagian.semua(tag='textarea'):
            self.assertIsNotNone(bagian.satu('for', kotak.attrs['id']), kotak.attrs['id'])
        self.assertEqual(self.tulis(self.rohaniawan, 'rohani', 'SPIRITUAL', SPIRITUAL).status_code,
                         200)
        note = CPPT.objects.get()
        akar = Pohon(self.halaman(self.rohaniawan)).akar
        self.assertIsNotNone(akar.satu('data-cppt-lanjut', str(note.pk)))
        # Akun tanpa layanan pendampingan tidak mendapat formulirnya.
        self.assertIsNone(
            Pohon(self.halaman(self.nurse_b)).akar.satu('data-cppt-format', 'SPIRITUAL'))


# ── Persetujuan tindakan dan tautan SIKI pada tanda tangan ───────────────────

class SalinanTandaTanganTest(G1Base):
    def setUp(self):
        super().setUp()
        self.master = tindakan_master()

    def salinan(self, visit=None):
        visit = visit or self.visit_b
        visit.refresh_from_db()
        return clinical_snapshot(visit, IgdAssessmentWorkflow.objects.get(kunjungan=visit))

    def keputusan(self, **lain):
        return ConsentTindakanPoli.objects.create(
            kunjungan=self.visit_b, master=self.master, pemberi='Pemberi Uji',
            pemberi_info='DPJP Uji', dicatat_oleh=self.dpjp_b, **lain)

    def test_kunci_hanya_ada_bila_ada_isinya(self):
        self.isi_langkah_1_sampai_9()
        kosong = self.salinan()
        self.assertNotIn('consent_tindakan', kosong)
        self.assertNotIn('tindakan_siki', kosong)
        tindakan(self.visit_b, self.master)
        self.assertEqual(self.salinan(), kosong)

        self.keputusan()
        dengan_consent = self.salinan()
        self.assertEqual(dengan_consent['consent_tindakan'][0]['pemberi'], 'Pemberi Uji')
        baris = tindakan(self.visit_b, self.master, siki_kode='I.14564', siki_nama='Perawatan Luka')
        self.assertEqual([b['siki_kode'] for b in self.salinan()['tindakan_siki']], ['I.14564'])
        self.assertEqual(self.salinan()['tindakan_siki'][0]['id'], baris.pk)

    def test_keputusan_sesudah_tanda_tangan_membuat_tanda_tangan_basi(self):
        self.isi_langkah_1_sampai_9()
        self.simpan10(LANGKAH10)
        for nama, tambah in (
                ('persetujuan', self.keputusan),
                ('penolakan', lambda: self.keputusan(penolakan=True)),
                ('tautan SIKI', lambda: tindakan(self.visit_b, self.master, siki_kode='I.14564'))):
            with self.subTest(nama):
                self.aksi('sign', {'section': 'MEDIS'})
                tambah()
                with self.assertRaises((WorkflowConflict, WorkflowValidation)):
                    self.aksi('finalize', {'resume': 'Kontrol.'})
        self.finalkan()
        self.assertEqual(self.workflow().status, 'FINAL')

    def test_jantung_tidak_ikut(self):
        save_step(self.visit.pk, self.dpjp_user, 8, {'input_mode': 'MANUAL'}, 0,
                  service_line='RAJAL_JANTUNG')
        ConsentTindakanPoli.objects.create(
            kunjungan=self.visit, master=self.master, pemberi='Pemberi Uji',
            pemberi_info='DPJP Uji', dicatat_oleh=self.dpjp_user)
        tindakan(self.visit, self.master, siki_kode='I.14564')
        salinan = self.salinan(self.visit)
        self.assertNotIn('consent_tindakan', salinan)
        self.assertNotIn('tindakan_siki', salinan)


# ── Kirim ulang persetujuan tindakan yang ditolak ────────────────────────────

class KirimUlangConsentTest(G1Base):
    def test_penjelasan_tindakan_lain_tidak_terbawa(self):
        master = tindakan_master()
        tindakan(self.visit_b, master)
        self.client.force_login(self.dpjp_b)
        url = reverse('pasien:poli_consent_tindakan_simpan', args=[self.visit_b.pk])
        for kode, terbawa in (('tidak-ada', False), ('', False), (master.kode, True)):
            with self.subTest(kode=kode):
                res = self.client.post(url, {
                    'master_kode': kode, 'jenis': 'persetujuan', 'pemberi': '',
                    'tujuan': 'Penjelasan yang diketik', 'risiko': 'Risiko yang diketik'})
                self.assertEqual(res.status_code, 400)
                akar = Pohon(res.content.decode()).akar
                isi = akar.satu('name', 'tujuan').teks()
                self.assertEqual(isi, 'Penjelasan yang diketik' if terbawa else 'Mengangkat benjolan')


# ── Saran diagnosis AI setelah AI dimatikan ──────────────────────────────────

class DiagnosisAiMatiTest(Dasar):
    def setUp(self):
        super().setUp()
        MasterIcd10.objects.get_or_create(kode='K40.9', defaults={'nama': 'Hernia inguinalis'})
        self.ai()
        self.simpan(8, {'input_mode': 'MANUAL'})
        with self.jawab(medical=[{'kode': 'K40.9', 'alasan': 'x'}]):
            self.tiket = ai_poli.saran_diagnosis(self.visit_b, self.workflow(), self.dpjp_b)['ticket']

    def ubah(self, changes):
        return self.kirim('poli_workflow_action', self.dpjp_b, {
            'operation': 'diagnosis_set', 'version': self.workflow().version,
            'request_id': str(uuid.uuid4()), 'fields': {'changes': changes}})

    def saran(self):
        return {'op': 'upsert', 'temp_id': 'dx-ai', 'ranah': 'MEDIS', 'mode': 'AI', 'code': 'K40.9',
                'text': '', 'is_primary': False, 'ai_ticket': self.tiket}

    def test_saran_tertahan_di_layar_ditolak(self):
        self.ai(False)
        res = self.ubah([self.saran()])
        self.assertEqual(res.status_code, 400, res.content)
        pesan = json.dumps(res.json())
        self.assertIn('Kandidat AI', pesan)
        self.assertIn(ai_poli.PESAN_NONAKTIF, pesan)
        self.assertEqual(self.visit_b.diagnoses.count(), 0)

    def test_diagnosis_ai_tersimpan_tetap_dapat_diubah(self):
        self.assertEqual(self.ubah([self.saran()]).status_code, 200)
        baris = self.visit_b.diagnoses.get()
        self.ai(False)
        res = self.ubah([{'op': 'upsert', 'id': baris.pk, 'mode': 'AI', 'code': 'K40.9',
                          'text': baris.nama, 'is_primary': False}])
        self.assertEqual(res.status_code, 200, res.content)


# ── Draf brosur yang sudah disetujui ─────────────────────────────────────────

class DrafBrosurFinalTest(Draf):
    def setujui_luka(self):
        self.pengkajian()
        hasil = self.minta('luka', ['JAHITAN'], lokasi='PERUT')[0].json()
        res = self.setujui('luka', hasil['ticket'], [b['kode'] for b in hasil['butir']])
        self.assertEqual(res.status_code, 200, res.content)

    def cetak(self):
        self.visit_b.refresh_from_db()
        return [d['jenis'] for d in ai_bedah_draf.untuk_cetak(self.visit_b, self.workflow())]

    def test_kunjungan_final_tetap_mencetak_yang_disetujui(self):
        self.setujui_luka()
        asli = ai_bedah_draf._calon

        def berubah(*args, **kwargs):
            baru = mock.Mock(kode='BARU', wajib=True)
            return [*asli(*args, **kwargs), baru]

        with mock.patch.object(ai_bedah_draf, '_calon', berubah):
            self.assertEqual(self.cetak(), [])
            IgdAssessmentWorkflow.objects.filter(kunjungan=self.visit_b).update(status='FINAL')
            self.assertEqual(self.cetak(), ['luka'])

    def test_usia_dihitung_pada_tanggal_kunjungan(self):
        hari = timezone.localdate()
        type(self.visit_b).objects.filter(pk=self.visit_b.pk).update(
            tanggal_masuk=timezone.now() - timedelta(days=60))
        ulang_tahun = hari - timedelta(days=20)
        ulang_tahun = ulang_tahun.replace(day=min(ulang_tahun.day, 28))
        for umur_sekarang, penanda, ada in ((65, 'LANSIA', False), (18, 'ANAK', True)):
            with self.subTest(umur=umur_sekarang):
                Pasien.objects.filter(pk=self.patient_b.pk).update(
                    tanggal_lahir=ulang_tahun.replace(year=ulang_tahun.year - umur_sekarang))
                self.visit_b.refresh_from_db()
                self.assertEqual(penanda in ai_bedah_draf.tanda(self.visit_b, None), ada)


# ── Tombol bantuan AI brosur ─────────────────────────────────────────────────

class TombolBrosurTest(Dasar):
    def tombol(self):
        self.client.force_login(self.dpjp_b)
        res = self.client.get(reverse('pasien:poli_workflow', args=[self.visit_b.pk]), {'step': 9})
        akar = Pohon(res.content.decode()).akar
        return akar.satu('data-poli-ai', 'brosur').satu('data-poli-ai-tombol')

    def test_mengikuti_saklar_ai(self):
        self.assertIn('disabled', self.tombol().attrs)
        self.ai()
        self.assertNotIn('disabled', self.tombol().attrs)


# ── Pesan pemetaan 3S ────────────────────────────────────────────────────────

class PesanPemetaanTest(Layar):
    def test_formulir_perawat_punya_baris_status_pemetaan(self):
        baris = self.pohon(self.nurse_b).satu('data-l8-form', 'PERAWAT').satu('data-l8-pemetaan')
        self.assertIsNotNone(baris)
        self.assertEqual(baris.attrs.get('role'), 'status')


# ── Cetak rekam medis sebelum ada langkah tersimpan ──────────────────────────

class RmLengkapTanpaLangkahTest(Layar):
    def unduh(self):
        self.client.force_login(self.dpjp_b)
        return self.client.get(reverse('pasien:bedah_rm_lengkap_pdf', args=[self.visit_b.pk]))

    def test_asuhan_saja_sudah_dapat_dicetak(self):
        self.assertEqual(self.unduh().status_code, 404)
        baris = self.simpan_asuhan()
        self.assertFalse(IgdAssessmentWorkflow.objects.filter(kunjungan=self.visit_b).exists())
        res = self.unduh()
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res['Content-Type'], 'application/pdf')
        type(baris).objects.filter(pk=baris.pk).update(active=False)
        self.assertEqual(self.unduh().status_code, 404)


# ── DRP yang masternya belum ditinjau ────────────────────────────────────────

class DrpBelumDitinjauTest(Layar):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        for jenis, kode, label, perlu in (
                ('MASALAH', 'P1.2', 'Efek terapi tidak optimal', True),
                ('PENYEBAB', 'C2.1', 'Bentuk sediaan tidak tepat', True),
                ('MASALAH', 'P2.1', 'Reaksi obat merugikan', False),
                ('PENYEBAB', 'C1.1', 'Obat tidak sesuai pedoman', False)):
            MasterDrp.objects.create(jenis=jenis, kode=kode, label=label, sumber='uji',
                                     perlu_verifikasi=perlu)

    def setUp(self):
        super().setUp()
        PharmacyServiceGrant.objects.create(user=self.farmasi_b, unit=self.unit_b)

    def catat(self, masalah, penyebab):
        self.simpan_asuhan('FARMASI', data_farmasi(isi={
            'masalah': masalah, 'penyebab': penyebab, 'rencana': 'Konfirmasi DPJP'}))

    def antrean(self):
        self.client.force_login(self.farmasi_b)
        res = self.client.get(reverse('pasien:farmasi_antrean'))
        return Pohon(res.content.decode()).akar.satu('data-drp-bedah').teks()

    def test_antrean_farmasi_dan_isian_cppt_apoteker_menandai(self):
        self.catat('P1.2', 'C2.1')
        antrean = self.antrean()
        self.assertIn('Efek terapi tidak optimal (perlu verifikasi)', antrean)
        self.assertIn('Bentuk sediaan tidak tepat (perlu verifikasi)', antrean)
        asesmen = isian_awal(self.visit_b, None, 'APOTEKER')['asesmen']
        self.assertEqual(asesmen.count('(perlu verifikasi)'), 2, asesmen)
        self.assertIn('Penyebab: Bentuk sediaan tidak tepat (perlu verifikasi)', asesmen)

    def test_master_yang_sudah_ditinjau_tidak_ditandai(self):
        self.catat('P2.1', 'C1.1')
        self.assertNotIn('perlu verifikasi', self.antrean())
        self.assertNotIn('perlu verifikasi',
                         isian_awal(self.visit_b, None, 'APOTEKER')['asesmen'])
