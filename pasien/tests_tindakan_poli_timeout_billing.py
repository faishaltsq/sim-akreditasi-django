"""Task 5.2: mini time-out, sisi tindakan vs diagnosis, spesimen PA, dan tagihan tindakan poli bedah."""
import uuid
from decimal import Decimal
from pathlib import Path

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import IntegrityError, transaction
from django.urls import reverse
from django.utils import timezone

from akreditasi.models import UnitKerja
from django.contrib.auth.models import User
from klinis.models import (
    ItemPenunjang, KasusTersering, KasusTindakan, KelompokLayanan, MasterIcd9, ProfessionalCareGrant,
)
from akreditasi.models import AuditLog
from klinis.models import TarifPenunjang
from pasien.models import BillingItem, ConsentPenunjang, OrderPenunjang, PembatalanTagihan
from pasien.services import tindakan_poli
from pasien.services.igd_assessment_workflow import WorkflowConflict
from pasien.tests_tindakan_poli_master import TIMEOUT, TindakanBase
from pasien.tindakan_models import PemakaianBmhp, TindakanBedahPoli, TindakanPoliMaster

INVASIF = dict(master_kode='insisi-drainase-abses', kode_icd9='86.04')
EKSISI = dict(master_kode='eksisi-tumor-jinak', kode_icd9='83.39')


class MiniTimeOutTest(TindakanBase):
    def test_tindakan_invasif_tanpa_time_out_tidak_tersimpan(self):
        with self.assertRaises(ValidationError) as ctx:
            self.catat(timeout={}, **INVASIF)
        self.assertIn('mini_time_out', ctx.exception.message_dict)
        self.assertEqual(TindakanBedahPoli.objects.count(), 0)

    def test_setiap_butir_time_out_wajib_pasien_tindakan_sisi_alat(self):
        for butir in ('pasien', 'tindakan', 'sisi', 'alat'):
            with self.subTest(butir):
                with self.assertRaises(ValidationError) as ctx:
                    self.catat(timeout={**TIMEOUT, butir: False}, **INVASIF)
                self.assertIn('mini_time_out', ctx.exception.message_dict)
        self.assertEqual(TindakanBedahPoli.objects.count(), 0)

    def test_time_out_lengkap_tersimpan_dengan_waktu_dan_pencatat(self):
        t = self.catat(**INVASIF)
        self.assertTrue(t.invasif)
        self.assertTrue(all((t.timeout_pasien, t.timeout_tindakan, t.timeout_sisi, t.timeout_alat)))
        self.assertIsNotNone(t.timeout_at)
        self.assertEqual(t.timeout_oleh, self.dpjp_b)

    def test_perawat_asisten_dapat_mencatat_time_out(self):
        t = self.catat(user=self.nurse_b, **INVASIF)
        self.assertEqual(t.timeout_oleh, self.nurse_b)

    def test_tindakan_non_invasif_tidak_wajib_time_out(self):
        t = self.catat(timeout={})
        self.assertFalse(t.invasif)
        self.assertIsNone(t.timeout_at)

    def test_kendala_basis_data_menolak_invasif_tanpa_time_out(self):
        master = TindakanPoliMaster.objects.get(kode='insisi-drainase-abses')
        with self.assertRaises(IntegrityError), transaction.atomic():
            TindakanBedahPoli.objects.create(
                kunjungan=self.visit_b, permintaan_id=uuid.uuid4(), master=master, pelaksana='DPJP',
                invasif=True, dicatat_oleh=self.dpjp_b)


class SisiTindakanTest(TindakanBase):
    def test_sisi_tindakan_harus_sama_dengan_sisi_diagnosis(self):
        for diagnosis, tindakan, wajar in (('KANAN', 'KIRI', False), ('KIRI', 'KANAN', False),
                                           ('KANAN', 'KANAN', True), ('KIRI', 'KIRI', True),
                                           ('KANAN', 'BILATERAL', False), ('KANAN', 'MEDIAN', False)):
            with self.subTest(f'{diagnosis}/{tindakan}'):
                self.atur_langkah8('BEDAH_MINOR', diagnosis)
                if wajar:
                    t = self.catat(sisi=tindakan, **INVASIF)
                    t.delete()
                else:
                    with self.assertRaises(ValidationError) as ctx:
                        self.catat(sisi=tindakan, **INVASIF)
                    self.assertIn('sisi', ctx.exception.message_dict)

    def test_diagnosis_bilateral_mengizinkan_satu_sisi_dan_bilateral(self):
        self.atur_langkah8('BEDAH_MINOR', 'BILATERAL')
        for sisi in ('KANAN', 'KIRI', 'BILATERAL'):
            with self.subTest(sisi):
                self.catat(sisi=sisi, **INVASIF).delete()
        with self.assertRaises(ValidationError):
            self.catat(sisi='MEDIAN', **INVASIF)

    def test_diagnosis_tidak_berlaku_hanya_mengizinkan_median(self):
        self.atur_langkah8('BEDAH_MINOR', 'TIDAK_BERLAKU')
        self.catat(sisi='MEDIAN', **INVASIF)
        self.assertEqual(TindakanBedahPoli.objects.count(), 1)
        with self.assertRaises(ValidationError):
            self.catat(sisi='KANAN', master_kode='angkat-jahitan', kode_icd9='97.83')

    def test_invasif_wajib_sisi_dan_sisi_diagnosis_sudah_ditetapkan(self):
        with self.assertRaises(ValidationError):
            self.catat(sisi='', **INVASIF)
        self.atur_langkah8('BEDAH_MINOR', sisi=None)
        with self.assertRaises(ValidationError) as ctx:
            self.catat(**INVASIF)
        self.assertIn('Langkah 8', ' '.join(ctx.exception.message_dict['sisi']))
        self.assertEqual(TindakanBedahPoli.objects.count(), 0)

    def test_non_invasif_tanpa_sisi_diagnosis_tidak_diblokir(self):
        self.atur_langkah8('BEDAH_MINOR', sisi=None)
        t = self.catat(sisi='')
        self.assertEqual(t.sisi, '')

    def test_sisi_di_luar_pilihan_ditolak(self):
        with self.assertRaises(ValidationError):
            self.catat(sisi='ATAS')


class SpesimenPaTest(TindakanBase):
    def test_eksisi_dengan_kirim_pa_membuat_pesanan_dari_katalog(self):
        t = self.catat(kirim_pa=True, **EKSISI)
        order = t.pesanan_pa
        self.assertIsNotNone(order)
        self.assertEqual(order.kunjungan, self.visit_b)
        self.assertEqual(order.catalogue_item.kode, 'bedah-histopatologi-kecil')
        self.assertEqual(order.destination.code, 'PATOLOGI-MIKRO')
        self.assertEqual(order.ordered_by, self.dpjp_b)
        self.assertIn('Ekstirpasi / Eksisi Tumor Jinak', order.catatan_klinis)
        self.assertEqual(order.preparation['side'], 'Kanan (Dextra)')
        self.assertEqual(OrderPenunjang.objects.filter(kunjungan=self.visit_b).count(), 1)

    def test_pemicu_cepat_terpisah_idempoten(self):
        t = self.catat(**EKSISI)
        self.assertIsNone(t.pesanan_pa)
        pertama = tindakan_poli.kirim_jaringan_pa(t, self.dpjp_b, 'fnab')
        kedua = tindakan_poli.kirim_jaringan_pa(t, self.dpjp_b, 'fnab')
        self.assertEqual(pertama.pk, kedua.pk)
        self.assertEqual(pertama.catalogue_item.kode, 'bedah-fnab')
        self.assertEqual(OrderPenunjang.objects.filter(kunjungan=self.visit_b).count(), 1)

    def test_biopsi_juga_memicu_pa(self):
        t = self.catat(master_kode='sirkumsisi-biopsi-fnab', kode_icd9='86.11', kirim_pa=True)
        self.assertIsNotNone(t.pesanan_pa)

    def test_tindakan_tanpa_spesimen_tidak_dapat_mengirim_pa(self):
        with self.assertRaises(ValidationError):
            self.catat(kirim_pa=True, **INVASIF)
        t = self.catat(**INVASIF)
        with self.assertRaises(ValidationError):
            tindakan_poli.kirim_jaringan_pa(t, self.dpjp_b)
        self.assertEqual(OrderPenunjang.objects.filter(kunjungan=self.visit_b).count(), 0)

    def test_perawat_tidak_dapat_mengirim_pesanan_pa_dan_tidak_ada_yang_tersimpan(self):
        with self.assertRaises(PermissionDenied):
            self.catat(user=self.nurse_b, kirim_pa=True, **EKSISI)
        self.assertEqual((TindakanBedahPoli.objects.count(), OrderPenunjang.objects.count()), (0, 0))
        t = self.catat(user=self.nurse_b, **EKSISI)
        with self.assertRaises(PermissionDenied):
            tindakan_poli.kirim_jaringan_pa(t, self.nurse_b)

    def test_item_pa_di_luar_katalog_ditolak(self):
        with self.assertRaises(ValidationError):
            self.catat(kirim_pa=True, pa_item='darah-lengkap', **EKSISI)

    def test_katalog_belum_dimuat_menolak_tanpa_menyimpan_tindakan(self):
        from klinis.models import ItemPenunjang
        ItemPenunjang.objects.filter(kode__startswith='bedah-').update(active=False)
        with self.assertRaises(ValidationError):
            self.catat(kirim_pa=True, **EKSISI)
        self.assertEqual(TindakanBedahPoli.objects.count(), 0)


class ConsentPaDariTindakanTest(TindakanBase):
    """Informed consent tindakan yang sudah tercatat berlaku untuk pesanan PA-nya."""

    def setUp(self):
        super().setUp()
        TarifPenunjang.objects.create(
            item=ItemPenunjang.objects.get(kode='bedah-histopatologi-kecil'), penjamin='UMUM',
            nominal=Decimal('150000'), valid_from=timezone.localdate())

    def periksa_tercakup(self, order, tindakan):
        order.refresh_from_db()
        self.assertEqual(order.status, 'DIPROSES')
        self.assertIsNotNone(order.billing_item)
        self.assertEqual(order.billing_item.subtotal, Decimal('150000'))
        consent = ConsentPenunjang.objects.get(order=order)
        self.assertIn(f'informed consent tindakan poli #{tindakan.pk}', consent.pemberi)
        self.assertEqual(consent.diberikan_at, tindakan.informed_consent_at)
        self.assertEqual(consent.dicatat_oleh, tindakan.dicatat_oleh)
        self.assertTrue(AuditLog.objects.filter(
            model_name='ConsentPenunjang', object_repr=f'Order #{order.pk}').exists())

    def test_consent_tindakan_dipakai_saat_kirim_pa_langsung(self):
        t = self.catat(kirim_pa=True, **EKSISI)
        self.periksa_tercakup(t.pesanan_pa, t)

    def test_consent_tindakan_dipakai_pemicu_cepat(self):
        t = self.catat(**EKSISI)
        order = tindakan_poli.kirim_jaringan_pa(t, self.dpjp_b)
        self.periksa_tercakup(order, t)
        tindakan_poli.kirim_jaringan_pa(t, self.dpjp_b)
        self.assertEqual(ConsentPenunjang.objects.count(), 1)
        self.assertEqual(BillingItem.objects.filter(nama_item__startswith='Pemeriksaan').count(), 1)

    def test_tanpa_consent_tindakan_pesanan_tetap_menunggu(self):
        t = self.catat(**EKSISI)
        TindakanBedahPoli.objects.filter(pk=t.pk).update(informed_consent=False, informed_consent_at=None)
        order = tindakan_poli.kirim_jaringan_pa(t, self.dpjp_b)
        order.refresh_from_db()
        self.assertEqual(order.status, 'DRAFT')
        self.assertIsNone(order.billing_item)
        self.assertEqual(ConsentPenunjang.objects.count(), 0)


class TagihanBase(TindakanBase):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        kelompok = KelompokLayanan.objects.create(kode='BEDAH-UJI', nama='Bedah Uji', unit_kerja=cls.unit_b)
        kasus = KasusTersering.objects.create(kelompok=kelompok, urutan=1)
        for kode, umum, bpjs in (('96.59', '100000', '60000'), ('86.04', '300000', '250000')):
            KasusTindakan.objects.create(
                kasus=kasus, icd9=MasterIcd9.objects.get(kode=kode), urutan=1,
                tarif_umum=Decimal(umum), tarif_bpjs=Decimal(bpjs))

    def penjamin(self, nilai):
        self.visit_b.penjamin = nilai
        self.visit_b.save(update_fields=['penjamin'])

    def beri_hak_void(self, user=None):
        reviewer = User.objects.create_user(f'peninjau-{uuid.uuid4().hex[:6]}')
        ProfessionalCareGrant.objects.create(
            user=user or self.dpjp_b, unit=self.unit_b, capability='VOID_UNPAID_CHARGE',
            valid_from=timezone.localdate(), valid_until=timezone.localdate(), is_active=True,
            source_version='uji-fase5', reviewed_by=reviewer, reviewed_at=timezone.now())


class TagihanPenjaminTest(TagihanBase):
    def test_tagihan_jasa_umum_memakai_tarif_umum(self):
        self.penjamin('UMUM')
        t = self.catat()
        item = t.tindakan_asesmen.billing_item
        self.assertEqual((item.harga_satuan, item.kategori, item.sumber), (Decimal('100000.00'), 'JASA_MEDIS', 'TINDAKAN'))
        self.assertEqual(item.kunjungan, self.visit_b)
        self.assertEqual(t.tindakan_asesmen.financial_status, 'POSTED')
        self.assertEqual(tindakan_poli.status_tagihan(t), 'Ditagihkan')

    def test_tagihan_jasa_bpjs_memakai_tarif_bpjs(self):
        self.penjamin('BPJS')
        t = self.catat()
        self.assertEqual(t.tindakan_asesmen.billing_item.harga_satuan, Decimal('60000.00'))
        self.assertEqual(t.tindakan_asesmen.tarif_penjamin, 'BPJS')

    def test_tanpa_tarif_master_tidak_ada_tagihan_dan_ditandai(self):
        t = self.catat(master_kode='angkat-jahitan', kode_icd9='97.83')
        self.assertIsNone(t.tindakan_asesmen.billing_item_id)
        self.assertEqual(t.tindakan_asesmen.financial_status, 'PENDING')
        self.assertEqual(tindakan_poli.status_tagihan(t), 'Tarif belum ditetapkan')
        self.assertFalse(BillingItem.objects.filter(kunjungan=self.visit_b).exists())

    def test_tindakan_dengan_kode_sama_tidak_dicatat_dua_kali(self):
        self.catat()
        with self.assertRaises(ValidationError) as ctx:
            self.catat()
        self.assertIn('kode_icd9', ctx.exception.message_dict)
        self.assertEqual(BillingItem.objects.filter(kunjungan=self.visit_b).count(), 1)

    def test_dua_tindakan_berbeda_masing_masing_punya_tagihan(self):
        self.penjamin('UMUM')
        self.catat()
        self.catat(**INVASIF)
        harga = sorted(BillingItem.objects.filter(kunjungan=self.visit_b).values_list('harga_satuan', flat=True))
        self.assertEqual(harga, [Decimal('100000.00'), Decimal('300000.00')])

    def test_bmhp_bertarif_masuk_tagihan_dan_tanpa_harga_ditandai(self):
        from klinis.models import ProdukFarmasi
        ProdukFarmasi.objects.filter(kode='bmhp-bedah-kassa').update(price=Decimal('2000'))
        t = self.catat(bmhp=[{'produk_id': self.produk('kassa').pk, 'jumlah': '3'},
                             {'produk_id': self.produk('antiseptik').pk, 'jumlah': '1'}])
        ditagih = {p.produk.nama: p.billing_item for p in t.pemakaian.select_related('produk', 'billing_item')}
        kassa = ditagih['Kassa steril']
        self.assertEqual((kassa.kategori, kassa.kuantitas, kassa.harga_satuan, kassa.subtotal),
                         ('OBAT', Decimal('3.00'), Decimal('2000.00'), Decimal('6000.00')))
        self.assertIsNone(ditagih['Antiseptik'])

    def test_kunjungan_bedah_lain_tidak_terpengaruh(self):
        lain = self.pasien_lain('QA-TND-TAGIH')
        self.atur_langkah8()
        self.catat()
        self.assertFalse(BillingItem.objects.filter(kunjungan=lain).exists())


class VoidTindakanTest(TagihanBase):
    def siapkan(self):
        from klinis.models import ProdukFarmasi
        ProdukFarmasi.objects.filter(kode='bmhp-bedah-kassa').update(price=Decimal('2000'))
        self.penjamin('UMUM')
        self.isi_stok('kassa', '10')
        return self.catat(bmhp=[{'produk_id': self.produk('kassa').pk, 'jumlah': '3'}])

    def test_void_menyimpan_baris_dan_jejak_audit_untuk_jasa_dan_bmhp(self):
        t = self.siapkan()
        self.beri_hak_void()
        hasil = tindakan_poli.batalkan_tagihan(self.dpjp_b, t.pk, uuid.uuid4(), 'Tindakan tidak jadi dilakukan')
        self.assertEqual(len(hasil['billing_ids']), 2)
        t.tindakan_asesmen.refresh_from_db()
        self.assertEqual(t.tindakan_asesmen.financial_status, 'VOID')
        items = BillingItem.objects.filter(kunjungan=self.visit_b)
        self.assertEqual(items.count(), 2)
        self.assertTrue(all(i.is_void and i.subtotal == 0 for i in items))
        self.assertEqual(PembatalanTagihan.objects.count(), 2)
        self.assertEqual(sorted(PembatalanTagihan.objects.values_list('amount', flat=True)),
                         [Decimal('6000.00'), Decimal('100000.00')])
        self.assertEqual(tindakan_poli.status_tagihan(t), 'Tagihan dibatalkan')

    def test_void_tidak_mengembalikan_stok(self):
        t = self.siapkan()
        self.beri_hak_void()
        tindakan_poli.batalkan_tagihan(self.dpjp_b, t.pk, uuid.uuid4(), 'Tindakan tidak jadi dilakukan')
        from pasien.tindakan_models import StokDepo
        self.assertEqual(StokDepo.objects.get().jumlah, Decimal('7.00'))

    def test_void_dikirim_ulang_dengan_id_sama_tidak_menggandakan(self):
        t = self.siapkan()
        self.beri_hak_void()
        kunci = uuid.uuid4()
        tindakan_poli.batalkan_tagihan(self.dpjp_b, t.pk, kunci, 'Tindakan tidak jadi dilakukan')
        tindakan_poli.batalkan_tagihan(self.dpjp_b, t.pk, kunci, 'Tindakan tidak jadi dilakukan')
        self.assertEqual(PembatalanTagihan.objects.count(), 2)

    def test_void_dengan_id_lain_setelah_dibatalkan_ditolak(self):
        t = self.siapkan()
        self.beri_hak_void()
        tindakan_poli.batalkan_tagihan(self.dpjp_b, t.pk, uuid.uuid4(), 'Tindakan tidak jadi dilakukan')
        with self.assertRaises(WorkflowConflict):
            tindakan_poli.batalkan_tagihan(self.dpjp_b, t.pk, uuid.uuid4(), 'Alasan lain lagi')

    def test_tanpa_hak_koreksi_ditolak(self):
        t = self.siapkan()
        with self.assertRaises(PermissionDenied):
            tindakan_poli.batalkan_tagihan(self.dpjp_b, t.pk, uuid.uuid4(), 'Koreksi tanpa wewenang')
        self.assertFalse(BillingItem.objects.filter(kunjungan=self.visit_b, is_void=True).exists())

    def test_alasan_wajib(self):
        t = self.siapkan()
        self.beri_hak_void()
        with self.assertRaises(ValidationError):
            tindakan_poli.batalkan_tagihan(self.dpjp_b, t.pk, uuid.uuid4(), 'x')
        self.assertFalse(BillingItem.objects.filter(kunjungan=self.visit_b, is_void=True).exists())

    def test_tindakan_belum_ditagihkan_tidak_dapat_di_void(self):
        t = self.catat(master_kode='angkat-jahitan', kode_icd9='97.83')
        self.beri_hak_void()
        with self.assertRaises(WorkflowConflict):
            tindakan_poli.batalkan_tagihan(self.dpjp_b, t.pk, uuid.uuid4(), 'Tidak ada tagihan')

    def test_hapus_langsung_baris_tagihan_ditolak(self):
        t = self.siapkan()
        with self.assertRaises(ValidationError):
            t.tindakan_asesmen.billing_item.delete()
        with self.assertRaises(ValidationError):
            BillingItem.objects.get(kategori='OBAT', kunjungan=self.visit_b).delete()


class PanelDanHttpTest(TagihanBase):
    def langkah9(self, user=None, visit=None):
        self.client.force_login(user or self.dpjp_b)
        visit = visit or self.visit_b
        res = self.client.get(reverse('pasien:poli_workflow', args=[visit.pk]) + '?step=9')
        self.assertEqual(res.status_code, 200)
        return res.content.decode()

    def post_simpan(self, user=None, **tambahan):
        data = {'permintaan_id': str(uuid.uuid4()), 'master_kode': 'perawatan-luka-sederhana',
                'pelaksana': 'DPJP', 'kode_icd9': '96.59', 'sisi': 'KANAN', 'regio': 'Lengan',
                'jumlah_lesi': '1'}
        data.update(tambahan)
        self.client.force_login(user or self.dpjp_b)
        return self.client.post(reverse('pasien:tindakan_bedah_simpan', args=[self.visit_b.pk]), data)

    def test_panel_selalu_tampil_dan_formulir_mengikuti_klasifikasi(self):
        self.assertIn('data-poli-tindakan-bedah', self.langkah9())
        for kode, ada_formulir in (('KONSERVATIF', True), ('OPERASI_ELEKTIF', True),
                                   ('OPERASI_CITO', False)):
            with self.subTest(kode):
                self.atur_langkah8(kode)
                html = self.langkah9()
                self.assertIn('data-poli-tindakan-bedah', html)
                self.assertEqual('data-poli-tindakan-master=' in html, ada_formulir)
                self.assertNotIn('data-poli-timeout', html)

    def test_panel_memuat_sembilan_master_dan_time_out_untuk_invasif(self):
        html = self.langkah9()
        self.assertEqual(html.count('data-poli-tindakan-master='), 9)
        self.assertEqual(html.count('data-poli-timeout'), 5)
        self.assertIn('Mini time-out poli (SKP 4)', html)

    def test_halaman_jantung_tidak_memuat_panel(self):
        self.client.force_login(self.dpjp_user)
        res = self.client.get(reverse('pasien:poli_workflow', args=[self.visit.pk]) + '?step=9')
        self.assertNotContains(res, 'data-poli-tindakan-bedah')

    def test_template_tanpa_em_dash(self):
        isi = (Path(__file__).resolve().parent.parent / 'templates/pasien/_poli_tindakan_bedah.html').read_text(
            encoding='utf-8')
        self.assertNotIn('—', isi)

    def test_simpan_lewat_form(self):
        res = self.post_simpan()
        self.assertEqual(res.status_code, 302)
        self.assertIn('step=9', res['Location'])
        self.assertEqual(self.visit_b.tindakan_bedah_poli.count(), 1)
        html = self.client.get(res['Location']).content.decode()
        self.assertIn('data-poli-tindakan-daftar', html)
        self.assertIn('Perawatan Luka Sederhana', html)

    def test_galat_validasi_tampil_sebagai_pesan_dan_tidak_menyimpan(self):
        res = self.post_simpan(master_kode='eksisi-tumor-jinak', kode_icd9='83.39', pelaksana='PERAWAT',
                               user=self.nurse_b)
        self.assertEqual(res.status_code, 302)
        self.assertEqual(self.visit_b.tindakan_bedah_poli.count(), 0)
        self.assertIn('asistensi', self.client.get(res['Location']).content.decode())

    def test_kirim_ulang_form_yang_sama_tidak_menggandakan(self):
        permintaan = str(uuid.uuid4())
        self.post_simpan(permintaan_id=permintaan)
        self.post_simpan(permintaan_id=permintaan)
        self.assertEqual(self.visit_b.tindakan_bedah_poli.count(), 1)

    def test_apoteker_dan_perawat_jantung_ditolak(self):
        self.assertEqual(self.post_simpan(user=self.apoteker_b).status_code, 403)
        self.assertEqual(self.post_simpan(user=self.nurse).status_code, 403)

    def test_kunjungan_jantung_tidak_dapat_dicatat_lewat_alamat_ini(self):
        self.client.force_login(self.dpjp_user)
        res = self.client.post(reverse('pasien:tindakan_bedah_simpan', args=[self.visit.pk]), {})
        self.assertIn(res.status_code, (403, 404))

    def test_hanya_metode_post(self):
        self.client.force_login(self.dpjp_b)
        self.assertEqual(self.client.get(reverse('pasien:tindakan_bedah_simpan', args=[self.visit_b.pk])).status_code, 405)

    def test_pa_dan_void_lewat_form(self):
        self.penjamin('UMUM')
        self.post_simpan(master_kode='insisi-drainase-abses', kode_icd9='86.04', sisi='KANAN',
                         timeout_pasien='on', timeout_tindakan='on', timeout_sisi='on', timeout_alat='on',
                         informed_consent='on')
        t = self.visit_b.tindakan_bedah_poli.get()
        self.assertEqual(t.tindakan_asesmen.financial_status, 'POSTED')
        self.beri_hak_void()
        res = self.client.post(reverse('pasien:tindakan_bedah_batal', args=[self.visit_b.pk, t.pk]),
                               {'request_id': str(uuid.uuid4()), 'alasan': 'Pasien menolak tindakan'})
        self.assertEqual(res.status_code, 302)
        t.tindakan_asesmen.refresh_from_db()
        self.assertEqual(t.tindakan_asesmen.financial_status, 'VOID')

    def test_tindakan_kunjungan_lain_tidak_dapat_diakses_lewat_alamat_kunjungan_ini(self):
        lain = self.pasien_lain('QA-TND-LAIN3')
        self.atur_langkah8()
        t = self.catat()
        self.client.force_login(self.dpjp_b)
        res = self.client.post(reverse('pasien:tindakan_bedah_batal', args=[lain.pk, t.pk]),
                               {'request_id': str(uuid.uuid4()), 'alasan': 'Salah kunjungan'})
        self.assertEqual(res.status_code, 404)
