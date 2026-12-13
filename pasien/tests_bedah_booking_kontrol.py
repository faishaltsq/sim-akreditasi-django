"""Task 7.1: BookingKontrol Bedah dengan kapasitas dari JadwalDokterPoli."""
from datetime import time, timedelta

from django.db import IntegrityError, transaction
from django.test import override_settings
from django.urls import reverse
from django.utils import timezone

from pasien.models import (
    BookingKontrol, DischargeRecord, JadwalDokterPoli, KunjunganPasien, Pasien,
)
from pasien.services import kontrol_slot
from pasien.services.igd_assessment_workflow import save_step
from pasien.tests_bedah_step9 import Langkah9Bedah
from pasien.tests_poli_workflow import TEST_STORAGES

DOKTER = 'dr. Uji Bedah, Sp.B'


class BookingBase(Langkah9Bedah):
    def setUp(self):
        super().setUp()
        KunjunganPasien.objects.filter(pk=self.visit_b.pk).update(dpjp=DOKTER)
        self.visit_b.refresh_from_db()
        self.tanggal = timezone.localdate() + timedelta(days=7)

    def jadwal(self, **kw):
        data = dict(nama_dokter=DOKTER, poliklinik='POLI_BEDAH', hari_praktik='Setiap hari',
                    jam_mulai=time(8, 0), jam_selesai=time(12, 0), kuota_maksimal=3,
                    durasi_per_pasien_menit=15)
        data.update(kw)
        return JadwalDokterPoli.objects.create(**data)

    def booking(self, jadwal, status='BOOKED', pasien=None, tanggal=None, visit=None):
        return BookingKontrol.objects.create(
            kunjungan_asal=visit or self.visit_b, pasien=pasien or self.patient_b,
            unit=self.unit_b, jadwal=jadwal, tanggal=tanggal or self.tanggal,
            status=status, dibuat_oleh=self.dpjp_b)

    def pasien_lain(self, no):
        return Pasien.objects.create(no_rm=no, nama_lengkap=no, tanggal_lahir='1970-01-01',
                                     jenis_kelamin='L')

    def booking_pasien_lain(self, jadwal, no):
        lain = self.pasien_lain(no)
        visit = KunjunganPasien.objects.create(
            pasien=lain, no_kunjungan=f'V-{no}', jenis_kunjungan='RAJAL',
            tanggal_masuk=timezone.now(), unit_kerja=self.unit_b, poliklinik='POLI_BEDAH')
        return self.booking(jadwal, pasien=lain, visit=visit)

    def aktif(self):
        return BookingKontrol.objects.filter(kunjungan_asal=self.visit_b)


class KapasitasTest(BookingBase):
    def test_booking_dibuat_booked_bila_kuota_tersedia(self):
        self.jadwal()
        b = kontrol_slot.booking_dari_rencana(self.visit_b, self.dpjp_b, self.tanggal)
        self.assertEqual(b.status, 'BOOKED')
        self.assertEqual(b.tanggal, self.tanggal)
        self.assertEqual(b.unit, self.unit_b)
        self.assertEqual(b.dokter, self.dpjp_b)
        self.assertEqual(b.jam_estimasi, time(8, 0))

    def test_kuota_penuh_menghasilkan_tanpa_slot_dan_langkah_9_tetap_tersimpan(self):
        jadwal = self.jadwal(kuota_maksimal=1)
        self.booking_pasien_lain(jadwal, 'QA-BK-X1')
        wf = self.simpan9({'jadwal_kontrol_bedah': 'H7'})
        b = self.aktif().get()
        self.assertEqual(b.status, 'TANPA_SLOT')
        self.assertEqual(b.catatan, 'Kuota penuh atau dokter tidak praktik')
        self.assertIsNone(b.jam_estimasi)
        self.assertEqual(wf.draft_payload['9']['jadwal_kontrol_bedah'], 'H7')
        self.assertTrue(DischargeRecord.objects.get(kunjungan=self.visit_b).skdp_nomor)

    def test_dokter_tidak_praktik_menghasilkan_tanpa_slot(self):
        hari = ['Senin', 'Selasa', 'Rabu', 'Kamis', 'Jumat', 'Sabtu', 'Minggu']
        self.jadwal(hari_praktik=hari[(self.tanggal.weekday() + 1) % 7])
        b = kontrol_slot.booking_dari_rencana(self.visit_b, self.dpjp_b, self.tanggal)
        self.assertEqual(b.status, 'TANPA_SLOT')

    def test_tanpa_jadwal_dokter_menghasilkan_tanpa_slot(self):
        b = kontrol_slot.booking_dari_rencana(self.visit_b, self.dpjp_b, self.tanggal)
        self.assertEqual(b.status, 'TANPA_SLOT')
        self.assertIsNone(b.jadwal)

    def test_status_libur_tanpa_slot_tetapi_penuh_hari_h_diabaikan(self):
        jadwal = self.jadwal(status_ketersediaan='PENUH')
        self.assertEqual(kontrol_slot.sisa_kuota(jadwal, self.tanggal), 3)
        JadwalDokterPoli.objects.filter(pk=jadwal.pk).update(status_ketersediaan='LIBUR')
        jadwal.refresh_from_db()
        self.assertIsNone(kontrol_slot.sisa_kuota(jadwal, self.tanggal))

    def test_sisa_kuota_memperhitungkan_booking_aktif(self):
        jadwal = self.jadwal(kuota_maksimal=3)
        self.assertEqual(kontrol_slot.sisa_kuota(jadwal, self.tanggal), 3)
        self.booking(jadwal)
        self.assertEqual(kontrol_slot.sisa_kuota(jadwal, self.tanggal), 2)
        self.assertIsNone(kontrol_slot.sisa_kuota(None, self.tanggal))

    def test_status_batal_tidak_menghitung_kuota(self):
        jadwal = self.jadwal(kuota_maksimal=3)
        self.booking(jadwal, status='BATAL')
        self.assertEqual(kontrol_slot.sisa_kuota(jadwal, self.tanggal), 3)

    def test_jam_estimasi_bergeser_per_booking(self):
        jadwal = self.jadwal()
        self.booking_pasien_lain(jadwal, 'QA-BK-X2')
        b = kontrol_slot.booking_dari_rencana(self.visit_b, self.dpjp_b, self.tanggal)
        self.assertEqual(b.jam_estimasi, time(8, 15))

    def test_jadwal_kontrol_memetakan_nama_dokter_dan_poliklinik(self):
        self.assertIsNone(kontrol_slot.jadwal_kontrol(self.visit_b))
        jadwal = self.jadwal()
        self.jadwal(nama_dokter='dr. Lain', poliklinik='POLI_BEDAH')
        self.assertEqual(kontrol_slot.jadwal_kontrol(self.visit_b), jadwal)
        KunjunganPasien.objects.filter(pk=self.visit_b.pk).update(dpjp='')
        self.visit_b.refresh_from_db()
        self.assertIsNone(kontrol_slot.jadwal_kontrol(self.visit_b))


class KendalaTest(BookingBase):
    def test_booking_ganda_pasien_unit_tanggal_ditolak_basis_data(self):
        jadwal = self.jadwal()
        self.booking(jadwal)
        with self.assertRaises(IntegrityError), transaction.atomic():
            self.booking(jadwal)

    def test_batal_boleh_berdampingan_dengan_booking_aktif(self):
        jadwal = self.jadwal()
        self.booking(jadwal, status='BATAL')
        self.booking(jadwal)
        self.assertEqual(self.aktif().count(), 2)


class HookLangkah9Test(BookingBase):
    def test_simpan_langkah_9_memicu_booking_dan_skdp_tetap_terbit(self):
        self.jadwal()
        self.simpan9({'jadwal_kontrol_bedah': 'H7'})
        b = self.aktif().get()
        self.assertEqual((b.status, b.tanggal), ('BOOKED', self.tanggal))
        self.assertEqual(b.dibuat_oleh, self.dpjp_b)
        self.assertTrue(DischargeRecord.objects.get(kunjungan=self.visit_b).skdp_nomor)

    def test_simpan_ulang_tanggal_sama_tidak_menambah_baris(self):
        self.jadwal()
        self.simpan9({'jadwal_kontrol_bedah': 'H7'})
        pk = self.aktif().get().pk
        self.simpan9({'jadwal_kontrol_bedah': 'H7', 'rencana_terapi': 'ubah'})
        self.assertEqual(list(self.aktif().values_list('pk', 'status')), [(pk, 'BOOKED')])

    def test_ganti_tanggal_membatalkan_lama_dan_membuat_baru(self):
        self.jadwal()
        self.simpan9({'jadwal_kontrol_bedah': 'H7'})
        self.simpan9({'jadwal_kontrol_bedah': 'H14'})
        lama = self.aktif().get(tanggal=self.tanggal)
        baru = self.aktif().get(tanggal=timezone.localdate() + timedelta(days=14))
        self.assertEqual((lama.status, lama.catatan), ('BATAL', 'Tanggal kontrol diubah'))
        self.assertEqual(baru.status, 'BOOKED')

    def test_opsi_tanpa_tanggal_membatalkan_booking_saat_ini(self):
        self.jadwal()
        self.simpan9({'jadwal_kontrol_bedah': 'H7'})
        self.simpan9({'jadwal_kontrol_bedah': 'SESUAI_JADWAL_OPERASI'})
        self.assertEqual(list(self.aktif().values_list('status', flat=True)), ['BATAL'])

    def test_mengosongkan_rencana_kontrol_membatalkan_booking(self):
        self.jadwal()
        self.simpan9({'jadwal_kontrol_bedah': 'H7'})
        self.simpan9({'jadwal_kontrol_bedah': ''})
        self.assertEqual(list(self.aktif().values_list('status', flat=True)), ['BATAL'])

    def test_ganti_tanggal_manual_memindahkan_booking(self):
        self.jadwal()
        t1 = timezone.localdate() + timedelta(days=5)
        t2 = timezone.localdate() + timedelta(days=9)
        self.simpan9({'jadwal_kontrol_bedah': 'TANGGAL_MANUAL',
                      'tanggal_kontrol_manual': t1.isoformat()})
        self.simpan9({'tanggal_kontrol_manual': t2.isoformat()})
        self.assertEqual(self.aktif().get(tanggal=t1).status, 'BATAL')
        self.assertEqual(self.aktif().get(tanggal=t2).status, 'BOOKED')

    def test_opsi_tanpa_tanggal_tanpa_booking_tidak_membuat_baris(self):
        self.simpan9({'jadwal_kontrol_bedah': 'SESUAI_JADWAL_OPERASI'})
        self.assertFalse(self.aktif().exists())

    def test_booking_aktif_dari_kunjungan_lain_tidak_digandakan(self):
        jadwal = self.jadwal()
        visit_lain = KunjunganPasien.objects.create(
            pasien=self.patient_b, no_kunjungan='QA-BK-V2', jenis_kunjungan='RAJAL',
            tanggal_masuk=timezone.now(), unit_kerja=self.unit_b, poliklinik='POLI_BEDAH')
        ada = self.booking(jadwal, visit=visit_lain)
        b = kontrol_slot.booking_dari_rencana(self.visit_b, self.dpjp_b, self.tanggal)
        self.assertEqual(b.pk, ada.pk)
        self.assertEqual(BookingKontrol.objects.count(), 1)

    def test_unit_kosong_tidak_membuat_booking(self):
        KunjunganPasien.objects.filter(pk=self.visit_b.pk).update(unit_kerja=None)
        self.visit_b.refresh_from_db()
        self.assertIsNone(kontrol_slot.booking_dari_rencana(self.visit_b, self.dpjp_b, self.tanggal))

    def test_jantung_tidak_memicu_booking(self):
        self.jadwal()
        save_step(self.visit.pk, self.dpjp_user, 9, {'jadwal_kontrol': 'H7'}, 0,
                  service_line='RAJAL_JANTUNG')
        self.assertTrue(DischargeRecord.objects.filter(kunjungan=self.visit).exists())
        self.assertEqual(BookingKontrol.objects.count(), 0)

    @override_settings(STORAGES=TEST_STORAGES)
    def test_langkah_9_bedah_menampilkan_booking_saat_ini(self):
        self.jadwal()
        self.simpan9({'jadwal_kontrol_bedah': 'H7'})
        self.client.force_login(self.dpjp_b)
        resp = self.client.get(reverse('pasien:poli_workflow', args=[self.visit_b.pk]), {'step': 9})
        self.assertContains(resp, 'Booking kontrol')
        self.assertContains(resp, 'Dipesan')
        self.assertContains(resp, '08:00')
