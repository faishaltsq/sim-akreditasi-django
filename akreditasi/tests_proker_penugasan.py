"""Layar penugasan PJ PMKP, pengumpul, dan validator data."""
from datetime import timedelta

from django.test import TestCase
from django.core.cache import cache
from django.urls import reverse
from django.utils import timezone

from akreditasi.models import AuditLog, UnitKerja
from akreditasi.proker_models import PenugasanPMKP
from akreditasi.tests_utils import make_unit, make_user, hitung_kueri


class PenugasanViewsTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        UnitKerja.objects.update(jenjang_proker=None, induk_proker=None, jenjang_proker_manual=False)
        cls.rs = make_unit('T3B3-RS', 'RS Uji', level=1, jenjang_proker=1)
        cls.bangsal = make_unit('T3B3-BA', 'Bangsal Uji', jenjang_proker=4, induk_proker=cls.rs)
        cls.tanpa_jenjang = make_unit('T3B3-TJ', 'Tanpa Jenjang Uji')
        cls.mati = make_unit('T3B3-MT', 'Unit Nonaktif Uji', jenjang_proker=4,
                             induk_proker=cls.rs, is_active=False)
        cls.admin = make_user('t3b3_admin', 'ADMIN_RS')
        cls.kepala = make_user('t3b3_kepala', 'KEPALA_UNIT', unit=cls.bangsal)
        cls.staf = make_user('t3b3_staf', 'STAF_NAKES', full_name='Sari Dewi')
        cls.nonaktif = make_user('t3b3_nonaktif', 'STAF_NAKES')
        cls.nonaktif.is_active = False
        cls.nonaktif.save()

    def setUp(self):
        self.hari_ini = timezone.localdate()
        self.client.force_login(self.admin)

    def data(self, **ubah):
        data = {'user': self.staf.pk, 'unit': self.bangsal.pk, 'peran': 'PJ_PMKP_UNIT',
                'mulai': self.hari_ini.isoformat(), 'selesai': ''}
        data.update(ubah)
        return data

    def simpan(self, **ubah):
        return self.client.post(reverse('akreditasi:proker_penugasan_simpan'), self.data(**ubah))

    def akhiri(self, pid):
        return self.client.post(reverse('akreditasi:proker_penugasan_akhiri', args=[pid]))

    def layar(self):
        return self.client.get(reverse('akreditasi:proker_penugasan'))

    def buat(self, user=None, peran='PJ_PMKP_UNIT', **kw):
        return PenugasanPMKP.objects.create(
            user=user or self.staf, unit=self.bangsal, peran=peran, **kw)

    def test_simpan_membuat_penugasan_dan_auditlog(self):
        resp = self.simpan()
        self.assertRedirects(resp, reverse('akreditasi:proker_penugasan'))
        p = PenugasanPMKP.objects.get()
        self.assertEqual((p.user, p.unit, p.peran), (self.staf, self.bangsal, 'PJ_PMKP_UNIT'))
        self.assertEqual((p.aktif, p.mulai, p.selesai), (True, self.hari_ini, None))
        log = AuditLog.objects.get(model_name='PenugasanPMKP')
        self.assertEqual((log.aksi, log.user), ('CREATE', self.admin))
        for bagian in ('T3B3-BA', 'PJ PMKP Unit', 't3b3_staf'):
            self.assertIn(bagian, log.object_repr)

    def test_superuser_dan_super_admin_boleh(self):
        super_admin = make_user('t3b3_sa', 'SUPER_ADMIN')
        su = make_user('t3b3_su', 'STAF_NAKES')
        su.is_superuser = True
        su.save()
        for user in (super_admin, su):
            self.client.force_login(user)
            self.assertEqual(self.layar().status_code, 200)

    def test_kepala_unit_403(self):
        p = self.buat()
        self.client.force_login(self.kepala)
        self.assertEqual(self.layar().status_code, 403)
        self.assertEqual(self.simpan(peran='PENGUMPUL_DATA').status_code, 403)
        self.assertEqual(self.akhiri(p.pk).status_code, 403)
        self.assertEqual(self.akhiri(999999).status_code, 403)
        p.refresh_from_db()
        self.assertTrue(p.aktif)
        self.assertEqual(PenugasanPMKP.objects.count(), 1)
        self.assertFalse(AuditLog.objects.filter(model_name='PenugasanPMKP').exists())

    def test_anonim_diarahkan_ke_login(self):
        self.client.logout()
        self.assertEqual(self.layar().status_code, 302)
        self.assertEqual(self.simpan().status_code, 302)
        self.assertFalse(PenugasanPMKP.objects.exists())

    def test_tulis_hanya_lewat_post(self):
        p = self.buat()
        for url in (reverse('akreditasi:proker_penugasan_simpan'),
                    reverse('akreditasi:proker_penugasan_akhiri', args=[p.pk])):
            self.assertEqual(self.client.get(url, self.data()).status_code, 405)
        p.refresh_from_db()
        self.assertTrue(p.aktif)

    def test_selesai_sebelum_mulai_ditolak(self):
        lusa = (self.hari_ini + timedelta(days=2)).isoformat()
        kemarin = (self.hari_ini + timedelta(days=1)).isoformat()  # sebelum mulai, belum lewat
        resp = self.simpan(mulai=lusa, selesai=kemarin)
        self.assertEqual(resp.status_code, 200)
        self.assertFalse(PenugasanPMKP.objects.exists())
        self.assertFalse(AuditLog.objects.filter(model_name='PenugasanPMKP').exists())
        form = resp.context['form']
        self.assertIn('selesai', form.errors)
        html = resp.content.decode()
        self.assertIn('Tanggal selesai tidak boleh sebelum tanggal mulai.', html)
        self.assertIn(f'value="{kemarin}"', html)
        self.assertIn(f'<option value="{self.staf.pk}" selected>', html)
        self.assertIn(f'<option value="{self.bangsal.pk}" selected>', html)

    def test_selesai_yang_sudah_lewat_ditolak(self):  # F6
        lama = self.buat(mulai=self.hari_ini - timedelta(days=30))
        kemarin = self.hari_ini - timedelta(days=1)
        for mulai in (lama.mulai, self.hari_ini):
            resp = self.simpan(mulai=mulai.isoformat(), selesai=kemarin.isoformat())
            self.assertEqual(resp.status_code, 200)
            self.assertEqual(resp.context['form'].errors['selesai'], [
                'Tanggal selesai sudah lewat. Gunakan tombol Akhiri untuk menutup penugasan.'])
        lama.refresh_from_db()
        self.assertEqual((lama.aktif, lama.selesai), (True, None))
        self.assertFalse(AuditLog.objects.filter(model_name='PenugasanPMKP').exists())

    def test_selesai_sama_dengan_mulai_diterima(self):
        self.assertEqual(self.simpan(selesai=self.hari_ini.isoformat()).status_code, 302)
        self.assertEqual(PenugasanPMKP.objects.get().selesai, self.hari_ini)

    def test_penugasan_lama_diaktifkan_kembali(self):
        lama = self.buat(aktif=False, mulai=self.hari_ini - timedelta(days=30),
                         selesai=self.hari_ini - timedelta(days=1))
        self.assertEqual(self.simpan().status_code, 302)
        p = PenugasanPMKP.objects.get()
        self.assertEqual(p.pk, lama.pk)
        self.assertIs(p.aktif, True)
        self.assertEqual((p.mulai, p.selesai), (self.hari_ini, None))
        self.assertEqual(AuditLog.objects.get(model_name='PenugasanPMKP').aksi, 'UPDATE')

    def test_penugasan_aktif_diperbarui_bukan_digandakan(self):
        self.buat()
        akhir = self.hari_ini + timedelta(days=10)
        self.assertEqual(self.simpan(selesai=akhir.isoformat()).status_code, 302)
        self.assertEqual(PenugasanPMKP.objects.get().selesai, akhir)
        self.assertEqual(AuditLog.objects.get(model_name='PenugasanPMKP').aksi, 'UPDATE')

    def test_akhiri_tidak_menghapus_baris(self):
        p = self.buat(mulai=self.hari_ini - timedelta(days=5))
        resp = self.akhiri(p.pk)
        self.assertRedirects(resp, reverse('akreditasi:proker_penugasan'))
        p.refresh_from_db()
        self.assertIs(p.aktif, False)
        self.assertEqual(p.selesai, timezone.localdate())
        log = AuditLog.objects.get(model_name='PenugasanPMKP')
        self.assertEqual((log.aksi, log.user), ('UPDATE', self.admin))
        self.assertIn('t3b3_staf', log.object_repr)

    def test_akhiri_yang_sudah_berakhir_tidak_mengubah(self):
        lalu = self.hari_ini - timedelta(days=3)
        nonaktif = self.buat(aktif=False, selesai=lalu, mulai=lalu)
        lewat = self.buat(peran='PENGUMPUL_DATA', selesai=lalu, mulai=lalu)
        for p, aktif in ((nonaktif, False), (lewat, True)):
            self.assertEqual(self.akhiri(p.pk).status_code, 302)
            p.refresh_from_db()
            self.assertEqual((p.aktif, p.selesai), (aktif, lalu))
        self.assertFalse(AuditLog.objects.filter(model_name='PenugasanPMKP').exists())

    def test_akhiri_id_tidak_dikenal_404(self):
        self.assertEqual(self.akhiri(999999).status_code, 404)

    def test_get_tidak_membuat_baris(self):
        resp = self.layar()
        self.assertEqual(resp.status_code, 200)
        self.assertFalse(PenugasanPMKP.objects.exists())
        self.assertFalse(AuditLog.objects.filter(model_name='PenugasanPMKP').exists())

    def test_pilihan_hanya_akun_aktif_dan_unit_berjenjang(self):
        form = self.layar().context['form']
        pengguna = set(form.fields['user'].queryset)
        self.assertIn(self.staf, pengguna)
        self.assertNotIn(self.nonaktif, pengguna)
        self.assertEqual(list(form.fields['unit'].queryset), [self.bangsal, self.rs])
        label = dict((str(k), v) for k, v in form.fields['user'].choices)
        self.assertEqual(label[str(self.staf.pk)], 'Sari Dewi (t3b3_staf)')
        self.assertEqual(label[str(self.kepala.pk)], 't3b3_kepala (t3b3_kepala)')

    def test_simpan_menolak_akun_nonaktif_dan_unit_tanpa_jenjang(self):
        for ubah, kolom in (({'user': self.nonaktif.pk}, 'user'),
                            ({'unit': self.tanpa_jenjang.pk}, 'unit'),
                            ({'unit': self.mati.pk}, 'unit')):
            resp = self.simpan(**ubah)
            self.assertEqual(resp.status_code, 200)
            self.assertIn(kolom, resp.context['form'].errors)
        self.assertFalse(PenugasanPMKP.objects.exists())

    def test_setiap_isian_berlabel(self):
        html = self.layar().content.decode()
        for nama in ('user', 'unit', 'peran', 'mulai', 'selesai'):
            self.assertIn(f'for="id_{nama}"', html)
            self.assertIn(f'id="id_{nama}"', html)
        self.assertIn(f'value="{self.hari_ini.isoformat()}"', html)

    def test_tanpa_unit_berjenjang_menunjuk_ke_struktur(self):
        UnitKerja.objects.update(jenjang_proker=None, induk_proker=None)
        html = self.layar().content.decode()
        self.assertIn('Belum ada unit berjenjang', html)
        self.assertIn(f'href="{reverse("akreditasi:proker_struktur")}"', html)
        self.assertNotIn('name="peran"', html)

    def test_daftar_status_dan_urutan(self):
        besok = self.hari_ini + timedelta(days=1)
        kemarin = self.hari_ini - timedelta(days=1)
        nonaktif = self.buat(aktif=False)
        lewat = self.buat(peran='PENGUMPUL_DATA', mulai=kemarin, selesai=kemarin)
        nanti = self.buat(peran='VALIDATOR_DATA', mulai=besok)
        aktif = self.buat(user=self.kepala, peran='VALIDATOR_DATA', selesai=self.hari_ini)
        daftar = self.layar().context['daftar']
        status = {p.pk: p.status_tampil for p in daftar}
        self.assertEqual(status, {nonaktif.pk: 'Berakhir', lewat.pk: 'Berakhir',
                                  nanti.pk: 'Belum mulai', aktif.pk: 'Aktif'})
        self.assertEqual({p.pk for p in daftar[:2]}, {nanti.pk, aktif.pk})
        html = self.layar().content.decode()
        self.assertIn('Sari Dewi', html)
        self.assertIn(reverse('akreditasi:proker_penugasan_akhiri', args=[aktif.pk]), html)
        self.assertIn(reverse('akreditasi:proker_penugasan_akhiri', args=[nanti.pk]), html)
        for p in (nonaktif, lewat):
            self.assertNotIn(reverse('akreditasi:proker_penugasan_akhiri', args=[p.pk]), html)

    def test_akun_nonaktif_diberi_status_dan_diurutkan(self):  # F5
        kemarin = self.hari_ini - timedelta(days=1)
        berakhir = self.buat(peran='PENGUMPUL_DATA', mulai=kemarin, selesai=kemarin)
        mati = self.buat(user=self.nonaktif)
        mati_berakhir = self.buat(user=self.nonaktif, peran='VALIDATOR_DATA', aktif=False)
        aktif = self.buat(user=self.kepala, peran='VALIDATOR_DATA')
        resp = self.layar()
        daftar = resp.context['daftar']
        status = {p.pk: p.status_tampil for p in daftar}
        self.assertEqual(status, {aktif.pk: 'Aktif', mati.pk: 'Akun nonaktif',
                                  berakhir.pk: 'Berakhir', mati_berakhir.pk: 'Berakhir'})
        self.assertEqual([p.pk for p in daftar[:2]], [aktif.pk, mati.pk])
        self.assertContains(resp, 'Akun nonaktif')
        self.assertContains(resp, reverse('akreditasi:proker_penugasan_akhiri', args=[mati.pk]))
        self.assertEqual(self.akhiri(mati.pk).status_code, 302)
        mati.refresh_from_db()
        self.assertEqual((mati.aktif, mati.selesai), (False, self.hari_ini))

    def test_hitungan_kueri_tidak_bergantung_pada_umur_cache(self):
        self.buat()
        _, sebelum = hitung_kueri(self.layar)
        cache.clear()  # seperti cache 60 detik atau 5 menit yang habis di antara dua hitungan
        _, sesudah = hitung_kueri(self.layar)
        self.assertEqual(len(sebelum), len(sesudah))

    def test_jumlah_kueri_tetap(self):
        def hitung():
            resp, ctx = hitung_kueri(self.layar)
            self.assertEqual(resp.status_code, 200)
            return len(ctx)

        self.buat()
        sebelum = hitung()
        for i in range(5):
            self.buat(user=make_user(f't3b3_q{i}', 'STAF_NAKES'))
        make_unit('T3B3-Q', 'Unit Kueri Uji', jenjang_proker=4, induk_proker=self.rs)
        self.assertEqual(hitung(), sebelum)

    def test_tautan_menu_dan_kartu_kesiapan(self):
        url = f'href="{reverse("akreditasi:proker_penugasan")}"'
        html = self.client.get(reverse('akreditasi:proker_struktur')).content.decode()
        self.assertEqual(html.count(url), 2)  # menu topbar dan kartu kesiapan
        self.client.force_login(self.kepala)
        html = self.client.get(reverse('akreditasi:proker_struktur')).content.decode()
        self.assertNotIn(url, html)
