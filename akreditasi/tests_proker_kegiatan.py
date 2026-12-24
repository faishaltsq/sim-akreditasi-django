"""Tes layanan Tahap 7: kegiatan, RAB, matriks Gantt, usulan kegiatan, dan EP warisan."""
from decimal import Decimal
from unittest import mock

from django.core.exceptions import ValidationError
from django.db import connection
from django.db.models.query import QuerySet
from django.test import TestCase
from django.test.utils import CaptureQueriesContext

from akreditasi.models import AuditLog, Category, Framework, IndikatorMutu, StandardItem
from akreditasi.proker_models import (
    ItemRAB, KegiatanProker, MasalahUnit, ProgramIndikator, ProgramKerja, SasaranBSC,
)
from akreditasi.proker_services import kegiatan as layanan
from akreditasi.proker_services.alur import jalankan_aksi, peringatan_ajukan
from akreditasi.proker_services.program import buat_program, warisan
from akreditasi.risiko_models import RisikoUnit
from akreditasi.tests_utils import make_unit, make_user


class Dasar(TestCase):
    def setUp(self):
        self.l1 = make_unit('K52-RS', 'RS', level=1, jenjang_proker=1)
        self.l2 = make_unit('K52-BID', 'Bidang', level=2, jenjang_proker=2, induk_proker=self.l1)
        self.l3 = make_unit('K52-IRIN', 'Instalasi', level=3, jenjang_proker=3, induk_proker=self.l2)
        self.l4 = make_unit('K52-A', 'Bangsal A', level=4, jenjang_proker=4, induk_proker=self.l3)
        self.l4b = make_unit('K52-B', 'Bangsal B', level=4, jenjang_proker=4, induk_proker=self.l3)
        self.admin = make_user('k52_adm', 'ADMIN_RS')
        self.k3 = make_user('k52_k3', 'KEPALA_UNIT', unit=self.l3)
        self.k4 = make_user('k52_k4', 'KEPALA_UNIT', unit=self.l4)
        self.lain = make_user('k52_lain', 'KEPALA_UNIT', unit=self.l4b)
        self.program = buat_program(self.l4, 2027, self.admin)

    def keg(self, program=None, **isi):
        return KegiatanProker.objects.create(program=program or self.program, **isi)

    def item(self, kegiatan, volume='1', harga='1000'):
        return ItemRAB.objects.create(
            kegiatan=kegiatan, uraian='Barang', satuan='buah',
            volume=Decimal(volume), harga_satuan=Decimal(harga))

    def imut(self, kode='IMU-K52', status='DISETUJUI', masalah=None, program=None):
        indikator = IndikatorMutu.objects.create(
            nama_indikator=f'Indikator {kode}', kode_indikator=kode, unit=self.l4, jenis='IMU',
            target_nilai=100)
        return ProgramIndikator.objects.create(
            program=program or self.program, indikator=indikator, status_penetapan=status,
            masalah=masalah)

    def risiko(self, rencana):
        return RisikoUnit.objects.create(
            unit=self.l4, tahun=2027, periode='TAHUNAN', kategori_risiko='KLINIS',
            jenis_risiko='Jatuh', deskripsi_risiko='Pasien jatuh', dampak=3, probabilitas=3,
            strategi_mitigasi='KURANGI', rencana_aksi=rencana, pj_mitigasi='Kepala')


class RabTests(Dasar):
    def test_total_rab_kegiatan_dan_program(self):
        a, b = self.keg(), self.keg()
        self.assertEqual(layanan.total_rab_kegiatan(a), Decimal('0.00'))
        self.assertEqual(layanan.total_rab_program(self.program), Decimal('0.00'))
        self.item(a, '2', '4500000')
        self.item(a, '1.5', '1000.10')
        self.item(b, '3', '100')
        self.assertEqual(layanan.total_rab_kegiatan(a), Decimal('9001500.15'))
        self.assertEqual(layanan.total_rab_program(self.program), Decimal('9001800.15'))

    def test_peringatan_rab_hanya_mode_usulan(self):
        k = self.keg(rincian='Pelatihan')
        self.assertEqual(layanan.peringatan_rab(self.program), [])
        self.program.mode_anggaran = 'USULAN_RAB'
        self.program.save()
        pesan = layanan.peringatan_rab(self.program)
        self.assertEqual(len(pesan), 1)
        self.assertIn('Pelatihan', pesan[0])
        self.assertIn('RAB', pesan[0])
        k.tanpa_biaya = True
        k.save()
        self.assertEqual(layanan.peringatan_rab(self.program), [])
        k.tanpa_biaya = False
        k.save()
        self.item(k)
        self.item(k)
        self.assertEqual(layanan.peringatan_rab(self.program), [])

    def test_tanpa_biaya_dan_item_rab_tidak_berlaku_bersama(self):
        ber_item, gratis = self.keg(), self.keg(tanpa_biaya=True)
        self.item(ber_item)
        with self.assertRaisesMessage(ValidationError, 'masih punya item RAB'):
            layanan.ubah_kegiatan(self.program, ber_item.pk, {'tanpa_biaya': True}, self.k4)
        with self.assertRaisesMessage(layanan.KegiatanDitolak, 'ditandai tanpa biaya'):
            layanan.tambah_item_rab(self.program, gratis.pk, {
                'uraian': 'x', 'satuan': 'x', 'volume': Decimal('1'),
                'harga_satuan': Decimal('1')}, self.k4)
        ber_item.refresh_from_db()
        self.assertFalse(ber_item.tanpa_biaya)
        self.assertEqual(gratis.rab.count(), 0)

    def test_peringatan_tidak_menghalangi_ajukan(self):
        self.program.mode_anggaran = 'USULAN_RAB'
        self.program.save()
        MasalahUnit.objects.create(program=self.program, judul='Jatuh')
        self.keg(rincian='Pelatihan')
        self.assertTrue(any('Pelatihan' in p for p in peringatan_ajukan(self.program)))
        jalankan_aksi(self.program, 'AJUKAN', self.k4)
        self.assertEqual(self.program.status, 'DIAJUKAN')

    def test_indikator_ditolak_disebut_di_peringatan(self):
        pi = self.imut('IMU-TOLAK')
        self.keg(program_indikator=pi)
        self.assertFalse(any('IMU-TOLAK' in p for p in peringatan_ajukan(self.program)))
        pi.status_penetapan = 'DITOLAK'
        pi.save()
        self.assertEqual(sum('IMU-TOLAK' in p for p in peringatan_ajukan(self.program)), 1)
        self.assertEqual(KegiatanProker.objects.count(), 1)

    def test_rab_konsolidasi_l3_menjumlah_rk_unit(self):
        inst = buat_program(self.l3, 2027, self.admin)
        b = buat_program(self.l4b, 2027, self.admin)
        tahun_lain = buat_program(self.l4, 2026, self.admin)
        self.item(self.keg(), '2', '500')
        self.item(self.keg(), '1', '250')
        self.item(self.keg(inst), '1', '999')
        self.item(self.keg(tahun_lain), '1', '777')
        hasil = layanan.rab_konsolidasi(inst)
        self.assertEqual(
            [(r['unit'], r['program'], r['total']) for r in hasil],
            [(self.l4, self.program, Decimal('1250.00')), (self.l4b, b, Decimal('0.00'))])
        bidang = buat_program(self.l2, 2027, self.admin)
        self.assertEqual(
            {r['unit']: r['total'] for r in layanan.rab_konsolidasi(bidang)},
            {self.l3: Decimal('999.00'), self.l4: Decimal('1250.00'), self.l4b: Decimal('0.00')})

    def test_rab_konsolidasi_kueri_tidak_per_unit(self):
        inst = buat_program(self.l3, 2027, self.admin)
        self.item(self.keg())
        with CaptureQueriesContext(connection) as sedikit:
            layanan.rab_konsolidasi(inst)
        for i in range(5):
            unit = make_unit(f'K52-U{i}', f'U{i}', level=4, jenjang_proker=4, induk_proker=self.l3)
            self.item(self.keg(buat_program(unit, 2027, self.admin)))
        with CaptureQueriesContext(connection) as banyak:
            hasil = layanan.rab_konsolidasi(inst)
            [(r['unit'].name, r['program'].nomor) for r in hasil]
        self.assertEqual(len(hasil), 6)
        self.assertEqual(len(banyak), len(sedikit))


class GanttDanBscTests(Dasar):
    def test_gantt_12_kolom(self):
        k = self.keg(urutan=2, jadwal_bulan=[1, 6], pj_teks='Kepala Bangsal')
        kosong = self.keg(urutan=1, pj_user=self.k4)
        baris = layanan.matriks_gantt(self.program)
        self.assertEqual([b['kegiatan'] for b in baris], [kosong, k])
        self.assertEqual(baris[0]['bulan'], [False] * 12)
        self.assertEqual(baris[0]['pj'], self.k4.get_full_name() or self.k4.username)
        self.assertEqual(baris[1]['bulan'], [i in (0, 5) for i in range(12)])
        self.assertEqual(baris[1]['pj'], 'Kepala Bangsal')

    def test_program_kosong_tidak_galat(self):
        self.assertEqual(layanan.matriks_gantt(self.program), [])
        self.assertEqual(layanan.rancang_kegiatan(self.program), [])
        self.assertEqual(layanan.rab_konsolidasi(self.program), [])
        self.assertEqual(layanan.peringatan_rab(self.program), [])

    def test_saran_perspektif_dan_imut(self):
        sasaran = SasaranBSC.objects.create(kode='K52', perspektif='KEUANGAN', sasaran='x')
        self.assertIsNone(layanan.saran_perspektif(self.keg()))
        self.assertEqual(layanan.saran_perspektif(self.keg(sasaran_bsc=sasaran)), 'KEUANGAN')
        setuju = self.imut('IMU-S')
        self.imut('IMU-U', status='USULAN')
        self.assertEqual(list(layanan.imut_untuk_bsc(self.program)), [setuju])


class ValidasiTests(Dasar):
    def galat(self, obj):
        with self.assertRaises(ValidationError) as ctx:
            obj.full_clean()
        return ctx.exception.message_dict

    def test_item_rab_angka_tak_terurai_bukan_typeerror(self):
        galat = self.galat(ItemRAB(
            kegiatan=self.keg(), uraian='x', satuan='buah', volume='1.000,5', harga_satuan='abc'))
        self.assertEqual(set(galat), {'volume', 'harga_satuan'})

    def test_rujukan_program_lain_ditolak(self):
        asing = buat_program(self.l4b, 2027, self.admin)
        masalah = MasalahUnit.objects.create(program=asing, judul='Asing')
        pi = self.imut('IMU-ASING', program=asing)
        galat = self.galat(KegiatanProker(
            program=self.program, masalah=masalah, program_indikator=pi))
        self.assertEqual(set(galat), {'masalah', 'program_indikator'})

    def test_perspektif_mengikuti_sasaran(self):
        sasaran = SasaranBSC.objects.create(kode='K52', perspektif='KEUANGAN', sasaran='x')
        k = KegiatanProker(program=self.program, sasaran_bsc=sasaran)
        k.full_clean()
        self.assertEqual(k.perspektif, 'KEUANGAN')
        galat = self.galat(KegiatanProker(
            program=self.program, sasaran_bsc=sasaran, perspektif='PELANGGAN'))
        self.assertEqual(set(galat), {'perspektif'})
        self.assertIn('sasaran', galat['perspektif'][0])


class BuatKegiatanTests(Dasar):
    def test_urutan_kegiatan_berlanjut(self):
        self.keg(urutan=7)
        sasaran = SasaranBSC.objects.create(kode='K52', perspektif='PELANGGAN', sasaran='x')
        a = layanan.buat_kegiatan(
            self.program, {'rincian': 'A', 'sasaran_bsc': sasaran, 'urutan': 1}, self.k4)
        b = layanan.buat_kegiatan(self.program, {'rincian': 'B', 'jadwal_bulan': [2]}, self.k4)
        self.assertEqual([a.urutan, b.urutan], [8, 9])
        self.assertEqual(a.perspektif, 'PELANGGAN')
        self.assertEqual(
            AuditLog.objects.filter(model_name='KegiatanProker', aksi='CREATE').count(), 2)

    def test_hanya_penyunting_dan_status_dapat_disunting(self):
        with self.assertRaisesMessage(layanan.KegiatanDitolak, 'tidak berwenang'):
            layanan.buat_kegiatan(self.program, {'rincian': 'A'}, self.lain)
        ProgramKerja.objects.filter(pk=self.program.pk).update(status='DIAJUKAN')
        with self.assertRaises(layanan.KegiatanDitolak):
            layanan.buat_kegiatan(self.program, {'rincian': 'A'}, self.k4)
        self.assertFalse(KegiatanProker.objects.exists())

    def test_isian_tidak_sah_tidak_tersimpan(self):
        with self.assertRaises(ValidationError):
            layanan.buat_kegiatan(self.program, {'jadwal_bulan': [13]}, self.k4)
        self.assertFalse(KegiatanProker.objects.exists())


class UsulanTests(Dasar):
    def test_usulan_per_indikator_disetujui(self):
        risiko = self.risiko('1. Pasang pagar tempat tidur 2. Edukasi keluarga')
        masalah = MasalahUnit.objects.create(program=self.program, judul='Jatuh', risiko=risiko)
        a = self.imut('IMU-A', masalah=masalah)
        b = self.imut('IMU-B')
        self.imut('IMU-U', status='USULAN')
        self.imut('IMU-T', status='DITOLAK')
        sudah = self.imut('IMU-SUDAH')
        self.keg(program_indikator=sudah)
        usulan = layanan.rancang_kegiatan(self.program)
        self.assertEqual([u['program_indikator_id'] for u in usulan], [a.pk, b.pk])
        self.assertEqual(usulan[0]['kode_indikator'], 'IMU-A')
        self.assertEqual(usulan[0]['indikator'], 'Indikator IMU-A')
        self.assertIn('Indikator IMU-A', usulan[0]['rincian'])
        self.assertEqual(usulan[0]['masalah_id'], masalah.pk)
        self.assertEqual(
            usulan[0]['mitigasi'], '1. Pasang pagar tempat tidur\n2. Edukasi keluarga')

    def test_usulan_tidak_menulis(self):
        self.imut()
        with CaptureQueriesContext(connection) as kueri:
            layanan.rancang_kegiatan(self.program)
        self.assertEqual(len(kueri), 1)
        self.assertTrue(kueri.captured_queries[0]['sql'].startswith('SELECT'))

    def test_jadwal_bawaan_per_metode(self):
        semua = list(range(1, 13))
        self.assertEqual(layanan.JADWAL_BAWAAN, {
            'RAPAT_KOORDINASI': semua, 'SENSUS_SIMRS': semua,
            'TELUSUR_LAPANGAN': [3, 6, 9, 12], 'IHT': [3, 9], 'LAINNYA': []})
        kasus = [
            ('IMU-1', {}, 'MUTU', 'SENSUS_SIMRS'),
            ('IMU-2', {'sumber_data': '8'}, 'IKP', 'RAPAT_KOORDINASI'),
            ('IMU-3', {'metode_analisis': 'FMEA'}, 'MANAJEMEN_RISIKO', 'RAPAT_KOORDINASI'),
            ('IMU-4', {'sumber_data': '2'}, 'MUTU', 'TELUSUR_LAPANGAN'),
            ('IMU-5', {'sumber_data': '5'}, 'MUTU', 'TELUSUR_LAPANGAN'),
        ]
        for kode, isi, _, _ in kasus:
            self.imut(kode, masalah=MasalahUnit.objects.create(
                program=self.program, judul=kode, **isi))
        usulan = layanan.rancang_kegiatan(self.program)
        self.assertEqual(
            [(u['kode_indikator'], u['kelompok'], u['metode']) for u in usulan],
            [(kode, kelompok, metode) for kode, _, kelompok, metode in kasus])
        for u in usulan:
            self.assertEqual(u['jadwal_bulan'], layanan.JADWAL_BAWAAN[u['metode']])

    def test_masalah_tanpa_risiko_mitigasi_kosong(self):
        self.imut('IMU-A', masalah=MasalahUnit.objects.create(program=self.program, judul='J'))
        self.imut('IMU-B')
        self.assertEqual(
            [u['mitigasi'] for u in layanan.rancang_kegiatan(self.program)], ['', ''])

    def test_pakai_usulan_membuat_satu_kegiatan(self):
        pi = self.imut()
        asli = QuerySet.select_for_update
        terkunci = []

        def kunci(qs, *a, **kw):
            terkunci.append(qs.model)
            return asli(qs, *a, **kw)

        with mock.patch.object(QuerySet, 'select_for_update', kunci):
            k = layanan.pakai_usulan(self.program, str(pi.pk), self.k4)
        self.assertIn(ProgramKerja, terkunci)
        self.assertEqual(k.program_indikator, pi)
        self.assertEqual((k.urutan, k.metode), (1, 'SENSUS_SIMRS'))
        self.assertEqual(k.jadwal_bulan, list(range(1, 13)))
        self.assertEqual(layanan.pakai_usulan(self.program, pi.pk, self.k4), k)
        self.assertEqual(KegiatanProker.objects.count(), 1)

    def test_pakai_usulan_ditolak(self):
        usulan = self.imut('IMU-U', status='USULAN')
        asing = self.imut('IMU-X', program=buat_program(self.l4b, 2027, self.admin))
        for pi_id in (usulan.pk, asing.pk, 'abc', None):
            with self.subTest(pi_id=pi_id), self.assertRaises(layanan.KegiatanDitolak):
                layanan.pakai_usulan(self.program, pi_id, self.k4)
        sah = self.imut('IMU-S')
        with self.assertRaises(layanan.KegiatanDitolak):
            layanan.pakai_usulan(self.program, sah.pk, self.lain)
        self.assertFalse(KegiatanProker.objects.exists())


class WarisanEpKegiatanTests(Dasar):
    def setUp(self):
        super().setUp()
        Framework.objects.update(is_active=False, lifecycle='ARCHIVED')
        aktif = Framework.objects.create(name='Aktif', version='9999')
        lama = Framework.objects.create(
            name='Lama', version='0001', lifecycle='ARCHIVED', is_active=False)
        pokja = Category.objects.create(framework=aktif, code='UJI', name='Uji')
        pokja_lama = Category.objects.create(framework=lama, code='UJI', name='Uji')
        self.a, self.b, self.c = (self.ep(pokja, f'UJI {i}') for i in 'abc')
        self.lama = self.ep(pokja_lama, 'UJI lama')
        self.induk = buat_program(self.l3, 2027, self.admin)
        self.program.refresh_from_db()

    @staticmethod
    def ep(pokja, kode):
        return StandardItem.objects.create(
            category=pokja, sub_standard='S', sub_title='T', code=kode, description=kode)

    def test_ep_masalah_dan_kegiatan_tanpa_ganda_hanya_katalog_aktif(self):
        m = MasalahUnit.objects.create(program=self.program, judul='J')
        m.ep_terkait.add(self.a, self.lama)
        self.keg().ep_terkait.add(self.a, self.b, self.lama)
        self.keg(self.induk).ep_terkait.add(self.b, self.c)
        asing = buat_program(self.l4b, 2027, self.admin)
        self.keg(asing).ep_terkait.add(self.ep(self.a.category, 'UJI asing'))
        self.assertEqual(warisan(self.program)['ep_terkait'], [self.a, self.b, self.c])

    def test_kueri_tetap(self):
        self.keg().ep_terkait.add(self.a)
        with CaptureQueriesContext(connection) as satu:
            warisan(self.program)
        for ep in (self.b, self.c):
            self.keg().ep_terkait.add(ep)
            MasalahUnit.objects.create(program=self.program, judul='J').ep_terkait.add(ep)
        with CaptureQueriesContext(connection) as banyak:
            warisan(self.program)
        self.assertEqual(len(banyak), len(satu))

    def test_tanpa_katalog_aktif_kosong(self):
        self.keg().ep_terkait.add(self.a)
        with mock.patch.object(Framework, 'active', return_value=None):
            self.assertEqual(warisan(self.program)['ep_terkait'], [])
