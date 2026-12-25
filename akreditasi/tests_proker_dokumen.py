"""Tes struktur dokumen netral Program Kerja 11 Bab (``susun_dokumen``)."""
from datetime import date, datetime
from decimal import Decimal
from unittest import mock

from django.db import connection
from django.test import TestCase
from django.test.utils import CaptureQueriesContext
from django.utils import timezone
from django.utils.formats import date_format

from akreditasi.models import Category, Framework, IndikatorMutu, RumahSakitProfile, StandardItem
from akreditasi.proker_models import (
    CapaianTahunanManual, ItemRAB, KegiatanProker, MasalahUnit, PenugasanPMKP, PersetujuanProker,
    PelaksanaanKegiatan, ProgramIndikator, ProgramKerja, RencanaTindakLanjut, TargetIndikator, ValidasiDataIndikator,
)
from akreditasi.proker_services.alur import jalankan_aksi
from akreditasi.proker_services.dokumen import (
    BAB_11, Paragraf, Tabel, TandaTangan, susun_dokumen,
)
from akreditasi.proker_services.program import buat_program
from akreditasi.risiko_models import (
    CatatanIndikator, InsidenKeselamatan, RenstraFokusItem, RenstraRoadmap,
)
from akreditasi.tests_utils import make_kunjungan, make_pasien, make_unit, make_user
from pasien.models import Bed, Ruangan

BULAN = ['Jan', 'Feb', 'Mar', 'Apr', 'Mei', 'Jun', 'Jul', 'Agu', 'Sep', 'Okt', 'Nov', 'Des']


class Dasar(TestCase):
    def setUp(self):
        self.l1 = make_unit('K81-RS', 'Direktorat', level=1, jenjang_proker=1)
        self.l2 = make_unit('K81-BID', 'Bidang Yanmed', level=2, jenjang_proker=2,
                            induk_proker=self.l1)
        self.l3 = make_unit('K81-IRIN', 'Instalasi Rawat Inap', level=3, jenjang_proker=3,
                            induk_proker=self.l2)
        self.admin = make_user('k81_adm', 'ADMIN_RS')
        self.k1 = make_user('k81_k1', 'KEPALA_UNIT', unit=self.l1)
        self.k2 = make_user('k81_k2', 'KEPALA_UNIT', unit=self.l2)
        self.k3 = make_user('k81_k3', 'KEPALA_UNIT', unit=self.l3)
        self.program = buat_program(self.l3, 2027, self.admin)

    def bab(self, awalan, dok=None):
        dok = dok or susun_dokumen(self.program)
        return next(b for b in dok.bagian if b.judul.startswith(awalan))

    @staticmethod
    def teks(bagian):
        isi = []
        for blok in bagian.blok:
            if isinstance(blok, Paragraf):
                isi.append(blok.teks)
            elif isinstance(blok, Tabel):
                isi += blok.kepala + [sel for baris in blok.baris for sel in baris]
            else:
                isi += [blok.peran, blok.nama, blok.tanggal]
        return '\n'.join(isi)

    def semua_teks(self, dok):
        return '\n'.join(self.teks(b) for b in dok.bagian)

    @staticmethod
    def tabel(bagian, *kepala):
        return next(b for b in bagian.blok
                    if isinstance(b, Tabel) and set(kepala) <= set(b.kepala))

    def tanda(self, dok=None):
        return [b for b in self.bab('Bab XI.', dok).blok if isinstance(b, TandaTangan)]

    def imut(self, kode, status='DISETUJUI', target=90, **isi):
        indikator = IndikatorMutu.objects.create(
            nama_indikator=f'Indikator {kode}', kode_indikator=kode, unit=self.l3, jenis='IMU',
            target_nilai=target, **isi)
        return ProgramIndikator.objects.create(
            program=self.program, indikator=indikator, status_penetapan=status)

    def ep(self, kode='UJI 1'):
        framework = Framework.active() or Framework.objects.create(name='F', version='81')
        pokja, _ = Category.objects.get_or_create(framework=framework, code='UJI81', name='Uji')
        return StandardItem.objects.create(
            category=pokja, sub_standard='S', sub_title='T', code=kode, description=kode)

    def insiden(self, jenis='KNC', tanggal=date(2026, 3, 5), **isi):
        return InsidenKeselamatan.objects.create(
            unit=self.l3, tanggal_kejadian=tanggal, jenis_insiden=jenis,
            tingkat_keparahan='MINOR', lokasi_kejadian='Kamar RAHASIA-12',
            deskripsi_kejadian='Pasien RM-000123 terjatuh', **isi)


class SusunanTests(Dasar):
    def test_prg_inst_memuat_11_bab_berurutan(self):
        self.assertEqual(len(BAB_11), 12)
        self.assertEqual(BAB_11[0], 'Kop Surat & Identitas Regulasi')
        self.assertEqual(BAB_11[1], 'Bab I. Pendahuluan')
        self.assertEqual(BAB_11[-1], 'Bab XI. Penutup & Pengesahan')
        self.assertEqual([b.judul for b in susun_dokumen(self.program).bagian], list(BAB_11))

    def test_bab_kosong_belum_diisi(self):
        dok = susun_dokumen(self.program)
        for awalan in ('Bab VI.', 'Bab VII.', 'Bab VIII.'):
            self.assertEqual(self.bab(awalan, dok).blok, [Paragraf('Belum diisi')], awalan)
        for awalan in ('Bab I.', 'Bab II.', 'Bab III.', 'Bab IV.', 'Bab V.', 'Bab IX.',
                       'Bab X.', 'Bab XI.'):
            self.assertIn(Paragraf('Belum diisi'), self.bab(awalan, dok).blok, awalan)

    def test_nomor_dokumen_di_kop(self):
        RumahSakitProfile.objects.all().delete()
        RumahSakitProfile.objects.create(name='RS Contoh', alamat='Jalan Satu', kota='Padang')
        dok = susun_dokumen(self.program)
        self.assertEqual(dok.nomor, self.program.nomor)
        self.assertEqual(dok.kop['nomor'], self.program.nomor)
        self.assertEqual(dok.kop['rumah_sakit'], 'RS Contoh')
        self.assertEqual(dok.kop['alamat'], 'Jalan Satu, Padang')
        self.assertEqual(dok.kop['tahun'], '2027')
        self.assertEqual(dok.judul, 'Program Kerja Instalasi Rawat Inap Tahun 2027')
        identitas = dict(self.bab('Kop Surat', dok).blok[0].baris)
        self.assertEqual(identitas['Nomor Dokumen'], self.program.nomor)
        self.assertEqual(identitas['Tahun Anggaran'], '2027')

    def test_tanda_draf_hilang_setelah_ditetapkan(self):
        self.assertEqual(susun_dokumen(self.program).kop['tanda'], 'DRAF - belum ditetapkan')
        for aksi, user in (('AJUKAN', self.k3), ('TERUSKAN', self.k2), ('TETAPKAN', self.k1)):
            jalankan_aksi(self.program, aksi, user)
        self.assertEqual(susun_dokumen(self.program).kop['tanda'], '')

    def test_rk_unit_bukan_dokumen_11_bab(self):
        l4 = make_unit('K81-A', 'Bangsal A', level=4, jenjang_proker=4, induk_proker=self.l3)
        with self.assertRaises(ValueError):
            susun_dokumen(buat_program(l4, 2027, self.admin))

    def test_isian_pengguna_tidak_diubah(self):
        teks = 'Baris satu <b> & dua\r\nBaris dua ' + 'x' * 5000
        self.program.pendahuluan = teks
        self.program.penutup = teks
        self.program.save()
        dok = susun_dokumen(self.program)
        self.assertIn(Paragraf(teks), self.bab('Bab I.', dok).blok)
        self.assertIn(Paragraf(teks), self.bab('Bab XI.', dok).blok)


class TandaTanganTests(Dasar):
    def test_bab_xi_empat_tanda_tangan_tanpa_komite(self):
        tanda = self.tanda()
        self.assertEqual([t.peran for t in tanda], [
            'Penyusun', 'Reviewer Instalasi', 'Reviewer Bidang', 'Direktur Utama'])
        self.assertEqual([(t.nama, t.tanggal) for t in tanda],
                         [('k81_adm', ''), ('', ''), ('', ''), ('', '')])
        self.assertNotIn('komite', self.teks(self.bab('Bab XI.')).lower())

    def test_langkah_yang_sudah_terjadi_memberi_nama_dan_tanggal(self):
        self.k2.first_name, self.k2.last_name = 'Siti', 'Aminah'
        self.k2.save()
        hari = date_format(timezone.localdate(), 'j F Y')
        jalankan_aksi(self.program, 'AJUKAN', self.k3)
        jalankan_aksi(self.program, 'TERUSKAN', self.k2)
        self.assertEqual([(t.nama, t.tanggal) for t in self.tanda()],
                         [('k81_k3', hari), ('k81_k3', hari), ('Siti Aminah', hari), ('', '')])

    def test_langkah_sebelum_pengembalian_dan_revisi_tidak_berlaku(self):
        jalankan_aksi(self.program, 'AJUKAN', self.k3)
        jalankan_aksi(self.program, 'TERUSKAN', self.k2)
        jalankan_aksi(self.program, 'KEMBALIKAN', self.k1, 'Perbaiki anggaran dahulu')
        self.assertEqual([t.nama for t in self.tanda()[1:]], ['', '', ''])
        jalankan_aksi(self.program, 'AJUKAN', self.k3)
        self.assertEqual([t.nama for t in self.tanda()[1:]], ['k81_k3', '', ''])
        jalankan_aksi(self.program, 'TERUSKAN', self.k2)
        jalankan_aksi(self.program, 'TETAPKAN', self.k1)
        self.assertEqual([t.nama for t in self.tanda()[1:]], ['k81_k3', 'k81_k2', 'k81_k1'])
        jalankan_aksi(self.program, 'BUKA_REVISI', self.k1, 'Perubahan jadwal kegiatan')
        self.assertEqual([t.nama for t in self.tanda()[1:]], ['', '', ''])

    def test_pengaju_bukan_kepala_tidak_dicetak_sebagai_reviewer_instalasi(self):
        pj = make_user('k81_pj', 'STAF', unit=self.l3)
        PenugasanPMKP.objects.create(user=pj, unit=self.l3, peran='PJ_PMKP_UNIT')
        jalankan_aksi(self.program, 'AJUKAN', pj)
        hari = date_format(timezone.localdate(), 'j F Y')
        self.assertEqual([(t.nama, t.tanggal) for t in self.tanda()[:2]],
                         [('k81_pj', hari), ('', '')])
        # Menjadi kepala sesudahnya tidak menjadikannya reviewer.
        self.k3.profile.delete()
        pj.profile.role = 'KEPALA_UNIT'
        pj.profile.save()
        self.assertEqual(self.tanda()[1].nama, '')

    def test_jejak_menyimpan_nama_dan_peran_saat_langkah_terjadi(self):
        self.k3.first_name = 'Budi'
        self.k3.save()
        jalankan_aksi(self.program, 'AJUKAN', self.k3)
        jalankan_aksi(self.program, 'TERUSKAN', self.k2)
        jalankan_aksi(self.program, 'TETAPKAN', self.k1)
        self.assertEqual(
            list(PersetujuanProker.objects.order_by('pk').values_list(
                'aksi', 'nama_pelaku', 'peran_pelaku')),
            [('AJUKAN', 'Budi', 'KEPALA_UNIT'), ('TERUSKAN', 'k81_k2', 'KEPALA_UNIT'),
             ('TETAPKAN', 'k81_k1', 'KEPALA_UNIT')])
        pj = make_user('k81_pj2', 'STAF_NAKES', unit=self.l2)
        PenugasanPMKP.objects.create(user=pj, unit=self.l2, peran='PJ_PMKP_UNIT')
        jalankan_aksi(buat_program(self.l2, 2027, self.admin), 'AJUKAN', pj)
        self.assertEqual(PersetujuanProker.objects.order_by('pk').last().peran_pelaku, 'PJ_PMKP')

    def test_ganti_jabatan_nama_dan_hapus_akun_tidak_mengubah_tanda_tangan(self):
        for aksi, user in (('AJUKAN', self.k3), ('TERUSKAN', self.k2), ('TETAPKAN', self.k1)):
            jalankan_aksi(self.program, aksi, user)
        sebelum = self.tanda()
        self.assertEqual([t.nama for t in sebelum], ['k81_k3', 'k81_k3', 'k81_k2', 'k81_k1'])
        self.k3.profile.role = 'STAF_NAKES'
        self.k3.profile.unit_kerja = self.l2
        self.k3.profile.save()
        self.k2.first_name = 'Nama Baru'
        self.k2.save()
        self.assertEqual(self.tanda(), sebelum)
        self.k1.delete()
        self.k3.delete()
        self.assertEqual(self.tanda(), sebelum)

    def test_program_rs_ditetapkan_tetap_walau_akun_penyusun_berubah(self):
        rs = buat_program(self.l1, 2027, self.admin)
        jalankan_aksi(rs, 'TETAPKAN', self.k1)
        sebelum = susun_dokumen(ProgramKerja.objects.get(pk=rs.pk))
        self.admin.first_name = 'Nama Baru'
        self.admin.save()
        self.assertEqual(susun_dokumen(ProgramKerja.objects.get(pk=rs.pk)), sebelum)
        self.admin.delete()
        self.assertEqual(susun_dokumen(ProgramKerja.objects.get(pk=rs.pk)), sebelum)
        self.assertEqual(self.tanda(sebelum)[0].nama, 'k81_adm')

    def test_baris_lama_tanpa_nama_penyusun_memakai_akun_pembuat(self):
        ProgramKerja.objects.filter(pk=self.program.pk).update(nama_penyusun='')
        self.program.refresh_from_db()
        self.assertEqual(self.tanda()[0].nama, 'k81_adm')

    def test_baris_lama_tanpa_peran_tidak_mengisi_reviewer(self):
        for aksi, user in (('AJUKAN', self.k3), ('TERUSKAN', self.k2), ('TETAPKAN', self.k1)):
            PersetujuanProker.objects.create(program=self.program, aksi=aksi, oleh=user)
        self.assertEqual([t.nama for t in self.tanda()], ['k81_k3', '', 'k81_k2', 'k81_k1'])

    def test_jenjang_yang_tidak_ada_ditandai_tidak_berlaku(self):
        bidang = buat_program(self.l2, 2027, self.admin)
        jalankan_aksi(bidang, 'AJUKAN', self.k2)
        jalankan_aksi(bidang, 'TETAPKAN', self.k1)
        self.assertEqual([t.nama for t in self.tanda(susun_dokumen(bidang))],
                         ['k81_k2', 'Tidak berlaku', 'k81_k2', 'k81_k1'])
        rs = buat_program(self.l1, 2027, self.admin)
        jalankan_aksi(rs, 'TETAPKAN', self.k1)
        self.assertEqual([t.nama for t in self.tanda(susun_dokumen(rs))],
                         ['k81_adm', 'Tidak berlaku', 'Tidak berlaku', 'k81_k1'])


class IsiBabTests(Dasar):
    def test_pendahuluan_visi_renstra_dan_kapasitas(self):
        RumahSakitProfile.objects.all().delete()
        RumahSakitProfile.objects.create(name='RS', visi='Unggul', misi='Satu\nDua')
        RenstraRoadmap.objects.filter(tahun=2027).delete()
        teks = self.teks(self.bab('Bab I.'))
        for potongan in ('Visi: Unggul', 'Misi: Satu\nDua', 'Renstra tahun 2027:',
                         'tahun 2026', 'Tidak tersedia'):
            self.assertIn(potongan, teks)
        blok = self.bab('Bab I.').blok
        self.assertEqual(blok[blok.index(Paragraf('Renstra tahun 2027:')) + 1],
                         Paragraf('Belum diisi'))

        renstra = RenstraRoadmap.objects.create(tahun=2027, isu_strategis='Digitalisasi')
        RenstraFokusItem.objects.create(roadmap=renstra, nama_fokus='RME', target_label='100%')
        self.program.induk = buat_program(self.l2, 2027, self.admin)
        self.program.induk.tujuan_umum = 'Tujuan bidang'
        self.program.induk.save()
        self.program.save()
        teks = self.teks(self.bab('Bab I.'))
        for potongan in ('Isu strategis: Digitalisasi', 'RME', 'Tujuan bidang'):
            self.assertIn(potongan, teks)

    def test_latar_belakang_rekap_tahun_data_tanpa_uraian(self):
        self.insiden('KNC', date(2026, 3, 5))
        self.insiden('KTD', date(2026, 3, 9), grading='MERAH', rca_dilakukan=True)
        self.insiden('KTD', date(2026, 7, 1), grading='KUNING')
        self.insiden('KPC', date(2027, 1, 1))  # tahun program, bukan tahun data
        bab = self.bab('Bab II.')
        jenis = dict(self.tabel(bab, 'Jenis insiden').baris)
        self.assertEqual((jenis['KNC'], jenis['KTD'], jenis['KPC']), ('1', '2', '0'))
        bulan = dict(self.tabel(bab, 'Bulan').baris)
        self.assertEqual((bulan['Maret'], bulan['Juli'], bulan['Januari']), ('2', '1', '0'))
        grading = dict(self.tabel(bab, 'Grading risiko').baris)
        self.assertEqual(
            (grading['Merah'], grading['Kuning'], grading['Belum di-grading']), ('1', '1', '1'))
        rca = dict(self.tabel(bab, 'Status RCA').baris)
        self.assertEqual((rca['Sudah dilakukan'], rca['Belum dilakukan']), ('1', '1'))
        teks = self.semua_teks(susun_dokumen(self.program))
        self.assertIn('tahun 2026', teks)
        self.assertNotIn('RAHASIA-12', teks)
        self.assertNotIn('RM-000123', teks)

    def test_latar_belakang_indikator_di_bawah_target_dan_masalah_ber_ep(self):
        for kode, nilai in (('IMU-RENDAH', 70), ('IMU-TERCAPAI', 95)):
            CapaianTahunanManual.objects.create(
                indikator=self.imut(kode).indikator, tahun=2026, nilai=nilai, sumber='Arsip')
        m = MasalahUnit.objects.create(program=self.program, judul='Asesmen terlambat',
                                       u=5, s=5, g=4)
        m.ep_terkait.add(self.ep('PP 1 EP 1'))
        MasalahUnit.objects.create(program=self.program, judul='Tanpa tautan')
        bab = self.bab('Bab II.')
        rendah = self.tabel(bab, 'Indikator', 'Capaian 2026')
        self.assertEqual(
            rendah.baris,
            [['IMU-RENDAH - Indikator IMU-RENDAH', '70% (dicatat manual)', '>= 90% (target umum)', '77,78%']])
        masalah = self.tabel(bab, 'Masalah', 'EP STARKES')
        self.assertEqual(masalah.baris, [
            ['1', 'Asesmen terlambat', 'Instalasi Rawat Inap', 'PP 1 EP 1', '14']])

    def test_tujuan_memuat_target_dan_kalimat_baku(self):
        pi = self.imut('IMU-1')
        TargetIndikator.objects.create(indikator=pi.indikator, tahun=2027, triwulan=0, nilai=95)
        self.imut('IMU-USUL', status='USULAN')
        teks = self.teks(self.bab('Bab III.'))
        for potongan in ('2 x 24 jam', '45 hari', 'IMU-1', '>= 95%', 'Target 2027'):
            self.assertIn(potongan, teks)
        self.assertNotIn('IMU-USUL', teks)

    def test_kegiatan_metode_sasaran_gantt_dan_formulir(self):
        pi = self.imut('IMU-1')
        TargetIndikator.objects.create(
            indikator=pi.indikator, tahun=2027, triwulan=1, nilai=Decimal('87.5'))
        k = KegiatanProker.objects.create(
            program=self.program, urutan=1, rincian='Audit harian', kelompok='MUTU',
            metode='TELUSUR_LAPANGAN', jadwal_bulan=[1, 3], pj_teks='Kepala Ruang',
            program_indikator=pi, mitigasi='Cek ulang')
        k.ep_terkait.add(self.ep('PMKP 4 EP 2'))
        dok = susun_dokumen(self.program)

        pokok = self.bab('Bab IV.', dok)
        self.assertIn(Paragraf('Mutu'), pokok.blok)
        self.assertEqual(self.tabel(pokok, 'EP STARKES').baris, [
            ['1', 'Audit harian', '-', 'IMU-1 - Indikator IMU-1', 'Cek ulang', 'PMKP 4 EP 2']])
        self.assertEqual(self.tabel(self.bab('Bab V.', dok), 'Metode').baris, [
            ['1', 'Audit harian', 'Telusur lapangan', '2 kali setahun (Januari, Maret)']])
        sasaran = self.tabel(self.bab('Bab VI.', dok), 'TW I')
        self.assertEqual(sasaran.baris[0][:7], [
            '1. Audit harian', 'IMU-1 - Indikator IMU-1', '>= 90% (target umum)', '>= 87,5%',
            '>= 90% (target umum)', '>= 90% (target umum)', '>= 90% (target umum)'])
        gantt = self.tabel(self.bab('Bab VII.', dok), 'Penanggung Jawab')
        self.assertEqual(gantt.kepala, ['No', 'Kegiatan', *BULAN, 'Penanggung Jawab'])
        self.assertEqual(gantt.baris, [
            ['1', 'Audit harian', 'X', '', 'X', *[''] * 9, 'Kepala Ruang']])
        self.assertEqual(len(gantt.lebar), 15)
        formulir = self.teks(self.bab('Bab X.', dok))
        for potongan in ('Undangan, Absensi, Materi, dan Notulensi', 'Audit harian'):
            self.assertIn(potongan, formulir)

    def test_tabel_gantt_12_kolom_bulan(self):
        KegiatanProker.objects.create(program=self.program, urutan=1, rincian='A')
        gantt = self.tabel(self.bab('Bab VII.'), 'Penanggung Jawab')
        self.assertEqual(gantt.kepala[2:14], BULAN)
        self.assertEqual(len(gantt.baris[0]), 15)

    def test_anggaran_rutin_dan_usulan_rab(self):
        k = KegiatanProker.objects.create(program=self.program, urutan=1, rincian='Latih')
        self.assertEqual(self.bab('Bab VIII.').blok, [
            Paragraf('Rencana Anggaran Biaya program ini tahun 2027:'),
            Paragraf('Kegiatan program ini: Tanpa Biaya Tambahan (Rutin).')])
        self.program.mode_anggaran = 'USULAN_RAB'
        self.program.save()
        self.assertEqual(self.bab('Bab VIII.').blok[-1], Paragraf('Belum diisi'))
        ItemRAB.objects.create(kegiatan=k, uraian='Tablet', volume=Decimal('2'), satuan='unit',
                               harga_satuan=Decimal('4500000'), kode_coa='5.1')
        rab = self.tabel(self.bab('Bab VIII.'), 'Uraian')
        self.assertEqual(rab.baris, [
            ['1', 'Tablet', '2', 'unit', 'Rp 4.500.000', 'Rp 9.000.000', '5.1'],
            ['', 'Total program ini', '', '', '', 'Rp 9.000.000', '']])

    def test_evaluasi_memuat_jadwal_baku(self):
        teks = self.teks(self.bab('Bab IX.'))
        for potongan in ('tanggal 5', 'triwulan', 'Direktur Utama'):
            self.assertIn(potongan, teks)

    def test_tanpa_kode_internal(self):
        self.insiden('KTD', grading='MERAH')
        KegiatanProker.objects.create(
            program=self.program, urutan=1, rincian='A', kelompok='AUDIT_PPK_CP', metode='IHT',
            perspektif='PROSES_BISNIS_INTERNAL', program_indikator=self.imut('IMU-1'))
        teks = self.semua_teks(susun_dokumen(self.program))
        for kode in ('DRAF\n', 'PRG_INST', 'AUDIT_PPK_CP', 'PROSES_BISNIS', 'RUTIN', 'MERAH',
                     'DISETUJUI'):
            self.assertNotIn(kode, teks)


class KejujuranTests(Dasar):
    def test_indikator_nonaktif_tidak_tampil_sebagai_kesenjangan(self):
        for kode, aktif in (('IMU-AKTIF', True), ('IMU-MATI', False)):
            CapaianTahunanManual.objects.create(
                indikator=self.imut(kode, aktif=aktif).indikator, tahun=2026, nilai=10,
                sumber='Arsip')
        rendah = self.tabel(self.bab('Bab II.'), 'Indikator', 'Capaian 2026')
        self.assertEqual([b[0] for b in rendah.baris], ['IMU-AKTIF - Indikator IMU-AKTIF'])

    def test_rca_dari_tanda_atau_rtl_lengkap(self):
        lengkap, kosong = (self.insiden(grading='MERAH') for _ in range(2))
        self.insiden(grading='KUNING', rca_dilakukan=True)
        for insiden, capa in ((lengkap, 'Pasang pengaman'), (kosong, '')):
            RencanaTindakLanjut.objects.create(
                program=self.program, insiden=insiden, pemicu='INSIDEN_KUNING_MERAH',
                tahun=2026, bulan=3, akar_masalah=['Lantai licin'], rtl_capa=capa)
        rca = dict(self.tabel(self.bab('Bab II.'), 'Status RCA').baris)
        self.assertEqual(
            (rca['Wajib RCA'], rca['Sudah dilakukan'], rca['Belum dilakukan']), ('3', '2', '1'))

    def test_konsolidasi_rab_unit_di_bawahnya(self):
        l4 = make_unit('K81-A', 'Bangsal A', level=4, jenjang_proker=4, induk_proker=self.l3)
        anak = buat_program(l4, 2027, self.admin)
        k = KegiatanProker.objects.create(program=anak, urutan=1, rincian='Beli')
        ItemRAB.objects.create(kegiatan=k, uraian='B', volume=2, satuan='x', harga_satuan=1500)
        KegiatanProker.objects.create(program=self.program, urutan=1, rincian='Rapat')
        blok = self.bab('Bab VIII.').blok
        judul = Paragraf('Konsolidasi RAB unit di bawahnya tahun 2027:')
        self.assertLess(
            blok.index(Paragraf('Kegiatan program ini: Tanpa Biaya Tambahan (Rutin).')),
            blok.index(judul))
        self.assertEqual(blok[blok.index(judul) + 1].baris, [
            ['Bangsal A', anak.nomor, 'Draf', 'Rp 3.000'],
            ['Total', '', '', 'Rp 3.000'],
            ['Total yang sudah ditetapkan', '', '', 'Rp 0']])
        ProgramKerja.objects.filter(pk=anak.pk).update(status='DITETAPKAN')
        tabel = self.tabel(self.bab('Bab VIII.'), 'Nomor Program')
        self.assertEqual(tabel.baris[-1][-1], 'Rp 3.000')
        self.assertEqual(tabel.rata, ['kiri', 'kiri', 'kiri', 'kanan'])
        # Program bidang dan rumah sakit juga memuatnya.
        rs = buat_program(self.l1, 2027, self.admin)
        tabel = self.tabel(self.bab('Bab VIII.', susun_dokumen(rs)), 'Nomor Program')
        self.assertEqual(tabel.baris[-2][-1], 'Rp 3.000')

    def test_indikator_belum_dinilai_dan_bulan_dikunci_disebut(self):
        pi = self.imut('IMU-KOSONG')
        CatatanIndikator.objects.create(
            indikator=pi.indikator, tahun=2026, bulan=2, nilai_numerator=1, nilai_denominator=10)
        ValidasiDataIndikator.objects.create(
            indikator=pi.indikator, tahun=2026, bulan=2, pemicu='RUTIN', metode='REABSTRAKSI',
            populasi=10, sampel=10, sesuai=1, status='PERLU_KOREKSI')
        teks = self.teks(self.bab('Bab II.'))
        self.assertIn('1 indikator belum dapat dinilai pada tahun 2026.', teks)
        self.assertIn('1 indikator memiliki bulan yang dikunci untuk koreksi', teks)

    def test_tahun_data_berjalan_dan_belum_mulai(self):
        self.insiden()
        with mock.patch('django.utils.timezone.localdate', return_value=date(2026, 6, 30)):
            dok = susun_dokumen(self.program)
        for judul in ('Profil kapasitas', 'Rekapitulasi insiden', 'Capaian indikator mutu'):
            baris = next(b.teks for bagian in dok.bagian[1:3] for b in bagian.blok
                         if isinstance(b, Paragraf) and b.teks.startswith(judul))
            self.assertIn('(data sampai 30 Juni 2026)', baris)
        self.assertIn('Tempat tidur aktif saat dokumen dibuat', self.teks(self.bab('Bab I.', dok)))

        with mock.patch('django.utils.timezone.localdate', return_value=date(2025, 6, 30)):
            dok = susun_dokumen(self.program)
        for awalan in ('Bab I.', 'Bab II.'):
            bab = self.bab(awalan, dok)
            self.assertIn(Paragraf('Belum ada data'), bab.blok)
            self.assertFalse([b for b in bab.blok if isinstance(b, Tabel)
                              and ({'Ukuran', 'Jenis insiden'} & set(b.kepala))])

    def test_tahun_di_judul_rab_dan_masalah(self):
        KegiatanProker.objects.create(program=self.program, urutan=1, rincian='A')
        dok = susun_dokumen(self.program)
        self.assertIn('tahun 2027', self.bab('Bab VIII.', dok).blok[0].teks)
        self.assertIn('Masalah prioritas program tahun 2027', self.teks(self.bab('Bab II.', dok)))

    def test_ruangan_belum_dipetakan_dicetak_bila_ada_angka_rawat_inap(self):
        Ruangan.objects.create(kode='K81-R1', nama='R1', jenis='RANAP')
        jumlah = Ruangan.objects.filter(jenis__in=('RANAP', 'ICU'), unit_kerja=None).count()
        kalimat = (f'Catatan: {jumlah} ruangan rawat inap di rumah sakit belum dipetakan ke unit '
                   'kerja; tempat tidurnya belum ikut dihitung pada unit mana pun.')

        def catatan(program):
            teks = self.semua_teks(susun_dokumen(program))
            self.assertNotIn('K81-R', teks)
            return [b for b in teks.split('\n') if 'belum dipetakan' in b]

        # Unit tanpa tempat tidur dan tanpa hari perawatan: tidak ada angka rawat inap.
        self.assertEqual(catatan(self.program), [])
        self.assertEqual(catatan(buat_program(self.l1, 2027, self.admin)), [kalimat])

        ruang = Ruangan.objects.create(kode='K81-R2', nama='R2', jenis='RANAP', unit_kerja=self.l3)
        Bed.objects.create(ruangan=ruang, kode_bed='1')
        self.assertEqual(catatan(self.program), [kalimat])

    def test_ruangan_belum_dipetakan_dicetak_bila_hanya_hari_perawatan(self):
        Ruangan.objects.create(kode='K81-R1', nama='R1', jenis='RANAP')
        make_kunjungan(
            make_pasien('K81-1', 'Pasien'), 'K81-V1', unit_kerja=self.l3, status='RANAP',
            tanggal_masuk=timezone.make_aware(datetime(2026, 3, 1)))
        self.assertIn('belum dipetakan', self.semua_teks(susun_dokumen(self.program)))

    def test_judul_bukti_bab_x_menyebut_data_sampai_pada_tahun_berjalan(self):
        k = KegiatanProker.objects.create(
            program=self.program, urutan=1, rincian='A', jadwal_bulan=[1])
        PelaksanaanKegiatan.objects.create(
            kegiatan=k, bulan=1, status='DILAKUKAN', tanggal=date(2027, 1, 5))
        for hari, ada in ((date(2027, 6, 30), True), (date(2028, 1, 2), False)):
            with mock.patch('django.utils.timezone.localdate', return_value=hari):
                teks = self.teks(self.bab('Bab X.'))
            self.assertIn('Kelengkapan bukti kegiatan', teks)
            self.assertEqual('tahun 2027 (data sampai 30 Juni 2027):' in teks, ada)


class KueriTests(Dasar):
    def _isi(self, awal, jumlah):
        ep = self.ep(f'K81 EP {awal}')
        for n in range(awal, awal + jumlah):
            pi = self.imut(f'IMU-{n}')
            CapaianTahunanManual.objects.create(
                indikator=pi.indikator, tahun=2026, nilai=50, sumber='Arsip')
            m = MasalahUnit.objects.create(program=self.program, judul=f'Masalah {n}')
            m.ep_terkait.add(ep)
            k = KegiatanProker.objects.create(
                program=self.program, urutan=n, rincian=f'Kegiatan {n}', program_indikator=pi,
                jadwal_bulan=[1], pj_user=self.k3)
            k.ep_terkait.add(ep)
            ItemRAB.objects.create(kegiatan=k, uraian='B', volume=1, satuan='x', harga_satuan=10)
            self.insiden()

    def test_jumlah_kueri_tetap(self):
        self._isi(1, 2)
        susun_dokumen(self.program)  # baris konfigurasi tunggal dibuat saat pertama dibaca
        with CaptureQueriesContext(connection) as sedikit:
            susun_dokumen(self.program)
        self._isi(10, 10)
        with CaptureQueriesContext(connection) as banyak:
            susun_dokumen(self.program)
        self.assertEqual(len(banyak), len(sedikit))

    def test_program_besar_jumlah_kueri_tetap(self):
        self._besar(0, kegiatan=1, item=1, indikator=1, unit=1)
        susun_dokumen(self.program)
        with CaptureQueriesContext(connection) as sedikit:
            susun_dokumen(self.program)
        self._besar(1, kegiatan=59, item=199, indikator=29, unit=94)
        with CaptureQueriesContext(connection) as banyak:
            dok = susun_dokumen(self.program)
        self.assertEqual(len(banyak), len(sedikit))
        self.assertEqual(len(self.tabel(self.bab('Bab VII.', dok), 'No').baris), 60)
        self.assertEqual(len(self.tabel(self.bab('Bab VIII.', dok), 'Uraian').baris), 201)
        self.assertEqual(
            len(self.tabel(self.bab('Bab VIII.', dok), 'Nomor Program').baris), 95 + 2)

    def _besar(self, awal, *, kegiatan, item, indikator, unit):
        imut = [self.imut(f'IMU-B{awal}-{n}') for n in range(indikator)]
        daftar = [KegiatanProker.objects.create(
            program=self.program, urutan=awal * 100 + n, rincian=f'K{n}', jadwal_bulan=[1],
            program_indikator=imut[n % len(imut)]) for n in range(kegiatan)]
        ItemRAB.objects.bulk_create([ItemRAB(
            kegiatan=daftar[n % len(daftar)], uraian=f'I{n}', volume=1, satuan='x',
            harga_satuan=10) for n in range(item)])
        for n in range(unit):
            l4 = make_unit(f'K81-U{awal}-{n}', f'Unit {awal}-{n}', level=4, jenjang_proker=4,
                           induk_proker=self.l3)
            anak = ProgramKerja.objects.create(
                jenis='RK_UNIT', unit=l4, tahun=2027, nomor=f'RK-{awal}-{n}', induk=self.program)
            # Program bawahan berisi indikator, kegiatan, dan RAB.
            indikator_anak = IndikatorMutu.objects.create(
                nama_indikator='Anak', kode_indikator=f'IMU-A{awal}-{n}', unit=l4, jenis='IMU',
                target_nilai=90)
            pi = ProgramIndikator.objects.create(
                program=anak, indikator=indikator_anak, status_penetapan='DISETUJUI')
            keg = KegiatanProker.objects.create(
                program=anak, urutan=1, rincian='Anak', jadwal_bulan=[1], program_indikator=pi)
            ItemRAB.objects.create(kegiatan=keg, uraian='B', volume=1, satuan='x', harga_satuan=10)
