"""Langkah 10 Poli Bedah hidup untuk perawat dan DPJP: isian, penutupan, dan dokumen serah terima."""
import json
import re
import uuid
from datetime import timedelta
from unittest import mock

from django.test import RequestFactory, override_settings
from django.urls import reverse
from django.utils import timezone

from akreditasi.models import UnitKerja
from akreditasi.risiko_models import InsidenKeselamatan
from klinis.models import ItemPenunjang, KategoriPenunjang
from pasien.models import (
    Bed, IgdAssessmentRevision, IgdAssessmentWorkflow, KunjunganPasien, Ruangan,
    UsulanOrderPenunjang,
)
from pasien.poli_workflow_views import lapis_dari_asal
from pasien.services import asuhan_ppa, bedah_penutupan
from pasien.services.igd_assessment_workflow import WorkflowConflict, WorkflowValidation
from pasien.tests_bedah_asuhan_ppa import AsuhanPpaFixture, data_perawat
from pasien.tests_bedah_dokumen import teks as teks_pdf
from pasien.tests_bedah_step10 import LANGKAH10, Langkah10Bedah
from pasien.tests_poli_workflow import TEST_STORAGES

BASI = 'Isi asesmen berubah setelah ditandatangani. Muat ulang, tinjau, lalu tandatangani kembali'
INSIDEN = {
    'insiden_mutu_bedah': 'KNC',
    'insiden_kronologi_bedah': 'Label spesimen tertukar, terdeteksi di meja.',
    'insiden_tindak_lanjut_bedah': 'Label diganti.',
}


class Langkah10Hidup(AsuhanPpaFixture):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.unit_ranap = UnitKerja.objects.get_or_create(
            code='RANAP-UJI', defaults={'name': 'Rawat Inap Uji', 'level': 3})[0]
        cls.ruang = Ruangan.objects.create(
            kode='R-UJI-1', nama='Bangsal Melati', kelas='2', jenis='RANAP', unit_kerja=cls.unit_ranap)
        cls.bed = Bed.objects.create(ruangan=cls.ruang, kode_bed='A1')
        cls.bed_terisi = Bed.objects.create(ruangan=cls.ruang, kode_bed='B9', status='TERISI')

    def jadwal(self):
        from pasien.services import ibs
        from pasien.tests_ibs_models import data_jadwal

        return ibs.buat_jadwal(self.visit_b, self.dpjp_b, data_jadwal(
            tanggal_operasi=timezone.localdate() + timedelta(days=5)))

    def buka(self, user=None, step=10, visit=None, **param):
        self.client.force_login(user or self.dpjp_b)
        res = self.client.get(reverse('pasien:poli_workflow', args=[(visit or self.visit_b).pk]),
                              {'step': step, **param})
        self.assertEqual(res.status_code, 200)
        return res

    def html(self, *args, **kwargs):
        return self.buka(*args, **kwargs).content.decode()

    def aksi_web(self, operasi, fields=None, user=None):
        self.client.force_login(user or self.dpjp_b)
        fields = dict(fields or {})
        if operasi == 'sign':
            fields.setdefault('asuhan', bedah_penutupan.penanda_asuhan(self.visit_b))
        return self.client.post(
            reverse('pasien:poli_workflow_action', args=[self.visit_b.pk]),
            json.dumps({'operation': operasi, 'fields': fields, 'version': self.versi(),
                        'request_id': str(uuid.uuid4())}),
            content_type='application/json')

    @staticmethod
    def tag(html, nama):
        """Tag pembuka kontrol bernama ``nama``."""
        return re.search(rf'<(?:select|input|textarea)[^>]*name="{nama}"[^>]*>', html).group(0)

    @staticmethod
    def kotak(html, nama):
        """Tag pembuka pembungkus cabang yang memuat isian ``nama``."""
        posisi = html.index(f'name="{nama}"')
        awal = html.rindex('data-l10-bila=', 0, posisi)
        return html[html.rindex('<div', 0, awal):html.index('>', awal) + 1]


# ── Alur penuh ───────────────────────────────────────────────────────────────

class AlurPenuhLimaCabangTest(Langkah10Hidup):
    def jalani(self, cabang, *, klasifikasi='KONSERVATIF', rencana, status, tambahan=None, final=None,
               berjadwal=False):
        self.isi_langkah_1_sampai_9(klasifikasi=klasifikasi, rencana=rencana)
        if berjadwal:
            self.jadwal()
        self.simpan10({**LANGKAH10, **INSIDEN, 'disposisi_bedah': cabang, **(tambahan or {})})
        self.aksi('sign', {'section': 'MEDIS', 'asuhan': bedah_penutupan.penanda_asuhan(self.visit_b)})
        hasil = self.aksi('finalize', {'resume': 'Ringkasan kunjungan.', **(final or {})})
        wf = IgdAssessmentWorkflow.objects.get(kunjungan=self.visit_b)
        self.assertEqual(wf.status, 'FINAL')
        self.assertTrue(IgdAssessmentRevision.objects.filter(workflow=wf, revision=1).exists())
        self.visit_b.refresh_from_db()
        self.assertEqual(self.visit_b.status, status)
        laporan = InsidenKeselamatan.objects.get(kunjungan=self.visit_b)
        self.assertEqual(laporan.jenis_insiden, 'KNC')
        self.assertEqual(laporan.unit_id, self.unit_b.pk, 'insiden milik unit yang melapor')
        return hasil

    def test_pulang(self):
        self.jalani('PULANG', rencana='RAJAL_KONTROL_LUKA', status='PULANG')

    def test_rawat_inap(self):
        self.jalani('RAWAT_INAP', klasifikasi='OPERASI_CITO', rencana='RAWAT_INAP_PREOP',
                    status='RANAP', final={'bed_id': self.bed.pk})
        self.assertEqual(self.visit_b.bed_id, self.bed.pk)
        self.assertEqual(self.visit_b.dpjp, self.dpjp_b.get_full_name() or self.dpjp_b.username)

    def test_booking_operasi(self):
        self.jalani('BOOKING_OPERASI', klasifikasi='OPERASI_ELEKTIF', rencana='ELEKTIF_BOOKING_IBS',
                    status='PULANG', berjadwal=True)

    def test_rujuk_antar_poli(self):
        self.jalani('RUJUK_ANTAR_POLI', rencana='KONSUL_INTERNAL', status='DISPOSISI',
                    tambahan={'disposisi_poli': 'POLI_PENYAKIT_DALAM',
                              'disposisi_alasan': 'Gula darah belum terkendali.'})
        self.assertEqual(self.visit_b.konsul_ke_poli, 'POLI_PENYAKIT_DALAM')

    def test_rujuk_keluar(self):
        self.jalani('RUJUK_KELUAR', rencana='RUJUK_EKSTERNAL', status='RUJUK',
                    tambahan={'disposisi_rs_tujuan': 'RS Rujukan Contoh',
                              'disposisi_alasan': 'Butuh ICU.', 'disposisi_stabilisasi': 'Stabil.'})


    def test_indikator_unit_tetap_menghitung_pasien_yang_dirawat_inap(self):
        """Admisi memindahkan unit kunjungan; angka bulanan tetap milik Poli Bedah."""
        pulang = self.visit_bedah('QA-BDH-PULANG')
        IgdAssessmentWorkflow.objects.create(
            kunjungan=pulang, origin_unit=self.unit_b, service_line='RAJAL_BEDAH', status='FINAL')
        self.isi_langkah_1_sampai_9(klasifikasi='OPERASI_CITO', rencana='RAWAT_INAP_PREOP')
        self.simpan10({**LANGKAH10, 'disposisi_bedah': 'RAWAT_INAP'})
        with mock.patch('pasien.services.indikator_bedah._waktu_tunggu', return_value=None) as hitung:
            self.aksi('sign', {'section': 'MEDIS'})
            self.aksi('finalize', {'resume': 'Ringkasan.', 'bed_id': self.bed.pk})
        self.assertEqual({v.pk for v in hitung.call_args.args[0]}, {self.visit_b.pk, pulang.pk})


# ── Tanda tangan dan penutupan ───────────────────────────────────────────────

class TandaTanganTest(Langkah10Hidup):
    def setUp(self):
        super().setUp()
        self.isi_langkah_1_sampai_9()
        self.simpan10(LANGKAH10)

    def galat_final(self):
        with self.assertRaises(WorkflowValidation) as ctx:
            self.aksi('finalize', {'resume': 'Kontrol.'})
        return ctx.exception.errors['finalisasi']

    def test_tanda_tangan_basi_karena_asuhan_memakai_kalimat_baru(self):
        self.aksi('sign', {'section': 'MEDIS'})
        self.simpan_asuhan()
        galat = self.galat_final()
        self.assertIn(BASI, galat)
        self.assertNotIn('Tanda tangan MEDIS untuk data terkini', galat)

    def test_tanda_tangan_hilang_karena_langkah_disimpan_ulang_juga_basi(self):
        self.aksi('sign', {'section': 'MEDIS'})
        self.simpan10({'ttv_pulang_nadi': 90})
        self.assertIn(BASI, self.galat_final())

    def test_belum_pernah_ditandatangani_tetap_kalimat_lama(self):
        galat = self.galat_final()
        self.assertIn('Tanda tangan MEDIS untuk data terkini', galat)
        self.assertNotIn(BASI, galat)

    def test_penanda_asuhan_yang_berubah_menolak_tanda_tangan(self):
        dibuka = bedah_penutupan.penanda_asuhan(self.visit_b)
        self.simpan_asuhan()
        with self.assertRaises(WorkflowConflict) as ctx:
            self.aksi('sign', {'section': 'MEDIS', 'asuhan': dibuka})
        self.assertIn('Catatan asuhan berubah', str(ctx.exception))
        self.assertEqual(self.workflow().signatures, {})
        self.aksi('sign', {'section': 'MEDIS', 'asuhan': bedah_penutupan.penanda_asuhan(self.visit_b)})
        self.assertIn('MEDIS', self.workflow().signatures)

    def test_penanda_dari_halaman_langkah_10(self):
        self.simpan_asuhan()
        with override_settings(STORAGES=TEST_STORAGES):
            html = self.html()
        penanda = re.search(r'data-poli-penanda-asuhan="([0-9a-f]+)"', html).group(1)
        self.assertEqual(penanda, bedah_penutupan.penanda_asuhan(self.visit_b))
        self.assertIn('Nyeri Akut', html)
        self.aksi('sign', {'section': 'MEDIS', 'asuhan': penanda})

    def test_penanda_asuhan_tidak_diterima_di_jantung(self):
        from pasien.services.igd_finalization import sign

        workflow = IgdAssessmentWorkflow.objects.create(
            kunjungan=self.visit, origin_unit=self.unit, service_line='RAJAL_JANTUNG')
        with self.assertRaises(WorkflowValidation):
            sign(self.visit, workflow, self.dpjp_user, {'section': 'MEDIS', 'asuhan': 'x'})


@override_settings(STORAGES=TEST_STORAGES)
class DaftarKurangTest(Langkah10Hidup):
    def test_isian_wajib_menunjuk_langkah_dan_lapisnya(self):
        self.simpan(2, {'alur_awal_bedah': 'LANJUT_POLI'}, self.nurse_b)
        kurang = bedah_penutupan.kurang_penutupan(self.visit_b, self.workflow())
        kondisi = next(k for k in kurang if 'Kondisi akhir kunjungan' in k['teks'])
        self.assertEqual((kondisi['langkah'], kondisi['lapis']), (10, 1))
        self.assertEqual(kondisi['url'], '?step=10&lapis=1#poli-field-kondisi_akhir_bedah')
        self.assertIn('Langkah 10, Lapis 1', kondisi['teks'])
        self.assertEqual(sum('Kondisi akhir' in k['teks'] for k in kurang), 1, 'tidak ganda')
        self.assertTrue(any(k['langkah'] == 8 for k in kurang), 'langkah kosong ikut disebut')
        self.assertFalse(any('step_' in k['teks'] for k in kurang))

    def test_booking_tanpa_jadwal_membuka_kategori_operasi(self):
        self.isi_langkah_1_sampai_9(klasifikasi='OPERASI_ELEKTIF', rencana='ELEKTIF_BOOKING_IBS')
        self.simpan10({**LANGKAH10, 'disposisi_bedah': 'BOOKING_OPERASI'})
        kurang, = bedah_penutupan.kurang_penutupan(self.visit_b, self.workflow())
        self.assertEqual(kurang['langkah'], 9)
        self.assertEqual(kurang['url'], '?step=9&lapis=1&kategori=operasi#poli-kategori-operasi')

    def test_lengkap_berarti_kosong(self):
        self.isi_langkah_1_sampai_9()
        self.simpan10(LANGKAH10)
        self.assertEqual(bedah_penutupan.kurang_penutupan(self.visit_b, self.workflow()), [])

    def test_tanpa_draf_semua_langkah_disebut(self):
        kurang = bedah_penutupan.kurang_penutupan(self.visit_b, None)
        self.assertEqual({k['langkah'] for k in kurang} >= {2, 3, 4, 5, 6, 7, 8, 9, 10}, True)

    def test_tampil_untuk_perawat_dan_dpjp_dengan_tautan(self):
        self.simpan(2, {'alur_awal_bedah': 'LANJUT_POLI'}, self.nurse_b)
        for user in (self.nurse_b, self.dpjp_b):
            html = self.html(user)
            self.assertIn('Yang masih kurang untuk menutup kunjungan', html)
            self.assertIn('href="?step=4&amp;lapis=1#poli-field-ttv_sistole" data-poli-lapis-tetap', html)

    def test_perawat_melihat_panel_tanpa_tombol(self):
        self.isi_langkah_1_sampai_9()
        html = self.html(self.nurse_b)
        self.assertIn('Penutupan dilakukan DPJP', html)
        self.assertNotIn('data-poli-action="finalize"', html)
        self.assertNotIn('data-poli-action="sign"', html)
        for penanda in ('data-poli-mutu', 'data-poli-klaim', 'data-poli-dokumen-bedah'):
            self.assertIn(penanda, html)
        dpjp = self.html()
        self.assertNotIn('Penutupan dilakukan DPJP', dpjp)
        self.assertIn('data-poli-action="finalize"', dpjp)

    def test_penolakan_finalisasi_membawa_rincian_bertautan(self):
        self.isi_langkah_1_sampai_9()
        self.simpan10({k: v for k, v in LANGKAH10.items() if k != 'disposisi_bedah'})
        res = self.aksi_web('finalize', {'resume': 'Kontrol.'})
        self.assertEqual(res.status_code, 400)
        data = res.json()
        self.assertIn('finalisasi', data['fields'])
        urls = [r.get('url') for r in data['rincian']]
        self.assertIn('?step=10&lapis=1#poli-field-disposisi_bedah', urls)
        self.assertIn('Tanda tangan MEDIS untuk data terkini', [r['teks'] for r in data['rincian']])

    def test_penolakan_tanda_tangan_juga_bertautan(self):
        self.isi_langkah_1_sampai_9()
        self.simpan10({k: v for k, v in LANGKAH10.items() if k != 'ttv_pulang_spo2'})
        data = self.aksi_web('sign', {'section': 'MEDIS'}).json()
        self.assertIn('data_wajib', data['fields'])
        self.assertIn('?step=10&lapis=1#poli-field-ttv_pulang_spo2',
                      [r.get('url') for r in data['rincian']])

    def test_penolakan_jantung_tanpa_rincian(self):
        self.client.force_login(self.dpjp_user)
        res = self.client.post(
            reverse('pasien:poli_workflow_action', args=[self.visit.pk]),
            json.dumps({'operation': 'finalize', 'fields': {'resume': 'x'}, 'version': 0,
                        'request_id': str(uuid.uuid4())}),
            content_type='application/json')
        self.assertEqual(res.status_code, 400)
        self.assertNotIn('rincian', res.json())


# ── Layar ────────────────────────────────────────────────────────────────────

@override_settings(STORAGES=TEST_STORAGES)
class LayarLangkah10Test(Langkah10Hidup):
    def test_judul(self):
        self.assertIn('Evaluasi Akhir Kunjungan, Disposisi &amp; Mutu STARKES', self.html())

    def test_cabang_tersimpan_ditulis_dengan_label_bukan_kode(self):
        self.isi_langkah_1_sampai_9(rencana='KONSUL_INTERNAL')
        self.simpan10({**LANGKAH10, 'disposisi_bedah': 'RUJUK_ANTAR_POLI',
                       'disposisi_poli': 'POLI_PENYAKIT_DALAM', 'disposisi_alasan': 'Gula darah.'})
        teks = re.search(r'Cabang tersimpan:.*?</p>', self.html(), re.S).group(0)
        self.assertIn('Poli Penyakit Dalam (Interna)', teks)
        self.assertNotIn('RUJUK_ANTAR_POLI', teks)
        self.assertNotIn('POLI_PENYAKIT_DALAM', teks)

    def test_tombol_ttv_dan_nilai_langkah_4(self):
        self.isi_langkah_1_sampai_9()
        for user in (self.nurse_b, self.dpjp_b):
            html = self.html(user)
            self.assertIn('data-l10-ambil-ttv', html)
            data = json.loads(re.search(
                r'<script id="l10-ttv4" type="application/json">(.*?)</script>', html).group(1))
            self.assertEqual(data, {
                'ttv_pulang_sistole': 120, 'ttv_pulang_diastole': 80, 'ttv_pulang_nadi': 80,
                'ttv_pulang_rr': 18, 'ttv_pulang_suhu': 36.6, 'ttv_pulang_spo2': 98})
        self.assertIn('js/poli-bedah-langkah10.js', html)

    def test_isian_rujukan_hanya_untuk_cabangnya(self):
        html = self.html()
        for nama in ('disposisi_poli', 'disposisi_alasan', 'disposisi_rs_tujuan',
                     'disposisi_stabilisasi'):
            self.assertIn(' hidden', self.kotak(html, nama), nama)
        self.isi_langkah_1_sampai_9(rencana='RUJUK_EKSTERNAL')
        self.simpan10({**LANGKAH10, 'disposisi_bedah': 'RUJUK_KELUAR', 'disposisi_alasan': 'ICU.',
                       'disposisi_rs_tujuan': 'RS Contoh', 'disposisi_stabilisasi': 'Stabil.'})
        html = self.html()
        for nama in ('disposisi_alasan', 'disposisi_rs_tujuan', 'disposisi_stabilisasi'):
            self.assertNotIn(' hidden', self.kotak(html, nama), nama)
        self.assertIn(' hidden', self.kotak(html, 'disposisi_poli'))

    def test_disposisi_tidak_sesuai_ditandai_beserta_alasan(self):
        self.isi_langkah_1_sampai_9(rencana='RAJAL_KONTROL_LUKA')
        html = self.html()
        self.assertIn('Rawat Inap / Admisi &amp; Persiapan Operasi (tidak sesuai)', html)
        self.assertNotIn('Pulang (Selesai) (tidak sesuai)', html)
        aturan = json.loads(re.search(
            r'<script id="l10-aturan" type="application/json">(.*?)</script>', html).group(1))
        self.assertEqual(aturan['boleh'], ['PULANG'])
        self.assertEqual(sorted(aturan['boleh_memburuk']), ['PULANG', 'RAWAT_INAP', 'RUJUK_KELUAR'])
        self.assertIn('Rawat Jalan / Kontrol Rawat Luka', aturan['sebab'])
        self.assertIn('Langkah 9', aturan['sebab'])

    def test_insiden_hanya_bila_ada_insiden(self):
        html = self.html()
        self.assertIn(' hidden', self.kotak(html, 'insiden_kronologi_bedah'))
        self.simpan10({**LANGKAH10, **INSIDEN})
        html = self.html()
        for nama in ('insiden_kronologi_bedah', 'insiden_tindak_lanjut_bedah'):
            self.assertNotIn(' hidden', self.kotak(html, nama), nama)

    def test_bed_dropdown_hanya_tersedia_dan_hanya_cabang_rawat_inap(self):
        self.isi_langkah_1_sampai_9(klasifikasi='OPERASI_CITO', rencana='RAWAT_INAP_PREOP')
        html = self.html()
        pembungkus = re.search(r'<div[^>]*data-l10-bed[^>]*>', html).group(0)
        self.assertIn(' hidden', pembungkus)
        self.assertIn(f'<option value="{self.bed.pk}">Bangsal Melati (Kelas II), bed A1</option>', html)
        self.assertNotIn('bed B9', html)
        self.assertIn('<select id="poli-bed" name="bed_id"', html)
        self.simpan10({**LANGKAH10, 'disposisi_bedah': 'RAWAT_INAP'})
        for step in (10, 4):
            pembungkus = re.search(r'<div[^>]*data-l10-bed[^>]*>', self.html(step=step)).group(0)
            self.assertNotIn(' hidden', pembungkus, step)

    def test_pesan_sesudah_penutupan_rawat_inap_sudah_ada_di_halaman(self):
        """Sesudah admisi layar poli tertutup, jadi halaman tidak dimuat ulang ke halaman tolak."""
        html = self.html()
        pesan = re.search(r'<p[^>]*data-l10-dirawat[^>]*>.*?</p>', html, re.S).group(0)
        self.assertIn(' hidden', pesan)
        self.assertIn('Pasien dipindahkan ke rawat inap', pesan)
        self.assertIn(f'href="{reverse("pasien:rajal_dashboard")}"', pesan)

    def test_jantung_tetap_memakai_isian_angka_dan_tanpa_skrip_baru(self):
        self.client.force_login(self.dpjp_user)
        html = self.client.get(reverse('pasien:poli_workflow', args=[self.visit.pk]),
                               {'step': 10}).content.decode()
        self.assertIn('<input type="number" id="poli-bed" name="bed_id"', html)
        for tanda in ('data-l10', 'poli-bedah-langkah10.js', 'data-poli-bedah ',
                      'data-poli-penanda-asuhan', 'Penutupan dilakukan DPJP'):
            self.assertNotIn(tanda, html)

    def test_peringatan_disposisi_tetap_ada_setelah_muat_ulang(self):
        self.isi_langkah_1_sampai_9()
        self.simpan10(LANGKAH10)
        self.assertNotIn('perlu ditinjau DPJP', self.html())
        self.simpan(9, {'rencana_tindak_lanjut_bedah': 'KONSUL_INTERNAL'})
        for user in (self.nurse_b, self.dpjp_b):
            self.assertIn('Disposisi perlu ditinjau DPJP', self.html(user))

    def test_memburuk_dengan_pulang_diberi_tahu_tanpa_memblokir(self):
        pemberitahuan = re.compile(r'<p[^>]*data-l10-tinjau[^>]*>')
        self.assertIn(' hidden', pemberitahuan.search(self.html()).group(0))
        self.isi_langkah_1_sampai_9()
        self.simpan10({**LANGKAH10, 'kondisi_akhir_bedah': 'MEMBURUK_IGD'})
        html = self.html()
        self.assertNotIn(' hidden', pemberitahuan.search(html).group(0))
        self.assertIn('Tinjau disposisi', html)
        self.aksi('sign', {'section': 'MEDIS'})

    def test_usulan_menunggu_diperingatkan_di_penutupan(self):
        self.assertNotIn('data-l10-usulan', self.html())
        kelompok = None
        for tingkat in (1, 2, 3):
            kelompok = KategoriPenunjang.objects.create(
                kode=f'uji-{tingkat}', nama=f'Uji {tingkat}', parent=kelompok, level=tingkat, active=True)
        item = ItemPenunjang.objects.create(
            group=kelompok, kode='uji-darah', nama='Darah rutin', jenis_order='LAB', source_version='UJI')
        UsulanOrderPenunjang.objects.create(
            kunjungan=self.visit_b, item=item, indikasi='Cek darah.', diusulkan_oleh=self.nurse_b)
        for step in (10, 4):
            html = self.html(step=step)
            self.assertIn('1 usulan order penunjang menunggu DPJP', html)
            self.assertIn('data-l10-usulan', html)


# ── Tindak lanjut tinjauan sebelumnya ────────────────────────────────────────

@override_settings(STORAGES=TEST_STORAGES)
class TindakLanjutTest(Langkah10Hidup):
    def test_referer_rusak_tidak_menggagalkan_pengalihan(self):
        request = RequestFactory().get('/', HTTP_REFERER='http://[rusak')
        self.assertEqual(lapis_dari_asal(request), '')

    def draf_web(self, step, fields, user=None):
        self.client.force_login(user or self.nurse_b)
        return self.client.post(
            reverse('pasien:poli_workflow_draft', args=[self.visit_b.pk, step]),
            json.dumps({'fields': fields, 'version': self.versi()}),
            content_type='application/json')

    def test_simpan_tanpa_perubahan_tidak_mengisi_saved_at(self):
        pertama = self.draf_web(10, {'ttv_pulang_nadi': 80}).json()
        self.assertTrue(pertama['saved_at'])
        kedua = self.draf_web(10, {'ttv_pulang_nadi': 80}).json()
        self.assertEqual(kedua['version'], pertama['version'])
        self.assertIsNone(kedua['saved_at'])

    def test_halaman_lama_langkah_9_diberi_tahu_isian_asuhan_tidak_disimpan(self):
        pesan = 'Asuhan diisi di Langkah 8; isian asuhan di halaman ini tidak disimpan'
        data = self.draf_web(9, {'asuhan_keperawatan': {'sdki_kode': 'D.0077'},
                                 'cppt_ringkas': 'Kontrol.'}).json()
        self.assertTrue(data['success'])
        self.assertTrue(any(pesan in w for w in data['warnings']), data['warnings'])
        data = self.draf_web(9, {'asuhan_keperawatan': {'sdki_kode': ''},
                                 'sumber_isian': {'sdki_kode': 'MANUAL'},
                                 'cppt_ringkas': 'Kontrol lagi.'}).json()
        self.assertEqual(data['warnings'], [])

    def test_lembar_serah_terima_memuat_asuhan_aktif(self):
        self.isi_langkah_1_sampai_9(klasifikasi='OPERASI_CITO', rencana='RAWAT_INAP_PREOP')
        self.simpan10({**LANGKAH10, 'disposisi_bedah': 'RAWAT_INAP'})
        self.simpan_asuhan()
        self.jadwal()
        self.client.force_login(self.dpjp_b)
        spri = self.client.get(reverse('pasien:cetak_spri', args=[self.visit_b.pk])).content.decode()
        operasi = self.client.get(
            reverse('pasien:ibs_surat_pengantar', args=[self.visit_b.pk])).content.decode()
        ranap = teks_pdf(self.client.get(
            reverse('pasien:bedah_dokumen_pdf', args=[self.visit_b.pk, 'DISPOSISI_RANAP'])).content)
        for isi in (spri, operasi, ranap):
            self.assertIn('Nyeri Akut', isi)
            self.assertIn('Tingkat Nyeri', isi)
            self.assertIn('Manajemen Nyeri', isi)

    def test_asuhan_teratasi_tidak_masuk_lembar_serah_terima(self):
        baris = self.simpan_asuhan()
        self.assertEqual(len(bedah_penutupan.asuhan_keperawatan_aktif(self.visit_b, None)), 1)
        self.simpan_asuhan(pk=baris.pk, data={**data_perawat(), 'status': 'TERATASI'})
        self.assertEqual(bedah_penutupan.asuhan_keperawatan_aktif(self.visit_b, None), [])

    def test_spri_kunjungan_jantung_tidak_berubah(self):
        self.client.force_login(self.dpjp_user)
        res = self.client.get(reverse('pasien:cetak_spri', args=[self.visit.pk]))
        self.assertNotContains(res, 'Asuhan Keperawatan')
