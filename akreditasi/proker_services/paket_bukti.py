"""Paket bukti telusur: seluruh bukti satu program kerja, dikelompokkan per elemen penilaian.

Izin tiap bukti mengikuti ``bukti.penyaring_akses`` (aturan yang sama dengan rute unduh). Bukti
yang tidak boleh dibuka hanya dihitung: nama dan isinya tidak keluar dari modul ini. Jumlah
kueri tidak bertambah mengikuti jumlah bukti.
"""
import re
from dataclasses import dataclass, field

from django.db.models import Q
from django.utils import timezone
from django.utils.formats import date_format

from akreditasi.models import EvidenceFile, Framework, RumahSakitProfile, StandardItem
from akreditasi.proker_models import BuktiProker, KegiatanProker, MasalahUnit
from akreditasi.proker_services import bukti as layanan_bukti
from akreditasi.proker_services.dokumen import Bagian, Dokumen, Paragraf, Tabel, _kop
from akreditasi.proker_services.program import warisan

BELUM_TERTAUT = 'Belum tertaut EP'
BELUM_ADA_BUKTI = 'Belum ada bukti'
SUMBER_DIHAPUS = 'Sumber sudah dihapus'


@dataclass
class Butir:
    pk: int
    nama: str
    jenis: str
    tanggal: str
    bisa_dibuka: bool
    sumber_dihapus: bool


@dataclass
class Kelompok:
    #: StandardItem, atau None untuk bukti yang belum tertaut EP.
    ep: StandardItem | None
    butir: list[Butir] = field(default_factory=list)
    tersembunyi: int = 0

    @property
    def jangkar(self):
        return f'ep-{self.ep.pk}' if self.ep else 'ep-tanpa'

    @property
    def jumlah(self):
        return len(self.butir) + self.tersembunyi

    @property
    def kosong(self):
        return not self.jumlah

    @property
    def pesan(self):
        return pesan_tersembunyi(self.tersembunyi)


@dataclass
class Paket:
    kelompok: list[Kelompok]
    #: Bukti berbeda yang boleh dibuka; yang ada di beberapa EP dihitung sekali.
    total: int
    tersembunyi: int

    @property
    def jumlah_ep(self):
        return sum(1 for k in self.kelompok if k.ep)

    @property
    def tanpa_bukti(self):
        return sum(1 for k in self.kelompok if k.ep and k.kosong)


def pesan_tersembunyi(jumlah):
    return f'{jumlah} bukti lain tidak ditampilkan karena hak akses'


def urutan_kode(kode):
    """Kunci urut kode standar: angka dibandingkan sebagai angka (TKRS 2 sebelum TKRS 10)."""
    return [int(p) if p.isdecimal() else p.casefold() for p in re.split(r'(\d+)', kode)]


def _bukti_program(program):
    pemilik = (
        'program', 'masalah__program', 'tor__kegiatan__program',
        'pelaksanaan__kegiatan__program', 'rapat__program', 'data_unit')
    return BuktiProker.objects.filter(
        Q(program=program) | Q(masalah__program=program) | Q(tor__kegiatan__program=program)
        | Q(pelaksanaan__kegiatan__program=program) | Q(rapat__program=program)
        | Q(data_unit__unit_id=program.unit_id, data_unit__tahun=program.tahun - 1)
    ).select_related(
        *(f'{jalur}__unit' for jalur in pemilik), 'salinan_ep__requirement',
    ).order_by('waktu', 'pk')


def _peta(pasangan):
    hasil = {}
    for kunci, nilai in pasangan:
        hasil.setdefault(kunci, set()).add(nilai)
    return hasil


def _ep_per_bukti(program, daftar):
    """``{pk bukti: {pk EP}}`` dari pemiliknya, isian EP-nya, dan salinannya di halaman EP."""
    ep_masalah = _peta(MasalahUnit.ep_terkait.through.objects.filter(
        masalahunit__program=program).values_list('masalahunit_id', 'standarditem_id'))
    ep_kegiatan = _peta(KegiatanProker.ep_terkait.through.objects.filter(
        kegiatanproker__program=program).values_list('kegiatanproker_id', 'standarditem_id'))
    # Berkas yang sama dapat ditautkan lagi dari halaman EP (baris EvidenceFile lain).
    ep_salinan = _peta(EvidenceFile.objects.filter(
        file_url__in={b.file_url for b in daftar if b.file_url}, requirement__isnull=False,
    ).values_list('file_url', 'requirement__standard_item_id'))

    hasil = {}
    for b in daftar:
        ids = set(ep_salinan.get(b.file_url, ()))
        ids |= ep_masalah.get(b.masalah_id, set())
        if b.tor_id:
            ids |= ep_kegiatan.get(b.tor.kegiatan_id, set())
        if b.pelaksanaan_id:
            ids |= ep_kegiatan.get(b.pelaksanaan.kegiatan_id, set())
        if b.ep_terkait_id:
            ids.add(b.ep_terkait_id)
        if b.salinan_ep and b.salinan_ep.requirement:
            ids.add(b.salinan_ep.requirement.standard_item_id)
        hasil[b.pk] = ids
    return hasil


def _butir(bukti):
    jenis = bukti.get_jenis_display()
    if bukti.sumber_data:
        jenis = f'{jenis} {bukti.sumber_data}'
    dihapus = bool(bukti.salinan_ep and bukti.salinan_ep.sumber_dihapus)
    return Butir(
        pk=bukti.pk, nama=bukti.nama, jenis=jenis,
        tanggal=date_format(timezone.localdate(bukti.waktu), 'j M Y'),
        bisa_dibuka=bool(bukti.file_url) and not dihapus, sumber_dihapus=dihapus)


def kumpulkan_bukti(program, user) -> Paket:
    """Bukti program per EP katalog aktif, urut kode; yang belum tertaut di akhir."""
    daftar = list(_bukti_program(program))
    ep_bukti = _ep_per_bukti(program, daftar)
    framework = Framework.active()
    ep_program = {ep.pk for ep in warisan(program)['ep_terkait']}
    items = StandardItem.objects.filter(
        pk__in=ep_program.union(*ep_bukti.values()), category__framework=framework)
    kelompok = {
        ep.pk: Kelompok(ep)
        for ep in sorted(items, key=lambda ep: (urutan_kode(ep.code), ep.pk))}
    tanpa_ep = Kelompok(None)

    boleh = layanan_bukti.penyaring_akses(user)
    total = tersembunyi = 0
    for bukti in daftar:
        butir = _butir(bukti) if boleh(bukti) else None
        total += butir is not None
        tersembunyi += butir is None
        tujuan = [k for pk, k in kelompok.items() if pk in ep_bukti[bukti.pk]] or [tanpa_ep]
        for k in tujuan:
            if butir is None:
                k.tersembunyi += 1
            else:
                k.butir.append(butir)

    hasil = list(kelompok.values())
    if not tanpa_ep.kosong:
        hasil.append(tanpa_ep)
    return Paket(hasil, total, tersembunyi)


def _bagian(kelompok):
    ep = kelompok.ep
    judul = f'{ep.code} - {ep.sub_title}' if ep else BELUM_TERTAUT
    blok = []
    if kelompok.butir:
        blok.append(Tabel(
            ['No', 'Nama bukti', 'Jenis', 'Tanggal'],
            [[str(n), f'{b.nama} ({SUMBER_DIHAPUS})' if b.sumber_dihapus else b.nama,
              b.jenis, b.tanggal] for n, b in enumerate(kelompok.butir, 1)],
            [0.07, 0.57, 0.2, 0.16]))
    if kelompok.tersembunyi:
        blok.append(Paragraf(kelompok.pesan))
    if kelompok.kosong:
        blok.append(Paragraf(BELUM_ADA_BUKTI))
    return Bagian(judul, blok)


def susun_paket_bukti(program, user) -> Dokumen:
    """Indeks untuk dicetak: nama, jenis, dan tanggal per EP, tanpa tautan."""
    paket = kumpulkan_bukti(program, user)
    ringkas = [Paragraf(
        f'{paket.total} bukti, {paket.jumlah_ep} EP, {paket.tanpa_bukti} EP belum ada bukti. '
        f'Disusun {date_format(timezone.localdate(), "j F Y")}.')]
    if paket.tersembunyi:
        ringkas.append(Paragraf(pesan_tersembunyi(paket.tersembunyi)))
    return Dokumen(
        judul=f'Paket Bukti Telusur per EP Tahun {program.tahun}', nomor=program.nomor,
        kop=_kop(program, RumahSakitProfile.objects.first()),
        bagian=[Bagian('Ringkasan', ringkas), *map(_bagian, paket.kelompok)])
