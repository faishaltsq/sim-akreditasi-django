"""Langkah 9 Poli Bedah Lapis 2 (CPPT per profesi) dan Lapis 3 (tindakan, tagihan, panel kanan, unggahan)."""
import hashlib
import json
import shutil
import tempfile
import uuid
from datetime import timedelta
from decimal import Decimal
from io import BytesIO
from unittest import mock

from django.core.exceptions import PermissionDenied, ValidationError
from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone
from PIL import Image
from pypdf import PdfReader
from reportlab.pdfgen import canvas as pdf_canvas

from akreditasi.models import Category, EvidenceFile, EvidenceReq, Framework, StandardItem
from klinis.models import LayananProfesional, PemetaanKewenanganLayanan
from pasien.models import (
    CPPT, CpptRevision, DiagnosisKunjungan, IgdAssessmentWorkflow, LampiranAsesmen, OrderPenunjang,
    TindakanAsesmen,
)
from pasien.services import asuhan_ppa, lampiran_gabungan, tindakan_poli
from pasien.services.cppt_isian_awal import isian_awal
from pasien.services.igd_assessment_workflow import WorkflowConflict
from pasien.services.professional_cppt import _writable
from pasien.tests_bedah_asuhan import Master3S
from pasien.tests_bedah_asuhan_ppa import data_farmasi, data_gizi, data_perawat
from pasien.tests_poli_langkah9_f6 import PNG_DATA_URL
from pasien.tests_poli_workflow import TEST_STORAGES
from pasien.tests_tindakan_poli_master import TindakanBase
from pasien.tindakan_models import TindakanBedahPoli, TindakanPoliMaster
from sdm.models import (
    ClinicalActionCode, KatalogTindakan, KeputusanKredensial, MasterJenjangProfesi,
    MasterProfesiPegawai, Pegawai, PengajuanKredensial, PenugasanKlinis, PrivilegeSnapshot,
    RincianKewenangan,
)

BEDAH = 'RAJAL_BEDAH'
ADIME = ('asesmen_gizi', 'diagnosis_gizi', 'intervensi', 'monitoring', 'evaluasi')
SOAP = {'subjektif': 'Keluhan uji.', 'objektif': 'Temuan uji.', 'asesmen': 'Analisis uji.',
        'plan': 'Rencana uji.'}


def buat_png(warna=(200, 30, 30)):
    keluar = BytesIO()
    Image.new('RGB', (40, 30), warna).save(keluar, format='PNG')
    return keluar.getvalue()


def buat_pdf(teks='Halaman uji'):
    keluar = BytesIO()
    lembar = pdf_canvas.Canvas(keluar)
    lembar.drawString(40, 800, teks)
    lembar.showPage()
    lembar.save()
    return keluar.getvalue()


def beri_kewenangan(user, pemberi, *, keluarga, kode_profesi, format_catatan='SOAP', verifikasi=False):
    """Pegawai, SPK, dan pemetaan layanan supaya akun dapat menulis CPPT profesional."""
    hari = timezone.localdate()
    unit = user.profile.unit_kerja
    kunci = user.username
    profesi = MasterProfesiPegawai.objects.filter(code=kode_profesi).first() or (
        MasterProfesiPegawai.objects.create(
            code=kode_profesi, nama=f'Profesi {kode_profesi}', keluarga=keluarga,
            reviewed_by=pemberi, reviewed_at=timezone.now()))
    jenjang = MasterJenjangProfesi.objects.create(
        profesi=profesi, kode=f'J-{kunci}'[:30], nama='Jenjang uji',
        urutan=MasterJenjangProfesi.objects.filter(profesi=profesi).count() + 1)
    pegawai = Pegawai.objects.create(
        akun=user, nama_lengkap=f'Pegawai {kunci}', nomor_pegawai=f'PEG-{kunci}'[:50],
        kategori='PPA', profesi_master=profesi, jenjang_master=jenjang, data_origin='MANUAL')
    katalog = KatalogTindakan.objects.create(
        kode=f'K-{kunci}'[:30], nama=f'Asuhan {kunci}', jenjang=jenjang, tingkat_supervisi='M')
    ajuan = PengajuanKredensial.objects.create(employee=pegawai, unit_kerja=unit, status='DISETUJUI')
    keputusan = KeputusanKredensial.objects.create(pengajuan=ajuan, outcome='DISETUJUI', decided_by=pemberi)
    spk = PenugasanKlinis.objects.create(
        employee=pegawai, unit_kerja=unit, decision=keputusan, nomor_spk=f'SPK-{kunci}'[:50],
        berlaku_mulai=hari - timedelta(days=2), berlaku_sampai=hari + timedelta(days=30), issued_by=pemberi)
    RincianKewenangan.objects.create(
        pengajuan=ajuan, catalog_item=katalog, kewenangan='QA', status_spk='DISETUJUI_MANDIRI')
    for kode in ['professional_care'] + (['verify_cppt'] if verifikasi else []):
        aksi = ClinicalActionCode.objects.get_or_create(code=kode, defaults={'label': kode})[0]
        PrivilegeSnapshot.objects.create(
            pegawai=pegawai, unit_kerja=unit, action_code=aksi, valid_from=hari - timedelta(days=2),
            valid_until=hari + timedelta(days=30), source_decision=spk, granted_by=pemberi)
    kelompok = {'MEDIS': 'MEDICAL', 'KEPERAWATAN_KEBIDANAN': 'NURSING'}.get(keluarga, 'OTHER_PPA')
    layanan = LayananProfesional.objects.create(
        code=f'CPPT.{kunci}'[:30], name=f'CPPT {kunci}', group=kelompok, authority_kind='CLINICAL',
        note_format=format_catatan, source_version='uji-1', reviewed_by=pemberi,
        reviewed_at=timezone.now(), is_active=True)
    PemetaanKewenanganLayanan.objects.create(
        service=layanan, catalog_item=katalog, source_version='uji-1', reviewed_by=pemberi,
        reviewed_at=timezone.now(), is_active=True)
    return layanan


@override_settings(POLI_BEDAH_WORKFLOW_ENABLED=True, POLI_JANTUNG_WORKFLOW_ENABLED=True,
                   STORAGES=TEST_STORAGES)
class Lapis23Base(Master3S, TindakanBase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.buat_3s()
        cls.gizi_b = cls._account('gizi_l23', 'NUTRISIONIS', cls.unit_b)
        cls.kasir_b = cls._account('kasir_l23', 'PEREKAM_MEDIS', cls.unit_b)
        cls.dokter_lain_b = cls._account('dokter_lain_l23', 'DOKTER_SPESIALIS', cls.unit_b)

    def setUp(self):
        super().setUp()
        media = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, media, True)
        ganti = override_settings(MEDIA_ROOT=media)
        ganti.enable()
        self.addCleanup(ganti.disable)

    def wf(self):
        return IgdAssessmentWorkflow.objects.get(kunjungan=self.visit_b)

    def halaman(self, user=None, visit=None, **query):
        self.client.force_login(user or self.dpjp_b)
        res = self.client.get(reverse('pasien:poli_workflow', args=[(visit or self.visit_b).pk]),
                              {'step': 9, **query})
        self.assertEqual(res.status_code, 200)
        return res.content.decode()

    def asuhan(self):
        """Asuhan keperawatan, gizi, dan farmasi tersimpan lewat layanan Langkah 8."""
        perawat = data_perawat(siki=[{'kode': 'I.08238', 'jenis': 'OBSERVASI'},
                                     {'kode': 'I.08243', 'jenis': 'TERAPEUTIK'}])
        return (
            asuhan_ppa.simpan(self.visit_b, self.nurse_b, 'PERAWAT', perawat),
            asuhan_ppa.simpan(self.visit_b, self.gizi_b, 'GIZI', data_gizi(preskripsi='Diet TKTP',
                                                                          monitoring='Asupan harian')),
            asuhan_ppa.simpan(self.visit_b, self.apoteker_b, 'FARMASI', data_farmasi()),
        )

    def luka(self, user=None, **tambahan):
        """Tindakan tidak invasif tanpa persyaratan invasif."""
        data = dict(pelaksana='PERAWAT', timeout={}, informed_consent=False)
        data.update(tambahan)
        return self.catat(user=user or self.nurse_b, **data)


# ── Lapis 3: tindakan menurut klasifikasi ────────────────────────────────────

class BolehTindakanTest(Lapis23Base):
    def test_aturan_per_klasifikasi(self):
        luka = TindakanPoliMaster.objects.get(kode='perawatan-luka-sederhana')
        insisi = TindakanPoliMaster.objects.get(kode='insisi-drainase-abses')
        harapan = {'BEDAH_MINOR': (True, True), 'KONSERVATIF': (True, False),
                   'OPERASI_ELEKTIF': (True, False), 'OPERASI_CITO': (False, False),
                   None: (False, False)}
        for klasifikasi, (boleh_luka, boleh_insisi) in harapan.items():
            with self.subTest(klasifikasi):
                for master, boleh in ((luka, boleh_luka), (insisi, boleh_insisi)):
                    hasil, alasan = tindakan_poli.boleh_tindakan(klasifikasi, master)
                    self.assertEqual(hasil, boleh)
                    self.assertEqual(bool(alasan), not boleh)

    def test_perawat_mencatat_perawatan_luka_pada_kasus_konservatif(self):
        self.atur_langkah8('KONSERVATIF')
        tindakan = self.luka()
        self.assertEqual(tindakan.master.kode, 'perawatan-luka-sederhana')
        self.assertEqual(tindakan.dicatat_oleh, self.nurse_b)

    def test_insisi_pada_kasus_konservatif_ditolak(self):
        self.atur_langkah8('KONSERVATIF')
        with self.assertRaises(ValidationError) as ctx:
            self.catat(master_kode='insisi-drainase-abses', kode_icd9='86.04')
        self.assertIn('Bedah Minor', str(ctx.exception))
        self.assertEqual(TindakanBedahPoli.objects.count(), 0)

    def test_cito_menolak_semua_tindakan(self):
        self.atur_langkah8('OPERASI_CITO')
        with self.assertRaises(ValidationError):
            self.luka()
        self.assertEqual(TindakanBedahPoli.objects.count(), 0)

    def test_panel_selalu_tampil_dengan_sebabnya(self):
        for klasifikasi, sebab, formulir in (
                ('KONSERVATIF', 'hanya tindakan yang tidak invasif', True),
                ('OPERASI_CITO', 'Kasus operasi urgensi / cito', False)):
            with self.subTest(klasifikasi):
                self.atur_langkah8(klasifikasi)
                html = self.halaman()
                self.assertIn('data-poli-tindakan-bedah', html)
                self.assertIn(sebab, html)
                self.assertEqual('data-poli-tindakan-master="perawatan-luka-sederhana"' in html, formulir)
                self.assertNotIn('data-poli-tindakan-master="insisi-drainase-abses"', html)

    def test_panel_tampil_saat_klasifikasi_belum_ditetapkan(self):
        lain = self.pasien_lain('QA-L23-KOSONG')
        html = self.halaman(visit=lain)
        self.assertIn('data-poli-tindakan-bedah', html)
        self.assertIn('belum ditetapkan di Langkah 8', html)
        self.assertNotIn('data-poli-tindakan-master=', html)

    def test_panel_tindakan_gaya_jantung_tidak_ada_dan_jalurnya_ditolak(self):
        html = self.halaman()
        self.assertNotIn('matriks S9-L2-01', html)
        self.assertNotIn('data-add-url', html)
        self.client.force_login(self.dpjp_b)
        res = self.client.post(reverse('pasien:poli_tindakan_tambah', args=[self.visit_b.pk]),
                               {'kode': '86.04', 'pelaksana': 'DOKTER'})
        self.assertEqual(res.status_code, 400)
        self.assertIn('Tindakan poliklinik bedah', res.json()['error'])
        self.assertEqual(TindakanAsesmen.objects.filter(kunjungan=self.visit_b).count(), 0)


class TautanSikiTest(Lapis23Base):
    def test_tindakan_perawat_tertaut_ke_butir_siki_dan_masuk_isian_cppt(self):
        kep, _, _ = self.asuhan()
        tindakan = self.luka(siki=f'{kep.pk}:I.08243')
        self.assertEqual((tindakan.asuhan, tindakan.siki_kode, tindakan.siki_nama),
                         (kep, 'I.08243', 'Pemberian Analgesik'))
        plan = isian_awal(self.visit_b, self.wf(), 'PERAWAT')['plan']
        self.assertIn('Tindakan poli: Perawatan Luka Sederhana', plan)
        self.assertIn('SIKI I.08243 Pemberian Analgesik', plan)

    def test_butir_di_luar_asuhan_kunjungan_ditolak(self):
        kep, gizi, _ = self.asuhan()
        for nilai in (f'{kep.pk}:I.99999', f'{gizi.pk}:I.08238', '999999:I.08238', 'ngawur'):
            with self.subTest(nilai), self.assertRaises(ValidationError):
                self.luka(siki=nilai)
        self.assertEqual(TindakanBedahPoli.objects.count(), 0)

    def test_tindakan_dokter_tidak_ditautkan_ke_siki(self):
        kep, _, _ = self.asuhan()
        with self.assertRaises(ValidationError):
            self.luka(user=self.dpjp_b, pelaksana='DPJP', siki=f'{kep.pk}:I.08238')

    def test_formulir_menawarkan_butir_siki(self):
        kep, _, _ = self.asuhan()
        self.assertIn(f'value="{kep.pk}:I.08238"', self.halaman(self.nurse_b))


class TagihanBerjalanTest(Lapis23Base):
    def test_draft_berjalan_lalu_siap_bayar_setelah_final(self):
        self.luka()
        html = self.halaman()
        self.assertIn('data-poli-tagihan', html)
        self.assertIn('Draft / Berjalan', html)
        IgdAssessmentWorkflow.objects.filter(kunjungan=self.visit_b).update(status='FINAL')
        html = self.halaman()
        self.assertIn('Siap Bayar / Final', html)
        self.assertNotIn('Draft / Berjalan', html)

    def test_tindakan_tanpa_tarif_disebut_belum_ditetapkan(self):
        self.luka()
        tagihan = tindakan_poli.tagihan_berjalan(self.visit_b, self.wf())
        self.assertEqual(tagihan['status'], 'Draft / Berjalan')
        self.assertIn('Perawatan Luka Sederhana', tagihan['tanpa_tarif'])


# ── Lapis 2: CPPT ────────────────────────────────────────────────────────────

class CpptBase(Lapis23Base):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.layanan = {
            'dpjp': beri_kewenangan(cls.dpjp_b, cls.admin, keluarga='MEDIS', kode_profesi='QA-MEDIS',
                                    verifikasi=True),
            'perawat': beri_kewenangan(cls.nurse_b, cls.admin, keluarga='KEPERAWATAN_KEBIDANAN',
                                       kode_profesi='QA-KEP'),
            'gizi': beri_kewenangan(cls.gizi_b, cls.admin, keluarga='NAKES_LAIN', kode_profesi='NUTR',
                                    format_catatan='ADIME'),
            'lain': beri_kewenangan(cls.dokter_lain_b, cls.admin, keluarga='MEDIS',
                                    kode_profesi='QA-MEDIS2'),
        }

    def aksi_cppt(self, user, operasi, isi):
        self.client.force_login(user)
        workflow = IgdAssessmentWorkflow.objects.filter(kunjungan=self.visit_b).first()
        return self.client.post(
            reverse('pasien:poli_workflow_action', args=[self.visit_b.pk]),
            json.dumps({'operation': operasi, 'fields': isi, 'request_id': str(uuid.uuid4()),
                        'version': workflow.version if workflow else 0}),
            content_type='application/json')

    def catatan_perawat(self, ttd=True):
        res = self.aksi_cppt(self.nurse_b, 'cppt_create', {
            'service_id': self.layanan['perawat'].pk, 'format_code': 'SOAP', 'payload': dict(SOAP)})
        self.assertEqual(res.status_code, 200, res.content)
        pk = res.json()['cppt_id']
        if ttd:
            res = self.aksi_cppt(self.nurse_b, 'cppt_sign', {
                'note_id': pk, 'note_version': 1, 'ttd_image': PNG_DATA_URL,
                'credential_confirmed': True})
            self.assertEqual(res.status_code, 200, res.content)
        return CPPT.objects.get(pk=pk)


class CpptTulisTest(CpptBase):
    def test_formulir_cppt_bedah_tampil_dengan_bahasa_bedah(self):
        html = self.halaman(self.nurse_b)
        self.assertIn('data-poli-cppt-form', html)
        self.assertIn('Intervensi Keperawatan (SIKI)', html)
        self.assertIn('data-cppt-tarik', html)
        for jantung in ('matriks S9', 'Orthopnea', 'GDMT', 'Contoh pengisian CPPT'):
            self.assertNotIn(jantung, html)

    def test_isian_formulir_mengikuti_profesi_penulis(self):
        self.asuhan()
        for user, profesi, isian, teks in (
                (self.nurse_b, 'PERAWAT', 'poli-cppt-asesmen', 'D.0077 Nyeri Akut'),
                (self.gizi_b, 'NUTRISIONIS', 'poli-cppt-diagnosis-gizi', 'Asupan oral tidak adekuat'),
                (self.dpjp_b, 'DOKTER', 'poli-cppt-asesmen', 'Klasifikasi kasus:')):
            with self.subTest(profesi):
                html = self.halaman(user)
                self.assertIn(f'<option value="{profesi}" selected>', html)
                kotak = html[html.index(f'id="{isian}"'):]
                self.assertIn(teks, kotak[:kotak.index('</textarea>')])

    def test_kunjungan_tanpa_pengkajian_dapat_menyimpan_cppt(self):
        visit = self.visit_bedah('QA-BDH-9')
        self.client.force_login(self.nurse_b)
        res = self.client.post(
            reverse('pasien:poli_workflow_action', args=[visit.pk]),
            json.dumps({'operation': 'cppt_create', 'request_id': str(uuid.uuid4()), 'version': 0,
                        'fields': {'service_id': self.layanan['perawat'].pk, 'format_code': 'SOAP',
                                   'payload': dict(SOAP)}}),
            content_type='application/json')
        self.assertEqual(res.status_code, 200, res.content)

    def test_penolakan_tanpa_pengkajian_menyebut_poli_bedah(self):
        with self.assertRaises(WorkflowConflict) as ctx:
            _writable(self.visit_bedah('QA-BDH-9'), None)
        self.assertIn('Poli Bedah', str(ctx.exception))
        self.assertNotIn('JANTUNG', str(ctx.exception))

    def test_perawat_menyimpan_dan_menandatangani_lalu_dpjp_memverifikasi(self):
        note = self.catatan_perawat()
        self.assertEqual(note.status, 'SIGNED')
        res = self.aksi_cppt(self.dpjp_b, 'cppt_verify', {'note_id': note.pk, 'note_version': note.version})
        self.assertEqual(res.status_code, 200, res.content)
        note.refresh_from_db()
        self.assertTrue(note.verifikasi_dpjp)

    def test_dokter_bukan_dpjp_dan_episode_final_ditolak(self):
        res = self.aksi_cppt(self.dokter_lain_b, 'cppt_create', {
            'service_id': self.layanan['lain'].pk, 'format_code': 'SOAP', 'payload': dict(SOAP)})
        self.assertEqual(res.status_code, 403, res.content)
        IgdAssessmentWorkflow.objects.filter(kunjungan=self.visit_b).update(status='FINAL')
        res = self.aksi_cppt(self.nurse_b, 'cppt_create', {
            'service_id': self.layanan['perawat'].pk, 'format_code': 'SOAP', 'payload': dict(SOAP)})
        self.assertNotEqual(res.status_code, 200)
        self.assertEqual(CPPT.objects.count(), 0)

    def test_pelaksanaan_bertarif_profesional_ditolak_di_bedah(self):
        res = self.aksi_cppt(self.nurse_b, 'professional_execute', {
            'source': 'DIRECT', 'service_id': self.layanan['perawat'].pk})
        self.assertEqual(res.status_code, 403, res.content)
        self.assertEqual(TindakanAsesmen.objects.count(), 0)


class AddendumTest(CpptBase):
    def test_addendum_tidak_mengubah_catatan_asal(self):
        note = self.catatan_perawat()
        asal = CpptRevision.objects.get(note=note)
        sebelum = json.dumps(asal.snapshot, sort_keys=True)
        res = self.aksi_cppt(self.nurse_b, 'cppt_correct', {
            'note_id': note.pk, 'note_version': note.version,
            'payload': {**SOAP, 'objektif': 'Temuan setelah koreksi.'}, 'reason': 'Salah tulis ukuran luka'})
        self.assertEqual(res.status_code, 200, res.content)
        asal.refresh_from_db()
        self.assertEqual(json.dumps(asal.snapshot, sort_keys=True), sebelum)
        self.assertEqual(CpptRevision.objects.filter(note=note).count(), 2)
        html = self.halaman(self.nurse_b)
        kartu = html[html.index(f'data-poli-note="{note.pk}"'):]
        kartu = kartu[:kartu.index('</article>')]
        self.assertIn('Temuan uji.', kartu)
        blok = kartu[kartu.index('data-cppt-addendum-blok'):]
        self.assertIn('Temuan setelah koreksi.', blok)
        self.assertIn('Salah tulis ukuran luka', blok)
        self.assertIn(self.nurse_b.username, blok)

    def test_tombol_addendum_hanya_untuk_penulis_catatan_bertanda_tangan(self):
        note = self.catatan_perawat()
        self.assertIn(f'data-cppt-addendum="{note.pk}"', self.halaman(self.nurse_b))
        self.assertNotIn(f'data-cppt-addendum="{note.pk}"', self.halaman(self.dpjp_b))

    def test_addendum_tanpa_alasan_ditolak(self):
        note = self.catatan_perawat()
        res = self.aksi_cppt(self.nurse_b, 'cppt_correct', {
            'note_id': note.pk, 'note_version': note.version, 'payload': dict(SOAP), 'reason': ' '})
        self.assertEqual(res.status_code, 400, res.content)
        self.assertEqual(CpptRevision.objects.filter(note=note).count(), 1)


class IsianPerProfesiTest(Lapis23Base):
    def test_perawat_sdki_slki_siki(self):
        self.asuhan()
        isi = isian_awal(self.visit_b, self.wf(), 'PERAWAT')
        for teks in ('D.0077 Nyeri Akut [Aktif]', 'L.08066 Tingkat Nyeri', 'ekspektasi Menurun'):
            self.assertIn(teks, isi['asesmen'])
        for teks in ('Observasi: I.08238 Manajemen Nyeri', 'Terapeutik: I.08243 Pemberian Analgesik'):
            self.assertIn(teks, isi['plan'])

    def test_gizi_adime(self):
        self.asuhan()
        isi = isian_awal(self.visit_b, self.wf(), 'NUTRISIONIS')
        self.assertTrue(set(ADIME) <= set(isi))
        self.assertNotIn('subjektif', isi)
        self.assertIn('Asupan oral tidak adekuat', isi['diagnosis_gizi'])
        self.assertIn('Diet TKTP', isi['intervensi'])
        self.assertIn('Asupan harian', isi['monitoring'])

    def test_apoteker_drp(self):
        self.asuhan()
        isi = isian_awal(self.visit_b, self.wf(), 'APOTEKER')
        self.assertIn('Interaksi obat', isi['asesmen'])
        self.assertIn('Konfirmasi DPJP', isi['plan'])

    def test_dokter_ditambah_tindakan_poli(self):
        self.luka()
        isi = isian_awal(self.visit_b, self.wf(), 'DOKTER')
        self.assertIn('Tindakan poli: Perawatan Luka Sederhana', isi['plan'])
        self.assertIn('Klasifikasi kasus:', isi['asesmen'])
        self.assertEqual(isi, isian_awal(self.visit_b, self.wf()))

    def test_risiko_jatuh_dan_diagnosis_sekunder_ikut_isian(self):
        DiagnosisKunjungan.objects.create(
            kunjungan=self.visit_b, kode='E11', nama='Diabetes melitus tipe 2', mode='MANUAL')
        wf = self.wf()
        wf.draft_payload = {**wf.draft_payload, '5': {'risiko_jatuh_bedah': 'TINGGI'}}
        for profesi in ('DOKTER', 'PERAWAT'):
            with self.subTest(profesi):
                isi = isian_awal(self.visit_b, wf, profesi)
                self.assertIn('Risiko jatuh: Risiko Tinggi', isi['objektif'])
        self.assertIn('Diagnosis sekunder: E11 Diabetes melitus tipe 2',
                      isian_awal(self.visit_b, wf, 'DOKTER')['asesmen'])

    def test_baris_keadaan_umum_berspasi(self):
        self.assertIn('Keadaan umum: belum tercatat',
                      isian_awal(self.visit_b, self.wf(), 'DOKTER')['objektif'])

    def test_hasil_kritis_lama_tetap_ikut_isian(self):
        for nama, kritis in (('Kalium', True), ('Darah lengkap', False), ('Ureum', False),
                             ('Kreatinin', False), ('Albumin', False)):
            OrderPenunjang.objects.create(
                kunjungan=self.visit_b, nama_pemeriksaan=nama, jenis='LAB', status='SELESAI',
                hasil_pemeriksaan='6,8' if kritis else 'Normal', is_critical_value=kritis)
        isi = isian_awal(self.visit_b, self.wf(), 'DOKTER')
        self.assertIn('Kalium: 6,8 [KRITIS]', isi['objektif'])
        self.assertEqual([p['parameter'] for p in isi['penanda']], ['Kalium'])
        self.assertNotIn('Darah lengkap', isi['objektif'])

    def test_kunjungan_tanpa_pengkajian_memakai_isian_bedah(self):
        visit = self.visit_bedah('QA-BDH-9')
        self.assertIn('Karakteristik benjolan / luka:', isian_awal(visit, None, 'DOKTER')['subjektif'])
        html = self.halaman(self.nurse_b, visit=visit)
        self.assertIn('Karakteristik benjolan / luka:', html)
        self.assertNotIn('Diet dan efek samping obat', html)

    def test_tarik_data_terbaru(self):
        self.asuhan()
        url = reverse('pasien:poli_cppt_isian', args=[self.visit_b.pk])
        self.client.force_login(self.nurse_b)
        res = self.client.get(url, {'profesi': 'PERAWAT'})
        self.assertEqual(res.status_code, 200)
        self.assertIn('D.0077', res.json()['isian']['asesmen'])
        self.assertEqual(self.client.get(url, {'profesi': 'LAIN'}).status_code, 400)
        self.client.force_login(self.nurse)
        self.assertEqual(self.client.get(url, {'profesi': 'PERAWAT'}).status_code, 403)
        self.client.force_login(self.dpjp_user)
        self.assertEqual(self.client.get(
            reverse('pasien:poli_cppt_isian', args=[self.visit.pk])).status_code, 404)


# ── Panel kanan ──────────────────────────────────────────────────────────────

class PanelKananTest(Lapis23Base):
    def regulasi(self, judul, nama):
        rangka = Framework.objects.get_or_create(name='QA L23', version='QA')[0]
        pokja = Category.objects.get_or_create(framework=rangka, code='Q23', defaults={'name': 'Pokja QA'})[0]
        item = StandardItem.objects.get_or_create(
            category=pokja, code='QA.23', defaults={'sub_standard': 'QA.23.1', 'sub_title': 'x',
                                                    'description': 'y'})[0]
        syarat = EvidenceReq.objects.create(standard_item=item, category_type='R', title=judul)
        return EvidenceFile.objects.create(requirement=syarat, file_name=nama, status='VALID')

    def test_regulasi_cocok_dengan_tindakan_naik_ke_atas(self):
        umum = self.regulasi('SPO Cuci Tangan', 'cuci.pdf')
        luka = self.regulasi('SOP Perawatan Luka', 'luka.pdf')
        html = self.halaman()
        self.assertLess(html.index(f'data-doc-id="{umum.pk}"'), html.index(f'data-doc-id="{luka.pk}"'))
        self.luka()
        html = self.halaman()
        self.assertLess(html.index(f'data-doc-id="{luka.pk}"'), html.index(f'data-doc-id="{umum.pk}"'))

    def test_consent_menyebut_isi_master_dan_opsi_penolakan(self):
        TindakanPoliMaster.objects.filter(kode='perawatan-luka-sederhana').update(
            tujuan='Membersihkan luka', risiko='Nyeri <b>saat</b> dibersihkan')
        url = reverse('pasien:poli_consent_cetak', args=[self.visit_b.pk])
        self.client.force_login(self.dpjp_b)
        for jenis, judul in (('persetujuan', 'PERSETUJUAN TINDAKAN KEDOKTERAN'),
                             ('penolakan', 'PENOLAKAN TINDAKAN KEDOKTERAN')):
            with self.subTest(jenis):
                res = self.client.get(url, {'tindakan': 'perawatan-luka-sederhana', 'jenis': jenis})
                isi = res.content.decode()
                self.assertIn(judul, isi)
                self.assertIn('Membersihkan luka', isi)
                self.assertIn('Nyeri &lt;b&gt;saat&lt;/b&gt; dibersihkan', isi)
                self.assertIn('belum ditetapkan', isi)
                for label in ('Risiko', 'Komplikasi', 'Alternatif', 'Dokter pemberi informasi', 'Saksi'):
                    self.assertIn(label, isi)
                self.assertNotIn('Poli Jantung', isi)

    def test_panel_memuat_klasifikasi_edukasi_dan_consent_tindakan(self):
        self.luka()
        save = IgdAssessmentWorkflow.objects.get(kunjungan=self.visit_b)
        save.draft_payload = {**save.draft_payload, '9': {'edukasi_topik_bedah': ['PERAWATAN_LUKA']}}
        save.save(update_fields=['draft_payload'])
        html = self.halaman()
        panel = html[html.index('data-poli-support'):]
        self.assertIn('Tindakan Bedah Minor di Poliklinik', panel)
        self.assertIn('Perawatan Luka di Rumah', panel)
        self.assertIn('data-poli-consent-master="perawatan-luka-sederhana"', panel)
        self.assertIn('jenis=penolakan', panel)
        self.assertIn('belum ditetapkan', panel)

    def test_halaman_jantung_tidak_berubah(self):
        html = self.halaman(self.dpjp_user, visit=self.visit)
        for penanda in ('data-poli-tagihan', 'data-poli-ringkas-lipat', 'data-poli-consent-master',
                        'data-poli-dropzone', 'data-cppt-tarik'):
            self.assertNotIn(penanda, html)


# ── Unggahan ─────────────────────────────────────────────────────────────────

class UnggahanBase(Lapis23Base):
    def unggah(self, nama, isi, user=None, visit=None, **tambahan):
        self.client.force_login(user or self.dpjp_b)
        return self.client.post(
            reverse('pasien:poli_lampiran_upload', args=[(visit or self.visit_b).pk]),
            {'filename': nama, 'size': str(len(isi)), 'sha256': hashlib.sha256(isi).hexdigest(),
             'file': SimpleUploadedFile(nama, isi), **tambahan})

    def lampiran(self, nama, isi, **tambahan):
        res = self.unggah(nama, isi, **tambahan)
        self.assertEqual(res.status_code, 200, res.content)
        return LampiranAsesmen.objects.get(pk=res.json()['attachment_id'])

    def gabung(self, ids, user=None):
        self.client.force_login(user or self.dpjp_b)
        return self.client.get(reverse('pasien:poli_lampiran_gabungan', args=[self.visit_b.pk]),
                               {'id': ids})


class UnggahanTest(UnggahanBase):
    def test_jantung_jenis_kosong_tetap_ditolak(self):
        res = self.unggah('a.png', buat_png(), user=self.dpjp_user, visit=self.visit, jenis='')
        self.assertEqual(res.status_code, 400, res.content)

    def test_fase_dan_judul_tersimpan_judul_bawaan_nama_berkas(self):
        satu = self.lampiran('pra.png', buat_png(), fase='PRA_TINDAKAN', judul='Luka sebelum tindakan')
        dua = self.lampiran('usg.pdf', buat_pdf(), fase='PENUNJANG_LUAR')
        self.assertEqual((satu.fase, satu.judul), ('PRA_TINDAKAN', 'Luka sebelum tindakan'))
        self.assertEqual((dua.judul, dua.jenis), ('usg.pdf', 'PENUNJANG'))
        html = self.halaman()
        self.assertIn('data-poli-dropzone', html)
        self.assertIn('Luka sebelum tindakan', html)
        self.assertIn('Foto Pra-Tindakan', html)

    def test_fase_tidak_dikenal_ditolak_tanpa_menyimpan(self):
        res = self.unggah('a.png', buat_png(), fase='NGAWUR')
        self.assertEqual(res.status_code, 400)
        self.assertEqual(LampiranAsesmen.objects.count(), 0)

    def test_peran_tanpa_hak_dan_episode_final_ditolak(self):
        self.assertEqual(self.unggah('a.png', buat_png(), user=self.kasir_b).status_code, 403)
        berkas = self.lampiran('b.png', buat_png())
        url = reverse('pasien:poli_lampiran_ubah', args=[self.visit_b.pk])
        data = {'lampiran_id': berkas.pk, 'judul': 'Baru', 'fase': 'LAINNYA'}
        for user in (self.kasir_b, self.nurse):
            self.client.force_login(user)
            self.assertEqual(self.client.post(url, data).status_code, 403)
        IgdAssessmentWorkflow.objects.filter(kunjungan=self.visit_b).update(status='FINAL')
        self.client.force_login(self.dpjp_b)
        self.assertEqual(self.client.post(url, data).status_code, 403)
        self.assertEqual(self.unggah('c.png', buat_png()).status_code, 403)
        berkas.refresh_from_db()
        self.assertEqual(berkas.judul, 'b.png')

    def test_ubah_judul_dan_fase(self):
        berkas = self.lampiran('b.png', buat_png())
        url = reverse('pasien:poli_lampiran_ubah', args=[self.visit_b.pk])
        self.client.force_login(self.nurse_b)
        res = self.client.post(url, {'lampiran_id': berkas.pk, 'judul': 'Foto kontrol', 'fase':
                                     'PASCA_TINDAKAN'})
        self.assertEqual(res.status_code, 302)
        berkas.refresh_from_db()
        self.assertEqual((berkas.judul, berkas.fase), ('Foto kontrol', 'PASCA_TINDAKAN'))
        self.client.post(url, {'lampiran_id': berkas.pk, 'judul': '  ', 'fase': 'PASCA_TINDAKAN'})
        berkas.refresh_from_db()
        self.assertEqual(berkas.judul, 'Foto kontrol')


class GabunganTest(UnggahanBase):
    def test_pdf_dan_gambar_digabung(self):
        ids = [self.lampiran('a.png', buat_png()).pk, self.lampiran('b.pdf', buat_pdf()).pk]
        res = self.gabung(ids)
        self.assertEqual((res.status_code, res['Content-Type']), (200, 'application/pdf'))
        self.assertEqual(len(PdfReader(BytesIO(res.content)).pages), 2)

    def test_lampiran_kunjungan_lain_tidak_ikut(self):
        lain = self.pasien_lain('QA-L23-LAIN')
        milik = self.lampiran('a.png', buat_png())
        asing = self.lampiran('x.pdf', buat_pdf('rahasia'), visit=lain)
        hasil = lampiran_gabungan.pdf(self.visit_b, [milik.pk, asing.pk])
        self.assertEqual(len(PdfReader(BytesIO(hasil)).pages), 1)
        with self.assertRaises(ValueError):
            lampiran_gabungan.pdf(self.visit_b, [asing.pk])

    def test_berkas_rusak_menghasilkan_pesan_bukan_galat_500(self):
        rusak = self.lampiran('rusak.pdf', b'%PDF-1.4 bukan pdf sungguhan')
        res = self.gabung([rusak.pk])
        self.assertEqual(res.status_code, 422)
        self.assertIn('rusak.pdf', res.content.decode())
        self.assertEqual(self.gabung([]).status_code, 422)
        self.assertEqual(self.gabung(['abc']).status_code, 422)

    def test_hasil_melebihi_batas_ditolak(self):
        berkas = self.lampiran('a.png', buat_png())
        with mock.patch.object(lampiran_gabungan, 'MAKS_KELUARAN', 100):
            res = self.gabung([berkas.pk])
        self.assertEqual(res.status_code, 422)
        self.assertIn('4 MB', res.content.decode())
        self.assertEqual(lampiran_gabungan.MAKS_KELUARAN, 4 * 1024 * 1024)

    def test_unit_lain_ditolak(self):
        berkas = self.lampiran('a.png', buat_png())
        self.assertEqual(self.gabung([berkas.pk], user=self.nurse).status_code, 403)


# ── Panel terlipat ───────────────────────────────────────────────────────────

class RingkasanTerlipatTest(CpptBase):
    def test_lapis_1_memuat_ringkasan_cppt_dan_tindakan(self):
        self.catatan_perawat()
        self.luka()
        html = self.halaman(lapis='1')
        dua = html[html.index('data-poli-ringkas-lipat="2"'):]
        dua = dua[:dua.index('</section>')]
        self.assertNotIn('hidden', dua.split('>', 1)[0])
        self.assertIn('1 catatan', dua)
        self.assertIn('menunggu verifikasi', dua)
        tiga = html[html.index('data-poli-ringkas-lipat="3"'):]
        tiga = tiga[:tiga.index('</section>')]
        self.assertIn('Perawatan Luka Sederhana', tiga)
        self.assertIn('Draft / Berjalan', tiga)
        penuh = self.halaman(lapis='123')
        awal = penuh[penuh.index('data-poli-ringkas-lipat="3"'):].split('>', 1)[0]
        self.assertIn('hidden', awal)
