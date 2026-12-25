"""Sapuan keamanan seluruh rute modul Program Kerja (Task 10.1).

Daftar rute dibangkitkan dari ``proker_urls.urlpatterns``; ``RUTE`` memberi setiap rute objek yang
dipakai pada URL dan isian POST. Dua unit kembar (A dan B) diisi data yang sama bentuknya: pengguna
unit A (kepala unit dan staf pelaksana bangsal A, keduanya hanya berlingkup bangsal A) mencoba
objek unit B. Kendali positif memastikan setiap permintaan yang sama lolos bagi pemilik haknya,
sehingga penolakan memang karena hak, bukan karena permintaannya salah bentuk.
"""
import datetime as dt
from dataclasses import dataclass, field
from io import StringIO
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

from akreditasi import proker_urls
from akreditasi.models import RumahSakitProfile, UnitKerja
from akreditasi.proker_models import (
    BenchmarkIndikator, BuktiProker, DataUnitTahunan, InstrumenSurvei, ItemRAB, KegiatanProker,
    MasalahUnit, PelaksanaanKegiatan, PenugasanPMKP, ProgramIndikator, ProgramKerja, RapatMonev,
    RencanaTindakLanjut, ResponSurvei, TautanSurvei, TorKegiatan, ValidasiDataIndikator,
)
from akreditasi.proker_services.program import buat_program
from akreditasi.risiko_models import IndikatorMutu, InsidenKeselamatan
from akreditasi.system_models import SystemConfig
from akreditasi.tests_utils import make_unit, make_user, reset_rate_limit

TAHUN = 2027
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
                'tiket': 'x', 'kelompok': 'SOP', **lain}
        if kunci:
            data['pemilik_id'] = o[kunci]
        return data
    return isi


PEMILIK_UNGGAH = [
    unggahan('program'), unggahan('data_unit'), unggahan('dokumen'),
    unggahan('masalah', 'masalah'), unggahan('tor', 'kegiatan'),
    unggahan('pelaksanaan', 'pelaksanaan'), unggahan('rapat', 'rapat'),
]
BUKTI = ('bukti_program', 'bukti_masalah', 'bukti_data', 'bukti_tor', 'bukti_pelaksanaan',
         'bukti_rapat')


def bukti(**kw):
    return Rute(url={'bid': BUKTI[0]}, varian_url=tuple({'bid': b} for b in BUKTI[1:]), **kw)


def satu(fungsi):
    return [fungsi]


RUTE = {
    'proker_program_daftar': Rute('G'),
    'proker_survei_petugas': Rute('GP', uid()),
    'proker_survei_kelola': Rute('G', uid()),
    'proker_survei_tautan_buat': Rute(url=uid()),
    'proker_survei_tautan_toggle': Rute(url={'tid': 'tautan'}, post=satu(lambda o: {'aktif': '0'})),
    'proker_survei_qr': Rute('G', {'tid': 'tautan'}),
    'proker_survei_qr_cetak': Rute('G', {'tid': 'tautan'}),
    'proker_survei_rekap': Rute('G', uid()),
    'proker_survei_catat_indikator': Rute(url=uid(), post=satu(
        lambda o: {'indikator': o['indikator'], 'tahun': TAHUN - 1, 'bulan': 1})),
    'proker_survei_terima_kasih': Rute('G'),
    'proker_survei_respons': Rute('G', uid()),
    'proker_survei_keluarkan': Rute(
        url={'rid': 'respons'}, post=satu(lambda o: {'alasan': 'uji'}), pemilik='validator_b'),
    'proker_survei_batalkan': Rute(url={'rid': 'respons'}, pemilik='validator_b'),
    'proker_survei_kosongkan_saran': Rute(
        url={'rid': 'respons'}, post=satu(lambda o: {'konfirmasi': '1'})),
    'proker_survei_publik': Rute('GP', {'token': 'token'}),
    'proker_program_buat': Rute(post=satu(lambda o: {'unit': o['unit'], 'tahun': TAHUN + 1})),
    'proker_program_layar': Rute('G', pk()),
    'proker_program_isian': Rute(url=pk(), post=satu(lambda o: {'pendahuluan': 'ubah'})),
    'proker_ai_saran': Rute(url=pk(), post=satu(lambda o: {'jenis': 'pendahuluan',
                                                          'bidang': 'pendahuluan'})),
    'proker_ai_masalah_dokumen': Rute(url=pk(), post=satu(
        lambda o: {'setuju': '1', 'berkas': berkas()})),
    'proker_program_regulasi': Rute(url=pk()),
    'proker_dokumen_unggah': Rute(url=pk(), post=satu(
        lambda o: {'kelompok': 'SOP', 'berkas': berkas()})),
    'proker_program_aksi': Rute(url=pk(), post=satu(lambda o: {'aksi': 'AJUKAN'})),
    'proker_kapasitas': Rute('G', query=lambda o: {'unit': o['unit']}),
    'proker_kapasitas_segarkan': Rute(url=uid(), post=satu(lambda o: {'tahun': '2025'})),
    'proker_dokumen_wajib': Rute('GP', uid(), post=satu(
        lambda o: {'aksi': 'lepas', 'kategori': o['kategori'], 'berkas': '1'})),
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
    'proker_data_manual': Rute(url=pk()),
    'proker_masalah_tambah': Rute(url=pk(), post=satu(lambda o: {'judul': 'baru'})),
    'proker_masalah_jadikan': Rute(url=pk(), post=[
        lambda o: {'kunci': 'x'}, lambda o: {'usulan': 'dokumen', 'judul': 'baru'}]),
    'proker_masalah_ubah': Rute(url=pk(mid='masalah'), post=satu(lambda o: {'judul': 'ubah'})),
    'proker_masalah_hapus': Rute(url=pk(mid='masalah')),
    'proker_masalah_analisis': Rute(url=pk(mid='masalah'), post=satu(lambda o: {'metode': 'RCA'})),
    'proker_bukti_unggah': Rute(url=pk(), status='DISETUJUI_UNTUK_8', post=[
        f for f in PEMILIK_UNGGAH if f({'masalah': 0, 'kegiatan': 0, 'pelaksanaan': 0,
                                        'rapat': 0})['pemilik'] != 'dokumen']),
    'proker_unggah_tiket': Rute(url=pk(), status='DISETUJUI_UNTUK_8', post=PEMILIK_UNGGAH),
    'proker_unggah_selesai': Rute(url=pk(), status='DISETUJUI_UNTUK_8', post=PEMILIK_UNGGAH),
    'proker_indikator_usul': Rute(url=pk(), post=satu(lambda o: {'indikator': o['indikator']})),
    'proker_indikator_dari_masalah': Rute('GP', pk(mid='masalah')),
    'proker_indikator_profil': Rute('GP', pk(iid='indikator')),
    'proker_indikator_target': Rute(url=pk(iid='indikator')),
    'proker_indikator_capaian': Rute(url=pk(iid='indikator')),
    'proker_indikator_putus': Rute(url=pk(piid='program_indikator'), pemilik='kepala_irin_b',
                                   post=satu(lambda o: {'keputusan': 'DISETUJUI'})),
    'proker_kegiatan_tambah': Rute(url=pk()),
    'proker_kegiatan_usulan': Rute(url=pk(), post=satu(
        lambda o: {'program_indikator_id': o['program_indikator']})),
    'proker_kegiatan_ubah': Rute(url=pk(kid='kegiatan')),
    'proker_kegiatan_hapus': Rute(url=pk(kid='kegiatan')),
    'proker_rab_item': Rute(url=pk(kid='kegiatan')),
    'proker_rab_hapus': Rute(url=pk(rid='rab')),
    'proker_mode_anggaran': Rute(url=pk(), post=satu(lambda o: {'mode_anggaran': 'RUTIN'})),
    'proker_tor': Rute('GP', pk(kid='kegiatan')),
    'proker_tor_unggah': Rute(url=pk(kid='kegiatan'),
                              post=satu(lambda o: {'jenis': 'TOR', 'berkas': berkas()})),
    'proker_pelaksanaan_catat': Rute(url=pk(), status='DISETUJUI', post=satu(
        lambda o: {'kegiatan': o['kegiatan'], 'bulan': 2, 'status': 'DILAKUKAN'})),
    'proker_pelaksanaan_bukti': Rute(url=pk(plid='pelaksanaan'), status='DISETUJUI',
                                     post=satu(lambda o: {'jenis': 'LAPORAN', 'berkas': berkas()})),
    'proker_pelaksanaan_pdf': Rute('G', {'plid': 'pelaksanaan'}),
    'proker_rapat_catat': Rute(url=pk(), status='DISETUJUI', post=satu(
        lambda o: {'jenis': 'BULANAN', 'periode': '3', 'tanggal': '2027-03-05'})),
    'proker_benchmark_simpan': Rute(url=pk(), post=satu(
        lambda o: {'indikator': o['indikator'], 'tahun': TAHUN - 1, 'metode': 'NASIONAL',
                   'nilai': '90', 'sumber': 'uji'})),
    'proker_benchmark_hapus': Rute(url=pk(bid='benchmark')),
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
    'proker_rtl_buat': Rute(url=pk(), post=satu(
        lambda o: {'pemicu': 'MANUAL', 'indikator': o['indikator']})),
    'proker_rtl_ubah': Rute(url=pk(rid='rtl')),
    'proker_validasi_daftar': Rute('G', pk()),
    'proker_validasi_catat': Rute(url=pk(), pemilik='validator_b', post=[
        lambda o: {'indikator': o['indikator']}, lambda o: {}]),
    'proker_validasi_sahkan': Rute(url={'vid': 'validasi'}, pemilik='kepala_irin_b'),
    'proker_validasi_bav': Rute('G', {'vid': 'validasi'}),
    'proker_insiden_grading': Rute(url={'iid': 'insiden'},
                                   post=satu(lambda o: {'grading': 'BIRU'})),
    'proker_bukti_unduh': bukti(metode='G'),
    'proker_bukti_ep': bukti(),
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

#: Isian POST/GET ke program MILIK A yang merujuk objek unit B: (nama rute, isian, status).
ISIAN_ASING = [
    ('proker_pelaksanaan_catat',
     lambda a, b: {'kegiatan': b['kegiatan'], 'bulan': 2, 'status': 'DILAKUKAN'}),
    ('proker_rtl_buat', lambda a, b: {'pemicu': 'MANUAL', 'indikator': b['indikator']}),
    ('proker_rtl_buat', lambda a, b: {'pemicu': 'INSIDEN_KUNING_MERAH', 'insiden': b['insiden']}),
    ('proker_indikator_usul', lambda a, b: {'indikator': b['indikator']}),
    ('proker_indikator_usul',
     lambda a, b: {'indikator': a['indikator'], 'masalah': b['masalah']}),
    ('proker_validasi_catat', lambda a, b: {'indikator': b['indikator']}),
    ('proker_survei_catat_indikator',
     lambda a, b: {'indikator': b['indikator'], 'tahun': TAHUN - 1, 'bulan': 1}),
    *((nama, lambda a, b, p=p: p(b))
      for nama in ('proker_bukti_unggah', 'proker_unggah_tiket', 'proker_unggah_selesai')
      for p in PEMILIK_UNGGAH[3:]),
    ('proker_benchmark_simpan', lambda a, b: {
        'indikator': b['indikator'], 'tahun': TAHUN - 1, 'metode': 'NASIONAL', 'nilai': '1',
        'sumber': 'uji'}),
    ('proker_ai_saran', lambda a, b: {'jenis': 'masalah_dokumen', 'bidang': 'uraian',
                                      'objek': b['masalah']}),
    ('proker_ai_saran', lambda a, b: {'jenis': 'mitigasi', 'bidang': 'mitigasi',
                                      'objek': b['kegiatan']}),
    ('proker_ai_saran', lambda a, b: {'jenis': 'tor', 'bidang': 'tujuan', 'objek': b['kegiatan']}),
    ('proker_ai_saran', lambda a, b: {'jenis': 'profil_indikator', 'bidang': 'tujuan',
                                      'objek': b['indikator']}),
    ('proker_kegiatan_usulan',
     lambda a, b: {'program_indikator_id': b['program_indikator']}),
    ('proker_kegiatan_tambah', lambda a, b: {
        'rincian': 'x', 'kelompok': 'MUTU', 'metode': 'LAINNYA', 'masalah': b['masalah']}),
    ('proker_kegiatan_tambah', lambda a, b: {
        'rincian': 'x', 'kelompok': 'MUTU', 'metode': 'LAINNYA',
        'program_indikator': b['program_indikator']}),
]
#: Rujukan asing pada isian formulir ditolak dengan formulir/pesan galat, bukan 403/404.
DITOLAK_LEWAT_FORMULIR = ('proker_kegiatan_tambah', 'proker_kegiatan_usulan',
                          'proker_benchmark_simpan')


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
        call_command('seed_proker_master', stdout=StringIO())
        # Dua baris pengaturan tunggal dilengkapi saat pertama dibaca; lakukan di sini agar
        # pemeriksaan "tidak menulis" hanya melihat tulisan milik rute.
        RumahSakitProfile.get_default()
        SystemConfig.get_solo()
        cls.admin = make_user('spu_admin', 'ADMIN_RS')
        cls.o = {}
        for sisi, tanda in (('A', 'SPUA'), ('B', RAHASIA)):
            cls._sisi(sisi, tanda)
        cls.pengguna = {
            'admin': cls.admin,
            'kepala_a': cls.o['A']['kepala'], 'staf_a': cls.o['A']['staf'],
            'kepala_b': cls.o['B']['kepala'], 'kepala_irin_b': cls.o['B']['kepala_irin'],
            'validator_b': cls.o['B']['validator'],
        }

    @classmethod
    def _sisi(cls, sisi, tanda):
        """Satu hierarki lengkap: instalasi, bangsal, pengguna, dan satu objek tiap jenis."""
        kecil = tanda.lower()
        # Instalasi B memakai kode IRIN agar bangsalnya terhitung rawat inap (dokumen wajib).
        kode_irin = 'IRIN' if sisi == 'B' else f'{tanda}-INS'
        irin = UnitKerja.objects.filter(code=kode_irin).first()
        if irin is None:
            irin = make_unit(kode_irin, f'Instalasi {tanda}', level=3)
        irin.jenjang_proker, irin.is_active = 3, True
        irin.save()
        unit = make_unit(f'{tanda}-BGS', f'Bangsal {tanda}', level=4, jenjang_proker=4,
                         induk_proker=irin)
        kepala = make_user(f'{kecil}_kepala', 'KEPALA_UNIT', unit=unit)
        staf = make_user(f'{kecil}_staf', 'STAF_NAKES', unit=unit)
        kepala_irin = make_user(f'{kecil}_irin', 'KEPALA_UNIT', unit=irin)
        validator = make_user(f'{kecil}_validator', 'STAF_NAKES', unit=unit)
        penugasan = PenugasanPMKP.objects.create(
            user=validator, unit=unit, peran='VALIDATOR_DATA', mulai=dt.date(2025, 1, 1))

        program = buat_program(unit, TAHUN, kepala)
        ProgramKerja.objects.filter(pk=program.pk).update(pendahuluan=f'Pendahuluan {tanda}')
        masalah = MasalahUnit.objects.create(program=program, judul=f'Masalah {tanda}')
        indikator = IndikatorMutu.objects.create(
            kode_indikator=f'IMU-{tanda}-1', nama_indikator=f'Indikator {tanda}', unit=unit,
            jenis='IMU', target_nilai=90, arah_target='MIN')
        pi = ProgramIndikator.objects.create(
            program=program, indikator=indikator, masalah=masalah)
        kegiatan = KegiatanProker.objects.create(
            program=program, rincian=f'Kegiatan {tanda}', jadwal_bulan=[2])
        rab = ItemRAB.objects.create(
            kegiatan=kegiatan, uraian=f'RAB {tanda}', volume=1, satuan='x', harga_satuan=1)
        tor = TorKegiatan.objects.create(kegiatan=kegiatan, tujuan=f'Tujuan {tanda}')
        pelaksanaan = PelaksanaanKegiatan.objects.create(
            kegiatan=kegiatan, bulan=1, status='DILAKUKAN', tanggal=dt.date(TAHUN, 1, 10))
        rapat = RapatMonev.objects.create(
            program=program, jenis='BULANAN', tahun=TAHUN, bulan=1,
            tanggal=dt.date(TAHUN, 1, 31), ringkasan=f'Rapat {tanda}')
        rtl = RencanaTindakLanjut.objects.create(
            program=program, indikator=indikator, tahun=TAHUN, pemicu='MANUAL',
            rtl_capa=f'RTL {tanda}')
        insiden = InsidenKeselamatan.objects.create(
            unit=unit, tanggal_kejadian=dt.date(TAHUN - 1, 3, 1), jenis_insiden='KNC',
            tingkat_keparahan='TIDAK_CEDERA', lokasi_kejadian=f'Lokasi {tanda}',
            deskripsi_kejadian=f'Kejadian {tanda}')
        validasi = ValidasiDataIndikator.objects.create(
            indikator=indikator, tahun=TAHUN - 1, bulan=1, pemicu='BARU', metode='REABSTRAKSI',
            populasi=30, sampel=30, sesuai=30, status='MENUNGGU_PENGESAHAN', validator=validator,
            nomor_berita_acara=f'BAV-{tanda}-1')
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
                file_url=f'https://berkas.example/{kunci}-{tanda}.pdf', **isi).pk
            for kunci, isi in pemilik.items()}
        tautan = TautanSurvei.objects.create(
            unit=unit, instrumen=InstrumenSurvei.objects.get(jenis='RANAP'),
            token=f'token-{kecil}', dibuat_oleh=kepala)
        respons = ResponSurvei.objects.create(
            unit=unit, instrumen=tautan.instrumen, mode='PETUGAS', saran_1='Saran uji')
        from akreditasi.proker_services.dokumen_wajib import KATEGORI_BANGSAL
        cls.o[sisi] = {
            'kepala': kepala, 'staf': staf, 'kepala_irin': kepala_irin, 'validator': validator,
            'user': staf.pk, 'unit': unit.pk, 'induk': irin.pk, 'program': program.pk,
            'masalah': masalah.pk, 'indikator': indikator.pk, 'program_indikator': pi.pk,
            'kegiatan': kegiatan.pk, 'rab': rab.pk, 'pelaksanaan': pelaksanaan.pk,
            'rapat': rapat.pk, 'rtl': rtl.pk, 'insiden': insiden.pk, 'validasi': validasi.pk,
            'benchmark': benchmark.pk, 'penugasan': penugasan.pk, 'tautan': tautan.pk,
            'token': tautan.token, 'respons': respons.pk, 'kategori': KATEGORI_BANGSAL[0]['kode'], **daftar_bukti,
        }

    def setUp(self):
        reset_rate_limit('proker_ai')
        # Tidak ada panggilan keluar: semua batas penyimpanan dan layanan AI ditambal.
        self.luar = []
        for sasaran, balasan in (
                ('requests.sessions.Session.request', None),
                ('akreditasi.proker_services.bukti.upload_to_supabase_storage', {
                    'success': True, 'path': 'p', 'url': 'https://berkas.example/p.pdf',
                    'is_cloud': True}),
                ('akreditasi.pusat_berkas.upload_to_supabase_storage', {'success': False}),
                ('akreditasi.proker_services.ai._call_deepseek', {'success': False}),
                ('akreditasi.proker_services.ai._panggil', {'success': False})):
            tambalan = mock.patch(sasaran, return_value=balasan)
            tiruan = tambalan.start()
            if balasan is None:
                tiruan.side_effect = AssertionError('panggilan jaringan pada tes')
            self.addCleanup(tambalan.stop)
            self.luar.append(tiruan)
        # Penyusun berkas besar tidak diperlukan untuk memeriksa hak.
        for nama in ('render_pdf', 'render_docx', 'render_tor_docx'):
            tambalan = mock.patch(f'akreditasi.proker_views_unduh.{nama}', return_value=b'x')
            tambalan.start()
            self.addCleanup(tambalan.stop)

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

    def harus_ditolak(self, pengguna, metode, url, isian, status, kode=(403, 404)):
        jawab, tulisan = self.minta(pengguna, metode, url, isian, status)
        self.assertIn(jawab.status_code, kode)
        self.assertEqual(tulisan, [], 'permintaan yang ditolak tidak boleh menulis')
        self.assertNotIn(RAHASIA, self.isi_jawaban(jawab))
        for tiruan in self.luar:
            tiruan.assert_not_called()
        return jawab

    def nyalakan_ai(self):
        cfg = SystemConfig.get_solo()
        cfg.ai_enabled, cfg.ai_enable_proker, cfg.ai_api_key = True, True, 'kunci-uji'
        cfg.save()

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
                        self.harus_ditolak(pengguna, metode, url, isian, status, kode=(403,))

    def test_anak_milik_unit_lain_pada_program_sendiri_ditolak(self):
        """URL program A dengan id anak milik unit B."""
        diuji = 0
        for nama, r in RUTE.items():
            if 'pk' not in r.url or set(r.url) <= {'pk', 'tw', 'ekstensi'}:
                continue
            for rute_url in (r.url, *r.varian_url):
                gabung = {**self.o['A'], **{v: self.o['B'][v] for k, v in rute_url.items()
                                            if k != 'pk'}}
                url = reverse(f'akreditasi:{nama}', kwargs={
                    k: gabung[v] for k, v in rute_url.items()})
                for metode in ('get',) * ('G' in r.metode) + ('post',) * ('P' in r.metode):
                    for pengguna in ('kepala_a', 'staf_a'):
                        isian = r.post[0](gabung) if metode == 'post' else {}
                        with self.subTest(f'{metode} {nama}', pengguna=pengguna):
                            self.harus_ditolak(pengguna, metode, url, isian, r.status)
                        diuji += 1
        self.assertGreater(diuji, 30)

    def _isian_asing(self):
        for nama, isi in ISIAN_ASING:
            url = self.alamat(nama, RUTE[nama].url, 'A')
            isian = isi(self.o['A'], self.o['B'])
            status = status_nyata(RUTE[nama].status, isian)
            for pengguna in ('kepala_a', 'staf_a'):
                with self.subTest(f'{nama} {isian}', pengguna=pengguna):
                    if pengguna == 'kepala_a' and nama in DITOLAK_LEWAT_FORMULIR:
                        jawab, tulisan = self.minta(pengguna, 'post', url, isian, status)
                        self.assertIn(jawab.status_code, (200, 302, 404))
                        self.assertEqual(tulisan, [])
                        self.assertNotIn(RAHASIA, self.isi_jawaban(jawab))
                        if jawab.status_code != 404:
                            tingkat = [m.level for m in get_messages(jawab.wsgi_request)]
                            self.assertIn(constants.ERROR, tingkat)
                    else:
                        self.harus_ditolak(pengguna, 'post', url, isian, status)

    def test_rujukan_asing_pada_isian_ditolak(self):
        self._isian_asing()

    def test_rujukan_asing_pada_isian_ditolak_saat_ai_menyala(self):
        self.nyalakan_ai()
        self._isian_asing()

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
                           {'jenis': 'run', 'indikator': b['indikator']}, 'DRAF', kode=(404,))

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
        """Permintaan yang sama persis lolos dari pemeriksaan hak bagi pemiliknya."""
        for nama, r in RUTE.items():
            for label, metode, url, isian, status in self.kasus(nama):
                with self.subTest(label, pengguna=r.pemilik):
                    reset_rate_limit('proker_ai')
                    if nama == 'proker_ai_masalah_dokumen':
                        self.nyalakan_ai()
                    jawab, _ = self.minta(
                        None if nama in PUBLIK else r.pemilik, metode, url, isian, status)
                    self.assertNotIn(jawab.status_code, (401, 403, 404, 405))
                    self.assertLess(jawab.status_code, 500)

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
                        # Layar buat indikator hanya untuk yang boleh menyunting (status draf).
                        terkunci = (nama, status) == ('proker_indikator_dari_masalah', 'DISETUJUI')
                        self.assertIn(jawab.status_code, (403,) if terkunci else (200, 302))
                        self.assertEqual(tulisan, [])
        self.assertEqual(hitung(), sebelum)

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
