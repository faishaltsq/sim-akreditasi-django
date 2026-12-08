"""Lengkapi katalog aktif STARKES 2024 menjadi tepat 800 EP tanpa menghapus apa pun.

Latar belakang (produksi, Desember 2026): katalog aktif hanya memuat 794 EP
karena parser PDF dulu melewatkan beberapa EP, sehingga ``seed_poli_bedah_ep``
dan ``seed_poli_jantung_ep`` menolak berjalan (penjaga 800 EP). Di database yang
sama ada framework arsip berisi EP lama, termasuk 744 EP berkode ``... [2024]``:
sisa impor lama yang menambah suffix supaya tidak bertabrakan dengan kode 2022.
EP berakhiran ``[2024]`` itu membawa penilaian (QualityRecord, bukti, korelasi
asesmen), sehingga ``import_instrumen_2024`` (rekonsiliasi legacy) menolaknya.

Perintah ini mengambil jalur yang tidak merusak: ia hanya MENAMBAH EP yang absen
dari katalog aktif, memakai fixture ``standar_akreditasi_2024.json`` sebagai sumber
yang sama dengan impor. Ia tidak memindahkan, mengubah, atau menghapus baris yang
sudah ada. Penilaian di framework arsip (termasuk EP ``[2024]``) tetap utuh di
tempatnya; pemindahannya ke katalog aktif adalah keputusan manusia lewat alur
pemetaan edisi (``catalogue_services``), bukan sesuatu yang ditebak di sini.

Pengaman:

* katalog aktif harus tunggal dan berversi 2024;
* EP di katalog aktif yang tidak ada di fixture ("ekstra") menghentikan perintah:
  menambah EP tidak akan menghasilkan 800 dan menghapusnya butuh keputusan manusia;
* seluruh penulisan satu transaksi; setelahnya jumlah EP aktif harus tepat 800 dan
  jumlah baris EP serta semua baris yang merujuknya (penilaian, bukti, korelasi)
  di luar katalog aktif harus sama persis dengan sebelumnya, kalau tidak dibatalkan;
* idempoten: tanpa EP yang absen, perintah tidak menulis apa-apa.

Pakai::

    python manage.py lengkapi_katalog_2024 --dry-run
    python manage.py lengkapi_katalog_2024
"""

from __future__ import annotations

from collections import OrderedDict
from pathlib import Path

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from akreditasi import instrumen_2024
from akreditasi.management.commands.import_instrumen_2024 import (
    DEFAULT_FIXTURE, load_fixture,
)
from akreditasi.models import Category, EvidenceFile, EvidenceReq, Framework, StandardItem

EXPECTED_EDITION = '2024'
EXPECTED_EP_COUNT = 800
SUFFIX_2024 = ' [2024]'


def _fixture_eps(standards):
    """``OrderedDict {kode_ep: (bab, kode_standar, urutan_dalam_bab, ep)}`` mengikuti urutan impor."""
    by_bab = OrderedDict()
    for code in sorted(standards, key=instrumen_2024.sort_code_key):
        by_bab.setdefault(code.split()[0], []).append(code)
    eps = OrderedDict()
    for prefix in instrumen_2024.BAB_ORDER:
        urutan = 0
        for code in by_bab.get(prefix, []):
            for ep in standards[code]:
                urutan += 1
                eps[f"{code} EP {ep['letter']}"] = (prefix, code, urutan, ep)
    return eps


def _referensi(item_ids):
    """Peta ``{item_id: jumlah baris penilaian/bukti yang merujuknya}``.

    Menelusuri SEMUA relasi balik ``StandardItem`` (QualityRecord, EvidenceReq,
    KorelasiEpAsesmen, TindakanAsesmen, dan relasi apa pun yang ditambahkan nanti),
    ditambah berkas bukti lewat ``EvidenceReq``. EvidenceReq kosong tanpa berkas
    tidak dihitung sebagai penilaian: ia hanya kerangka bukti yang ikut dibuat impor.
    """
    jumlah = {pk: 0 for pk in item_ids}
    if not item_ids:
        return jumlah
    for rel in StandardItem._meta.related_objects:
        if rel.related_model is EvidenceReq or not (rel.one_to_many or rel.one_to_one):
            continue
        model = rel.related_model
        for pk in model.objects.filter(
                **{f'{rel.field.name}__in': item_ids}).values_list(rel.field.name, flat=True):
            jumlah[pk] += 1
    for pk in EvidenceFile.objects.filter(
            requirement__standard_item__in=item_ids).values_list(
            'requirement__standard_item', flat=True):
        jumlah[pk] += 1
    return jumlah


def _jejak_penilaian(framework_aktif):
    """Sidik jari semua yang tidak boleh berubah: baris EP dan referensinya di luar katalog aktif."""
    luar = list(StandardItem.objects.exclude(
        category__framework=framework_aktif).values_list('pk', flat=True))
    return len(luar), sorted(_referensi(luar).items())


class Command(BaseCommand):
    help = ('Lengkapi katalog aktif STARKES 2024 menjadi 800 EP dengan menambah EP yang absen. '
            'Tidak menghapus, memindahkan, atau mengubah baris yang sudah ada.')

    def add_arguments(self, parser):
        parser.add_argument('--dry-run', action='store_true',
                            help='Cetak rencana tepat seperti yang akan dikerjakan tanpa menulis apa pun.')
        parser.add_argument('--fixture', default=None,
                            help=f'Fixture sumber (bawaan: {DEFAULT_FIXTURE}).')

    # -- sumber ------------------------------------------------------------
    def _muat(self, fixture):
        path = Path(fixture) if fixture else Path(settings.BASE_DIR) / DEFAULT_FIXTURE
        if not path.is_absolute():
            path = Path(settings.BASE_DIR) / path
        if not path.exists():
            raise CommandError(f'Fixture tidak ditemukan: {path}')
        standards = load_fixture(path)
        return _fixture_eps(standards)

    def _framework_aktif(self):
        aktif = list(Framework.objects.filter(is_active=True).order_by('-version', 'pk'))
        if not aktif:
            raise CommandError('Tidak ada katalog akreditasi aktif.')
        if len(aktif) > 1:
            raise CommandError(
                'Ada lebih dari satu katalog aktif (' + ', '.join(f'id={f.pk}' for f in aktif)
                + '). Selesaikan dulu lewat alur aktivasi katalog; perintah ini tidak memilih sendiri.')
        framework = aktif[0]
        if framework.version != EXPECTED_EDITION:
            raise CommandError(f'Katalog aktif versi {framework.version}, bukan {EXPECTED_EDITION}. '
                               'Jalankan cutover STARKES 2024 lebih dulu.')
        return framework

    # -- rencana -----------------------------------------------------------
    def _rencana(self, framework, sumber):
        aktif_kode = set(StandardItem.objects.filter(
            category__framework=framework).values_list('code', flat=True))
        absen = [k for k in sumber if k not in aktif_kode]
        ekstra = sorted(aktif_kode - set(sumber))

        per_bab = OrderedDict()
        for prefix in instrumen_2024.BAB_ORDER:
            fix = [k for k, v in sumber.items() if v[0] == prefix]
            act = {k for k in aktif_kode if k.split()[0] == prefix}
            per_bab[prefix] = {
                'fixture': len(fix),
                'aktif': len(act),
                'absen': [k for k in fix if k not in act],
                'ekstra': sorted(act - set(fix)),
            }
        ekstra_bab = sorted({k.split()[0] for k in ekstra} - set(per_bab))
        return {'absen': absen, 'ekstra': ekstra, 'per_bab': per_bab,
                'ekstra_bab_tak_dikenal': ekstra_bab, 'jumlah_aktif': len(aktif_kode)}

    def _analisis_grup(self, framework, sumber, absen):
        """Tiga kelompok baris: katalog aktif, EP ``[2024]``, dan sisanya, per framework."""
        luar = StandardItem.objects.exclude(category__framework=framework)
        suffix = list(luar.filter(code__endswith=SUFFIX_2024))
        sisa = luar.exclude(code__endswith=SUFFIX_2024)

        ref_suffix = _referensi([i.pk for i in suffix])
        ref_sisa = _referensi(list(sisa.values_list('pk', flat=True)))
        aktif_kode = set(StandardItem.objects.filter(
            category__framework=framework).values_list('code', flat=True))

        baris = []
        for fw in Framework.objects.order_by('pk'):
            n_aktif = StandardItem.objects.filter(category__framework=fw).count()
            n_suffix = sum(1 for i in suffix if i.category.framework_id == fw.pk)
            baris.append({
                'framework': fw, 'total': n_aktif, 'suffix': n_suffix,
                'tanpa_suffix': n_aktif - n_suffix,
            })

        padanan = {}
        for item in suffix:
            kode = item.code[:-len(SUFFIX_2024)]
            padanan[item.pk] = ('aktif' if kode in aktif_kode
                                else 'absen' if kode in absen
                                else 'tidak ada di 2024')
        suffix_dinilai = [i for i in suffix if ref_suffix[i.pk]]
        return {
            'baris': baris,
            'suffix_total': len(suffix),
            'suffix_dinilai': len(suffix_dinilai),
            'suffix_padanan': {
                label: sum(1 for i in suffix if padanan[i.pk] == label)
                for label in ('aktif', 'absen', 'tidak ada di 2024')},
            'suffix_dinilai_padanan': {
                label: sum(1 for i in suffix_dinilai if padanan[i.pk] == label)
                for label in ('aktif', 'absen', 'tidak ada di 2024')},
            'suffix_dinilai_absen': sorted(
                i.code for i in suffix_dinilai if padanan[i.pk] == 'absen'),
            'suffix_dinilai_tanpa_padanan': sorted(
                i.code for i in suffix_dinilai if padanan[i.pk] == 'tidak ada di 2024'),
            'sisa_total': sisa.count(),
            'sisa_dinilai': sum(1 for v in ref_sisa.values() if v),
        }

    # -- laporan -----------------------------------------------------------
    def _cetak(self, framework, sumber, rencana, grup, dry_run):
        w = self.stdout.write
        w('=' * 68)
        w('DRY RUN: tidak ada yang ditulis' if dry_run else 'LENGKAPI KATALOG 2024')
        w('=' * 68)
        w(f'Katalog aktif : id={framework.pk} "{framework.name}" (versi {framework.version})')
        w(f'EP aktif      : {rencana["jumlah_aktif"]}   EP fixture: {len(sumber)}   '
          f'absen: {len(rencana["absen"])}   ekstra: {len(rencana["ekstra"])}')
        w('')
        w('Kelompok baris di database:')
        for b in grup['baris']:
            fw = b['framework']
            w(f'  framework id={fw.pk} {"AKTIF" if fw.is_active else "arsip"} '
              f'({fw.lifecycle}) "{fw.name}": {b["total"]} EP, '
              f'{b["suffix"]} berkode "[2024]", {b["tanpa_suffix"]} kode biasa')
        w(f'  EP "[2024]" total {grup["suffix_total"]}, berisi penilaian/bukti {grup["suffix_dinilai"]}')
        w(f'    padanan di katalog aktif: {grup["suffix_padanan"]["aktif"]}; '
          f'padanan termasuk EP absen: {grup["suffix_padanan"]["absen"]}; '
          f'tanpa padanan 2024: {grup["suffix_padanan"]["tidak ada di 2024"]}')
        w(f'    yang berisi penilaian -> aktif {grup["suffix_dinilai_padanan"]["aktif"]}, '
          f'absen {grup["suffix_dinilai_padanan"]["absen"]}, '
          f'tanpa padanan {grup["suffix_dinilai_padanan"]["tidak ada di 2024"]}')
        w(f'  EP lain di luar katalog aktif: {grup["sisa_total"]}, berisi penilaian/bukti {grup["sisa_dinilai"]}')
        w('')
        w('Per bab (fixture / aktif / absen / ekstra):')
        for prefix, r in rencana['per_bab'].items():
            w(f'  {prefix:8s} {r["fixture"]:4d} {r["aktif"]:4d} {len(r["absen"]):4d} {len(r["ekstra"]):4d}')
        w('')
        w(f'EP yang absen dari katalog aktif ({len(rencana["absen"])}):')
        for kode in rencana['absen']:
            w(f'  + {kode}')
        if not rencana['absen']:
            w('  (tidak ada)')
        if grup['suffix_dinilai_absen']:
            w('Penilaian pada EP "[2024]" yang padanannya absen (tetap di arsip, tidak dipindah):')
            for kode in grup['suffix_dinilai_absen']:
                w(f'  ~ {kode}')
        if grup['suffix_dinilai_tanpa_padanan']:
            w('Penilaian pada EP "[2024]" tanpa padanan di instrumen 2024 (tetap di arsip):')
            for kode in grup['suffix_dinilai_tanpa_padanan'][:20]:
                w(f'  ~ {kode}')
        if rencana['ekstra']:
            w(self.style.ERROR(
                f'BLOKIR: {len(rencana["ekstra"])} EP di katalog aktif tidak ada di fixture '
                '(perlu keputusan manusia, tidak dihapus otomatis): '
                + ', '.join(rencana['ekstra'][:20])))
        w('')
        w('Tidak ada baris yang dihapus, dipindah, atau diubah di luar penambahan EP di atas.')

    # -- eksekusi ----------------------------------------------------------
    def handle(self, *args, **options):
        dry_run = options['dry_run']
        sumber = self._muat(options['fixture'])
        framework = self._framework_aktif()
        rencana = self._rencana(framework, sumber)
        grup = self._analisis_grup(framework, sumber, rencana['absen'])
        self._cetak(framework, sumber, rencana, grup, dry_run)

        if rencana['ekstra']:
            if dry_run:
                return
            raise CommandError(
                'Dibatalkan: katalog aktif memuat EP yang tidak ada di instrumen 2024; '
                'menambah EP tidak akan menghasilkan 800. Tidak ada yang ditulis.')
        if len(sumber) != EXPECTED_EP_COUNT:
            raise CommandError(f'Fixture memuat {len(sumber)} EP, bukan {EXPECTED_EP_COUNT}.')
        if not rencana['absen']:
            self.stdout.write(self.style.SUCCESS('Katalog aktif sudah lengkap 800 EP; tidak ada perubahan.'))
            return
        if dry_run:
            return

        with transaction.atomic():
            sebelum = _jejak_penilaian(framework)
            self._tulis(framework, sumber, rencana['absen'])
            total = StandardItem.objects.filter(category__framework=framework).count()
            if total != EXPECTED_EP_COUNT:
                raise CommandError(
                    f'Dibatalkan: katalog aktif {total} EP setelah penambahan, bukan {EXPECTED_EP_COUNT}.')
            if _jejak_penilaian(framework) != sebelum:
                raise CommandError(
                    'Dibatalkan: baris EP atau penilaian di luar katalog aktif berubah. '
                    'Tidak ada yang ditulis.')
        from akreditasi.context_processors import invalidate_catalogue_caches
        invalidate_catalogue_caches()
        self.stdout.write(self.style.SUCCESS(
            f'Selesai: {len(rencana["absen"])} EP ditambahkan; katalog aktif kini {EXPECTED_EP_COUNT} EP.'))

    def _tulis(self, framework, sumber, absen):
        for kode in absen:
            prefix, standar, urutan, ep = sumber[kode]
            meta = instrumen_2024.BAB_META[prefix]
            kategori, _ = Category.objects.get_or_create(
                framework=framework, code=prefix,
                defaults={'name': meta['name'], 'order': meta['order'],
                          'kelompok': meta['kelompok']})
            item = StandardItem.objects.create(
                category=kategori, code=kode, sub_standard=standar,
                sub_title=ep['evidence_detail'][:250],
                description=ep['description'][:2000], order=urutan)
            for tipe in ep['evidence_types']:
                EvidenceReq.objects.create(
                    standard_item=item, category_type=tipe, is_mandatory=True,
                    title=(ep['evidence_detail'] or f'Bukti {tipe} — {kode}')[:300])
        # Penyebut dasbor: target per bab mengikuti fixture, sama seperti impor.
        for prefix in {sumber[k][0] for k in absen}:
            target = sum(1 for v in sumber.values() if v[0] == prefix)
            Category.objects.filter(framework=framework, code=prefix).update(
                target_ep_count=target)
