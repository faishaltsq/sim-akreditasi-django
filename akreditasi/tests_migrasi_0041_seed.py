import importlib
from unittest import mock

from django.apps import apps as django_apps
from django.db.models.signals import post_migrate
from django.test import SimpleTestCase

MODUL = 'akreditasi.migrations.0041_seed_indikator_mutu_renstra'


class SeedMigrasi0041Tests(SimpleTestCase):
    # Receiver post_migrate bawaan (izin, content type) ikut berjalan dan memakai DB.
    databases = {'default'}

    def setUp(self):
        self.modul = importlib.import_module(MODUL)
        self.addCleanup(self._bersihkan_receiver)

    def _bersihkan_receiver(self):
        uid = getattr(self.modul, 'DISPATCH_UID', None)
        if uid:
            post_migrate.disconnect(dispatch_uid=uid)

    def _kirim_post_migrate(self):
        config = django_apps.get_app_config('akreditasi')
        post_migrate.send(
            sender=config, app_config=config, verbosity=0,
            interactive=False, using='default', apps=django_apps, plan=[],
        )

    def test_seed_ditunda_sampai_post_migrate(self):
        with mock.patch('sys.argv', ['manage.py', 'migrate']), \
                mock.patch.object(self.modul, 'call_command') as cmd:
            self.modul.run_seeds(None, None)
            cmd.assert_not_called()

            self._kirim_post_migrate()
            self.assertEqual(
                [c.args[0] for c in cmd.call_args_list],
                ['seed_indikator_mutu_renstra', 'seed_demo_data'],
            )
            for c in cmd.call_args_list:
                self.assertEqual(c.kwargs, {'verbosity': 0})

            self._kirim_post_migrate()
            self.assertEqual(cmd.call_count, 2)

    def test_tidak_mendaftar_saat_test_runner(self):
        with mock.patch('sys.argv', ['manage.py', 'test']), \
                mock.patch.object(self.modul, 'call_command') as cmd:
            self.modul.run_seeds(None, None)
            self._kirim_post_migrate()
            cmd.assert_not_called()
