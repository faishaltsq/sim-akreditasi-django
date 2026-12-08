"""Menyiapkan satu akun uji DPJP Spesialis Bedah (``uji.dpjp.bedah``).

Produksi belum punya akun dokter untuk unit POLI-BEDAH, sehingga bagian khusus DPJP (asesmen
Langkah 8 dan 10, finalisasi, penjadwalan IBS, consent operasi, daftar periksa) tidak dapat diuji.

Kewenangan DPJP Bedah ditentukan aplikasi dari dua hal, dan hanya itu yang diatur di sini:
  1. Profil: ``profesi`` dokter, ``role`` STAF_NAKES, ``unit_kerja`` POLI-BEDAH.
  2. Penugasan DPJP per kunjungan (``PenugasanDpjpEpisode``). Ini TIDAK dibuat di sini:
     administrasi unit menetapkannya dari dasbor rawat jalan (``rajal_dpjp_simpan``).

Akun bukan superuser dan bukan staf. Sandi hanya dibaca dari variabel lingkungan
``AKUN_UJI_PASSWORD`` dan tidak pernah dicetak. Aman diulang: akun, profil, dan sandi diperbarui.
"""
import os

from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from accounts.models import UserProfile
from akreditasi.models import UnitKerja

USERNAME = 'uji.dpjp.bedah'
KODE_UNIT = 'POLI-BEDAH'
ENV_SANDI = 'AKUN_UJI_PASSWORD'
MIN_PANJANG = 12


class Command(BaseCommand):
    help = f'Membuat atau memperbarui akun uji DPJP Bedah ({USERNAME}); sandi dari env {ENV_SANDI}.'

    @transaction.atomic
    def handle(self, *args, **options):
        User = get_user_model()
        sandi = os.environ.get(ENV_SANDI, '')
        if len(sandi) < MIN_PANJANG:
            raise CommandError(
                f'Variabel lingkungan {ENV_SANDI} wajib diisi minimal {MIN_PANJANG} karakter.')
        unit = UnitKerja.objects.filter(code=KODE_UNIT).first()
        if unit is None:
            raise CommandError(f'Unit kerja {KODE_UNIT} tidak ditemukan.')
        calon = User(username=USERNAME, first_name='Uji DPJP', last_name='Bedah')
        try:
            validate_password(sandi, user=calon)
        except ValidationError as exc:
            raise CommandError('Sandi ditolak validator: ' + ' '.join(exc.messages)) from None

        user, baru = User.objects.get_or_create(
            username=USERNAME, defaults={'first_name': 'Uji DPJP', 'last_name': 'Bedah'})
        user.is_active = True
        user.is_staff = False
        user.is_superuser = False
        user.set_password(sandi)
        user.save()

        profil, _ = UserProfile.objects.get_or_create(user=user)
        profil.role = 'STAF_NAKES'
        profil.profesi = 'DOKTER_SPESIALIS'
        profil.unit_kerja = unit
        profil.full_name = 'dr. Uji DPJP Bedah, Sp.B (akun uji)'
        profil.jabatan = 'Dokter Spesialis Bedah (DPJP) - akun uji'
        profil.is_active_member = True
        profil.custom_permissions = {}
        profil.save()
        profil.pokja_access.clear()

        self.stdout.write(self.style.SUCCESS(
            f'Akun {USERNAME} {"dibuat" if baru else "diperbarui"} (unit {KODE_UNIT}, '
            f'dokter spesialis). Penugasan DPJP per kunjungan ditetapkan administrasi unit.'))
