"""Tes unggah banyak berkas, unggah dokumen oleh unit, dan panel dokumen Program Kerja Unit."""
from unittest import mock

from django.contrib.messages import get_messages
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db.models import QuerySet
from django.urls import reverse

from akreditasi import pusat_berkas, unggah_langsung as ul
from akreditasi.models import (
    AuditLog, Category, EvidenceFile, EvidenceReq, Framework, StandardItem,
)
from akreditasi.proker_models import BuktiProker, DataUnitTahunan, ProgramKerja
from akreditasi.tests_unggah_langsung import PDF, Balasan, Dasar, objek
from akreditasi.tests_utils import make_user

GUDANG = 'https://berkas.example/'


def simpan_palsu(file_obj, filename, folder='bukti'):
    return {'success': True, 'url': f'{GUDANG}{folder}/{filename}', 'is_cloud': True,
            'path': f'{folder}/{filename}'}


def berkas(nama, isi=PDF):
    return SimpleUploadedFile(nama, isi)


class MultiDasar(Dasar):
    def setUp(self):
        super().setUp()
        self.simpan = {}
        for modul in ('akreditasi.proker_services.bukti', 'akreditasi.pusat_berkas'):
            tiruan = mock.patch(f'{modul}.upload_to_supabase_storage', side_effect=simpan_palsu)
            self.simpan[modul.rsplit('.', 1)[1]] = tiruan.start()
            self.addCleanup(tiruan.stop)
        self.client.force_login(self.kepala_a)

    def url(self, nama, program=None):
        return reverse(f'akreditasi:{nama}', args=[(program or self.program).pk])

    def kirim_bukti(self, daftar, program=None, header=None, **isian):
        data = {'pemilik': 'program', 'jenis': 'NOTULEN', 'berkas': daftar}
        data.update(isian)
        return self.client.post(self.url('proker_bukti_unggah', program), data, headers=header)

    def kirim_dokumen(self, daftar, kelompok='SOP', program=None, header=None):
        return self.client.post(self.url('proker_dokumen_unggah', program),
                                {'kelompok': kelompok, 'berkas': daftar}, headers=header)

    def layar(self, **params):
        return self.client.get(self.url('proker_program_layar'), params)

    def pesan(self, resp):
        return [str(m) for m in get_messages(resp.wsgi_request)]


class BanyakBuktiTests(MultiDasar):
    def test_tiga_berkas_tiga_bukti(self):
        resp = self.kirim_bukti([berkas('a.pdf'), berkas('b.pdf'), berkas('c.pdf')])
        self.assertEqual(resp.status_code, 302)
        self.assertEqual(sorted(BuktiProker.objects.values_list('nama', flat=True)),
                         ['a.pdf', 'b.pdf', 'c.pdf'])
        self.assertEqual(self.pesan(resp), ['3 bukti berhasil diunggah: a.pdf, b.pdf, c.pdf.'])

    def test_satu_gagal_dua_tersimpan_dan_nama_gagal_disebut(self):  # RL-2
        resp = self.kirim_bukti([berkas('a.pdf'), berkas('virus.exe'), berkas('c.pdf')])
        self.assertEqual(sorted(BuktiProker.objects.values_list('nama', flat=True)),
                         ['a.pdf', 'c.pdf'])
        pesan = self.pesan(resp)
        self.assertEqual(len(pesan), 2)
        self.assertEqual(pesan[0], '2 bukti berhasil diunggah: a.pdf, c.pdf.')
        self.assertIn('virus.exe', pesan[1])
        self.assertIn("dilarang", pesan[1])
        self.assertNotIn('a.pdf', pesan[1])

    def test_gagal_simpan_satu_tidak_membatalkan_lain(self):
        def sebagian(file_obj, filename, folder='bukti'):
            if filename.endswith('b.pdf'):
                return {'success': False, 'error': 'Disk penuh.'}
            return simpan_palsu(file_obj, filename, folder)

        self.simpan['bukti'].side_effect = sebagian
        resp = self.kirim_bukti([berkas('a.pdf'), berkas('b.pdf'), berkas('c.pdf')])
        self.assertEqual(BuktiProker.objects.count(), 2)
        self.assertIn(f'b.pdf: {ul.PESAN_COBA_LAGI}', self.pesan(resp)[1])

    def test_semua_gagal_hanya_penolakan(self):
        resp = self.kirim_bukti([berkas('x.exe'), berkas('video.mp4')])
        self.assertFalse(BuktiProker.objects.exists())
        pesan = self.pesan(resp)
        self.assertEqual(len(pesan), 1)
        self.assertIn('x.exe', pesan[0])
        self.assertIn('video.mp4', pesan[0])
        self.assertNotIn('berhasil', pesan[0])

    def test_tanpa_berkas_pesan_lama(self):
        resp = self.kirim_bukti([])
        self.assertEqual(self.pesan(resp), ['Pilih berkas yang akan diunggah.'])

    def test_lebih_dari_10_tidak_ada_yang_disimpan(self):
        banyak = [berkas(f'{i}.pdf') for i in range(11)]
        resp = self.kirim_bukti(banyak, pemilik='data_unit', jenis='DATA_SUMBER', sumber_data='4')
        self.assertEqual(self.pesan(resp), [
            'Paling banyak 10 berkas sekali unggah. Tidak ada berkas yang disimpan.'])
        self.assertFalse(BuktiProker.objects.exists())
        self.assertFalse(DataUnitTahunan.objects.exists())
        self.simpan['bukti'].assert_not_called()
        self.kirim_bukti([berkas(f'{i}.pdf') for i in range(10)])
        self.assertEqual(BuktiProker.objects.count(), 10)

    def test_permintaan_skrip_dijawab_json(self):
        kepala = {'X-Requested-With': 'XMLHttpRequest'}
        resp = self.kirim_bukti([berkas('a.pdf')], header=kepala)
        self.assertEqual((resp.status_code, resp.json()),
                         (200, {'berhasil': ['a.pdf'], 'gagal': []}))
        resp = self.kirim_bukti([berkas('v.mp4')], header=kepala)
        self.assertEqual(resp.status_code, 400)
        self.assertIn("'.mp4' tidak diizinkan", resp.json()['error'])
        resp = self.kirim_bukti([berkas('b.pdf')], header=kepala, jenis='X')
        self.assertEqual((resp.status_code, resp.json()),
                         (400, {'error': 'Jenis bukti tidak dikenal.'}))
        self.assertEqual(self.pesan(resp), [])

    def test_formulir_bukti_menerima_banyak_berkas(self):
        html = self.layar(tahap=5).content.decode()
        self.assertRegex(html, r'<input[^>]*name="berkas"[^>]*multiple')
        self.assertIn(f'data-url-tiket="{self.url("proker_unggah_tiket")}"', html)
        self.assertIn(f'data-url-selesai="{self.url("proker_unggah_selesai")}"', html)
        self.assertIn(f'data-batas-dokumen="{ul.BATAS_DOKUMEN}"', html)
        self.assertIn(f'data-batas-video="{ul.BATAS_VIDEO}"', html)
        self.assertIn('data-maks-berkas="10"', html)
        self.assertIn('aria-live="polite" data-status-unggah', html)
        self.assertEqual(html.count('js/proker_unggah'), 1)

    def test_daftar_bukti_memuat_ukuran_dan_lihat_pdf(self):
        pdf = BuktiProker.objects.create(
            jenis='NOTULEN', nama='a.pdf', file_url=GUDANG + 'a', ukuran=2048, program=self.program)
        docx = BuktiProker.objects.create(
            jenis='NOTULEN', nama='b.docx', file_url=GUDANG + 'b', ukuran=10, program=self.program)
        BuktiProker.objects.filter(pk__in=[pdf.pk, docx.pk]).update(
            program=None, masalah=self.masalah)
        html = self.layar(tahap=5).content.decode()
        self.assertIn('2,0\xa0KB', html)
        for obj, ada in ((pdf, True), (docx, False)):
            tautan = reverse('akreditasi:proker_bukti_unduh', args=[obj.pk])
            self.assertIn(f'data-bukti-unduh="{obj.pk}"', html)
            self.assertEqual(f'data-bukti-lihat="{obj.pk}" href="{tautan}"' in html, ada)
        self.assertNotIn('berkas.example', html)


class UnggahDokumenTests(MultiDasar):
    def test_kepala_unit_unggah_dokumen_masuk_draf_dan_acuan(self):
        resp = self.kirim_dokumen([berkas('SK Tim.pdf'), berkas('SK Jaga.pdf')], 'REGULASI')
        self.assertEqual(resp.status_code, 302)
        self.assertIn('?tahap=1', resp.url)
        dokumen = list(self.program.regulasi_acuan.order_by('file_name'))
        self.assertEqual([d.file_name for d in dokumen], ['SK Jaga.pdf', 'SK Tim.pdf'])
        for d in dokumen:
            self.assertEqual(
                (d.kelompok, d.sumber_regulasi, d.status, d.status_metadata, d.requirement_id),
                ('REGULASI', 'INTERNAL', 'DRAFT', 'PERLU_KONFIRMASI', None))
        self.assertEqual(AuditLog.objects.filter(
            model_name='EvidenceFile', user=self.kepala_a, aksi='UPLOAD').count(), 2)

    def test_panduan_dan_spo_tanpa_sumber_regulasi(self):
        self.kirim_dokumen([berkas('p.pdf')], 'PEDOMAN')
        self.kirim_dokumen([berkas('s.pdf')], 'SOP')
        self.assertEqual(
            sorted(self.program.regulasi_acuan.values_list('kelompok', 'sumber_regulasi')),
            [('PEDOMAN', ''), ('SOP', '')])

    def test_sebagian_gagal(self):  # RL-2
        resp = self.kirim_dokumen([berkas('a.pdf'), berkas('v.mp4')])
        self.assertEqual([d.file_name for d in self.program.regulasi_acuan.all()], ['a.pdf'])
        self.assertEqual(self.pesan(resp)[0], 'Dokumen berhasil diunggah.')
        self.assertIn('v.mp4', self.pesan(resp)[1])

    def test_kelompok_lain_400(self):
        for kelompok in ('', 'X', 'regulasi'):
            with self.subTest(kelompok=kelompok):
                self.assertEqual(
                    self.kirim_dokumen([berkas('a.pdf')], kelompok).status_code, 400)
        self.assertFalse(EvidenceFile.objects.filter(file_name='a.pdf').exists())

    def test_kepala_unit_tetap_tidak_bisa_kelola_pusat_berkas(self):
        self.kirim_dokumen([berkas('a.pdf')])
        self.assertFalse(pusat_berkas.bisa_kelola(self.kepala_a))
        dokumen = self.program.regulasi_acuan.get()
        self.assertEqual(self.client.get(
            reverse('akreditasi:pusat_berkas_tautan', args=[dokumen.pk])).status_code, 403)

    def test_unggah_dokumen_unit_lain_403(self):  # RF-1
        sebelum = EvidenceFile.objects.count()
        resp = self.kirim_dokumen([berkas('a.pdf')], program=self.program_lain)
        self.assertEqual(resp.status_code, 403)
        isian = {'pemilik': 'dokumen', 'kelompok': 'SOP', 'nama': 'a.pdf', 'ukuran': '10'}
        for nama in ('proker_unggah_tiket', 'proker_unggah_selesai'):
            self.assertEqual(self.client.post(
                self.url(nama, self.program_lain), isian).status_code, 403, nama)
        self.assertEqual(EvidenceFile.objects.count(), sebelum)
        self.post.assert_not_called()

    def test_status_diajukan_403(self):
        ProgramKerja.objects.filter(pk=self.program.pk).update(status='DIAJUKAN')
        self.assertEqual(self.kirim_dokumen([berkas('a.pdf')]).status_code, 403)
        isian = {'pemilik': 'dokumen', 'kelompok': 'SOP', 'nama': 'a.pdf', 'ukuran': '10'}
        for nama in ('proker_unggah_tiket', 'proker_unggah_selesai'):
            self.assertEqual(self.client.post(self.url(nama), isian).status_code, 403, nama)
        self.assertFalse(self.program.regulasi_acuan.exists())

    def test_get_ditolak_405(self):
        self.assertEqual(self.client.get(self.url('proker_dokumen_unggah')).status_code, 405)

    def test_rute_bukti_tidak_menerima_pemilik_dokumen(self):
        resp = self.kirim_bukti([berkas('a.pdf')], pemilik='dokumen', kelompok='SOP')
        self.assertEqual(resp.status_code, 400)
        self.assertFalse(BuktiProker.objects.exists())


class UnggahLangsungDokumenTests(MultiDasar):
    def isian(self, **kw):
        data = {'pemilik': 'dokumen', 'kelompok': 'REGULASI'}
        data.update(kw)
        return data

    def minta(self, nama='SK Tim.pdf', **kw):
        return self.client.post(self.url('proker_unggah_tiket'),
                                self.isian(nama=nama, ukuran=str(len(PDF)), **kw))

    def selesai(self, tiket, **kw):
        return self.client.post(self.url('proker_unggah_selesai'), self.isian(tiket=tiket, **kw))

    def test_tiket_lalu_selesai_dua_kali_satu_baris(self):
        hasil = self.minta().json()
        self.assertTrue(hasil['langsung'])
        self.assertIn('/pusat-berkas/', hasil['url_unggah'])
        pertama = self.selesai(hasil['tiket'])
        kedua = self.selesai(hasil['tiket'])
        self.assertEqual((pertama.status_code, kedua.status_code), (200, 200))
        self.assertEqual(pertama.json(), kedua.json())
        dokumen = self.program.regulasi_acuan.get()
        self.assertEqual(pertama.json(),
                         {'id': dokumen.pk, 'nama': 'SK Tim.pdf', 'ukuran': len(PDF)})
        self.assertEqual(
            (dokumen.kelompok, dokumen.sumber_regulasi, dokumen.status, dokumen.status_metadata),
            ('REGULASI', 'INTERNAL', 'DRAFT', 'PERLU_KONFIRMASI'))
        self.assertIn('/object/public/bukti-uji/pusat-berkas/', dokumen.file_url)
        self.assertFalse(dokumen.file)
        self.assertEqual(EvidenceFile.objects.filter(file_url=dokumen.file_url).count(), 1)
        self.assertEqual(AuditLog.objects.filter(model_name='EvidenceFile').count(), 1)

    def test_selesai_mengunci_baris_program(self):
        tiket = self.minta().json()['tiket']
        asli = QuerySet.select_for_update
        terkunci = []

        def catat(qs, *args, **kwargs):
            terkunci.append(qs.model)
            return asli(qs, *args, **kwargs)

        with mock.patch.object(QuerySet, 'select_for_update', catat):
            self.assertEqual(self.selesai(tiket).status_code, 200)
        self.assertEqual(terkunci, [ProgramKerja])

    def test_tiket_tidak_bisa_dialihkan_ke_kelompok_lain(self):
        tiket = self.minta().json()['tiket']
        self.assertEqual(self.selesai(tiket, kelompok='SOP').status_code, 400)
        self.assertEqual(self.selesai(tiket, pemilik='program', jenis='NOTULEN').status_code, 400)
        self.assertFalse(self.program.regulasi_acuan.exists())
        self.assertFalse(BuktiProker.objects.exists())

    def test_mp4_dan_kelompok_salah_ditolak_saat_tiket(self):
        for kw in ({'nama': 'a.mp4'}, {'nama': 'a.MP4‮'}, {'kelompok': 'X'}):
            with self.subTest(kw=kw):
                resp = self.minta(**kw)
                self.assertEqual(resp.status_code, 400)
                self.assertIn('error', resp.json())
        self.post.assert_not_called()

    def test_berkas_dokumen_tercatat_tidak_diganti(self):
        tiket = self.minta().json()['tiket']
        self.assertEqual(self.selesai(tiket).status_code, 200)
        self.get.return_value = objek(b'MZ' + PDF[2:])
        self.assertEqual(self.selesai(tiket).status_code, 400)
        self.assertEqual(self.pengganti(), [])


class PanelDokumenTests(MultiDasar):
    def setUp(self):
        super().setUp()
        EvidenceFile.objects.filter(kelompok__in=pusat_berkas.KELOMPOK).delete()

    def dokumen(self, nama, kelompok='SOP', status='VALID'):
        return EvidenceFile.objects.create(
            file_name=nama, kelompok=kelompok, status=status, file_url=GUDANG + nama)

    def aside(self, **params):
        html = self.layar(**params).content.decode()
        return html.split('data-zona="2a"')[1].split('</aside>')[0]

    def test_filter_panduan_hanya_pedoman(self):
        self.dokumen('p.pdf', 'PEDOMAN')
        self.dokumen('s.pdf', 'SOP')
        self.dokumen('r.pdf', 'REGULASI')
        nama = [f.file_name for f in self.layar(berkas='panduan').context['berkas_lain']]
        self.assertEqual(nama, ['p.pdf'])
        aside = self.aside()
        for label in ('Semua', 'Regulasi (SK)', 'Panduan', 'SPO'):
            self.assertIn(f'>{label}</a>', aside)

    def test_panel_memuat_tautan_lihat_dan_unduh(self):
        lain = self.dokumen('lain.pdf')
        pilih = self.dokumen('pilih.PDF', status='DRAFT')
        warisan = self.dokumen('warisan.pdf', 'REGULASI')
        induk = ProgramKerja.objects.create(
            jenis='PRG_INST', unit=self.lain, tahun=2027, nomor='UL/INDUK')
        induk.regulasi_acuan.add(warisan)
        ProgramKerja.objects.filter(pk=self.program.pk).update(induk=induk)
        self.program.regulasi_acuan.add(pilih)
        aside = self.aside()
        for f in (lain, pilih, warisan):
            url = reverse('akreditasi:pusat_berkas_unduh', args=[f.pk])
            self.assertIn(f'href="{url}"', aside)
            self.assertIn(f'href="{url}?inline=1" target="_blank" rel="noopener"', aside)
        self.assertEqual(aside.count('>Draf</span>'), 1)
        self.assertNotIn('berkas.example', aside)

    def test_docx_tanpa_tombol_lihat(self):
        dok = self.dokumen('a.docx')
        aside = self.aside()
        self.assertIn(f'href="{reverse("akreditasi:pusat_berkas_unduh", args=[dok.pk])}"', aside)
        self.assertNotIn('inline=1', aside)

    def test_formulir_unggah_hanya_saat_bisa_tulis(self):
        aside = self.aside()
        self.assertIn(f'action="{self.url("proker_dokumen_unggah")}"', aside)
        self.assertRegex(aside, r'<input[^>]*name="berkas"[^>]*multiple')
        self.assertNotIn('data-batas-video', aside)
        ProgramKerja.objects.filter(pk=self.program.pk).update(status='DIAJUKAN')
        self.assertNotIn(self.url('proker_dokumen_unggah'), self.aside())


class SimpanRegulasiTests(MultiDasar):
    def dokumen(self, nama):
        return EvidenceFile.objects.create(file_name=nama, kelompok='SOP')

    def kirim_regulasi(self, **isian):
        resp = self.client.post(self.url('proker_program_regulasi'), isian)
        self.assertEqual(resp.status_code, 302)
        return set(self.program.regulasi_acuan.values_list('file_name', flat=True))

    def test_halaman_lama_tidak_melepas_dokumen_yang_lebih_baru(self):
        lama, baru = self.dokumen('lama.pdf'), self.dokumen('baru.pdf')
        self.program.regulasi_acuan.add(lama, baru)  # "baru" diunggah sesudah halaman dibuka
        self.assertEqual(self.kirim_regulasi(dokumen=[lama.pk], terpilih_awal=[lama.pk]),
                         {'lama.pdf', 'baru.pdf'})

    def test_centang_dilepas_dan_ditambah(self):
        a, b, c = self.dokumen('a.pdf'), self.dokumen('b.pdf'), self.dokumen('c.pdf')
        self.program.regulasi_acuan.add(a, b)
        self.assertEqual(self.kirim_regulasi(dokumen=[b.pk, c.pk], terpilih_awal=[a.pk, b.pk]),
                         {'b.pdf', 'c.pdf'})
        self.assertEqual(self.kirim_regulasi(terpilih_awal=[b.pk, c.pk]), set())

    def test_halaman_lama_tidak_menghidupkan_yang_sudah_dilepas(self):
        a = self.dokumen('a.pdf')
        self.assertEqual(self.kirim_regulasi(dokumen=[a.pk], terpilih_awal=[a.pk]), set())

    def test_tanpa_isian_tersembunyi_tidak_ada_yang_dilepas(self):
        a, b = self.dokumen('a.pdf'), self.dokumen('b.pdf')
        self.program.regulasi_acuan.add(a)
        self.assertEqual(self.kirim_regulasi(dokumen=[b.pk]), {'a.pdf', 'b.pdf'})
        self.assertEqual(self.kirim_regulasi(), {'a.pdf', 'b.pdf'})

    def test_id_awal_tidak_valid_400(self):
        resp = self.client.post(self.url('proker_program_regulasi'), {'terpilih_awal': ['x']})
        self.assertEqual(resp.status_code, 400)

    def test_formulir_mengirim_yang_tercentang_saat_dibuka(self):
        a, b = self.dokumen('a.pdf'), self.dokumen('b.pdf')
        self.program.regulasi_acuan.add(a)
        aside = self.layar().content.decode().split('data-zona="2a"')[1].split('</aside>')[0]
        self.assertIn(f'<input type="hidden" name="terpilih_awal" value="{a.pk}">', aside)
        self.assertNotIn(f'name="terpilih_awal" value="{b.pk}"', aside)
        self.assertNotIn('data-tombol-regulasi', aside)


class NamaPanjangTests(MultiDasar):
    """``AuditLog.object_repr`` 250 karakter; SQLite tidak menegakkannya, jadi panjang diperiksa."""

    nama = 'a' * 246 + '.pdf'

    def periksa_catatan(self, jumlah):
        catatan = list(AuditLog.objects.filter(model_name='EvidenceFile')
                       .values_list('object_repr', flat=True))
        self.assertEqual(len(catatan), jumlah)
        self.assertLessEqual(max(map(len, catatan)), 250)

    def test_rute_langsung(self):
        isian = {'pemilik': 'dokumen', 'kelompok': 'SOP'}
        tiket = self.client.post(self.url('proker_unggah_tiket'), dict(
            isian, nama=self.nama, ukuran=str(len(PDF)))).json()['tiket']
        resp = self.client.post(self.url('proker_unggah_selesai'), dict(isian, tiket=tiket))
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(EvidenceFile.objects.get(pk=resp.json()['id']).file_name, self.nama)
        self.periksa_catatan(1)

    def test_rute_formulir(self):
        self.assertEqual(self.kirim_dokumen([berkas(self.nama)]).status_code, 302)
        self.assertEqual(self.program.regulasi_acuan.get().file_name, self.nama)
        self.periksa_catatan(1)

    def test_sunting_usul_dan_tautkan_di_pusat_berkas(self):
        self.kirim_dokumen([berkas(self.nama)])
        dokumen = self.program.regulasi_acuan.get()
        self.client.force_login(make_user('ul_admin_panjang', 'SUPER_ADMIN'))
        url = reverse('akreditasi:pusat_berkas_sunting', args=[dokumen.pk])
        self.assertEqual(self.client.post(url, {'file_name': self.nama}).status_code, 302)
        with mock.patch.object(pusat_berkas, 'usulkan_ep', return_value=[]):
            url = reverse('akreditasi:pusat_berkas_tautan', args=[dokumen.pk])
            self.assertEqual(self.client.post(url, {'aksi': 'usulkan'}).status_code, 200)
        pokja = Category.objects.create(framework=Framework.active(), code='ULN', name='Uji')
        ep = StandardItem.objects.create(
            category=pokja, sub_standard='S', sub_title='T', code='ULN 1 EP a', description='d')
        req = EvidenceReq.objects.create(standard_item=ep, category_type='D', title='t')
        pusat_berkas.tautkan_ke_requirement(dokumen, req, self.kepala_a)
        self.periksa_catatan(4)


class RuteBiasaNamaDanIsiTests(MultiDasar):
    """Kedua pemanggil penyimpanan lewat rute biasa: bukti dan dokumen unit."""

    nama_asli = ('Luas m².pdf', 'Évaluasi.pdf', 'Отчёт.pdf')

    def test_nama_penyimpanan_ascii_judul_tetap(self):
        self.kirim_bukti([berkas(n) for n in self.nama_asli])
        self.kirim_dokumen([berkas(n) for n in self.nama_asli])
        for pemanggil in ('bukti', 'pusat_berkas'):
            kunci = [c.args[1] for c in self.simpan[pemanggil].call_args_list]
            self.assertEqual(len(kunci), 3)
            for k in kunci:
                self.assertRegex(k, r'^[0-9a-f]+_[A-Za-z0-9_\-]+\.pdf$')
            self.assertEqual([k.split('_', 1)[1] for k in kunci],
                             ['Luas_m.pdf', 'valuasi.pdf', 'berkas.pdf'])
        for judul in (BuktiProker.objects.values_list('nama', flat=True),
                      self.program.regulasi_acuan.values_list('file_name', flat=True)):
            self.assertEqual(sorted(judul), sorted(self.nama_asli))

    def test_gagal_simpan_pesan_biasa_teks_teknis_ke_log(self):
        teknis = "[Errno 30] Read-only file system: '/var/task/media'"
        for tiruan in self.simpan.values():
            tiruan.side_effect = lambda *a, **k: {'success': False, 'error': teknis}
        kepala = {'X-Requested-With': 'XMLHttpRequest'}
        for kirim, logger in ((self.kirim_bukti, 'akreditasi.proker_services.bukti'),
                              (self.kirim_dokumen, 'akreditasi.pusat_berkas')):
            with self.subTest(logger=logger), self.assertLogs(logger, 'ERROR') as log:
                resp = kirim([berkas('a.pdf')], header=kepala)
                self.assertEqual(resp.json(), {'error': ul.PESAN_COBA_LAGI})
            self.assertIn(teknis, log.output[0])

    def test_pdf_palsu_1_kb_ditolak_tanpa_menyimpan(self):
        palsu = b'MZ' + b'x' * 1022
        for kirim in (self.kirim_bukti, self.kirim_dokumen):
            resp = kirim([berkas('palsu.pdf', palsu)])
            self.assertEqual(self.pesan(resp)[-1], (
                "Berkas tidak diunggah. palsu.pdf: Isi berkas tidak sesuai dengan tipe '.pdf'."))
        for tiruan in self.simpan.values():
            tiruan.assert_not_called()
        self.assertFalse(BuktiProker.objects.exists())
        self.assertFalse(self.program.regulasi_acuan.exists())

    def test_berkas_asli_lolos_dan_tersimpan_utuh(self):
        diterima = []

        def baca(file_obj, filename, folder='bukti'):
            diterima.append(file_obj.tell())  # pemeriksaan isi mengembalikan posisi ke 0
            return simpan_palsu(file_obj, filename, folder)

        for tiruan in self.simpan.values():
            tiruan.side_effect = baca
        self.kirim_bukti([berkas('a.pdf'), berkas('b.docx', b'PK\x03\x04isi')])
        self.kirim_dokumen([berkas('c.pdf')])
        self.assertEqual(diterima, [0, 0, 0])
        self.assertEqual(BuktiProker.objects.count(), 2)
        self.assertEqual(self.program.regulasi_acuan.count(), 1)

    def test_layar_pusat_berkas_tetap_tanpa_pemeriksaan_isi(self):
        dokumen = pusat_berkas.unggah_berkas(
            berkas('lama.pdf', b'bukan pdf'), 'SOP', self.kepala_a)
        self.assertEqual(dokumen.file_name, 'lama.pdf')


class BacaSajaTests(MultiDasar):
    def test_pembaca_unit_yang_sama_403(self):
        pembaca = make_user('ul_pembaca', 'STAF_NAKES', unit=self.unit)
        self.client.force_login(pembaca)
        self.assertEqual(self.layar().status_code, 200)
        self.assertEqual(self.kirim_dokumen([berkas('a.pdf')]).status_code, 403)
        isian = {'pemilik': 'dokumen', 'kelompok': 'SOP', 'nama': 'a.pdf', 'ukuran': '10'}
        for nama in ('proker_unggah_tiket', 'proker_unggah_selesai'):
            self.assertEqual(self.client.post(self.url(nama), isian).status_code, 403, nama)
        self.assertFalse(self.program.regulasi_acuan.exists())
        self.post.assert_not_called()


class TiketMatiTests(MultiDasar):
    """``tiket_mati`` memberi tahu skrip bahwa tiket harus diganti, bukan dicoba lagi."""

    def setUp(self):
        super().setUp()
        self.isian = {'pemilik': 'dokumen', 'kelompok': 'SOP'}
        self.tiket = self.client.post(self.url('proker_unggah_tiket'), dict(
            self.isian, nama='a.pdf', ukuran=str(len(PDF)))).json()['tiket']

    def selesai(self, tiket):
        resp = self.client.post(self.url('proker_unggah_selesai'), dict(self.isian, tiket=tiket))
        self.assertEqual(resp.status_code, 400)
        return resp.json()

    def test_penyimpanan_tidak_terhubung_tiket_tetap_berlaku(self):
        self.get.return_value = Balasan(500)
        self.assertNotIn('tiket_mati', self.selesai(self.tiket))

    def test_tiket_rusak_objek_hilang_dan_isi_ditolak_mematikan_tiket(self):
        self.assertIs(self.selesai('palsu')['tiket_mati'], True)
        for balasan in (Balasan(404), objek(b'MZ' + PDF[2:])):
            self.get.return_value = balasan
            self.assertIs(self.selesai(self.tiket)['tiket_mati'], True)
