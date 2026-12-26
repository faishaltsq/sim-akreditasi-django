"""Poli Bedah Langkah 9 Lapis 1: tampilan per kategori rencana asuhan dan hambatan edukasi."""
import json
from html.parser import HTMLParser

from django.core.exceptions import PermissionDenied
from django.test import override_settings
from django.urls import reverse

from pasien.models import IgdAssessmentWorkflow
from pasien.services import asuhan_ppa
from pasien.services.asuhan_bedah import hambatan_pasien
from pasien.services.igd_assessment_workflow import save_step
from pasien.services.igd_finalization import missing_sections
from pasien.services.poli_completeness import data_wajib_kurang
from pasien.tests_bedah_asuhan import Master3S, tulis_asuhan_lama
from pasien.tests_bedah_asuhan_ppa import data_farmasi, data_gizi, data_perawat
from pasien.tests_bedah_step9 import INDIKASI, Langkah9Bedah
from pasien.tests_poli_workflow import TEST_STORAGES
from pasien.workflow_schemas import RAJAL_BEDAH_STEPS

BEDAH = 'RAJAL_BEDAH'

#: Kode kategori dan teks pilihan persis seperti dokumen, berurutan.
KATEGORI = (
    ('tindak-lanjut', 'Rencana Tindak Lanjut Utama'),
    ('asuhan', 'Rencana Asuhan Keperawatan & PPA Pendamping (SDKI-SLKI-SIKI / ADIME / DRP)'),
    ('terapi', 'Terapi Farmakologis / E-Resep'),
    ('operasi', 'Penjadwalan Operasi (IBS)'),
    ('edukasi', 'Edukasi Pasien & Keluarga'),
    ('kontrol', 'Jadwal Kontrol & Penunjang Lanjutan'),
)
ISIAN_KATEGORI = {
    'tindak-lanjut': ('rencana_tindak_lanjut_bedah',),
    'terapi': ('terapi_status_bedah', 'instruksi_penghentian_obat', 'rencana_terapi'),
    'edukasi': ('edukasi_topik_bedah', 'edukasi_metode_bedah', 'edukasi_teachback_bedah',
                'edukasi_penerima', 'edukasi_hubungan'),
    'kontrol': ('jadwal_kontrol_bedah', 'tanggal_kontrol_manual'),
}
BUTIR_HAMBATAN = ['Bahasa', 'Pendengaran', 'Penglihatan', 'Tingkat pendidikan',
                  'Hambatan komunikasi dan edukasi']
_KOSONG = frozenset(('area', 'base', 'br', 'col', 'embed', 'hr', 'img', 'input', 'link', 'meta',
                     'source', 'track', 'wbr'))


class _Halaman(HTMLParser):
    """Elemen halaman beserta leluhurnya, cukup untuk memeriksa bagian per kategori."""

    def __init__(self, html):
        super().__init__(convert_charrefs=True)
        self.tumpukan, self.elemen = [], []
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        elemen = {'tag': tag, 'attrs': dict(attrs), 'leluhur': list(self.tumpukan), 'teks': []}
        self.elemen.append(elemen)
        if tag not in _KOSONG:
            self.tumpukan.append(elemen)

    def handle_startendtag(self, tag, attrs):
        self.elemen.append(
            {'tag': tag, 'attrs': dict(attrs), 'leluhur': list(self.tumpukan), 'teks': []})

    def handle_endtag(self, tag):
        for posisi in range(len(self.tumpukan) - 1, -1, -1):
            if self.tumpukan[posisi]['tag'] == tag:
                del self.tumpukan[posisi:]
                return

    def handle_data(self, data):
        for elemen in self.tumpukan:
            elemen['teks'].append(data)

    def cari(self, **attrs):
        return [e for e in self.elemen
                if all(e['attrs'].get(k.replace('_', '-')) == v for k, v in attrs.items())]

    def punya(self, nama_atribut):
        return [e for e in self.elemen if nama_atribut in e['attrs']]

    @staticmethod
    def teks(elemen):
        return ' '.join(''.join(elemen['teks']).split())

    @staticmethod
    def kategori(elemen):
        for e in [elemen, *reversed(elemen['leluhur'])]:
            if 'data-poli-kategori' in e['attrs']:
                return e['attrs']['data-poli-kategori']
        return None

    def bagian(self, kode):
        """Seluruh teks bagian satu kategori."""
        return ' '.join(self.teks(e) for e in self.cari(data_poli_kategori=kode))

    def terlihat(self):
        return {e['attrs']['data-poli-kategori'] for e in self.punya('data-poli-kategori')
                if 'hidden' not in e['attrs']}

    def isian_formulir(self):
        """Kiriman formulir langkah seperti dikumpulkan ``poli-workflow.js``."""
        kiriman, centang = {}, {}
        for e in self.elemen:
            nama = e['attrs'].get('name')
            if (not nama or nama == 'csrfmiddlewaretoken' or 'disabled' in e['attrs']
                    or not any(a['attrs'].get('id') == 'poli-step-form' for a in e['leluhur'])):
                continue
            if e['attrs'].get('type') == 'checkbox':
                centang.setdefault(nama, [])
                if 'checked' in e['attrs']:
                    centang[nama].append(e['attrs'].get('value'))
            elif e['tag'] == 'select':
                opsi = [o for o in self.elemen if o['tag'] == 'option' and e in o['leluhur']]
                dipilih = [o for o in opsi if 'selected' in o['attrs']] or opsi[:1]
                kiriman[nama] = dipilih[0]['attrs'].get('value', '') if dipilih else ''
            elif e['tag'] == 'textarea':
                kiriman[nama] = ''.join(e['teks'])
            else:
                kiriman[nama] = e['attrs'].get('value') or ''
        return {**kiriman, **centang}


@override_settings(POLI_BEDAH_WORKFLOW_ENABLED=True, STORAGES=TEST_STORAGES)
class Lapis1Base(Master3S, Langkah9Bedah):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.buat_3s()

    def url(self, step=9, visit=None):
        return reverse('pasien:poli_workflow', args=[(visit or self.visit_b).pk]) + f'?step={step}'

    def buka(self, user=None, kategori=None, step=9, visit=None):
        self.client.force_login(user or self.dpjp_b)
        alamat = self.url(step, visit) + (f'&kategori={kategori}' if kategori else '')
        res = self.client.get(alamat)
        self.assertEqual(res.status_code, 200)
        return _Halaman(res.content.decode())

    def klasifikasi(self, kode):
        isi = {'klasifikasi_urgensi_bedah': kode}
        if kode in ('OPERASI_ELEKTIF', 'OPERASI_CITO'):
            isi['indikasi_klasifikasi'] = INDIKASI
        self.simpan(isi)

    def draf(self, langkah='9'):
        wf = IgdAssessmentWorkflow.objects.filter(kunjungan=self.visit_b).first()
        return ((wf.draft_payload if wf else {}) or {}).get(langkah) or {}

    def kirim(self, user, fields):
        self.client.force_login(user)
        return self.client.post(
            reverse('pasien:poli_workflow_draft', args=[self.visit_b.pk, 9]),
            data=json.dumps({'fields': fields, 'version': self.versi()}),
            content_type='application/json')

    def rencana_terpilih(self, halaman):
        opsi = [e for e in halaman.elemen if e['tag'] == 'option' and 'selected' in e['attrs']
                and any(a['attrs'].get('name') == 'rencana_tindak_lanjut_bedah'
                        for a in e['leluhur'])]
        return [o['attrs']['value'] for o in opsi if o['attrs'].get('value')]


class KategoriTest(Lapis1Base):
    def test_judul_langkah_mengikuti_dokumen(self):
        self.assertEqual(
            RAJAL_BEDAH_STEPS[9].title,
            'Rencana dan Pelaksanaan Asuhan: CPPT Multiprofesi, Tindakan Poli & Billing')

    def test_dropdown_berisi_enam_kategori_dokumen_berurutan(self):
        halaman = self.buka()
        [pilih] = halaman.punya('data-poli-kategori-pilih')
        self.assertNotIn('name', pilih['attrs'])
        [label] = halaman.cari(**{'for': pilih['attrs']['id']})
        self.assertEqual(halaman.teks(label), 'Kategori rencana asuhan')
        opsi = [(o['attrs']['value'], halaman.teks(o).replace(' (tertutup)', ''))
                for o in halaman.elemen if o['tag'] == 'option' and pilih in o['leluhur']]
        self.assertEqual(opsi, list(KATEGORI))
        self.assertIn('Lapis 1: Rencana dan Tata Laksana Program Dokter dan Keperawatan',
                      [halaman.teks(e) for e in halaman.elemen if e['tag'] == 'h3'])

    def test_hanya_kategori_terpilih_yang_tampil_dan_pilihan_dibaca_dari_url(self):
        self.assertEqual(self.buka().terlihat(), {'tindak-lanjut'})
        self.assertEqual(self.buka(kategori='terapi').terlihat(), {'terapi'})
        self.assertEqual(self.buka(kategori='<b>x').terlihat(), {'tindak-lanjut'})
        # Perawat mulai dari kategori yang memuat pekerjaannya.
        self.assertEqual(self.buka(self.nurse_b).terlihat(), {'asuhan'})
        self.assertEqual(self.buka(self.nurse_b, kategori='edukasi').terlihat(), {'edukasi'})

    def test_isian_berada_di_kategorinya_dan_tetap_di_formulir(self):
        halaman = self.buka(kategori='asuhan')
        for kode, nama_isian in ISIAN_KATEGORI.items():
            for nama in nama_isian:
                elemen = halaman.cari(name=nama)
                self.assertTrue(elemen, nama)
                self.assertEqual({halaman.kategori(e) for e in elemen}, {kode}, nama)
                self.assertIn(nama, halaman.isian_formulir())
        # Metode input dan ringkasan asuhan bukan milik satu kategori.
        for nama in ('input_mode', 'cppt_ringkas'):
            [elemen] = halaman.cari(name=nama)
            self.assertIsNone(halaman.kategori(elemen), nama)

    def test_panel_di_luar_formulir_ikut_kategorinya(self):
        self.klasifikasi('OPERASI_ELEKTIF')
        halaman = self.buka()
        for atribut, nilai, kode in (
                ('aria_labelledby', 'poli-rx-heading', 'terapi'),
                ('aria_labelledby', 'poli-edu-heading', 'edukasi'),
                ('aria_labelledby', 'poli-skdp-heading', 'kontrol'),
                ('aria_labelledby', 'poli-ibs-heading', 'operasi')):
            [elemen] = halaman.cari(**{atribut: nilai})
            self.assertEqual(halaman.kategori(elemen), kode, nilai)
        # Alur kasus (termasuk penanda Cito) tidak pernah disembunyikan.
        [alur] = halaman.punya('data-poli-urgensi')
        self.assertIsNone(halaman.kategori(alur))

    def test_penjadwalan_operasi_tertutup_menyebut_sebabnya(self):
        halaman = self.buka(kategori='operasi')
        self.assertIn('belum ditetapkan', halaman.bagian('operasi'))
        self.assertIn('Penjadwalan Operasi (IBS) (tertutup)',
                      [halaman.teks(e) for e in halaman.elemen if e['tag'] == 'option'])
        self.assertFalse(halaman.punya('data-poli-ibs'))

        self.klasifikasi('KONSERVATIF')
        halaman = self.buka(kategori='operasi')
        self.assertIn('Konservatif / Non-Operatif', halaman.bagian('operasi'))
        self.assertIn('Penjadwalan operasi tertutup', halaman.bagian('operasi'))
        self.assertFalse(halaman.punya('data-poli-ibs'))

    def test_penjadwalan_operasi_aktif_untuk_elektif_dan_cito(self):
        for kode in ('OPERASI_ELEKTIF', 'OPERASI_CITO'):
            self.klasifikasi(kode)
            halaman = self.buka(kategori='operasi')
            self.assertTrue(halaman.punya('data-poli-ibs'), kode)
            self.assertNotIn('tertutup', halaman.bagian('operasi'), kode)
            self.assertNotIn('Penjadwalan Operasi (IBS) (tertutup)',
                             [halaman.teks(e) for e in halaman.elemen if e['tag'] == 'option'])

    def test_redirect_panel_mempertahankan_kategori(self):
        self.klasifikasi('OPERASI_ELEKTIF')
        self.client.force_login(self.dpjp_b)
        url = reverse('pasien:ibs_simpan', args=[self.visit_b.pk])
        res = self.client.post(url, {}, HTTP_REFERER=self.url() + '&lapis=123&kategori=operasi')
        self.assertTrue(res.url.endswith('?step=9&lapis=123&kategori=operasi'), res.url)
        res = self.client.post(url, {}, HTTP_REFERER=self.url() + '&kategori=%0d%0ax')
        self.assertTrue(res.url.endswith('?step=9'), res.url)

    def test_jantung_tidak_memuat_kategori(self):
        halaman = self.buka(self.dpjp_user, visit=self.visit, kategori='terapi')
        self.assertFalse(halaman.punya('data-poli-kategori'))
        self.assertFalse(halaman.punya('data-poli-kategori-pilih'))
        tombol = [halaman.teks(e) for e in halaman.punya('data-ttd-ekspor')]
        self.assertNotIn('Simpan & Ekspor PDF Bukti Edukasi', tombol)
        self.assertFalse(halaman.punya('data-simpan-dulu'))

    def test_tombol_bukti_edukasi_bedah_mengikuti_dokumen(self):
        halaman = self.buka(kategori='edukasi')
        [tombol] = halaman.punya('data-ttd-ekspor')
        self.assertEqual(halaman.teks(tombol), 'Simpan & Ekspor PDF Bukti Edukasi')
        [wadah] = halaman.punya('data-edukasi-ttd')
        self.assertIn('data-simpan-dulu', wadah['attrs'])
        self.assertIn('menyimpan Langkah 9 lebih dulu', halaman.bagian('edukasi'))

    def test_peringatan_antikoagulan_menyebut_kategori_isiannya(self):
        save_step(self.visit_b.pk, self.dpjp_b, 3,
                  {'antikoagulan_status': 'ADA_PATUH', 'obat_pengencer': ['WARFARIN'],
                   'obat_pengencer_terakhir': 'Kemarin pagi'}, 0, service_line=BEDAH)
        self.klasifikasi('OPERASI_ELEKTIF')
        [peringatan] = self.buka(kategori='asuhan').punya('data-poli-antikoagulan')
        self.assertIn('kategori "Terapi Farmakologis / E-Resep"', _Halaman.teks(peringatan))


class UsulanRencanaTest(Lapis1Base):
    def test_usulan_dari_klasifikasi_terpilih_tanpa_tersimpan(self):
        self.klasifikasi('OPERASI_ELEKTIF')
        versi = self.versi()
        halaman = self.buka()
        self.assertEqual(self.rencana_terpilih(halaman), ['ELEKTIF_BOOKING_IBS'])
        [catatan] = halaman.punya('data-poli-usulan-rencana')
        self.assertIsNone(halaman.kategori(catatan))
        self.assertIn('Penjadwalan Operasi Elektif (Booking IBS)', halaman.teks(catatan))
        self.assertIn('belum tersimpan', halaman.teks(catatan))
        self.assertEqual(self.versi(), versi)
        self.assertNotIn('rencana_tindak_lanjut_bedah', self.draf())

    def test_usulan_tersimpan_saat_disimpan_dari_kategori_lain(self):
        self.klasifikasi('OPERASI_CITO')
        kiriman = self.buka(kategori='edukasi').isian_formulir()
        res = self.kirim(self.dpjp_b, kiriman)
        self.assertEqual(res.status_code, 200, res.content)
        self.assertEqual(self.draf()['rencana_tindak_lanjut_bedah'], 'OPERASI_CITO')
        self.assertFalse(self.buka().punya('data-poli-usulan-rencana'))

    def test_pilihan_tersimpan_tidak_diganti_usulan(self):
        self.klasifikasi('OPERASI_ELEKTIF')
        self.simpan9({'rencana_tindak_lanjut_bedah': 'KONSUL_INTERNAL'})
        halaman = self.buka()
        self.assertEqual(self.rencana_terpilih(halaman), ['KONSUL_INTERNAL'])
        self.assertFalse(halaman.punya('data-poli-usulan-rencana'))

    def test_tanpa_klasifikasi_atau_bukan_dpjp_tidak_ada_usulan(self):
        halaman = self.buka()
        self.assertEqual(self.rencana_terpilih(halaman), [])
        self.assertFalse(halaman.punya('data-poli-usulan-rencana'))
        self.klasifikasi('OPERASI_ELEKTIF')
        halaman = self.buka(self.nurse_b, kategori='tindak-lanjut')
        self.assertEqual(self.rencana_terpilih(halaman), [])
        self.assertFalse(halaman.punya('data-poli-usulan-rencana'))

    def test_perawat_tidak_dapat_mengubah_isian_dpjp(self):
        self.klasifikasi('OPERASI_ELEKTIF')
        halaman = self.buka(self.nurse_b, kategori='tindak-lanjut')
        for nama_isian in ISIAN_KATEGORI.values():
            for nama in nama_isian:
                for elemen in halaman.cari(name=nama):
                    self.assertIn('disabled', elemen['attrs'], nama)
        res = self.kirim(self.nurse_b, {'rencana_tindak_lanjut_bedah': 'ELEKTIF_BOOKING_IBS'})
        self.assertEqual(res.status_code, 403)
        with self.assertRaises(PermissionDenied):
            self.simpan9({'jadwal_kontrol_bedah': 'H7'}, user=self.nurse_b)
        self.assertEqual(self.draf(), {})


class RingkasanAsuhanTest(Lapis1Base):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        cls.gizi_b = cls._account('gizi_l9', 'NUTRISIONIS', cls.unit_b)
        cls.farmasi_b = cls._account('farmasi_l9', 'APOTEKER', cls.unit_b)

    def catat_asuhan(self):
        asuhan_ppa.simpan(self.visit_b, self.nurse_b, 'PERAWAT', data_perawat(
            kriteria='Skala nyeri turun',
            siki=[{'kode': 'I.08238', 'jenis': 'OBSERVASI'},
                  {'kode': 'I.08243', 'jenis': 'KOLABORASI'}]))
        asuhan_ppa.simpan(self.visit_b, self.gizi_b, 'GIZI',
                          data_gizi(preskripsi='Diet lunak 1800 kkal'))
        asuhan_ppa.simpan(self.visit_b, self.farmasi_b, 'FARMASI',
                          data_farmasi(isi={'masalah': 'Interaksi <b>obat</b>',
                                            'rencana': 'Konfirmasi DPJP'}))

    def test_ringkasan_hanya_baca_dengan_tautan_ke_langkah_8(self):
        self.catat_asuhan()
        halaman = self.buka(self.nurse_b)
        teks = halaman.bagian('asuhan')
        for kata in ('D.0077', 'Nyeri Akut', 'Mengeluh nyeri', 'Tingkat Nyeri', 'Menurun',
                     'Skala nyeri turun', '24 jam', 'SIKI Observasi', 'Manajemen Nyeri',
                     'SIKI Kolaborasi', 'Pemberian Analgesik', 'Diet lunak 1800 kkal',
                     'Interaksi <b>obat</b>', 'Konfirmasi DPJP'):
            self.assertIn(kata, teks)
        self.assertLess(teks.index('Nyeri Akut'), teks.index('Diet lunak'))
        self.assertLess(teks.index('Diet lunak'), teks.index('Konfirmasi DPJP'))
        tautan = [e['attrs']['href'] for e in halaman.elemen
                  if e['tag'] == 'a' and halaman.kategori(e) == 'asuhan']
        self.assertEqual(tautan, ['?step=8&lapis=123#l8-lapis2'])
        kontrol = [e for e in halaman.elemen if e['tag'] in ('input', 'select', 'textarea')
                   and halaman.kategori(e) == 'asuhan']
        self.assertEqual(kontrol, [])

    def test_catatan_teratasi_tidak_ikut_rencana_aktif(self):
        asuhan_ppa.simpan(self.visit_b, self.nurse_b, 'PERAWAT',
                          {**data_perawat(), 'status': 'TERATASI'})
        teks = self.buka(self.nurse_b).bagian('asuhan')
        self.assertNotIn('Nyeri Akut', teks)
        self.assertIn('1 catatan sudah teratasi', teks)
        self.assertIn('Belum ada catatan aktif di Langkah 8.', teks)
        self.assertNotIn('Belum ada catatan di Langkah 8.', teks)

    def test_panel_lama_tidak_menerima_isian_baru(self):
        for user in (self.dpjp_b, self.nurse_b, self.gizi_b, self.farmasi_b):
            halaman = self.buka(user, kategori='asuhan')
            nama = [e['attrs']['name'] for e in halaman.punya('name')]
            self.assertFalse([n for n in nama if n.startswith(('asuhan_', 'sumber_isian'))], nama)
            self.assertFalse(halaman.punya('data-poli-asuhan-lama'))

    def test_isian_lama_tetap_tampil_dan_tidak_hilang_saat_dpjp_menyimpan(self):
        lama = {'sdki_kode': 'D.0077', 'slki_kode': 'L.08066', 'siki_kode': 'I.08238'}
        tulis_asuhan_lama(self.visit_b, {'asuhan_keperawatan': lama,
                                         'sumber_isian': {'sdki_kode': 'MASTER'}})
        halaman = self.buka(kategori='asuhan')
        [panel] = halaman.punya('data-poli-asuhan-lama')
        self.assertEqual(halaman.kategori(panel), 'asuhan')
        for kata in ('D.0077', 'Nyeri Akut', 'Tingkat Nyeri', 'Manajemen Nyeri'):
            self.assertIn(kata, halaman.teks(panel))
        # Ringkasan Langkah 8 tidak mengulang asuhan lama.
        self.assertEqual(halaman.bagian('asuhan').count('Nyeri Akut'), 1)

        kiriman = halaman.isian_formulir()
        kiriman['terapi_status_bedah'] = 'RESEP_RAJAL'
        res = self.kirim(self.dpjp_b, kiriman)
        self.assertEqual(res.status_code, 200, res.content)
        self.assertEqual(self.draf()['asuhan_keperawatan'], lama)
        self.assertEqual(self.draf()['sumber_isian'], {'sdki_kode': 'MASTER'})
        self.assertEqual(self.draf()['terapi_status_bedah'], 'RESEP_RAJAL')

    def test_isian_lama_tetap_tampil_setelah_ada_catatan_langkah_8(self):
        tulis_asuhan_lama(self.visit_b, {'asuhan_gizi': {
            'idnt_kode': 'Risiko malnutrisi', 'idnt_etiologi': 'mual',
            'idnt_tanda_gejala': 'berat turun'}})
        asuhan_ppa.simpan(self.visit_b, self.gizi_b, 'GIZI', data_gizi())
        halaman = self.buka(kategori='asuhan')
        [panel] = halaman.punya('data-poli-asuhan-lama')
        self.assertIn('Risiko malnutrisi', halaman.teks(panel))
        self.assertNotIn('Diagnosis keperawatan (SDKI)', halaman.teks(panel))
        self.assertNotIn('asupan 40 persen', halaman.teks(panel))
        self.assertIn('asupan 40 persen', halaman.bagian('asuhan'))


class HambatanEdukasiTest(Lapis1Base):
    ISIAN = ('bahasa_edukasi', 'pendengaran_edukasi', 'penglihatan_edukasi')

    def simpan5(self, payload):
        return save_step(self.visit_b.pk, self.nurse_b, 5, payload, self.versi(),
                         service_line=BEDAH)

    def workflow_b(self):
        return IgdAssessmentWorkflow.objects.filter(kunjungan=self.visit_b).first()

    def test_isian_langkah_5_lapis_1_tidak_wajib(self):
        spec = {f.name: f for f in RAJAL_BEDAH_STEPS[5].fields}
        self.assertEqual(spec['bahasa_edukasi'].choices,
                         ('INDONESIA', 'DAERAH', 'ISYARAT', 'ASING'))
        for nama in ('pendengaran_edukasi', 'penglihatan_edukasi'):
            self.assertEqual(spec[nama].choices,
                             ('BAIK', 'TERGANGGU_ALAT_BANTU', 'TERGANGGU'))
        for nama in self.ISIAN:
            self.assertEqual((spec[nama].kind, spec[nama].layer), ('select', 1), nama)
        halaman = self.buka(self.nurse_b, step=5)
        for nama in self.ISIAN:
            [pilih] = halaman.cari(name=nama)
            self.assertNotIn('required', pilih['attrs'])

    def test_langkah_5_lama_tanpa_isian_baru_tetap_lengkap(self):
        wf = self.simpan5({'risiko_jatuh_bedah': 'RENDAH', 'skrining_gizi_bedah': 'TIDAK_BERISIKO'})
        self.assertNotIn(5, [n for n, _ in data_wajib_kurang(wf)])
        self.assertNotIn('step_5', missing_sections(self.visit_b, wf))

    def test_lima_butir_dari_pengkajian_awal(self):
        self.patient_b.pendidikan_terakhir = 'D3_D4'
        self.patient_b.save(update_fields=['pendidikan_terakhir'])
        self.visit_b.hambatan_komunikasi = 'Bicara pelan'
        self.visit_b.hambatan_edukasi = 'Perlu juru bahasa'
        self.visit_b.save(update_fields=['hambatan_komunikasi', 'hambatan_edukasi'])
        self.simpan5({'bahasa_edukasi': 'DAERAH', 'pendengaran_edukasi': 'TERGANGGU_ALAT_BANTU',
                      'penglihatan_edukasi': 'BAIK'})
        hasil = hambatan_pasien(self.visit_b, self.workflow_b())
        self.assertEqual([h['butir'] for h in hasil], BUTIR_HAMBATAN)
        self.assertEqual([h['nilai'] for h in hasil],
                         ['Bahasa daerah', 'Terganggu, memakai alat bantu', 'Baik', 'D3 / D4',
                          'Bicara pelan; Perlu juru bahasa'])
        halaman = self.buka(kategori='edukasi')
        [ringkas] = halaman.punya('data-hambatan-ke2')
        self.assertEqual(halaman.kategori(ringkas), 'edukasi')
        for kata in ('Bahasa daerah', 'Terganggu, memakai alat bantu', 'D3 / D4', 'Bicara pelan'):
            self.assertIn(kata, halaman.teks(ringkas))

    def test_kosong_ditulis_tidak_dicatat_dan_nilai_kembar_sekali(self):
        self.assertEqual([h['nilai'] for h in hambatan_pasien(self.visit_b, None)],
                         ['Tidak dicatat'] * 5)
        self.visit_b.hambatan_komunikasi = 'Tidak Ada'
        self.visit_b.hambatan_edukasi = 'Tidak Ada'
        self.assertEqual(hambatan_pasien(self.visit_b, None)[-1]['nilai'], 'Tidak Ada')
