"""Perubahan isi yang dicatat unit (pelaksanaan, rapat, RTL): jejak audit dan cegah saling timpa.

Formulir membawa sidik isi yang dimuatnya. Bila saat disimpan isi di database sudah lain, simpan
ditolak, supaya perubahan orang lain tidak hilang tanpa diketahui.
"""
import hashlib
import json

from akreditasi.models import AuditLog
from akreditasi.proker_services.kesiapan import nama_tampil


class IsiDiubah(Exception):
    """Isi sudah diubah sesudah formulir dimuat; pesan siap tampil."""


def sidik_isi(obj, kolom) -> str:
    """Sidik nilai ``kolom``; kosong bila barisnya belum ada."""
    if obj is None or obj.pk is None:
        return ''
    nilai = json.dumps([(f, getattr(obj, f)) for f in sorted(kolom)], default=str)
    return hashlib.sha256(nilai.encode()).hexdigest()[:16]


def sidik_teks(teks) -> str:
    """Sidik satu isian teks; baris baru disamakan dulu."""
    teks = teks.replace('\r\n', '\n').replace('\r', '\n')
    return hashlib.sha256(teks.encode('utf-8', 'surrogatepass')).hexdigest()[:16]


def sidik_ai(teks) -> str:
    """SHA-256 penuh satu usulan AI; baris baru dan spasi tepi disamakan dulu."""
    teks = teks.replace('\r\n', '\n').replace('\r', '\n').strip()
    return hashlib.sha256(teks.encode('utf-8', 'surrogatepass')).hexdigest()


def hash_ai_kiriman(post) -> dict:
    """{isian: hash usulan} dari isian ``ai_hash_<isian>`` satu formulir."""
    return {k[len('ai_hash_'):]: v for k, v in post.items() if k.startswith('ai_hash_') and v}


def repr_log(sebutan, pk) -> str:
    """``AuditLog.object_repr`` berakhiran id, agar pengubah terakhir dapat dicari."""
    return f'{sebutan[:230]} (#{pk})'


def nama_pengubah(obj, aksi=None, kolom='') -> str:
    """Pelaku entri AuditLog terbaru ``obj``; ``aksi`` membatasi ke satu jenis aksi, ``kolom``
    ke entri yang sebutannya berakhir dengan nama kolom itu."""
    akhiran = f' {kolom} (#{obj.pk})' if kolom else f'(#{obj.pk})'
    log = AuditLog.objects.filter(
        model_name=type(obj).__name__, object_repr__endswith=akhiran,
        **({'aksi': aksi} if aksi else {}),
    ).select_related('user__profile').order_by('-pk').first()
    return nama_tampil(log.user) if log and log.user else 'pengguna lain'


def periksa_sidik(obj, isi, sidik, apa):
    """Tolak bila ``obj`` berubah sejak formulir dimuat; panggil di bawah kunci program.

    ``sidik`` None berarti pemanggil tidak memakai formulir. Isi yang sama persis dengan yang
    tersimpan (klik ganda) tidak ditolak. Sidik terisi tanpa ``obj`` berarti baris yang dimuat
    formulir sudah dihapus: ditolak agar tidak dibuat lagi.
    """
    if sidik is None:
        return
    if obj is None:
        if sidik:
            raise IsiDiubah(
                f'{apa} ini sudah dihapus sesudah formulir dimuat. Muat ulang halaman; isian '
                'Anda masih ada di bawah.')
        return
    if all(getattr(obj, f) == v for f, v in isi.items()) or sidik == sidik_isi(obj, isi):
        return
    raise IsiDiubah(
        f'{apa} ini baru saja diubah oleh {nama_pengubah(obj)}. Muat ulang untuk melihat '
        'isinya; isian Anda masih ada di bawah.')


def rincian_perubahan(obj, lama) -> str:
    """``"Kolom: lama -> baru; ..."`` untuk nilai ``lama`` yang berbeda; kosong bila sama."""
    def tampil(nilai):
        if isinstance(nilai, list):
            nilai = ' | '.join(nilai)
        return '-' if nilai in (None, '') else nilai

    return '; '.join(
        f'{obj._meta.get_field(f).verbose_name}: {tampil(v)} -> {tampil(getattr(obj, f))}'
        for f, v in lama.items() if getattr(obj, f) != v)
