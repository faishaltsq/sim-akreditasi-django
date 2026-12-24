import re

from django.test import TestCase
from django.urls import reverse

from akreditasi.models import AuditLog, UnitKerja
from akreditasi.tests_utils import make_unit, make_user


class StrukturViewsTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        # Data seed historis sudah berjenjang; kosongkan agar pohon uji deterministik.
        UnitKerja.objects.update(jenjang_proker=None, induk_proker=None, jenjang_proker_manual=False)
        cls.rs = make_unit('T04-RS', 'RS Uji', level=1, jenjang_proker=1)
        cls.bidang = make_unit('T04-BID', 'Bidang Uji', level=2, jenjang_proker=2, induk_proker=cls.rs)
        cls.irin = make_unit('T04-IRIN', 'Instalasi Rawat Inap Uji', jenjang_proker=3,
                             induk_proker=cls.bidang)
        cls.bangsal_a = make_unit('T04-BA', 'Bangsal A Uji', jenjang_proker=4, induk_proker=cls.irin)
        cls.bangsal_b = make_unit('T04-BB', 'Bangsal B Uji', jenjang_proker=4, induk_proker=cls.irin)
        cls.bangsal_mati = make_unit('T04-BX', 'Bangsal Nonaktif Uji', jenjang_proker=4,
                                     induk_proker=cls.irin, is_active=False)
        cls.baru = make_unit('T04-BARU', 'Unit Baru Uji')
        cls.admin = make_user('t04_admin', 'ADMIN_RS')
        cls.kepala_a = make_user('t04_kepala_a', 'KEPALA_UNIT', unit=cls.bangsal_a)

    def anak(self, **params):
        return self.client.get(reverse('akreditasi:proker_struktur_anak'), params)

    def ubah(self, **data):
        return self.client.post(reverse('akreditasi:proker_struktur_ubah'), data)

    # ubah struktur
    def test_struktur_hanya_admin_ubah(self):
        self.client.force_login(self.kepala_a)
        resp = self.ubah(unit=self.baru.pk, jenjang=4, induk=self.irin.pk)
        self.assertEqual(resp.status_code, 403)
        self.baru.refresh_from_db()
        self.assertFalse(self.baru.jenjang_proker_manual)
        self.assertIsNone(self.baru.jenjang_proker)

        self.client.force_login(self.admin)
        resp = self.ubah(unit=self.baru.pk, jenjang=4, induk=self.irin.pk)
        self.assertEqual(resp.status_code, 302)
        self.baru.refresh_from_db()
        self.assertTrue(self.baru.jenjang_proker_manual)
        self.assertEqual(self.baru.jenjang_proker, 4)
        self.assertEqual(self.baru.induk_proker_id, self.irin.pk)

    def test_ubah_mencatat_audit_log(self):
        self.client.force_login(self.admin)
        self.ubah(unit=self.baru.pk, jenjang=4, induk=self.irin.pk)
        log = AuditLog.objects.get(model_name='UnitKerja', object_repr__contains='T04-BARU')
        self.assertEqual(log.aksi, 'UPDATE')
        self.assertEqual(log.user, self.admin)
        self.assertIn('T04-IRIN', log.detail)
        self.assertIn('4', log.detail)

    def test_ubah_hanya_post(self):
        self.client.force_login(self.admin)
        resp = self.client.get(reverse('akreditasi:proker_struktur_ubah'))
        self.assertEqual(resp.status_code, 405)

    def test_ubah_siklus_ditolak(self):
        self.client.force_login(self.admin)
        resp = self.ubah(unit=self.irin.pk, jenjang=4, induk=self.bangsal_a.pk, )
        self.assertEqual(resp.status_code, 302)
        pesan = [str(m) for m in resp.wsgi_request._messages]
        self.assertTrue(any('Jenjang induk harus lebih kecil' in m or 'siklus' in m for m in pesan), pesan)
        self.irin.refresh_from_db()
        self.assertEqual(self.irin.jenjang_proker, 3)
        self.assertEqual(self.irin.induk_proker_id, self.bidang.pk)
        self.assertFalse(self.irin.jenjang_proker_manual)
        self.assertFalse(AuditLog.objects.filter(model_name='UnitKerja').exists())

    def test_ubah_masukan_tidak_valid_ditolak(self):
        self.client.force_login(self.admin)
        for data in ({'unit': 'x', 'jenjang': 4, 'induk': self.irin.pk},
                     {'unit': self.baru.pk, 'jenjang': 'abc', 'induk': self.irin.pk},
                     {'unit': self.baru.pk, 'jenjang': 4, 'induk': 'zz'},
                     {'unit': 999999, 'jenjang': 4, 'induk': self.irin.pk}):
            resp = self.ubah(**data)
            self.assertEqual(resp.status_code, 302, data)
        self.baru.refresh_from_db()
        self.assertIsNone(self.baru.jenjang_proker)

    # halaman struktur
    def test_struktur_get_tidak_menulis(self):
        self.client.force_login(self.admin)
        sebelum = list(UnitKerja.objects.order_by('pk').values_list(
            'pk', 'jenjang_proker', 'induk_proker_id', 'jenjang_proker_manual'))
        resp = self.client.get(reverse('akreditasi:proker_struktur'))
        self.assertEqual(resp.status_code, 200)
        sesudah = list(UnitKerja.objects.order_by('pk').values_list(
            'pk', 'jenjang_proker', 'induk_proker_id', 'jenjang_proker_manual'))
        self.assertEqual(sebelum, sesudah)
        self.assertFalse(AuditLog.objects.exists())

    def test_admin_melihat_pohon_dan_formulir_ubah(self):
        self.client.force_login(self.admin)
        html = self.client.get(reverse('akreditasi:proker_struktur')).content.decode()
        self.assertIn('T04-BID', html)
        self.assertIn('T04-BA', html)
        self.assertIn(reverse('akreditasi:proker_struktur_ubah'), html)

    def test_kepala_unit_melihat_lingkup_tanpa_formulir(self):
        self.client.force_login(self.kepala_a)
        resp = self.client.get(reverse('akreditasi:proker_struktur'))
        self.assertEqual(resp.status_code, 200)
        html = resp.content.decode()
        self.assertIn('Bangsal A Uji', html)
        self.assertNotIn('Bangsal B Uji', html)
        self.assertNotIn(reverse('akreditasi:proker_struktur_ubah'), html)

    def test_struktur_butuh_login(self):
        resp = self.client.get(reverse('akreditasi:proker_struktur'))
        self.assertEqual(resp.status_code, 302)
        self.assertIn('login', resp['Location'])

    # JSON anak
    def test_anak_json_mengikuti_lingkup(self):
        self.client.force_login(self.kepala_a)
        resp = self.anak(induk=self.irin.pk, jenjang=4)
        self.assertEqual(resp.status_code, 200)
        kode = [u['kode'] for u in resp.json()['unit']]
        self.assertEqual(kode, ['T04-BA'])
        self.assertEqual(set(resp.json()['unit'][0]), {'id', 'kode', 'nama'})

    def test_anak_json_admin_semua_tanpa_nonaktif(self):
        self.client.force_login(self.admin)
        kode = [u['kode'] for u in self.anak(induk=self.irin.pk, jenjang=4).json()['unit']]
        self.assertEqual(kode, ['T04-BA', 'T04-BB'])
        self.assertNotIn('T04-BX', kode)

    def test_anak_json_induk_tak_ada_atau_luar_lingkup_kosong(self):
        self.client.force_login(self.kepala_a)
        self.assertEqual(self.anak(induk=999999, jenjang=4).json(), {'unit': []})
        # Leluhur unit sendiri tampil sebagai jalur, sama seperti pilihan berantai di halaman.
        self.assertEqual(
            [u['kode'] for u in self.anak(induk=self.bidang.pk, jenjang=3).json()['unit']],
            ['T04-IRIN'])
        lain = make_unit('T04-BID2', 'Bidang Lain Uji', level=2, jenjang_proker=2, induk_proker=self.rs)
        make_unit('T04-INS2', 'Instalasi Lain Uji', jenjang_proker=3, induk_proker=lain)
        self.assertEqual(self.anak(induk=lain.pk, jenjang=3).json(), {'unit': []})

    def test_anak_json_parameter_tidak_valid_400(self):
        self.client.force_login(self.admin)
        for params in ({'jenjang': 'abc', 'induk': self.irin.pk},
                       {'jenjang': 5, 'induk': self.irin.pk},
                       {'jenjang': 0, 'induk': self.irin.pk},
                       {'jenjang': 4, 'induk': 'zz'},
                       {'jenjang': 4}):
            resp = self.anak(**params)
            self.assertEqual(resp.status_code, 400, params)
            self.assertIn('error', resp.json())

    def test_anak_json_jenjang_1_tanpa_induk(self):
        self.client.force_login(self.admin)
        kode = [u['kode'] for u in self.anak(jenjang=1).json()['unit']]
        self.assertEqual(kode, ['T04-RS'])

    def test_anak_json_butuh_login(self):
        resp = self.anak(induk=self.irin.pk, jenjang=4)
        self.assertEqual(resp.status_code, 302)
        self.assertIn('login', resp['Location'])

    # partial cascading
    def test_cascading_partial_bawaan_jalur_pengguna(self):
        self.client.force_login(self.kepala_a)
        html = self.client.get(reverse('akreditasi:proker_struktur')).content.decode()
        for n in range(1, 5):
            self.assertIn(f'id="proker-l{n}"', html)
        self.assertIn(reverse('akreditasi:proker_struktur_anak'), html)
        self.assertIn('<noscript>', html)
        self.assertIn('<optgroup', html)
        for n, unit in enumerate([self.rs, self.bidang, self.irin, self.bangsal_a], start=1):
            m = re.search(rf'<select[^>]*id="proker-l{n}".*?</select>', html, re.S)
            self.assertIsNotNone(m, n)
            self.assertRegex(m.group(0), rf'<option value="{unit.pk}"[^>]*selected')
