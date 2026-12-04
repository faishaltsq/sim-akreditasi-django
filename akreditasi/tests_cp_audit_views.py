"""Tes tampilan kelola audit kepatuhan clinical pathway (Task 6).

Hanya berisi tes: rute, akses, pengisian lembar, finalisasi, dan tarik sampel.
"""
from datetime import date, datetime
from decimal import Decimal
from urllib.parse import urlparse

from django.contrib import messages as pesan_django
from django.db.models import Q
from django.test import TestCase
from django.urls import reverse
from django.utils import timezone

from akreditasi.cp_audit_models import AuditJawaban, AuditKepatuhanCP, SubKriteria
from akreditasi.tests_cp_audit_helpers import (
    buat_jalur, buat_sampel, buat_sub_kriteria, buat_user,
)
from pasien.models import BillingItem, KunjunganPasien, Pasien


class CpAuditViewsTest(TestCase):
    """Tes tampilan kelola audit CP: daftar, formulir, lembar, finalisasi, tarik."""

    def setUp(self):
        self.url_login = reverse('accounts:login')
        self.manajer = buat_user('manajer-uji', role='ADMIN_RS')
        self.asesor = buat_user('asesor-uji', role='ASESOR')
        self.jalur = buat_jalur(kode='CP-VIEW')

    def _butir_berlaku(self, jalur):
        return SubKriteria.objects.filter(aktif=True).filter(
            Q(jalur__isnull=True) | Q(jalur=jalur)).order_by('urutan', 'kode')

    def _data_jawaban(self, jalur, nilai='SESUAI'):
        return {'nilai_%d' % b.pk: nilai for b in self._butir_berlaku(jalur)}

    def test_anonim_dialihkan_ke_login(self):
        buat_sub_kriteria()
        sampel = buat_sampel(self.jalur, self.manajer, kode='CPA-ANON-1')
        url_get = [
            reverse('akreditasi:cp_audit_daftar'),
            reverse('akreditasi:cp_audit_baru'),
            reverse('akreditasi:cp_audit_tarik'),
            reverse('akreditasi:cp_audit_lembar', args=[sampel.pk]),
        ]
        for url in url_get:
            resp = self.client.get(url)
            self.assertEqual(resp.status_code, 302, url)
            self.assertTrue(
                urlparse(resp['Location']).path.startswith(self.url_login), url)
        url_post = [
            reverse('akreditasi:cp_audit_baru'),
            reverse('akreditasi:cp_audit_tarik'),
            reverse('akreditasi:cp_audit_lembar', args=[sampel.pk]),
            reverse('akreditasi:cp_audit_final', args=[sampel.pk]),
            reverse('akreditasi:cp_audit_buka', args=[sampel.pk]),
        ]
        for url in url_post:
            resp = self.client.post(url, {})
            self.assertEqual(resp.status_code, 302, url)
            self.assertTrue(
                urlparse(resp['Location']).path.startswith(self.url_login), url)

    def test_asesor_bisa_lihat_tapi_post_ditolak_403(self):
        buat_sub_kriteria()
        sampel = buat_sampel(self.jalur, self.manajer)
        self.client.force_login(self.asesor)
        self.assertEqual(
            self.client.get(reverse('akreditasi:cp_audit_daftar')).status_code, 200)
        self.assertEqual(
            self.client.get(
                reverse('akreditasi:cp_audit_lembar', args=[sampel.pk])).status_code, 200)
        self.assertEqual(
            self.client.get(reverse('akreditasi:cp_audit_baru')).status_code, 403)
        self.assertEqual(
            self.client.get(reverse('akreditasi:cp_audit_tarik')).status_code, 403)
        self.assertEqual(
            self.client.post(reverse('akreditasi:cp_audit_baru'), {}).status_code, 403)
        self.assertEqual(
            self.client.post(reverse('akreditasi:cp_audit_tarik'), {}).status_code, 403)
        self.assertEqual(
            self.client.post(
                reverse('akreditasi:cp_audit_lembar', args=[sampel.pk]), {}).status_code, 403)
        self.assertEqual(
            self.client.post(
                reverse('akreditasi:cp_audit_final', args=[sampel.pk])).status_code, 403)
        self.assertEqual(
            self.client.post(
                reverse('akreditasi:cp_audit_buka', args=[sampel.pk]),
                {'alasan': 'uji'}).status_code, 403)
        self.assertEqual(AuditKepatuhanCP.objects.count(), 1)

    def test_manajer_membuat_sampel_dari_kunjungan_dengan_isi_awal(self):
        pasien = Pasien.objects.create(
            no_rm='RM-0001', nama_lengkap='Budi Santoso', jenis_kelamin='L')
        kunjungan = KunjunganPasien.objects.create(
            pasien=pasien, no_kunjungan='KJ-0001', jenis_kunjungan='RANAP',
            tanggal_masuk=timezone.make_aware(datetime(2026, 3, 1, 9, 0)),
            tanggal_keluar=timezone.make_aware(datetime(2026, 3, 4, 11, 0)))
        BillingItem.objects.create(
            kunjungan=kunjungan, kategori='LAINNYA', nama_item='Tindakan rawat inap',
            kuantitas=Decimal('2'), harga_satuan=Decimal('150000'))
        url = reverse('akreditasi:cp_audit_baru') + '?kunjungan=%d' % kunjungan.pk
        self.client.force_login(self.manajer)
        resp = self.client.get(url)
        self.assertEqual(resp.status_code, 200)
        awal = resp.context['awal']
        self.assertEqual(awal['no_rm'], 'RM-0001')
        self.assertEqual(Decimal(str(awal['biaya_riil'])), Decimal('300000'))
        data = {
            'jalur': str(self.jalur.pk),
            'kunjungan_id': str(kunjungan.pk),
            'no_rm': 'RM-0001',
            'ruang': 'Melati',
            'penjamin': 'BPJS',
            'dpjp': 'dr. Sari',
            'tanggal_masuk': '2026-03-01',
            'tanggal_keluar': '2026-03-04',
            'status_keluar': 'PULANG',
            'cp_digunakan': 'on',
            'biaya_riil': '300000',
            'tarif_acuan': '350000',
            'catatan': '',
        }
        resp = self.client.post(url, data)
        self.assertEqual(resp.status_code, 302)
        sampel = AuditKepatuhanCP.objects.get()
        self.assertEqual(sampel.no_rm, 'RM-0001')
        self.assertEqual(sampel.biaya_riil, Decimal('300000'))
        self.assertEqual(sampel.status, 'DRAFT')
        self.assertEqual(
            resp['Location'], reverse('akreditasi:cp_audit_lembar', args=[sampel.pk]))
        resp = self.client.post(url, data)
        self.assertEqual(resp.status_code, 400)
        self.assertContains(resp, 'Kunjungan ini sudah diaudit.', status_code=400)
        self.assertEqual(AuditKepatuhanCP.objects.count(), 1)

    def test_kode_sampel_berurutan_dan_unik(self):
        tahun = timezone.localdate().year
        AuditKepatuhanCP.objects.create(
            kode_sampel='CPA-%d-0001' % tahun, jalur=self.jalur, auditor=self.manajer,
            tanggal_masuk=date(2026, 1, 2), tanggal_keluar=date(2026, 1, 4),
            status_keluar='PULANG', biaya_riil=Decimal('1000000'),
            tarif_acuan=Decimal('1000000'), tanggal_audit=date(2026, 1, 5))
        self.client.force_login(self.manajer)
        data = {'jalur': str(self.jalur.pk), 'tanggal_masuk': '2026-02-01',
                'status_keluar': 'PULANG'}
        url = reverse('akreditasi:cp_audit_baru')
        self.assertEqual(self.client.post(url, data).status_code, 302)
        self.assertEqual(self.client.post(url, data).status_code, 302)
        kode = list(AuditKepatuhanCP.objects.order_by('pk').values_list(
            'kode_sampel', flat=True))
        self.assertEqual(kode, [
            'CPA-%d-0001' % tahun, 'CPA-%d-0002' % tahun, 'CPA-%d-0003' % tahun])
        self.assertEqual(len(set(kode)), 3)

    def test_lembar_menampilkan_generik_dan_khusus_jalur_saja(self):
        buat_sub_kriteria()
        jalur_lain = buat_jalur(kode='CP-LAIN', prefix=('I50',))
        SubKriteria.objects.create(
            kode='K1.A', komponen='K1', jalur=self.jalur,
            uraian='Butir khusus jalur A', acuan='PMK 30/2022', urutan=10)
        SubKriteria.objects.create(
            kode='K1.B', komponen='K1', jalur=jalur_lain,
            uraian='Butir khusus jalur B', acuan='PMK 30/2022', urutan=11)
        sampel = buat_sampel(self.jalur, self.manajer)
        self.client.force_login(self.asesor)
        resp = self.client.get(
            reverse('akreditasi:cp_audit_lembar', args=[sampel.pk]))
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'Butir K1.1')
        self.assertContains(resp, 'Butir khusus jalur A')
        self.assertNotContains(resp, 'Butir khusus jalur B')
        komponen = [k['komponen'] for k in resp.context['kelompok']]
        self.assertEqual(komponen, ['K1', 'K2', 'K3', 'K4'])

    def test_post_jawaban_tersimpan_dan_dua_angka_ditampilkan(self):
        buat_sub_kriteria()
        sampel = buat_sampel(self.jalur, self.manajer)
        self.client.force_login(self.manajer)
        url = reverse('akreditasi:cp_audit_lembar', args=[sampel.pk])
        data = self._data_jawaban(self.jalur, 'SESUAI')
        resp = self.client.post(url, data)
        self.assertEqual(resp.status_code, 302)
        self.assertEqual(resp['Location'], url)
        jumlah = len(data)
        self.assertEqual(
            AuditJawaban.objects.filter(sampel=sampel).count(), jumlah)
        self.assertEqual(
            AuditJawaban.objects.filter(sampel=sampel, nilai='SESUAI').count(), jumlah)
        self.assertEqual(
            set(AuditJawaban.objects.filter(sampel=sampel).values_list(
                'penilai_id', flat=True)),
            {self.manajer.pk})
        resp_get = self.client.get(url)
        self.assertEqual(resp_get.context['butir_total'], jumlah)
        self.assertEqual(resp_get.context['butir_terjawab'], jumlah)
        self.assertContains(resp_get, '%d dari %d butir sudah dijawab' % (jumlah, jumlah))
        isi = resp_get.content.decode().lower()
        self.assertIn('kepatuhan layanan', isi)
        self.assertIn('kesesuaian pengisian', isi)
        self.assertIn('100', isi)

    def test_lembar_draf_menyembunyikan_angka_sampai_semua_butir_dijawab(self):
        buat_sub_kriteria()
        sampel = buat_sampel(self.jalur, self.manajer)
        self.client.force_login(self.manajer)
        url = reverse('akreditasi:cp_audit_lembar', args=[sampel.pk])
        resp = self.client.get(url)
        self.assertContains(resp, 'belum lengkap')
        self.assertContains(resp, '0 dari 4 butir sudah dijawab')
        self.assertContains(resp, 'muncul setelah semua butir dijawab')
        self.client.post(url, self._data_jawaban(self.jalur, 'SESUAI'))
        resp = self.client.get(url)
        self.assertNotContains(resp, 'belum lengkap')
        self.assertNotContains(resp, 'muncul setelah semua butir dijawab')

    def test_post_tidak_tanpa_kategori_ditolak_400(self):
        buat_sub_kriteria()
        sampel = buat_sampel(self.jalur, self.manajer)
        butir = self._butir_berlaku(self.jalur)[0]
        self.client.force_login(self.manajer)
        resp = self.client.post(
            reverse('akreditasi:cp_audit_lembar', args=[sampel.pk]),
            {'nilai_%d' % butir.pk: 'TIDAK'})
        self.assertEqual(resp.status_code, 400)
        self.assertIn('kategori', resp.content.decode().lower())
        self.assertFalse(AuditJawaban.objects.filter(nilai='TIDAK').exists())

    def test_auditor_kedua_non_manajer_menjawab_tapi_tidak_bisa_final(self):
        buat_sub_kriteria()
        sampel = buat_sampel(
            self.jalur, self.manajer, auditor_kedua=self.asesor)
        butir = self._butir_berlaku(self.jalur)[0]
        self.client.force_login(self.asesor)
        url = reverse('akreditasi:cp_audit_lembar', args=[sampel.pk])
        resp = self.client.post(url, {
            'nilai_%d' % butir.pk: 'SESUAI',
            'tarif_acuan': '1',
            'biaya_riil': '1',
            'catatan': 'diubah auditor kedua',
        })
        self.assertEqual(resp.status_code, 302)
        jawaban = AuditJawaban.objects.get(sampel=sampel, sub_kriteria=butir)
        self.assertEqual(jawaban.nilai, 'SESUAI')
        self.assertEqual(jawaban.penilai_id, self.asesor.pk)
        sampel.refresh_from_db()
        self.assertEqual(sampel.tarif_acuan, Decimal('1000000'))
        self.assertEqual(sampel.biaya_riil, Decimal('1000000'))
        self.assertEqual(sampel.catatan or '', '')
        resp = self.client.post(reverse('akreditasi:cp_audit_final', args=[sampel.pk]))
        self.assertEqual(resp.status_code, 403)
        sampel.refresh_from_db()
        self.assertEqual(sampel.status, 'DRAFT')

    def test_lembar_final_terkunci_dan_post_ditolak(self):
        buat_sub_kriteria()
        sampel = buat_sampel(self.jalur, self.manajer, status='FINAL')
        self.client.force_login(self.manajer)
        url = reverse('akreditasi:cp_audit_lembar', args=[sampel.pk])
        resp = self.client.get(url)
        self.assertEqual(resp.status_code, 200)
        self.assertContains(resp, 'disabled')
        self.assertNotContains(resp, '/final/')
        resp = self.client.post(url, self._data_jawaban(self.jalur, 'SESUAI'))
        self.assertEqual(resp.status_code, 400)
        self.assertContains(resp, 'Audit sudah final dan terkunci.', status_code=400)
        self.assertEqual(AuditJawaban.objects.count(), 0)

    def test_final_gagal_menampilkan_daftar_masalah(self):
        buat_sub_kriteria()
        sampel = buat_sampel(self.jalur, self.manajer, tarif=Decimal('0'))
        self.client.force_login(self.manajer)
        lembar = reverse('akreditasi:cp_audit_lembar', args=[sampel.pk])
        resp = self.client.post(
            reverse('akreditasi:cp_audit_final', args=[sampel.pk]), follow=True)
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.redirect_chain[-1][0], lembar)
        pesan = list(resp.context['messages'])
        self.assertTrue(pesan)
        self.assertTrue(all(m.level == pesan_django.ERROR for m in pesan))
        teks = [str(m) for m in pesan]
        self.assertIn('Butir K1.1 belum dijawab.', teks)
        self.assertTrue(any('tarif acuan' in t for t in teks))
        self.assertContains(resp, 'Butir K1.1 belum dijawab.')
        sampel.refresh_from_db()
        self.assertEqual(sampel.status, 'DRAFT')

    def test_tarik_sampel_membuat_draft_dengan_benih_dan_get_menampilkan_rancangan(self):
        jalur = buat_jalur(kode='CP-DM', prefix=('E11',))
        kunjungan = []
        for i in range(10):
            pasien = Pasien.objects.create(
                no_rm='RM-T%02d' % i, nama_lengkap='Pasien Uji %d' % i,
                jenis_kelamin='L')
            kunjungan.append(KunjunganPasien(
                pasien=pasien, no_kunjungan='KJ-T%02d' % i, jenis_kunjungan='RANAP',
                diagnosa_keluar='E11.9',
                tanggal_masuk=timezone.make_aware(datetime(2026, 3, 1 + (i % 5), 8, 0)),
                tanggal_keluar=timezone.make_aware(
                    datetime(2026, 3, 4 + (i % 5), 12, 0))))
        KunjunganPasien.objects.bulk_create(kunjungan)
        self.client.force_login(self.manajer)
        url = reverse('akreditasi:cp_audit_tarik')
        resp = self.client.get(url, {'dari': '2026-03-01', 'sampai': '2026-03-31'})
        self.assertEqual(resp.status_code, 200)
        self.assertTrue(resp.context['rancangan'])
        self.assertContains(resp, 'CP-DM')
        resp = self.client.post(url, {
            'jalur': str(jalur.pk), 'dari': '2026-03-01', 'sampai': '2026-03-31',
            'n': '3', 'benih': '42'})
        self.assertEqual(resp.status_code, 302)
        self.assertEqual(resp['Location'], reverse('akreditasi:cp_audit_daftar'))
        sampel = AuditKepatuhanCP.objects.filter(jalur=jalur)
        self.assertEqual(sampel.count(), 3)
        self.assertEqual(set(sampel.values_list('status', flat=True)), {'DRAFT'})
        self.assertEqual(set(sampel.values_list('benih_sampel', flat=True)), {42})
        for baris in sampel:
            self.assertTrue(baris.kode_sampel.startswith('CPA-'))
            self.assertEqual(baris.auditor_id, self.manajer.pk)
            self.assertIsNotNone(baris.kunjungan_id)
        self.assertEqual(AuditJawaban.objects.count(), 0)

    def test_nilai_tidak_valid_ditolak_400(self):
        buat_sub_kriteria()
        sampel = buat_sampel(self.jalur, self.manajer)
        butir = self._butir_berlaku(self.jalur)[0]
        self.client.force_login(self.manajer)
        resp = self.client.post(
            reverse('akreditasi:cp_audit_lembar', args=[sampel.pk]),
            {'nilai_%d' % butir.pk: 'MUNGKIN'})
        self.assertEqual(resp.status_code, 400)
        self.assertFalse(AuditJawaban.objects.exists())
