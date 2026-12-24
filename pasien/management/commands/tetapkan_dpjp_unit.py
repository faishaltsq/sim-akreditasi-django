"""Tetapkan satu akun dokter sebagai DPJP kunjungan RAJAL aktif yang belum punya DPJP.

Dipakai operasi produksi 2026-12-24: kunjungan Poli Spesialis Bedah 40/41/43
belum punya DPJP, sehingga Langkah 7-10 (termasuk order penunjang) terkunci.
Keputusan pengguna: tetapkan akun dokter Bedah yang ada lewat operasi tercatat.

Penulisnya tetap ``poli_dpjp.assign_dpjp`` (satu-satunya penulis penugasan),
jadi aturan penetap, profesi dokter, unit episode, dan riwayat penugasan
berlaku sama seperti dari dasbor. Kunjungan yang sudah punya DPJP aktif tidak
disentuh. Bawaan hanya melapor; ``--terapkan`` baru menulis. Aman diulang.
"""
from django.contrib.auth import get_user_model
from django.core.exceptions import PermissionDenied
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from akreditasi.models import UnitKerja
from pasien.models import KunjunganPasien, PenugasanDpjpEpisode
from pasien.services.poli_dpjp import assign_dpjp, eligible_dpjp_accounts, require_dpjp_assigner

#: Kanal sumber; ikut tertulis di ``source_version``.
SOURCE_OPERASI = 'OPERASI_PRODUKSI'

#: Status kunjungan yang sudah ditutup (sama dengan ``_require_assignable_visit``).
STATUS_TUTUP = ('PULANG', 'RUJUK', 'MENINGGAL', 'BATAL')


class Command(BaseCommand):
    help = ('Tetapkan akun dokter sebagai DPJP kunjungan RAJAL aktif tanpa DPJP di satu unit. '
            'Bawaan dry-run; pakai --terapkan untuk menulis.')

    def add_arguments(self, parser):
        parser.add_argument('--unit', required=True, help='Kode unit kerja, mis. POLI-BEDAH.')
        parser.add_argument('--dokter', required=True, help='Username akun dokter.')
        parser.add_argument('--oleh', required=True,
                            help='Username penetap (superuser, admin RS, atau kepala unit itu).')
        parser.add_argument('--terapkan', action='store_true',
                            help='Tulis penugasan (tanpa ini hanya laporan).')

    def handle(self, *args, **options):
        User = get_user_model()
        unit = UnitKerja.objects.filter(code=options['unit']).first()
        if unit is None:
            raise CommandError(f'Unit {options["unit"]!r} tidak ditemukan.')
        dokter = eligible_dpjp_accounts(unit).filter(username=options['dokter']).first()
        if dokter is None:
            raise CommandError(f'{options["dokter"]!r} bukan akun dokter aktif di unit {unit.code}.')
        penetap = User.objects.filter(username=options['oleh'], is_active=True).first()
        if penetap is None:
            raise CommandError(f'Penetap {options["oleh"]!r} tidak ditemukan atau nonaktif.')
        if penetap.pk == dokter.pk:
            raise CommandError('DPJP tidak boleh menetapkan dirinya sendiri.')

        sudah_ber_dpjp = PenugasanDpjpEpisode.objects.filter(is_active=True).values('visit_id')
        kandidat = list(KunjunganPasien.objects
                        .filter(jenis_kunjungan='RAJAL', unit_kerja=unit)
                        .exclude(status__in=STATUS_TUTUP)
                        .exclude(pk__in=sudah_ber_dpjp)
                        .order_by('pk'))

        for k in kandidat:
            try:
                require_dpjp_assigner(penetap, k)
            except PermissionDenied as exc:
                raise CommandError(f'{penetap.username} tidak boleh menetapkan DPJP id={k.pk}: {exc}')
            self.stdout.write(f'- id={k.pk} {k.no_kunjungan} status={k.status}: DPJP -> {dokter.username}')

        if not options['terapkan']:
            self.stdout.write(f'Dry-run: {len(kandidat)} kunjungan akan ditetapkan DPJP-nya. '
                              'Ulangi dengan --terapkan untuk menulis.')
            return

        with transaction.atomic():
            for k in kandidat:
                assign_dpjp(k, dokter, penetap, channel=SOURCE_OPERASI)
        self.stdout.write(self.style.SUCCESS(
            f'{len(kandidat)} kunjungan kini ber-DPJP {dokter.username}.'))
