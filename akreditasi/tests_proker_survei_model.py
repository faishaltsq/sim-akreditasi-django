"""Tes model survei kepuasan rawat inap dan seed instrumennya (Task 9.1)."""
import uuid
from datetime import date
from io import StringIO
from pathlib import Path

from django.conf import settings
from django.contrib import admin
from django.core.exceptions import ValidationError
from django.core.management import call_command
from django.db import IntegrityError, transaction
from django.db.models import ProtectedError
from django.test import TestCase
from django.urls import reverse

from akreditasi.management.commands import seed_proker_master
from akreditasi.proker_models import (
    SKEMA_IDENTITAS, ButirSurvei, InstrumenSurvei, JawabanSurvei, ResponSurvei, TautanSurvei,
)
from akreditasi.tests_utils import login, make_unit, make_user

KUTIPAN = Path(settings.BASE_DIR) / 'docs' / 'sumber' / '2026-12-12-kutipan-proker-v5.md'


def _baris(nomor):
    """Baris berkas kutipan, bernomor mulai 1."""
    return KUTIPAN.read_text(encoding='utf-8').splitlines()[nomor - 1]


def _sel(nomor):
    return [sel.strip() for sel in _baris(nomor).strip().strip('|').split('|')]


def _butir_sumber():
    """(kode, teks) dari baris 395-414; baris judul variabel dilewati."""
    return [tuple(_sel(n)[:2]) for n in range(395, 415) if len(_sel(n)) > 1]


def _seed():
    keluaran = StringIO()
    call_command('seed_proker_master', stdout=keluaran)
    return keluaran.getvalue()


class SeedSurveiTests(TestCase):
    def setUp(self):
        self.keluaran = _seed()
        self.instrumen = InstrumenSurvei.objects.get(kode='SURVEI-RANAP-1')

    def test_keluaran_menyebut_baris_instrumen(self):
        self.assertIn('Instrumen survei: 1 dibuat, 0 diperbarui, 0 tetap.', self.keluaran)
        InstrumenSurvei.objects.update(judul='salah')
        self.assertIn('Instrumen survei: 0 dibuat, 1 diperbarui, 0 tetap.', _seed())
        self.assertIn('Instrumen survei: 0 dibuat, 0 diperbarui, 1 tetap.', _seed())

    def test_admin_bisa_menonaktifkan_instrumen(self):
        admin_rs = make_user('root_sv', 'SUPER_ADMIN')
        type(admin_rs).objects.filter(pk=admin_rs.pk).update(is_staff=True, is_superuser=True)
        login(self.client, admin_rs)
        url = reverse('admin:akreditasi_instrumensurvei_change', args=[self.instrumen.pk])
        halaman = self.client.get(url)
        self.assertEqual(halaman.status_code, 200)
        data = {}  # centang "aktif" tidak dikirim = dimatikan
        for formset in halaman.context['inline_admin_formsets']:
            kelola = formset.formset.management_form
            data.update({kelola.add_prefix(k): v for k, v in kelola.initial.items()})
            for form in formset.formset.initial_forms:
                for nama in ('id', 'instrumen'):
                    data[form.add_prefix(nama)] = form[nama].value()
        self.assertEqual(self.client.post(url, data).status_code, 302)
        self.instrumen.refresh_from_db()
        self.assertFalse(self.instrumen.aktif)
        self.assertEqual(self.instrumen.butir.count(), 16)

    def test_seed_16_butir_5_variabel(self):
        self.assertEqual((self.instrumen.jenis, self.instrumen.aktif), ('RANAP', True))
        variabel = [b.variabel for b in self.instrumen.butir.order_by('urutan')]
        self.assertEqual(variabel, list('DDDPPPGGGFFFTTTT'))
        self.assertEqual(
            list(self.instrumen.butir.order_by('urutan').values_list('urutan', flat=True)),
            list(range(1, 17)))

    def test_butir_teks_persis(self):
        sumber = _butir_sumber()
        self.assertEqual(len(sumber), 16)
        self.assertEqual(
            list(self.instrumen.butir.order_by('urutan').values_list('kode', 'teks')), sumber)

    def test_judul_dan_nama_variabel_persis(self):
        self.assertEqual(self.instrumen.judul, f'{_baris(379)} {_baris(380)}')
        nama = dict(ButirSurvei.VARIABEL_CHOICES)
        self.assertEqual(
            [nama[v] for v in 'DPGFT'], [_sel(n)[0] for n in (394, 398, 402, 406, 410)])

    def test_label_skala_lima_label_persis(self):
        for butir in self.instrumen.butir.all():
            self.assertEqual(butir.label_skala, _sel(389))
        self.assertEqual(len(_sel(389)), 5)
        self.assertEqual(list(seed_proker_master.KETERANGAN_SKALA), _sel(390))

    def test_saran_dan_penutup_persis(self):
        for field, nomor in (('saran_1', 417), ('saran_2', 420)):
            self.assertEqual(
                f'{ResponSurvei._meta.get_field(field).verbose_name}:', _baris(nomor))
        self.assertEqual(seed_proker_master.UCAPAN_TERIMA_KASIH, _baris(423))

    def test_skema_identitas_lima_kunci(self):
        self.assertEqual(
            list(SKEMA_IDENTITAS),
            ['hubungan', 'kelas', 'tanggal_pengisian', 'lama_dirawat_hari', 'pembiayaan'])
        self.assertEqual(SKEMA_IDENTITAS['hubungan'][1], ('Pasien', 'Keluarga'))
        self.assertEqual(SKEMA_IDENTITAS['kelas'][1], ('VIP/I', 'II', 'III'))
        self.assertEqual(SKEMA_IDENTITAS['pembiayaan'][1], ('BPJS', 'Asuransi', 'Umum'))
        sumber = ' '.join(_baris(n) for n in range(382, 386))
        for label, _jenis in SKEMA_IDENTITAS.values():
            self.assertIn(f'| {label} |', sumber)

    def test_seed_idempoten(self):
        sebelum = list(ButirSurvei.objects.order_by('pk').values())
        keluaran = _seed()
        self.assertIn('Butir survei: 0 dibuat, 0 diperbarui, 16 tetap.', keluaran)
        self.assertEqual(InstrumenSurvei.objects.count(), 1)
        self.assertEqual(list(ButirSurvei.objects.order_by('pk').values()), sebelum)

    def test_seed_ulang_mempertahankan_jawaban_dan_pilihan_nonaktif(self):
        butir = self.instrumen.butir.get(kode='D1')
        respons = ResponSurvei.objects.create(
            unit=make_unit(name='Bangsal Uji', code='BGS-UJI'), instrumen=self.instrumen,
            mode='PUBLIK')
        jawaban = JawabanSurvei.objects.create(respons=respons, butir=butir, nilai=4)
        InstrumenSurvei.objects.update(aktif=False, judul='salah')
        ButirSurvei.objects.filter(pk=butir.pk).update(teks='salah')

        self.assertIn('0 dibuat, 1 diperbarui, 15 tetap', _seed())

        self.instrumen.refresh_from_db()
        butir.refresh_from_db()
        jawaban.refresh_from_db()
        self.assertFalse(self.instrumen.aktif)
        self.assertEqual(self.instrumen.judul, f'{_baris(379)} {_baris(380)}')
        self.assertEqual(butir.teks, _butir_sumber()[0][1])
        self.assertEqual((jawaban.butir_id, jawaban.nilai), (butir.pk, 4))


class ModelSurveiTests(TestCase):
    def setUp(self):
        self.unit = make_unit(name='Bangsal Uji', code='BGS-UJI')
        self.instrumen = InstrumenSurvei.objects.create(
            kode='UJI', judul='Uji', jenis='RANAP')
        self.butir = ButirSurvei.objects.create(
            instrumen=self.instrumen, kode='D1', variabel='D', teks='x', urutan=1)

    def respons(self, **isi):
        isi.setdefault('mode', 'PUBLIK')
        return ResponSurvei.objects.create(unit=self.unit, instrumen=self.instrumen, **isi)

    def assertDitolakDatabase(self, buat):
        with self.assertRaises(IntegrityError), transaction.atomic():
            buat()

    def test_nilai_di_luar_1_5_ditolak(self):
        respons = self.respons()
        for nilai in (0, 6, -1):
            with self.subTest(nilai=nilai):
                with self.assertRaises(ValidationError):
                    JawabanSurvei(respons=respons, butir=self.butir, nilai=nilai).full_clean()
                self.assertDitolakDatabase(lambda: JawabanSurvei.objects.create(
                    respons=respons, butir=self.butir, nilai=nilai))
        for nilai in (1, 5):
            JawabanSurvei.objects.create(
                respons=self.respons(), butir=self.butir, nilai=nilai)

    def test_token_unik(self):
        isi = {'unit': self.unit, 'instrumen': self.instrumen, 'token': 'sama'}
        tautan = TautanSurvei.objects.create(**isi)
        self.assertTrue(tautan.aktif)
        self.assertDitolakDatabase(lambda: TautanSurvei.objects.create(**isi))

    def test_jawaban_unik_per_butir(self):
        respons = self.respons()
        JawabanSurvei.objects.create(respons=respons, butir=self.butir, nilai=3)
        self.assertDitolakDatabase(lambda: JawabanSurvei.objects.create(
            respons=respons, butir=self.butir, nilai=4))

    def test_kunci_kirim_sekali_pakai(self):
        kunci = uuid.uuid4()
        self.respons(kunci_kirim=kunci)
        self.assertDitolakDatabase(lambda: self.respons(kunci_kirim=kunci))
        self.respons()
        self.respons()  # tanpa kunci tidak saling bertabrakan

    def test_butir_dan_instrumen_berjawaban_tidak_bisa_dihapus(self):
        JawabanSurvei.objects.create(respons=self.respons(), butir=self.butir, nilai=3)
        for obj in (self.butir, self.instrumen, self.unit):
            with self.subTest(obj=type(obj).__name__), self.assertRaises(ProtectedError):
                obj.delete()

    def test_mode_publik_menolak_no_rm_dan_pengisi(self):
        petugas = make_user('petugas', 'STAF', unit=self.unit)
        self.assertDitolakDatabase(lambda: self.respons(no_rm='00-12-34'))
        self.assertDitolakDatabase(lambda: self.respons(dibuat_oleh=petugas))
        self.respons(mode='PETUGAS', no_rm='00-12-34', dibuat_oleh=petugas)

    def test_identitas_di_luar_skema_dibuang_saat_disimpan(self):
        sah = {
            'hubungan': 'Keluarga', 'kelas': 'VIP/I', 'tanggal_pengisian': '2027-01-31',
            'lama_dirawat_hari': 3, 'pembiayaan': 'BPJS',
        }
        respons = self.respons(identitas={
            **sah, 'nama': 'Budi', 'no_rm': '00-12-34', 'telepon': '0812'})
        respons.refresh_from_db()
        self.assertEqual(respons.identitas, sah)

        respons.identitas = {**sah, 'nama': 'Budi'}
        respons.save(update_fields=['identitas'])
        respons.refresh_from_db()
        self.assertEqual(respons.identitas, sah)

    def test_identitas_bernilai_tidak_sah_dibuang(self):
        for identitas in (
            {'hubungan': 'Budi', 'kelas': ['II'], 'pembiayaan': 'Budi Santoso'},
            {'tanggal_pengisian': 'Budi', 'lama_dirawat_hari': '001234'},
            {'tanggal_pengisian': 5, 'lama_dirawat_hari': 123456},
            {'lama_dirawat_hari': True}, {'lama_dirawat_hari': -1},
            ['nama'], 'Budi', None,
        ):
            with self.subTest(identitas=identitas):
                self.assertEqual(self.respons(identitas=identitas).identitas, {})
        # Objek tanggal dari formulir disimpan sebagai teks ISO.
        self.assertEqual(
            self.respons(identitas={'tanggal_pengisian': date(2027, 2, 1)}).identitas,
            {'tanggal_pengisian': '2027-02-01'})

    def test_admin_tidak_membuka_data_responden(self):
        for model in (ResponSurvei, JawabanSurvei, TautanSurvei):
            self.assertNotIn(model, admin.site._registry)
        halaman = admin.site._registry[InstrumenSurvei]
        self.assertFalse(halaman.has_add_permission(None))
        self.assertFalse(halaman.has_delete_permission(None))
