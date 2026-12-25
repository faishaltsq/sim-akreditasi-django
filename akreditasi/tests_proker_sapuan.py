"""Sapuan keamanan seluruh rute modul Program Kerja (Task 10.1).

Daftar rute dibangkitkan dari ``proker_urls.urlpatterns``; ``RUTE`` memberi setiap rute objek yang
dipakai pada URL dan isian POST. Dua unit kembar (A dan B) diisi data yang sama bentuknya, dan tiap
isian disusun agar BERHASIL bagi pemilik haknya. Dengan begitu penolakan atas permintaan yang sama
(pengguna unit lain, pembaca saja, atau id objek yang ditukar) memang karena pemeriksaan yang
diuji, bukan karena permintaannya salah bentuk.
"""
import datetime as dt
import re
import uuid
from dataclasses import dataclass, field
from io import BytesIO, StringIO
from unittest import mock

from django.apps import apps
from django.conf import settings
from django.contrib.messages import constants, get_messages
from django.core.files.uploadedfile import SimpleUploadedFile
from django.core.management import call_command
from django.db import connection, transaction
from django.shortcuts import resolve_url
from django.test import Client, TestCase, modify_settings
from django.test.utils import CaptureQueriesContext
from django.urls import reverse
from django.utils import timezone
from openpyxl import load_workbook

from akreditasi import proker_urls
from akreditasi import pusat_berkas_regulasi as pbr
from akreditasi.models import (
    Category, EvidenceFile, EvidenceReq, Framework, RumahSakitProfile, StandardItem, UnitKerja,
)
from akreditasi.proker_models import (
    BenchmarkIndikator, BuktiProker, DataUnitTahunan, InstrumenSurvei, ItemRAB, JawabanSurvei,
    KegiatanProker,
    MasalahUnit, PelaksanaanKegiatan, PenugasanPMKP, ProgramIndikator, ProgramKerja, RapatMonev,
    RencanaTindakLanjut, ResponSurvei, TautanSurvei, TorKegiatan, ValidasiDataIndikator,
)
from akreditasi.proker_services import benchmark as layanan_benchmark
from akreditasi.proker_services import rtl as layanan_rtl
from akreditasi.proker_services import survei
from akreditasi.proker_services.data_unit import SKEMA_MANUAL
from akreditasi.proker_services.dokumen_wajib import KATEGORI_BANGSAL
from akreditasi.proker_services.kandidat import kandidat_masalah
from akreditasi.proker_services.perubahan import sidik_isi
from akreditasi.proker_services.program import buat_program
from akreditasi.risiko_models import CatatanIndikator, IndikatorMutu, InsidenKeselamatan
from akreditasi.system_models import SystemConfig
from akreditasi.tests_utils import make_unit, make_user, reset_rate_limit
from akreditasi.unggah_langsung import BerkasTersimpan

TAHUN = 2027
#: Waktu beku selama tes: tahun program berjalan sehingga pelaksanaan dan rapat dapat dicatat.
SEKARANG = timezone.make_aware(dt.datetime(TAHUN, 5, 10, 9))
BERKAS_URL = 'https://berkas.example/'
#: Penanda data unit B; tidak boleh muncul pada jawaban untuk pengguna unit A.
RAHASIA = 'RHSB'
PUBLIK = ('proker_survei_publik', 'proker_survei_terima_kasih')
TABEL_DIABAIKAN = ('django_session', 'cache')


# ------------------------------------------------------------------ tabel rute

@dataclass
class Rute:
    metode: str = 'P'  # 'G', 'P', atau 'GP'
    #: nama parameter URL -> kunci objek pada ``self.o[sisi]`` (atau nilai tetap bukan objek).
    url: dict = field(default_factory=dict)
    #: isian POST; fungsi(objek_sisi) atau daftar fungsi bila satu rute punya beberapa pemilik.
    post: list = field(default_factory=lambda: [lambda o: {}])
    query: object = None  # fungsi(objek_sisi) -> isian GET
    pemilik: str = 'kepala_b'  # pengguna yang berhak atas objek unit B (kendali positif)
    status: str = 'DRAF'  # status kedua program saat rute dicoba
    varian_url: tuple = ()  # pengganti ``url`` tambahan (misalnya bukti per jenis pemilik)


def pk(**lain):
    return {'pk': 'program', **lain}


def uid():
    return {'uid': 'unit'}


def berkas():
    return SimpleUploadedFile('uji.pdf', b'%PDF-1.4\n%%EOF', content_type='application/pdf')


def unggahan(pemilik, kunci=None, **lain):
    """Isian rute unggah untuk satu jenis pemilik bukti."""
    def isi(o):
        data = {'pemilik': pemilik, 'jenis': 'LAINNYA', 'nama': 'uji.pdf', 'ukuran': '100',
                'tiket': 'x', 'kelompok': 'SOP', 'berkas': berkas(), **lain}
        if kunci:
            data['pemilik_id'] = o[kunci]
        return data
    isi.pemilik = pemilik
    return isi


PEMILIK_UNGGAH = [
    unggahan('program'), unggahan('data_unit'), unggahan('dokumen'),
    unggahan('masalah', 'masalah'), unggahan('tor', 'kegiatan'),
    unggahan('pelaksanaan', 'pelaksanaan'), unggahan('rapat', 'rapat'),
]
PEMILIK_UNGGAH_FORMULIR = [f for f in PEMILIK_UNGGAH if f.pemilik != 'dokumen']


def saran_ai(jenis, bidang, kunci=None):
    return lambda o: {'jenis': jenis, 'bidang': bidang, **({'objek': o[kunci]} if kunci else {})}


def kegiatan(**lain):
    return lambda o: {
        'rincian': 'x', 'kelompok': 'MUTU', 'metode': 'LAINNYA', 'masalah': o['masalah'],
        'program_indikator': o['program_indikator'], **lain}


BUKTI = ('bukti_program', 'bukti_masalah', 'bukti_data', 'bukti_tor', 'bukti_pelaksanaan',
         'bukti_rapat')


def bukti(**kw):
    return Rute(url={'bid': BUKTI[0]}, varian_url=tuple({'bid': b} for b in BUKTI[1:]), **kw)


USG = {'u': 3, 's': 3, 'g': 3, 'dampak': 3, 'probabilitas': 3}


def satu(fungsi):
    return [fungsi]


RUTE = {
    'proker_program_daftar': Rute('G'),
    'proker_survei_petugas': Rute('GP', uid(), post=satu(lambda o: o['isian_survei'])),
    'proker_survei_kelola': Rute('G', uid()),
    'proker_survei_tautan_buat': Rute(url=uid()),
    'proker_survei_tautan_toggle': Rute(url={'tid': 'tautan'}, post=satu(lambda o: {'aktif': '0'})),
    'proker_survei_qr': Rute('G', {'tid': 'tautan'}),
    'proker_survei_qr_cetak': Rute('G', {'tid': 'tautan'}),
    'proker_survei_rekap': Rute('G', uid()),
    'proker_survei_catat_indikator': Rute(url=uid(), post=satu(
        lambda o: {'indikator': o['indikator'], 'tahun': TAHUN - 1, 'bulan': 3,
                   'konfirmasi': '1', **o['dilihat']})),
    'proker_survei_terima_kasih': Rute('G'),
    'proker_survei_respons': Rute('G', uid()),
    'proker_survei_keluarkan': Rute(
        url={'rid': 'respons'}, post=satu(lambda o: {'alasan': 'uji'}), pemilik='validator_b'),
    'proker_survei_batalkan': Rute(url={'rid': 'respons_keluar'}, pemilik='validator_b'),
    'proker_survei_kosongkan_saran': Rute(
        url={'rid': 'respons'}, post=satu(lambda o: {'konfirmasi': '1'})),
    'proker_survei_publik': Rute('GP', {'token': 'token'}, post=satu(lambda o: o['isian_survei'])),
    'proker_program_buat': Rute(post=satu(lambda o: {'unit': o['unit'], 'tahun': TAHUN + 1})),
    'proker_program_layar': Rute('G', pk()),
    'proker_program_tahun_berikut': Rute('GP', pk(), status='DISETUJUI'),
    'proker_program_isian': Rute(url=pk(), post=satu(lambda o: {'pendahuluan': 'ubah'})),
    'proker_ai_saran': Rute(url=pk(), post=[
        saran_ai('pendahuluan', 'pendahuluan'), saran_ai('masalah_dokumen', 'uraian', 'masalah'),
        saran_ai('mitigasi', 'mitigasi', 'kegiatan'), saran_ai('tor', 'tujuan', 'kegiatan'),
        saran_ai('profil_indikator', 'tujuan', 'indikator')]),
    'proker_ai_masalah_dokumen': Rute(url=pk(), post=satu(
        lambda o: {'setuju': '1', 'berkas': berkas()})),
    'proker_program_regulasi': Rute(url=pk(), post=satu(lambda o: {'dokumen': o['berkas']})),
    'proker_dokumen_unggah': Rute(url=pk(), post=satu(
        lambda o: {'kelompok': 'SOP', 'berkas': berkas()})),
    'proker_program_aksi': Rute(url=pk(), pemilik='kepala_irin_b', status='DIAJUKAN', post=satu(
        lambda o: {'aksi': 'KEMBALIKAN', 'catatan': 'Catatan pengembalian uji'})),
    'proker_kapasitas': Rute('G', query=lambda o: {'unit': o['unit']}),
    'proker_kapasitas_segarkan': Rute(url=uid(), post=satu(lambda o: {'tahun': '2025'})),
    'proker_dokumen_wajib': Rute('GP', uid(), post=satu(
        lambda o: {'aksi': 'taut', 'kategori': o['kategori'], 'berkas': o['berkas']})),
    'proker_struktur': Rute('G', pemilik='admin'),
    'proker_struktur_ubah': Rute(pemilik='admin', post=satu(
        lambda o: {'unit': o['unit'], 'jenjang': '4', 'induk': o['induk']})),
    'proker_struktur_anak': Rute('G', pemilik='admin',
                                 query=lambda o: {'jenjang': 4, 'induk': o['induk']}),
    'proker_penugasan': Rute('G', pemilik='admin'),
    'proker_penugasan_simpan': Rute(pemilik='admin', post=satu(
        lambda o: {'user': o['user'], 'unit': o['unit'], 'peran': 'PENGUMPUL_DATA',
                   'mulai': '2026-01-01'})),
    'proker_penugasan_akhiri': Rute(url={'pid': 'penugasan'}, pemilik='admin'),
    'proker_data_segarkan': Rute(url=pk()),
    'proker_data_manual': Rute(url=pk(), post=satu(lambda o: {SKEMA_MANUAL[0]: 'isian uji'})),
    'proker_masalah_tambah': Rute(url=pk(), post=satu(lambda o: {'judul': 'baru', **USG})),
    'proker_masalah_jadikan': Rute(url=pk(), post=[
        lambda o: {'kunci': o['kunci_kandidat']},
        lambda o: {'usulan': 'dokumen', 'judul': 'baru', 'sumber_data': '1'}]),
    'proker_masalah_ubah': Rute(url=pk(mid='masalah'), post=satu(
        lambda o: {'judul': 'ubah', **USG})),
    'proker_masalah_hapus': Rute(url=pk(mid='masalah_kosong')),
    'proker_masalah_analisis': Rute(url=pk(mid='masalah'), post=satu(lambda o: {'metode': 'RCA'})),
    'proker_bukti_unggah': Rute(url=pk(), status='DISETUJUI_UNTUK_8', post=[
        *PEMILIK_UNGGAH_FORMULIR]),
    'proker_unggah_tiket': Rute(url=pk(), status='DISETUJUI_UNTUK_8', post=PEMILIK_UNGGAH),
    'proker_unggah_selesai': Rute(url=pk(), status='DISETUJUI_UNTUK_8', post=PEMILIK_UNGGAH),
    'proker_indikator_usul': Rute(url=pk(), post=[
        lambda o: {'indikator': o['indikator_bebas']},
        lambda o: {'indikator': o['indikator_bebas'], 'masalah': o['masalah']}]),
    'proker_indikator_dari_masalah': Rute('GP', pk(mid='masalah'), post=satu(
        lambda o: {'nama_indikator': 'Indikator baru', 'tipe_pengukuran': 'persen',
                   'dimensi_mutu': IndikatorMutu._meta.get_field('dimensi_mutu').choices[0][0],
                   'arah_target': 'MIN', 'target_nilai': '90', 'satuan': '%',
                   'faktor_pengali': '100', 'numerator': 'n', 'denominator': 'd'})),
    'proker_indikator_profil': Rute('GP', pk(iid='indikator'), post=satu(
        lambda o: {'tujuan': 'Tujuan profil uji'})),
    'proker_indikator_target': Rute(url=pk(iid='indikator'), post=satu(
        lambda o: {'tahunan': '95'})),
    'proker_indikator_capaian': Rute(url=pk(iid='indikator_usulan'), post=satu(
        lambda o: {'nilai': '80', 'sumber': 'uji'})),
    'proker_indikator_putus': Rute(url=pk(piid='usulan'), pemilik='kepala_irin_b',
                                   post=satu(lambda o: {'keputusan': 'SETUJUI'})),
    'proker_kegiatan_tambah': Rute(url=pk(), post=satu(kegiatan())),
    'proker_kegiatan_usulan': Rute(url=pk(), post=satu(
        lambda o: {'program_indikator_id': o['program_indikator']})),
    'proker_kegiatan_ubah': Rute(url=pk(kid='kegiatan'), post=satu(kegiatan(rincian='ubah'))),
    'proker_kegiatan_hapus': Rute(url=pk(kid='kegiatan_kosong')),
    'proker_rab_item': Rute(url=pk(kid='kegiatan'), post=satu(
        lambda o: {'uraian': 'x', 'volume': '1', 'satuan': 'x', 'harga_satuan': '1000'})),
    'proker_rab_hapus': Rute(url=pk(rid='rab')),
    'proker_mode_anggaran': Rute(url=pk(), post=satu(lambda o: {'mode_anggaran': 'RUTIN'})),
    'proker_tor': Rute('GP', pk(kid='kegiatan'), post=satu(lambda o: {'tujuan': 'Tujuan uji'})),
    'proker_tor_unggah': Rute(url=pk(kid='kegiatan'),
                              post=satu(lambda o: {'jenis': 'TOR', 'berkas': berkas()})),
    'proker_pelaksanaan_catat': Rute(url=pk(), status='DISETUJUI', post=satu(
        lambda o: {'kegiatan': o['kegiatan'], 'bulan': 2, 'status': 'DILAKUKAN',
                   'tanggal': f'{TAHUN}-02-15'})),
    'proker_pelaksanaan_bukti': Rute(url=pk(plid='pelaksanaan'), status='DISETUJUI',
                                     post=satu(lambda o: {'jenis': 'LAPORAN', 'berkas': berkas()})),
    'proker_pelaksanaan_pdf': Rute('G', {'plid': 'pelaksanaan'}),
    'proker_rapat_catat': Rute(url=pk(), status='DISETUJUI', post=satu(
        lambda o: {'jenis': 'BULANAN', 'periode': '3', 'tanggal': '2027-03-05'})),
    'proker_benchmark_simpan': Rute(url=pk(), post=satu(
        lambda o: {'indikator': o['indikator'], 'tahun': TAHUN - 1, 'metode': 'NASIONAL',
                   'nilai': '90', 'sumber': 'uji'})),
    'proker_benchmark_hapus': Rute(url=pk(bid='benchmark'), post=satu(
        lambda o: {'sidik': o['sidik_benchmark']})),
    'proker_unduh_pdf': Rute('G', pk()),
    'proker_unduh_docx': Rute('G', pk()),
    'proker_unduh_kamus': Rute('G', pk(ekstensi='=pdf')),
    'proker_unduh_rab': Rute('G', pk()),
    'proker_unduh_renop': Rute('G', pk()),
    'proker_unduh_triwulan': Rute('G', pk(tw='=1')),
    'proker_paket_bukti': Rute('G', pk()),
    'proker_unduh_paket_bukti': Rute('G', pk()),
    'proker_unduh_tor': Rute('G', {'kid': 'kegiatan'}),
    'proker_api_grafik': Rute('G', pk(), query=lambda o: {'jenis': 'run',
                                                          'indikator': o['indikator']}),
    'proker_monev': Rute('G', pk()),
    'proker_rtl_buat': Rute(url=pk(), post=[
        lambda o: {'pemicu': 'MANUAL', 'indikator': o['indikator'], 'bulan': 3,
                   'rtl_capa': 'x', 'status': 'TERBUKA'},
        lambda o: {'pemicu': 'INSIDEN_KUNING_MERAH', 'insiden': o['insiden_kuning']}]),
    'proker_rtl_ubah': Rute(url=pk(rid='rtl'), post=satu(
        lambda o: {'rtl_capa': 'ubah', 'status': 'PROSES', 'sidik': o['sidik_rtl']})),
    'proker_validasi_daftar': Rute('G', pk()),
    'proker_validasi_catat': Rute(url=pk(), pemilik='validator_b', post=[
        lambda o: {'indikator': o['indikator'], 'bulan': 2, 'pemicu': 'RUTIN',
                   'pengumpul': o['kepala'].pk, 'populasi': '30', 'sesuai': '30'},
        lambda o: {}]),
    'proker_validasi_sahkan': Rute(url={'vid': 'validasi'}, pemilik='kepala_irin_b'),
    'proker_validasi_bav': Rute('G', {'vid': 'validasi'}),
    'proker_insiden_grading': Rute(url={'iid': 'insiden'},
                                   post=satu(lambda o: {'grading': 'BIRU'})),
    'proker_bukti_unduh': bukti(metode='G'),
    'proker_bukti_ep': bukti(post=satu(lambda o: {'ep': o['ep']})),
    'proker_bukti_hapus': bukti(status='SESUAI_PEMILIK'),
}

#: Rute yang tidak masuk sapuan objek asing, satu per satu beserta alasannya.
TANPA_OBJEK_ASING = {
    'proker_program_daftar': 'tanpa id; daftar disaring menurut lingkup (diuji tidak bocor)',
    'proker_struktur': 'tanpa id; pohon disaring menurut lingkup (diuji tidak bocor)',
    'proker_struktur_anak': 'pilihan berantai; hasil disaring menurut lingkup (diuji tidak bocor)',
    'proker_survei_publik': 'publik tanpa login, hanya lewat token (diuji tersendiri)',
    'proker_survei_terima_kasih': 'publik tanpa login, tanpa data unit (diuji tersendiri)',
}

#: Kiriman yang memang ditolak bagi yang berhak, sehingga tidak punya kendali positif.
TANPA_KENDALI = {
    ('proker_validasi_catat', 1): 'tanpa indikator; menguji hak yang diperiksa tanpa id',
}
#: Rute POST yang berhasil tanpa menulis apa pun.
TANPA_TULISAN = {
    'proker_ai_saran': 'saran AI tidak disimpan',
    'proker_ai_masalah_dokumen': 'usulan AI tidak disimpan',
    'proker_unggah_tiket': 'tiket unggah tidak membuat baris',
}

#: Anak dari program lain pada URL menjawab 404, kecuali rute di bawah: indikator bukan anak
#: program (milik unit), sehingga indikator unit lain ditolak sebagai hak (403) lebih dulu.
KODE_ANAK_ASING = {
    'proker_indikator_profil': 403,
    'proker_indikator_target': 403,
    'proker_indikator_capaian': 403,
}

#: Isian ke program MILIK A yang satu fieldnya ditukar dengan objek unit B:
#: (rute, nomor varian isian, field, kunci objek B, status yang dituntut).
ISIAN_ASING = [
    ('proker_pelaksanaan_catat', 0, 'kegiatan', 'kegiatan', 404),
    ('proker_rtl_buat', 0, 'indikator', 'indikator', 404),
    ('proker_rtl_buat', 1, 'insiden', 'insiden_kuning', 404),
    # Indikator unit lain: ditolak sebagai hak, bukan sebagai anak program.
    ('proker_indikator_usul', 0, 'indikator', 'indikator_bebas', 403),
    ('proker_indikator_usul', 1, 'masalah', 'masalah', 404),
    ('proker_validasi_catat', 0, 'indikator', 'indikator', 404),
    ('proker_survei_catat_indikator', 0, 'indikator', 'indikator', 404),
    ('proker_benchmark_simpan', 0, 'indikator', 'indikator', 404),
    *(('proker_bukti_unggah', n, 'pemilik_id', f.pemilik if f.pemilik != 'tor' else 'kegiatan', 404)
      for n, f in enumerate(PEMILIK_UNGGAH_FORMULIR) if f.pemilik not in ('program', 'data_unit')),
    *((nama, n, 'pemilik_id', f.pemilik if f.pemilik != 'tor' else 'kegiatan', 404)
      for nama in ('proker_unggah_tiket', 'proker_unggah_selesai')
      for n, f in enumerate(PEMILIK_UNGGAH) if f.pemilik not in ('program', 'data_unit', 'dokumen')),
    ('proker_ai_saran', 1, 'objek', 'masalah', 404),
    ('proker_ai_saran', 2, 'objek', 'kegiatan', 404),
    ('proker_ai_saran', 3, 'objek', 'kegiatan', 404),
    ('proker_ai_saran', 4, 'objek', 'indikator', 404),
    # Pilihan formulir dan usulan kegiatan ditolak dengan pesan galat, bukan 404.
    ('proker_kegiatan_tambah', 0, 'masalah', 'masalah', 200),
    ('proker_kegiatan_tambah', 0, 'program_indikator', 'program_indikator', 200),
    ('proker_kegiatan_ubah', 0, 'masalah', 'masalah', 200),
    ('proker_kegiatan_ubah', 0, 'program_indikator', 'program_indikator', 200),
    ('proker_kegiatan_usulan', 0, 'program_indikator_id', 'program_indikator', 302),
]

#: Rute POST yang menolak pembaca-saja tidak dengan 403.
PEMBACA_DITOLAK_DENGAN_PESAN = {
    'proker_program_aksi': 'alur persetujuan menolak setiap bukan pelaku dengan pesan (302)',
    'proker_validasi_sahkan': 'pengesahan menolak setiap bukan pengesah dengan pesan (302)',
}


def padanan_a(pengguna):
    return pengguna.replace('_b', '_a')


def status_nyata(status, isian=None, rute_url=None):
    """Dua status bersyarat: bukti Tahap 8 (pelaksanaan, rapat) hanya berubah pada program yang
    sudah disetujui, pemilik bukti lain hanya pada draf."""
    if status == 'DISETUJUI_UNTUK_8':
        tahap_8 = (isian or {}).get('pemilik') in ('pelaksanaan', 'rapat')
    elif status == 'SESUAI_PEMILIK':
        tahap_8 = (rute_url or {}).get('bid') in ('bukti_pelaksanaan', 'bukti_rapat')
    else:
        return status
    return 'DISETUJUI' if tahap_8 else 'DRAF'


# ------------------------------------------------------------------ data uji

# WhiteNoise memindai seluruh berkas statis setiap kali klien baru dibuat; tidak menyangkut hak.
@modify_settings(MIDDLEWARE={'remove': ['whitenoise.middleware.WhiteNoiseMiddleware']})
class Sapuan(TestCase):
    @classmethod
    def setUpTestData(cls):
        with mock.patch('django.utils.timezone.now', return_value=SEKARANG):
            cls._data_uji()

    @classmethod
    def _data_uji(cls):
        call_command('seed_proker_master', stdout=StringIO())
        # Dua baris pengaturan tunggal dilengkapi saat pertama dibaca; lakukan di sini agar
        # pemeriksaan "tidak menulis" hanya melihat tulisan milik rute.
        RumahSakitProfile.get_default()
        # get_solo menyimpan objek di memori proses; kosongkan agar barisnya pasti dibuat di sini.
        SystemConfig._solo_cache = None
        SystemConfig.get_solo()
        assert SystemConfig.objects.filter(pk=1).exists()
        Framework.objects.update(is_active=False, lifecycle='ARCHIVED')
        pokja = Category.objects.create(
            framework=Framework.objects.create(name='Aktif', version='9999'),
            code='UJI', name='Uji')
        cls.ep = StandardItem.objects.create(
            category=pokja, sub_standard='S', sub_title='T', code='UJI 1 EP a',
            description='Uji')
        EvidenceReq.objects.create(standard_item=cls.ep, category_type='D', title='Dokumen')
        cls.admin = make_user('spu_admin', 'ADMIN_RS')
        cls.o = {}
        for sisi, tanda in (('A', 'SPUA'), ('B', RAHASIA)):
            cls._sisi(sisi, tanda)
        # Instalasi A di bawah IRIN agar bangsal A juga terhitung rawat inap (dokumen wajib).
        UnitKerja.objects.filter(pk=cls.o['A']['induk']).update(induk_proker=cls.o['B']['induk'])
        # Program instalasi A, untuk rekap gabungan RAB.
        cls.program_irin_a = buat_program(
            UnitKerja.objects.get(pk=cls.o['A']['induk']), TAHUN, cls.o['A']['kepala_irin']).pk
        cls.pengguna = {'admin': cls.admin, 'asesor': make_user('spu_asesor', 'ASESOR')}
        for sisi in ('A', 'B'):
            akhiran = sisi.lower()
            cls.pengguna.update({
                f'kepala_{akhiran}': cls.o[sisi]['kepala'],
                f'staf_{akhiran}': cls.o[sisi]['staf'],
                f'kepala_irin_{akhiran}': cls.o[sisi]['kepala_irin'],
                f'validator_{akhiran}': cls.o[sisi]['validator'],
            })

    @classmethod
    def _sisi(cls, sisi, tanda):
        """Satu hierarki lengkap: instalasi, bangsal, pengguna, dan objek tiap jenis."""
        kecil = tanda.lower()
        # Instalasi B memakai kode IRIN agar bangsalnya terhitung rawat inap (dokumen wajib).
        kode_irin = 'IRIN' if sisi == 'B' else f'{tanda}-INS'
        irin = UnitKerja.objects.filter(code=kode_irin).first()
        if irin is None:
            irin = make_unit(kode_irin, f'Instalasi {tanda}', level=3)
        irin.jenjang_proker, irin.is_active = 3, True
        irin.save()
        unit = make_unit(
            f'{tanda}-BGS', f'Bangsal {tanda}', level=4, jenjang_proker=4, induk_proker=irin,
            standar_terkait={'UJI': []})
        kepala = make_user(f'{kecil}_kepala', 'KEPALA_UNIT', unit=unit)
        staf = make_user(f'{kecil}_staf', 'STAF_NAKES', unit=unit)
        kepala_irin = make_user(f'{kecil}_irin', 'KEPALA_UNIT', unit=irin)
        validator = make_user(f'{kecil}_validator', 'STAF_NAKES', unit=unit)
        penugasan = PenugasanPMKP.objects.create(
            user=validator, unit=unit, peran='VALIDATOR_DATA', mulai=dt.date(2025, 1, 1))

        program = buat_program(unit, TAHUN, kepala)
        ProgramKerja.objects.filter(pk=program.pk).update(pendahuluan=f'Pendahuluan {tanda}')
        masalah = MasalahUnit.objects.create(program=program, judul=f'Masalah {tanda}')
        masalah_kosong = MasalahUnit.objects.create(program=program, judul=f'Masalah 2 {tanda}')

        def indikator_baru(nomor):
            return IndikatorMutu.objects.create(
                kode_indikator=f'IMU-{tanda}-{nomor}', nama_indikator=f'Indikator {tanda} {nomor}',
                unit=unit, jenis='IMU', target_nilai=90, arah_target='MIN',
                tipe_pengukuran='persen')

        indikator, indikator_usulan, indikator_bebas = map(indikator_baru, (1, 2, 3))
        pi = ProgramIndikator.objects.create(
            program=program, indikator=indikator, masalah=masalah, status_penetapan='DISETUJUI')
        usulan = ProgramIndikator.objects.create(program=program, indikator=indikator_usulan)
        for bulan in (1, 2):
            CatatanIndikator.objects.create(
                indikator=indikator, tahun=TAHUN - 1, bulan=bulan, nilai_numerator=30,
                nilai_denominator=30)
        keg = KegiatanProker.objects.create(
            program=program, rincian=f'Kegiatan {tanda}', jadwal_bulan=[2])
        keg_kosong = KegiatanProker.objects.create(program=program, rincian=f'Kegiatan 2 {tanda}')
        rab = ItemRAB.objects.create(
            kegiatan=keg, uraian=f'RAB {tanda}', volume=1, satuan='x', harga_satuan=1)
        tor = TorKegiatan.objects.create(kegiatan=keg, tujuan=f'Tujuan {tanda}')
        pelaksanaan = PelaksanaanKegiatan.objects.create(
            kegiatan=keg, bulan=1, status='DILAKUKAN', tanggal=dt.date(TAHUN, 1, 10))
        rapat = RapatMonev.objects.create(
            program=program, jenis='BULANAN', tahun=TAHUN, bulan=1,
            tanggal=dt.date(TAHUN, 1, 31), ringkasan=f'Rapat {tanda}')
        rtl = RencanaTindakLanjut.objects.create(
            program=program, indikator=indikator, tahun=TAHUN, pemicu='MANUAL',
            rtl_capa=f'RTL {tanda}')

        def insiden_baru(**lain):
            return InsidenKeselamatan.objects.create(
                unit=unit, tanggal_kejadian=dt.date(TAHUN - 1, 3, 1), jenis_insiden='KNC',
                tingkat_keparahan='TIDAK_CEDERA', lokasi_kejadian=f'Lokasi {tanda}',
                deskripsi_kejadian=f'Kejadian {tanda}', **lain)

        insiden, insiden_kuning = insiden_baru(), insiden_baru(grading='KUNING')
        validasi = ValidasiDataIndikator.objects.create(
            indikator=indikator, tahun=TAHUN - 1, bulan=1, pemicu='BARU', metode='REABSTRAKSI',
            populasi=30, sampel=30, sesuai=30, status='MENUNGGU_PENGESAHAN', validator=validator,
            nilai_numerator=30, nilai_denominator=30, nomor_berita_acara=f'BAV-{tanda}-1')
        benchmark = BenchmarkIndikator.objects.create(
            indikator=indikator, tahun=TAHUN - 1, metode='PRAKTIK_TERBAIK', nilai=90,
            sumber=f'Sumber {tanda}')
        data = DataUnitTahunan.objects.create(
            unit=unit, tahun=TAHUN - 1, manual={}, otomatis={})
        pemilik = {
            'bukti_program': {'program': program}, 'bukti_masalah': {'masalah': masalah},
            'bukti_data': {'data_unit': data}, 'bukti_tor': {'tor': tor},
            'bukti_pelaksanaan': {'pelaksanaan': pelaksanaan}, 'bukti_rapat': {'rapat': rapat},
        }
        daftar_bukti = {
            kunci: BuktiProker.objects.create(
                jenis='LAINNYA', nama=f'{kunci}-{tanda}.pdf', path=f'proker/{kunci}-{tanda}.pdf',
                file_url=f'{BERKAS_URL}{kunci}-{tanda}.pdf', **isi).pk
            for kunci, isi in pemilik.items()}

        def berkas_pusat(nama):
            return EvidenceFile.objects.create(
                file_name=nama, kelompok='SOP', file_url=f'{BERKAS_URL}{nama}')

        # Pusat Berkas milik seluruh rumah sakit dan tampil bagi semua unit: tanpa penanda.
        berkas_bebas = berkas_pusat(f'bebas-{sisi}.pdf')
        berkas_tertaut = berkas_pusat(f'tertaut-{sisi}.pdf')
        pbr.tautkan_kelengkapan(unit.code, KATEGORI_BANGSAL[0]['kode'], berkas_tertaut, kepala)

        instrumen = InstrumenSurvei.objects.get(jenis='RANAP')
        tautan = TautanSurvei.objects.create(
            unit=unit, instrumen=instrumen, token=f'token-{kecil}', dibuat_oleh=kepala)
        butir = list(instrumen.butir.all())

        def respons_baru(**lain):
            r = ResponSurvei.objects.create(
                unit=unit, instrumen=instrumen, mode='PETUGAS', **lain)
            JawabanSurvei.objects.bulk_create(
                [JawabanSurvei(respons=r, butir=b, nilai=4) for b in butir])
            return r.pk

        for _ in range(4):
            respons_baru(tanggal_periode=dt.date(TAHUN - 1, 3, 10))
        respons = respons_baru(tanggal_periode=dt.date(TAHUN - 1, 3, 10), saran_1='Saran uji')
        respons_keluar = respons_baru(
            tanggal_periode=dt.date(TAHUN - 1, 4, 10), dikeluarkan_at=SEKARANG,
            dikeluarkan_oleh=validator, alasan_keluar=f'Alasan {tanda}')
        rtl.refresh_from_db()  # sidik dihitung dari nilai tersimpan
        benchmark.refresh_from_db()
        dilihat = survei.angka_dilihat(survei.angka_bulan(unit, TAHUN - 1, 3))
        kandidat = kandidat_masalah(program)[0]

        cls.o[sisi] = {
            'kepala': kepala, 'staf': staf, 'kepala_irin': kepala_irin, 'validator': validator,
            'user': staf.pk, 'unit': unit.pk, 'induk': irin.pk, 'program': program.pk,
            'masalah': masalah.pk, 'masalah_kosong': masalah_kosong.pk,
            'indikator': indikator.pk, 'indikator_usulan': indikator_usulan.pk,
            'indikator_bebas': indikator_bebas.pk, 'program_indikator': pi.pk,
            'usulan': usulan.pk, 'kegiatan': keg.pk, 'kegiatan_kosong': keg_kosong.pk,
            'rab': rab.pk, 'pelaksanaan': pelaksanaan.pk, 'rapat': rapat.pk, 'rtl': rtl.pk,
            'insiden': insiden.pk, 'insiden_kuning': insiden_kuning.pk, 'validasi': validasi.pk,
            'benchmark': benchmark.pk, 'penugasan': penugasan.pk, 'tautan': tautan.pk,
            'token': tautan.token, 'respons': respons, 'respons_keluar': respons_keluar,
            'kategori': KATEGORI_BANGSAL[0]['kode'], 'berkas': berkas_bebas.pk,
            'berkas_tertaut': berkas_tertaut.pk, 'ep': cls.ep.code,
            'kunci_kandidat': f"{kandidat['jenis']}|{kandidat['judul']}",
            'sidik_rtl': sidik_isi(rtl, layanan_rtl.KOLOM_ISIAN),
            'sidik_benchmark': sidik_isi(benchmark, layanan_benchmark.KOLOM_ISIAN),
            'dilihat': dilihat,
            'isian_survei': {
                'instrumen': instrumen.pk, 'kunci_kirim': str(uuid.uuid5(uuid.NAMESPACE_URL, tanda)),
                **{f'butir_{b.kode}': '4' for b in butir}},
            **daftar_bukti,
        }

    def setUp(self):
        reset_rate_limit('proker_ai')
        beku = mock.patch('django.utils.timezone.now', return_value=SEKARANG)
        beku.start()
        self.addCleanup(beku.stop)

        def tambal(sasaran, **kw):
            tambalan = mock.patch(sasaran, **kw)
            tiruan = tambalan.start()
            self.addCleanup(tambalan.stop)
            return tiruan

        tersimpan = {'success': True, 'path': 'p', 'url': f'{BERKAS_URL}p.pdf', 'is_cloud': True}
        # Tidak ada panggilan keluar: semua batas penyimpanan dan layanan AI ditambal.
        self.ai = tambal('akreditasi.proker_services.ai._panggil',
                         return_value={'success': False})
        self.luar = [
            tambal('requests.sessions.Session.request',
                   side_effect=AssertionError('panggilan jaringan pada tes')),
            tambal('akreditasi.proker_services.bukti.upload_to_supabase_storage',
                   return_value=tersimpan),
            tambal('akreditasi.pusat_berkas.upload_to_supabase_storage', return_value=tersimpan),
            tambal('akreditasi.proker_services.bukti.hapus_objek', return_value=None),
            tambal('akreditasi.unggah_langsung.selesaikan', return_value=BerkasTersimpan(
                path='proker/uji.pdf', url=f'{BERKAS_URL}uji.pdf', nama='uji.pdf', ukuran=100,
                content_type='application/pdf')),
            tambal('akreditasi.proker_services.ai._call_deepseek',
                   return_value={'success': False}),
            self.ai,
        ]
        tambal('akreditasi.proker_services.ai._baca_dokumen', return_value='Teks dokumen uji. ' * 30)
        # Penyusun berkas besar tidak diperlukan untuk memeriksa hak.
        for nama in ('render_pdf', 'render_docx', 'render_tor_docx'):
            tambal(f'akreditasi.proker_views_unduh.{nama}', return_value=b'x')
        self.hitung = None

    # -------------------------------------------------------------- pembantu

    def alamat(self, nama, rute_url, sisi):
        kwargs = {
            k: v[1:] if v.startswith('=') else self.o[sisi][v] for k, v in rute_url.items()}
        return reverse(f'akreditasi:{nama}', kwargs=kwargs)

    def kasus(self, nama, sisi='B'):
        """Semua permintaan satu rute atas objek ``sisi``: (label, metode, url, isian, status)."""
        r = RUTE[nama]
        for urutan, rute_url in enumerate((r.url, *r.varian_url)):
            url = self.alamat(nama, rute_url, sisi)
            if 'G' in r.metode:
                yield (f'GET {nama} {rute_url}', 'get', url,
                       r.query(self.o[sisi]) if r.query else {},
                       status_nyata(r.status, rute_url=rute_url))
            if 'P' in r.metode:
                for n, isi in enumerate(r.post):
                    isian = isi(self.o[sisi])
                    yield (f'POST {nama} {rute_url} #{n}', 'post', url, isian,
                           status_nyata(r.status, isian, rute_url))

    def minta(self, pengguna, metode, url, isian, status='DRAF', klien=None):
        """Satu permintaan yang perubahannya dibatalkan; kembalikan (jawaban, daftar tulisan SQL)."""
        klien = klien or Client(raise_request_exception=False)
        with transaction.atomic():
            ProgramKerja.objects.update(status=status)  # kedua program
            if pengguna:
                klien.force_login(self.pengguna[pengguna])
            with CaptureQueriesContext(connection) as kueri:
                jawab = getattr(klien, metode)(url, isian)
            if self.hitung:  # dibaca sebelum dibatalkan
                self.baris_sesudah = self.hitung()
            transaction.set_rollback(True)
        tulisan = [
            q['sql'][:120] for q in kueri.captured_queries
            if q['sql'].lstrip().split(' ', 1)[0].upper() in ('INSERT', 'UPDATE', 'DELETE')
            and not any(t in q['sql'].split('WHERE')[0] for t in TABEL_DIABAIKAN)]
        return jawab, tulisan

    def isi_jawaban(self, jawab):
        if jawab.streaming:
            return b''.join(jawab.streaming_content).decode(errors='replace')
        return jawab.content.decode(errors='replace')

    def tingkat_pesan(self, jawab):
        return [m.level for m in get_messages(jawab.wsgi_request)]

    def harus_berhasil(self, jawab):
        """200 atau 302 tanpa pesan galat atau peringatan; unduhan yang gagal tidak lolos."""
        self.assertIn(jawab.status_code, (200, 302))
        self.assertEqual(
            [str(m) for m in get_messages(jawab.wsgi_request) if m.level >= constants.WARNING], [])
        if jawab.status_code == 302:
            self.assertFalse(jawab['Location'].startswith(resolve_url(settings.LOGIN_URL)))
        elif jawab.get('Content-Type', '').startswith('application/json'):
            data = jawab.json()
            self.assertIsNot(data.get('success'), False, data)
            self.assertFalse(data.get('error'), data)

    def harus_ditolak(self, pengguna, metode, url, isian, status, kode=403):
        for tiruan in self.luar:  # hanya panggilan milik permintaan ini yang dinilai
            tiruan.reset_mock()
        jawab, tulisan = self.minta(pengguna, metode, url, isian, status)
        self.assertEqual(jawab.status_code, kode)
        self.assertEqual(tulisan, [], 'permintaan yang ditolak tidak boleh menulis')
        self.assertNotIn(RAHASIA, self.isi_jawaban(jawab))
        for tiruan in self.luar:
            tiruan.assert_not_called()
        return jawab

    def nyalakan_ai(self):
        cfg = SystemConfig.get_solo()
        cfg.ai_enabled, cfg.ai_enable_proker, cfg.ai_api_key = True, True, 'kunci-uji'
        cfg.save()
        self.ai.return_value = {'success': True, 'data': {
            'teks': 'Saran uji.',
            'masalah': [{'judul': 'Usulan uji', 'uraian': 'u', 'sumber_data': '1'}]}}

    # -------------------------------------------------------------- cakupan tabel

    def test_setiap_rute_punya_data_uji(self):
        nama_rute = {p.name for p in proker_urls.urlpatterns}
        self.assertEqual(
            nama_rute - set(RUTE), set(),
            'Rute baru: tambahkan entri pada RUTE (metode, objek tiap parameter URL, isian POST).')
        self.assertEqual(set(RUTE) - nama_rute, set(), 'Entri RUTE untuk rute yang sudah tidak ada.')
        for pola in proker_urls.urlpatterns:
            parameter = set(pola.pattern.converters)
            for rute_url in (RUTE[pola.name].url, *RUTE[pola.name].varian_url):
                self.assertEqual(
                    set(rute_url), parameter,
                    f'{pola.name}: petakan setiap parameter URL ke objek unit B.')
        self.assertLessEqual(set(TANPA_OBJEK_ASING), nama_rute)

    # -------------------------------------------------------------- [RF-1]

    def _sapu_objek_asing(self, pengguna):
        for nama in RUTE:
            if nama in TANPA_OBJEK_ASING:
                continue
            for label, metode, url, isian, status in self.kasus(nama):
                with self.subTest(label, pengguna=pengguna):
                    self.harus_ditolak(pengguna, metode, url, isian, status)

    def test_kepala_unit_lain_ditolak(self):
        self._sapu_objek_asing('kepala_a')

    def test_staf_unit_lain_ditolak(self):
        self._sapu_objek_asing('staf_a')

    def test_objek_asing_ditolak_saat_ai_menyala(self):
        self.nyalakan_ai()
        for nama in ('proker_ai_saran', 'proker_ai_masalah_dokumen'):
            for pengguna in ('kepala_a', 'staf_a'):
                for label, metode, url, isian, status in self.kasus(nama):
                    with self.subTest(label, pengguna=pengguna):
                        self.harus_ditolak(pengguna, metode, url, isian, status)

    def test_pembaca_saja_tidak_dapat_menulis(self):
        """ASESOR membaca semua unit tetapi tidak boleh mengubah apa pun."""
        for nama in RUTE:
            if nama in PUBLIK:
                continue
            for label, metode, url, isian, status in self.kasus(nama):
                if metode != 'post':
                    continue
                with self.subTest(label):
                    if nama in PEMBACA_DITOLAK_DENGAN_PESAN:
                        jawab, tulisan = self.minta('asesor', metode, url, isian, status)
                        self.assertEqual(jawab.status_code, 302)
                        self.assertEqual(tulisan, [])
                        self.assertIn(constants.ERROR, self.tingkat_pesan(jawab))
                    else:
                        self.harus_ditolak('asesor', metode, url, isian, status)

    def test_anak_milik_unit_lain_pada_program_sendiri_ditolak(self):
        """Pengguna unit A yang berhak atas rute itu menukar id anak di URL dengan milik B."""
        self.nyalakan_ai()
        diuji = 0
        for nama, r in RUTE.items():
            anak = {k for k, v in r.url.items() if k != 'pk' and not v.startswith('=')}
            if 'pk' not in r.url or not anak:
                continue
            pengguna = padanan_a(r.pemilik)
            for rute_url in (r.url, *r.varian_url):
                milik_a = self.alamat(nama, rute_url, 'A')
                gabung = {k: self.o['B' if k in anak else 'A'][v] for k, v in rute_url.items()}
                asing = reverse(f'akreditasi:{nama}', kwargs=gabung)
                for metode in ('get',) * ('G' in r.metode) + ('post',) * ('P' in r.metode):
                    def isi():
                        return r.post[0](self.o['A']) if metode == 'post' else {}
                    status = status_nyata(r.status, rute_url=rute_url)
                    with self.subTest(f'{metode} {nama}', pengguna=pengguna):
                        self.harus_berhasil(
                            self.minta(pengguna, metode, milik_a, isi(), status)[0])
                        self.harus_ditolak(
                            pengguna, metode, asing, isi(), status,
                            kode=KODE_ANAK_ASING.get(nama, 404))
                    diuji += 1
        self.assertGreaterEqual(diuji, 20)

    def test_indikator_di_luar_program_404(self):
        """Indikator milik unit sendiri yang tidak ada pada program di URL."""
        o = self.o['A']
        for nama in ('proker_indikator_profil', 'proker_indikator_target',
                     'proker_indikator_capaian'):
            r = RUTE[nama]
            url = reverse(f'akreditasi:{nama}', args=[o['program'], o['indikator_bebas']])
            for metode in ('get',) * ('G' in r.metode) + ('post',):
                with self.subTest(f'{metode} {nama}'):
                    self.harus_ditolak(
                        'kepala_a', metode, url, r.post[0](o) if metode == 'post' else {},
                        'DRAF', kode=404)

    def test_rujukan_asing_pada_isian_ditolak(self):
        self.nyalakan_ai()
        for nama, nomor, bidang, kunci, kode in ISIAN_ASING:
            r = RUTE[nama]
            pengguna = padanan_a(r.pemilik)
            url = self.alamat(nama, r.url, 'A')
            milik_a = r.post[nomor](self.o['A'])
            status = status_nyata(r.status, milik_a)
            with self.subTest(f'{nama} #{nomor} {bidang}', pengguna=pengguna):
                jawab, tulisan = self.minta(pengguna, 'post', url, milik_a, status)
                self.harus_berhasil(jawab)
                if nama not in TANPA_TULISAN:
                    self.assertNotEqual(tulisan, [])
                isian = {**r.post[nomor](self.o['A']), bidang: self.o['B'][kunci]}
                if kode in (403, 404):
                    self.harus_ditolak(pengguna, 'post', url, isian, status, kode=kode)
                else:
                    jawab, tulisan = self.minta(pengguna, 'post', url, isian, status)
                    self.assertEqual(jawab.status_code, kode)
                    self.assertEqual(tulisan, [])
                    self.assertNotIn(RAHASIA, self.isi_jawaban(jawab))
                    self.assertIn(constants.ERROR, self.tingkat_pesan(jawab))

    def test_objek_saran_asing_ditolak_saat_ai_mati(self):
        for nomor in (1, 2, 3, 4):
            r = RUTE['proker_ai_saran']
            isian = r.post[nomor](self.o['A'])
            isian['objek'] = r.post[nomor](self.o['B'])['objek']
            with self.subTest(isian=isian):
                self.harus_ditolak(
                    'kepala_a', 'post', self.alamat('proker_ai_saran', r.url, 'A'), isian,
                    'DRAF', kode=404)

    def test_rujukan_asing_pada_parameter_query_tidak_bocor(self):
        layar = self.alamat('proker_program_layar', pk(), 'A')
        b = self.o['B']
        for isian in ({'tahap': 2, 'indikator': b['indikator'], 'bulan': 1},
                      {'tahap': 3, 'indikator': b['indikator']},
                      {'tahap': 8, 'kegiatan': b['kegiatan'], 'bulan': 1},
                      {'tahap': 9, 'rtl': b['rtl']}):
            with self.subTest(isian=isian):
                jawab, _ = self.minta('kepala_a', 'get', layar, isian, 'DISETUJUI')
                self.assertEqual(jawab.status_code, 200)
                self.assertNotIn(RAHASIA, self.isi_jawaban(jawab))
        url = self.alamat('proker_api_grafik', pk(), 'A')
        self.harus_ditolak('kepala_a', 'get', url,
                           {'jenis': 'run', 'indikator': b['indikator']}, 'DRAF', kode=404)

    def halaman(self, pengguna, url, isian, status='DISETUJUI'):
        """Isi halaman 200 tanpa token acak, untuk membandingkan dua permintaan."""
        jawab, tulisan = self.minta(pengguna, 'get', url, isian, status)
        self.assertEqual(jawab.status_code, 200)
        self.assertEqual(tulisan, [])
        if jawab['Content-Type'].startswith('application/vnd'):
            buku = load_workbook(BytesIO(jawab.content), read_only=True)
            return '\n'.join(
                str(sel) for lembar in buku for baris in lembar.iter_rows(values_only=True)
                for sel in baris if sel is not None)
        return re.sub(r'(name="csrfmiddlewaretoken" value=|nonce=)"[^"]*"', '',
                      self.isi_jawaban(jawab))

    def test_parameter_query_berpengaruh_hanya_untuk_milik_sendiri(self):
        a, b = self.o['A'], self.o['B']
        layar = self.alamat('proker_program_layar', pk(), 'A')
        wajib = self.alamat('proker_dokumen_wajib', uid(), 'A')
        lepas = {'lepas': a['kategori'], 'berkas': a['berkas_tertaut']}
        # (nama, pengguna, url, isian dasar, isian milik A, isian milik B)
        for nama, pengguna, url, dasar, milik_a, milik_b in (
                ('rtl', 'kepala_a', layar, {'tahap': 9}, {'rtl': a['rtl']}, {'rtl': b['rtl']}),
                ('kegiatan', 'kepala_a', layar, {'tahap': 8},
                 {'kegiatan': a['kegiatan'], 'bulan': 1}, {'kegiatan': b['kegiatan'], 'bulan': 1}),
                ('lepas', 'kepala_a', wajib, {}, lepas,
                 {**lepas, 'berkas': b['berkas_tertaut']})):
            with self.subTest(nama):
                awal = self.halaman(pengguna, url, dasar)
                sendiri = self.halaman(pengguna, url, {**dasar, **milik_a})
                asing = self.halaman(pengguna, url, {**dasar, **milik_b})
                self.assertNotEqual(sendiri, awal)
                self.assertNotIn(RAHASIA, sendiri)
                self.assertNotIn(RAHASIA, asing)
        with self.subTest('pilih'):
            # Daftar pilihan berisi berkas Pusat Berkas seluruh rumah sakit, jadi yang dijaga
            # adalah unitnya.
            self.assertNotEqual(
                self.halaman('kepala_a', wajib, {'pilih': a['kategori']}),
                self.halaman('kepala_a', wajib, {}))
            for isian in ({'pilih': b['kategori']}, lepas):
                self.harus_ditolak('kepala_a', 'get', self.alamat('proker_dokumen_wajib', uid(), 'B'),
                                   isian, 'DRAF')
        with self.subTest('unit'):
            url = reverse('akreditasi:proker_kapasitas')
            self.assertNotEqual(
                self.halaman('kepala_irin_a', url, {'unit': a['unit']}),
                self.halaman('kepala_irin_a', url, {}))
            self.assertNotIn(RAHASIA, self.halaman('kepala_irin_a', url, {'unit': a['unit']}))
            self.harus_ditolak('kepala_irin_a', 'get', url, {'unit': b['unit']}, 'DRAF')
        with self.subTest('konsolidasi'):
            url = reverse('akreditasi:proker_unduh_rab', args=[self.program_irin_a])
            gabungan = self.halaman('kepala_irin_a', url, {'konsolidasi': '1'})
            self.assertNotEqual(gabungan, self.halaman('kepala_irin_a', url, {}))
            self.assertIn('SPUA', gabungan)
            self.assertNotIn(RAHASIA, gabungan)
            self.harus_ditolak(
                'kepala_irin_a', 'get', self.alamat('proker_unduh_rab', pk(), 'B'),
                {'konsolidasi': '1'}, 'DRAF')

    def test_rute_tanpa_id_tidak_membocorkan_unit_lain(self):
        for nama in TANPA_OBJEK_ASING:
            if nama in PUBLIK:
                continue
            for pengguna in ('kepala_a', 'staf_a'):
                for label, metode, url, isian, status in self.kasus(nama):
                    with self.subTest(label, pengguna=pengguna):
                        jawab, tulisan = self.minta(pengguna, metode, url, isian, status)
                        self.assertEqual(jawab.status_code, 200)
                        self.assertEqual(tulisan, [])
                        self.assertNotIn(RAHASIA, self.isi_jawaban(jawab))

    def test_kendali_pemilik_hak_lolos(self):
        """Permintaan yang sama persis BERHASIL bagi pemiliknya."""
        self.nyalakan_ai()
        for nama, r in RUTE.items():
            pengguna = None if nama in PUBLIK else r.pemilik
            for label, metode, url, isian, status in self.kasus(nama):
                nomor = int(label.rsplit('#', 1)[1]) if metode == 'post' else 0
                if metode == 'post' and (nama, nomor) in TANPA_KENDALI:
                    continue
                with self.subTest(label, pengguna=pengguna):
                    reset_rate_limit('proker_ai')
                    jawab, tulisan = self.minta(pengguna, metode, url, isian, status)
                    self.harus_berhasil(jawab)
                    if metode == 'post' and nama not in TANPA_TULISAN:
                        self.assertNotEqual(tulisan, [])

    # -------------------------------------------------------------- login, CSRF, metode

    def test_semua_rute_butuh_login(self):
        masuk = resolve_url(settings.LOGIN_URL)
        for nama in RUTE:
            if nama in PUBLIK:
                continue
            for label, _, url, isian, _ in self.kasus(nama):
                for metode in ('get', 'post'):
                    with self.subTest(label, metode=metode):
                        jawab, tulisan = self.minta(None, metode, url, isian)
                        self.assertEqual(jawab.status_code, 302)
                        self.assertTrue(jawab['Location'].startswith(masuk), jawab['Location'])
                        self.assertEqual(tulisan, [])

    def test_semua_post_butuh_csrf(self):
        for nama, r in RUTE.items():
            url = self.alamat(nama, r.url, 'B')
            with self.subTest(nama):
                klien = Client(enforce_csrf_checks=True, raise_request_exception=False)
                jawab, tulisan = self.minta(
                    None if nama in PUBLIK else r.pemilik, 'post', url,
                    r.post[0](self.o['B']), status_nyata(r.status, rute_url=r.url), klien=klien)
                self.assertEqual(jawab.status_code, 403)
                self.assertEqual(tulisan, [])

    def test_metode_salah_405(self):
        for nama, r in RUTE.items():
            url = self.alamat(nama, r.url, 'B')
            salah = [m for m, huruf in (('get', 'G'), ('post', 'P')) if huruf not in r.metode]
            # PUT tidak pernah diterima, juga oleh rute yang menerima GET dan POST.
            for metode in (*salah, 'put'):
                with self.subTest(nama, metode=metode):
                    jawab, tulisan = self.minta(
                        None if nama in PUBLIK else r.pemilik, metode, url, {},
                        status_nyata(r.status, rute_url=r.url))
                    self.assertEqual(jawab.status_code, 405)
                    self.assertEqual(tulisan, [])

    # -------------------------------------------------------------- [RF-5]

    def test_semua_get_tidak_mengubah_jumlah_baris(self):
        model = [m for m in apps.get_app_config('akreditasi').get_models()
                 if m.__module__ == 'akreditasi.proker_models']
        hitung = lambda: {m.__name__: m.objects.count() for m in model}
        sebelum = hitung()
        self.hitung = hitung
        for nama, r in RUTE.items():
            if 'G' not in r.metode:
                continue
            permintaan = [k for k in self.kasus(nama) if k[1] == 'get']
            if nama == 'proker_program_layar':
                label, metode, url, _, _ = permintaan[0]
                permintaan = [(f'{label} tahap {n}', metode, url, {'tahap': n}, r.status)
                              for n in range(1, 11)]
            for label, metode, url, isian, _ in permintaan:
                for status in ('DRAF', 'DISETUJUI'):
                    with self.subTest(label, status=status):
                        jawab, tulisan = self.minta(
                            None if nama in PUBLIK else r.pemilik, metode, url, isian, status)
                        self.assertEqual(self.baris_sesudah, sebelum)
                        # Layar buat indikator hanya untuk yang boleh menyunting (status draf).
                        if (nama, status) == ('proker_indikator_dari_masalah', 'DISETUJUI'):
                            self.assertEqual(jawab.status_code, 403)
                        # Draf belum boleh menjadi dasar tahun berikutnya: dikembalikan.
                        elif (nama, status) == ('proker_program_tahun_berikut', 'DRAF'):
                            self.assertEqual(jawab.status_code, 302)
                        else:
                            self.harus_berhasil(jawab)
                        self.assertEqual(tulisan, [])

    # -------------------------------------------------------------- rute publik

    def test_survei_publik_tanpa_nama_unit_lain_dan_404_generik(self):
        sah = Client().get(self.alamat('proker_survei_publik', {'token': 'token'}, 'B'))
        terima = Client().get(reverse('akreditasi:proker_survei_terima_kasih'))
        salah = Client().get(reverse('akreditasi:proker_survei_publik', args=['token-asal']))
        self.assertEqual(
            [sah.status_code, terima.status_code, salah.status_code], [200, 200, 404])
        self.assertContains(sah, f'Bangsal {RAHASIA}')
        for jawab in (sah, terima, salah):
            self.assertNotIn('SPUA', self.isi_jawaban(jawab))
            self.assertEqual(jawab['X-Robots-Tag'], 'noindex, nofollow')
            self.assertIn(jawab['Referrer-Policy'], ('no-referrer', 'strict-origin'))
        for jawab in (terima, salah):
            self.assertNotIn(RAHASIA, self.isi_jawaban(jawab))

    def test_makemigrations_check_bersih(self):
        call_command('makemigrations', check=True, dry_run=True, stdout=StringIO())
