"""Layar Langkah 8 Poli Bedah: diagnosis medis, asuhan per profesi, klasifikasi, dan rutenya."""
import json
from datetime import timedelta
from html.parser import HTMLParser
from pathlib import Path
from uuid import uuid4

from django.conf import settings
from django.db import connection
from django.test import override_settings
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone

from klinis.models import MasterIcd10
from pasien.models import AsuhanPpa, DiagnosisKunjungan, KunjunganPasien, PharmacyServiceGrant
from pasien.schemas_bedah import CHOICES
from pasien.services import asuhan_ppa
from pasien.tests_bedah_asuhan import tulis_asuhan_lama
from pasien.tests_bedah_asuhan_ppa import (
    AsuhanPpaFixture, data_farmasi, data_gizi, data_perawat, data_umum,
)
from pasien.tests_bedah_step10 import LANGKAH10
from pasien.tests_poli_workflow import TEST_STORAGES
from pasien.workflow_schemas import RAJAL_BEDAH_STEPS, RAJAL_JANTUNG_STEPS

JUDUL = 'Penetapan Diagnosis Medis, Asuhan Keperawatan &amp; Multiprofesi'
PROFESI_LAYAR = ['DOKTER', 'PERAWAT', 'GIZI', 'FARMASI', 'FISIOTERAPI', 'PSIKOLOGI', 'ROHANI']
TAB = PROFESI_LAYAR[1:]
LABEL_PROFESI = ['Dokter', 'Perawat', 'Gizi', 'Apoteker', 'Fisioterapis', 'Psikologi',
                 'Rohaniawan']
TANPA_TUTUP = {'area', 'base', 'br', 'col', 'embed', 'hr', 'img', 'input', 'link', 'meta',
               'source', 'wbr'}


class Simpul:
    def __init__(self, tag, attrs):
        self.tag, self.attrs, self.anak = tag, attrs, []

    def semua(self, atribut=None, nilai=None, tag=None):
        for anak in self.anak:
            if isinstance(anak, str):
                continue
            if ((atribut is None or atribut in anak.attrs)
                    and (nilai is None or anak.attrs.get(atribut) == nilai)
                    and (tag is None or anak.tag == tag)):
                yield anak
            yield from anak.semua(atribut, nilai, tag)

    def satu(self, atribut=None, nilai=None, tag=None):
        return next(self.semua(atribut, nilai, tag), None)

    def teks(self):
        bagian = [a if isinstance(a, str) else a.teks() for a in self.anak]
        return ' '.join(' '.join(bagian).split())


class Pohon(HTMLParser):
    def __init__(self, html):
        super().__init__()
        self.akar = Simpul('akar', {})
        self.tumpukan = [self.akar]
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        simpul = Simpul(tag, {k: (v or '') for k, v in attrs})
        self.tumpukan[-1].anak.append(simpul)
        if tag not in TANPA_TUTUP:
            self.tumpukan.append(simpul)

    def handle_endtag(self, tag):
        for i in range(len(self.tumpukan) - 1, 0, -1):
            if self.tumpukan[i].tag == tag:
                del self.tumpukan[i:]
                return

    def handle_data(self, data):
        self.tumpukan[-1].anak.append(data)


@override_settings(POLI_BEDAH_WORKFLOW_ENABLED=True, STORAGES=TEST_STORAGES)
class Layar(AsuhanPpaFixture):
    def buka(self, user, visit=None, lapis=None):
        self.client.force_login(user)
        query = {'step': 8, **({'lapis': lapis} if lapis else {})}
        res = self.client.get(
            reverse('pasien:poli_workflow', args=[(visit or self.visit_b).pk]), query)
        self.assertEqual(res.status_code, 200)
        return res.content.decode()

    def pohon(self, user, **kw):
        return Pohon(self.buka(user, **kw)).akar

    def formulir(self, akar):
        return [n.attrs['data-l8-form'] for n in akar.semua('data-l8-form')]

    def kirim(self, nama, user, isi, visit=None):
        self.client.force_login(user)
        return self.client.post(
            reverse(f'pasien:{nama}', args=[(visit or self.visit_b).pk]),
            json.dumps(isi), content_type='application/json')

    def simpan_rute(self, user, profesi='PERAWAT', data=None, pk=None, versi=None, visit=None):
        isi = {'profesi': profesi, 'data': data_perawat() if data is None else data}
        if pk is not None:
            isi.update(pk=pk, versi=versi)
        return self.kirim('poli_asuhan_simpan', user, isi, visit=visit)

    def finalisasi(self):
        self.isi_langkah_1_sampai_9()
        self.simpan10(LANGKAH10)
        self.finalkan()


class SusunanLayarTest(Layar):
    def test_judul_dan_urutan_bagian_mengikuti_dokumen(self):
        isi = self.buka(self.dpjp_b)
        self.assertIn(JUDUL, isi)
        urutan = [
            'Langkah 8 adalah hasil analisis medis dari Langkah 1 sampai Langkah 7',
            'Diagnosis menurut profesi',
            'Lapis 1: Penetapan Diagnosis Medis, Diagnosis Keperawatan &amp; Diagnosis Pendamping',
            'Diagnosis Medis (ICD-10 Bedah)',
            'Diagnosis Kerja Utama (Dropdown + Pencarian ICD-10)',
            'Atribut Tambahan Diagnosis Medis',
            'Diagnosis Sekunder / Komorbid &amp; Komplikasi',
            'Lapis 2: Diagnosis Keperawatan, Luaran (Output) &amp; Intervensi + PPA Pendamping',
            'Diagnosis &amp; Rencana Asuhan Keperawatan (SDKI-SLKI-SIKI)',
            'Diagnosis Gizi (IDNT)',
            'Masalah Terkait Obat / DRP (Drug-Related Problems)',
            'Lapis 3: Klasifikasi Kasus, Urgensi Bedah &amp; Prioritas Asuhan Keperawatan',
            'Prioritas &amp; Fokus Asuhan Keperawatan per Klasifikasi',
        ]
        letak = [isi.find(teks) for teks in urutan]
        self.assertNotIn(-1, letak, [t for t, i in zip(urutan, letak) if i < 0])
        self.assertEqual(letak, sorted(letak))
        self.assertNotIn('Diagnosis episode (ICD-10)', isi)

    def test_isian_langkah_tetap_di_formulir_langkah_dan_asuhan_tidak_ikut(self):
        akar = self.pohon(self.dpjp_b)
        form = akar.satu('id', 'poli-step-form')
        nama = {n.attrs['name'] for n in form.semua('name')} - {'csrfmiddlewaretoken'}
        self.assertEqual(nama, {f.name for f in RAJAL_BEDAH_STEPS[8].fields})
        self.assertEqual(list(form.semua(tag='form')), [])

    def test_lapis_2_dan_3_mengikuti_tombol_lapis(self):
        for lapis, tersembunyi in (('1', (True, True)), ('12', (False, True)),
                                   ('123', (False, False))):
            akar = self.pohon(self.dpjp_b, lapis=lapis)
            dua = akar.satu('data-l8-lapis', '2')
            tiga = akar.satu('data-l8-lapis', '3')
            self.assertEqual(('hidden' in dua.attrs, 'hidden' in tiga.attrs), tersembunyi, lapis)
            self.assertEqual((dua.attrs['data-poli-layer'], tiga.attrs['data-poli-layer']),
                             ('2', '3'))

    def test_skrip_layar_dimuat(self):
        self.assertIn('js/poli-bedah-langkah8.js', self.buka(self.dpjp_b))


class PeranLayarTest(Layar):
    def test_pilihan_profesi_sesuai_login(self):
        kasus = [('DOKTER', self.dpjp_b), *((p, self.pemilik[p]) for p in TAB),
                 ('PERAWAT', self.bidan_b), ('DOKTER', self.kasir_b)]
        for harap, user in kasus:
            with self.subTest(user.username):
                pilih = self.pohon(user).satu('data-l8-profesi')
                opsi = list(pilih.semua(tag='option'))
                self.assertEqual([o.attrs['value'] for o in opsi], PROFESI_LAYAR)
                self.assertEqual([o.teks() for o in opsi], LABEL_PROFESI)
                self.assertEqual([o.attrs['value'] for o in opsi if 'selected' in o.attrs],
                                 [harap])

    def test_perawat_mengisi_sdki_dan_medis_hanya_baca(self):
        isi = self.buka(self.nurse_b)
        akar = Pohon(isi).akar
        self.assertEqual(self.formulir(akar), ['PERAWAT'])
        sdki = akar.satu('data-l8-form', 'PERAWAT').satu('data-l8-ref', 'sdki')
        self.assertNotIn('disabled', sdki.attrs)
        for nama in ('diagnosis_utama_bedah', 'diagnosa_utama', 'lateralitas_diagnosis',
                     'status_kepastian_diagnosis', 'klasifikasi_urgensi_bedah',
                     'indikasi_klasifikasi'):
            self.assertIn('disabled', akar.satu('name', nama).attrs, nama)
        self.assertIn('Diisi oleh DPJP.', isi)
        for penanda in ('data-l8-dx-tambah', 'data-l8-dx-hapus', 'data-poli-ai="diagnosis"'):
            self.assertNotIn(penanda, isi)
        gizi = akar.satu('data-l8-panel', 'GIZI').teks()
        self.assertIn('Hanya baca. Diisi oleh Ahli Gizi (Nutrisionis/Dietisien) atau DPJP', gizi)

    def test_tiap_ppa_hanya_mendapat_formulirnya(self):
        for profesi in TAB:
            with self.subTest(profesi):
                akar = self.pohon(self.pemilik[profesi])
                self.assertEqual(self.formulir(akar), [profesi])
                panel = akar.satu('data-l8-panel', profesi)
                self.assertNotIn('hidden', panel.attrs)
                self.assertNotIn('Hanya baca', panel.teks())

    def test_dpjp_melihat_semuanya(self):
        akar = self.pohon(self.dpjp_b)
        self.assertEqual([n.attrs['data-l8-panel'] for n in akar.semua('data-l8-panel')], TAB)
        self.assertEqual([n.attrs['data-l8-tab'] for n in akar.semua('data-l8-tab')], TAB)
        self.assertEqual(self.formulir(akar), [p for p in TAB if p != 'ROHANI'])
        self.assertEqual([n.attrs['data-l8-dx-tambah'] for n in akar.semua('data-l8-dx-tambah')],
                         ['utama', 'sekunder'])
        self.assertNotIn('disabled', akar.satu('name', 'klasifikasi_urgensi_bedah').attrs)
        self.assertIn('Rohaniawan', akar.satu('data-l8-panel', 'ROHANI').teks())

    def test_metode_input_dapat_dipilih_oleh_yang_boleh_mengisi(self):
        for user, mati in ((self.dpjp_b, False), (self.nurse_b, False), (self.gizi_b, False),
                           (self.kasir_b, True)):
            with self.subTest(user.username):
                akar = self.pohon(user)
                for mode in ('MANUAL', 'MASTER'):
                    tombol = akar.satu('data-poli-mode', mode)
                    self.assertEqual('disabled' in tombol.attrs, mati, mode)
        self.assertEqual(self.pohon(self.nurse_b).satu('data-l8').attrs['data-l8-mode'], 'MASTER')
        self.simpan(8, {'input_mode': 'MANUAL'})
        self.assertEqual(self.pohon(self.nurse_b).satu('data-l8').attrs['data-l8-mode'], 'MANUAL')


class IsiLayarTest(Layar):
    def test_baris_menampilkan_sumber_pencatat_dan_waktu(self):
        baris = self.simpan_asuhan()
        self.nurse_b.first_name = 'Ners Uji'
        self.nurse_b.save()
        butir = self.pohon(self.dpjp_b).satu('data-l8-butir', str(baris.pk))
        teks = butir.teks()
        for bagian in ('D.0077', 'Nyeri Akut', 'Aktif', 'Mengeluh nyeri', 'L.08066',
                       'Tingkat Nyeri', 'Menurun', '24 jam', 'Observasi', 'Manajemen Nyeri',
                       'Sumber: Master', 'Ners Uji'):
            self.assertIn(bagian, teks)
        self.assertRegex(teks, r'\d{2}/\d{2}/\d{4} \d{2}:\d{2}')
        self.assertIsNotNone(butir.satu('data-l8-ubah'))
        self.assertIsNotNone(butir.satu('data-l8-tarik'))
        # Ringkasan Lapis 1 memuat diagnosis keperawatan dari Lapis 2.
        self.assertIn('Nyeri Akut', self.pohon(self.dpjp_b).satu('data-l8-ringkasan').teks())
        # Profesi lain membaca tanpa tombol ubah.
        butir = self.pohon(self.gizi_b).satu('data-l8-butir', str(baris.pk))
        self.assertIn('Nyeri Akut', butir.teks())
        self.assertIsNone(butir.satu('data-l8-ubah'))
        self.assertIsNone(butir.satu('data-l8-tarik'))

    def test_data_lama_tampil_baca_saja(self):
        tulis_asuhan_lama(self.visit_b, {'asuhan_gizi': {
            'idnt_kode': 'NI-9.9', 'idnt_etiologi': 'sebab lama', 'idnt_tanda_gejala': 'tanda lama'}})
        DiagnosisKunjungan.objects.create(
            kunjungan=self.visit_b, nama='Diagnosis perawat lama', mode='MANUAL',
            ranah='KEPERAWATAN', is_primary=False, active=True, updated_by=self.nurse_b)
        akar = self.pohon(self.dpjp_b)
        gizi = akar.satu('data-l8-daftar', 'GIZI')
        self.assertIn('Data lama dari Langkah 9', gizi.teks())
        self.assertIn('sebab lama', gizi.teks())
        self.assertIsNone(gizi.satu('data-l8-ubah'))
        perawat = akar.satu('data-l8-daftar', 'PERAWAT')
        self.assertIn('Diagnosis perawat lama', perawat.teks())
        self.assertNotIn('Diagnosis perawat lama', akar.satu('data-l8-dx-sekunder').teks())

    def test_diagnosis_medis_utama_dan_sekunder(self):
        utama = DiagnosisKunjungan.objects.create(
            kunjungan=self.visit_b, nama='Hernia uji', kode='K40.9', mode='MASTER',
            ranah='MEDIS', is_primary=True, active=True, updated_by=self.dpjp_b)
        sekunder = DiagnosisKunjungan.objects.create(
            kunjungan=self.visit_b, nama='Diabetes uji', mode='MANUAL', ranah='MEDIS',
            is_primary=False, active=True, updated_by=self.dpjp_b)
        akar = self.pohon(self.dpjp_b)
        self.assertIn('Hernia uji', akar.satu('data-l8-dx-utama').teks())
        self.assertEqual(akar.satu('data-l8-primary-id').attrs['data-l8-primary-id'], str(utama.pk))
        daftar = akar.satu('data-l8-dx-sekunder')
        self.assertIn('Diabetes uji', daftar.teks())
        self.assertNotIn('Hernia uji', daftar.teks())
        self.assertEqual([n.attrs['data-l8-dx-hapus'] for n in daftar.semua('data-l8-dx-hapus')],
                         [str(sekunder.pk)])
        baca = self.pohon(self.nurse_b)
        self.assertIn('Diabetes uji', baca.satu('data-l8-dx-sekunder').teks())
        self.assertIsNone(baca.satu('data-l8-dx-hapus'))

    def test_nilai_pengguna_selalu_di_escape(self):
        jahat = '<img src=x onerror=alert(1)>"</script>'
        self.simpan_asuhan('FISIOTERAPI', data_umum(nama=jahat, isi={
            'temuan': jahat, 'intervensi': jahat, 'tujuan': jahat, 'evaluasi': jahat}))
        DiagnosisKunjungan.objects.create(
            kunjungan=self.visit_b, nama=jahat, mode='MANUAL', ranah='MEDIS',
            is_primary=True, active=True, updated_by=self.dpjp_b)
        for user in (self.dpjp_b, self.fisio_b):
            isi = self.buka(user)
            self.assertNotIn('<img src=x', isi)
            self.assertNotIn('"</script>', isi)
            self.assertIn('&lt;img src=x', isi)
        # Data untuk formulir ubah tetap utuh lewat JSON yang aman.
        akar = self.pohon(self.fisio_b)
        naskah = next(akar.satu('data-l8-daftar', 'FISIOTERAPI').semua(tag='script'))
        self.assertEqual(json.loads(naskah.teks())['nama'], jahat)

    def test_kunjungan_final_tanpa_formulir(self):
        baris = self.simpan_asuhan()
        self.finalisasi()
        for user in (self.dpjp_b, self.nurse_b):
            with self.subTest(user.username):
                akar = self.pohon(user)
                self.assertEqual(self.formulir(akar), [])
                for penanda in ('data-l8-ubah', 'data-l8-tarik', 'data-l8-dx-tambah',
                                'data-l8-dx-hapus'):
                    self.assertIsNone(akar.satu(penanda), penanda)
                self.assertIn('Nyeri Akut', akar.satu('data-l8-butir', str(baris.pk)).teks())
                self.assertIn('disabled', akar.satu('data-poli-mode', 'MANUAL').attrs)
        self.assertEqual(self.simpan_rute(self.nurse_b).status_code, 409)

    def test_lapis_3_fokus_per_klasifikasi_dan_tautan_langkah_9(self):
        akar = self.pohon(self.dpjp_b)
        daftar = akar.satu('data-l8-klasifikasi')
        for teks in ('Konservatif / Non-Operatif', 'Tindakan Bedah Minor di Poliklinik',
                     'Rencana Operasi Elektif (IBS)', 'Operasi Urgensi / Cito',
                     'Pemantauan nyeri, infeksi, dan kepatuhan terapi.',
                     'Mini time-out, perawatan luka, dan edukasi rumah.',
                     'Kesiapan puasa, edukasi pra-bedah, dan manajemen ansietas.',
                     'Stabilisasi kondisi, serah terima cepat, dan persiapan darurat.'):
            self.assertIn(teks, daftar.teks())
        self.assertIsNone(daftar.satu('data-l8-tersimpan'))
        self.simpan(8, {'klasifikasi_urgensi_bedah': 'OPERASI_ELEKTIF',
                        'indikasi_klasifikasi': 'Dasar uji.'})
        akar = self.pohon(self.dpjp_b)
        self.assertIn('Rencana Operasi Elektif',
                      akar.satu('data-l8-klasifikasi').satu('data-l8-tersimpan').teks())
        tautan = {a.attrs['href']: a.attrs for a in akar.satu('data-l8-tautan').semua(tag='a')}
        for anchor in ('poli-ibs-heading', 'poli-field-rencana_tindak_lanjut_bedah',
                       'poli-cppt-heading'):
            href = f'?step=9&lapis=123#{anchor}'
            self.assertIn(href, tautan)
            self.assertIn('data-poli-lapis-tetap', tautan[href])
        self.assertNotIn('?step=9&lapis=123#poli-tindakan-bedah-heading', tautan)
        # Jangkar memang ada di Langkah 9 untuk klasifikasi ini.
        self.client.force_login(self.dpjp_b)
        sembilan = self.client.get(
            reverse('pasien:poli_workflow', args=[self.visit_b.pk]), {'step': 9}).content.decode()
        for href in tautan:
            self.assertIn(f'id="{href.split("#")[1]}"', sembilan, href)

    def test_langkah_8_jantung_tidak_berubah(self):
        for user in (self.dpjp_user, self.nurse):
            isi = self.buka(user, visit=self.visit)
            self.assertNotIn('data-l8', isi)
            self.assertNotIn('poli-bedah-langkah8', isi)
            self.assertIn('data-poli-diagnosis', isi)
            self.assertIn('Diagnosis episode (ICD-10)', isi)
        self.assertEqual(RAJAL_JANTUNG_STEPS[8].title, 'Penetapan Diagnosis')
        self.assertIn('data-poli-dx-add', self.buka(self.dpjp_user, visit=self.visit))


class RuteAsuhanTest(Layar):
    def test_perawat_menyimpan_dua_diagnosis_keperawatan(self):
        pertama = self.simpan_rute(self.nurse_b)
        kedua = self.simpan_rute(self.nurse_b, data=data_perawat(target_waktu='48 jam'))
        for res in (pertama, kedua):
            self.assertEqual(res.status_code, 200, res.content)
            self.assertTrue(res.json()['success'])
        baris = list(AsuhanPpa.objects.filter(kunjungan=self.visit_b, profesi='PERAWAT'))
        self.assertEqual([b.pk for b in baris], [pertama.json()['pk'], kedua.json()['pk']])
        self.assertEqual({b.dicatat_oleh for b in baris}, {self.nurse_b})
        daftar = self.pohon(self.nurse_b).satu('data-l8-daftar', 'PERAWAT')
        self.assertEqual(len(list(daftar.semua('data-l8-butir'))), 2)

    def test_galat_per_isian_terbaca(self):
        res = self.simpan_rute(self.nurse_b, data={'isi': {}})
        self.assertEqual(res.status_code, 400)
        galat = res.json()['fields']
        self.assertEqual(set(galat), {'kode', 'slki_kode', 'ekspektasi', 'target_waktu', 'siki'})
        self.assertTrue(res.json()['error'])
        self.assertEqual(AsuhanPpa.objects.count(), 0)
        baris = self.simpan_asuhan()
        res = self.kirim('poli_asuhan_hapus', self.nurse_b, {
            'pk': baris.pk, 'alasan': ' ', 'versi': asuhan_ppa.penanda(baris)})
        self.assertEqual(res.status_code, 400)
        self.assertIn('alasan', res.json()['fields'])

    def test_peran_poli_dan_bentuk_permintaan(self):
        self.assertEqual(self.simpan_rute(self.gizi_b).status_code, 403)
        self.assertEqual(
            self.simpan_rute(self.kasir_b, 'GIZI', data_gizi()).status_code, 403)
        self.assertEqual(self.simpan_rute(self.dpjp_user, visit=self.visit).status_code, 404)
        url = reverse('pasien:poli_asuhan_simpan', args=[self.visit_b.pk])
        self.client.force_login(self.nurse_b)
        self.assertEqual(self.client.get(url).status_code, 405)
        for badan, jenis in (('profesi=PERAWAT', 'application/x-www-form-urlencoded'),
                             ('[1]', 'application/json'), ('{', 'application/json'),
                             ('{"profesi": "PERAWAT"}', 'application/json'),
                             ('{"profesi": "PERAWAT", "data": {}, "lain": 1}', 'application/json')):
            with self.subTest(badan):
                res = self.client.post(url, badan, content_type=jenis)
                self.assertEqual(res.status_code, 400)
                self.assertFalse(res.json()['success'])
        self.client.logout()
        self.assertEqual(self.client.post(url, '{}', content_type='application/json').status_code,
                         302)
        self.assertEqual(AsuhanPpa.objects.count(), 0)

    def test_ubah_dan_tarik_dengan_penanda_formulir(self):
        pk = self.simpan_rute(self.farmasi_b, 'FARMASI', data_farmasi()).json()['pk']
        dibuka = self.pohon(self.farmasi_b).satu('data-l8-butir', str(pk))
        versi = json.loads(dibuka.satu(tag='script').teks())['versi']
        res = self.simpan_rute(self.farmasi_b, 'FARMASI',
                               {**data_farmasi(), 'status': 'TERATASI'}, pk=pk, versi=versi)
        self.assertEqual(res.status_code, 200, res.content)
        for basi in (versi, None, ''):
            with self.subTest(basi=basi):
                res = self.simpan_rute(self.farmasi_b, 'FARMASI', data_farmasi(),
                                       pk=pk, versi=basi)
                self.assertEqual(res.status_code, 409)
                self.assertEqual(res.json()['error'], 'Catatan ini sudah diubah orang lain. '
                                                      'Muat ulang lalu periksa.')
                res = self.kirim('poli_asuhan_hapus', self.farmasi_b,
                                 {'pk': pk, 'alasan': 'Salah isi.', 'versi': basi})
                self.assertEqual(res.status_code, 409)
        baris = AsuhanPpa.objects.get(pk=pk)
        self.assertEqual((baris.status, baris.active), ('TERATASI', True))
        res = self.kirim('poli_asuhan_hapus', self.farmasi_b, {
            'pk': pk, 'alasan': 'Salah isi.', 'versi': asuhan_ppa.penanda(baris)})
        self.assertEqual(res.status_code, 200, res.content)
        baris.refresh_from_db()
        self.assertFalse(baris.active)


@override_settings(POLI_BEDAH_WORKFLOW_ENABLED=True, STORAGES=TEST_STORAGES)
class KelompokIcd10Test(Layar):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        for kode, nama in (('K40.9', 'Hernia inguinalis uji'), ('K42.0', 'Hernia umbilikalis uji'),
                           ('E116', 'Ulkus kaki uji'), ('L03.1', 'Selulitis uji'),
                           ('I50.0', 'Gagal jantung uji'), ('K80.2', 'Batu empedu uji')):
            MasterIcd10.objects.create(kode=kode, nama=nama)

    def cari(self, **query):
        self.client.force_login(self.dpjp_b)
        res = self.client.get(reverse('pasien:api_icd10_master'), query)
        return [b['kode'] for b in res.json()]

    def test_kelompok_bedah_menyaring_pencarian(self):
        self.assertEqual(self.cari(kategori='HERNIA', q=''), ['K40.9', 'K42.0'])
        self.assertEqual(self.cari(kategori='HERNIA', q='umbil'), ['K42.0'])
        self.assertEqual(self.cari(kategori='HERNIA', q='empedu'), [])
        self.assertEqual(self.cari(kategori='ULKUS_DIABETIKUM', q=''), ['E116', 'L03.1'])
        self.assertEqual(self.cari(kategori='LAINNYA', q='empedu'), ['K80.2'])

    def test_pencarian_lama_tidak_berubah(self):
        self.assertEqual(self.cari(kategori='I50', q='uji'), ['I50.0'])
        self.assertEqual(self.cari(q='u'), [])
        self.assertEqual(self.cari(kategori='LAINNYA', q=''), [])

    def test_halaman_membawa_kelompok_untuk_pencarian(self):
        akar = self.pohon(self.dpjp_b)
        self.assertEqual(akar.satu('data-poli-diagnosis').attrs['data-icd10-url'],
                         reverse('pasien:api_icd10_master'))


PEMICU_DOKUMEN = (
    'Mengarahkan ke rencana terapi medikamentosa/perawatan konservatif, intervensi '
    'keperawatan (SIKI), edukasi, dan jadwal kontrol.',
    'Mengaktifkan alur tindakan poli, penandaan lokasi bila perlu, informed consent tindakan '
    'minor, asuhan keperawatan peri-prosedural, dan pemakaian BMHP/tarif poli.',
    'Mengaktifkan modul penjadwalan operasi elektif, persiapan pra-bedah/anestesi, rencana '
    'asuhan keperawatan pra-operasi, dan rencana rawat/masuk sesuai jadwal.',
    'Mengaktifkan penanda Prioritas Tinggi / Cito, alur transfer/rawat inap segera, koordinasi '
    'IBS/anestesi darurat, serah terima asuhan keperawatan darurat, dan pencatatan persetujuan '
    'tindakan sesuai kondisi urgensi.',
)


class PerbaikanDiagnosisTest(Layar):
    def tambah(self, user, visit, kode):
        return self.kirim('poli_workflow_action', user, {
            'operation': 'diagnosis_set', 'version': 0, 'request_id': str(uuid4()),
            'fields': {'changes': [{
                'op': 'upsert', 'temp_id': 'a', 'ranah': 'MEDIS', 'mode': 'MASTER',
                'code': kode, 'text': '', 'is_primary': False}]},
        }, visit=visit)

    def test_nama_penyakit_dapat_diketik_dan_diarahkan_ke_saran(self):
        akar = self.pohon(self.dpjp_b)
        for penanda in ('l8-dx-utama-kode', 'l8-dx-sekunder-kode'):
            self.assertEqual(akar.satu('id', penanda).attrs['maxlength'], '100', penanda)
        for user, visit, pesan in (
                (self.dpjp_b, self.visit_b, 'Pilih diagnosis dari daftar saran.'),
                (self.dpjp_user, self.visit, 'Kode diagnosis tidak valid.')):
            res = self.tambah(user, visit, 'gangguan koagulasi')
            self.assertEqual(res.status_code, 400, res.content)
            self.assertEqual(res.json()['fields']['changes'], [pesan])

    def test_diagnosis_tanpa_pengubah_tidak_menjatuhkan_halaman(self):
        for utama, nama in ((True, 'Utama tanpa pengubah'), (False, 'Sekunder tanpa pengubah')):
            DiagnosisKunjungan.objects.create(
                kunjungan=self.visit_b, nama=nama, mode='MANUAL', ranah='MEDIS',
                is_primary=utama, active=True, updated_by=None)
        akar = self.pohon(self.dpjp_b)
        for penanda, nama in (('data-l8-dx-utama', 'Utama tanpa pengubah'),
                              ('data-l8-dx-sekunder', 'Sekunder tanpa pengubah')):
            teks = akar.satu(penanda).teks()
            self.assertIn(nama, teks)
            self.assertRegex(teks, r'Sumber: Manual, \d{2}/')


class PerbaikanAsuhanTest(Layar):
    def test_nama_master_yang_diketik_tanpa_dipilih_diarahkan_ke_daftar(self):
        ketikan = 'Gangguan integritas kulit dan jaringan'
        data = data_perawat()
        data['kode'] = data['isi']['slki_kode'] = ketikan
        data['isi']['siki'] = [{'kode': ketikan, 'nama': '', 'jenis': 'EDUKASI'}]
        res = self.simpan_rute(self.nurse_b, data=data)
        self.assertEqual(res.status_code, 400, res.content)
        for kolom in ('kode', 'slki_kode', 'siki'):
            self.assertEqual(res.json()['fields'][kolom], ['Pilih dari daftar master.'], kolom)

    def test_label_slki_memakai_istilah_dokumen(self):
        baris = self.simpan_asuhan()
        akar = self.pohon(self.dpjp_b)
        label = 'Output / Luaran Keperawatan (SLKI)'
        self.assertIn(label, akar.satu('for', 'l8-PERAWAT-slki').teks())
        kartu = akar.satu('data-l8-butir', str(baris.pk))
        self.assertIn(label, [dt.teks() for dt in kartu.semua(tag='dt')])

    def test_contoh_sdki_terbaca_sebagai_petunjuk(self):
        akar = self.pohon(self.nurse_b)
        petunjuk = akar.satu('id', 'l8-PERAWAT-diagnosis-contoh')
        self.assertIsNotNone(petunjuk)
        for contoh in ('Gangguan Integritas Kulit/Jaringan', 'Ansietas Pra-Operasi'):
            self.assertIn(contoh, petunjuk.teks())
        self.assertIn('l8-PERAWAT-diagnosis-contoh',
                      akar.satu('id', 'l8-PERAWAT-diagnosis').attrs['aria-describedby'])

    def test_isian_wajib_ditandai(self):
        akar = self.pohon(self.dpjp_b)
        wajib = {
            'PERAWAT': {'diagnosis', 'slki', 'ekspektasi', 'kriteria', 'target_waktu'},
            'GIZI': {'diagnosis', 'etiologi', 'tanda_gejala'},
            'FARMASI': {'masalah', 'rencana'},
            'FISIOTERAPI': {'diagnosis', 'temuan', 'intervensi'},
        }
        for profesi, kunci in wajib.items():
            with self.subTest(profesi):
                formulir = akar.satu('data-l8-form', profesi)
                ditandai = {n.attrs['for'].rsplit('-', 1)[1] for n in formulir.semua(tag='label')
                            if '(wajib' in n.teks()}
                self.assertEqual(ditandai, kunci)
        self.assertIn('Intervensi Keperawatan (SIKI) (wajib, minimal satu)',
                      akar.satu('data-l8-form', 'PERAWAT').teks())


class PerbaikanLapis3Test(Layar):
    def test_judul_dan_keterangan_mengikuti_dokumen_di_bawah_klasifikasi(self):
        isi = self.buka(self.dpjp_b)
        urutan = [
            'name="klasifikasi_urgensi_bedah"',
            'Kelengkapan Operasional &amp; Trigger Otomatis',
            'Trigger Alur Lanjutan',
            'name="indikasi_klasifikasi"',
            'Ringkasan alasan klinis penentuan tingkat urgensi, pilihan terapi konservatif, '
            'serta fokus asuhan keperawatan.',
        ]
        letak = [isi.find(teks) for teks in urutan]
        self.assertNotIn(-1, letak, [t for t, i in zip(urutan, letak) if i < 0])
        self.assertEqual(letak, sorted(letak))

    def test_tautan_trigger_ada_sebelum_klasifikasi_disimpan(self):
        for user in (self.dpjp_b, self.nurse_b):
            akar = self.pohon(user)
            tautan = [a.attrs['href'] for a in akar.satu('data-l8-tautan').semua(tag='a')]
            self.assertEqual(tautan, [
                '?step=9&lapis=123#poli-field-rencana_tindak_lanjut_bedah',
                '?step=9&lapis=123#poli-field-edukasi_topik_bedah'])
            self.assertEqual(akar.satu('data-l8-ke-siki').attrs['href'], '#l8-lapis2')
        self.client.force_login(self.dpjp_b)
        sembilan = self.client.get(
            reverse('pasien:poli_workflow', args=[self.visit_b.pk]), {'step': 9}).content.decode()
        for jangkar in ('poli-field-rencana_tindak_lanjut_bedah', 'poli-field-edukasi_topik_bedah'):
            self.assertIn(f'id="{jangkar}"', sembilan)

    def test_kalimat_trigger_tiap_klasifikasi_sama_dengan_dokumen(self):
        naskah = Path(settings.BASE_DIR, 'static/js/poli-bedah-langkah8.js').read_text('utf-8')
        for kode, kalimat in zip(CHOICES['klasifikasi_urgensi_bedah'], PEMICU_DOKUMEN):
            self.assertIn(f"{kode}: '{kalimat}'", naskah)
        self.assertIsNotNone(self.pohon(self.dpjp_b).satu('data-l8-pemicu-teks'))

    def test_pencatat_dan_waktu_di_atribut_medis_dan_klasifikasi(self):
        akar = self.pohon(self.dpjp_b)
        for penanda in ('data-l8-stempel-medis', 'data-l8-stempel-klasifikasi'):
            self.assertEqual(akar.satu(penanda).teks(), '', penanda)
        self.dpjp_b.first_name = 'Dokter Stempel'
        self.dpjp_b.save()
        self.simpan(8, {'lateralitas_diagnosis': CHOICES['lateralitas_diagnosis'][0],
                        'klasifikasi_urgensi_bedah': 'KONSERVATIF'})
        # Penyimpanan perawat hanya membawa metode input: pencatat tetap DPJP.
        self.simpan(8, {'input_mode': 'MANUAL'}, user=self.nurse_b)
        akar = self.pohon(self.nurse_b)
        for penanda in ('data-l8-stempel-medis', 'data-l8-stempel-klasifikasi'):
            self.assertRegex(akar.satu(penanda).teks(),
                             r'^Disimpan oleh Dokter Stempel, \d{2}/\d{2}/\d{4} \d{2}:\d{2}$')


class DrpDiAntreanFarmasiTest(Layar):
    JUDUL = 'Masalah terkait obat (DRP) dari Poli Bedah'

    def setUp(self):
        super().setUp()
        PharmacyServiceGrant.objects.create(user=self.farmasi_b, unit=self.unit_b)

    def antrean(self, user=None):
        self.client.force_login(user or self.farmasi_b)
        res = self.client.get(reverse('pasien:farmasi_antrean'))
        self.assertEqual(res.status_code, 200)
        return res.content.decode()

    def catat(self, **isi):
        return self.simpan_asuhan('FARMASI', {'isi': {
            'masalah': 'Interaksi obat', 'penyebab': 'Dosis ganda',
            'rencana': 'Konfirmasi DPJP', **isi}})

    def test_catatan_aktif_tampil_lengkap(self):
        self.farmasi_b.first_name = 'Apoteker Uji'
        self.farmasi_b.save()
        self.catat()
        bagian = Pohon(self.antrean()).akar.satu('data-drp-bedah')
        self.assertIsNotNone(bagian)
        teks = bagian.teks()
        for isi in (self.JUDUL, self.visit_b.pasien.nama_lengkap, self.visit_b.pasien.no_rm,
                    self.visit_b.no_kunjungan, 'Interaksi obat', 'Dosis ganda',
                    'Konfirmasi DPJP', 'Apoteker Uji'):
            self.assertIn(isi, teks)
        self.assertRegex(teks, r'\d{2}/\d{2}/\d{4} \d{2}:\d{2}')
        # K-84: formulir telaah/penutupan DRP kini tersedia dan mengarah ke rute drp_telaah.
        form = bagian.satu('data-drp-telaah-form')
        self.assertIsNotNone(form)
        self.assertEqual(form.attrs.get('action'), reverse('pasien:drp_telaah', args=[AsuhanPpa.objects.get(kunjungan=self.visit_b, profesi='FARMASI').pk]))
        self.assertIsNotNone(form.satu(tag='input'))
        self.assertIsNotNone(form.satu(tag='button'))

    def test_ditarik_teratasi_atau_kosong_tidak_tampil(self):
        self.assertNotIn(self.JUDUL, self.antrean())
        baris = self.catat()
        asuhan_ppa.hapus(self.visit_b, self.farmasi_b, baris.pk, 'Salah isi.')
        self.assertNotIn(self.JUDUL, self.antrean())
        baris = self.catat()
        asuhan_ppa.simpan(self.visit_b, self.farmasi_b, 'FARMASI',
                          {**data_farmasi(), 'status': 'TERATASI'}, pk=baris.pk)
        self.assertNotIn(self.JUDUL, self.antrean())

    def test_kunjungan_atau_catatan_tujuh_hari_terakhir(self):
        baris = self.catat()

        def umur(kunjungan, catatan):
            KunjunganPasien.objects.filter(pk=self.visit_b.pk).update(
                tanggal_masuk=timezone.now() - timedelta(days=kunjungan))
            AsuhanPpa.objects.filter(pk=baris.pk).update(
                dicatat_at=timezone.now() - timedelta(days=catatan))
            return self.antrean()

        self.assertNotIn(self.JUDUL, umur(8, 8))
        self.assertIn(self.JUDUL, umur(30, 6))  # catatan baru pada kunjungan lama
        self.assertIn(self.JUDUL, umur(6, 30))

    def test_bagian_terlipat_dan_ringkasannya_menyebut_jumlah(self):
        self.catat()
        self.catat(masalah='Duplikasi terapi')
        bagian = Pohon(self.antrean()).akar.satu('data-drp-bedah')
        lipatan = bagian.satu(tag='details')
        self.assertNotIn('open', lipatan.attrs)
        self.assertIn(f'{self.JUDUL}: 2 catatan', lipatan.satu(tag='summary').teks())
        self.assertIn('Duplikasi terapi', lipatan.teks())

    def test_kunjungan_batal_tidak_tampil(self):
        self.catat()
        KunjunganPasien.objects.filter(pk=self.visit_b.pk).update(status='BATAL')
        self.assertNotIn(self.JUDUL, self.antrean())

    def test_penjagaan_sama_dengan_antrean(self):
        self.catat()
        self.client.force_login(self.nurse_b)
        self.assertEqual(self.client.get(reverse('pasien:farmasi_antrean')).status_code, 403)
        # Tanpa unit layanan farmasi antrean kosong, jadi catatan klinis juga tidak dibuka.
        PharmacyServiceGrant.objects.all().delete()
        self.assertNotIn(self.JUDUL, self.antrean())

    def test_nilai_di_escape_dan_jumlah_query_tetap(self):
        self.catat(rencana='<img src=x onerror=alert(1)>')
        self.antrean()
        with CaptureQueriesContext(connection) as satu:
            isi = self.antrean()
        self.assertNotIn('<img src=x', isi)
        self.assertIn('&lt;img src=x', isi)
        self.catat(masalah='Duplikasi terapi')
        self.catat(masalah='Alergi obat')
        with CaptureQueriesContext(connection) as tiga:
            self.assertIn('Alergi obat', self.antrean())
        self.assertEqual(len(tiga), len(satu))
