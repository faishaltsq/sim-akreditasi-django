"""Cetak kesiapan data Poli Jantung tanpa menulis apa pun.

Dipakai pada Fase 0 audit: setiap baris berbentuk ``nama: jumlah`` dan angka
nol berarti data belum tersedia, bukan kegagalan perintah. Perintah ini hanya
menjalankan SELECT, tanpa create, update, atau delete.
"""

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand
from django.db.models import Exists, OuterRef, Q
from django.utils import timezone

from klinis.models import (
    KasusTindakan,
    LayananProfesional,
    ProfessionalCareGrant,
    TarifPenunjang,
)
from klinis.services.penunjang_catalogue import orderable_items
from pasien.models import KunjunganPasien, PenugasanDpjpEpisode, PharmacyServiceGrant
from pasien.services.poli_dpjp import DOKTER_PROFESSIONS

#: Unit lingkup pemeriksaan.
KODE_UNIT = 'POLI-JANTUNG'
#: Status kunjungan yang masih berjalan.
STATUS_AKTIF = ('DAFTAR', 'ASESMEN')
#: Kapabilitas grant yang membolehkan pencatatan CPPT.
CAPABILITY_CPPT = 'SUPPORT_SERVICE'


def hitung_akun_dokter_aktif():
    """Akun dokter aktif yang dapat ditugaskan sebagai DPJP."""
    return get_user_model().objects.filter(
        is_active=True,
        profile__profesi__in=DOKTER_PROFESSIONS,
    ).count()


def hitung_kunjungan_tanpa_dpjp(today):
    """Kunjungan jantung aktif yang belum punya penugasan DPJP hari ini."""
    penugasan = PenugasanDpjpEpisode.objects.filter(
        visit=OuterRef('pk'),
        unit_id=OuterRef('unit_kerja_id'),
        is_active=True,
        valid_from__lte=today,
        valid_until__gte=today,
    )
    return (
        KunjunganPasien.objects
        .filter(
            jenis_kunjungan='RAJAL',
            unit_kerja__code=KODE_UNIT,
            status__in=STATUS_AKTIF,
        )
        .annotate(ada_dpjp=Exists(penugasan))
        .filter(ada_dpjp=False)
        .count()
    )


def hitung_layanan_ditinjau():
    """Layanan profesional yang sudah ditinjau, ditandai penyetuju terisi."""
    return LayananProfesional.objects.filter(
        is_active=True, reviewed_by__isnull=False,
    ).count()


def hitung_grant_cppt(today):
    """Grant pencatatan CPPT yang berlaku hari ini pada unit poli jantung."""
    return ProfessionalCareGrant.objects.filter(
        unit__code=KODE_UNIT,
        capability=CAPABILITY_CPPT,
        is_active=True,
        valid_from__lte=today,
        valid_until__gte=today,
    ).count()


def hitung_item_penunjang():
    """Item penunjang yang dapat diorder lewat katalog."""
    return orderable_items().count()


def hitung_tarif_penunjang():
    """Baris tarif penunjang yang nominalnya sudah ditetapkan."""
    return TarifPenunjang.objects.count()


def hitung_tarif_tindakan_poli():
    """Baris tindakan poli jantung yang punya nominal umum atau BPJS."""
    return (
        KasusTindakan.objects
        .filter(kasus__kelompok__unit_kerja__code=KODE_UNIT)
        .filter(Q(tarif_umum__isnull=False) | Q(tarif_bpjs__isnull=False))
        .count()
    )


def hitung_depo_farmasi():
    """Unit depo yang punya penugasan farmasi, sama dengan pilihan depo di resep."""
    return PharmacyServiceGrant.objects.values('unit_id').distinct().count()


class Command(BaseCommand):
    help = 'Cetak jumlah data yang dibutuhkan Poli Jantung; hanya membaca.'
    #: Laporan harus berisi baris perintah ini saja, tanpa keluaran pemeriksaan.
    requires_system_checks = []

    def handle(self, *args, **options):
        today = timezone.localdate()
        laporan = (
            ('akun dokter aktif', hitung_akun_dokter_aktif()),
            ('kunjungan jantung aktif tanpa dpjp', hitung_kunjungan_tanpa_dpjp(today)),
            ('layanan profesional aktif ditinjau', hitung_layanan_ditinjau()),
            ('grant cppt di unit', hitung_grant_cppt(today)),
            ('item penunjang dapat diorder', hitung_item_penunjang()),
            ('tarif penunjang', hitung_tarif_penunjang()),
            ('tarif tindakan poli', hitung_tarif_tindakan_poli()),
            ('depo farmasi', hitung_depo_farmasi()),
        )
        for nama, jumlah in laporan:
            self.stdout.write(f'{nama}: {jumlah}')
