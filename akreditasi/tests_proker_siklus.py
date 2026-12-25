"""Siapkan program tahun berikutnya (Task 10.4)."""
import datetime as dt
from unittest import mock

from django.contrib.messages import get_messages
from django.core.exceptions import PermissionDenied, ValidationError
from django.test import TestCase
from django.urls import reverse

from akreditasi.models import AuditLog, Category, Framework, StandardItem
from akreditasi.proker_models import (
    BuktiProker, KegiatanProker, MasalahUnit, PenugasanPMKP, ProgramIndikator, ProgramKerja,
    RapatMonev, RencanaTindakLanjut, TargetIndikator,
)
from akreditasi.proker_services.kandidat import (
    jadikan_masalah, kandidat_masalah, tautkan_analisis,
)
from akreditasi.proker_services.program import (
    buat_program, rencana_siklus, siapkan_tahun_berikut,
)
from akreditasi.risiko_models import IndikatorMutu, RisikoUnit
from akreditasi.tests_utils import hitung_kueri, make_unit, make_user

TAHUN = 2027


class Dasar(TestCase):
    def setUp(self):
        self.irin = make_unit('SKL-INS', 'Instalasi Siklus', level=3, jenjang_proker=3)
        self.unit = make_unit('SKL-BGS', 'Bangsal Siklus', level=4, jenjang_proker=4,
                              induk_proker=self.irin)
        self.lain = make_unit('SKL-LAIN', 'Bangsal Lain', level=4, jenjang_proker=4,
                              induk_proker=self.irin)
        self.pembuat = make_user('skl_pembuat', 'KEPALA_UNIT', unit=self.unit)
        self.kepala = make_user('skl_kepala', 'KEPALA_UNIT', unit=self.unit)
        self.kepala.profile.full_name = 'Kepala Sekarang'
        self.kepala.profile.save()
        self.program = buat_program(self.unit, TAHUN, self.pembuat)
        self.program.status = 'DITETAPKAN'
        self.program.tujuan_umum = 'Tujuan umum lama'
        self.program.tujuan_khusus = 'Tujuan khusus lama'
        self.program.pendahuluan = 'Pendahuluan lama'
        self.program.sumber_isian = {'tujuan_umum': 'AI', 'pendahuluan': 'AI'}
        self.program.save()
        self.nomor_indikator = 0

    def masalah(self, judul, **lain):
        return MasalahUnit.objects.create(program=self.program, judul=judul, **lain)

    def indikator(self, masalah=None, status='DISETUJUI', rtl=None, unit=None, aktif=True):
        self.nomor_indikator += 1
        n = self.nomor_indikator
        indikator = IndikatorMutu.objects.create(
            kode_indikator=f'IMU-SKL-{n:03d}', nama_indikator=f'Indikator {n}',
            unit=unit or self.unit, jenis='IMU', target_nilai=90, arah_target='MIN',
            tipe_pengukuran='persen', aktif=aktif)
        ProgramIndikator.objects.create(
            program=self.program, indikator=indikator, masalah=masalah, status_penetapan=status,
            disetujui_oleh=self.pembuat if status == 'DISETUJUI' else None,
            catatan='Catatan keputusan lama')
        if rtl:
            self.rtl(rtl, indikator=indikator)
        return indikator

    def rtl(self, status='TERBUKA', **lain):
        return RencanaTindakLanjut.objects.create(
            program=self.program, tahun=TAHUN, pemicu='MANUAL', status=status, **lain)

    def url(self, program=None):
        return reverse('akreditasi:proker_program_tahun_berikut',
                       args=[(program or self.program).pk])

    def pesan(self, jawab):
        return ' '.join(str(m) for m in get_messages(jawab.wsgi_request))

    def baru(self):
        return ProgramKerja.objects.get(unit=self.unit, tahun=TAHUN + 1)


class DrafTests(Dasar):
    def test_draf_tahun_berikut(self):
        framework = Framework.objects.create(name='Uji siklus', version='1')
        ep = StandardItem.objects.create(
            category=Category.objects.create(framework=framework, code='SKL', name='Uji'),
            sub_standard='S', sub_title='T', code='SKL 1 EP a', description='Uji')
        risiko = RisikoUnit.objects.create(
            unit=self.unit, tahun=TAHUN, periode='TAHUNAN', kategori_risiko='KLINIS',
            jenis_risiko='R', deskripsi_risiko='R', dampak=4, probabilitas=4,
            strategi_mitigasi='KURANGI', rencana_aksi='a', pj_mitigasi='-',
            metode_evaluasi='RCA')
        lama = self.masalah(
            'Masalah terbuka', uraian='Uraian', sumber_data='1', data_pendukung='Capaian 70%',
            u=5, s=4, g=3, dampak=4, probabilitas=4, risiko=risiko, metode_analisis='RCA',
            sumber_isian={'judul': 'AI', 'kandidat': 'INSIDEN_TERBANYAK|x'})
        lama.ep_terkait.add(ep)
        berulang = self.indikator(lama, rtl='PROSES')
        tanpa_rtl = self.indikator(self.masalah('Tanpa RTL'))
        self.indikator(status='USULAN')
        self.indikator(status='DITOLAK')
        sebelum = list(ProgramKerja.objects.filter(pk=self.program.pk).values())
        pi_lama = list(ProgramIndikator.objects.filter(program=self.program).values())

        baru = siapkan_tahun_berikut(self.program, self.kepala)

        self.assertEqual((baru.tahun, baru.status, baru.jenis), (TAHUN + 1, 'DRAF', 'RK_UNIT'))
        self.assertEqual(baru.nomor, f'RK-UNIT-SKL-BGS-{TAHUN + 1}-01')
        self.assertEqual((baru.dibuat_oleh, baru.nama_penyusun), (self.kepala, 'Kepala Sekarang'))
        baru.refresh_from_db()
        self.assertEqual(
            (baru.tujuan_umum, baru.tujuan_khusus, baru.pendahuluan),
            ('Tujuan umum lama', 'Tujuan khusus lama', ''))
        self.assertEqual(baru.sumber_isian, {'tujuan_umum': 'AI'})

        salinan = baru.masalah.get()
        self.assertNotEqual(salinan.pk, lama.pk)
        self.assertEqual(
            (salinan.judul, salinan.uraian, salinan.sumber_data, salinan.risiko,
             salinan.metode_analisis),
            ('Masalah terbuka', 'Uraian', '1', None, ''))
        self.assertEqual(
            salinan.data_pendukung, f'Data tahun {TAHUN - 1} (program {TAHUN}): Capaian 70%')
        self.assertEqual(
            (salinan.u, salinan.s, salinan.g, salinan.dampak, salinan.probabilitas), (1,) * 5)
        self.assertEqual(list(salinan.ep_terkait.all()), [ep])
        self.assertEqual(salinan.sumber_isian, {
            'judul': 'AI', 'kandidat': 'INSIDEN_TERBANYAK|x',
            'asal': {'masalah': lama.pk, 'program': self.program.nomor, 'tahun': TAHUN,
                     'risiko': risiko.pk}})

        tautan = {pi.indikator_id: pi for pi in baru.indikator.all()}
        self.assertEqual(set(tautan), {berulang.pk, tanpa_rtl.pk})
        self.assertEqual(tautan[berulang.pk].masalah_id, salinan.pk)
        self.assertIsNone(tautan[tanpa_rtl.pk].masalah_id)
        for pi in tautan.values():
            self.assertEqual(
                (pi.status_penetapan, pi.disetujui_oleh, pi.disetujui_at, pi.catatan),
                ('USULAN', None, None, ''))
        # Program lama tidak disentuh.
        self.assertEqual(list(ProgramKerja.objects.filter(pk=self.program.pk).values()), sebelum)
        self.assertEqual(
            list(ProgramIndikator.objects.filter(program=self.program).values()), pi_lama)
        lama.refresh_from_db()
        self.assertEqual((lama.u, lama.data_pendukung), (5, 'Capaian 70%'))
        self.assertTrue(AuditLog.objects.filter(
            user=self.kepala, model_name='ProgramKerja',
            object_repr__endswith=f'(#{baru.pk})').exists())

    def test_analisis_salinan_membuat_risiko_tahun_baru(self):
        risiko = RisikoUnit.objects.create(
            unit=self.unit, tahun=TAHUN, periode='TAHUNAN', kategori_risiko='KLINIS',
            jenis_risiko='Lama', deskripsi_risiko='Lama', dampak=4, probabilitas=4,
            strategi_mitigasi='KURANGI', rencana_aksi='a', pj_mitigasi='-', metode_evaluasi='RCA')
        self.indikator(
            self.masalah('Berisiko', risiko=risiko, metode_analisis='RCA'), rtl='TERBUKA')
        sebelum = list(RisikoUnit.objects.filter(pk=risiko.pk).values())
        baru = siapkan_tahun_berikut(self.program, self.kepala)
        dibuat = tautkan_analisis(baru.masalah.get(), 'FMEA', self.kepala)
        self.assertNotEqual(dibuat.pk, risiko.pk)
        self.assertEqual(dibuat.tahun, TAHUN + 1)
        self.assertEqual(list(RisikoUnit.objects.filter(pk=risiko.pk).values()), sebelum)
        self.client.force_login(self.kepala)
        self.assertContains(
            self.client.get(reverse('akreditasi:proker_program_layar', args=[baru.pk]) + '?tahap=5'),
            'risiko tahun lama tercatat di Risk Register')

    def test_jenis_mengikuti_jenjang_unit_sekarang(self):
        self.unit.jenjang_proker = 3
        self.unit.save()
        baru = siapkan_tahun_berikut(self.program, self.kepala)
        self.assertEqual(baru.jenis, 'PRG_INST')
        self.assertTrue(baru.nomor.startswith('PRG-INST-'))

    def test_rtl_selesai_masalah_tidak_dibawa(self):
        selesai = self.masalah('Sudah selesai')
        indikator = self.indikator(selesai, rtl='SELESAI')
        baru = siapkan_tahun_berikut(self.program, self.kepala)
        self.assertFalse(baru.masalah.exists())
        self.assertIsNone(baru.indikator.get(indikator=indikator).masalah_id)

    def test_nonaktif_dan_luar_cakupan_dilewati_tetapi_masalahnya_dibawa(self):
        self.indikator(self.masalah('Indikatornya nonaktif'), rtl='TERBUKA', aktif=False)
        self.indikator(unit=self.irin)
        self.indikator(unit=self.lain)
        ikut = self.indikator()
        self.client.force_login(self.kepala)
        jawab = self.client.post(self.url())
        baru = self.baru()
        self.assertEqual([pi.indikator_id for pi in baru.indikator.all()], [ikut.pk])
        self.assertEqual([m.judul for m in baru.masalah.all()], ['Indikatornya nonaktif'])
        pesan = self.pesan(jawab)
        self.assertIn('1 indikator nonaktif dilewati', pesan)
        self.assertIn('2 indikator di luar cakupan unit dilewati', pesan)

    def test_rtl_tanpa_masalah_hanya_disebut_jumlahnya(self):
        self.indikator(rtl='TERBUKA')  # indikator tanpa masalah
        self.rtl()  # manual tanpa indikator
        self.rtl('SELESAI')
        self.indikator(self.masalah('Berulang'), rtl='PROSES')
        self.client.force_login(self.kepala)
        jawab = self.client.post(self.url())
        baru = self.baru()
        self.assertEqual([m.judul for m in baru.masalah.all()], ['Berulang'])
        self.assertIn('2 rencana tindak lanjut yang belum selesai', self.pesan(jawab))
        self.assertEqual(jawab['Location'],
                         reverse('akreditasi:proker_program_layar', args=[baru.pk]) + '?tahap=4')

    def test_kegiatan_dan_bukti_tidak_terbawa(self):
        masalah = self.masalah('Berulang')
        indikator = self.indikator(masalah, rtl='TERBUKA')
        KegiatanProker.objects.create(program=self.program, rincian='Kegiatan lama')
        BuktiProker.objects.create(
            jenis='LAINNYA', nama='a.pdf', path='a', file_url='https://x/a', masalah=masalah)
        BuktiProker.objects.create(
            jenis='LAINNYA', nama='b.pdf', path='b', file_url='https://x/b', program=self.program)
        RapatMonev.objects.create(
            program=self.program, jenis='BULANAN', tahun=TAHUN, bulan=1,
            tanggal=dt.date(TAHUN, 1, 31))
        TargetIndikator.objects.create(indikator=indikator, tahun=TAHUN, triwulan=0, nilai=95)
        baru = siapkan_tahun_berikut(self.program, self.kepala)
        self.assertFalse(baru.kegiatan.exists())
        self.assertFalse(baru.rtl.exists())
        self.assertFalse(baru.rapat_monev.exists())
        self.assertFalse(baru.bukti.exists())
        self.assertFalse(baru.masalah.get().bukti.exists())
        self.assertEqual(BuktiProker.objects.count(), 2)
        self.assertFalse(TargetIndikator.objects.filter(tahun=TAHUN + 1).exists())

    def test_keterangan_tahun_tidak_menumpuk_dan_kandidat_tidak_ganda(self):
        kunci = 'INSIDEN_TERBANYAK|Insiden terbanyak'
        self.indikator(self.masalah(
            'Insiden terbanyak', data_pendukung='Angka lama',
            sumber_isian={'kandidat': kunci}), rtl='TERBUKA')
        kedua = siapkan_tahun_berikut(self.program, self.kepala)
        kedua.status = 'DISETUJUI'
        kedua.save()
        RencanaTindakLanjut.objects.create(
            program=kedua, indikator=kedua.indikator.get().indikator, tahun=TAHUN + 1,
            pemicu='MANUAL')
        ketiga = siapkan_tahun_berikut(kedua, self.kepala)
        salinan = ketiga.masalah.get()
        self.assertEqual(
            salinan.data_pendukung, f'Data tahun {TAHUN - 1} (program {TAHUN}): Angka lama')
        self.assertEqual(salinan.sumber_isian['asal']['program'], kedua.nomor)
        _, dibuat = jadikan_masalah(
            ketiga, {'jenis': 'INSIDEN_TERBANYAK', 'judul': 'Insiden terbanyak',
                     'sumber_data': '8'}, self.kepala)
        self.assertFalse(dibuat)

    def test_gagal_di_tengah_tidak_menyisakan_apa_pun(self):
        self.indikator(self.masalah('Berulang'), rtl='TERBUKA')
        jumlah = MasalahUnit.objects.count()
        with mock.patch.object(ProgramIndikator.objects, 'create', side_effect=RuntimeError):
            with self.assertRaises(RuntimeError):
                siapkan_tahun_berikut(self.program, self.kepala)
        self.assertFalse(ProgramKerja.objects.filter(tahun=TAHUN + 1).exists())
        self.assertEqual(MasalahUnit.objects.count(), jumlah)


class RisikoDanRantaiTests(Dasar):
    def risiko(self, nama):
        return RisikoUnit.objects.create(
            unit=self.unit, tahun=TAHUN, periode='TAHUNAN', kategori_risiko='KLINIS',
            jenis_risiko=nama, deskripsi_risiko=nama, dampak=5, probabilitas=5,
            strategi_mitigasi='KURANGI', rencana_aksi='a', pj_mitigasi='-', metode_evaluasi='RCA')

    def judul_risiko(self, program):
        return [k['judul'] for k in kandidat_masalah(program) if k['jenis'] == 'RISIKO_TINGGI']

    def lanjut(self, program):
        ProgramKerja.objects.filter(pk=program.pk).update(status='DISETUJUI')
        program.indikator.update(status_penetapan='DISETUJUI')
        return siapkan_tahun_berikut(program, self.kepala)

    def test_risiko_masalah_tidak_dibawa_menjadi_kandidat_tahun_baru(self):
        self.masalah('Ditinggal', risiko=self.risiko('Risiko ditinggal'))
        self.indikator(self.masalah('Dibawa', risiko=self.risiko('Risiko dibawa')), rtl='TERBUKA')
        self.assertEqual(self.judul_risiko(self.program), [])  # program itu sendiri
        kedua = self.lanjut(self.program)
        self.assertEqual(self.judul_risiko(kedua), ['Risiko sangat tinggi: Risiko ditinggal'])
        # Salinan dari salinan tetap mengingat risiko asalnya.
        ketiga = self.lanjut(kedua)
        self.assertEqual(self.judul_risiko(ketiga), ['Risiko sangat tinggi: Risiko ditinggal'])

    def test_program_di_atas_unit_tidak_mengusulkan_risiko_yang_sudah_dibawa(self):
        self.masalah('Ditinggal', risiko=self.risiko('Risiko ditinggal'))
        self.indikator(self.masalah('Dibawa', risiko=self.risiko('Risiko dibawa')), rtl='TERBUKA')
        self.lanjut(self.program)
        instalasi = buat_program(self.irin, TAHUN + 1, self.kepala)
        self.assertEqual(self.judul_risiko(instalasi), ['Risiko sangat tinggi: Risiko ditinggal'])

    def test_tahun_ketiga_sesudah_analisis_baru_tidak_mengusulkan_keduanya(self):
        self.indikator(self.masalah('Dibawa', risiko=self.risiko('Risiko R')), rtl='TERBUKA')
        kedua = self.lanjut(self.program)
        baru = tautkan_analisis(kedua.masalah.get(), 'FMEA', self.kepala)
        RisikoUnit.objects.filter(pk=baru.pk).update(dampak=5, probabilitas=5)
        ketiga = self.lanjut(kedua)
        self.assertEqual(self.judul_risiko(ketiga), [])
        keempat = self.lanjut(ketiga)
        self.assertEqual(self.judul_risiko(keempat), [])

    def test_risiko_masalah_tahun_sesudahnya_tidak_diusulkan(self):
        kedua = buat_program(self.unit, TAHUN + 1, self.kepala)
        MasalahUnit.objects.create(program=kedua, judul='Nanti', risiko=self.risiko('Nanti'))
        self.assertEqual(self.judul_risiko(self.program), [])

    def test_rtl_tahun_asal_yang_masih_terbuka_ikut_terus(self):
        for n in range(2):
            self.indikator(self.masalah(f'Lama {n}'), rtl='PROSES')
        kedua = self.lanjut(self.program)
        self.assertFalse(kedua.rtl.exists())
        ketiga = self.lanjut(kedua)
        self.assertEqual([m.judul for m in ketiga.masalah.all()], ['Lama 0', 'Lama 1'])
        self.assertEqual(ketiga.indikator.filter(masalah__isnull=False).count(), 2)
        RencanaTindakLanjut.objects.filter(program=self.program).update(status='SELESAI')
        self.assertFalse(self.lanjut(ketiga).masalah.exists())

    def test_rantai_dibaca_per_tingkat_bukan_per_masalah(self):
        self.indikator(self.masalah('Lama 0'), rtl='PROSES')
        kedua = self.lanjut(self.program)
        _, sedikit = hitung_kueri(lambda: rencana_siklus(kedua))
        self.program.status = 'DITETAPKAN'
        for n in range(1, 4):
            asal = self.masalah(f'Lama {n}')
            self.indikator(asal, rtl='PROSES')
            MasalahUnit.objects.create(
                program=kedua, judul=asal.judul, sumber_isian={'asal': {'masalah': asal.pk}})
        hasil, banyak = hitung_kueri(lambda: rencana_siklus(kedua))
        self.assertEqual(len(hasil['masalah']), 4)
        self.assertEqual(len(banyak), len(sedikit))

    def test_yang_tidak_dibawa_disebut_beserta_sebabnya(self):
        self.masalah('Tanpa RTL 1')
        self.indikator(self.masalah('Tanpa RTL 2'), rtl='SELESAI')
        self.indikator(status='USULAN')
        self.indikator(status='DITOLAK')
        self.indikator(status='USULAN')
        self.rtl()
        self.client.force_login(self.kepala)
        layar = self.client.get(self.url())
        for teks in ('3 indikator belum disetujui (usulan atau ditolak)',
                     '2 masalah tanpa rencana tindak lanjut yang belum selesai',
                     'Draf hanya dapat disiapkan sekali. Rencana tindak lanjut yang dibuat '
                     'sesudahnya tidak ikut dibawa.',
                     'atau tambahkan sendiri sebagai masalah'):
            self.assertContains(layar, teks)
        pesan = self.pesan(self.client.post(self.url()))
        for teks in ('3 indikator belum disetujui (usulan atau ditolak)',
                     '2 masalah tanpa rencana tindak lanjut yang belum selesai',
                     'atau tambahkan sendiri sebagai masalah'):
            self.assertIn(teks, pesan)

    def test_unit_berubah_saat_dikirim_dijawab_400(self):
        self.client.force_login(self.kepala)
        with mock.patch('akreditasi.proker_views.siapkan_tahun_berikut',
                        side_effect=ValueError('Unit sudah nonaktif')):
            jawab = self.client.post(self.url())
        self.assertContains(jawab, 'Unit sudah nonaktif', status_code=400)


class PenolakanTests(Dasar):
    def test_program_tahun_berikut_sudah_ada_ditolak(self):
        ada = buat_program(self.unit, TAHUN + 1, self.kepala)
        self.indikator(self.masalah('Berulang'), rtl='TERBUKA')
        tautan = reverse('akreditasi:proker_program_layar', args=[ada.pk])
        self.client.force_login(self.kepala)
        for status, _ in ProgramKerja.STATUS_CHOICES:
            ProgramKerja.objects.filter(pk=ada.pk).update(status=status)
            for metode in (self.client.get, self.client.post):
                with self.subTest(status=status, metode=metode.__name__):
                    jawab = metode(self.url())
                    self.assertEqual(jawab.status_code, 302)
                    pesan = self.pesan(self.client.get(jawab['Location']))
                    self.assertIn('sudah ada', pesan)
                    self.assertIn(f'href="{tautan}"', pesan)
        self.assertEqual(ProgramKerja.objects.filter(unit=self.unit).count(), 2)
        self.assertFalse(ada.masalah.exists())
        self.assertFalse(ada.indikator.exists())

    def test_jenis_lain_pada_tahun_yang_sama_juga_ditolak(self):
        ProgramKerja.objects.create(
            jenis='PRG_INST', unit=self.unit, tahun=TAHUN + 1, nomor='PRG-INST-LAMA')
        with self.assertRaises(ValidationError) as galat:
            siapkan_tahun_berikut(self.program, self.kepala)
        self.assertEqual(galat.exception.code, 'ganda')

    def test_penekan_kedua_yang_lolos_pemeriksaan_mendapat_pesan(self):
        """Program dibuat orang lain sesudah pemeriksaan: kendala unik, bukan 500."""
        ada = buat_program(self.unit, TAHUN + 1, self.kepala)
        self.client.force_login(self.kepala)
        with mock.patch('akreditasi.proker_views.program_tahun_berikut_ada', return_value=None), \
                mock.patch('akreditasi.proker_services.program.program_tahun_berikut_ada',
                           return_value=None):
            jawab = self.client.post(self.url())
        self.assertEqual(jawab.status_code, 302)
        self.assertIn(reverse('akreditasi:proker_program_layar', args=[ada.pk]), self.pesan(jawab))

    def test_status_belum_disetujui_ditolak(self):
        self.client.force_login(self.kepala)
        for status in ('DRAF', 'DIAJUKAN', 'DIREVIEW', 'DIKEMBALIKAN'):
            ProgramKerja.objects.filter(pk=self.program.pk).update(status=status)
            for metode in (self.client.get, self.client.post):
                with self.subTest(status=status, metode=metode.__name__):
                    jawab = metode(self.url())
                    self.assertEqual(jawab.status_code, 302)
                    self.assertIn('sudah disetujui atau ditetapkan', self.pesan(jawab))
                    self.client.get(jawab['Location'])
        ProgramKerja.objects.filter(pk=self.program.pk).update(status='DISETUJUI')
        self.assertEqual(self.client.get(self.url()).status_code, 200)
        self.assertFalse(ProgramKerja.objects.filter(tahun=TAHUN + 1).exists())

    def test_unit_lain_403(self):
        asing = make_user('skl_asing', 'KEPALA_UNIT', unit=self.lain)
        asesor = make_user('skl_asesor', 'ASESOR')
        staf = make_user('skl_staf', 'STAF_NAKES', unit=self.unit)
        for user in (asing, asesor, staf):
            self.client.force_login(user)
            for metode in (self.client.get, self.client.post):
                with self.subTest(user=user.username, metode=metode.__name__):
                    self.assertEqual(metode(self.url()).status_code, 403)
            with self.assertRaises(PermissionDenied):
                siapkan_tahun_berikut(self.program, user)
        self.assertFalse(ProgramKerja.objects.filter(tahun=TAHUN + 1).exists())

    def test_penanggung_jawab_pmkp_boleh(self):
        pj = make_user('skl_pj', 'STAF_NAKES', unit=self.lain)
        PenugasanPMKP.objects.create(
            user=pj, unit=self.unit, peran='PJ_PMKP_UNIT', mulai=dt.date(2025, 1, 1))
        self.assertEqual(siapkan_tahun_berikut(self.program, pj).tahun, TAHUN + 1)

    def test_unit_nonaktif_ditolak_tanpa_500(self):
        self.client.force_login(self.kepala)
        self.unit.is_active = False
        self.unit.save()
        self.assertEqual(self.client.get(self.url()).status_code, 400)
        self.assertEqual(self.client.post(self.url()).status_code, 400)
        with self.assertRaises(ValueError):
            siapkan_tahun_berikut(self.program, self.kepala)
        self.assertFalse(ProgramKerja.objects.filter(tahun=TAHUN + 1).exists())


class LayarTests(Dasar):
    def isi(self, n):
        for _ in range(n):
            self.indikator(self.masalah(f'Berulang {self.nomor_indikator}'), rtl='TERBUKA')

    def test_konfirmasi_menyebut_isi_dan_tidak_menulis(self):
        self.isi(2)
        self.indikator()
        self.rtl()
        self.client.force_login(self.kepala)
        jumlah = (ProgramKerja.objects.count(), MasalahUnit.objects.count(),
                  ProgramIndikator.objects.count(), AuditLog.objects.filter(
                      model_name='ProgramKerja').count())
        jawab = self.client.get(self.url())
        self.assertContains(jawab, f'tahun {TAHUN + 1}')
        self.assertContains(jawab, 'data-jumlah-masalah>2<')
        self.assertContains(jawab, 'data-jumlah-indikator>3<')
        self.assertContains(jawab, '1 rencana tindak lanjut yang belum selesai')
        for teks in ('Bab narasi lain', 'dasar hukum', 'mode anggaran', 'TOR', 'tautan risiko'):
            self.assertContains(jawab, teks)
        self.assertEqual(jumlah, (
            ProgramKerja.objects.count(), MasalahUnit.objects.count(),
            ProgramIndikator.objects.count(),
            AuditLog.objects.filter(model_name='ProgramKerja').count()))

    def test_kueri_konfirmasi_tidak_bertambah_per_butir(self):
        self.client.force_login(self.kepala)
        self.isi(1)
        _, sedikit = hitung_kueri(lambda: self.client.get(self.url()))
        self.isi(4)
        jawab, banyak = hitung_kueri(lambda: self.client.get(self.url()))
        self.assertContains(jawab, 'data-jumlah-indikator>5<')
        self.assertEqual(len(banyak), len(sedikit))

    def test_tombol_dan_tautan_di_bilah_aksi(self):
        layar = reverse('akreditasi:proker_program_layar', args=[self.program.pk])
        asesor = make_user('skl_asesor', 'ASESOR')
        self.client.force_login(self.kepala)
        for status, _ in ProgramKerja.STATUS_CHOICES:
            ProgramKerja.objects.filter(pk=self.program.pk).update(status=status)
            with self.subTest(status=status):
                ada = status in ('DISETUJUI', 'DITETAPKAN')
                self.assertEqual(self.url() in self.client.get(layar).content.decode(), ada)
        ProgramKerja.objects.filter(pk=self.program.pk).update(status='DITETAPKAN')
        self.client.force_login(asesor)
        self.assertNotContains(self.client.get(layar), self.url())
        berikut = buat_program(self.unit, TAHUN + 1, self.kepala)
        tautan = reverse('akreditasi:proker_program_layar', args=[berikut.pk])
        for user in (self.kepala, asesor):
            self.client.force_login(user)
            jawab = self.client.get(layar)
            self.assertNotContains(jawab, self.url())
            self.assertContains(jawab, f'href="{tautan}"')

    def test_skor_salinan_diberi_catatan_sampai_dinilai(self):
        self.isi(1)
        self.masalah('Buatan sendiri')
        baru = siapkan_tahun_berikut(self.program, self.kepala)
        MasalahUnit.objects.create(program=baru, judul='Masalah baru')
        self.client.force_login(self.kepala)
        layar = reverse('akreditasi:proker_program_layar', args=[baru.pk]) + '?tahap=5'
        jawab = self.client.get(layar)
        self.assertContains(jawab, 'Skor perlu dinilai ulang', count=1)
        self.assertNotContains(jawab, 'risiko tahun lama')
        salinan = baru.masalah.get(judul__startswith='Berulang')
        for kolom in ('u', 's', 'g', 'dampak', 'probabilitas'):
            with self.subTest(kolom=kolom):
                MasalahUnit.objects.filter(pk=salinan.pk).update(**{kolom: 2})
                self.assertNotContains(self.client.get(layar), 'Skor perlu dinilai ulang')
                MasalahUnit.objects.filter(pk=salinan.pk).update(**{kolom: 1})

    def test_asal_masalah_tampil_di_tahap_5(self):
        self.isi(1)
        baru = siapkan_tahun_berikut(self.program, self.kepala)
        self.client.force_login(self.kepala)
        jawab = self.client.get(
            reverse('akreditasi:proker_program_layar', args=[baru.pk]) + '?tahap=5')
        self.assertContains(jawab, f'Dari {self.program.nomor} ({TAHUN})')
        # Mengubah masalah tidak menghapus jejaknya.
        salinan = baru.masalah.get()
        self.client.post(
            reverse('akreditasi:proker_masalah_ubah', args=[baru.pk, salinan.pk]),
            {'judul': 'Diubah', 'u': 3, 's': 3, 'g': 3, 'dampak': 3, 'probabilitas': 3})
        salinan.refresh_from_db()
        self.assertEqual(salinan.judul, 'Diubah')
        self.assertEqual(salinan.sumber_isian['asal']['program'], self.program.nomor)
