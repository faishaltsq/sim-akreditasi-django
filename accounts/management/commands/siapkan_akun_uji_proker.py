"""Menyiapkan enam akun uji alur Program Kerja (``uji.*``) dan dua penugasan PMKP.

Produksi belum punya kepala unit, sehingga alur susun, setujui, tetapkan, dan validasi tidak dapat
diuji. Jalankan setelah ``petakan_jenjang_proker``.

Akun bukan superuser dan bukan staf. Sandi hanya dibaca dari variabel lingkungan
``AKUN_UJI_PASSWORD`` dan tidak pernah dicetak. Aman diulang: tiap akun dikembalikan persis ke
keadaan di tabel ``AKUN`` dan ``TUGAS``; penugasan lain milik akun uji diakhiri.
``--nonaktifkan`` menutup keenam akun tanpa menghapus apa pun dan tanpa sandi.
Akun staf atau superuser yang kebetulan memakai salah satu nama itu tidak pernah diubah.
"""
import os

from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone

from accounts.models import UserProfile
from akreditasi.models import UnitKerja
from akreditasi.proker_models import PenugasanPMKP

ENV_SANDI = 'AKUN_UJI_PASSWORD'
MIN_PANJANG = 12

# username: (role, kode unit, nama)
AKUN = {
    'uji.dirut': ('KEPALA_UNIT', 'DIRUT', 'Uji Direktur Utama'),
    'uji.kabid.yanmed': ('KEPALA_UNIT', 'BID-YANMED', 'Uji Kepala Bidang Yanmed'),
    'uji.ka.irin': ('KEPALA_UNIT', 'IRIN', 'Uji Kepala IRIN'),
    'uji.ka.irj': ('KEPALA_UNIT', 'IRJ', 'Uji Kepala IRJ'),
    'uji.pj.bangsal': ('STAF_NAKES', 'BANGSAL-DEWASA', 'Uji PJ PMKP Bangsal Dewasa'),
    'uji.validator.pmkp': ('STAF_NAKES', 'MUTU-PEL', 'Uji Validator PMKP'),
}
# (username, kode unit, peran)
TUGAS = (
    ('uji.pj.bangsal', 'BANGSAL-DEWASA', 'PJ_PMKP_UNIT'),
    ('uji.validator.pmkp', 'BID-YANMED', 'VALIDATOR_DATA'),
)


def _istimewa(user):
    return user.is_staff or user.is_superuser


class Command(BaseCommand):
    help = f'Membuat, memperbarui, atau menutup akun uji Program Kerja; sandi dari env {ENV_SANDI}.'

    def add_arguments(self, parser):
        parser.add_argument('--nonaktifkan', action='store_true',
                            help='Tutup keenam akun uji dan akhiri penugasannya.')

    @transaction.atomic
    def handle(self, *args, **options):
        if options['nonaktifkan']:
            self._nonaktifkan()
        else:
            self._siapkan()

    def _siapkan(self):
        User = get_user_model()
        sandi = os.environ.get(ENV_SANDI, '')
        if len(sandi) < MIN_PANJANG:
            raise CommandError(
                f'Variabel lingkungan {ENV_SANDI} wajib diisi minimal {MIN_PANJANG} karakter.')

        kode_unit = {kode for _, kode, _ in AKUN.values()} | {kode for _, kode, _ in TUGAS}
        units = {u.code: u for u in UnitKerja.objects.filter(code__in=kode_unit)}
        hilang = sorted(kode_unit - set(units))
        if hilang:
            raise CommandError(f'Unit kerja tidak ditemukan: {", ".join(hilang)}.')

        istimewa = sorted(u.username for u in User.objects.filter(username__in=AKUN) if _istimewa(u))
        if istimewa:
            raise CommandError(
                f'Akun staf atau superuser tidak boleh dipakai sebagai akun uji: {", ".join(istimewa)}.')

        for username, (_, _, nama) in AKUN.items():
            try:
                validate_password(sandi, user=User(username=username, first_name=nama))
            except ValidationError as exc:
                raise CommandError(
                    f'Sandi ditolak validator untuk {username}: ' + ' '.join(exc.messages)) from None

        akun = {}
        for username, (role, kode, nama) in AKUN.items():
            user, baru = User.objects.get_or_create(username=username)
            user.first_name, user.last_name = nama, ''
            user.is_active = True
            user.is_staff = False
            user.is_superuser = False
            user.set_password(sandi)
            user.save()
            user.groups.clear()
            user.user_permissions.clear()

            profil, _ = UserProfile.objects.get_or_create(user=user)
            profil.role = role
            profil.profesi = ''
            profil.unit_kerja = units[kode]
            profil.full_name = f'{nama} (akun uji)'
            profil.jabatan = f'{nama} - akun uji'
            profil.is_active_member = True
            profil.custom_permissions = {}
            profil.save()
            profil.pokja_access.clear()
            akun[username] = user
            self.stdout.write(
                f'{username} {"dibuat" if baru else "diperbarui"}: role {role}, unit {kode}.')

        sah = []
        for username, kode, peran in TUGAS:
            tugas, _ = PenugasanPMKP.objects.update_or_create(
                user=akun[username], unit=units[kode], peran=peran,
                defaults={'aktif': True, 'selesai': None})
            sah.append(tugas.pk)
            self.stdout.write(f'Penugasan {username}: {peran} di {kode}.')
        self._akhiri(PenugasanPMKP.objects.filter(user__in=akun.values()).exclude(pk__in=sah))
        self.stdout.write(self.style.SUCCESS(f'{len(akun)} akun uji siap.'))

    def _nonaktifkan(self):
        ditutup = []
        for user in get_user_model().objects.filter(username__in=AKUN).order_by('username'):
            if _istimewa(user):
                self.stdout.write(self.style.WARNING(
                    f'{user.username} dilewati: akun staf atau superuser, periksa manual.'))
                continue
            user.is_active = False
            user.set_unusable_password()
            user.save(update_fields=['is_active', 'password'])
            ditutup.append(user)
            self.stdout.write(f'{user.username} dinonaktifkan.')
        self._akhiri(PenugasanPMKP.objects.filter(user__in=ditutup))
        self.stdout.write(self.style.SUCCESS(f'{len(ditutup)} akun uji ditutup.'))

    def _akhiri(self, penugasan):
        penugasan.filter(aktif=True).update(aktif=False, selesai=timezone.localdate())
