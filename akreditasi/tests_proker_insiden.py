"""Tes tenggat insiden, grading, pemicu RTL, rekap, dan isian waktu diketahui (Task 4.2)."""
import datetime as dt

from django.core.exceptions import PermissionDenied
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from akreditasi.models import AuditLog
from akreditasi.proker_services.insiden import (
    TENGGAT_INVESTIGASI, GradingDitolak, beri_grading, insiden_pemicu_rtl, ketepatan_lapor,
    rekap_insiden, status_investigasi_tenggat,
)
from akreditasi.risiko_models import InsidenKeselamatan
from akreditasi.tests_utils import login, make_unit, make_user

AWAL = timezone.make_aware(dt.datetime(2027, 1, 5, 8, 0))
TAHUN = 2027


def buat_insiden(**kwargs):
    data = dict(
        tanggal_kejadian=dt.date(TAHUN, 1, 5), jenis_insiden='KNC', tingkat_keparahan='MINOR',
        lokasi_kejadian='Bangsal', deskripsi_kejadian='Uji')
    data.update(kwargs)
    return InsidenKeselamatan.objects.create(**data)


class KetepatanLaporTests(TestCase):
    def test_lapor_48_jam(self):
        batas = AWAL + dt.timedelta(hours=48)
        kasus = (
            (AWAL, batas, 'TEPAT'),
            (AWAL, batas + dt.timedelta(minutes=1), 'TERLAMBAT'),
            (None, batas, 'TIDAK_DAPAT_DINILAI'),
        )
        for diketahui, dilaporkan, hasil in kasus:
            insiden = InsidenKeselamatan(diketahui_at=diketahui, dilaporkan_at=dilaporkan)
            self.assertEqual(ketepatan_lapor(insiden), hasil)


class TenggatInvestigasiTests(TestCase):
    def test_tenggat_per_grading(self):
        self.assertEqual(TENGGAT_INVESTIGASI, {
            'BIRU': (7, 'Investigasi sederhana'), 'HIJAU': (14, 'Investigasi sederhana'),
            'KUNING': (45, 'RCA'), 'MERAH': (45, 'RCA')})
        for grading, (hari, jenis) in TENGGAT_INVESTIGASI.items():
            insiden = InsidenKeselamatan(grading=grading, grading_at=AWAL)
            self.assertEqual(
                status_investigasi_tenggat(insiden, AWAL),
                {'batas': AWAL + dt.timedelta(days=hari), 'terlambat': False, 'jenis': jenis})

    def test_tanpa_grading_tanpa_batas(self):
        self.assertEqual(
            status_investigasi_tenggat(InsidenKeselamatan(grading=''), AWAL),
            {'batas': None, 'terlambat': False, 'jenis': None})

    def test_terlambat_dihitung_saat_dibaca(self):
        batas = AWAL + dt.timedelta(days=7)
        detik = dt.timedelta(seconds=1)
        insiden = InsidenKeselamatan(grading='BIRU', grading_at=AWAL)
        self.assertFalse(status_investigasi_tenggat(insiden, batas)['terlambat'])
        self.assertTrue(status_investigasi_tenggat(insiden, batas + detik)['terlambat'])
        for selesai, terlambat in ((batas - detik, False), (batas, False), (batas + detik, True)):
            insiden.investigasi_selesai_at = selesai
            self.assertEqual(
                status_investigasi_tenggat(insiden, batas + dt.timedelta(days=30))['terlambat'],
                terlambat)

    def test_sekarang_bawaan_adalah_waktu_saat_dibaca(self):
        lama = InsidenKeselamatan(grading='BIRU', grading_at=timezone.now() - dt.timedelta(days=8))
        baru = InsidenKeselamatan(grading='BIRU', grading_at=timezone.now())
        self.assertTrue(status_investigasi_tenggat(lama)['terlambat'])
        self.assertFalse(status_investigasi_tenggat(baru)['terlambat'])

    def test_selesai_tanpa_waktu_selesai_tidak_dinilai_terlambat(self):
        # Data lama: sudah SELESAI sebelum waktu selesai dicatat.
        insiden = InsidenKeselamatan(
            grading='BIRU', grading_at=AWAL, status_investigasi='SELESAI')
        hasil = status_investigasi_tenggat(insiden, AWAL + dt.timedelta(days=400))
        self.assertFalse(hasil['terlambat'])


class GradingTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.induk = make_unit('INST-42', 'Instalasi 42', jenjang_proker=3)
        cls.unit = make_unit('RU-42', 'Ruang 42', jenjang_proker=4, induk_proker=cls.induk)
        cls.lain = make_unit('LAIN-42', 'Unit Lain 42', jenjang_proker=4)
        cls.kepala = make_user('t42_kepala', 'KEPALA_UNIT', unit=cls.unit)
        cls.kepala_induk = make_user('t42_induk', 'KEPALA_UNIT', unit=cls.induk)
        cls.kepala_lain = make_user('t42_lain', 'KEPALA_UNIT', unit=cls.lain)
        cls.staf = make_user('t42_staf', 'STAF', unit=cls.unit)
        cls.super = make_user('t42_super', 'SUPER_ADMIN')
        cls.super.is_superuser = True
        cls.super.save()

    def setUp(self):
        self.insiden = buat_insiden(unit=self.unit, lokasi_kejadian='Kamar Tn. Rahasia')

    def test_grading_hanya_kepala_unit_terkait(self):
        for user in (self.kepala_lain, self.staf, self.super):
            with self.assertRaises(PermissionDenied) as galat:
                beri_grading(self.insiden, 'BIRU', user)
            self.assertIsInstance(galat.exception, GradingDitolak)
        self.insiden.refresh_from_db()
        self.assertEqual(self.insiden.grading, '')
        self.assertFalse(AuditLog.objects.filter(model_name='InsidenKeselamatan').exists())
        for user, grading in ((self.kepala, 'BIRU'), (self.kepala_induk, 'HIJAU')):
            beri_grading(self.insiden, grading, user)
            self.insiden.refresh_from_db()
            self.assertEqual((self.insiden.grading, self.insiden.grading_oleh), (grading, user))

    def test_insiden_tanpa_unit_tidak_dapat_digrading(self):
        insiden = buat_insiden()
        kepala_tanpa_unit = make_user('t42_tanpa', 'KEPALA_UNIT')
        for user in (self.kepala, kepala_tanpa_unit):
            with self.assertRaises(PermissionDenied):
                beri_grading(insiden, 'BIRU', user)

    def test_grading_tidak_dikenal_ditolak(self):
        for nilai in ('', 'UNGU', None):
            with self.assertRaises(GradingDitolak) as galat:
                beri_grading(self.insiden, nilai, self.kepala)
            self.assertNotIsInstance(galat.exception, PermissionDenied)
            self.assertIn('grading', str(galat.exception).lower())
        self.insiden.refresh_from_db()
        self.assertIsNone(self.insiden.grading_at)

    def test_grading_menyetel_waktu_dan_audit_tanpa_identitas(self):
        sebelum = timezone.now()
        beri_grading(self.insiden, 'KUNING', self.kepala)
        self.assertEqual(self.insiden.grading, 'KUNING')  # objek pemanggil ikut diperbarui
        self.insiden.refresh_from_db()
        self.assertGreaterEqual(self.insiden.grading_at, sebelum)
        catatan = AuditLog.objects.get(model_name='InsidenKeselamatan')
        self.assertEqual((catatan.user, catatan.aksi), (self.kepala, 'UPDATE'))
        self.assertEqual(catatan.object_repr, f'Insiden #{self.insiden.pk} (KNC)')
        self.assertEqual(catatan.detail, 'Grading risiko: (belum ada) -> KUNING')
        self.assertNotIn('Rahasia', catatan.object_repr + catatan.detail)

    def test_grading_sama_tidak_mengubah_apa_pun(self):
        beri_grading(self.insiden, 'KUNING', self.kepala)
        InsidenKeselamatan.objects.filter(pk=self.insiden.pk).update(grading_at=AWAL)
        beri_grading(self.insiden, 'KUNING', self.kepala_induk)
        self.insiden.refresh_from_db()
        self.assertEqual((self.insiden.grading_oleh, self.insiden.grading_at), (self.kepala, AWAL))
        self.assertEqual(AuditLog.objects.filter(model_name='InsidenKeselamatan').count(), 1)

    def test_grading_berbeda_mencatat_nilai_lama_dan_baru(self):
        beri_grading(self.insiden, 'KUNING', self.kepala)
        lalu = timezone.now() - dt.timedelta(days=10)
        InsidenKeselamatan.objects.filter(pk=self.insiden.pk).update(grading_at=lalu)
        beri_grading(self.insiden, 'MERAH', self.kepala_induk)
        self.insiden.refresh_from_db()
        self.assertEqual(self.insiden.grading_oleh, self.kepala_induk)
        self.assertGreater(self.insiden.grading_at, lalu)
        self.assertEqual(
            AuditLog.objects.filter(model_name='InsidenKeselamatan').latest('pk').detail,
            'Grading risiko: KUNING -> MERAH')

    def test_grading_tidak_menimpa_isian_lain(self):
        basi = InsidenKeselamatan.objects.get(pk=self.insiden.pk)
        InsidenKeselamatan.objects.filter(pk=basi.pk).update(status_investigasi='INVESTIGASI')
        beri_grading(basi, 'BIRU', self.kepala)
        self.insiden.refresh_from_db()
        self.assertEqual(self.insiden.status_investigasi, 'INVESTIGASI')


class RekapDanPemicuTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.unit = make_unit('BGS-42', 'Bangsal 42', level=4)
        cls.anak = make_unit('BGS-42A', 'Sub 42', level=5, parent=cls.unit)
        cls.lain = make_unit('LAIN-42B', 'Lain 42', level=4)

    def test_label_kpc_di_rekap(self):
        buat_insiden(unit=self.unit, jenis_insiden='KPC')
        rekap = rekap_insiden(self.unit, TAHUN)
        kunci = next(iter(rekap))
        self.assertEqual((kunci, rekap[kunci]), ('KPC', 1))
        self.assertEqual(
            dict(InsidenKeselamatan.JENIS_CHOICES)[kunci], 'KPC: Kondisi Potensial Cedera')

    def test_pemicu_rtl_hanya_kuning_dan_merah_dalam_cakupan(self):
        kuning = buat_insiden(unit=self.unit, grading='KUNING')
        merah = buat_insiden(unit=self.anak, grading='MERAH')
        for grading in ('', 'BIRU', 'HIJAU'):
            buat_insiden(unit=self.unit, grading=grading)
        buat_insiden(unit=self.lain, grading='MERAH')
        buat_insiden(unit=self.unit, grading='MERAH',
                     tanggal_kejadian=dt.date(TAHUN - 1, 12, 31))
        self.assertCountEqual(insiden_pemicu_rtl(self.unit, TAHUN), [kuning, merah])


class WaktuSelesaiInvestigasiTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.user = make_user('t42_status', 'ADMIN_RS')

    def setUp(self):
        login(self.client, self.user)
        self.insiden = buat_insiden()

    def ubah(self, status):
        jawab = self.client.post(
            reverse('akreditasi:insiden_update_status', args=[self.insiden.pk]),
            {'status_investigasi': status})
        self.assertEqual(jawab.status_code, 302)
        self.insiden.refresh_from_db()
        return self.insiden.investigasi_selesai_at

    def test_selesai_mengisi_waktu_sekali(self):
        sebelum = timezone.now()
        self.assertIsNone(self.ubah('INVESTIGASI'))
        waktu = self.ubah('SELESAI')
        self.assertGreaterEqual(waktu, sebelum)
        self.assertEqual(self.ubah('SELESAI'), waktu)

    def test_keluar_dari_selesai_mengosongkan_waktu(self):
        self.ubah('SELESAI')
        self.assertIsNone(self.ubah('INVESTIGASI'))

    def test_selesai_lama_tanpa_waktu_tidak_diisi_saat_disimpan_ulang(self):
        InsidenKeselamatan.objects.filter(pk=self.insiden.pk).update(status_investigasi='SELESAI')
        self.assertIsNone(self.ubah('SELESAI'))


class WaktuDiketahuiTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.unit = make_unit('IGD-42', 'IGD 42')
        cls.user = make_user('t42_pelapor', 'STAF', unit=cls.unit)

    def setUp(self):
        login(self.client, self.user)
        self.url = reverse('akreditasi:insiden_lapor')

    def isian(self, **kwargs):
        data = {
            'unit': str(self.unit.pk), 'tanggal_kejadian': '2026-03-01',
            'jenis_insiden': 'KTC', 'tingkat_keparahan': 'MINOR',
            'lokasi_kejadian': 'Ruang <Obat>', 'deskripsi_kejadian': 'Kronologi uji',
            'tindakan_segera': 'Observasi', 'pasien_terpapar': 'on',
        }
        data.update(kwargs)
        return data

    def test_formulir_menanyakan_waktu_diketahui(self):
        jawab = self.client.get(self.url)
        self.assertContains(jawab, 'Waktu insiden diketahui')
        self.assertContains(jawab, 'type="datetime-local" name="diketahui_at"')

    def test_waktu_diketahui_disimpan_menurut_zona_waktu_proyek(self):
        jawab = self.client.post(self.url, self.isian(diketahui_at='2026-03-01T14:30'))
        self.assertEqual(jawab.status_code, 302)
        insiden = InsidenKeselamatan.objects.get()
        self.assertEqual(
            insiden.diketahui_at, dt.datetime(2026, 3, 1, 7, 30, tzinfo=dt.timezone.utc))
        self.assertTrue(insiden.pelapor_anonim)

    def test_waktu_diketahui_boleh_kosong(self):
        jawab = self.client.post(self.url, self.isian(diketahui_at=''))
        self.assertEqual(jawab.status_code, 302)
        self.assertIsNone(InsidenKeselamatan.objects.get().diketahui_at)

    def test_waktu_masa_depan_atau_format_salah_ditolak_isian_tetap(self):
        besok = timezone.localtime() + dt.timedelta(days=1)
        kasus = (
            (besok.strftime('%Y-%m-%dT%H:%M'), 'tidak boleh di masa depan'),
            ('2026-03-01', 'Format waktu insiden diketahui tidak dikenali'),
            ('2026-13-01T10:00', 'Format waktu insiden diketahui tidak dikenali'),
        )
        for nilai, pesan in kasus:
            jawab = self.client.post(self.url, self.isian(diketahui_at=nilai))
            self.assertContains(jawab, pesan)
            for potongan in (
                    f'<option value="{self.unit.pk}" selected>',
                    '<option value="KTC" selected>', '<option value="MINOR" selected>',
                    'value="2026-03-01"', 'value="Ruang &lt;Obat&gt;"', f'value="{nilai}"',
                    '>Kronologi uji</textarea>', '>Observasi</textarea>',
                    'style="border-color:#dc2626;" checked>'):
                self.assertContains(jawab, potongan)
        self.assertFalse(InsidenKeselamatan.objects.exists())
