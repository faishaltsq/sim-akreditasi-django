"""Tabel Tahap 5 dan 6 sesuai dokumen, risk register, dan capaian tahunan manual (Task 3C.4)."""
from decimal import Decimal
from unittest import mock

from django.core.exceptions import ValidationError
from django.db import connection
from django.db.models.query import QuerySet
from django.test.utils import CaptureQueriesContext

from akreditasi.models import AuditLog
from akreditasi.proker_models import (
    CapaianTahunanManual, MasalahUnit, ProgramKerja, TargetIndikator,
)
from akreditasi.proker_services import indikator as layanan_indikator
from akreditasi.proker_services import prioritas as layanan_prioritas
from akreditasi.risiko_models import CatatanIndikator
from akreditasi.system_models import SystemConfig
from akreditasi.tests_proker_views_indikator import IndikatorViewDasar
from akreditasi.tests_utils import make_user


class TabelDasar(IndikatorViewDasar):
    def masalah(self, judul='M', program=None, **kw):
        isian = dict(u=1, s=1, g=1, dampak=1, probabilitas=1)
        isian.update(kw)
        return MasalahUnit.objects.create(program=program or self.prog_a, judul=judul, **isian)

    def target(self, indikator, nilai, tahun=None, triwulan=0):
        return TargetIndikator.objects.create(
            indikator=indikator, tahun=tahun or self.prog_a.tahun, triwulan=triwulan,
            nilai=Decimal(nilai))

    def bagian(self, html, mulai, akhir='</table>'):
        self.assertIn(mulai, html)
        return html.split(mulai, 1)[1].split(akhir, 1)[0]


class TabelMasalahTests(TabelDasar):
    def test_tabel_urut_prioritas_dengan_indikator_dan_target(self):
        rendah = self.masalah('Rendah')
        tinggi = self.masalah('Tinggi', u=5, s=5, g=5, data_pendukung='Data 12 kejadian')
        a = self.ind(self.unit_a, 'T34-A', nama_indikator='Ind A')
        b = self.ind(self.unit_a, 'T34-B', nama_indikator='Ind B')
        c = self.ind(self.unit_a, 'T34-C', nama_indikator='Ind Ditolak')
        self.usulan(self.prog_a, a, masalah=tinggi, status_penetapan='DISETUJUI')
        self.usulan(self.prog_a, b, masalah=tinggi)
        self.usulan(self.prog_a, c, masalah=tinggi, status_penetapan='DITOLAK')
        self.target(a, '91')
        self.target(a, '50', triwulan=1)
        self.target(b, '70', tahun=self.prog_a.tahun - 1)  # tahun lain tidak dipakai

        tabel = layanan_prioritas.tabel_masalah_indikator(self.prog_a)
        self.assertEqual([(t['no'], t['masalah'], t['data']) for t in tabel],
                         [(1, tinggi, 'Data 12 kejadian'), (2, rendah, '')])
        self.assertEqual(tabel[0]['indikator'], [a, b])
        self.assertEqual(tabel[0]['target'], [Decimal('91'), Decimal('85')])

        self.client.force_login(self.kepala_a)
        html = self.layar(self.prog_a, 5).content.decode()
        isi = self.bagian(html, 'data-tabel-masalah-indikator')
        for judul in ('<th>No</th>', 'Masalah dan data', 'Indikator mutu', 'Target'):
            self.assertIn(judul, isi)
        self.assertNotIn('Program asal', isi)
        self.assertNotIn('Ind Ditolak', isi)
        blok = self.bagian(isi, f'data-masalah-baris="{tinggi.pk}"', '</tbody>')
        for teks in ('Data 12 kejadian', 'Ind A', '91 %', 'Ind B', '85 %'):
            self.assertIn(teks, blok)
        self.assertLess(blok.index('91 %'), blok.index('Ind B'))  # target sejajar indikatornya
        self.assertEqual(blok.count('>Usulan<'), 1)
        self.assertLess(isi.index('Tinggi'), isi.index('Rendah'))

    def test_masalah_tanpa_indikator_tetap_tampil(self):
        kosong = self.masalah('Tanpa indikator')
        ditolak = self.masalah('Hanya ditolak')
        self.usulan(self.prog_a, self.ind(self.unit_a, 'T34-A'), masalah=ditolak,
                    status_penetapan='DITOLAK')
        tabel = layanan_prioritas.tabel_masalah_indikator(self.prog_a)
        self.assertEqual([(t['masalah'], t['indikator'], t['target']) for t in tabel],
                         [(kosong, [], []), (ditolak, [], [])])
        self.client.force_login(self.kepala_a)
        isi = self.bagian(self.layar(self.prog_a, 5).content.decode(), 'data-tabel-masalah-indikator')
        self.assertEqual(isi.count('Belum ada indikator'), 2)

    def test_semua_masalah_dan_kueri_tetap(self):
        def isi(mulai, n):
            for i in range(mulai, mulai + n):
                m = self.masalah(f'M{i}')
                for j in range(2):
                    ind = self.ind(self.unit_a, f'T34-{i}-{j}')
                    self.usulan(self.prog_a, ind, masalah=m)
                    self.target(ind, '90')

        isi(0, 1)
        SystemConfig._solo_cache = None
        SystemConfig.get_solo()  # singgahan 10 detik: jangan sampai terhitung
        with CaptureQueriesContext(connection) as satu:
            layanan_prioritas.tabel_masalah_indikator(self.prog_a)
        isi(1, 11)
        SystemConfig._solo_cache = None
        SystemConfig.get_solo()  # singgahan 10 detik: jangan sampai terhitung
        with CaptureQueriesContext(connection) as dua_belas:
            tabel = layanan_prioritas.tabel_masalah_indikator(self.prog_a)
        self.assertEqual(len(tabel), 12)
        self.assertEqual(len(satu), len(dua_belas))

    def test_di_atas_unit_memuat_masalah_turunan_dan_program_asal(self):
        induk = ProgramKerja.objects.create(
            jenis='PRG_INST', unit=self.irin, tahun=self.tahun, nomor='T34/INST')
        ProgramKerja.objects.filter(pk__in=[self.prog_a.pk, self.prog_b.pk]).update(induk=induk)
        a = self.masalah('Dari A')
        b = self.masalah('Dari B', program=self.prog_b, u=5)
        ind = self.ind(self.unit_b, 'T34-B')
        self.usulan(self.prog_b, ind, masalah=b)
        tabel = layanan_prioritas.tabel_masalah_indikator(induk)
        self.assertEqual([(t['masalah'], t['indikator']) for t in tabel], [(b, [ind]), (a, [])])
        self.client.force_login(self.kepala_irin)
        isi = self.bagian(self.layar(induk, 5).content.decode(), 'data-tabel-masalah-indikator')
        self.assertIn('Program asal', isi)
        self.assertIn(f'{self.prog_b.nomor} - Bangsal B', isi)

    def test_risk_register_memuat_masalah_ke_11(self):
        for i in range(10):
            self.masalah(f'M{i}', u=5)
        ke_11 = self.masalah('Kesebelas')
        self.client.force_login(self.kepala_a)
        html = self.layar(self.prog_a, 5).content.decode()
        self.assertNotIn(f'data-prioritas="{ke_11.pk}"', html)
        self.assertEqual(html.count('data-prioritas="'), 10)
        self.assertEqual(html.count('data-risk-row="'), 11)
        baris = self.bagian(html, f'data-risk-row="{ke_11.pk}">', '</tr>')
        self.assertEqual(baris.split('</td>')[0].strip(), '<td>11')


class Tahap6Tests(TabelDasar):
    def test_kolom_no_dan_jenis_tahap_6(self):
        harapan = {
            'INM': 'INM', 'NASIONAL': 'INM', 'IMRS': 'IMP-RS', 'IMP_RS': 'IMP-RS',
            'IMU': 'IMP-Unit', 'IMP_UNIT': 'IMP-Unit', 'SNI': 'Standar Nasional Indonesia',
        }
        baris = [(self.usulan(self.prog_a, self.ind(self.unit_a, f'T34-{j}', jenis=j)), label)
                 for j, label in harapan.items()]
        self.client.force_login(self.kepala_a)
        isi = self.bagian(self.layar(self.prog_a).content.decode(), 'data-tabel-indikator')
        kepala = isi.split('</thead>')[0]
        self.assertLess(kepala.index('<th>No</th>'), kepala.index('<th>Jenis</th>'))
        self.assertLess(kepala.index('<th>Jenis</th>'), kepala.index('<th>Indikator</th>'))
        for nomor, (pi, label) in enumerate(baris, 1):
            tr = isi.split(f'data-indikator="{pi.pk}">')[1]
            sel = [s.strip() for s in tr.split('</td>')[:2]]
            self.assertEqual(sel, [f'<td>{nomor}', f'<td data-jenis class="text-nowrap">{label}'])

    def test_hitungan_lima_hanya_imp_unit(self):
        self.client.force_login(self.kepala_a)
        self.assertIn('0 dari 5 indikator mutu unit dipilih',
                      self.layar(self.prog_a).content.decode())
        for i, (jenis, status) in enumerate([
                ('IMU', 'USULAN'), ('IMP_UNIT', 'DISETUJUI'), ('IMU', 'DITOLAK'),
                ('INM', 'USULAN'), ('IMRS', 'USULAN')]):
            self.usulan(self.prog_a, self.ind(self.unit_a, f'T34-{i}', jenis=jenis),
                        status_penetapan=status)
        self.usulan(self.prog_b, self.ind(self.unit_b, 'T34-B'))  # program lain
        self.assertIn('2 dari 5 indikator mutu unit dipilih',
                      self.layar(self.prog_a).content.decode())
        # Informasi saja: lebih dari lima tetap boleh.
        for i in range(4):
            lagi = self.ind(self.unit_a, f'T34-L{i}')
            self.client.post(self.url('proker_indikator_usul', self.prog_a), {'indikator': lagi.pk})
        self.assertIn('6 dari 5 indikator mutu unit dipilih',
                      self.layar(self.prog_a).content.decode())


class CapaianManualTests(TabelDasar):
    def setUp(self):
        self.indikator = self.ind(self.unit_a, 'T34-C1')
        self.pi = self.usulan(self.prog_a, self.indikator, status_penetapan='DISETUJUI')
        self.lalu = self.prog_a.tahun - 1
        self.alamat = self.url('proker_indikator_capaian', self.prog_a, self.indikator.pk)
        self.client.force_login(self.kepala_a)

    def bulanan(self, tahun=None, denominator='50'):
        return CatatanIndikator.objects.create(
            indikator=self.indikator, bulan=1, tahun=tahun or self.lalu,
            nilai_numerator=Decimal('0'), nilai_denominator=Decimal(denominator))

    def audit(self):
        return AuditLog.objects.filter(model_name='IndikatorMutu', detail__startswith='Capaian')

    def test_capaian_manual_tersimpan(self):
        self.assertEqual(self.alamat,
                         f'/proker/program/{self.prog_a.pk}/indikator/{self.indikator.pk}/capaian/')
        resp = self.client.post(self.alamat, {
            'nilai': '78.5', 'sumber': '  Laporan mutu 2025  ', 'tahun': '1999'})
        self.assertRedirects(resp, self.url('proker_program_layar', self.prog_a) + '?tahap=6')
        self.assertIn('berhasil', ' '.join(self.pesan(resp)))
        c = CapaianTahunanManual.objects.get()
        self.assertEqual((c.tahun, c.nilai, c.sumber, c.dicatat_oleh),
                         (self.lalu, Decimal('78.50'), 'Laporan mutu 2025', self.kepala_a))
        self.assertEqual([a.aksi for a in self.audit()], ['CREATE'])
        self.pi.refresh_from_db()
        self.assertEqual(self.pi.status_penetapan, 'DISETUJUI')  # bukan bagian definisi
        # Kiriman sama persis: tidak ada perubahan, tidak ada jejak baru.
        self.client.post(self.alamat, {'nilai': '78.50', 'sumber': 'Laporan mutu 2025'})
        self.assertEqual(self.audit().count(), 1)
        pengganti = make_user('t34_pengganti', 'KEPALA_UNIT', unit=self.unit_a)
        self.client.force_login(pengganti)
        self.client.post(self.alamat, {'nilai': '80', 'sumber': 'Koreksi'})
        c = CapaianTahunanManual.objects.get()
        self.assertEqual((c.nilai, c.sumber, c.dicatat_oleh),
                         (Decimal('80'), 'Koreksi', pengganti))
        self.assertEqual(self.audit().count(), 2)
        self.assertEqual(self.audit().filter(aksi='UPDATE').count(), 1)

    def test_kiriman_serentak_memakai_baris_yang_sama(self):
        CapaianTahunanManual.objects.create(
            indikator=self.indikator, tahun=self.lalu, nilai=Decimal('1'), sumber='Lawan')
        asli, lewat = QuerySet.get, []

        def belum_terlihat(qs, *args, **kwargs):
            # Pembacaan pertama mendahului commit kiriman lawan.
            if qs.model is CapaianTahunanManual and not lewat:
                lewat.append(1)
                raise CapaianTahunanManual.DoesNotExist
            return asli(qs, *args, **kwargs)

        with mock.patch.object(QuerySet, 'get', belum_terlihat):
            resp = self.client.post(self.alamat, {'nilai': '2', 'sumber': 'Kedua'})
        self.assertEqual((resp.status_code, lewat), (302, [1]))
        self.assertEqual(CapaianTahunanManual.objects.get().sumber, 'Kedua')

    def test_capaian_manual_ditolak_bila_ada_data_bulanan(self):
        self.bulanan(denominator='0')
        with self.assertRaisesMessage(ValidationError, 'data bulanan'):
            layanan_indikator.simpan_capaian_manual(self.indikator, self.lalu, Decimal('70'), 'X', self.kepala_a)
        resp = self.client.post(self.alamat, {'nilai': '70', 'sumber': 'X'})
        self.assertEqual(resp.status_code, 302)
        self.assertIn('data bulanan', ' '.join(self.pesan(resp)))
        self.assertFalse(CapaianTahunanManual.objects.exists())
        self.assertFalse(self.audit().exists())

    def test_nilai_dan_sumber_tidak_sah_ditolak(self):
        for nilai, sumber, kata in [
                ('-1', 'X', 'negatif'), ('100.01', 'X', '100'), ('NaN', 'X', 'angka'),
                ('Infinity', 'X', 'angka'), ('-Infinity', 'X', 'angka'), ('abc', 'X', 'angka'),
                ('1.005', 'X', 'desimal'), ('50', '   ', 'Sumber'), ('50', 'x' * 201, '200')]:
            with self.subTest(nilai=nilai, sumber=sumber[:5]):
                with self.assertRaisesMessage(ValidationError, kata):
                    layanan_indikator.simpan_capaian_manual(self.indikator, self.lalu, nilai, sumber, self.kepala_a)
                resp = self.client.post(self.alamat, {'nilai': nilai, 'sumber': sumber})
                self.assertEqual(resp.status_code, 302)
        self.assertFalse(CapaianTahunanManual.objects.exists())
        self.assertFalse(self.audit().exists())

    def test_rate_boleh_di_atas_100_tetapi_harus_muat_di_kolom(self):
        self.indikator.tipe_pengukuran = 'rate_absolut'
        self.indikator.save()
        with self.assertRaisesMessage(ValidationError, 'terlalu besar'):
            layanan_indikator.simpan_capaian_manual(self.indikator, self.lalu, Decimal('10000'), 'X', self.kepala_a)
        c = layanan_indikator.simpan_capaian_manual(self.indikator, self.lalu, Decimal('9999.99'), 'x' * 200,
                                  self.kepala_a)
        self.assertEqual(c.nilai, Decimal('9999.99'))

    def test_capaian_unit_lain_403(self):  # RF-1
        isian = {'nilai': '70', 'sumber': 'X'}
        ind_b = self.ind(self.unit_b, 'T34-B')
        self.usulan(self.prog_b, ind_b)
        for program, ind in ((self.prog_b, ind_b), (self.prog_a, ind_b),
                             (self.prog_b, self.indikator)):
            self.assertEqual(self.client.post(
                self.url('proker_indikator_capaian', program, ind.pk), isian).status_code, 403)
        # indikator dalam lingkup tetapi tidak ada pada program ini
        lain = self.ind(self.unit_a, 'T34-L')
        self.assertEqual(self.client.post(
            self.url('proker_indikator_capaian', self.prog_a, lain.pk), isian).status_code, 404)
        self.assertEqual(self.client.get(self.alamat).status_code, 405)
        ProgramKerja.objects.filter(pk=self.prog_a.pk).update(status='DITETAPKAN')
        self.assertEqual(self.client.post(self.alamat, isian).status_code, 403)
        self.assertFalse(CapaianTahunanManual.objects.exists())

    def test_form_hanya_tanpa_data_bulanan_dan_hanya_penulis(self):
        form = f'data-form-capaian="{self.indikator.pk}"'
        self.bulanan(tahun=self.prog_a.tahun)  # tahun program tidak memengaruhi
        html = self.layar(self.prog_a).content.decode()
        self.assertIn(form, html)
        self.assertIn(f'Isi capaian {self.lalu}', html)
        self.client.force_login(self.make_staf())
        self.assertNotIn(form, self.layar(self.prog_a).content.decode())
        self.client.force_login(self.kepala_a)
        self.bulanan()
        self.assertNotIn(form, self.layar(self.prog_a).content.decode())

    def make_staf(self):
        return make_user('t34_staf', 'STAF_NAKES', unit=self.unit_a)

    def test_nilai_manual_berlabel_dan_bersumber(self):
        CapaianTahunanManual.objects.create(
            indikator=self.indikator, tahun=self.lalu, nilai=Decimal('70'), sumber='<b>Arsip</b>')
        html = self.layar(self.prog_a).content.decode()
        sel = self.bagian(html, 'data-capaian="MANUAL">', '</td>')
        self.assertIn('(manual)', sel)
        self.assertIn('Sumber: &lt;b&gt;Arsip&lt;/b&gt;', sel)
        self.assertIn('value="70.00"', sel)
