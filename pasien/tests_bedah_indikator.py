"""Poli Bedah v2.3 Fase 1: bukti untuk indikator mutu unit (consent tindakan invasif)."""
import uuid
from datetime import timedelta
from decimal import Decimal
from io import StringIO

from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.urls import reverse
from django.utils import timezone

from akreditasi.risiko_models import CatatanIndikator
from pasien.models import CPPT, IgdAssessmentWorkflow, KunjunganPasien
from pasien.professional_care_models import CpptRevision, PenugasanDpjpEpisode, VerifikasiCppt
from pasien.services.igd_finalization import _record_unit_indicators
from pasien.tindakan_models import TindakanPoliMaster

from pasien.tests_tindakan_poli_master import TindakanBase
from pasien.tindakan_models import TindakanBedahPoli

#: Tindakan invasif yang ada di seed seed_tindakan_poli_bedah (ICD-9-CM 86.04).
INVASIF = dict(master_kode='insisi-drainase-abses', kode_icd9='86.04')
NON_INVASIF = dict(master_kode='perawatan-luka-sederhana', kode_icd9='96.59')
KUNCI_TIMEOUT = {f'timeout_{n}': 'on' for n in ('pasien', 'tindakan', 'sisi', 'alat')}


class ConsentTindakanTest(TindakanBase):
    def post_simpan(self, **tambahan):
        data = {'permintaan_id': str(uuid.uuid4()), 'pelaksana': 'DPJP', 'sisi': 'KANAN',
                'regio': 'Lengan', 'jumlah_lesi': '1', **INVASIF, **KUNCI_TIMEOUT}
        data.update(tambahan)
        self.client.force_login(self.dpjp_b)
        return self.client.post(reverse('pasien:tindakan_bedah_simpan', args=[self.visit_b.pk]),
                                data, follow=True)

    def test_consent_tersimpan_beserta_waktu_bila_dicentang(self):
        t = self.catat(informed_consent=True, **INVASIF)
        t.refresh_from_db()
        self.assertTrue(t.informed_consent)
        self.assertIsNotNone(t.informed_consent_at)

    def test_invasif_tanpa_consent_ditolak_di_layanan(self):
        for tambahan in ({'informed_consent': False}, {}):
            with self.subTest(tambahan):
                data = self.data(**INVASIF)
                data.pop('informed_consent')
                data.update(tambahan)
                from pasien.services import tindakan_poli
                with self.assertRaises(ValidationError) as ctx:
                    tindakan_poli.catat_tindakan(self.visit_b, self.dpjp_b, data)
                self.assertIn('informed_consent', ctx.exception.message_dict)
                self.assertEqual(TindakanBedahPoli.objects.count(), 0)

    def test_invasif_tanpa_centang_ditolak_di_form_dan_post_langsung(self):
        res = self.post_simpan()
        self.assertContains(res, 'Informed consent wajib untuk tindakan invasif.')
        self.assertEqual(TindakanBedahPoli.objects.count(), 0)

    def test_non_invasif_tanpa_consent_tetap_tersimpan(self):
        t = self.catat(informed_consent=False, **NON_INVASIF)
        self.assertFalse(t.informed_consent)
        self.assertIsNone(t.informed_consent_at)

    def test_checkbox_form_dibaca_view(self):
        self.post_simpan(informed_consent='on')
        t = TindakanBedahPoli.objects.get()
        self.assertTrue(t.informed_consent)
        self.assertIsNotNone(t.informed_consent_at)

    def test_tes_lama_yang_membuat_tindakan_invasif_memakai_consent(self):
        self.assertIs(self.data()['informed_consent'], True)


class PengumpanIndikatorBedahTest(TindakanBase):
    def setUp(self):
        super().setUp()
        call_command('seed_indikator_unit_bedah', stdout=StringIO())
        self.now = timezone.now()
        self.urut = 0

    def kunjungan(self, service_line='RAJAL_BEDAH', unit=None):
        self.urut += 1
        visit = KunjunganPasien.objects.create(
            pasien=self.patient_b, no_kunjungan=f'QA-IND-{self.urut}', jenis_kunjungan='RAJAL',
            tanggal_masuk=self.now, unit_kerja=unit or self.unit_b, poliklinik='POLI_BEDAH',
            registrasi_selesai_at=self.now)
        IgdAssessmentWorkflow.objects.create(
            kunjungan=visit, origin_unit=visit.unit_kerja, service_line=service_line, status='FINAL')
        return visit

    def cppt(self, visit, menit=10, status='SIGNED', due=None):
        return CPPT.objects.create(
            kunjungan=visit, profesi='DOKTER', nama_ppa='DPJP', tanggal=self.now + timedelta(minutes=menit),
            subjektif='S', objektif='O', asesmen='A', plan='P', status=status,
            verifikasi_due_at=due if due is not None else self.now + timedelta(hours=24))

    def selesaikan(self, menit, **kw):
        visit = self.kunjungan(**kw)
        self.cppt(visit, menit)
        return visit

    def verifikasi(self, note, performed_at):
        revisi = CpptRevision.objects.create(
            note=note, version=note.version, snapshot={}, digest='d' * 64, author=self.dpjp_b)
        ver = VerifikasiCppt.objects.create(
            revision=revisi, verifier=self.dpjp_b, verifier_name='DPJP',
            assignment=PenugasanDpjpEpisode.objects.first(), digest=revisi.digest,
            request_id=uuid.uuid4())
        VerifikasiCppt.objects.filter(pk=ver.pk).update(performed_at=performed_at)

    def tindakan(self, visit, invasif, consent):
        master = TindakanPoliMaster.objects.get(kode=INVASIF['master_kode'])
        return TindakanBedahPoli.objects.create(
            kunjungan=visit, permintaan_id=uuid.uuid4(), master=master, pelaksana='DPJP',
            invasif=invasif, informed_consent=consent, dicatat_oleh=self.dpjp_b,
            **({k: True for k in ('timeout_pasien', 'timeout_tindakan', 'timeout_sisi', 'timeout_alat')}
               | {'timeout_at': self.now} if invasif else {}))

    def rec(self, kode):
        return CatatanIndikator.objects.get(
            indikator__kode_indikator=kode, bulan=self.now.month, tahun=self.now.year)

    def hitung(self, visit):
        return _record_unit_indicators(visit, self.now)

    def test_waktu_tunggu_rerata_menit(self):
        self.selesaikan(30)
        visit = self.selesaikan(50)
        hasil = self.hitung(visit)
        rec = self.rec('IMU-POLBED-02')
        self.assertEqual((rec.nilai_numerator, rec.nilai_denominator), (Decimal('80'), Decimal('2')))
        self.assertEqual(rec.nilai_capaian, Decimal('40'))
        self.assertEqual(hasil['IMU-POLBED-02'], rec.pk)

    def test_kunjungan_tanpa_cppt_signed_tidak_dihitung(self):
        self.selesaikan(30)
        tanpa = self.kunjungan()
        self.cppt(tanpa, 5, status='DRAFT')
        visit = self.selesaikan(50)
        self.hitung(visit)
        self.assertEqual(self.rec('IMU-POLBED-02').nilai_denominator, Decimal('2'))

    def test_consent_tindakan_invasif_satu_dari_dua(self):
        visit = self.selesaikan(10)
        self.tindakan(visit, True, True)
        self.tindakan(visit, True, False)
        self.hitung(visit)
        rec = self.rec('IMU-POLBED-04')
        self.assertEqual((rec.nilai_numerator, rec.nilai_denominator), (1, 2))
        self.assertEqual(rec.nilai_capaian, Decimal('50'))
        self.assertIn('sebelum tindakan', rec.catatan)

    def test_tindakan_non_invasif_tidak_masuk_penyebut(self):
        visit = self.selesaikan(10)
        self.tindakan(visit, True, True)
        self.tindakan(visit, False, False)
        self.hitung(visit)
        rec = self.rec('IMU-POLBED-04')
        self.assertEqual((rec.nilai_numerator, rec.nilai_denominator), (1, 1))

    def test_cppt_terverifikasi_dalam_24_jam(self):
        visit = self.kunjungan()
        tepat = self.cppt(visit, 1)
        telat = self.cppt(visit, 2)
        self.cppt(visit, 3)
        self.cppt(visit, 4, status='DRAFT')
        self.verifikasi(tepat, self.now + timedelta(hours=1))
        self.verifikasi(telat, self.now + timedelta(hours=30))
        self.hitung(visit)
        rec = self.rec('IMU-POLBED-05')
        self.assertEqual((rec.nilai_numerator, rec.nilai_denominator), (1, 3))

    def test_catatan_sesudah_alur_poli_final_tidak_ikut(self):
        visit = self.selesaikan(10)
        IgdAssessmentWorkflow.objects.filter(kunjungan=visit).update(
            finalized_at=self.now + timedelta(hours=1))
        self.cppt(visit, 180)  # catatan bangsal sesudah pasien dipindahkan ke rawat inap
        self.hitung(visit)
        self.assertEqual(self.rec('IMU-POLBED-05').nilai_denominator, Decimal('1'))

    def test_dihitung_ulang_bukan_ditambah(self):
        visit = self.selesaikan(30)
        self.tindakan(visit, True, True)
        self.hitung(visit)
        self.hitung(visit)
        self.assertEqual(CatatanIndikator.objects.filter(indikator__kode_indikator__startswith='IMU-POLBED').count(), 3)
        self.assertEqual(self.rec('IMU-POLBED-02').nilai_denominator, Decimal('1'))
        self.assertEqual(self.rec('IMU-POLBED-04').nilai_denominator, Decimal('1'))
        self.assertEqual(self.rec('IMU-POLBED-05').nilai_denominator, Decimal('1'))

    def test_indikator_manual_tidak_diumpan(self):
        visit = self.selesaikan(30)
        hasil = self.hitung(visit)
        self.assertEqual(set(hasil), {'IMU-POLBED-02', 'IMU-POLBED-05'})
        for nomor in ('01', '03', '04', '06', '07', '08'):
            self.assertFalse(CatatanIndikator.objects.filter(
                indikator__kode_indikator=f'IMU-POLBED-{nomor}').exists(), nomor)

    def test_tanpa_seed_dilewati_dan_hasil_kosong(self):
        from akreditasi.risiko_models import IndikatorMutu
        CatatanIndikator.objects.all().delete()
        IndikatorMutu.objects.filter(kode_indikator__startswith='IMU-POLBED').delete()
        visit = self.selesaikan(30)
        self.assertEqual(self.hitung(visit), {})
        self.assertFalse(CatatanIndikator.objects.exists())

    def test_jantung_tidak_berubah(self):
        jantung = KunjunganPasien.objects.create(
            pasien=self.patient, no_kunjungan='QA-IND-J1', jenis_kunjungan='RAJAL',
            tanggal_masuk=self.now, unit_kerja=self.unit, poliklinik='POLI-JANTUNG',
            registrasi_selesai_at=self.now)
        IgdAssessmentWorkflow.objects.create(
            kunjungan=jantung, origin_unit=self.unit, service_line='RAJAL_JANTUNG', status='FINAL')
        self.cppt(jantung, 10)
        self.selesaikan(30)
        from akreditasi.risiko_models import IndikatorMutu
        IndikatorMutu.objects.create(
            kode_indikator='IMU-POLJAN-01', nama_indikator='Waktu tunggu Jantung', jenis='IMU',
            dimensi_mutu='TEPAT_WAKTU', numerator='n', denominator='d', satuan='%',
            tipe_pengukuran='persen', faktor_pengali=100, target_nilai=Decimal('80.00'))
        hasil = self.hitung(jantung)
        self.assertEqual(set(hasil), {'IMU-POLJAN-01'})
        rec = self.rec('IMU-POLJAN-01')
        self.assertEqual((rec.nilai_numerator, rec.nilai_denominator), (1, 1))
        self.assertFalse(CatatanIndikator.objects.filter(
            indikator__kode_indikator__startswith='IMU-POLBED').exists())
