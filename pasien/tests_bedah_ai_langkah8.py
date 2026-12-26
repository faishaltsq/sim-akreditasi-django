"""Bantuan AI Langkah 8 Poli Bedah: konteks tanpa identitas, saran, tiket, dan metode input.

Penyedia AI selalu ditiru; tidak ada panggilan jaringan.
"""
import json
import time
from unittest import mock
from uuid import uuid4

from django.core.exceptions import PermissionDenied
from django.urls import reverse

from akreditasi.models import AuditLog
from akreditasi.system_models import SystemConfig
from klinis.models import MasterIcd10, Pemetaan3S, SdkiDiagnosis, SikiIntervensi, SlkiLuaran
from klinis.services import ai_poli
from pasien.models import AsuhanPpa, IgdAssessmentWorkflow
from pasien.services import asuhan_ppa
from pasien.services.igd_assessment_workflow import WorkflowValidation, save_step
from pasien.tests_bedah_asuhan_ppa import data_perawat
from pasien.tests_bedah_langkah8_ui import Layar, Pohon

PATH = 'klinis.services.ai_poli._call_deepseek'
#: Potongan teks bebas yang diketik pada Langkah 3 sampai 7; tidak boleh keluar.
TEKS_BEBAS = ('budi', 'sejak kemarin', 'menyebar ke paha', 'benang hitam', 'kamar sebelah')


class Dasar(Layar):
    def ai(self, hidup=True):
        cfg = SystemConfig.get_solo()
        cfg.ai_enabled = cfg.ai_enable_poli = hidup
        cfg.save()

    def pengkajian(self):
        for langkah, isi in (
            (2, {'alur_awal_bedah': 'LANJUT_POLI', 'mekanisme_keluhan': 'SPONTAN'}),
            (3, {'keluhan_utama_bedah': 'BENJOLAN_MASSA', 'alergi_status_bedah': 'TIDAK_ADA',
                 'keluhan_utama': 'Budi Santoso benjolan', 'anamnesis_rps': 'Nyeri sejak kemarin',
                 'gejala_penyerta_bedah': ['MUAL_MUNTAH', 'DEMAM']}),
            (4, {'ttv_sistole': 120, 'ttv_diastole': 80, 'ttv_nadi': 88, 'ttv_suhu': 37.2,
                 'ttv_skala_nyeri': 6, 'nyeri_r': 'menyebar ke paha'}),
            (5, {'risiko_jatuh_bedah': 'RENDAH', 'kondisi_psikologis_bedah': 'CEMAS_RINGAN_SEDANG'}),
            (6, {'lokalis_look': 'MASSA', 'generalis_catatan': 'tampak benang hitam'}),
            (7, {'status_radiologi_bedah': 'SELESAI_TERBACA',
                 'interpretasi_radiologi_bedah': 'MASSA', 'penunjang_catatan': 'kamar sebelah'}),
        ):
            self.simpan(langkah, isi, self.nurse_b)

    def jawab(self, **isi):
        return mock.patch(PATH, return_value={'success': True, 'data': isi})

    def tanpa_identitas(self, teks):
        teks = teks.lower()
        pasien = self.visit_b.pasien
        for rahasia in (pasien.nama_lengkap, pasien.no_rm, str(pasien.tanggal_lahir), '1980',
                        self.visit_b.no_kunjungan, *TEKS_BEBAS):
            self.assertNotIn(rahasia.lower(), teks)

    def saran_rute(self, user, jenis, visit=None):
        self.client.force_login(user)
        return self.client.post(
            reverse('pasien:poli_ai_saran', args=[(visit or self.visit_b).pk, jenis]))


class KonteksBedahTest(Dasar):
    def test_konteks_hanya_umur_kelamin_istilah_terkode_dan_angka_vital(self):
        self.pengkajian()
        konteks = ai_poli.konteks_bedah(self.visit_b, self.workflow())
        self.assertEqual(set(konteks), {'age_band', 'sex', 'istilah_terstruktur', 'vitals'})
        self.assertEqual((konteks['age_band'], konteks['sex']), ('adult', 'L'))
        self.assertEqual(konteks['vitals'], {
            'ttv_sistole': 120, 'ttv_diastole': 80, 'ttv_nadi': 88, 'ttv_suhu': 37.2,
            'ttv_skala_nyeri': 6})
        for istilah in ('Keluhan utama: Benjolan / Massa (Tumor)',
                        'Gejala penyerta saluran cerna / sistemik: Demam / Menggigil',
                        'Status lokalis: inspeksi (Look): Tampak Massa / Benjolan',
                        'Interpretasi klinis radiologi: Massa / Tumor Padat atau Kistik'):
            self.assertIn(istilah, konteks['istilah_terstruktur'])
        self.tanpa_identitas(json.dumps(konteks, ensure_ascii=False))

    def test_nilai_di_luar_pilihan_tidak_ikut(self):
        self.pengkajian()
        wf = self.workflow()
        wf.draft_payload['3']['keluhan_utama_bedah'] = 'Budi Santoso'
        wf.draft_payload['3']['gejala_penyerta_bedah'] = ['kamar sebelah', {'x': 1}, 'DEMAM']
        wf.draft_payload['4']['ttv_nadi'] = 'sejak kemarin'
        konteks = ai_poli.konteks_bedah(self.visit_b, wf)
        self.assertNotIn('ttv_nadi', konteks['vitals'])
        self.tanpa_identitas(json.dumps(konteks, ensure_ascii=False))
        self.assertIn('Gejala penyerta saluran cerna / sistemik: Demam / Menggigil',
                      konteks['istilah_terstruktur'])

    def test_sumber_data_menyebut_yang_dipakai_dan_yang_kurang(self):
        self.pengkajian()
        hasil = ai_poli.sumber_data(self.visit_b, self.workflow())
        self.assertEqual(set(hasil), {'dipakai', 'kurang'})
        for butir in ((1, 'Jenis kelamin: Laki-laki'),
                      (3, 'Keluhan utama: Benjolan / Massa (Tumor)'), (4, 'Nadi: 88'),
                      (7, 'Interpretasi klinis radiologi: Massa / Tumor Padat atau Kistik')):
            self.assertIn({'langkah': butir[0], 'butir': butir[1]}, hasil['dipakai'])
        for langkah, butir in ((4, 'Laju napas'), (4, 'SpO2'), (5, 'Skrining gizi awal (MST)'),
                               (6, 'Keadaan umum & kesadaran')):
            self.assertIn({'langkah': langkah, 'butir': butir}, hasil['kurang'])
        self.assertNotIn({'langkah': 4, 'butir': 'Nadi'}, hasil['kurang'])
        self.assertNotIn(7, [b['langkah'] for b in hasil['kurang']])
        self.tanpa_identitas(json.dumps(hasil, ensure_ascii=False))

    def test_sumber_data_tanpa_pengkajian_menyebut_semua_yang_kurang(self):
        hasil = ai_poli.sumber_data(self.visit_b, None)
        self.assertEqual({b['langkah'] for b in hasil['dipakai']}, {1})
        self.assertEqual({b['langkah'] for b in hasil['kurang']}, {3, 4, 5, 6, 7})


class SaranDiagnosisBedahTest(Dasar):
    def setUp(self):
        super().setUp()
        # Puluhan kode C50 mendahului K menurut abjad; kandidat tetap harus memuat semua kelompok.
        MasterIcd10.objects.bulk_create(
            [MasterIcd10(kode=f'C50.{i}', nama=f'Neoplasma payudara {i}') for i in range(40)]
            + [MasterIcd10(kode=kode, nama=nama) for kode, nama in (
                ('K35.8', 'Apendisitis akut'), ('K40.9', 'Hernia inguinalis'),
                ('L03.9', 'Selulitis'), ('A00.0', 'Kolera'))])

    def minta(self, kode='K40.9'):
        with self.jawab(medical=[{'kode': kode, 'alasan': 'Sesuai temuan.'}]) as panggil:
            hasil = ai_poli.saran_diagnosis(self.visit_b, self.workflow(), self.dpjp_b)
        return hasil, panggil

    def kandidat(self, panggil):
        kirim = panggil.call_args.args[0]
        return [r['kode'] for r in json.loads(kirim.split('Konteks: ', 1)[1])['candidate_medical']]

    def test_memakai_konteks_bedah_dan_menyertakan_rujukan_data(self):
        self.ai()
        self.pengkajian()
        hasil, panggil = self.minta()
        self.assertTrue(hasil['success'], hasil)
        self.assertEqual(hasil['saran'][0]['kode'], 'K40.9')
        kirim = panggil.call_args.args[0]
        self.assertIn('Keluhan utama: Benjolan / Massa (Tumor)', kirim)
        self.tanpa_identitas(kirim)
        self.assertEqual(hasil['sumber_data'],
                         ai_poli.sumber_data(self.visit_b, self.workflow()))
        kode = self.kandidat(panggil)
        self.assertEqual(len(kode), 30)
        self.assertTrue({'K35.8', 'K40.9', 'L03.9'} <= set(kode), kode)
        self.assertNotIn('A00.0', kode)

    def test_kelompok_yang_sudah_dipilih_didahulukan(self):
        self.ai()
        self.simpan(8, {'diagnosis_utama_bedah': 'APENDISITIS',
                        'lateralitas_diagnosis': 'TIDAK_BERLAKU',
                        'status_kepastian_diagnosis': 'DIAGNOSIS_KERJA'})
        _, panggil = self.minta('K35.8')
        self.assertEqual(self.kandidat(panggil)[0], 'K35.8')

    def test_ai_mati_tidak_ada_panggilan_keluar(self):
        self.pengkajian()
        with mock.patch(PATH) as panggil:
            hasil = ai_poli.saran_diagnosis(self.visit_b, self.workflow(), self.dpjp_b)
        self.assertEqual(hasil, {'success': False, 'error': ai_poli.PESAN_NONAKTIF})
        panggil.assert_not_called()


class SaranKeperawatanTest(Dasar):
    def setUp(self):
        super().setUp()
        sdki = SdkiDiagnosis.objects.create(kode='D.0142', nama='Risiko Infeksi')
        slki = SlkiLuaran.objects.create(kode='L.14137', nama='Tingkat Infeksi')
        siki = SikiIntervensi.objects.create(kode='I.14539', nama='Pencegahan Infeksi')
        Pemetaan3S.objects.create(sdki=sdki, slki=slki, siki=siki)

    BARIS = {'sdki': 'D.0077', 'slki': 'L.08066', 'siki': ['I.08238', 'I.08243']}

    def minta(self, *baris, user=None):
        with self.jawab(keperawatan=list(baris) or [self.BARIS]) as panggil:
            hasil = ai_poli.saran_keperawatan(
                self.visit_b, self.workflow(), user or self.nurse_b)
        return hasil, panggil

    def test_saran_bernama_dari_master_bertiket_dan_tidak_menyimpan(self):
        self.ai()
        self.pengkajian()
        versi = self.workflow().version
        hasil, panggil = self.minta()
        self.assertTrue(hasil['success'], hasil)
        self.assertEqual(hasil['saran'], [{
            'sdki': {'kode': 'D.0077', 'nama': 'Nyeri Akut'},
            'slki': {'kode': 'L.08066', 'nama': 'Tingkat Nyeri'},
            'siki': [{'kode': 'I.08238', 'nama': 'Manajemen Nyeri'},
                     {'kode': 'I.08243', 'nama': 'Pemberian Analgesik'}]}])
        self.assertTrue(hasil['ticket'])
        self.assertTrue(hasil['sumber_data']['dipakai'])
        kirim = panggil.call_args.args[0]
        self.assertIn('D.0142', kirim)
        self.tanpa_identitas(kirim)
        self.assertEqual(AsuhanPpa.objects.count(), 0)
        self.assertEqual(self.workflow().version, versi)
        self.assertTrue(AuditLog.objects.filter(model_name='POLI_AI', user=self.nurse_b).exists())

    def test_satu_kode_di_luar_kandidat_menggagalkan_seluruh_jawaban(self):
        self.ai()
        baik = self.BARIS
        for nama, daftar in (
            ('diagnosis asing', [baik, {**baik, 'sdki': 'D.9999'}]),
            ('luaran milik diagnosis lain', [{**baik, 'slki': 'L.14137'}]),
            ('intervensi milik diagnosis lain', [{**baik, 'siki': ['I.08238', 'I.14539']}]),
            ('tanpa intervensi', [{**baik, 'siki': []}]),
            ('intervensi bukan daftar', [{**baik, 'siki': 'I.08238'}]),
            ('lebih dari tiga', [baik] * 4),
            ('kosong', []),
            ('bukan objek', ['D.0077']),
        ):
            with self.subTest(nama), self.jawab(keperawatan=daftar):
                hasil = ai_poli.saran_keperawatan(self.visit_b, self.workflow(), self.nurse_b)
                self.assertEqual(hasil, {'success': False, 'error': ai_poli.PESAN_GAGAL})

    def test_hanya_pengisi_asuhan_keperawatan(self):
        self.ai()
        for user in (self.gizi_b, self.farmasi_b, self.kasir_b, self.nurse):
            with self.subTest(user.username), mock.patch(PATH) as panggil:
                with self.assertRaises(PermissionDenied):
                    ai_poli.saran_keperawatan(self.visit_b, self.workflow(), user)
                panggil.assert_not_called()
        self.assertEqual(self.saran_rute(self.gizi_b, 'keperawatan').status_code, 403)
        for user in (self.nurse_b, self.bidan_b, self.dpjp_b):
            with self.subTest(user.username):
                self.assertTrue(self.minta(user=user)[0]['success'])

    def test_ai_mati_tidak_ada_panggilan_keluar(self):
        with mock.patch(PATH) as panggil:
            res = self.saran_rute(self.nurse_b, 'keperawatan')
        self.assertEqual(res.status_code, 409)
        self.assertEqual(res.json(), {'success': False, 'error': ai_poli.PESAN_NONAKTIF})
        panggil.assert_not_called()

    def test_pemetaan_kosong_tidak_memanggil(self):
        self.ai()
        Pemetaan3S.objects.all().delete()
        with mock.patch(PATH) as panggil:
            hasil = ai_poli.saran_keperawatan(self.visit_b, self.workflow(), self.nurse_b)
        self.assertFalse(hasil['success'])
        self.assertIn('Pemetaan 3S', hasil['error'])
        panggil.assert_not_called()


class SimpanDariSaranTest(Dasar):
    def setUp(self):
        super().setUp()
        self.ai()

    def tiket(self, user=None, visit=None):
        with self.jawab(keperawatan=[{'sdki': 'D.0077', 'slki': 'L.08066', 'siki': ['I.08238']}]):
            hasil = ai_poli.saran_keperawatan(
                visit or self.visit_b, None, user or self.nurse_b)
        return hasil['ticket']

    def data_ai(self, tiket=None, **lain):
        return {**data_perawat(), 'sumber': 'AI',
                'ai_ticket': self.tiket() if tiket is None else tiket, **lain}

    def test_simpan_mencatat_yang_menyetujui(self):
        baris = self.simpan_asuhan(data=self.data_ai())
        self.assertEqual((baris.sumber, baris.disetujui_oleh, baris.dicatat_oleh),
                         ('AI', self.nurse_b, self.nurse_b))
        self.assertEqual(asuhan_ppa.salinan(self.visit_b)[0]['disetujui_oleh'],
                         self.nurse_b.username)

    def test_tiket_pengguna_kunjungan_atau_diagnosis_lain_ditolak(self):
        lain = self.visit_bedah('QA-BDH-AI2')
        SdkiDiagnosis.objects.create(kode='D.0142', nama='Risiko Infeksi')
        kasus = {
            'pengguna lain': self.data_ai(self.tiket(user=self.dpjp_b)),
            'kunjungan lain': self.data_ai(self.tiket(visit=lain)),
            'diagnosis di luar saran': self.data_ai(kode='D.0142'),
            'tiket diubah': self.data_ai(self.tiket()[:-3] + 'xyz'),
            'tiket bukan teks': self.data_ai(['x']),
            'tanpa tiket': self.data_ai(''),
        }
        for nama, data in kasus.items():
            with self.subTest(nama):
                self.assertIn('sumber', self.galat(data=data))
        with self.subTest('profesi lain'):
            self.assertIn('sumber', self.galat('GIZI', {
                'nama': 'Asupan kurang', 'sumber': 'AI', 'ai_ticket': self.tiket(self.dpjp_b),
                'isi': {'etiologi': 'a', 'tanda_gejala': 'b'}}, user=self.dpjp_b))
        self.assertEqual(AsuhanPpa.objects.count(), 0)

    def test_tiket_berlaku_selama_formulir_diisi(self):
        data = self.data_ai()
        with mock.patch('django.core.signing.time.time', return_value=time.time() + 3.5 * 3600):
            self.assertEqual(self.simpan_asuhan(data=data).sumber, 'AI')

    def test_tiket_tidak_sah_ditolak_walau_catatannya_sudah_bersumber_ai(self):
        baris = self.simpan_asuhan(data=self.data_ai())
        basi = self.tiket(user=self.nurse2_b)
        sekarang = time.time()
        nanti = sekarang + ai_poli.UMUR_TIKET + 60
        for nama, tiket, jam in (('kedaluwarsa', basi, nanti), ('rusak', 'rusak', sekarang),
                                 ('kosong', '', sekarang)):
            data = self.data_ai(tiket)
            data['isi'] = {**data['isi'], 'target_waktu': '48 jam'}
            with self.subTest(nama), mock.patch('django.core.signing.time.time', return_value=jam):
                self.assertIn('sumber', self.galat(data=data, user=self.nurse2_b, pk=baris.pk))
        baris.refresh_from_db()
        self.assertEqual((baris.disetujui_oleh, baris.isi['target_waktu']), (self.nurse_b, '24 jam'))

    def test_tiket_kedaluwarsa_ditolak(self):
        data = self.data_ai()
        nanti = time.time() + ai_poli.UMUR_TIKET + 60
        with mock.patch('django.core.signing.time.time', return_value=nanti):
            self.assertIn('sumber', self.galat(data=data))

    def test_ai_mati_menolak_sumber_ai(self):
        data = self.data_ai()
        self.ai(False)
        self.assertIn('sumber', self.galat(data=data))

    def test_simpan_ulang_dengan_diagnosis_sama_tidak_ditolak(self):
        baris = self.simpan_asuhan(data=self.data_ai())
        self.ai(False)
        SdkiDiagnosis.objects.filter(kode='D.0077').update(nama='Nyeri Akut (revisi)')
        # Layar mengirim ulang sumber tersimpan, tanpa tiket.
        ubah = self.simpan_asuhan(data={**data_perawat(), 'sumber': 'AI', 'status': 'TERATASI'},
                                  user=self.nurse2_b, pk=baris.pk)
        self.assertEqual((ubah.sumber, ubah.status, ubah.disetujui_oleh, ubah.diubah_oleh),
                         ('AI', 'TERATASI', self.nurse_b, self.nurse2_b))

    def test_draf_baru_untuk_diagnosis_sama_disetujui_penyimpannya(self):
        baris = self.simpan_asuhan(data=self.data_ai())
        data = self.data_ai(self.tiket(user=self.nurse2_b))
        data['isi'] = {**data['isi'], 'target_waktu': '48 jam'}
        ubah = self.simpan_asuhan(data=data, user=self.nurse2_b, pk=baris.pk)
        self.assertEqual((ubah.sumber, ubah.disetujui_oleh), ('AI', self.nurse2_b))

    def test_ganti_diagnosis_tidak_membawa_persetujuan_lama(self):
        SdkiDiagnosis.objects.create(kode='D.0142', nama='Risiko Infeksi')
        baris = self.simpan_asuhan(data=self.data_ai())
        self.assertIn('sumber', self.galat(
            data={**data_perawat(), 'kode': 'D.0142', 'sumber': 'AI'}, pk=baris.pk))
        ubah = self.simpan_asuhan(data={**data_perawat(), 'kode': 'D.0142'}, pk=baris.pk)
        self.assertEqual((ubah.sumber, ubah.disetujui_oleh), ('MASTER', None))

    def test_catatan_master_yang_diisi_ulang_dari_saran_menjadi_disetujui(self):
        baris = self.simpan_asuhan()
        ubah = self.simpan_asuhan(data=self.data_ai(), pk=baris.pk)
        self.assertEqual((ubah.sumber, ubah.disetujui_oleh), ('AI', self.nurse_b))

    def test_rute_simpan_dan_cap_kartu_menyebut_penyetuju(self):
        self.nurse_b.first_name = 'Ners Penyetuju'
        self.nurse_b.save()
        res = self.simpan_rute(self.nurse_b, data=self.data_ai())
        self.assertEqual(res.status_code, 200, res.content)
        kartu = self.pohon(self.dpjp_b).satu('data-l8-butir', str(res.json()['pk']))
        self.assertIn('Sumber: Bantuan AI · Disetujui: Ners Penyetuju', kartu.teks())
        manual = self.simpan_asuhan('FISIOTERAPI')
        self.assertNotIn(
            'Disetujui', self.pohon(self.dpjp_b).satu('data-l8-butir', str(manual.pk)).teks())


class MetodeInputDanTombolTest(Dasar):
    def test_ai_mati_tombol_nonaktif_dan_tidak_ada_panggilan(self):
        with mock.patch(PATH) as panggil:
            isi = self.buka(self.dpjp_b)
        panggil.assert_not_called()
        akar = Pohon(isi).akar
        self.assertIn('Bantuan AI (belum diaktifkan administrator)', akar.teks())
        self.assertNotIn('belum tersedia)', akar.satu('data-poli-toolbar').teks())
        self.assertIsNone(akar.satu('data-poli-mode', 'AI'))
        for jenis in ('diagnosis', 'keperawatan'):
            with self.subTest(jenis):
                blok = akar.satu('data-poli-ai', jenis)
                self.assertIn('disabled', blok.satu('data-poli-ai-tombol').attrs)
                self.assertIn('belum diaktifkan administrator', blok.teks())

    def test_ai_hidup_tombol_aktif(self):
        self.ai()
        for user, blok in ((self.dpjp_b, ['diagnosis', 'keperawatan']),
                           (self.nurse_b, ['keperawatan']), (self.gizi_b, [])):
            with self.subTest(user.username):
                akar = self.pohon(user)
                self.assertNotIn('disabled', akar.satu('data-poli-mode', 'AI').attrs)
                self.assertEqual([n.attrs['data-poli-ai'] for n in akar.semua('data-poli-ai')], blok)
                for n in akar.semua('data-poli-ai'):
                    self.assertNotIn('disabled', n.satu('data-poli-ai-tombol').attrs)
        # Blok saran berada di luar formulir asuhan: mengosongkan formulir tidak menyentuhnya.
        formulir = self.pohon(self.nurse_b).satu('data-l8-form', 'PERAWAT')
        self.assertIsNone(formulir.satu('data-poli-ai'))

    def test_toolbar_langkah_9_bedah_mengikuti_aturan_yang_sama(self):
        self.client.force_login(self.dpjp_b)
        url = reverse('pasien:poli_workflow', args=[self.visit_b.pk])
        isi = self.client.get(url, {'step': 9}).content.decode()
        self.assertIn('Bantuan AI (belum diaktifkan administrator)',
                      Pohon(isi).akar.satu('data-poli-toolbar').teks())
        self.ai()
        isi = self.client.get(url, {'step': 9}).content.decode()
        self.assertIsNotNone(Pohon(isi).akar.satu('data-poli-mode', 'AI'))

    def test_mode_ai_hanya_tersimpan_saat_ai_hidup(self):
        with self.assertRaises(WorkflowValidation) as ctx:
            self.simpan(8, {'input_mode': 'AI'}, self.nurse_b)
        self.assertIn('belum diaktifkan administrator', ctx.exception.errors['input_mode'][0])
        self.ai()
        self.simpan(8, {'input_mode': 'AI'}, self.nurse_b)
        self.assertEqual(self.pohon(self.nurse_b).satu('data-l8').attrs['data-l8-mode'], 'AI')
        self.ai(False)
        # Nilai yang sudah tersimpan tidak membuat DPJP gagal menyimpan atribut medis.
        self.assertEqual(self.pohon(self.dpjp_b).satu('data-l8').attrs['data-l8-mode'], 'MASTER')
        self.simpan(8, {'input_mode': 'AI', 'lateralitas_diagnosis': 'KANAN'})
        self.assertEqual(self.workflow().draft_payload['8']['lateralitas_diagnosis'], 'KANAN')


class JalanKeluarDrafTest(Dasar):
    def diagnosis_ai(self, user, visit, kode, tiket):
        wf = IgdAssessmentWorkflow.objects.get(kunjungan=visit)
        return self.kirim('poli_workflow_action', user, {
            'operation': 'diagnosis_set', 'version': wf.version, 'request_id': str(uuid4()),
            'fields': {'changes': [{
                'op': 'upsert', 'temp_id': 'dx-ai', 'ranah': 'MEDIS', 'mode': 'AI', 'code': kode,
                'text': '', 'is_primary': False, 'ai_ticket': tiket}]},
        }, visit=visit)

    def saran_lalu_simpan(self, visit, user, poli):
        def simpan(mode):
            wf = IgdAssessmentWorkflow.objects.filter(kunjungan=visit).first()
            save_step(visit.pk, user, 8, {'input_mode': mode}, wf.version if wf else 0,
                      service_line=poli)

        simpan('MANUAL')
        with self.jawab(medical=[{'kode': 'K40.9', 'alasan': 'x'}]):
            tiket = ai_poli.saran_diagnosis(
                visit, IgdAssessmentWorkflow.objects.get(kunjungan=visit), user)['ticket']
        simpan('MASTER')
        return tiket

    def test_tiket_diagnosis_bedah_tidak_basi_oleh_simpan_langkah8(self):
        self.ai()
        for kode, nama in (('K40.9', 'Hernia inguinalis'), ('K35.8', 'Apendisitis akut')):
            MasterIcd10.objects.get_or_create(kode=kode, defaults={'nama': nama})
        # Poli Jantung tetap mengikat tiket pada versi asesmen.
        tiket = self.saran_lalu_simpan(self.visit, self.dpjp_user, 'RAJAL_JANTUNG')
        self.assertEqual(
            self.diagnosis_ai(self.dpjp_user, self.visit, 'K40.9', tiket).status_code, 400)
        tiket = self.saran_lalu_simpan(self.visit_b, self.dpjp_b, 'RAJAL_BEDAH')
        self.assertEqual(self.diagnosis_ai(self.dpjp_b, self.visit_b, 'K35.8', tiket).status_code, 400)
        res = self.diagnosis_ai(self.dpjp_b, self.visit_b, 'K40.9', tiket)
        self.assertEqual(res.status_code, 200, res.content)
        self.assertEqual(self.visit_b.diagnoses.get().mode, 'AI')

    def test_formulir_perawat_punya_tombol_buang_draf(self):
        akar = self.pohon(self.dpjp_b)
        tombol = akar.satu('data-l8-form', 'PERAWAT').satu('data-l8-buang-draf')
        self.assertIsNotNone(tombol)
        self.assertIn('hidden', tombol.attrs)
        self.assertEqual(tombol.teks(), 'Buang draf usulan')
        self.assertEqual(len(list(akar.semua('data-l8-buang-draf'))), 1)

    def test_mode_ai_tersimpan_dikirim_sebagai_master_saat_ai_mati(self):
        self.ai()
        for langkah in (8, 9):
            self.simpan(langkah, {'input_mode': 'AI'})

        def terkirim():
            self.client.force_login(self.dpjp_b)
            url = reverse('pasien:poli_workflow', args=[self.visit_b.pk])
            return [Pohon(self.client.get(url, {'step': langkah}).content.decode()).akar.satu(
                'id', 'poli-field-input_mode').attrs['value'] for langkah in (8, 9)]

        self.assertEqual(terkirim(), ['AI', 'AI'])
        self.ai(False)
        self.assertEqual(terkirim(), ['MASTER', 'MASTER'])


class DataPengkajianTest(Dasar):
    def data(self, user):
        simpul = self.pohon(user).satu('id', 'l8-data-pengkajian')
        return None if simpul is None else json.loads(simpul.teks())

    def test_data_mayor_minor_dari_isian_terkode_tanpa_ai(self):
        self.pengkajian()
        with mock.patch(PATH) as panggil:
            data = self.data(self.nurse_b)
        panggil.assert_not_called()
        self.assertEqual(set(data), {'data_mayor', 'data_minor'})
        for bagian in ('Benjolan / Massa (Tumor)', 'Demam / Menggigil', 'Skala nyeri (NRS 0-10): 6',
                       'Nadi: 88', 'Suhu: 37.2', 'Tampak Massa / Benjolan'):
            self.assertIn(bagian, data['data_mayor'])
        self.assertIn('Cemas Ringan', data['data_minor'])
        semua = data['data_mayor'] + data['data_minor']
        for normal in ('Tidak Ada Alergi', 'Tidak Berisiko (Rendah)'):
            self.assertNotIn(normal, semua)
        self.tanpa_identitas(semua)
        self.assertIsNotNone(
            self.pohon(self.nurse_b).satu('data-l8-panel', 'PERAWAT').satu('data-l8-ambil-data'))

    def test_kosong_tanpa_pengkajian_dan_tidak_ada_bagi_profesi_lain(self):
        self.assertEqual(self.data(self.nurse_b), {'data_mayor': '', 'data_minor': ''})
        self.assertIsNone(self.data(self.gizi_b))
        self.assertFalse(IgdAssessmentWorkflow.objects.filter(kunjungan=self.visit_b).exists())
