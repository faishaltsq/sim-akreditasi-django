"""Draf bantuan AI Langkah 9 Poli Bedah: persiapan operasi, perawatan luka, ringkasan SOAP.

Penyedia AI selalu ditiru; tidak ada panggilan jaringan.
"""
import json
import re
from io import BytesIO

from django.test import TransactionTestCase, override_settings
from django.urls import reverse
from django.utils import timezone
from pypdf import PdfReader

from akreditasi.models import AuditLog, UnitKerja
from akreditasi.system_models import SystemConfig
from klinis.models import MasterIcd10
from klinis.services import ai_bedah_draf
from pasien.models import DiagnosisKunjungan, KunjunganPasien, Pasien, PenugasanDpjpEpisode
from pasien.pdf_utils import generate_edukasi_kardio_pdf
from pasien.services import bedah_draf_teks as teks
from pasien.services.edukasi_kardio import edukasi_proof
from pasien.services.igd_assessment_workflow import save_step
from pasien.tests_bedah_ai_langkah8 import Dasar
from pasien.tests_bedah_langkah8_ui import Pohon
from pasien.tests_penguncian_views import penguncian_ketat
from pasien.tests_poli_workflow import TEST_STORAGES, PoliFixture


def kode_butir(res):
    return [b['kode'] for b in res.json()['butir']]


class Draf(Dasar):
    def setUp(self):
        super().setUp()
        self.ai()

    def penyerta(self):
        self.simpan(3, {
            'riwayat_operasi': ['DM', 'HIPERTENSI'], 'antikoagulan_status': 'ADA_PATUH',
            'obat_pengencer': ['ASPIRIN'], 'obat_pengencer_terakhir': 'tadi pagi di rumah',
            'status_merokok_bedah': 'AKTIF', 'batang_per_hari': 10, 'tahun_merokok': 5,
        }, self.nurse_b)

    def klasifikasi(self, kode='OPERASI_ELEKTIF'):
        isi = {'diagnosis_utama_bedah': 'HERNIA', 'lateralitas_diagnosis': 'KANAN',
               'status_kepastian_diagnosis': 'DIAGNOSIS_KERJA', 'klasifikasi_urgensi_bedah': kode}
        if kode.startswith('OPERASI'):
            isi['indikasi_klasifikasi'] = 'kamar sebelah indikasi'
        self.simpan(8, isi)

    def minta(self, jenis, pilih=('PENDAMPING',), user=None, visit=None, **data):
        self.client.force_login(user or self.dpjp_b)
        with self.jawab(butir=list(pilih)) as panggil:
            res = self.client.post(reverse(
                'pasien:poli_ai_saran', args=[(visit or self.visit_b).pk, jenis]), data)
        return res, panggil

    def setujui(self, jenis, tiket, butir, user=None, visit=None):
        return self.kirim('poli_draf_bedah_simpan', user or self.dpjp_b,
                          {'jenis': jenis, 'ticket': tiket, 'butir': butir}, visit=visit)

    def tersimpan(self):
        return self.workflow().draft_payload.get('draf_ai_bedah', {})

    def pilihan(self, hasil, *tambahan):
        """Butir wajib draf (menurut teks baku) ditambah ``tambahan``, urut seperti draf."""
        wajib = {b.kode for b in teks.PRAOP + teks.LUKA if b.wajib}
        return [b['kode'] for b in hasil['butir'] if b['kode'] in wajib or b['kode'] in tambahan]

    def pesan(self, res):
        return res.json()['fields']['__all__'][0]

    def ubah(self, langkah, **isian):
        """Catat data baru pada satu langkah tanpa membuang isian lamanya."""
        self.simpan(langkah, {**self.workflow().draft_payload.get(str(langkah), {}), **isian},
                    self.nurse_b)

    def tercetak(self):
        return [b['jenis'] for b in edukasi_proof(self.visit_b, self.workflow())['draf_ai']]

    def halaman(self, user, step=9, visit=None):
        self.client.force_login(user)
        res = self.client.get(reverse(
            'pasien:poli_workflow', args=[(visit or self.visit_b).pk]), {'step': step})
        self.assertEqual(res.status_code, 200)
        return res.content.decode()


class TeksBakuTest(Draf):
    def test_tanpa_angka_dan_tanpa_tanda_pisah_panjang(self):
        semua = [b.teks for b in teks.PRAOP + teks.LUKA] + list(teks.LOKASI_LUKA.values())
        for kalimat in semua:
            with self.subTest(kalimat[:40]):
                self.assertIsNone(re.search(r'[0-9–—]', kalimat))
        self.assertFalse(teks.TERTINJAU)

    def test_kode_unik_per_daftar(self):
        for daftar in (teks.PRAOP, teks.LUKA):
            kode = [b.kode for b in daftar]
            self.assertEqual(len(kode), len(set(kode)))


class PraOperasiTest(Draf):
    def test_hanya_untuk_klasifikasi_operatif(self):
        self.pengkajian()
        for klasifikasi in (None, 'KONSERVATIF'):
            with self.subTest(klasifikasi):
                if klasifikasi:
                    self.klasifikasi(klasifikasi)
                res, panggil = self.minta('praop')
                self.assertEqual(res.status_code, 409, res.content)
                self.assertIn('Langkah 8', res.json()['error'])
                panggil.assert_not_called()

    def test_butir_wajib_mengikuti_data_dan_pilihan_ai_ikut(self):
        self.pengkajian()
        self.penyerta()
        self.klasifikasi()
        res, panggil = self.minta('praop', ['MANDI'])
        self.assertEqual(res.status_code, 200, res.content)
        kode = kode_butir(res)
        for wajib in ('JADWAL_ELEKTIF', 'PUASA', 'PERSETUJUAN', 'PENGENCER', 'GULA', 'MANDI'):
            self.assertIn(wajib, kode)
        for tidak in ('JADWAL_CITO', 'PENDAMPING', 'HAMIL', 'ANAK'):
            self.assertNotIn(tidak, kode)
        wajib = {b.kode for b in teks.PRAOP if b.wajib}
        for butir in res.json()['butir']:
            self.assertIsNone(re.search(r'[0-9]', butir['teks']), butir)
            self.assertEqual(butir.get('wajib'), butir['kode'] in wajib, butir)
        self.assertNotIn('PUASA_CITO', kode)
        self.assertTrue(res.json()['perlu_tinjau'])
        self.assertEqual(self.tersimpan(), {}, 'draf tidak boleh tersimpan sebelum disetujui')
        kirim = panggil.call_args.args[0]
        self.tanpa_identitas(kirim)
        self.assertNotIn('tadi pagi', kirim)

    def test_cito_memakai_jadwal_segera(self):
        self.pengkajian()
        self.klasifikasi('OPERASI_CITO')
        res, _ = self.minta('praop')
        kode = kode_butir(res)
        self.assertIn('JADWAL_CITO', kode)
        self.assertNotIn('JADWAL_ELEKTIF', kode)
        self.assertNotIn('PENGENCER', kode)
        self.assertNotIn('PUASA', kode, 'jam mulai puasa tidak ditanyakan pada operasi segera')
        puasa = {b['kode']: b['teks'] for b in res.json()['butir']}.get('PUASA_CITO', '')
        self.assertIn('Jangan makan dan minum sampai dokter atau petugas mengizinkan', puasa)

    def test_rujukan_data_dan_data_kurang_ditampilkan(self):
        self.pengkajian()
        self.klasifikasi()
        sumber = self.minta('praop')[0].json()['sumber_data']
        self.assertIn({'langkah': 8, 'butir': 'Klasifikasi kasus: Rencana Operasi Elektif (IBS)'},
                      sumber['dipakai'])
        self.assertIn({'langkah': 3, 'butir': 'Riwayat operasi & penyakit dahulu'}, sumber['kurang'])
        self.tanpa_identitas(json.dumps(sumber, ensure_ascii=False))

    def test_jawaban_di_luar_kandidat_ditolak_seluruhnya(self):
        self.pengkajian()
        self.klasifikasi()
        # PENGENCER ada di katalog tetapi bukan kandidat: tidak ada obat pengencer tercatat.
        for pilih in (['MANDI', 'PENGENCER'], ['KARANGAN'], [], [{'kode': 'MANDI'}]):
            with self.subTest(pilih=pilih):
                res, _ = self.minta('praop', pilih)
                self.assertEqual(res.status_code, 409)
                self.assertNotIn('butir', res.json())
        with self.jawab(butir='MANDI'):
            res = self.saran_rute(self.dpjp_b, 'praop')
        self.assertEqual(res.status_code, 409)
        self.assertFalse(AuditLog.objects.filter(model_name='POLI_AI').exists())


class PerawatanLukaTest(Draf):
    def test_menyesuaikan_lokasi_dan_penyakit_penyerta(self):
        self.pengkajian()
        self.penyerta()
        res, panggil = self.minta('luka', ['JAHITAN'], lokasi='PERUT')
        self.assertEqual(res.status_code, 200, res.content)
        kode = kode_butir(res)
        for wajib in ('BERSIH_KERING', 'TANDA_BAHAYA', 'PERUT', 'DIABETES', 'PENGENCER',
                      'HIPERTENSI', 'ROKOK', 'JAHITAN'):
            self.assertIn(wajib, kode)
        for tidak in ('PERIANAL', 'TUNGKAI_KAKI', 'ANAK', 'LANSIA', 'HAMIL_MENYUSUI'):
            self.assertNotIn(tidak, kode)
        self.assertIn({'langkah': 9, 'butir': 'Lokasi luka yang dipilih: Perut'},
                      res.json()['sumber_data']['dipakai'])
        self.tanpa_identitas(panggil.call_args.args[0])

    def test_menyesuaikan_kelompok_usia(self):
        self.pengkajian()
        hari = timezone.localdate()
        for tahun, ada, tidak in ((8, 'ANAK', 'LANSIA'), (70, 'LANSIA', 'ANAK')):
            with self.subTest(tahun=tahun):
                Pasien.objects.filter(pk=self.patient_b.pk).update(
                    tanggal_lahir=hari.replace(year=hari.year - tahun, day=1))
                kode = kode_butir(self.minta('luka', ['JAHITAN'])[0])
                self.assertIn(ada, kode)
                self.assertNotIn(tidak, kode)

    def test_diabetes_dari_kode_diagnosis_tercatat(self):
        self.pengkajian()
        master = MasterIcd10.objects.create(kode='E11.9', nama='Diabetes melitus tipe dua')
        DiagnosisKunjungan.objects.create(
            kunjungan=self.visit_b, icd10=master, kode='E11.9', nama='Budi punya gula',
            mode='MASTER', ranah='MEDIS', updated_by=self.dpjp_b)
        res, panggil = self.minta('luka', ['JAHITAN'])
        self.assertIn('DIABETES', kode_butir(res))
        self.assertNotIn('Budi', panggil.call_args.args[0])
        self.assertIn({'langkah': 8, 'butir': 'Diagnosis tercatat: E11.9 Diabetes melitus tipe dua'},
                      res.json()['sumber_data']['dipakai'])

    def test_lokasi_kosong_disebut_kurang_dan_lokasi_asing_ditolak(self):
        self.pengkajian()
        res, _ = self.minta('luka', ['JAHITAN'])
        self.assertIn({'langkah': 9, 'butir': 'Lokasi luka belum dipilih'},
                      res.json()['sumber_data']['kurang'])
        self.assertNotIn('PERUT', kode_butir(res))
        res, panggil = self.minta('luka', ['JAHITAN'], lokasi='rumah Budi')
        self.assertEqual(res.status_code, 409)
        panggil.assert_not_called()

    def test_tanpa_data_pengkajian_ditolak(self):
        res, panggil = self.minta('luka', ['JAHITAN'])
        self.assertEqual(res.status_code, 409)
        panggil.assert_not_called()


    def kalimat(self, **data):
        res = self.minta('luka', ['JAHITAN'], **data)[0]
        return {b['kode']: b['teks'] for b in res.json()['butir']}

    def test_tungkai_tidak_disuruh_meninggikan_bila_perfusi_buruk(self):
        self.pengkajian()
        baik = ' '.join(self.kalimat(lokasi='TUNGKAI_KAKI').values()).lower()
        self.assertIn('tinggikan kaki saat istirahat hanya bila dokter menganjurkannya', baik)
        self.ubah(6, perfusi_bedah='BURUK')
        buruk = self.kalimat(lokasi='TUNGKAI_KAKI')
        self.assertNotIn('tinggikan', ' '.join(buruk.values()).lower())
        self.assertIn('Luka di tungkai atau kaki', ' '.join(buruk.values()))

    def test_lengan_tidak_disuruh_meninggikan_bila_perfusi_buruk(self):
        self.pengkajian()
        baik = self.kalimat(lokasi='LENGAN_TANGAN')['LENGAN_TANGAN']
        self.assertIn('hanya bila dokter menganjurkannya', baik)
        self.ubah(6, perfusi_bedah='BURUK')
        buruk = ' '.join(self.kalimat(lokasi='LENGAN_TANGAN').values())
        self.assertNotIn('tinggikan', buruk.lower())
        self.assertIn('Luka di lengan atau tangan', buruk)

    def test_pengencer_darah_tidak_menyiratkan_obat_dihentikan(self):
        self.pengkajian()
        self.penyerta()
        self.klasifikasi('KONSERVATIF')
        kalimat = self.kalimat()['PENGENCER']
        self.assertIn('jangan menghentikan sendiri', kalimat)
        self.assertIn('instruksi dokter', kalimat)
        self.assertNotIn('dilanjutkan', kalimat)

    def test_anjuran_umum_tidak_bertentangan_dengan_anjuran_lokasi(self):
        self.pengkajian()
        self.assertIn('kecuali saat dibersihkan atau direndam',
                      self.kalimat(lokasi='PERIANAL')['BERSIH_KERING'])
        dada = self.kalimat(lokasi='DADA_PAYUDARA')['DADA_PAYUDARA']
        self.assertIn('gerakkan lengan sesuai instruksi dokter', dada)
        self.assertNotIn('batasi', dada)


class RingkasanSoapTest(Draf):
    def minta_soap(self, pilih, **kw):
        return self.minta('soap', pilih, **kw)

    def test_disusun_dari_data_terkode_tanpa_teks_bebas(self):
        self.pengkajian()
        self.klasifikasi()
        self.simpan(9, {'rencana_tindak_lanjut_bedah': 'ELEKTIF_BOOKING_IBS',
                        'cppt_ringkas': 'Budi minta operasi'})
        res, panggil = self.minta_soap(['S1'])
        self.assertEqual(res.status_code, 200, res.content)
        soap = res.json()['soap']
        self.assertEqual(set(soap), {'subjektif', 'objektif', 'asesmen', 'plan'})
        self.assertIn('Keluhan utama: Benjolan / Massa (Tumor)', soap['subjektif'])
        self.assertIn('Nadi: 88', soap['objektif'])
        self.assertIn('Status lokalis: inspeksi (Look): Tampak Massa / Benjolan', soap['objektif'])
        self.assertIn('Hernia Inguinalis', soap['asesmen'])
        self.assertIn('Rencana Operasi Elektif (IBS)', soap['asesmen'])
        self.assertIn('Penjadwalan Operasi Elektif (Booking IBS)', soap['plan'])
        self.tanpa_identitas(json.dumps(soap, ensure_ascii=False))
        self.tanpa_identitas(panggil.call_args.args[0])
        self.assertNotIn('ticket', res.json(), 'SOAP disimpan lewat CPPT, bukan rute draf')

    def test_pilihan_ai_menambah_butir_tidak_wajib(self):
        self.pengkajian()
        res, panggil = self.minta_soap(['S1'])
        kandidat = json.loads(panggil.call_args.args[0].split('Konteks: ', 1)[1])['kandidat']
        gejala = next(k['id'] for k in kandidat if k['teks'].startswith('Gejala penyerta'))
        self.assertNotIn('Gejala penyerta', res.json()['soap']['subjektif'])
        res, _ = self.minta_soap([gejala])
        self.assertIn('Gejala penyerta', res.json()['soap']['subjektif'])

    def test_data_kurang_disebut_dan_kode_asing_ditolak(self):
        self.pengkajian()
        res, _ = self.minta_soap(['S1'])
        self.assertIn({'langkah': 8, 'butir': 'Diagnosis medis'}, res.json()['sumber_data']['kurang'])
        self.assertEqual(res.json()['soap']['asesmen'], '')
        self.assertEqual(self.minta_soap(['Z9'])[0].status_code, 409)


    def test_data_keselamatan_selalu_masuk_walau_tidak_dipilih_ai(self):
        self.pengkajian()
        self.ubah(2, red_flag_bedah='PERDARAHAN_AKTIF')
        self.ubah(3, antikoagulan_status='ADA_PATUH', obat_pengencer=['ASPIRIN'],
                  obat_pengencer_terakhir='kemarin')
        self.ubah(6, klasifikasi_luka='KOTOR_INFEKSI', perfusi_bedah='BURUK')
        _, panggil = self.minta_soap(['Z9'])
        kandidat = json.loads(panggil.call_args.args[0].split('Konteks: ', 1)[1])['kandidat']
        lain = next(k['id'] for k in kandidat if k['teks'].startswith('Gejala penyerta'))
        soap = self.minta_soap([lain])[0].json()['soap']
        semua = soap['subjektif'] + soap['objektif']
        for bagian in ('Perdarahan Aktif', 'Ada & Patuh', 'Kotor (Infeksi)', 'Akral Dingin'):
            self.assertIn(bagian, semua)


class KewenanganTest(Draf):
    def setUp(self):
        super().setUp()
        self.pengkajian()
        self.klasifikasi()

    def test_ai_mati_tidak_memanggil_penyedia(self):
        self.ai(False)
        for jenis in ('praop', 'luka', 'soap'):
            with self.subTest(jenis):
                res, panggil = self.minta(jenis)
                self.assertEqual(res.status_code, 409)
                self.assertEqual(res.json()['error'], ai_bedah_draf.PESAN_NONAKTIF)
                panggil.assert_not_called()

    def test_hanya_dpjp_dan_perawat(self):
        for jenis in ('praop', 'luka', 'soap'):
            for user, status in ((self.dpjp_b, 200), (self.nurse_b, 200), (self.gizi_b, 403),
                                 (self.farmasi_b, 403), (self.kasir_b, 403), (self.nurse, 403)):
                with self.subTest(jenis=jenis, user=user.username):
                    res, panggil = self.minta(jenis, ['S1'] if jenis == 'soap' else ['JAHITAN']
                                              if jenis == 'luka' else ['MANDI'], user=user)
                    self.assertEqual(res.status_code, status, res.content)
                    if status == 403:
                        panggil.assert_not_called()

    def test_poli_jantung_tidak_punya_draf_ini(self):
        res, panggil = self.minta('praop', user=self.dpjp_user, visit=self.visit)
        self.assertEqual(res.status_code, 404)
        panggil.assert_not_called()


class SetujuiTest(Draf):
    def setUp(self):
        super().setUp()
        self.pengkajian()
        self.klasifikasi()
        self.nurse_b.first_name = 'Ners Peninjau'
        self.nurse_b.save()
        self.hasil = self.minta('praop', ['MANDI'], user=self.nurse_b)[0].json()
        self.tiket = self.hasil['ticket']

    def test_menyimpan_butir_terpilih_penyetuju_dan_sumber(self):
        sebelum = self.workflow()
        sebelum.signatures = {'MEDIS': {'content_digest': 'x'}}
        sebelum.save(update_fields=['signatures'])
        dipilih = self.pilihan(self.hasil, 'MANDI')
        res = self.setujui('praop', self.tiket, dipilih, user=self.nurse_b)
        self.assertEqual(res.status_code, 200, res.content)
        baris = self.tersimpan()['praop']
        self.assertEqual(baris['butir'], dipilih)
        self.assertEqual(baris['teks'], [b['teks'] for b in self.hasil['butir']
                                         if b['kode'] in dipilih])
        self.assertEqual((baris['sumber'], baris['disetujui_oleh'], baris['disetujui_nama']),
                         ('AI', self.nurse_b.pk, 'Ners Peninjau'))
        self.assertTrue(baris['disetujui_pada'])
        self.assertEqual(res.json()['draf']['disetujui_nama'], 'Ners Peninjau')
        sesudah = self.workflow()
        self.assertEqual(sesudah.version, sebelum.version, 'formulir yang terbuka tidak basi')
        self.assertEqual(sesudah.signatures, {}, 'isi berubah, tanda tangan diulang')
        self.assertTrue(AuditLog.objects.filter(
            model_name='POLI_AI', user=self.nurse_b, object_repr__contains='disetujui').exists())

    def setujui_praop(self):
        res = self.setujui('praop', self.tiket, self.pilihan(self.hasil), user=self.nurse_b)
        self.assertEqual(res.status_code, 200, res.content)

    def test_simpan_langkah_9_mempertahankan_draf(self):
        self.setujui_praop()
        self.simpan(9, {'cppt_ringkas': 'Edukasi.'})
        self.assertEqual(self.tersimpan()['praop']['butir'], self.pilihan(self.hasil))

    def test_tiket_harus_cocok_akun_kunjungan_jenis_dan_butir(self):
        lain = self.visit_bedah('QA-BDH-9')
        save_step(lain.pk, self.nurse_b, 2, {'alur_awal_bedah': 'LANJUT_POLI'}, 0,
                  service_line='RAJAL_BEDAH')
        sah = self.pilihan(self.hasil)
        baru, pilih = 'Minta draf baru', 'Pilih minimal satu butir'
        for nama, pesan, kwargs in (
                ('akun lain', baru, {'user': self.dpjp_b}),
                ('kunjungan lain', baru, {'user': self.nurse_b, 'visit': lain}),
                ('jenis lain', baru, {'user': self.nurse_b, 'jenis': 'luka'}),
                ('tiket rusak', baru, {'user': self.nurse_b, 'tiket': self.tiket + 'x'}),
                ('butir di luar draf', pilih, {'user': self.nurse_b, 'butir': sah + ['PENGENCER']}),
                ('butir kosong', pilih, {'user': self.nurse_b, 'butir': []}),
                ('butir bukan kode', pilih, {'user': self.nurse_b, 'butir': [{'kode': 'PUASA'}]}),
                ('butir wajib dibuang', 'Butir wajib tidak dapat dihapus',
                 {'user': self.nurse_b, 'butir': [k for k in sah if k != 'PERSETUJUAN']})):
            with self.subTest(nama):
                res = self.setujui(kwargs.get('jenis', 'praop'), kwargs.get('tiket', self.tiket),
                                   kwargs.get('butir', sah), user=kwargs['user'],
                                   visit=kwargs.get('visit'))
                self.assertEqual(res.status_code, 400, res.content)
                self.assertIn(pesan, self.pesan(res))
        self.assertEqual(self.tersimpan(), {})

    def test_ai_mati_peran_lain_dan_final_ditolak(self):
        sah = self.pilihan(self.hasil)
        self.assertEqual(self.setujui('praop', self.tiket, sah, user=self.gizi_b).status_code, 403)
        self.ai(False)
        res = self.setujui('praop', self.tiket, sah, user=self.nurse_b)
        self.assertEqual(res.status_code, 400)
        self.assertEqual(self.pesan(res), ai_bedah_draf.PESAN_NONAKTIF)
        self.ai()
        wf = self.workflow()
        wf.status = 'FINAL'
        wf.save(update_fields=['status'])
        res = self.setujui('praop', self.tiket, sah, user=self.nurse_b)
        self.assertEqual(res.status_code, 409)
        self.assertIn('sudah final', res.json()['error'])
        self.assertEqual(self.tersimpan(), {})

    def test_hapus_dari_brosur(self):
        self.setujui_praop()
        isi = {'jenis': 'praop', 'hapus': True}
        self.assertEqual(self.kirim('poli_draf_bedah_simpan', self.gizi_b, isi).status_code, 403)
        self.ai(False)
        res = self.kirim('poli_draf_bedah_simpan', self.dpjp_b, isi)
        self.assertEqual(res.status_code, 200, res.content)
        self.assertEqual(self.tersimpan(), {})

    def test_cetak_dan_pdf_memuat_draf_yang_disetujui_saja(self):
        url = reverse('pasien:poli_edukasi_cetak', args=[self.visit_b.pk])
        self.client.force_login(self.nurse_b)
        self.assertNotContains(self.client.get(url), 'Bantuan AI')
        self.setujui_praop()
        luka = self.minta('luka', ['JAHITAN'], user=self.nurse_b, lokasi='PERUT')[0].json()
        self.setujui('luka', luka['ticket'], self.pilihan(luka), user=self.nurse_b)
        isi = self.client.get(url).content.decode()
        puasa = next(b.teks for b in teks.PRAOP if b.kode == 'PUASA')
        perut = next(b.teks for b in teks.LUKA if b.kode == 'PERUT')
        for bagian in (puasa, perut, 'Lokasi luka: Perut', 'Sumber: Bantuan AI',
                       'Disetujui: Ners Peninjau', 'perlu ditinjau klinisi'):
            self.assertIn(bagian, isi)
        pdf = ' '.join(' '.join(h.extract_text() or '' for h in PdfReader(
            BytesIO(generate_edukasi_kardio_pdf(self.visit_b.pk))).pages).split())
        for bagian in (puasa[:40], perut[:40], 'Bantuan AI', 'Ners Peninjau'):
            self.assertIn(bagian, pdf)

    def test_persiapan_operasi_tidak_tercetak_bila_klasifikasi_tidak_lagi_operatif(self):
        self.setujui_praop()
        self.klasifikasi('KONSERVATIF')
        self.assertEqual(self.tercetak(), [])

    def test_jadwal_elektif_tidak_tercetak_setelah_menjadi_cito(self):
        self.setujui_praop()
        self.assertNotIn('Tidak ikut tercetak', self.halaman(self.nurse_b))
        self.klasifikasi('OPERASI_CITO')
        self.assertEqual(self.tercetak(), [])
        self.assertIn('Tidak ikut tercetak', self.halaman(self.nurse_b))

    def test_tiket_lama_ditolak_bila_klasifikasi_berubah(self):
        self.klasifikasi('OPERASI_CITO')
        res = self.setujui('praop', self.tiket, self.pilihan(self.hasil), user=self.nurse_b)
        self.assertEqual(res.status_code, 400, res.content)
        self.assertIn('Minta draf baru', self.pesan(res))
        self.assertEqual(self.tersimpan(), {})

    def test_butir_wajib_baru_membuat_teks_lama_tidak_tercetak(self):
        for nama, isian in (
                ('diabetes', {'riwayat_operasi': ['DM']}),
                ('pengencer darah', {'antikoagulan_status': 'ADA_PATUH',
                                     'obat_pengencer': ['ASPIRIN'],
                                     'obat_pengencer_terakhir': 'kemarin'})):
            with self.subTest(nama):
                luka = self.minta('luka', ['JAHITAN'], user=self.nurse_b, lokasi='PERUT')[0].json()
                praop = self.minta('praop', ['MANDI'], user=self.nurse_b)[0].json()
                for jenis, hasil in (('luka', luka), ('praop', praop)):
                    self.setujui(jenis, hasil['ticket'], self.pilihan(hasil), user=self.nurse_b)
                self.assertEqual(self.tercetak(), ['praop', 'luka'])
                self.ubah(3, **isian)
                self.assertEqual(self.tercetak(), [])
                halaman = self.halaman(self.nurse_b)
                self.assertEqual(halaman.count('Tidak ikut tercetak: data pasien'), 2)
                res = self.setujui('luka', luka['ticket'], self.pilihan(luka), user=self.nurse_b)
                self.assertEqual(res.status_code, 400, res.content)
                self.assertIn('Minta draf baru', self.pesan(res))


class PanelTest(Draf):
    def panel(self, user):
        return Pohon(self.halaman(user)).akar.satu('data-poli-support')

    def test_tombol_untuk_dpjp_dan_perawat_dengan_label_lokasi(self):
        self.pengkajian()
        for user in (self.dpjp_b, self.nurse_b):
            with self.subTest(user.username):
                panel = self.panel(user)
                for jenis in ('praop', 'luka', 'soap'):
                    blok = panel.satu('data-poli-draf', jenis)
                    self.assertNotIn('disabled', blok.satu('data-draf-minta').attrs)
                pilih = panel.satu('data-draf-lokasi')
                self.assertEqual(
                    [o.attrs['value'] for o in pilih.semua(tag='option')], ['', *teks.LOKASI_LUKA])
                self.assertIsNotNone(panel.satu('for', pilih.attrs['id']))
                lama = panel.satu('data-poli-ai', 'brosur')
                self.assertIsNotNone(lama, 'penjelasan topik edukasi tetap ada')
                self.assertIn('topik edukasi', lama.satu('data-poli-ai-tombol').teks())
                for jenis in ('praop', 'luka'):
                    blok = panel.satu('data-poli-draf', jenis)
                    self.assertIn('untuk brosur', blok.satu('data-draf-minta').teks())

    def test_peran_lain_tanpa_tombol_tetapi_membaca_draf_tersimpan(self):
        self.pengkajian()
        luka = self.minta('luka', ['JAHITAN'])[0].json()
        res = self.setujui('luka', luka['ticket'], self.pilihan(luka, 'JAHITAN'))
        self.assertEqual(res.status_code, 200, res.content)
        panel = self.panel(self.gizi_b)
        self.assertIsNotNone(panel.satu('data-poli-ai', 'brosur'))
        self.assertIsNone(panel.satu('data-draf-minta'))
        self.assertIsNone(panel.satu('data-draf-hapus'))
        blok = panel.satu('data-poli-draf', 'luka')
        self.assertIn('Jangan melepas jahitan', blok.teks())
        self.assertIn('Sumber: Bantuan AI', blok.teks())
        self.assertIsNotNone(self.panel(self.dpjp_b).satu('data-draf-hapus'))

    def test_ai_mati_tombol_nonaktif_dengan_sebab(self):
        self.pengkajian()
        self.ai(False)
        panel = self.panel(self.dpjp_b)
        for jenis in ('praop', 'luka', 'soap'):
            blok = panel.satu('data-poli-draf', jenis)
            self.assertIn('disabled', blok.satu('data-draf-minta').attrs)
            self.assertIn('belum diaktifkan administrator', blok.teks())


@override_settings(POLI_BEDAH_WORKFLOW_ENABLED=True, STORAGES=TEST_STORAGES)
class SimpanDalamTransaksiTest(TransactionTestCase):
    def test_rute_simpan_draf_berjalan_dengan_penguncian_ketat(self):
        SystemConfig._solo_cache = None
        unit = UnitKerja.objects.get_or_create(
            code='POLI-BEDAH', defaults={'name': 'Poliklinik Spesialis Bedah', 'level': 3})[0]
        dpjp = PoliFixture._account('dpjp_draf', 'DOKTER_SPESIALIS', unit)
        pengesah = PoliFixture._account('pengesah_draf', 'PEREKAM_MEDIS', unit)
        pasien = Pasien.objects.create(
            no_rm='QA-DRAF', nama_lengkap='Pasien Uji Draf', tanggal_lahir='1980-02-02',
            jenis_kelamin='L')
        visit = KunjunganPasien.objects.create(
            pasien=pasien, no_kunjungan='QA-DRAF-1', jenis_kunjungan='RAJAL',
            tanggal_masuk=timezone.now(), unit_kerja=unit, poliklinik='POLI_BEDAH')
        hari = timezone.localdate()
        PenugasanDpjpEpisode.objects.create(
            visit=visit, doctor=dpjp, unit=unit, assignment_type='PRIMARY', valid_from=hari,
            valid_until=hari + timezone.timedelta(days=30), is_active=True,
            source_version='TEST-DRAF-1', assigned_by=pengesah)
        self.client.force_login(dpjp)
        with penguncian_ketat():
            res = self.client.post(
                reverse('pasien:poli_draf_bedah_simpan', args=[visit.pk]),
                json.dumps({'jenis': 'luka', 'hapus': True}), content_type='application/json')
        self.assertEqual(res.status_code, 200, res.content)
