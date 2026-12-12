"""Task 5.6: pratinjau berkas Regulasi & SOP di panel kanan Langkah 9 dan brosur AI Poli Bedah."""
import io
import json
import shutil
import tempfile
from datetime import date
from unittest import mock

from django.contrib.auth import get_user_model
from django.core.files.base import ContentFile
from django.core.files.storage import FileSystemStorage
from django.test import override_settings
from django.urls import reverse

from akreditasi import pusat_berkas as pb
from akreditasi.models import Category, EvidenceFile, EvidenceReq, Framework, StandardItem
from akreditasi.system_models import SystemConfig
from klinis.services import ai_poli
from pasien import schemas_bedah as sb
from pasien.models import IgdAssessmentWorkflow
from pasien.services.professional_presentation import right_panel_context
from pasien.tests_bedah_step12 import BedahFixture
from pasien.tests_poli_workflow import TEST_STORAGES
from pasien.workflow_schemas import EDUKASI_KARDIO_CHOICES

PATH_AI = 'klinis.services.ai_poli._call_deepseek'
KALIMAT = 'Prosedur cuci tangan bedah sesuai pedoman. '


def buat_pdf(teks):
    from reportlab.pdfgen import canvas
    buf = io.BytesIO()
    c = canvas.Canvas(buf)
    if teks:
        c.drawString(40, 800, teks[:100])
        c.drawString(40, 780, teks[100:200])
        c.drawString(40, 760, teks[200:300])
        c.drawString(40, 740, teks[300:400])
    c.showPage()
    c.save()
    return buf.getvalue()


def aktifkan_ai(nilai=True):
    cfg = SystemConfig.get_solo()
    cfg.ai_enabled = nilai
    cfg.ai_enable_poli = nilai
    cfg.save()


@override_settings(STORAGES=TEST_STORAGES)
class PratinjauBase(BedahFixture):
    def setUp(self):
        super().setUp()
        self.media = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, self.media, True)
        ov = override_settings(MEDIA_ROOT=self.media)
        ov.enable()
        self.addCleanup(ov.disable)
        fw = Framework.objects.create(name='QA 5.6', version='QA')
        cat = Category.objects.create(framework=fw, code='Q56', name='Pokja QA')
        self.item = StandardItem.objects.create(
            category=cat, code='QA.56', sub_standard='QA.56.1', sub_title='x', description='y')

    def req(self, judul, tipe='R'):
        return EvidenceReq.objects.create(standard_item=self.item, category_type=tipe, title=judul)

    def berkas(self, judul='SPO Cuci Tangan Bedah', *, nama='spo-cuci.pdf', isi=None, status='VALID',
               tipe='R', nomor='SPO/001/2026', sampai=date(2027, 1, 31)):
        f = EvidenceFile.objects.create(
            requirement=self.req(judul, tipe), file_name=nama, status=status,
            nomor_dokumen=nomor, berlaku_sampai=sampai)
        if isi is not None:
            f.file.save(nama, ContentFile(isi), save=True)
        return f

    def url(self, visit=None):
        return reverse('pasien:poli_pratinjau_berkas', args=[(visit or self.visit_b).pk])

    def cari(self, q='', user=None, visit=None):
        self.client.force_login(user or self.dpjp_b)
        return self.client.get(self.url(visit), {'q': q})


class PratinjauBerkasTest(PratinjauBase):
    def test_pratinjau_memuat_nama_nomor_masa_berlaku_dan_300_karakter(self):
        panjang = (KALIMAT * 20)
        f = self.berkas(isi=buat_pdf(panjang))
        res = self.cari('cuci')
        self.assertEqual(res.status_code, 200)
        baris = res.json()['hasil']
        self.assertEqual(len(baris), 1)
        b = baris[0]
        self.assertEqual(b['nama'], 'SPO Cuci Tangan Bedah')
        self.assertEqual(b['nomor'], 'SPO/001/2026')
        self.assertEqual(b['berlaku_sampai'], '2027-01-31')
        self.assertEqual(len(b['ringkasan']), 300)
        self.assertTrue(b['ringkasan'].startswith('Prosedur cuci tangan bedah'))
        self.assertEqual(b['url_unduh'], f.get_download_url)

    def test_ringkasan_disimpan_dan_pratinjau_kedua_tidak_membaca_berkas(self):
        f = self.berkas(isi=buat_pdf(KALIMAT * 10))
        with mock.patch.object(FileSystemStorage, 'open', autospec=True,
                               side_effect=FileSystemStorage.open) as buka:
            pertama = self.cari('cuci').json()['hasil'][0]['ringkasan']
            n_pertama = buka.call_count
            kedua = self.cari('cuci').json()['hasil'][0]['ringkasan']
        self.assertGreaterEqual(n_pertama, 1)
        self.assertEqual(buka.call_count, n_pertama)
        self.assertEqual(pertama, kedua)
        f.refresh_from_db()
        self.assertEqual(f.ringkasan_teks, pertama)

    def test_pratinjau_berkas_tanpa_teks_ringkasan_kosong(self):
        f = self.berkas(isi=buat_pdf(''))
        b = self.cari('cuci').json()['hasil'][0]
        self.assertEqual(b['ringkasan'], '')
        f.refresh_from_db()
        self.assertEqual(f.ringkasan_teks, '')

    def test_berkas_tanpa_file_atau_bukan_pdf_ringkasan_kosong(self):
        self.berkas('Tanpa Berkas Unggahan', nama='a.pdf')
        self.berkas('Berkas Docx', nama='b.docx', isi=b'bukan pdf')
        self.berkas('PDF Rusak', nama='c.pdf', isi=b'%PDF-rusak')
        with self.assertLogs('akreditasi.pusat_berkas', 'WARNING') as log:
            hasil = self.cari('').json()['hasil']
        self.assertEqual(len(log.records), 1)
        self.assertEqual(len(hasil), 3)
        self.assertEqual({r['ringkasan'] for r in hasil}, {''})

    def test_pypdf_tidak_terpasang_ringkasan_kosong_kolom_tetap_none(self):
        f = self.berkas(isi=buat_pdf(KALIMAT * 5))
        with mock.patch.dict('sys.modules', {'pypdf': None}):
            res = self.cari('cuci')
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json()['hasil'][0]['ringkasan'], '')
        f.refresh_from_db()
        self.assertIsNone(f.ringkasan_teks)

    def buka_terhitung(self):
        return mock.patch.object(FileSystemStorage, 'open', autospec=True,
                                 side_effect=FileSystemStorage.open)

    def test_berkas_di_atas_batas_ukuran_tidak_dibuka_dan_tetap_none(self):
        f = self.berkas(isi=buat_pdf(KALIMAT * 5))
        with mock.patch.object(pb, 'RINGKASAN_MAKS_BYTE', 10), self.buka_terhitung() as buka:
            res = self.cari('cuci')
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json()['hasil'][0]['ringkasan'], '')
        buka.assert_not_called()
        f.refresh_from_db()
        self.assertIsNone(f.ringkasan_teks)

    def test_ukuran_tidak_terbaca_dianggap_dilewati(self):
        f = self.berkas(isi=buat_pdf(KALIMAT * 5))
        with mock.patch('django.db.models.fields.files.FieldFile.size',
                        new_callable=mock.PropertyMock, side_effect=OSError('x')), \
                self.buka_terhitung() as buka:
            res = self.cari('cuci')
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json()['hasil'][0]['ringkasan'], '')
        buka.assert_not_called()
        f.refresh_from_db()
        self.assertIsNone(f.ringkasan_teks)

    def test_dua_berkas_baru_diekstrak_per_permintaan(self):
        for i in range(4):
            self.berkas(f'SPO Anggaran {i}', nama=f'a{i}.pdf', isi=buat_pdf(KALIMAT * 5))
        self.assertEqual(pb.RINGKASAN_MAKS_BERKAS_PER_PERMINTAAN, 2)
        with self.buka_terhitung() as buka:
            satu = [r['ringkasan'] for r in self.cari('anggaran').json()['hasil']]
        self.assertEqual(buka.call_count, 2)
        self.assertEqual([bool(x) for x in satu], [True, True, False, False])
        with self.buka_terhitung() as buka:
            dua = [r['ringkasan'] for r in self.cari('anggaran').json()['hasil']]
        self.assertEqual(buka.call_count, 2)
        self.assertEqual([bool(x) for x in dua], [True, True, True, True])

    def test_galat_buka_storage_tidak_disimpan_dan_endpoint_tetap_200(self):
        f = self.berkas(isi=buat_pdf(KALIMAT * 5))
        with mock.patch.object(FileSystemStorage, 'open', side_effect=OSError('storage mati')), \
                self.assertLogs('akreditasi.pusat_berkas', 'WARNING'):
            res = self.cari('cuci')
        self.assertEqual(res.status_code, 200)
        self.assertEqual(res.json()['hasil'][0]['ringkasan'], '')
        f.refresh_from_db()
        self.assertIsNone(f.ringkasan_teks)
        self.assertEqual(self.cari('cuci').json()['hasil'][0]['ringkasan'][:9], 'Prosedur ')

    def test_galat_parse_disimpan_kosong(self):
        f = self.berkas(nama='rusak.pdf', isi=b'%PDF-rusak')
        with self.assertLogs('akreditasi.pusat_berkas', 'WARNING'):
            self.assertEqual(self.cari('cuci').status_code, 200)
        f.refresh_from_db()
        self.assertEqual(f.ringkasan_teks, '')

    def test_id_cocok_berkas_tertaut_satu_baris(self):
        f = self.berkas('SPO Satu')
        self.berkas('SPO Dua', nama='dua.pdf')
        self.client.force_login(self.dpjp_b)
        hasil = self.client.get(self.url(), {'id': str(f.pk)}).json()['hasil']
        self.assertEqual([r['id'] for r in hasil], [f.pk])

    def test_id_berkas_di_luar_kumpulan_tertaut_nol_baris(self):
        draf = self.berkas('Draf', status='DRAFT')
        bukan_r = self.berkas('Bukan R', nama='d.pdf', tipe='D')
        self.client.force_login(self.dpjp_b)
        for f in (draf, bukan_r):
            res = self.client.get(self.url(), {'id': str(f.pk)})
            self.assertEqual(res.status_code, 200)
            self.assertEqual(res.json()['hasil'], [])

    def test_id_tidak_valid_ditolak_400_bukan_500(self):
        self.berkas()
        self.client.force_login(self.dpjp_b)
        for bad in ('\u00b2', '1' * 11, '-1', '1.5', 'abc'):
            res = self.client.get(self.url(), {'id': bad})
            self.assertEqual(res.status_code, 400, bad)
            self.assertEqual(res.json()['hasil'], [])

    def test_pratinjau_tidak_memanggil_ai(self):
        aktifkan_ai()
        self.addCleanup(setattr, SystemConfig, '_solo_cache', None)
        self.berkas(isi=buat_pdf(KALIMAT * 5))
        with mock.patch(PATH_AI) as panggil:
            res = self.cari('cuci')
        self.assertEqual(res.status_code, 200)
        panggil.assert_not_called()

    def test_hanya_kumpulan_regulasi_valid_yang_tertaut(self):
        self.berkas('Regulasi Valid Satu')
        self.berkas('Regulasi Draft', status='DRAFT')
        self.berkas('Regulasi Review', status='REVIEW')
        self.berkas('Bukti Dokumen Valid', tipe='D')
        hasil = self.cari('regulasi').json()['hasil']
        self.assertEqual([r['nama'] for r in hasil], ['Regulasi Valid Satu'])
        semua = [r['nama'] for r in self.cari('').json()['hasil']]
        self.assertEqual(semua, ['Regulasi Valid Satu'])

    def test_sama_dengan_daftar_panel_kanan(self):
        self.berkas('SPO A'), self.berkas('SPO B', nama='b.pdf')
        wf = IgdAssessmentWorkflow.objects.filter(kunjungan=self.visit_b).first()
        panel = [d['requirement__title'] for d in right_panel_context(self.visit_b, wf)['regulations']]
        endpoint = [r['nama'] for r in self.cari('').json()['hasil']]
        self.assertEqual(sorted(panel), sorted(endpoint))

    def test_q_cocok_judul_nama_berkas_atau_nomor_tanpa_beda_huruf(self):
        self.berkas('Judul Alfa', nama='x1.pdf', nomor='N-1')
        self.berkas('Judul Beta', nama='Kebijakan-Luka.pdf', nomor='N-2')
        self.berkas('Judul Gamma', nama='x3.pdf', nomor='SPO/GAMMA/9')
        self.assertEqual([r['nama'] for r in self.cari('ALFA').json()['hasil']], ['Judul Alfa'])
        self.assertEqual([r['nama'] for r in self.cari('kebijakan-luka').json()['hasil']], ['Judul Beta'])
        self.assertEqual([r['nama'] for r in self.cari('spo/gamma').json()['hasil']], ['Judul Gamma'])
        self.assertEqual(self.cari('tidak-ada-ini').json()['hasil'], [])

    def test_maksimal_delapan_baris(self):
        for i in range(10):
            self.berkas(f'SPO {i:02d}', nama=f'f{i}.pdf')
        self.assertEqual(len(self.cari('spo').json()['hasil']), 8)

    def test_pratinjau_tanpa_hak_lihat_403(self):
        self.berkas()
        with mock.patch('akreditasi.pusat_berkas.bisa_lihat', return_value=False):
            res = self.cari('cuci')
        self.assertEqual(res.status_code, 403)

    def test_pengguna_tanpa_profil_403(self):
        self.berkas()
        tamu = get_user_model().objects.create_user('tamu_pratinjau', password='x')
        self.assertEqual(self.cari('cuci', user=tamu).status_code, 403)

    def test_kunjungan_jantung_tidak_dilayani(self):
        self.berkas()
        res = self.cari('cuci', user=self.dpjp_user, visit=self.visit)
        self.assertIn(res.status_code, (403, 404))

    def test_hanya_get(self):
        self.client.force_login(self.dpjp_b)
        self.assertEqual(self.client.post(self.url()).status_code, 405)

    def test_panel_bedah_punya_pencarian_dan_jantung_tidak(self):
        self.client.force_login(self.dpjp_b)
        html = self.client.get(reverse('pasien:poli_workflow', args=[self.visit_b.pk]), {'step': 9}).content.decode()
        self.assertIn('data-poli-pratinjau', html)
        self.assertIn(self.url(), html)
        self.client.force_login(self.dpjp_user)
        html = self.client.get(reverse('pasien:poli_workflow', args=[self.visit.pk]), {'step': 9}).content.decode()
        self.assertNotIn('data-poli-pratinjau', html)


BASE_CLOUD = 'https://proj.supabase.co'
URL_CLOUD = f'{BASE_CLOUD}/storage/v1/object/public/uploads/pusat-berkas/spo-cloud.pdf'


def respons_cloud(isi, status=200, panjang=None):
    """Tiruan respons ``requests.get(..., stream=True)``."""
    r = mock.MagicMock()
    r.status_code = status
    r.headers = {} if panjang is None else {'Content-Length': str(panjang)}
    r.iter_content.side_effect = lambda chunk_size=8192: iter(
        [isi[i:i + chunk_size] for i in range(0, len(isi), chunk_size)])
    return r


@override_settings(SUPABASE_URL=BASE_CLOUD)
class PratinjauCloudTest(PratinjauBase):
    """Fix wave F1: berkas cloud (file=None, file_url terisi) tetap mendapat ringkasan."""

    def cloud(self, judul='SPO Cloud', url=URL_CLOUD, ukuran='1.2 MB'):
        return EvidenceFile.objects.create(
            requirement=self.req(judul), file=None, file_url=url, file_name='spo-cloud.pdf',
            file_size=ukuran, status='VALID', nomor_dokumen='SPO/9/2026', berlaku_sampai=date(2027, 1, 31))

    def get_patch(self, **kw):
        return mock.patch.object(pb.requests, 'get', **kw)

    def test_pdf_cloud_diekstrak_disimpan_dan_panggilan_kedua_tanpa_jaringan(self):
        f = self.cloud()
        with self.get_patch(return_value=respons_cloud(buat_pdf(KALIMAT * 10))) as get:
            pertama = self.cari('cloud').json()['hasil'][0]['ringkasan']
            kedua = self.cari('cloud').json()['hasil'][0]['ringkasan']
        self.assertTrue(pertama.startswith('Prosedur cuci tangan bedah'))
        self.assertEqual(pertama, kedua)
        self.assertEqual(get.call_count, 1)
        self.assertEqual(get.call_args.args[0], URL_CLOUD)
        self.assertEqual(get.call_args.kwargs['timeout'], 5)
        self.assertTrue(get.call_args.kwargs['stream'])
        f.refresh_from_db()
        self.assertEqual(f.ringkasan_teks, pertama)

    def test_url_di_luar_awalan_storage_tidak_diminta(self):
        for url in ('#', 'https://situs-lain.example/storage/v1/object/public/x.pdf',
                    'http://169.254.169.254/latest/meta-data', BASE_CLOUD + '/storage/v1/object/sign/x.pdf'):
            f = self.cloud(url=url)
            with self.get_patch() as get:
                self.assertEqual(pb.ringkasan_berkas(f), '')
            get.assert_not_called()
            f.refresh_from_db()
            self.assertIsNone(f.ringkasan_teks)

    @override_settings(SUPABASE_URL='')
    def test_supabase_url_kosong_tidak_diminta(self):
        f = self.cloud()
        with self.get_patch() as get:
            self.assertEqual(pb.ringkasan_berkas(f), '')
        get.assert_not_called()

    def test_timeout_dan_404_membiarkan_none_endpoint_tetap_200(self):
        import requests
        f = self.cloud()
        for kw in ({'side_effect': requests.Timeout('lambat')},
                   {'return_value': respons_cloud(b'', status=404)}):
            with self.get_patch(**kw):
                res = self.cari('cloud')
            self.assertEqual(res.status_code, 200)
            self.assertEqual(res.json()['hasil'][0]['ringkasan'], '')
            f.refresh_from_db()
            self.assertIsNone(f.ringkasan_teks)

    def test_file_size_di_atas_batas_tidak_memanggil_jaringan(self):
        f = self.cloud(ukuran='6.0 MB')
        with self.get_patch() as get:
            res = self.cari('cloud')
        self.assertEqual(res.json()['hasil'][0]['ringkasan'], '')
        get.assert_not_called()
        f.refresh_from_db()
        self.assertIsNone(f.ringkasan_teks)

    def test_isi_stream_melebihi_batas_atau_content_length_besar_membiarkan_none(self):
        f = self.cloud()
        with mock.patch.object(pb, 'RINGKASAN_MAKS_BYTE', 100):
            for resp in (respons_cloud(b'x' * 500), respons_cloud(b'x' * 10, panjang=500)):
                with self.get_patch(return_value=resp):
                    self.assertEqual(pb.ringkasan_berkas(f), '')
                f.refresh_from_db()
                self.assertIsNone(f.ringkasan_teks)

    def test_tiga_berkas_cloud_dalam_satu_permintaan_dua_unduhan(self):
        for i in range(3):
            self.cloud(f'SPO Cloud {i}', url=f'{BASE_CLOUD}/storage/v1/object/public/u/c{i}.pdf')
        with self.get_patch(return_value=respons_cloud(buat_pdf(KALIMAT * 5))) as get:
            hasil = [r['ringkasan'] for r in self.cari('cloud').json()['hasil']]
        self.assertEqual(get.call_count, 2)
        self.assertEqual(sorted(bool(x) for x in hasil), [False, True, True])

    def test_galat_parse_cloud_disimpan_kosong(self):
        f = self.cloud()
        with self.get_patch(return_value=respons_cloud(b'bukan pdf')):
            self.assertEqual(pb.ringkasan_berkas(f), '')
        f.refresh_from_db()
        self.assertEqual(f.ringkasan_teks, '')


@override_settings(STORAGES=TEST_STORAGES)
class BrosurBedahTest(BedahFixture):
    def setUp(self):
        super().setUp()
        SystemConfig._solo_cache = None
        self.addCleanup(setattr, SystemConfig, '_solo_cache', None)
        self.topik = list(sb.CHOICES['edukasi_topik_bedah'])
        self.wf = self.siapkan_wf()

    def siapkan_wf(self):
        from pasien.services.igd_assessment_workflow import save_step
        save_step(self.visit_b.pk, self.nurse_b, 2, {'alur_awal_bedah': 'LANJUT_POLI'}, 0,
                  service_line='RAJAL_BEDAH')
        wf = IgdAssessmentWorkflow.objects.get(kunjungan=self.visit_b)
        wf.draft_payload['9'] = {'edukasi_topik_bedah': [self.topik[0]]}
        wf.save(update_fields=['draft_payload'])
        return wf

    def test_brosur_bedah_memakai_topik_bedah_saat_ai_menyala(self):
        aktifkan_ai()
        kode = self.topik[0]
        balasan = {'success': True, 'data': {'butir': [{'kode': kode, 'teks': 'Jaga luka tetap kering.'}]}}
        with mock.patch(PATH_AI, return_value=balasan) as panggil:
            hasil = ai_poli.brosur_ai(self.visit_b, self.wf, self.dpjp_b)
        self.assertTrue(hasil['success'], hasil)
        self.assertEqual(hasil['saran'][0]['kode'], kode)
        self.assertEqual(hasil['saran'][0]['judul'], sb.LABELS['edukasi_topik_bedah'][kode])
        prompt = panggil.call_args.args[0] if panggil.call_args.args else str(panggil.call_args)
        self.assertIn('Perawatan Luka', prompt)
        self.assertNotIn('kardio', prompt.lower())

    def test_brosur_bedah_menolak_kode_kardio_dan_topik_tak_terpilih(self):
        aktifkan_ai()
        with mock.patch(PATH_AI, return_value={'success': True, 'data': {'butir': [
                {'kode': self.topik[1], 'teks': 'Topik lain.'}]}}):
            self.assertFalse(ai_poli.brosur_ai(self.visit_b, self.wf, self.dpjp_b)['success'])
        self.wf.draft_payload['9'] = {'edukasi': [EDUKASI_KARDIO_CHOICES[0]]}
        self.wf.save(update_fields=['draft_payload'])
        with mock.patch(PATH_AI) as panggil:
            kosong = ai_poli.brosur_ai(self.visit_b, self.wf, self.dpjp_b)
        self.assertFalse(kosong['success'])
        panggil.assert_not_called()

    def test_brosur_bedah_mati_saat_ai_poli_mati(self):
        self.assertFalse(SystemConfig.get_solo().ai_enable_poli)
        with mock.patch(PATH_AI) as panggil:
            hasil = ai_poli.brosur_ai(self.visit_b, self.wf, self.dpjp_b)
        self.assertFalse(hasil['success'])
        panggil.assert_not_called()

    def test_brosur_jantung_tidak_berubah(self):
        from pasien.workflow_schemas import EDUKASI_KARDIO_LABELS
        from pasien.services.igd_assessment_workflow import save_step
        aktifkan_ai()
        save_step(self.visit.pk, self.nurse, 3, {'anamnesis_rps': 'x', 'keluhan_utama_kardio': 'SESAK',
                                                'alergi_status': 'TIDAK_ADA'}, 0, service_line='RAJAL_JANTUNG')
        wf = IgdAssessmentWorkflow.objects.get(kunjungan=self.visit)
        kode = EDUKASI_KARDIO_CHOICES[0]
        wf.draft_payload['9'] = {'edukasi': [kode]}
        wf.save(update_fields=['draft_payload'])
        with mock.patch(PATH_AI, return_value={'success': True, 'data': {'butir': [
                {'kode': kode, 'teks': 'Kurangi garam.'}]}}) as panggil:
            hasil = ai_poli.brosur_ai(self.visit, wf, self.dpjp_user)
        self.assertTrue(hasil['success'], hasil)
        self.assertEqual(hasil['saran'][0]['judul'], EDUKASI_KARDIO_LABELS[kode])
        prompt = panggil.call_args.args[0]
        self.assertEqual(prompt, (
            'Tulis satu kalimat penjelasan sederhana bahasa Indonesia untuk pasien per materi edukasi. '
            'Hanya materi yang diberikan; jangan menambah materi, dosis, atau tarif. Return JSON '
            '{"butir":[{"kode":"...","teks":"..."}]}. Materi: '
            + json.dumps([{'kode': kode, 'judul': EDUKASI_KARDIO_LABELS[kode]}], ensure_ascii=False)))
