"""Task G2: isian dan riwayat e-Resep, booking operasi, rincian tagihan, format CPPT, diagram di CPPT,
dan tiga temuan tertunda (lanjutkan draf CPPT, evaluasi gizi, batas masukan gabungan lampiran)."""
import json
import re
import uuid
from decimal import Decimal
from pathlib import Path
from unittest import mock

from django.conf import settings
from django.contrib.messages import get_messages
from django.db import connection
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from akreditasi.models import AuditLog
from klinis.models import ProdukFarmasi
from pasien.casemix_models import AturanPemetaanCbg
from pasien.forms_ibs import JadwalOperasiForm
from pasien.models import (
    CPPT, AlokasiTagihan, BillingItem, DiagnosisKunjungan, IgdAssessmentWorkflow, KunjunganPasien,
    OrderPenunjang, PharmacyServiceGrant, ResepDetail, ResepElektronik,
)
from pasien.services import lampiran_gabungan, tindakan_poli
from pasien.services.cppt_isian_awal import isian_formulir
from pasien.services.igd_assessment_workflow import save_step
from pasien.services.prescriptions import transition_prescription
from pasien.tests_bedah_langkah9_lapis23 import (
    ADIME, SOAP, CpptBase, Lapis23Base, UnggahanBase, buat_png,
)
from pasien.tests_bedah_resep_cari import REGIMEN, CariProdukBase
from pasien.tests_bedah_shadow_billing import buat_paket
from pasien.tests_ibs_form import POST_JADWAL, IbsHttpBase
from pasien.tindakan_models import PemakaianBmhp
from sdm.models import MasterProfesiPegawai

BEDAH = 'RAJAL_BEDAH'
TOMBOL_SURAT = 'Cetak / Kirim Surat Pengantar Operasi &amp; Booking IBS'


def baca_js(nama):
    return (Path(settings.BASE_DIR) / 'static/js' / nama).read_text(encoding='utf-8')


# ── e-Resep: isian (K-129, K-130) dan riwayat (K-132) ────────────────────────

class ResepBase(CariProdukBase):
    def setUp(self):
        self.obat = self.produk('G2-OBAT', nama='Obat Uji G2')
        PharmacyServiceGrant.objects.get_or_create(user=self.apoteker_b, unit=self.unit_b)

    def aksi(self, operasi, fields, user=None, visit=None):
        visit = visit or self.visit_b
        self.client.force_login(user or self.dpjp_b)
        wf = IgdAssessmentWorkflow.objects.filter(kunjungan=visit).first()
        return self.client.post(
            reverse('pasien:poli_workflow_action', args=[visit.pk]),
            json.dumps({'operation': operasi, 'version': wf.version if wf else 0,
                        'request_id': str(uuid.uuid4()), 'fields': fields}),
            content_type='application/json')

    def simpan(self, regimen=None, **baris):
        line = {'product_id': self.obat.pk, 'kind': 'OBAT', 'regimen': regimen or dict(REGIMEN), **baris}
        res = self.aksi('prescription_save', {'serving_unit_id': self.unit_b.pk, 'lines': [line]})
        self.assertEqual(res.status_code, 200, res.content)
        return res.json()['prescription_id']


class IsianResepTest(ResepBase):
    def test_baris_bedah_punya_jumlah_durasi_dan_waktu_makan(self):
        self.simpan()
        isi = self.buka9(self.dpjp_b, self.visit_b)
        for penanda in ('data-poli-rx-rinci', 'data-poli-rx-qty ', 'data-poli-rx-qty-reason',
                        'data-poli-rx-timing', 'Sebelum makan', 'Sesudah makan', '<th>Durasi (hari)</th>',
                        '<th>Jumlah</th>', 'Tersimpan: 6'):
            with self.subTest(penanda):
                self.assertIn(penanda, isi)

    def test_jumlah_manual_alasan_dan_waktu_makan_tampil_lagi(self):
        self.simpan(regimen={**REGIMEN, 'timing': 'Sesudah makan'}, quantity='10',
                    quantity_reason='Satu strip utuh')
        detail = ResepDetail.objects.get(resep__kunjungan=self.visit_b)
        self.assertEqual((detail.quantity_decimal, detail.regimen['timing']), (Decimal('10'), 'Sesudah makan'))
        isi = self.buka9(self.dpjp_b, self.visit_b)
        self.assertRegex(isi, r'data-poli-rx-qty value="10"')
        self.assertIn('value="Satu strip utuh"', isi)
        self.assertIn('<option value="Sesudah makan" selected>', isi)

    def test_keterangan_jumlah_ada_di_tiap_baris(self):
        self.simpan()
        self.assertIn('data-poli-rx-qty-info', self.buka9(self.dpjp_b, self.visit_b))

    def test_balasan_simpan_memuat_jumlah_tersimpan_hanya_di_poli_bedah(self):
        isi = {'serving_unit_id': self.unit_b.pk,
               'lines': [{'product_id': self.obat.pk, 'kind': 'OBAT', 'regimen': dict(REGIMEN)}]}
        res = self.aksi('prescription_save', isi)
        self.assertEqual(res.json().get('jumlah_tersimpan'), {str(self.obat.pk): '6'}, res.content)
        res = self.aksi('prescription_save', isi, user=self.dpjp_user, visit=self.visit)
        self.assertEqual(res.status_code, 200, res.content)
        self.assertNotIn('jumlah_tersimpan', res.json())

    def test_jantung_tidak_berubah(self):
        isi = self.buka9(self.dpjp_user, self.visit)
        self.assertIn('<th>Hari</th>', isi)
        for penanda in ('data-poli-rx-rinci', 'data-poli-rx-qty', 'data-poli-rx-timing', 'Durasi (hari)'):
            self.assertNotIn(penanda, isi)

    def test_js_mengirim_jumlah_alasan_dan_waktu_makan(self):
        js = baca_js('poli-prescription.js')
        for penanda in ('data-poli-rx-rinci', 'regimen.timing', 'line.quantity', 'line.quantity_reason'):
            self.assertIn(penanda, js)


class RiwayatResepTest(ResepBase):
    def kirim(self):
        KunjunganPasien.objects.filter(pk=self.visit_b.pk).update(skrining_alergi_status='TIDAK_ADA')
        pk = self.simpan()
        res = self.aksi('prescription_submit', {'prescription_id': pk, 'acknowledgements': []})
        self.assertEqual(res.status_code, 200, res.content)
        rx = ResepElektronik.objects.get(pk=pk)
        self.assertEqual(rx.status, 'DIKIRIM', res.content)
        return rx

    def riwayat(self):
        isi = self.buka9(self.dpjp_b, self.visit_b)
        blok = isi[isi.index('data-poli-rx-riwayat'):]
        return blok[:blok.index('</caption>')]

    def proses(self, petugas, rx):
        transition_prescription(petugas, rx.pk, 'dispensing', rx.version, str(uuid.uuid4()))
        log = AuditLog.objects.get(model_name='ResepElektronik', object_repr=rx.no_resep,
                                   detail__contains='dispensing')
        return f'{timezone.localtime(log.timestamp):%d/%m/%Y %H:%M}'

    def assertTanpaKlaimTelaah(self, teks, *lain):
        self.assertIn('telaah resep belum tercatat', teks)
        for klaim in ('telaah apoteker', 'ditelaah', *lain):
            self.assertNotIn(klaim, teks)

    def test_belum_diterima_farmasi(self):
        self.kirim()
        self.assertTanpaKlaimTelaah(self.riwayat(), 'diterima apoteker')

    def test_waktu_order_diterima_apoteker_dan_serah_terima(self):
        rx = self.kirim()
        waktu = self.proses(self.apoteker_b, rx)
        teks = self.riwayat()
        self.assertIn('order ', teks)
        self.assertIn(f'diterima apoteker {waktu} · telaah resep belum tercatat', teks)
        self.assertIn('serah terima belum diserahkan', teks)
        self.assertTanpaKlaimTelaah(teks)

    def test_diterima_petugas_selain_apoteker_tidak_disebut_apoteker(self):
        rx = self.kirim()
        ttk = self._account('ttk_g2', 'TTK', self.unit_b)
        PharmacyServiceGrant.objects.create(user=ttk, unit=self.unit_b)
        self.proses(ttk, rx)
        self.assertTanpaKlaimTelaah(self.riwayat(), 'diterima apoteker')

    def test_jejak_penerimaan_hanya_dibaca_untuk_poli_bedah(self):
        def kueri_jejak(user, visit):
            with CaptureQueriesContext(connection) as tangkap:
                self.buka9(user, visit)
            return [q['sql'] for q in tangkap.captured_queries
                    if 'akreditasi_auditlog' in q['sql'] and 'ResepElektronik' in q['sql']]

        self.kirim()
        ResepElektronik.objects.create(
            no_resep='RX-G2-JTG', kunjungan=self.visit, dokter_peresep=self.dpjp_user,
            status='DIKIRIM', jenis_resep='RAWAT_JALAN')
        self.assertTrue(kueri_jejak(self.dpjp_b, self.visit_b))
        self.assertEqual(kueri_jejak(self.dpjp_user, self.visit), [])


# ── Booking operasi (K-137, K-140, K-142) ────────────────────────────────────

class BookingOperasiTest(IbsHttpBase):
    def jadwalkan_http(self, **ubah):
        self.klasifikasi('OPERASI_ELEKTIF')
        return self.kirim({**POST_JADWAL, **ubah})

    def test_durasi_dalam_jam_disimpan_sebagai_menit(self):
        self.jadwalkan_http(durasi_menit='1.5', durasi_satuan='jam')
        self.assertEqual(self.visit_b.jadwal_operasi.get().durasi_menit, 90)

    def test_durasi_yang_tidak_menjadi_menit_bulat_ditolak(self):
        for durasi, satuan in (('1.01', 'jam'), ('90.5', 'menit'), ('0', 'jam'), ('1', 'hari'),
                               ('1e1000000', 'jam')):
            with self.subTest(durasi=durasi, satuan=satuan):
                res = self.jadwalkan_http(durasi_menit=durasi, durasi_satuan=satuan)
                self.assertEqual(res.status_code, 302)
                self.assertEqual(self.visit_b.jadwal_operasi.count(), 0)
                self.assertIn('durasi', self.client.get(res['Location']).content.decode().lower())

    def test_form_punya_satuan_durasi_jam_puasa_dan_tombol_surat(self):
        self.klasifikasi('OPERASI_ELEKTIF')
        html = self.langkah9()
        for penanda in ('name="durasi_satuan"', '<option value="jam">jam</option>', 'name="puasa_padat_jam"',
                        'name="puasa_cair_jam"', 'name="lanjut" value="surat"', TOMBOL_SURAT,
                        'Simpan jadwal operasi'):
            with self.subTest(penanda):
                self.assertIn(penanda, html)

    def test_tombol_surat_menyimpan_booking_lalu_membuka_surat(self):
        res = self.jadwalkan_http(lanjut='surat')
        self.assertEqual(res['Location'], self.url('ibs_surat_pengantar'))
        self.assertEqual(self.visit_b.jadwal_operasi.count(), 1)
        surat = self.client.get(res['Location']).content.decode()
        self.assertIn('Jadwal operasi tersimpan.', surat)
        self.assertIn('SURAT PENGANTAR OPERASI', surat)
        self.assertIn(f'href="{reverse("pasien:poli_workflow", args=[self.visit_b.pk])}?step=9"', surat)

    def test_tombol_surat_saat_data_ditolak_kembali_ke_langkah_9(self):
        res = self.jadwalkan_http(lanjut='surat', durasi_menit='0')
        self.assertIn('step=9', res['Location'])
        self.assertEqual(self.visit_b.jadwal_operasi.count(), 0)

    def test_perawat_tetap_tidak_dapat_membooking(self):
        self.klasifikasi('OPERASI_ELEKTIF')
        self.assertEqual(self.kirim({**POST_JADWAL, 'lanjut': 'surat'}, user=self.nurse_b).status_code, 403)

    def test_pesan_isian_memakai_label_layar(self):
        res = self.jadwalkan_http(durasi_menit='90.5', darah_kolf='dua')
        pesan = ' | '.join(str(m) for m in get_messages(res.wsgi_request))
        self.assertIn('Perkiraan durasi: Harus menghasilkan menit bulat.', pesan)
        self.assertIn('Jumlah kolf: ', pesan)
        for nama in ('durasi_menit', 'darah_kolf'):
            self.assertNotIn(nama, pesan)
        self.assertEqual([n for n, f in JadwalOperasiForm.base_fields.items() if not f.label], [])

    def test_tautan_surat_pada_ringkasan_jadwal(self):
        self.jadwal_siap()
        html = self.langkah9()
        tautan = re.search(r'<a [^>]*href="%s"[^>]*>(.*?)</a>' % self.url('ibs_surat_pengantar'), html)
        self.assertEqual(tautan.group(1).strip(), TOMBOL_SURAT)


# ── Rincian tagihan (K-222, K-223, K-306, K-307) ─────────────────────────────

class RincianTagihanTest(Lapis23Base):
    def item(self, nama, harga, kategori='LAINNYA', kuantitas='1', **kw):
        return BillingItem.objects.create(kunjungan=self.visit_b, kategori=kategori, nama_item=nama,
                                          kuantitas=Decimal(kuantitas), harga_satuan=Decimal(harga), **kw)

    def alokasi(self, baris, jasa, alat, status='AKTIF'):
        order = OrderPenunjang.objects.create(kunjungan=self.visit_b, jenis='LAB', nama_pemeriksaan='Darah')
        for jenis, nominal in (('INSENTIF_PELAKSANA', jasa), ('SEWA_ALAT', alat)):
            AlokasiTagihan.objects.create(order=order, billing_item=baris, jenis=jenis,
                                          nominal=Decimal(nominal), status=status)

    def resep(self, baris, kind):
        rx = ResepElektronik.objects.create(
            no_resep=f'RX-G2-{baris.pk}', kunjungan=self.visit_b, dokter_peresep=self.dpjp_b,
            status='SELESAI', jenis_resep='RAWAT_JALAN')
        ResepDetail.objects.create(resep=rx, nama_obat=baris.nama_item, dosis='1', aturan_pakai='1x1',
                                   kind=kind, billing_item=baris)

    def komponen(self):
        tagihan = tindakan_poli.tagihan_berjalan(self.visit_b, self.wf())
        hasil = {k['kode']: k['nominal'] for k in tagihan['komponen']}
        self.assertEqual(sum(hasil.values()), tagihan['total'])
        return hasil

    def test_komponen_dari_alokasi_bmhp_resep_dan_tarif_profesi(self):
        self.alokasi(self.item('Darah lengkap', '100000', 'LAB'), '60000', '40000')
        bmhp = self.item('BMHP: kassa', '5000', 'OBAT')
        PemakaianBmhp.objects.create(
            tindakan=self.luka(), produk=ProdukFarmasi.objects.filter(kode__startswith='bmhp-bedah-').first(),
            jumlah=Decimal('1'), billing_item=bmhp)
        self.resep(self.item('BMHP: benang', '3000', 'OBAT'), 'BMHP')
        self.resep(self.item('Obat: tablet', '2000', 'OBAT', kuantitas='3'), 'OBAT')
        self.item('Konsultasi', '25000', 'JASA_MEDIS', kuantitas='2',
                  professional_price_snapshot={'jasa_sarana': '10000.00', 'jasa_pelayanan': '15000.00'})
        self.item('Administrasi', '7000', 'ADMIN')
        self.item('Dibatalkan', '999', is_void=True)
        self.assertEqual(self.komponen(), {
            'sarana': Decimal('60000'), 'medis': Decimal('90000'), 'bmhp': Decimal('8000'),
            'obat': Decimal('6000'), 'lain': Decimal('7000')})

    def test_alokasi_batal_tidak_dipakai(self):
        self.alokasi(self.item('Darah lengkap', '100000', 'LAB'), '60000', '40000', status='BATAL')
        self.assertEqual(self.komponen(), {
            'sarana': 0, 'medis': 0, 'bmhp': 0, 'obat': 0, 'lain': Decimal('100000')})

    def test_komponen_melebihi_subtotal_tampil_belum_dirinci(self):
        # Harga baris diturunkan di luar layanan tagihan, alokasinya masih angka lama.
        self.alokasi(self.item('Darah lengkap', '50000', 'LAB'), '60000', '40000')
        self.assertEqual(self.komponen(), {
            'sarana': 0, 'medis': 0, 'bmhp': 0, 'obat': 0, 'lain': Decimal('50000')})
        baris = tindakan_poli.tagihan_berjalan(self.visit_b, self.wf())['baris'][0]
        self.assertEqual(baris['rincian'], [('Belum dirinci', Decimal('50000'))])

    def test_layar_merinci_tiap_baris_dan_totalnya(self):
        self.alokasi(self.item('Darah lengkap', '100000', 'LAB'), '60000', '40000')
        self.item('Administrasi', '7000', 'ADMIN')
        html = self.halaman()
        blok = html[html.index('data-poli-tagihan'):]
        blok = blok[:blok.index('</section>')]
        for penanda in ('Jasa Sarana', 'Jasa Medis', 'BMHP', 'Belum dirinci', 'data-poli-tagihan-komponen'):
            self.assertIn(penanda, blok)
        self.assertRegex(blok, r'data-komponen="sarana">\s*40[.,]?000')
        self.assertRegex(blok, r'data-komponen="medis">\s*60[.,]?000')
        self.assertRegex(blok, r'data-komponen="lain">\s*7[.,]?000')

    def test_pasien_umum_tanpa_blok_estimasi(self):
        self.assertNotIn('data-poli-tagihan-cbg', self.halaman())

    def bpjs(self):
        KunjunganPasien.objects.filter(pk=self.visit_b.pk).update(penjamin='BPJS')

    def blok_cbg(self, user=None):
        html = self.halaman(user)
        blok = html[html.index('data-poli-tagihan-cbg'):]
        return blok[:blok.index('</div>')]

    def test_bpjs_tanpa_paket_belum_ditetapkan(self):
        self.bpjs()
        blok = self.blok_cbg()
        self.assertIn('belum ditetapkan', blok)
        self.assertIn('Tarif paket belum diimpor', blok)
        self.assertIn('Tarif riil RS', blok)

    def test_bpjs_dengan_paket_menampilkan_tarif_paket_hanya_bagi_dpjp_dan_kasir(self):
        self.bpjs()
        paket = buat_paket('CBG-G2', tarif=Decimal('5432100'))
        AturanPemetaanCbg.objects.create(icd10_awalan='K40', paket=paket)
        DiagnosisKunjungan.objects.create(
            kunjungan=self.visit_b, kode='K40.9', nama='Hernia uji', mode='MANUAL', ranah='MEDIS',
            is_primary=True, active=True)
        for user in (self.dpjp_b, self.kasir_b):
            self.assertRegex(self.blok_cbg(user), r'5[.,]?432[.,]?100')
        blok = self.blok_cbg(self.nurse_b)
        self.assertIn('hanya dapat dilihat DPJP', blok)
        self.assertNotRegex(blok, r'5[.,]?432[.,]?100')


# ── Format CPPT gizi (K-195) ─────────────────────────────────────────────────

class FormatGiziTest(CpptBase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        # Profesi gizi bawaan belum ditinjau; tanpa tinjauan, akun gizi belum boleh menulis CPPT.
        MasterProfesiPegawai.objects.filter(code='NUTR').update(reviewed_by=cls.admin, reviewed_at=timezone.now())

    def buat(self, user, kunci, format_code, payload):
        return self.aksi_cppt(user, 'cppt_create', {
            'service_id': self.layanan[kunci].pk, 'format_code': format_code, 'payload': payload})

    def test_gizi_dapat_memilih_soap_atau_adime(self):
        for format_code, payload in (('SOAP', SOAP), ('ADIME', {k: 'Isi uji.' for k in ADIME})):
            with self.subTest(format_code):
                res = self.buat(self.gizi_b, 'gizi', format_code, dict(payload))
                self.assertEqual(res.status_code, 200, res.content)
                self.assertEqual(CPPT.objects.get(pk=res.json()['cppt_id']).format_code, format_code)

    def test_perawat_tidak_dapat_memakai_adime(self):
        res = self.buat(self.nurse_b, 'perawat', 'ADIME', {k: 'Isi uji.' for k in ADIME})
        self.assertEqual(res.status_code, 400, res.content)

    def test_pilihan_format_hanya_berlaku_di_poli_bedah(self):
        with mock.patch('pasien.services.professional_cppt.resolve_service_line',
                        return_value='RAJAL_JANTUNG'):
            res = self.buat(self.gizi_b, 'gizi', 'SOAP', dict(SOAP))
        self.assertEqual(res.status_code, 400, res.content)

    def test_layar_menawarkan_pilihan_format_untuk_layanan_gizi_saja(self):
        html = self.halaman(self.gizi_b)
        self.assertIn('data-cppt-format-select', html)
        self.assertRegex(html, r'<option value="%d" data-format="ADIME" data-beralih="1"' % self.layanan['gizi'].pk)
        self.assertNotIn('data-beralih="1"', self.halaman(self.nurse_b))

    def test_evaluasi_gizi_ikut_pada_isian_soap(self):
        self.asuhan()
        isian = isian_formulir(self.visit_b, self.wf(), 'NUTRISIONIS')
        self.assertIn('Target evaluasi masalah', isian['evaluasi'])
        self.assertIn(isian['evaluasi'], isian['plan'])
        self.assertIn(isian['intervensi'], isian['plan'])

    def test_js_memakai_format_pilihan(self):
        js = baca_js('poli-cppt.js')
        self.assertIn('data-cppt-format-select', js)
        self.assertIn("getAttribute('data-beralih')", js)


# ── Draf CPPT dilanjutkan sesudah muat ulang ─────────────────────────────────

class LanjutDrafTest(CpptBase):
    def test_penulis_mendapat_tombol_lanjutkan_beserta_isi_draf(self):
        note = self.catatan_perawat(ttd=False)
        html = self.halaman(self.nurse_b)
        self.assertRegex(html, r'data-cppt-lanjut="%d" data-note-version="1" data-service="%d" '
                               r'data-format="SOAP"' % (note.pk, self.layanan['perawat'].pk))
        self.assertIn(f'<script id="cppt-isi-{note.pk}" type="application/json">', html)
        self.assertIn('Lanjutkan draf', html)

    def test_bukan_penulis_dan_catatan_bertanda_tangan_tanpa_tombol(self):
        self.catatan_perawat(ttd=False)
        self.assertNotIn('data-cppt-lanjut', self.halaman(self.dpjp_b))
        CPPT.objects.all().delete()
        self.catatan_perawat()
        self.assertNotIn('data-cppt-lanjut', self.halaman(self.nurse_b))

    def test_simpan_lanjutan_memperbarui_catatan_yang_sama(self):
        note = self.catatan_perawat(ttd=False)
        res = self.aksi_cppt(self.nurse_b, 'cppt_save', {
            'note_id': note.pk, 'note_version': 1, 'payload': {**SOAP, 'plan': 'Rencana lanjutan.'}})
        self.assertEqual(res.status_code, 200, res.content)
        self.assertEqual(list(CPPT.objects.values_list('pk', 'plan', 'status')),
                         [(note.pk, 'Rencana lanjutan.', 'DRAFT')])

    def test_js_memuat_draf_ke_formulir(self):
        js = baca_js('poli-cppt.js')
        self.assertIn('[data-cppt-lanjut]', js)
        self.assertIn('cpptDraft = { id: Number(', js)


# ── Diagram anatomi bertanda pada bagian O (K-271) ───────────────────────────

class DiagramCpptTest(CpptBase):
    PENANDA = {'side': 'FRONT', 'x': 0.5, 'y': 0.25, 'kind': 'SITE_MARKING', 'label': '<b>Hernia</b> kanan'}

    def tandai(self, *penanda):
        save_step(self.visit_b.pk, self.dpjp_b, 6, {'penanda_anatomi': list(penanda)}, self.wf().version,
                  service_line=BEDAH)

    def blok(self, html):
        blok = html[html.index('data-cppt-anatomi'):]
        return blok[:blok.index('</figure>')]

    def test_diagram_bertanda_tampil_di_bagian_o(self):
        self.tandai(self.PENANDA)
        html = self.halaman()
        blok = self.blok(html)
        for penanda in ('tubuh-depan', 'left:50.00%', 'top:25.00%', 'Site marking', 'Tubuh depan',
                        '&lt;b&gt;Hernia&lt;/b&gt; kanan'):
            with self.subTest(penanda):
                self.assertIn(penanda, blok)
        self.assertNotIn('tubuh-belakang', blok)
        self.assertNotIn('<b>Hernia</b>', html)
        self.assertNotIn('data-poli-anatomy', blok)
        self.assertLess(html.index('id="poli-cppt-objektif"'), html.index('data-cppt-anatomi'))
        self.assertLess(html.index('data-cppt-anatomi'), html.index('id="poli-cppt-asesmen"'))

    def test_tanpa_penanda_tanpa_diagram(self):
        self.assertNotIn('data-cppt-anatomi', self.halaman())

    def test_halaman_hanya_baca_tetap_menampilkan_diagram(self):
        self.tandai(self.PENANDA, {**self.PENANDA, 'side': 'BACK', 'label': 'Bekas luka'})
        IgdAssessmentWorkflow.objects.filter(kunjungan=self.visit_b).update(status='FINAL')
        html = self.halaman()
        self.assertNotIn('data-poli-cppt-form', html)
        blok = self.blok(html)
        self.assertIn('tubuh-belakang', blok)
        self.assertIn('Bekas luka', blok)


# ── Batas ukuran masukan gabungan lampiran ───────────────────────────────────

class BatasMasukanTest(UnggahanBase):
    def test_total_masukan_terlalu_besar_ditolak_sebelum_berkas_dibaca(self):
        berkas = self.lampiran('a.png', buat_png())
        with mock.patch.object(lampiran_gabungan, 'MAKS_MASUKAN', 10), \
                mock.patch.object(lampiran_gabungan, 'sebagai_pdf') as baca:
            res = self.gabung([berkas.pk])
        self.assertEqual(res.status_code, 422)
        self.assertIn('terlalu besar', res.content.decode())
        baca.assert_not_called()
        self.assertEqual(lampiran_gabungan.MAKS_MASUKAN, 20 * 1024 * 1024)
