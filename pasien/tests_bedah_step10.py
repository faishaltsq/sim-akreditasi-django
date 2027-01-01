"""Task 6.1: Poli Bedah Langkah 10, kondisi akhir, TTV akhir, disposisi, insiden mutu, dan finalisasi."""
import json
import uuid
from datetime import timedelta

from django.core.exceptions import PermissionDenied
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone

from akreditasi.risiko_models import InsidenKeselamatan
from pasien.models import DischargeRecord, IgdAssessmentRevision, IgdAssessmentWorkflow
from pasien.services import bedah_klinis, bedah_penutupan, poli_bedah_alur
from pasien.services.igd_actions import perform_action
from pasien.services.igd_assessment_workflow import WorkflowConflict, WorkflowValidation, save_step
from pasien.services.poli_completeness import data_wajib_kurang
from pasien.tests_bedah_step12 import BedahFixture
from pasien.tests_poli_workflow import TEST_STORAGES
from pasien.workflow_schemas import RAJAL_BEDAH_STEPS

BEDAH = 'RAJAL_BEDAH'

KONDISI_DOKUMEN = ('STABIL_MEMBAIK', 'TETAP_PEMANTAUAN', 'MEMBURUK_IGD')
RESPONS_DOKUMEN = ('BAIK_SELESAI', 'CUKUP_BAIK_DIJADWALKAN', 'PERLU_INTERVENSI')
DISPOSISI_DOKUMEN = ('PULANG', 'RAWAT_INAP', 'BOOKING_OPERASI', 'RUJUK_ANTAR_POLI', 'RUJUK_KELUAR')
INSIDEN_DOKUMEN = ('TIDAK_ADA', 'KNC', 'KTD_SENTINEL', 'PENUNDAAN_OPERASI')

TTV_AKHIR = {
    'ttv_pulang_sistole': 122, 'ttv_pulang_diastole': 78, 'ttv_pulang_nadi': 76,
    'ttv_pulang_rr': 18, 'ttv_pulang_suhu': 36.5, 'ttv_pulang_spo2': 99,
}
LANGKAH10 = {
    'kondisi_akhir_bedah': 'STABIL_MEMBAIK', 'respons_tindakan_bedah': 'BAIK_SELESAI',
    'stabil_disposisi_bedah': 'YA', **TTV_AKHIR,
    'disposisi_bedah': 'PULANG', 'insiden_mutu_bedah': 'TIDAK_ADA',
}


class Langkah10Bedah(BedahFixture):
    def versi(self):
        wf = IgdAssessmentWorkflow.objects.filter(kunjungan=self.visit_b).first()
        return wf.version if wf else 0

    def simpan(self, langkah, payload, user=None, visit=None):
        visit = visit or self.visit_b
        wf = IgdAssessmentWorkflow.objects.filter(kunjungan=visit).first()
        return save_step(visit.pk, user or self.dpjp_b, langkah, payload, wf.version if wf else 0,
                         service_line=BEDAH)

    def simpan10(self, payload, user=None):
        return self.simpan(10, payload, user)

    def galat10(self, payload):
        with self.assertRaises(WorkflowValidation) as ctx:
            self.simpan10(payload)
        return ctx.exception.errors

    def isi_langkah_1_sampai_9(self, *, klasifikasi='KONSERVATIF', rencana='RAJAL_KONTROL_LUKA'):
        self.simpan(2, {'alur_awal_bedah': 'LANJUT_POLI'}, self.nurse_b)
        self.simpan(3, {'anamnesis_rps': 'Benjolan perut kanan bawah.',
                        'alergi_status_bedah': 'TIDAK_ADA'}, self.nurse_b)
        self.simpan(4, {'ttv_sistole': 120, 'ttv_diastole': 80, 'ttv_nadi': 80, 'ttv_rr': 18,
                        'ttv_suhu': 36.6, 'ttv_spo2': 98}, self.nurse_b)
        self.simpan(5, {'risiko_jatuh_bedah': 'RENDAH', 'skrining_gizi_bedah': 'TIDAK_BERISIKO'},
                    self.nurse_b)
        self.simpan(6, {'keadaan_umum_bedah': 'CM_BAIK', 'lokalis_look': 'TIDAK_ADA'}, self.nurse_b)
        self.simpan(7, {'penunjang_catatan': 'USG abdomen.'}, self.nurse_b)
        langkah8 = {'diagnosa_utama': 'Hernia inguinalis', 'lateralitas_diagnosis': 'KANAN',
                    'status_kepastian_diagnosis': 'DIAGNOSIS_KERJA',
                    'klasifikasi_urgensi_bedah': klasifikasi}
        if klasifikasi in ('OPERASI_ELEKTIF', 'OPERASI_CITO'):
            langkah8['indikasi_klasifikasi'] = 'Indikasi klinis uji.'
        self.simpan(8, langkah8)
        self.simpan(9, {'cppt_ringkas': 'Edukasi luka.', 'rencana_tindak_lanjut_bedah': rencana})

    def aksi(self, operasi, fields=None, user=None):
        fields = dict(fields or {})
        if operasi == 'sign':
            # Layar selalu mengirim penanda catatan asuhan; tanpa itu tanda tangan ditolak.
            fields.setdefault('asuhan', bedah_penutupan.penanda_asuhan(self.visit_b))
        return perform_action(self.visit_b.pk, user or self.dpjp_b, operasi, fields,
                              self.versi(), str(uuid.uuid4()), service_line=BEDAH)

    def finalkan(self, user=None):
        self.aksi('sign', {'section': 'MEDIS'}, user)
        return self.aksi('finalize', {'resume': 'Kontrol pasca-operasi.'}, user)


class SkemaLangkah10BedahTest(Langkah10Bedah):
    def spec(self):
        return {f.name: f for f in RAJAL_BEDAH_STEPS[10].fields}

    def test_pilihan_mengikuti_dokumen(self):
        spec = self.spec()
        self.assertEqual(spec['kondisi_akhir_bedah'].choices, KONDISI_DOKUMEN)
        self.assertEqual(spec['respons_tindakan_bedah'].choices, RESPONS_DOKUMEN)
        self.assertEqual(spec['disposisi_bedah'].choices, DISPOSISI_DOKUMEN)
        self.assertEqual(spec['insiden_mutu_bedah'].choices, INSIDEN_DOKUMEN)

    def test_enam_parameter_ttv_akhir_ada(self):
        spec = self.spec()
        for nama in TTV_AKHIR:
            self.assertEqual(spec[nama].kind, 'number', nama)

    def test_toggle_stabil_ada(self):
        self.assertEqual(self.spec()['stabil_disposisi_bedah'].choices, ('YA', 'BELUM'))

    def test_langkah_10_bedah_tidak_memakai_pilihan_jantung(self):
        nama = set(self.spec())
        for jantung in ('kondisi_akhir_rajal', 'disposisi', 'insiden_keselamatan',
                        'disposisi_tindakan', 'respons_terapi'):
            self.assertNotIn(jantung, nama)

    def test_langkah_10_tersimpan_dan_terbaca(self):
        wf = self.simpan10(LANGKAH10)
        self.assertEqual(wf.draft_payload['10']['disposisi_bedah'], 'PULANG')
        self.assertEqual(wf.draft_payload['10']['ttv_pulang_rr'], 18)

    def test_perawat_tidak_mengisi_disposisi_langkah_10(self):
        with self.assertRaises(PermissionDenied):
            self.simpan10(LANGKAH10, user=self.nurse_b)
        wf = self.simpan10({'ttv_pulang_nadi': 80}, user=self.nurse_b)
        self.assertEqual(wf.draft_payload['10'], {'ttv_pulang_nadi': 80})


class TtvAkhirTest(Langkah10Bedah):
    def test_rr_suhu_spo2_wajib_untuk_final(self):
        self.simpan10({'ttv_pulang_sistole': 120, 'ttv_pulang_diastole': 80, 'ttv_pulang_nadi': 70})
        kurang = [label for nomor, label in data_wajib_kurang(
            IgdAssessmentWorkflow.objects.get(kunjungan=self.visit_b)) if nomor == 10]
        for kata in ('Laju napas', 'Suhu', 'Saturasi'):
            self.assertTrue(any(kata in label for label in kurang), (kata, kurang))

    def test_nilai_di_luar_ambang_hanya_peringatan_tidak_memblokir(self):
        wf = self.simpan10({**LANGKAH10, 'ttv_pulang_nadi': 140, 'ttv_pulang_spo2': 85,
                            'ttv_pulang_suhu': 39.2})
        self.assertEqual(wf.draft_payload['10']['ttv_pulang_spo2'], 85)
        kode = {a['code'] for a in bedah_klinis.alert_ttv_akhir(wf.draft_payload['10'])}
        self.assertTrue({'TAKIKARDIA', 'HIPOKSIA', 'SUHU_ABNORMAL'} <= kode, kode)

    def test_nilai_normal_tanpa_peringatan(self):
        self.assertEqual(bedah_klinis.alert_ttv_akhir(LANGKAH10), [])

    def test_ambang_krisis_dan_hipotensi_memakai_tabel_yang_ada(self):
        kode = {a['code'] for a in bedah_klinis.alert_ttv_akhir(
            {**LANGKAH10, 'ttv_pulang_sistole': 85, 'ttv_pulang_diastole': 50})}
        self.assertIn('HIPOTENSI', kode)

    def test_peringatan_tampil_di_layar_langkah_10(self):
        self.simpan10({**LANGKAH10, 'ttv_pulang_spo2': 85})
        self.client.force_login(self.dpjp_b)
        with override_settings(STORAGES=TEST_STORAGES):
            res = self.client.get(reverse('pasien:poli_workflow', args=[self.visit_b.pk]),
                                  {'step': 10})
        self.assertContains(res, 'Hipoksia')
        self.assertContains(res, 'Peringatan TTV akhir')

    def test_angka_mustahil_ditolak_oleh_rentang_isian(self):
        self.assertIn('ttv_pulang_spo2', self.galat10({**LANGKAH10, 'ttv_pulang_spo2': 140}))


class DisposisiBedahTest(Langkah10Bedah):
    def test_rujuk_antar_poli_menuntut_tujuan_dan_alasan(self):
        self.isi_langkah_1_sampai_9(rencana='KONSUL_INTERNAL')
        galat = self.galat10({**LANGKAH10, 'disposisi_bedah': 'RUJUK_ANTAR_POLI'})
        self.assertIn('disposisi_poli', galat)
        self.assertIn('disposisi_alasan', galat)

    def test_rujuk_keluar_menuntut_rs_alasan_dan_stabilisasi(self):
        self.isi_langkah_1_sampai_9(rencana='RUJUK_EKSTERNAL')
        galat = self.galat10({**LANGKAH10, 'disposisi_bedah': 'RUJUK_KELUAR'})
        for nama in ('disposisi_rs_tujuan', 'disposisi_alasan', 'disposisi_stabilisasi'):
            self.assertIn(nama, galat)

    def test_poli_bedah_bukan_tujuan_rujuk_antar_poli(self):
        self.isi_langkah_1_sampai_9(rencana='KONSUL_INTERNAL')
        galat = self.galat10({**LANGKAH10, 'disposisi_bedah': 'RUJUK_ANTAR_POLI',
                              'disposisi_poli': 'POLI_BEDAH', 'disposisi_alasan': 'Konsul.'})
        self.assertIn('disposisi_poli', galat)

    def test_pulang_ditolak_bila_rencana_rawat_inap(self):
        self.isi_langkah_1_sampai_9(klasifikasi='OPERASI_CITO', rencana='RAWAT_INAP_PREOP')
        galat = self.galat10({**LANGKAH10, 'disposisi_bedah': 'PULANG'})
        self.assertIn('disposisi_bedah', galat)

    def test_booking_operasi_ditolak_bila_klasifikasi_bukan_elektif(self):
        self.isi_langkah_1_sampai_9()
        galat = self.galat10({**LANGKAH10, 'disposisi_bedah': 'BOOKING_OPERASI'})
        self.assertIn('disposisi_bedah', galat)

    def test_booking_operasi_sah_untuk_elektif(self):
        self.isi_langkah_1_sampai_9(klasifikasi='OPERASI_ELEKTIF', rencana='ELEKTIF_BOOKING_IBS')
        wf = self.simpan10({**LANGKAH10, 'disposisi_bedah': 'BOOKING_OPERASI'})
        self.assertEqual(wf.draft_payload['10']['disposisi_bedah'], 'BOOKING_OPERASI')

    def test_rawat_inap_sah_untuk_cito(self):
        self.isi_langkah_1_sampai_9(klasifikasi='OPERASI_CITO', rencana='OPERASI_CITO')
        self.simpan10({**LANGKAH10, 'disposisi_bedah': 'RAWAT_INAP',
                       'kondisi_akhir_bedah': 'TETAP_PEMANTAUAN'})

    def test_memburuk_membuka_rawat_inap_dan_rujuk_keluar_walau_rencana_kontrol(self):
        self.isi_langkah_1_sampai_9()
        self.simpan10({**LANGKAH10, 'kondisi_akhir_bedah': 'MEMBURUK_IGD',
                       'disposisi_bedah': 'RAWAT_INAP'})

    def test_tanpa_klasifikasi_dan_rencana_pulang_sah(self):
        self.simpan10(LANGKAH10)

    def test_fungsi_murni_matriks_konsistensi(self):
        boleh = poli_bedah_alur.disposisi_diizinkan
        self.assertEqual(boleh(None, 'RAJAL_KONTROL_LUKA', 'STABIL_MEMBAIK'), {'PULANG'})
        self.assertEqual(boleh('OPERASI_ELEKTIF', 'ELEKTIF_BOOKING_IBS', 'STABIL_MEMBAIK'),
                         {'BOOKING_OPERASI'})
        self.assertEqual(boleh('OPERASI_CITO', 'OPERASI_CITO', 'STABIL_MEMBAIK'), {'RAWAT_INAP'})
        self.assertEqual(boleh('OPERASI_ELEKTIF', 'RUJUK_EKSTERNAL', 'MEMBURUK_IGD'),
                         {'RUJUK_KELUAR', 'RAWAT_INAP'})


class InsidenMutuBedahTest(Langkah10Bedah):
    def test_insiden_selain_tidak_ada_menuntut_kronologi_dan_tindak_lanjut(self):
        for kode in ('KNC', 'KTD_SENTINEL', 'PENUNDAAN_OPERASI'):
            galat = self.galat10({**LANGKAH10, 'insiden_mutu_bedah': kode})
            self.assertIn('insiden_kronologi_bedah', galat, kode)
            self.assertIn('insiden_tindak_lanjut_bedah', galat, kode)

    def test_tidak_ada_insiden_menolak_kronologi(self):
        galat = self.galat10({**LANGKAH10, 'insiden_kronologi_bedah': 'Ada kejadian.'})
        self.assertIn('insiden_kronologi_bedah', galat)

    def test_insiden_lengkap_tersimpan(self):
        wf = self.simpan10({**LANGKAH10, 'insiden_mutu_bedah': 'KNC',
                            'insiden_kronologi_bedah': 'Label spesimen tertukar, terdeteksi di meja.',
                            'insiden_tindak_lanjut_bedah': 'Label diganti, petugas dibriefing.'})
        self.assertEqual(wf.draft_payload['10']['insiden_mutu_bedah'], 'KNC')

    def test_finalisasi_menghubungkan_insiden_ke_modul_insiden(self):
        self.isi_langkah_1_sampai_9()
        self.simpan10({**LANGKAH10, 'insiden_mutu_bedah': 'KNC',
                       'insiden_kronologi_bedah': 'Salah label spesimen, terdeteksi sebelum kirim.',
                       'insiden_tindak_lanjut_bedah': 'Label diperbaiki.'})
        self.finalkan()
        baris = InsidenKeselamatan.objects.get(kunjungan=self.visit_b)
        self.assertEqual(baris.jenis_insiden, 'KNC')
        self.assertIn('Salah label spesimen', baris.deskripsi_kejadian)
        self.assertIn('Label diperbaiki', baris.tindakan_segera)
        self.assertIn('Poli Spesialis Bedah', baris.lokasi_kejadian)
        self.assertEqual(baris.unit_id, self.unit_b.pk)

    def test_penundaan_operasi_tercatat_tanpa_cedera(self):
        self.isi_langkah_1_sampai_9()
        self.simpan10({**LANGKAH10, 'insiden_mutu_bedah': 'PENUNDAAN_OPERASI',
                       'insiden_kronologi_bedah': 'Operasi diundur karena puasa tidak terpenuhi.',
                       'insiden_tindak_lanjut_bedah': 'Dijadwalkan ulang.'})
        self.finalkan()
        baris = InsidenKeselamatan.objects.get(kunjungan=self.visit_b)
        self.assertEqual(baris.tingkat_keparahan, 'TIDAK_CEDERA')

    def test_tanpa_insiden_tidak_ada_baris(self):
        self.isi_langkah_1_sampai_9()
        self.simpan10(LANGKAH10)
        self.finalkan()
        self.assertFalse(InsidenKeselamatan.objects.filter(kunjungan=self.visit_b).exists())


class FinalisasiBedahTest(Langkah10Bedah):
    def test_final_menutup_episode_dan_mengunci_draf(self):
        self.isi_langkah_1_sampai_9()
        self.simpan10(LANGKAH10)
        hasil = self.finalkan()
        self.assertEqual(hasil['disposition'], 'PULANG')
        wf = IgdAssessmentWorkflow.objects.get(kunjungan=self.visit_b)
        self.assertEqual(wf.status, 'FINAL')
        self.visit_b.refresh_from_db()
        self.assertEqual(self.visit_b.status, 'PULANG')
        self.assertEqual(DischargeRecord.objects.get(kunjungan=self.visit_b).kondisi_pulang, 'MEMBAIK')
        with self.assertRaises(WorkflowConflict):
            self.simpan10({'ttv_pulang_nadi': 70})

    def test_final_ditolak_bila_ttv_akhir_belum_lengkap(self):
        self.isi_langkah_1_sampai_9()
        self.simpan10({k: v for k, v in LANGKAH10.items()
                       if k not in ('ttv_pulang_rr', 'ttv_pulang_suhu', 'ttv_pulang_spo2')})
        with self.assertRaises(WorkflowValidation) as ctx:
            self.aksi('sign', {'section': 'MEDIS'})
        self.assertIn('data_wajib', ctx.exception.errors)

    def test_final_ditolak_tanpa_disposisi(self):
        self.isi_langkah_1_sampai_9()
        self.simpan10({k: v for k, v in LANGKAH10.items() if k != 'disposisi_bedah'})
        with self.assertRaises(WorkflowValidation):
            self.finalkan()

    def test_hanya_dpjp_menandatangani_dan_memfinalkan(self):
        self.isi_langkah_1_sampai_9()
        self.simpan10(LANGKAH10)
        with self.assertRaises(PermissionDenied):
            self.aksi('sign', {'section': 'MEDIS'}, user=self.nurse_b)
        with self.assertRaises(PermissionDenied):
            self.aksi('finalize', {'resume': 'Resume.'}, user=self.nurse_b)

    def test_final_tanpa_tanda_tangan_ditolak(self):
        self.isi_langkah_1_sampai_9()
        self.simpan10(LANGKAH10)
        with self.assertRaises(WorkflowValidation):
            self.aksi('finalize', {'resume': 'Resume.'})

    def test_addendum_wajib_alasan_dan_tidak_menimpa_revisi_asli(self):
        self.isi_langkah_1_sampai_9()
        self.simpan10(LANGKAH10)
        self.finalkan()
        wf = IgdAssessmentWorkflow.objects.get(kunjungan=self.visit_b)
        asli = IgdAssessmentRevision.objects.get(workflow=wf, revision=1)
        isi = json.dumps(asli.snapshot, sort_keys=True, default=str)
        with self.assertRaises(WorkflowValidation):
            self.aksi('addendum', {'section': 'MEDIS', 'reason': '', 'text': 'Koreksi.'})
        self.aksi('addendum', {'section': 'MEDIS', 'reason': 'Koreksi alamat pasien.',
                               'text': 'Alamat benar: Jl. Merdeka 1.'})
        asli.refresh_from_db()
        self.assertEqual(json.dumps(asli.snapshot, sort_keys=True, default=str), isi)
        kedua = IgdAssessmentRevision.objects.get(workflow=wf, revision=2)
        self.assertEqual(kedua.snapshot['addenda'][0]['author_id'], self.dpjp_b.pk)

    def test_addendum_bukan_oleh_perawat(self):
        self.isi_langkah_1_sampai_9()
        self.simpan10(LANGKAH10)
        self.finalkan()
        with self.assertRaises(PermissionDenied):
            self.aksi('addendum', {'section': 'MEDIS', 'reason': 'Koreksi alamat pasien.',
                                   'text': 'x'}, user=self.nurse_b)

    def test_booking_operasi_menuntut_jadwal_aktif_lalu_menutup_sebagai_pulang_terjadwal(self):
        self.isi_langkah_1_sampai_9(klasifikasi='OPERASI_ELEKTIF', rencana='ELEKTIF_BOOKING_IBS')
        self.simpan10({**LANGKAH10, 'disposisi_bedah': 'BOOKING_OPERASI',
                       'respons_tindakan_bedah': 'CUKUP_BAIK_DIJADWALKAN'})
        with self.assertRaises(WorkflowValidation) as ctx:
            self.finalkan()
        self.assertIn('finalisasi', ctx.exception.errors)
        tanggal = timezone.localdate() + timedelta(days=5)
        self._jadwal(tanggal)
        hasil = self.finalkan()
        self.assertEqual(hasil['disposition'], 'TINDAKAN_ELEKTIF')
        self.visit_b.refresh_from_db()
        self.assertEqual(self.visit_b.status, 'PULANG')
        rekam = DischargeRecord.objects.get(kunjungan=self.visit_b)
        self.assertEqual(rekam.jadwal_kontrol, tanggal)
        self.assertIn('Herniorafi', rekam.resume_medis)

    def _jadwal(self, tanggal):
        from pasien.services import ibs
        from pasien.tests_ibs_models import data_jadwal
        return ibs.buat_jadwal(self.visit_b, self.dpjp_b, data_jadwal(tanggal_operasi=tanggal))

    def test_rujuk_keluar_menutup_sebagai_rujuk(self):
        self.isi_langkah_1_sampai_9(rencana='RUJUK_EKSTERNAL')
        self.simpan10({**LANGKAH10, 'disposisi_bedah': 'RUJUK_KELUAR',
                       'disposisi_rs_tujuan': 'RS Rujukan Contoh',
                       'disposisi_alasan': 'Butuh fasilitas ICU.',
                       'disposisi_stabilisasi': 'Hemodinamik stabil, akses IV terpasang.'})
        hasil = self.finalkan()
        self.assertEqual(hasil['disposition'], 'RUJUK_KELUAR')
        self.visit_b.refresh_from_db()
        self.assertEqual(self.visit_b.status, 'RUJUK')
        self.assertEqual(self.visit_b.sisrute_rs_tujuan, 'RS Rujukan Contoh')

    def test_tidak_ada_bukti_ep_jantung_pada_kunjungan_bedah(self):
        self.isi_langkah_1_sampai_9()
        self.simpan10(LANGKAH10)
        self.finalkan()
        from pasien.models import KorelasiEpAsesmen
        for baris in KorelasiEpAsesmen.objects.filter(kunjungan=self.visit_b):
            self.assertNotIn('POLI-JANTUNG', baris.catatan)

    def test_snapshot_final_memuat_cabang_kanonik(self):
        self.isi_langkah_1_sampai_9()
        self.simpan10(LANGKAH10)
        self.finalkan()
        wf = IgdAssessmentWorkflow.objects.get(kunjungan=self.visit_b)
        snap = IgdAssessmentRevision.objects.get(workflow=wf, revision=1).snapshot
        self.assertEqual(snap['disposition']['branch'], 'PULANG')


@override_settings(STORAGES=TEST_STORAGES)
class LayarLangkah10BedahTest(Langkah10Bedah):
    def buka(self, user=None):
        self.client.force_login(user or self.dpjp_b)
        return self.client.get(reverse('pasien:poli_workflow', args=[self.visit_b.pk]), {'step': 10})

    def test_layar_memuat_isian_bedah_dan_bukan_teks_jantung(self):
        res = self.buka()
        self.assertContains(res, 'Kondisi akhir')
        self.assertContains(res, 'Booking Jadwal Operasi Elektif')
        self.assertContains(res, 'Keluhan akut teratasi')
        self.assertNotContains(res, 'Cath Lab')
        self.assertNotContains(res, 'ICCU')
        self.assertNotContains(res, 'jantung')

    def test_layar_jantung_tetap_memuat_cabang_jantung(self):
        self.client.force_login(self.dpjp_user)
        res = self.client.get(reverse('pasien:poli_workflow', args=[self.visit.pk]), {'step': 10})
        self.assertContains(res, 'Cath Lab')
