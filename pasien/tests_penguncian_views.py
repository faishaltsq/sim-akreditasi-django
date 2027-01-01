"""Penguncian baris di views hanya sah di dalam transaksi.

PostgreSQL menolak ``select_for_update`` di luar transaksi, sedangkan SQLite mengabaikannya dan
``TestCase`` membungkus tiap tes dalam transaksi. Karena itu ada dua penjaga: pemindaian seluruh
modul views, dan permintaan sungguhan tanpa pembungkus transaksi.
"""
import ast
import hashlib
import json
import shutil
import tempfile
import uuid
from contextlib import contextmanager
from pathlib import Path
from unittest import mock

from django.conf import settings
from django.core.files.uploadedfile import SimpleUploadedFile
from django.db import connection
from django.test import SimpleTestCase, TransactionTestCase, override_settings
from django.urls import reverse
from django.utils import timezone

from akreditasi.models import UnitKerja
from pasien.models import KunjunganPasien, LampiranAsesmen, Pasien, PenugasanDpjpEpisode
from pasien.tests_poli_workflow import TEST_STORAGES, PoliFixture


def _nama(node):
    return getattr(node, 'attr', getattr(node, 'id', None))


def _atomic(node):
    return any(_nama(n) == 'atomic' for n in ast.walk(node))


def _mengunci(panggilan):
    """``select_for_update()``, atau meneruskan ``lock=`` / ``for_update=`` yang tidak mati."""
    if _nama(panggilan.func) == 'select_for_update':
        return True
    return any(k.arg in ('lock', 'for_update')
               and not (isinstance(k.value, ast.Constant) and not k.value.value)
               for k in panggilan.keywords)


def fungsi_pengunci(sumber):
    """``{nama fungsi: seluruh penguncinya di dalam transaksi}``."""
    hasil = {}

    def telusuri(node, nama, dalam):
        if isinstance(node, (ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef)):
            dalam = dalam or any(_atomic(d) for d in node.decorator_list)
            if not isinstance(node, ast.ClassDef):
                nama = node.name
        elif isinstance(node, (ast.With, ast.AsyncWith)):
            dalam = dalam or any(_atomic(i.context_expr) for i in node.items)
        elif isinstance(node, ast.Call) and nama and _mengunci(node):
            hasil[nama] = hasil.get(nama, True) and dalam
        for anak in ast.iter_child_nodes(node):
            telusuri(anak, nama, dalam)

    telusuri(ast.parse(sumber), None, False)
    return hasil


def modul_views():
    """``(jalur, berkas)`` tiap modul views pada paket proyek."""
    akar = Path(settings.BASE_DIR)
    for paket in akar.iterdir():
        if not (paket / '__init__.py').is_file():
            continue
        for berkas in paket.rglob('*.py'):
            bagian = berkas.relative_to(akar).parts
            if any(b.startswith('test') or b == 'migrations' for b in bagian):
                continue
            if 'views' in berkas.stem or 'views' in bagian[:-1]:
                yield '/'.join(bagian), berkas


class PenguncianViewsTest(SimpleTestCase):
    def test_pemindai_mengenali_kunci_di_luar_transaksi(self):
        sumber = (
            'def tanpa():\n    ambil(1, lock=True)\n'
            '@transaction.atomic\ndef dibungkus():\n    ambil(1, lock=True)\n'
            'def blok():\n    with transaction.atomic():\n        X.objects.select_for_update()\n'
            'def baca():\n    ambil(1, lock=False)\n')
        self.assertEqual(fungsi_pengunci(sumber), {'tanpa': False, 'dibungkus': True, 'blok': True})

    def test_fungsi_views_yang_mengunci_baris_berjalan_dalam_transaksi(self):
        semua = {f'{jalur}:{nama}': dalam
                 for jalur, berkas in modul_views()
                 for nama, dalam in fungsi_pengunci(berkas.read_text(encoding='utf-8-sig')).items()}
        self.assertIn('pasien/poli_workflow_views.py:poli_lampiran_upload', semua)
        self.assertEqual(sorted(k for k, dalam in semua.items() if not dalam), [])


@contextmanager
def penguncian_ketat():
    """Di SQLite, nyalakan aturan penguncian seperti di PostgreSQL."""
    if connection.features.has_select_for_update:
        yield
        return
    with mock.patch.object(connection.features, 'has_select_for_update', True), \
            mock.patch.object(connection.ops, 'for_update_sql', lambda *a, **k: ''):
        yield


@override_settings(POLI_BEDAH_WORKFLOW_ENABLED=True, STORAGES=TEST_STORAGES)
class TulisBedahDalamTransaksiTest(TransactionTestCase):
    def setUp(self):
        media = tempfile.mkdtemp()
        self.addCleanup(shutil.rmtree, media, True)
        ganti = override_settings(MEDIA_ROOT=media)
        ganti.enable()
        self.addCleanup(ganti.disable)
        unit = UnitKerja.objects.get_or_create(
            code='POLI-BEDAH', defaults={'name': 'Poliklinik Spesialis Bedah', 'level': 3})[0]
        dpjp = PoliFixture._account('dpjp_kunci', 'DOKTER_SPESIALIS', unit)
        pengesah = PoliFixture._account('pengesah_kunci', 'PEREKAM_MEDIS', unit)
        pasien = Pasien.objects.create(
            no_rm='QA-KUNCI', nama_lengkap='Pasien Uji Kunci', tanggal_lahir='1980-02-02',
            jenis_kelamin='L')
        self.visit = KunjunganPasien.objects.create(
            pasien=pasien, no_kunjungan='QA-KUNCI-1', jenis_kunjungan='RAJAL',
            tanggal_masuk=timezone.now(), unit_kerja=unit, poliklinik='POLI_BEDAH')
        hari = timezone.localdate()
        PenugasanDpjpEpisode.objects.create(
            visit=self.visit, doctor=dpjp, unit=unit, assignment_type='PRIMARY', valid_from=hari,
            valid_until=hari + timezone.timedelta(days=30), is_active=True,
            source_version='TEST-KUNCI-1', assigned_by=pengesah)
        self.client.force_login(dpjp)

    def kirim(self, rute, data=None, **opsi):
        with penguncian_ketat():
            return self.client.post(reverse(f'pasien:{rute}', args=[self.visit.pk]), data, **opsi)

    def test_unggah_lampiran(self):
        isi = b'%PDF-1.4 uji'
        res = self.kirim('poli_lampiran_upload', {
            'filename': 'hasil.pdf', 'size': str(len(isi)), 'sha256': hashlib.sha256(isi).hexdigest(),
            'file': SimpleUploadedFile('hasil.pdf', isi), 'fase': 'PENUNJANG_LUAR'})
        self.assertEqual(res.status_code, 200, res.content)
        self.assertEqual(LampiranAsesmen.objects.get().fase, 'PENUNJANG_LUAR')

    def test_ubah_judul_dan_fase(self):
        lampiran = LampiranAsesmen.objects.create(
            kunjungan=self.visit, jenis='LAINNYA', file='uji/foto.png', nama_asli='foto.png')
        res = self.kirim('poli_lampiran_ubah', {
            'lampiran_id': lampiran.pk, 'judul': 'Luka hari ketiga', 'fase': 'PASCA_TINDAKAN'})
        self.assertEqual(res.status_code, 302)
        lampiran.refresh_from_db()
        self.assertEqual((lampiran.judul, lampiran.fase), ('Luka hari ketiga', 'PASCA_TINDAKAN'))

    def test_tindakan_dan_ekspor_edukasi_menjawab_tanpa_galat(self):
        for rute, data, opsi in (
                ('poli_tindakan_tambah', {}, {}),
                ('poli_tindakan_void', {'line_id': 'x', 'request_id': str(uuid.uuid4())}, {}),
                ('poli_edukasi_ekspor', json.dumps({}), {'content_type': 'application/json'})):
            with self.subTest(rute):
                self.assertEqual(self.kirim(rute, data, **opsi).status_code, 400)
