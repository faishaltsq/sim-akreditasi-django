"""Tes kandidat masalah Tahap 5, tautan RCA/FMEA, dan rancangan indikator."""
import datetime as dt
from unittest import mock

from django.test import TestCase
from django.urls import reverse

from akreditasi.models import AuditLog, Category, Framework, QualityRecord, StandardItem
from akreditasi.proker_models import (
    BuktiProker, DataUnitTahunan, MasalahUnit, TargetIndikator, ValidasiDataIndikator,
)
from akreditasi.proker_services import kandidat, kapasitas
from akreditasi.proker_services.kandidat import (
    jadikan_masalah, kandidat_masalah, rancang_indikator, tautkan_analisis,
)
from akreditasi.proker_services.program import buat_program
from akreditasi.risiko_models import (
    CatatanIndikator, IndikatorMutu, InsidenKeselamatan, RisikoUnit,
)
from akreditasi.system_models import SystemConfig
from akreditasi.tests_utils import make_unit, make_user

PROGRAM_TAHUN = 2027
TAHUN = PROGRAM_TAHUN - 1


class KandidatDasar(TestCase):
    def setUp(self):
        self.l1 = make_unit('K25-DIRUT', 'Direktur', level=1, jenjang_proker=1)
        self.l2 = make_unit('K25-BID', 'Bidang', level=2, jenjang_proker=2, induk_proker=self.l1)
        self.l3 = make_unit('K25-IRIN', 'Instalasi', level=3, jenjang_proker=3, induk_proker=self.l2)
        self.unit = make_unit('K25-BANGSAL', 'Bangsal', level=4, jenjang_proker=4,
                              induk_proker=self.l3)
        self.anak = make_unit('K25-SUB', 'Sub Bangsal', level=5, parent=self.unit)
        self.lain = make_unit('K25-LAIN', 'Lain', level=4, jenjang_proker=4, induk_proker=self.l3)
        self.admin = make_user('adm_k25', 'ADMIN_RS')
        self.program = buat_program(self.unit, PROGRAM_TAHUN, self.admin)

    def indikator(self, kode, unit=None, target=100, arah='MIN', num=None, den=100):
        ind = IndikatorMutu.objects.create(
            nama_indikator=f'Ind {kode}', kode_indikator=kode, unit=unit or self.unit,
            jenis='IMU', target_nilai=target, arah_target=arah)
        if num is not None:
            CatatanIndikator.objects.create(
                indikator=ind, bulan=3, tahun=TAHUN, nilai_numerator=num, nilai_denominator=den)
        return ind

    def risiko(self, judul, dampak, probabilitas, unit=None, status='IDENTIFIKASI'):
        return RisikoUnit.objects.create(
            unit=unit or self.unit, tahun=TAHUN, periode='TAHUNAN', kategori_risiko='KLINIS',
            jenis_risiko=judul, deskripsi_risiko=f'Desk {judul}', dampak=dampak,
            probabilitas=probabilitas, strategi_mitigasi='KURANGI', rencana_aksi='r',
            pj_mitigasi='p', status=status)

    def jenis(self, hasil=None):
        return [k['jenis'] for k in (hasil if hasil is not None else kandidat_masalah(self.program))]


class KandidatTests(KandidatDasar):
    def test_kandidat_indikator_merah_kuning(self):
        self.indikator('K-MERAH', num=80)
        self.indikator('K-HIJAU', num=100)
        self.indikator('K-KOSONG')
        self.indikator('K-LAIN', unit=self.lain, num=10)
        hasil = [k for k in kandidat_masalah(self.program) if k['jenis'] == 'INDIKATOR_MERAH_KUNING']
        self.assertEqual(len(hasil), 1)
        self.assertEqual(hasil[0]['sumber_data'], '1')
        self.assertIn('Ind K-MERAH', hasil[0]['judul'])
        for kunci in ('jenis', 'judul', 'uraian', 'sumber_data', 'data_pendukung'):
            self.assertIn(kunci, hasil[0])

    def test_bulan_dikunci_koreksi_tidak_ikut_angka_tahunan(self):  # F6-R12
        ind = self.indikator('K-KUNCI', num=10)  # bulan 3, merah
        CatatanIndikator.objects.create(
            indikator=ind, bulan=4, tahun=TAHUN, nilai_numerator=90, nilai_denominator=100)
        semua = self.indikator('K-SEMUA', num=10)
        for i in (ind, semua):
            ValidasiDataIndikator.objects.create(
                indikator=i, tahun=TAHUN, bulan=3, pemicu='RUTIN', metode='REABSTRAKSI',
                populasi=10, sampel=10, sesuai=1, status='PERLU_KOREKSI')
        tidak_dinilai = []
        hasil = [k for k in kandidat_masalah(self.program, tidak_dinilai=tidak_dinilai)
                 if k['jenis'] == 'INDIKATOR_MERAH_KUNING']
        self.assertEqual(tidak_dinilai, ['K-SEMUA - Ind K-SEMUA'])
        self.assertEqual(len(hasil), 1)  # K-SEMUA tidak punya bulan yang boleh dihitung
        self.assertIn('berstatus KUNING', hasil[0]['uraian'])
        self.assertIn('Capaian 90,0 %', hasil[0]['data_pendukung'])
        self.assertIn('Bulan Maret dikeluarkan karena dikunci untuk koreksi.',
                      hasil[0]['data_pendukung'])

    def test_target_kandidat_memakai_target_tahun_data(self):
        naik = self.indikator('K-NAIK', target=50, num=80)
        turun = self.indikator('K-TURUN', target=100, num=80)
        TargetIndikator.objects.create(indikator=naik, tahun=TAHUN, triwulan=0, nilai=100)
        TargetIndikator.objects.create(indikator=turun, tahun=TAHUN, triwulan=0, nilai=50)
        hasil = [k for k in kandidat_masalah(self.program) if k['jenis'] == 'INDIKATOR_MERAH_KUNING']
        self.assertEqual(len(hasil), 1)
        self.assertIn('K-NAIK', hasil[0]['uraian'])
        self.assertIn('dari target 100', hasil[0]['data_pendukung'])

    def test_tahap_5_menampilkan_indikator_tidak_dinilai(self):
        ind = self.indikator('K-SEMUA', num=10)
        url = reverse('akreditasi:proker_program_layar', args=[self.program.pk])
        self.client.force_login(self.admin)
        self.assertNotContains(self.client.get(url, {'tahap': 5}), 'Tidak dinilai karena')
        ValidasiDataIndikator.objects.create(
            indikator=ind, tahun=TAHUN, bulan=3, pemicu='RUTIN', metode='REABSTRAKSI',
            populasi=10, sampel=10, sesuai=1, status='PERLU_KOREKSI')
        self.assertContains(
            self.client.get(url, {'tahap': 5}),
            'Tidak dinilai karena datanya perlu koreksi: K-SEMUA - Ind K-SEMUA.')

    def test_indikator_arah_max_dan_cakupan_anak(self):
        self.indikator('K-MAXBAIK', unit=self.anak, target=10, arah='MAX', num=5, den=100)
        self.indikator('K-MAXBURUK', unit=self.anak, target=10, arah='MAX', num=20, den=100)
        judul = [k['judul'] for k in kandidat_masalah(self.program)]
        self.assertTrue(any('K-MAXBURUK' in j for j in judul))
        self.assertFalse(any('K-MAXBAIK' in j for j in judul))

    def test_kandidat_risiko_tinggi_dan_bor_di_luar_pita(self):
        self.risiko('Jatuh', 5, 4, unit=self.anak)
        self.risiko('Rendah', 1, 1)
        self.risiko('Selesai', 5, 5, status='SELESAI')
        self.risiko('Lain', 5, 5, unit=self.lain)
        bor = {'nilai': 50.0, 'alasan': ''}
        with mock.patch.object(kandidat.kapasitas, 'kapasitas_unit',
                               return_value={'bor': bor}) as kap:
            hasil = kandidat_masalah(self.program)
        kap.assert_called_once_with(self.unit, TAHUN)
        self.assertEqual(self.jenis(hasil), ['RISIKO_TINGGI', 'BOR_DI_LUAR_PITA'])
        self.assertEqual([k['sumber_data'] for k in hasil], ['2', '4'])
        self.assertIn('Jatuh', hasil[0]['judul'])

    def test_bor_none_atau_dalam_pita_dilewati(self):
        for bor in ({'nilai': None, 'alasan': 'x'}, {'nilai': 70.0, 'alasan': ''}):
            with mock.patch.object(kandidat.kapasitas, 'kapasitas_unit',
                                   return_value={'bor': bor}):
                self.assertNotIn('BOR_DI_LUAR_PITA', self.jenis())

    def test_insiden_terbanyak_satu_kandidat_seri_menurut_urutan_baku(self):
        def buat(jenis, n):
            for _ in range(n):
                InsidenKeselamatan.objects.create(
                    unit=self.anak, tanggal_kejadian=dt.date(TAHUN, 5, 1), jenis_insiden=jenis,
                    tingkat_keparahan='TIDAK_CEDERA', lokasi_kejadian='x', deskripsi_kejadian='x')
        self.assertNotIn('INSIDEN_TERBANYAK', self.jenis())
        buat('KTD', 2)
        buat('KNC', 2)
        buat('KPC', 1)
        hasil = [k for k in kandidat_masalah(self.program) if k['jenis'] == 'INSIDEN_TERBANYAK']
        self.assertEqual(len(hasil), 1)
        self.assertEqual(hasil[0]['sumber_data'], '8')
        self.assertIn('KNC', hasil[0]['judul'])

    def test_ep_skor_0_hanya_yang_sudah_dinilai(self):
        # Kandidat hanya dari katalog aktif: fixture ini satu-satunya yang aktif.
        Framework.objects.update(is_active=False, lifecycle='ARCHIVED')
        fw = Framework.objects.create(
            name='FW K25', version='1', edition='1', lifecycle='ACTIVE', is_active=True,
            source_hash='k25' * 21)
        cat = Category.objects.create(framework=fw, code='TKRS', name='TKRS', order=1)

        def ep(kode, skor, state, unit):
            item = StandardItem.objects.create(
                category=cat, sub_standard='TKRS 1', code=kode, description=f'Deskripsi {kode}',
                order=1)
            QualityRecord.objects.create(
                standard_item=item, unit=unit, score=skor, assessment_state=state)
        ep('EP-NOL', 0, 'ASSESSED', self.anak)
        ep('EP-BELUM', 0, 'UNASSESSED', self.unit)
        ep('EP-PENUH', 10, 'ASSESSED', self.unit)
        ep('EP-LAIN', 0, 'ASSESSED', self.lain)
        hasil = [k for k in kandidat_masalah(self.program) if k['jenis'] == 'EP_SKOR_0']
        self.assertEqual(len(hasil), 1)
        self.assertEqual(hasil[0]['sumber_data'], '5')
        self.assertIn('EP-NOL', hasil[0]['judul'])

    def test_urutan_jenis_dan_deterministik(self):
        self.risiko('B risiko', 5, 5)
        self.risiko('A risiko', 5, 5)
        self.indikator('K-MERAH', num=10)
        pertama = kandidat_masalah(self.program)
        self.assertEqual(self.jenis(pertama),
                         ['INDIKATOR_MERAH_KUNING', 'RISIKO_TINGGI', 'RISIKO_TINGGI'])
        judul = [k['judul'] for k in pertama if k['jenis'] == 'RISIKO_TINGGI']
        self.assertEqual(judul, sorted(judul))
        self.assertEqual(pertama, kandidat_masalah(self.program))

    def test_kandidat_tidak_menulis_db(self):
        self.indikator('K-MERAH', num=10)
        self.risiko('Tinggi', 5, 5)
        DataUnitTahunan.objects.create(unit=self.unit, tahun=TAHUN)

        def hitung():
            return tuple(m.objects.count() for m in
                         (MasalahUnit, RisikoUnit, DataUnitTahunan, BuktiProker))
        sebelum = hitung()
        hasil = kandidat_masalah(self.program)  # kapasitas_unit asli, tanpa mock
        self.assertEqual(hitung(), sebelum)
        self.assertTrue(hasil)

    def test_judul_kandidat_multibaris_dinormalkan(self):
        self.risiko('Pasien jatuh\nSalah obat', 5, 5)
        self.risiko('Tab\tdan\r\nCRLF', 5, 5)
        hasil = kandidat_masalah(self.program)
        self.assertEqual(len(hasil), 2)
        for k in hasil:
            self.assertNotRegex(k['judul'], r'[\r\n\t]')
        self.assertTrue(any(k['judul'].endswith('Pasien jatuh Salah obat') for k in hasil))
        self.assertTrue(any(k['judul'].endswith('Tab dan CRLF') for k in hasil))

    def test_risiko_tertaut_masalah_tidak_diusulkan(self):
        m = MasalahUnit.objects.create(
            program=self.program, judul='Masalah tinggi', u=3, s=3, g=3, dampak=4, probabilitas=4)
        tautkan_analisis(m, 'RCA', self.admin)
        self.assertNotIn('RISIKO_TINGGI', self.jenis())
        # risiko lain yang tidak tertaut tetap diusulkan
        self.risiko('Bebas', 5, 5)
        self.assertEqual(self.jenis(), ['RISIKO_TINGGI'])

    def test_judul_kandidat_dipotong_sesuai_batas_model(self):
        batas = MasalahUnit._meta.get_field('judul').max_length
        ind = self.indikator('K-PANJANG', num=10)
        ind.nama_indikator = 'I' * 300
        ind.save()
        self.risiko('R' * 300, 5, 5)
        hasil = kandidat_masalah(self.program)
        self.assertEqual(
            {'INDIKATOR_MERAH_KUNING', 'RISIKO_TINGGI'}, {k['jenis'] for k in hasil})
        for k in hasil:
            self.assertLessEqual(len(k['judul']), batas)
            masalah, _ = jadikan_masalah(self.program, k, self.admin)
            self.assertLessEqual(len(masalah.judul), batas)


class AngkaKomaTests(KandidatDasar):
    def test_data_pendukung_memakai_koma_desimal(self):
        self.indikator('KOMA', target=90, num=45.5)
        with mock.patch.object(kapasitas, 'kapasitas_unit', return_value={'bor': {'nilai': 0.0}}):
            data = {k['jenis']: k['data_pendukung'] for k in kandidat_masalah(self.program)}
        self.assertEqual(data['BOR_DI_LUAR_PITA'], 'BOR 0,0% (pita Depkes 60-85%).')
        self.assertIn('Capaian 45,5 ', data['INDIKATOR_MERAH_KUNING'])
        self.assertIn('dari target 90,00 (50,6% pencapaian', data['INDIKATOR_MERAH_KUNING'])


class JadikanMasalahTests(KandidatDasar):
    def kand(self):
        return {'jenis': 'RISIKO_TINGGI', 'judul': 'Risiko X', 'uraian': 'Uraian',
                'sumber_data': '2', 'data_pendukung': 'Data'}

    def test_jadikan_masalah_idempoten(self):
        m1, dibuat1 = jadikan_masalah(self.program, self.kand(), self.admin)
        m2, dibuat2 = jadikan_masalah(self.program, self.kand(), self.admin)
        self.assertEqual((dibuat1, dibuat2), (True, False))
        self.assertEqual(m1.pk, m2.pk)
        self.assertEqual(MasalahUnit.objects.filter(program=self.program).count(), 1)
        self.assertEqual((m1.u, m1.s, m1.g, m1.dampak, m1.probabilitas), (1, 1, 1, 1, 1))
        self.assertEqual((m1.uraian, m1.data_pendukung, m1.sumber_data),
                         ('Uraian', 'Data', '2'))
        self.assertEqual(m1.sumber_isian, {
            'judul': 'AI', 'uraian': 'AI', 'sumber_data': 'AI', 'data_pendukung': 'AI',
            'kandidat': 'RISIKO_TINGGI|Risiko X'})

    def test_sumber_data_tidak_valid(self):
        for salah in ('12', '', '0'):
            with self.assertRaises(ValueError):
                jadikan_masalah(self.program, {**self.kand(), 'sumber_data': salah}, self.admin)
        self.assertEqual(MasalahUnit.objects.count(), 0)


    def test_idempoten_menurut_asal_bukan_judul(self):
        m1, _ = jadikan_masalah(self.program, self.kand(), self.admin)
        MasalahUnit.objects.filter(pk=m1.pk).update(judul='Diganti manual')
        m2, dibuat = jadikan_masalah(self.program, self.kand(), self.admin)
        self.assertFalse(dibuat)
        self.assertEqual(m1.pk, m2.pk)
        self.assertEqual(MasalahUnit.objects.filter(program=self.program).count(), 1)

    def test_kandidat_membawa_masalah_id_setelah_dijadikan(self):
        self.risiko('Pasien jatuh', 5, 4)
        k = kandidat_masalah(self.program)[0]
        self.assertIsNone(k['masalah_id'])
        m, _ = jadikan_masalah(self.program, k, self.admin)
        MasalahUnit.objects.filter(pk=m.pk).update(judul='Diganti')
        # risiko sumber masih proposal karena tidak tertaut; tandanya tetap terbaca dari asal
        k2 = [x for x in kandidat_masalah(self.program) if x['judul'] == k['judul']][0]
        self.assertEqual(k2['masalah_id'], m.pk)

    def test_masalah_id_tanpa_kueri_per_kandidat(self):
        from django.db import connection
        from django.test.utils import CaptureQueriesContext
        self.risiko('B0', 5, 5)
        SystemConfig._solo_cache = None
        SystemConfig.get_solo()  # singgahan 10 detik: jangan sampai terhitung
        with CaptureQueriesContext(connection) as sedikit:
            kandidat_masalah(self.program)
        for i in range(1, 4):
            self.risiko(f'B{i}', 5, 5)
        SystemConfig._solo_cache = None
        SystemConfig.get_solo()  # singgahan 10 detik: jangan sampai terhitung
        with CaptureQueriesContext(connection) as banyak:
            hasil = kandidat_masalah(self.program)
        self.assertEqual(len(hasil), 4)
        self.assertEqual(len(sedikit), len(banyak))


class TautkanAnalisisTests(KandidatDasar):
    def masalah(self):
        return MasalahUnit.objects.create(
            program=self.program, judul='Pasien jatuh', uraian='Banyak jatuh', sumber_data='8',
            data_pendukung='5 kasus', dampak=4, probabilitas=3)

    def test_tautkan_analisis_satu_risiko_rca(self):
        m = self.masalah()
        r = tautkan_analisis(m, 'RCA', self.admin)
        self.assertEqual(r.metode_evaluasi, 'RCA')
        self.assertEqual(r.unit, self.unit)
        self.assertEqual((r.dampak, r.probabilitas), (4, 3))
        self.assertIn('Pasien jatuh', r.jenis_risiko)
        m.refresh_from_db()
        self.assertEqual((m.risiko_id, m.metode_analisis), (r.pk, 'RCA'))
        n = RisikoUnit.objects.count()
        r2 = tautkan_analisis(m, 'RCA', self.admin)
        self.assertEqual(r2.pk, r.pk)
        self.assertEqual(RisikoUnit.objects.count(), n)
        self.assertTrue(AuditLog.objects.filter(model_name='RisikoUnit', aksi='CREATE').exists())

    def test_tautkan_fmea_dan_metode_tidak_valid(self):
        r = tautkan_analisis(self.masalah(), 'FMEA', self.admin)
        self.assertEqual(r.metode_evaluasi, 'FMEA')
        n = RisikoUnit.objects.count()
        with self.assertRaises(ValueError):
            tautkan_analisis(self.masalah(), 'XYZ', self.admin)
        self.assertEqual(RisikoUnit.objects.count(), n)

    def test_risiko_sudah_ada_dikembalikan_apa_adanya(self):
        ada = self.risiko_ada()
        m = self.masalah()
        m.risiko = ada
        m.save()
        self.assertEqual(tautkan_analisis(m, 'FMEA', self.admin).pk, ada.pk)
        ada.refresh_from_db()
        self.assertEqual(ada.metode_evaluasi, 'STANDAR')

    def risiko_ada(self):
        return RisikoUnit.objects.create(
            unit=self.unit, tahun=TAHUN, periode='TAHUNAN', kategori_risiko='KLINIS',
            jenis_risiko='Ada', deskripsi_risiko='d', dampak=2, probabilitas=2,
            strategi_mitigasi='KURANGI', rencana_aksi='r', pj_mitigasi='p')


class RancangIndikatorTests(KandidatDasar):
    def test_rancang_indikator_nilai_awal(self):
        m = MasalahUnit.objects.create(program=self.program, judul='Waktu tunggu lama')
        self.assertEqual(rancang_indikator(m), {
            'jenis': 'IMU', 'unit': self.unit.pk, 'nama_indikator': 'Waktu tunggu lama',
            'arah_target': 'MIN'})
