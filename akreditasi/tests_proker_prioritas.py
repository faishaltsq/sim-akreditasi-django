"""Tes skor USG, tingkat risiko, peringkat, rollup, dan pemeriksa USG (Tahap 5)."""
from datetime import timedelta

from django.test import TestCase
from django.utils import timezone

from akreditasi import risiko_models
from akreditasi.proker_models import MasalahUnit
from akreditasi.proker_services import alur, prioritas
from akreditasi.proker_services.alur import AlurDitolak, jalankan_aksi
from akreditasi.proker_services.program import buat_program
from akreditasi.risiko_models import RisikoUnit, tingkat_risiko
from akreditasi.system_models import SystemConfig
from akreditasi.tests_utils import make_unit, make_user

PESAN = 'Tambahkan minimal satu masalah di Tahap 5 sebelum mengajukan.'


class PrioritasDasar(TestCase):
    def setUp(self):
        self.l1 = make_unit('A24-DIRUT', 'Direktur', level=1, jenjang_proker=1)
        self.l2 = make_unit('A24-BID', 'Bidang', level=2, jenjang_proker=2, induk_proker=self.l1)
        self.l3 = make_unit('A24-IRIN', 'Instalasi', level=3, jenjang_proker=3, induk_proker=self.l2)
        self.l4 = make_unit('A24-BANGSAL', 'Bangsal Melati', level=4, jenjang_proker=4, induk_proker=self.l3)
        self.l4b = make_unit('A24-BANGSAL2', 'Bangsal Mawar', level=4, jenjang_proker=4, induk_proker=self.l3)
        self.k4 = make_user('k4_a24', 'KEPALA_UNIT', unit=self.l4)
        self.admin = make_user('adm_a24', 'ADMIN_RS')
        self.rk = buat_program(self.l4, 2027, self.admin)

    def masalah(self, program=None, judul='M', u=1, s=1, g=1, dampak=1, probabilitas=1):
        return MasalahUnit.objects.create(
            program=program or self.rk, judul=judul, u=u, s=s, g=g,
            dampak=dampak, probabilitas=probabilitas)


class SkorTests(PrioritasDasar):
    def test_usg_contoh_dokumen(self):
        m = self.masalah(u=5, s=5, g=4)
        self.assertEqual(prioritas.skor_usg(m), 14)

    def test_skor_risiko_dampak_kali_probabilitas(self):
        self.assertEqual(prioritas.skor_risiko(self.masalah(dampak=4, probabilitas=5)), 20)

    def test_tingkat_risiko_mengikuti_system_config(self):
        self.assertEqual(
            [tingkat_risiko(x) for x in (20, 15, 10, 5, 4)],
            ['SANGAT_TINGGI', 'TINGGI', 'SEDANG', 'RENDAH', 'SANGAT_RENDAH'])
        self.assertIs(prioritas.tingkat_risiko, risiko_models.tingkat_risiko)
        for dampak, probabilitas in ((4, 5), (3, 5), (2, 5), (1, 5), (2, 2)):
            r = RisikoUnit(dampak=dampak, probabilitas=probabilitas)
            self.assertEqual(r.risk_level, tingkat_risiko(dampak * probabilitas))


class PeringkatTests(PrioritasDasar):
    def test_peringkat_tiebreak(self):
        awal = timezone.now() - timedelta(days=2)
        rendah = self.masalah(judul='risiko12', u=5, s=5, g=4, dampak=3, probabilitas=4)
        tinggi = self.masalah(judul='risiko20', u=5, s=5, g=4, dampak=4, probabilitas=5)
        lama = self.masalah(judul='lama', u=5, s=5, g=4, dampak=3, probabilitas=4)
        MasalahUnit.objects.filter(pk=lama.pk).update(dibuat_at=awal)
        lama.refresh_from_db()
        hasil = prioritas.peringkat(MasalahUnit.objects.all())
        self.assertEqual([m.judul for m in hasil], ['risiko20', 'lama', 'risiko12'])
        self.assertEqual(hasil[2].pk, rendah.pk)
        self.assertEqual(hasil[0].pk, tinggi.pk)

    def test_usg_lebih_besar_mengalahkan_risiko(self):
        self.masalah(judul='usg-rendah', u=1, s=1, g=1, dampak=5, probabilitas=5)
        self.masalah(judul='usg-tinggi', u=3, s=3, g=3)
        self.assertEqual(prioritas.peringkat(MasalahUnit.objects.all())[0].judul, 'usg-tinggi')

    def test_pk_pemutus_akhir(self):
        sama = timezone.now()
        a = self.masalah(judul='a')
        b = self.masalah(judul='b')
        MasalahUnit.objects.update(dibuat_at=sama)
        self.assertEqual([m.pk for m in prioritas.peringkat(MasalahUnit.objects.all())], [a.pk, b.pk])

    def test_prioritas_teratas_batas_10(self):
        for i in range(12):
            self.masalah(judul=f'm{i}', u=1 + i % 5)
        hasil = prioritas.prioritas_teratas(self.rk)
        self.assertEqual(len(hasil), 10)
        self.assertEqual(set(hasil[0]), {'masalah', 'usg', 'risiko', 'tingkat', 'tingkat_label'})
        self.assertEqual(len(prioritas.prioritas_teratas(self.rk, n=3)), 3)

    def test_prioritas_teratas_hanya_milik_program_sendiri(self):
        self.masalah(judul='sendiri')
        lain = buat_program(self.l4b, 2027, self.admin)
        self.masalah(lain, judul='lain')
        self.assertEqual([r['masalah'].judul for r in prioritas.prioritas_teratas(self.rk)], ['sendiri'])

    def test_baris_memuat_tingkat(self):
        self.masalah(dampak=5, probabilitas=4)
        baris = prioritas.prioritas_teratas(self.rk)[0]
        self.assertEqual(baris['risiko'], 20)
        self.assertEqual(baris['tingkat'], 'SANGAT_TINGGI')


class RollupTests(PrioritasDasar):
    def test_rollup_l3_menggabungkan_rk_unit_turunan(self):
        inst = buat_program(self.l3, 2027, self.admin)
        rk2 = buat_program(self.l4b, 2027, self.admin)
        self.rk.induk = inst
        self.rk.save()
        rk2.induk = inst
        rk2.save()
        self.masalah(judul='dari-melati', u=2)
        self.masalah(rk2, judul='dari-mawar', u=5)
        self.masalah(inst, judul='milik-inst', u=3)
        hasil = prioritas.rollup_masalah(inst)
        self.assertEqual([r['masalah'].judul for r in hasil], ['dari-mawar', 'milik-inst', 'dari-melati'])
        self.assertEqual(hasil[0]['program_asal'], rk2)
        self.assertEqual(hasil[2]['program_asal'], self.rk)
        self.assertEqual(
            set(hasil[0]), {'masalah', 'usg', 'risiko', 'tingkat', 'tingkat_label', 'program_asal'})

    def test_rollup_rekursif_tahan_siklus_satu_query_masalah(self):
        inst = buat_program(self.l3, 2027, self.admin)
        rk2 = buat_program(self.l4b, 2027, self.admin)
        self.rk.induk = inst
        self.rk.save()
        rk2.induk = self.rk
        rk2.save()
        inst.induk = rk2
        inst.save()
        self.masalah(judul='a')
        self.masalah(rk2, judul='b')
        hasil = prioritas.rollup_masalah(inst)
        self.assertEqual({r['masalah'].judul for r in hasil}, {'a', 'b'})

    def test_rollup_masalah_diambil_satu_query(self):
        inst = buat_program(self.l3, 2027, self.admin)
        for rk in (self.rk, buat_program(self.l4b, 2027, self.admin)):
            rk.induk = inst
            rk.save()
            self.masalah(rk, judul=rk.unit.code)
        program = type(inst).objects.get(pk=inst.pk)
        # 1 query per level turunan (inst -> RK: 2 level) + 1 query masalah; tanpa N+1 per baris
        SystemConfig._solo_cache = None
        SystemConfig.get_solo()  # singgahan 10 detik: jangan sampai terhitung
        with self.assertNumQueries(3):
            hasil = prioritas.rollup_masalah(program)
            for r in hasil:
                r['program_asal'].nomor


class PemeriksaTests(PrioritasDasar):
    def test_terdaftar_saat_impor(self):
        self.assertIn(prioritas.pemeriksa_usg, alur.PEMERIKSA_AJUKAN)

    def test_bukan_rk_unit_dilewati(self):
        inst = buat_program(self.l3, 2027, self.admin)
        self.assertEqual(prioritas.pemeriksa_usg(inst), [])

    def test_pemeriksa_usg_menghalangi_ajukan_tanpa_masalah(self):
        with self.assertRaises(AlurDitolak) as ctx:
            jalankan_aksi(self.rk, 'AJUKAN', self.k4)
        self.assertIn(PESAN, str(ctx.exception))
        self.rk.refresh_from_db()
        self.assertEqual(self.rk.status, 'DRAF')

    def test_dengan_satu_masalah_lolos(self):
        self.masalah()
        jalankan_aksi(self.rk, 'AJUKAN', self.k4)
        self.assertEqual(self.rk.status, 'DIAJUKAN')
