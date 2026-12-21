"""Samakan katalog aktif STARKES 2024 dengan fixture: tepat 800 kode EP, tanpa menghapus apa pun.

Latar belakang (produksi, Desember 2026): katalog aktif memuat 794 EP, tetapi
bukan 794 dari 800 fixture: ada EP yang absen (31) dan EP "ekstra" (25) yang kodenya
tidak ada di fixture (parser lama menomori ulang, mis. PROGNAS ``EP 1`` bukan ``EP a``,
atau menaruh EP di standar yang salah). Penjaga 800 di ``seed_poli_bedah_ep`` dan
``seed_poli_jantung_ep`` karena itu menolak berjalan. Di database yang sama ada
framework arsip berisi EP lama, termasuk EP berkode ``... [2024]`` yang membawa penilaian;
baris-baris itu tidak disentuh.

Tiga langkah, semuanya tanpa menghapus baris dan tanpa melepas penilaian dari barisnya:

1. **Kode ulang.** Ekstra dipasangkan dengan EP absen DI BAB YANG SAMA berdasarkan
   kemiripan teks terhadap teks fixture (``difflib``, setelah normalisasi; teks terpotong
   300 karakter dibandingkan pada awalan sepanjang yang terpendek). Pasangan dipakai bila:
   skor >= ``--ambang`` (bawaan 0,85), pasangan itu saling terbaik, dan unggul minimal 0,05
   dari kandidat terbaik berikutnya di kedua sisi (satu-lawan-satu; yang ambigu tidak
   dipetakan otomatis). Standar yang sama diberi bonus 0,03 pada peringkat (kasus
   ``EP 1`` -> ``EP a``), skor yang dilaporkan tanpa bonus. Kode ulang = UPDATE baris yang
   ada (kode, sub-standar, teks, urutan; kode lama disimpan di ``source_ep_code``), jadi
   QualityRecord, bukti, dan korelasi tetap menempel pada id baris yang sama.
2. **Pindah keluar.** Ekstra tanpa pasangan dipindahkan dari katalog aktif ke kategori
   ``LUAR-<BAB>`` di framework arsip (bukan dihapus), dilaporkan beserta jumlah
   penilaian/bukti yang dibawanya.
3. **Buat.** Kode fixture yang masih absen dibuat baru beserta EvidenceReq.

Pasca-syarat (satu transaksi, kalau tidak terpenuhi dibatalkan): himpunan kode di katalog
aktif == himpunan kode fixture (800), tidak ada baris EP yang hilang, dan jumlah baris
penilaian/bukti per EP (semua relasi balik StandardItem) sama persis dengan sebelumnya.
Idempoten. ``--dry-run`` mencetak seluruh rencana tanpa pemotongan.

Pakai::

    python manage.py lengkapi_katalog_2024 --dry-run
    python manage.py lengkapi_katalog_2024
"""

from __future__ import annotations

import re
from collections import OrderedDict
from difflib import SequenceMatcher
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
#: Ambang kemiripan teks untuk kode ulang. Salah pasang lebih mahal daripada tidak memasangkan:
#: yang gagal dipasangkan tetap aman (dipindah ke arsip bersama penilaiannya dan EP fixture dibuat
#: baru), sedangkan salah pasang menempelkan penilaian ke EP yang keliru.
AMBANG_BAWAAN = 0.85
MARGIN = 0.05          # selisih minimum terhadap kandidat terbaik berikutnya (kedua sisi)
BONUS_STANDAR = 0.03   # bonus peringkat untuk standar yang sama
PREFIKS_ARSIP = 'LUAR-'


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


def normal(teks):
    """Huruf kecil, tanpa tanda baca, spasi dilipat: bahan perbandingan teks EP."""
    return re.sub(r'\s+', ' ', re.sub(r'[^0-9a-z]+', ' ', (teks or '').lower())).strip()


def kemiripan(a, b):
    """Skor 0..1. Teks yang terpotong (parser lama memotong 300 karakter) dibandingkan pada
    awalan sepanjang yang terpendek, asalkan awalan itu cukup panjang (60 karakter)."""
    a, b = normal(a), normal(b)
    if not a or not b:
        return 0.0
    skor = SequenceMatcher(None, a, b, autojunk=False).ratio()
    n = min(len(a), len(b))
    if n >= 60 and len(a) != len(b):
        skor = max(skor, SequenceMatcher(None, a[:n], b[:n], autojunk=False).ratio())
    return skor


def cocokkan(ekstra, absen, sumber, ambang=AMBANG_BAWAAN):
    """Pasangkan ekstra (``[(pk, kode, sub_standard, deskripsi)]``) dengan kode fixture yang absen.

    Hanya di bab yang sama. Mengembalikan ``[{'pk','dari','ke','skor'}]`` satu-lawan-satu.
    """
    skor = {}
    for pk, kode, sub, desc in ekstra:
        bab = kode.split()[0]
        for tujuan in absen:
            if sumber[tujuan][0] != bab:
                continue
            mentah = kemiripan(desc, sumber[tujuan][3]['description'])
            bonus = BONUS_STANDAR if sumber[tujuan][1] == sub else 0.0
            skor[(pk, tujuan)] = (mentah, mentah + bonus)
    pasangan = []
    for pk, kode, sub, desc in ekstra:
        mine = sorted(((v[1], t) for (p, t), v in skor.items() if p == pk), reverse=True)
        if not mine:
            continue
        adj, tujuan = mine[0]
        mentah = skor[(pk, tujuan)][0]
        if mentah < ambang:
            continue
        if len(mine) > 1 and adj - mine[1][0] < MARGIN:
            continue
        lawan = sorted(((v[1], p) for (p, t), v in skor.items() if t == tujuan), reverse=True)
        if lawan[0][1] != pk:
            continue
        if len(lawan) > 1 and adj - lawan[1][0] < MARGIN:
            continue
        pasangan.append({'pk': pk, 'dari': kode, 'ke': tujuan, 'skor': mentah})
    return pasangan


def _semua_referensi():
    """``{pk_ep: jumlah referensi}`` untuk SEMUA EP; dipakai sebagai sidik jari pasca-syarat."""
    return _referensi(list(StandardItem.objects.values_list('pk', flat=True)))


class Command(BaseCommand):
    help = ('Samakan katalog aktif STARKES 2024 dengan 800 kode fixture: kode ulang ekstra yang sama '
            'dengan EP absen, pindahkan sisa ekstra ke arsip, buat yang masih absen. Tidak menghapus.')

    def add_arguments(self, parser):
        parser.add_argument('--dry-run', action='store_true',
                            help='Cetak rencana lengkap tanpa pemotongan dan tanpa menulis apa pun.')
        parser.add_argument('--fixture', default=None,
                            help=f'Fixture sumber (bawaan: {DEFAULT_FIXTURE}).')
        parser.add_argument('--ambang', type=float, default=AMBANG_BAWAAN,
                            help=f'Ambang kemiripan teks untuk kode ulang (bawaan {AMBANG_BAWAAN}).')
        parser.add_argument('--framework-arsip', type=int, default=None,
                            help='Id framework arsip tujuan EP yang dipindah keluar '
                                 '(bawaan: framework non-aktif berisi EP terbanyak).')

    # -- sumber ------------------------------------------------------------
    def _muat(self, fixture):
        path = Path(fixture) if fixture else Path(settings.BASE_DIR) / DEFAULT_FIXTURE
        if not path.is_absolute():
            path = Path(settings.BASE_DIR) / path
        if not path.exists():
            raise CommandError(f'Fixture tidak ditemukan: {path}')
        return _fixture_eps(load_fixture(path))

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

    def _framework_arsip(self, aktif, pilihan):
        if pilihan is not None:
            fw = Framework.objects.filter(pk=pilihan).exclude(pk=aktif.pk).first()
            if fw is None or fw.is_active:
                raise CommandError(f'Framework arsip id={pilihan} tidak ada atau aktif.')
            return fw
        kandidat = [(StandardItem.objects.filter(category__framework=f).count(), -f.pk, f)
                    for f in Framework.objects.exclude(pk=aktif.pk).filter(is_active=False)]
        if not kandidat:
            return None
        return max(kandidat, key=lambda k: (k[0], k[1]))[2]

    # -- rencana -----------------------------------------------------------
    def _rencana(self, framework, sumber, ambang):
        items = list(StandardItem.objects.filter(category__framework=framework))
        aktif_kode = {i.code for i in items}
        absen = [k for k in sumber if k not in aktif_kode]
        ekstra_items = sorted((i for i in items if i.code not in sumber),
                              key=lambda i: (i.code.split()[0], i.order, i.code))
        ref = _referensi([i.pk for i in ekstra_items])
        ekstra = [(i.pk, i.code, i.sub_standard, i.description) for i in ekstra_items]
        pasangan = cocokkan(ekstra, absen, sumber, ambang)
        dipakai = {p['pk'] for p in pasangan}
        terisi = {p['ke'] for p in pasangan}
        keluar = [{'pk': i.pk, 'kode': i.code, 'bab': i.code.split()[0], 'ref': ref[i.pk]}
                  for i in ekstra_items if i.pk not in dipakai]
        buat = [k for k in absen if k not in terisi]
        for p in pasangan:
            p['ref'] = ref[p['pk']]

        per_bab = OrderedDict()
        for prefix in instrumen_2024.BAB_ORDER:
            fix = [k for k in sumber if sumber[k][0] == prefix]
            act = {k for k in aktif_kode if k.split()[0] == prefix}
            per_bab[prefix] = {
                'fixture': len(fix), 'aktif': len(act),
                'absen': sum(1 for k in absen if sumber[k][0] == prefix),
                'ekstra': sum(1 for i in ekstra_items if i.code.split()[0] == prefix),
                'kode_ulang': sum(1 for p in pasangan if sumber[p['ke']][0] == prefix),
                'keluar': sum(1 for k in keluar if k['bab'] == prefix),
                'buat': sum(1 for k in buat if sumber[k][0] == prefix),
            }
        return {'absen': absen, 'ekstra': ekstra, 'pasangan': pasangan, 'keluar': keluar,
                'buat': buat, 'per_bab': per_bab, 'jumlah_aktif': len(aktif_kode)}

    def _analisis_grup(self, framework):
        """Tiga kelompok baris: katalog aktif, EP ``[2024]``, dan sisanya, per framework."""
        luar = StandardItem.objects.exclude(category__framework=framework)
        suffix = list(luar.filter(code__endswith=SUFFIX_2024).select_related('category'))
        sisa = luar.exclude(code__endswith=SUFFIX_2024)
        ref_suffix = _referensi([i.pk for i in suffix])
        ref_sisa = _referensi(list(sisa.values_list('pk', flat=True)))
        baris = []
        for fw in Framework.objects.order_by('pk'):
            n = StandardItem.objects.filter(category__framework=fw).count()
            n_suffix = sum(1 for i in suffix if i.category.framework_id == fw.pk)
            baris.append({'framework': fw, 'total': n, 'suffix': n_suffix,
                          'tanpa_suffix': n - n_suffix})
        aktif_kode = set(StandardItem.objects.filter(
            category__framework=framework).values_list('code', flat=True))
        padanan_aktif = sum(1 for i in suffix if i.code[:-len(SUFFIX_2024)] in aktif_kode)
        return {
            'baris': baris, 'suffix_total': len(suffix),
            'suffix_dinilai': sum(1 for i in suffix if ref_suffix[i.pk]),
            'suffix_padanan_aktif': padanan_aktif,
            'sisa_total': sisa.count(),
            'sisa_dinilai': sum(1 for v in ref_sisa.values() if v),
        }

    # -- laporan -----------------------------------------------------------
    def _cetak(self, framework, arsip, sumber, rencana, grup, dry_run):
        w = self.stdout.write
        w('=' * 68)
        w('DRY RUN: tidak ada yang ditulis' if dry_run else 'SAMAKAN KATALOG AKTIF DENGAN FIXTURE 2024')
        w('=' * 68)
        w(f'Katalog aktif : id={framework.pk} "{framework.name}" (versi {framework.version})')
        w(f'Arsip tujuan  : ' + (f'id={arsip.pk} "{arsip.name}"' if arsip else '(tidak ada framework arsip)'))
        w(f'EP aktif      : {rencana["jumlah_aktif"]}   EP fixture: {len(sumber)}   '
          f'absen: {len(rencana["absen"])}   ekstra: {len(rencana["ekstra"])}')
        w('')
        w('Kelompok baris di database:')
        for b in grup['baris']:
            fw = b['framework']
            w(f'  framework id={fw.pk} {"AKTIF" if fw.is_active else "arsip"} '
              f'({fw.lifecycle}) "{fw.name}": {b["total"]} EP, '
              f'{b["suffix"]} berkode "[2024]", {b["tanpa_suffix"]} kode biasa')
        w(f'  EP "[2024]" total {grup["suffix_total"]} (padanan di katalog aktif {grup["suffix_padanan_aktif"]}), '
          f'berisi penilaian/bukti {grup["suffix_dinilai"]}')
        w(f'  EP lain di luar katalog aktif: {grup["sisa_total"]}, berisi penilaian/bukti {grup["sisa_dinilai"]}')
        w('')
        w('Per bab (fixture aktif absen ekstra | kode-ulang pindah-keluar buat):')
        for prefix, r in rencana['per_bab'].items():
            w(f'  {prefix:8s} {r["fixture"]:4d} {r["aktif"]:4d} {r["absen"]:4d} {r["ekstra"]:4d} | '
              f'{r["kode_ulang"]:4d} {r["keluar"]:4d} {r["buat"]:4d}')
        w('')
        w(f'1. KODE ULANG ({len(rencana["pasangan"])}): ekstra -> kode fixture (skor kemiripan; ambang)')
        for p in rencana['pasangan']:
            w(f'  {p["dari"]} -> {p["ke"]}  skor {p["skor"]:.3f}  penilaian/bukti {p["ref"]}')
        if not rencana['pasangan']:
            w('  (tidak ada)')
        w(f'2. PINDAH KE ARSIP ({len(rencana["keluar"])}): ekstra tanpa pasangan')
        for k in rencana['keluar']:
            w(f'  {k["kode"]} -> {PREFIKS_ARSIP}{k["bab"]}  '
              + (f'MEMBAWA PENILAIAN/BUKTI ({k["ref"]})' if k['ref'] else 'tanpa penilaian'))
        if not rencana['keluar']:
            w('  (tidak ada)')
        w(f'3. DIBUAT BARU ({len(rencana["buat"])}): kode fixture yang masih absen')
        for kode in rencana['buat']:
            w(f'  + {kode}')
        if not rencana['buat']:
            w('  (tidak ada)')
        if rencana['keluar'] and arsip is None:
            w(self.style.ERROR('BLOKIR: ada EP yang harus dipindah tetapi tidak ada framework arsip.'))
        w('')
        w('Tidak ada baris yang dihapus; penilaian dan bukti tetap menempel pada id baris yang sama.')

    # -- eksekusi ----------------------------------------------------------
    def handle(self, *args, **options):
        dry_run = options['dry_run']
        sumber = self._muat(options['fixture'])
        if len(sumber) != EXPECTED_EP_COUNT:
            raise CommandError(f'Fixture memuat {len(sumber)} EP, bukan {EXPECTED_EP_COUNT}.')
        framework = self._framework_aktif()
        arsip = self._framework_arsip(framework, options['framework_arsip'])
        rencana = self._rencana(framework, sumber, options['ambang'])
        grup = self._analisis_grup(framework)
        self._cetak(framework, arsip, sumber, rencana, grup, dry_run)

        if rencana['keluar'] and arsip is None:
            if dry_run:
                return
            raise CommandError('Dibatalkan: tidak ada framework arsip untuk EP yang dipindah. Tidak ada yang ditulis.')
        katalog_sama = not (rencana['absen'] or rencana['ekstra'])
        if katalog_sama:
            self.stdout.write(self.style.SUCCESS('Katalog aktif sudah sama dengan fixture (800 EP); tidak ada perubahan.'))
        if dry_run:
            self._cetak_bukti(self._bukti_kurang(framework, sumber), dihitung_pada_kode_kini=not katalog_sama)
            return
        if katalog_sama:
            # 4. Kerangka bukti tetap dilengkapi walau kode sudah sama (laporan 2026-12-21).
            with transaction.atomic():
                n_bukti = self._lengkapi_bukti_aktif(framework, sumber)
            self.stdout.write(self.style.SUCCESS(f'Bukti RDWOS: {n_bukti} jenis bukti ditambahkan.'))
            return

        with transaction.atomic():
            pk_sebelum = set(StandardItem.objects.values_list('pk', flat=True))
            ref_sebelum = _semua_referensi()
            self._tulis(framework, arsip, sumber, rencana)
            aktif = set(StandardItem.objects.filter(
                category__framework=framework).values_list('code', flat=True))
            if aktif != set(sumber) or StandardItem.objects.filter(
                    category__framework=framework).count() != EXPECTED_EP_COUNT:
                raise CommandError('Dibatalkan: kode katalog aktif tidak sama dengan fixture setelah penulisan.')
            if not pk_sebelum <= set(StandardItem.objects.values_list('pk', flat=True)):
                raise CommandError('Dibatalkan: ada baris EP yang hilang. Tidak ada yang ditulis.')
            ref_sesudah = _semua_referensi()
            if any(ref_sesudah.get(pk) != n for pk, n in ref_sebelum.items()):
                raise CommandError('Dibatalkan: penilaian/bukti pada sebuah EP berubah. Tidak ada yang ditulis.')
            n_bukti = self._lengkapi_bukti_aktif(framework, sumber)
        self.stdout.write(self.style.SUCCESS(f'Bukti RDWOS: {n_bukti} jenis bukti ditambahkan.'))
        from akreditasi.context_processors import invalidate_catalogue_caches
        invalidate_catalogue_caches()
        self.stdout.write(self.style.SUCCESS(
            f'Selesai: {len(rencana["pasangan"])} EP dikodekan ulang, {len(rencana["keluar"])} dipindah ke arsip, '
            f'{len(rencana["buat"])} dibuat; katalog aktif kini {EXPECTED_EP_COUNT} EP.'))

    def _kategori_aktif(self, framework, prefix):
        meta = instrumen_2024.BAB_META[prefix]
        kategori, _ = Category.objects.get_or_create(
            framework=framework, code=prefix,
            defaults={'name': meta['name'], 'order': meta['order'], 'kelompok': meta['kelompok']})
        return kategori

    def _tulis(self, framework, arsip, sumber, rencana):
        # 2. Pindah keluar dulu supaya kode ekstra tidak menghalangi kode ulang.
        for k in rencana['keluar']:
            item = StandardItem.objects.select_related('category').get(pk=k['pk'])
            kode_kat = (PREFIKS_ARSIP + k['bab'])[:20]
            kategori, _ = Category.objects.get_or_create(
                framework=arsip, code=kode_kat,
                defaults={'name': f'EP di luar fixture 2024 (dari katalog aktif): {k["bab"]}'[:200],
                          'order': 900, 'kelompok': item.category.kelompok})
            StandardItem.objects.filter(pk=item.pk).update(category=kategori)
        # 1. Kode ulang: dua tahap supaya penukaran kode antar-baris tidak bertabrakan.
        for p in rencana['pasangan']:
            StandardItem.objects.filter(pk=p['pk']).update(code=f"__rec__{p['pk']}")
        for p in rencana['pasangan']:
            prefix, standar, urutan, ep = sumber[p['ke']]
            item = StandardItem.objects.get(pk=p['pk'])
            StandardItem.objects.filter(pk=p['pk']).update(
                code=p['ke'], sub_standard=standar, order=urutan,
                source_ep_code=item.source_ep_code or p['dari'],
                sub_title=ep['evidence_detail'][:250], description=ep['description'][:2000])
            self._lengkapi_bukti(item, p['ke'], ep)
        # 3. Buat baru.
        for kode in rencana['buat']:
            prefix, standar, urutan, ep = sumber[kode]
            item = StandardItem.objects.create(
                category=self._kategori_aktif(framework, prefix), code=kode, sub_standard=standar,
                sub_title=ep['evidence_detail'][:250], description=ep['description'][:2000], order=urutan)
            self._lengkapi_bukti(item, kode, ep)
        # Penyebut dasbor: target per bab mengikuti fixture, sama seperti impor.
        for prefix in {sumber[k][0] for k in sumber}:
            Category.objects.filter(framework=framework, code=prefix).update(
                target_ep_count=sum(1 for v in sumber.values() if v[0] == prefix))

    def _bukti_kurang(self, framework, sumber):
        """``[(item_pk, kode, [jenis])]``: jenis RDWOS fixture yang belum ada pada EP aktif.

        Hanya menambah; EvidenceReq yang sudah ada (judul buatan RS, berkas) dibiarkan.
        Tanpa baris ini dropdown "Jenis bukti RDWOS" di Matriks PDCA kosong dan
        unggah bukti EP itu tertolak.
        """
        ada = {}
        for item_id, tipe in EvidenceReq.objects.filter(
                standard_item__category__framework=framework).values_list(
                'standard_item_id', 'category_type'):
            ada.setdefault(item_id, set()).add(tipe)
        kurang = []
        for pk, kode in StandardItem.objects.filter(
                category__framework=framework, code__in=list(sumber)).values_list('pk', 'code').order_by('pk'):
            tipe = [t for t in sumber[kode][3]['evidence_types'] if t not in ada.get(pk, set())]
            if tipe:
                kurang.append((pk, kode, tipe))
        return kurang

    def _lengkapi_bukti_aktif(self, framework, sumber):
        baris = [
            EvidenceReq(standard_item_id=pk, category_type=tipe, is_mandatory=True,
                        title=(sumber[kode][3].get('evidence_detail') or f'Bukti {tipe} — {kode}')[:300])
            for pk, kode, daftar in self._bukti_kurang(framework, sumber) for tipe in daftar
        ]
        EvidenceReq.objects.bulk_create(baris)
        return len(baris)

    def _cetak_bukti(self, kurang, dihitung_pada_kode_kini):
        w = self.stdout.write
        n = sum(len(t) for _pk, _kode, t in kurang)
        w('')
        w(f'4. LENGKAPI BUKTI RDWOS: {len(kurang)} EP aktif kekurangan {n} jenis bukti fixture')
        if dihitung_pada_kode_kini:
            w('  (dihitung pada kode saat ini; EP yang dikodekan ulang/dibuat ikut dilengkapi saat penulisan)')
        for _pk, kode, tipe in kurang:
            w(f'  {kode}: {"".join(tipe)}')
        if not kurang:
            w('  (tidak ada)')

    def _lengkapi_bukti(self, item, kode, ep):
        """Tambah jenis bukti RDWOS fixture yang belum ada; yang sudah ada (mungkin berisi berkas) dibiarkan."""
        ada = set(EvidenceReq.objects.filter(standard_item=item).values_list('category_type', flat=True))
        for tipe in ep['evidence_types']:
            if tipe not in ada:
                EvidenceReq.objects.create(
                    standard_item=item, category_type=tipe, is_mandatory=True,
                    title=(ep['evidence_detail'] or f'Bukti {tipe} — {kode}')[:300])
