"""Operasi sekali jalan: hapus dua bukti uji unggah produksi Fase 3C.

Sasarannya tetap di kode; tidak ada argumen untuk menambah atau mengubahnya. Tanpa
``--jalankan`` perintah hanya menampilkan apa yang akan dihapus.
"""
import os

from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from akreditasi import unggah_langsung as ul
from akreditasi.models import AuditLog, EvidenceFile
from akreditasi.proker_models import BuktiProker
from akreditasi.supabase_auth import VAR_KUNCI_SERVICE

PENGUNGGAH = 'uji.pj.bangsal'
SASARAN = (
    'proker-bukti/82a6c8027637_Contoh_uji_unggah_6_MB_m.pdf',
    'proker-bukti/23b6408648b9_Contoh_uji_unggah_20_MB.mp4',
)


class Command(BaseCommand):
    help = 'Menghapus dua berkas uji unggah Program Kerja (bawaan: simulasi).'

    def add_arguments(self, parser):
        parser.add_argument('--jalankan', action='store_true',
                            help='Benar-benar menghapus. Tanpa ini hanya simulasi.')

    def handle(self, *args, **options):
        jalankan = options['jalankan']
        semua = list(BuktiProker.objects.filter(path__in=SASARAN)
                     .select_related('diunggah_oleh').order_by('pk'))
        if not semua:
            self.stdout.write('Tidak ada berkas uji yang tersisa.')
            return
        # Semua baris diperiksa dulu: satu saja yang janggal, tidak ada yang dihapus.
        for obj in semua:
            if obj.diunggah_oleh is None or obj.diunggah_oleh.username != PENGUNGGAH:
                raise CommandError(
                    f'Bukti pk={obj.pk} memakai path berkas uji tetapi pengunggah bukan '
                    f'{PENGUNGGAH}. Tidak ada yang dihapus.')
            # Salinan di halaman EP memakai objek yang sama.
            if EvidenceFile.objects.filter(file_url=obj.file_url).exists():
                raise CommandError(
                    f'Bukti pk={obj.pk} masih tampil di halaman EP. Tidak ada yang dihapus.')
        if jalankan:
            self._periksa_penyimpanan(semua)
        else:
            self.stdout.write('Simulasi (tidak menghapus). Gunakan --jalankan untuk menghapus.')
            try:
                self._periksa_penyimpanan(semua)
            except CommandError as exc:
                self.stdout.write(f'PERINGATAN: {exc}')
            else:
                self.stdout.write('Penyimpanan siap.')

        for path in SASARAN:
            baris = [obj for obj in semua if obj.path == path]
            if not baris:
                continue
            if jalankan:
                self._hapus(path, baris)
            for obj in baris:
                self.stdout.write(
                    f'pk={obj.pk} nama={obj.nama} ukuran={obj.ukuran} byte: '
                    f"{'dihapus' if jalankan else 'akan dihapus'}")

    def _periksa_penyimpanan(self, semua):
        # Kunci anon bisa membalas "tidak ada" untuk objek yang masih tersimpan.
        if not any(os.environ.get(nama, '').strip() for nama in VAR_KUNCI_SERVICE):
            raise CommandError(
                f'{VAR_KUNCI_SERVICE[0]} belum diatur. Tidak ada yang dihapus.')
        konfigurasi = ul._konfigurasi()
        if konfigurasi is None or not ul._bucket():
            raise CommandError(
                'SUPABASE_URL, SUPABASE_KEY, atau SUPABASE_BUCKET belum diatur. '
                'Tidak ada yang dihapus.')
        # Proyek atau bucket yang salah juga membalas "tidak ada"; URL tercatat harus sama persis.
        dasar = konfigurasi[0]
        for obj in semua:
            if obj.file_url != ul._url_publik(dasar, obj.path):
                raise CommandError(
                    f'URL bukti pk={obj.pk} tidak cocok dengan alamat dan bucket yang diatur. '
                    'Tidak ada yang dihapus.')

    def _hapus(self, path, baris):
        try:
            ul.hapus_objek(path)
        except ul.HapusGagal as exc:
            raise CommandError(
                f'Gagal menghapus objek {path} ({exc}). Barisnya tidak dihapus.') from None
        with transaction.atomic():
            for obj in baris:
                AuditLog.objects.create(
                    user=None, aksi='DELETE', model_name='BuktiProker',
                    object_repr=f'Bukti {obj.jenis} - {obj.nama}'[:250],
                    detail=f'Berkas uji unggah dihapus (pk={obj.pk}, path={path}) '
                           'lewat hapus_berkas_uji_proker')
            BuktiProker.objects.filter(
                pk__in=[obj.pk for obj in baris], path=path,
                diunggah_oleh__username=PENGUNGGAH).delete()
