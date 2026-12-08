"""Audit clinical pathway dipindah ke proyek sim-penelitian-cp; ARima tidak lagi memuatnya."""
from django.apps import apps
from django.contrib.auth.models import User
from django.test import TestCase

from accounts.models import UserProfile


class AuditCPDicabutTests(TestCase):
    def setUp(self):
        user = User.objects.create_user('manajer-cabut', password='kata-sandi-uji')
        UserProfile.objects.create(user=user, role='ADMIN_RS')
        self.client.force_login(user)

    def test_rute_audit_cp_tidak_ada(self):
        for path in ('/audit-cp/', '/audit-cp/rekap/', '/audit-cp/jalur/'):
            self.assertEqual(self.client.get(path).status_code, 404, path)

    def test_sidebar_tanpa_audit_cp(self):
        resp = self.client.get('/')
        self.assertEqual(resp.status_code, 200)
        self.assertNotContains(resp, 'Audit Clinical Pathway')
        self.assertNotContains(resp, 'audit-cp')

    def test_model_audit_cp_tidak_terdaftar(self):
        for nama in ('JalurKlinis', 'SubKriteria', 'AuditKepatuhanCP', 'AuditJawaban'):
            with self.assertRaises(LookupError, msg=nama):
                apps.get_model('akreditasi', nama)
