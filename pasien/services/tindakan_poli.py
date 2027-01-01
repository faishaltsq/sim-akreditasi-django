"""Tindakan Poliklinik Bedah (Langkah 9, dokumen v2.3): validasi, mini time-out, BMHP, stok, PA, tagihan.

Aturan utama:

* hanya untuk kunjungan Poli Spesialis Bedah; klasifikasi Langkah 8 menentukan tindakannya
  (``boleh_tindakan``);
* pelaksana divalidasi terhadap tabel kewenangan master (perawat tidak boleh eksisi atau insisi);
* tindakan invasif tidak tersimpan tanpa mini time-out lengkap (juga dijaga kendala basis data);
* sisi tindakan harus konsisten dengan sisi diagnosis (``lateralitas_diagnosis``, Langkah 8);
* BMHP mengurangi stok depo sekali per tindakan; ID permintaan yang sama tidak mengurangi lagi;
* tagihan jasa memakai ``TindakanAsesmen`` dan ``BillingItem`` yang ada (tarif per penjamin dari master
  tarif kelompok layanan); tanpa tarif master tidak ada tagihan, ditandai "tarif belum ditetapkan";
* pembatalan tagihan memakai aturan void tindakan poli yang ada (hak koreksi, alasan, jejak audit).
"""
from decimal import Decimal, InvalidOperation
from uuid import UUID, uuid4, uuid5

from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.utils import timezone

from akreditasi.models import AuditLog
from pasien import poli_registry
from pasien.models import (
    AsuhanPpa, BillingItem, IgdAssessmentWorkflow, KunjunganPasien, OrderPenunjang,
    PembatalanTagihan, TindakanAsesmen,
)
from pasien.tindakan_models import (
    MutasiStok, PELAKSANA_CHOICES, PELAKSANA_DPJP, PELAKSANA_PERAWAT, PELAKSANA_RESIDEN,
    PemakaianBmhp, SISI_TINDAKAN_CHOICES, StokDepo, TindakanBedahPoli, TindakanPoliMaster,
)

KLASIFIKASI_MINOR = 'BEDAH_MINOR'
#: Klasifikasi yang hanya membolehkan tindakan tidak invasif (mis. perawatan luka).
KLASIFIKASI_TIDAK_INVASIF = {'KONSERVATIF': 'Konservatif / Non-Operatif',
                             'OPERASI_ELEKTIF': 'Rencana Operasi Elektif (IBS)'}
#: Sisi tindakan yang konsisten dengan nilai ``lateralitas_diagnosis`` Langkah 8.
SISI_DARI_DIAGNOSIS = {
    'KANAN': {'KANAN'},
    'KIRI': {'KIRI'},
    'BILATERAL': {'KANAN', 'KIRI', 'BILATERAL'},
    'TIDAK_BERLAKU': {'MEDIAN'},
}
PA_PREFIX = 'bedah-'
PA_ITEM = {'fnab', 'histopatologi-kecil', 'histopatologi-sedang', 'histopatologi-besar'}
PA_ITEM_BAWAAN = 'histopatologi-kecil'
_PELAKSANA = {kode for kode, _ in PELAKSANA_CHOICES}
_SISI = dict(SISI_TINDAKAN_CHOICES)
_TIMEOUT = ('pasien', 'tindakan', 'sisi', 'alat')


def _galat(pesan, kolom='__all__'):
    return ValidationError({kolom: [pesan]})


def _langkah8(workflow):
    return ((getattr(workflow, 'draft_payload', None) or {}).get('8')) or {}


def _workflow(visit):
    return IgdAssessmentWorkflow.objects.filter(kunjungan=visit).first()


def _periksa_bedah(visit):
    poli = poli_registry.by_unit_code(visit.unit_kerja.code if visit.unit_kerja_id else None)
    if poli is None or poli.service_line != 'RAJAL_BEDAH':
        raise _galat('Tindakan poli hanya untuk kunjungan Poli Spesialis Bedah.')


def boleh_tindakan(klasifikasi, master):
    """``(boleh, alasan)``: tindakan ``master`` pada klasifikasi kasus Langkah 8."""
    if klasifikasi == KLASIFIKASI_MINOR:
        return True, ''
    if klasifikasi in KLASIFIKASI_TIDAK_INVASIF:
        if not master.invasif:
            return True, ''
        return False, 'Tindakan invasif hanya untuk klasifikasi "Tindakan Bedah Minor di Poliklinik".'
    if klasifikasi == 'OPERASI_CITO':
        return False, 'Kasus operasi urgensi / cito: tindakan poliklinik tidak dicatat.'
    return False, 'Klasifikasi kasus dan urgensi belum ditetapkan di Langkah 8.'


def catatan_klasifikasi(klasifikasi):
    """Penjelasan di kepala panel tindakan; kosong untuk Bedah Minor."""
    if klasifikasi == KLASIFIKASI_MINOR:
        return ''
    if klasifikasi in KLASIFIKASI_TIDAK_INVASIF:
        return (f'Kasus {KLASIFIKASI_TIDAK_INVASIF[klasifikasi]}: hanya tindakan yang tidak invasif '
                'yang dapat dicatat. Tindakan invasif memakai klasifikasi "Tindakan Bedah Minor di '
                'Poliklinik".')
    return boleh_tindakan(klasifikasi, None)[1]


def _tautan_siki(visit, pelaksana, data):
    """``(asuhan, kode, nama)`` butir SIKI yang ditautkan; kosong berarti tanpa tautan."""
    nilai = str(data.get('siki') or '').strip()
    if not nilai:
        return None, '', ''
    if pelaksana != PELAKSANA_PERAWAT:
        raise _galat('Tautan intervensi keperawatan hanya untuk tindakan yang dilaksanakan perawat.',
                     'siki')
    pk, _, kode = nilai.partition(':')
    asuhan = (AsuhanPpa.objects.filter(kunjungan=visit, profesi='PERAWAT', active=True,
                                       pk=int(pk)).first() if pk.isdecimal() else None)
    for butir in (asuhan.isi.get('siki') if asuhan else None) or []:
        if butir.get('kode') == kode:
            return asuhan, kode, butir.get('nama') or ''
    raise _galat('Butir SIKI tidak ada pada asuhan keperawatan kunjungan ini.', 'siki')


def pilihan_siki(visit):
    """``[(nilai, label)]`` intervensi SIKI dari asuhan keperawatan aktif kunjungan."""
    return [(f"{baris.pk}:{butir['kode']}", f"{butir['kode']} {butir.get('nama') or ''} ({baris.nama})")
            for baris in AsuhanPpa.objects.filter(kunjungan=visit, profesi='PERAWAT', active=True)
            for butir in baris.isi.get('siki') or [] if butir.get('kode')]


def _izin_menulis(actor, visit, workflow):
    from .igd_assessment_workflow import authorize_visit
    from .poli_rbac import DPJP, PERAWAT, alasan_hanya_baca, authorize_step
    authorize_visit(visit, actor, write=True, workflow=workflow, service_line='RAJAL_BEDAH')
    peran = authorize_step(actor, visit, 9, 'fill')
    if peran not in (DPJP, PERAWAT):
        # Farmasi, gizi, dan fisioterapi boleh mengisi Langkah 9 tetapi bukan tindakan bedah poli.
        raise PermissionDenied('Tindakan poli bedah hanya dicatat oleh DPJP atau perawat episode.')
    alasan = alasan_hanya_baca(actor, visit, 9, workflow)
    if alasan:
        raise PermissionDenied(alasan)


def _desimal(nilai, nama):
    try:
        hasil = Decimal(str(nilai).strip().replace(',', '.'))
    except (InvalidOperation, ValueError, AttributeError):
        raise _galat(f'{nama} harus berupa angka.', 'bmhp')
    if not hasil.is_finite() or hasil <= 0:
        raise _galat(f'{nama} harus lebih dari nol.', 'bmhp')
    return hasil


def _pelaksana(master, pelaksana, supervisor):
    if pelaksana not in _PELAKSANA:
        raise _galat('Pilih pelaksana tindakan: DPJP, Dokter Umum / Residen, atau Perawat / Ners.',
                     'pelaksana')
    if master.tanpa_tindakan:
        return
    if pelaksana == PELAKSANA_PERAWAT and master.perawat_peran != 'MANDIRI':
        raise _galat(f'{master.nama} memerlukan kewenangan dokter (RKK); perawat berperan sebagai '
                     'asistensi tindakan dan mini time-out, bukan pelaksana utama. Pilih dokter sebagai '
                     'pelaksana.', 'pelaksana')
    if pelaksana != PELAKSANA_PERAWAT and not master.dokter_boleh:
        raise _galat('Tindakan ini tidak termasuk kewenangan dokter pada master.', 'pelaksana')
    if pelaksana == PELAKSANA_RESIDEN and not (supervisor or '').strip():
        raise _galat('Nama dokter supervisor wajib diisi untuk Dokter Umum / Residen.',
                     'supervisor_nama')


def _icd9(master, kode):
    pilihan = list(master.kode_icd9.select_related('icd9'))
    if master.tanpa_tindakan or not pilihan:
        if kode:
            raise _galat('Master tindakan ini tidak memiliki kode ICD-9-CM di master sistem.',
                         'kode_icd9')
        return None
    if not kode:
        if len(pilihan) == 1:
            return pilihan[0].icd9
        raise _galat('Pilih salah satu kode ICD-9-CM tindakan.', 'kode_icd9')
    cocok = [p.icd9 for p in pilihan if p.icd9.kode == kode]
    if not cocok:
        raise _galat('Kode ICD-9-CM bukan acuan tindakan ini.', 'kode_icd9')
    return cocok[0]


def _sisi(master, data, workflow):
    sisi = (data.get('sisi') or '').strip()
    if master.tanpa_tindakan:
        return ''
    if sisi and sisi not in _SISI:
        raise _galat('Pilih sisi: Kanan, Kiri, Bilateral, atau Median.', 'sisi')
    diagnosis = _langkah8(workflow).get('lateralitas_diagnosis')
    if master.invasif and not sisi:
        raise _galat('Sisi anatomi wajib untuk tindakan invasif.', 'sisi')
    if master.invasif and diagnosis not in SISI_DARI_DIAGNOSIS:
        raise _galat('Tetapkan sisi diagnosis di Langkah 8 sebelum tindakan invasif dicatat.', 'sisi')
    if sisi and diagnosis in SISI_DARI_DIAGNOSIS and sisi not in SISI_DARI_DIAGNOSIS[diagnosis]:
        raise _galat(f'Sisi tindakan ({_SISI[sisi]}) tidak sesuai dengan sisi diagnosis di Langkah 8.',
                     'sisi')
    return sisi


def _time_out(master, data):
    centang = {nama: bool((data.get('timeout') or {}).get(nama)) for nama in _TIMEOUT}
    if master.invasif and not all(centang.values()):
        kurang = [{'pasien': 'Benar Pasien', 'tindakan': 'Benar Tindakan',
                   'sisi': 'Benar Sisi / Lokasi', 'alat': 'Kesiapan Alat / BMHP'}[n]
                  for n in _TIMEOUT if not centang[n]]
        raise _galat('Mini time-out belum lengkap: ' + ', '.join(kurang) + '.', 'mini_time_out')
    return centang


def _informed_consent(master, data):
    consent = bool(data.get('informed_consent'))
    if master.invasif and not consent:
        raise _galat('Informed consent wajib untuk tindakan invasif.', 'informed_consent')
    return consent


def _bmhp(master, data):
    """``[(produk, jumlah)]`` dari komponen master; produk di luar komponen ditolak."""
    baris = data.get('bmhp') or []
    if master.tanpa_tindakan:
        if baris:
            raise _galat('Tidak ada BMHP untuk "Tidak Ada Tindakan Tambahan".', 'bmhp')
        return []
    komponen = {k.produk_id: k.produk for k in master.komponen_bmhp.select_related('produk')}
    hasil, terlihat = [], set()
    for item in baris:
        try:
            produk_id = int(item.get('produk_id'))
        except (TypeError, ValueError):
            raise _galat('BMHP tidak dikenal.', 'bmhp')
        if produk_id not in komponen:
            raise _galat('BMHP bukan komponen tindakan ini.', 'bmhp')
        if produk_id in terlihat:
            raise _galat('BMHP yang sama tidak boleh ditulis dua kali.', 'bmhp')
        terlihat.add(produk_id)
        hasil.append((komponen[produk_id], _desimal(item.get('jumlah'), f'Jumlah {komponen[produk_id].nama}')))
    return hasil


def _lesi(data):
    try:
        lesi = int(data.get('jumlah_lesi') or 1)
    except (TypeError, ValueError):
        raise _galat('Jumlah tindakan atau lesi harus berupa angka.', 'jumlah_lesi')
    if lesi < 1:
        raise _galat('Jumlah tindakan atau lesi minimal 1.', 'jumlah_lesi')
    return lesi


def _periksa_stok(visit, pemakaian):
    """Tolak bila saldo depo ada tetapi kurang; tanpa baris stok berarti stok belum diatur."""
    for produk, jumlah in pemakaian:
        stok = StokDepo.objects.select_for_update().filter(unit_id=visit.unit_kerja_id, produk=produk).first()
        if stok is not None and stok.jumlah < jumlah:
            raise _galat(f'Stok {produk.nama} di depo tidak cukup (sisa {stok.jumlah:f}, '
                         f'dipakai {jumlah:f}).', 'bmhp')


def _potong_stok(visit, tindakan, baris):
    """Kurangi stok depo sekali; ``MutasiStok`` unik per (stok, tindakan) menjaga dari pemotongan ganda."""
    if tindakan.stok_dipotong_at:
        return
    for pemakaian in sorted(baris, key=lambda b: b.produk_id):
        stok = StokDepo.objects.select_for_update().filter(
            unit_id=visit.unit_kerja_id, produk_id=pemakaian.produk_id).first()
        if stok is None:
            continue
        stok.jumlah -= pemakaian.jumlah
        stok.save(update_fields=['jumlah'])
        MutasiStok.objects.create(stok=stok, tindakan=tindakan, jumlah=-pemakaian.jumlah,
                                  saldo_setelah=stok.jumlah)
        pemakaian.stok_tercatat = True
        pemakaian.save(update_fields=['stok_tercatat'])
    tindakan.stok_dipotong_at = timezone.now()
    tindakan.save(update_fields=['stok_dipotong_at'])


def _tagih_jasa(visit, tindakan, master, icd9, actor):
    """Baris ``TindakanAsesmen`` + ``BillingItem`` jasa lewat penulis yang sama dengan Jantung."""
    from klinis.services.tarif import resolve_detail, sync_billing_tindakan

    terakhir = visit.tindakan_asesmen.order_by('-urutan').values_list('urutan', flat=True).first() or 0
    detail = resolve_detail(visit, icd9.kode) if icd9 else None
    baris = TindakanAsesmen(
        kunjungan=visit, urutan=terakhir + 1, jenis='ICD9' if icd9 else 'BEBAS', icd9=icd9,
        kode=icd9.kode if icd9 else '', nama=master.nama[:200], sumber_data='MASTER',
        tarif_acuan=detail['nominal'] if detail else None, tarif_penjamin=visit.penjamin,
        financial_status='PENDING', execution_status='PERFORMED',
        execution_team='KEPERAWATAN' if tindakan.pelaksana == PELAKSANA_PERAWAT else 'MEDIS',
        quantity=Decimal('1'), performed_by=actor, performed_at=timezone.now(),
        lokasi_anatomis=tindakan.regio[:200], catatan_klinis=tindakan.catatan[:2000],
        diubah_oleh=actor)
    baris.save()
    semua = list(visit.tindakan_asesmen.order_by('pk'))
    sync_billing_tindakan(visit, semua, user=actor)
    for row in semua:
        row.save(update_fields=['billing_item'])
    baris.refresh_from_db()
    if baris.billing_item_id:
        baris.financial_status = 'POSTED'
        baris.save(update_fields=['financial_status'])
    tindakan.tindakan_asesmen = baris
    tindakan.save(update_fields=['tindakan_asesmen'])
    return baris


def _tagih_bmhp(visit, pemakaian, actor):
    """Tagihan BMHP hanya bila master produk punya harga; tanpa harga ditandai belum ditetapkan."""
    harga = pemakaian.produk.price
    if harga is None or harga <= 0:
        return
    pemakaian.billing_item = BillingItem.objects.create(
        kunjungan=visit, kategori='OBAT', nama_item=f'BMHP: {pemakaian.produk.nama}'[:200],
        kuantitas=pemakaian.jumlah, harga_satuan=harga, sumber='TINDAKAN', dicatat_oleh=actor)
    pemakaian.save(update_fields=['billing_item'])


def _dokter(actor):
    profesi = getattr(getattr(actor, 'profile', None), 'profesi', None)
    return profesi in ('DOKTER_UMUM', 'DOKTER_SPESIALIS')


def _item_pa(kode):
    from klinis.services.penunjang_catalogue import orderable_items
    if kode not in PA_ITEM:
        raise _galat('Pilih pemeriksaan patologi anatomi dari katalog.', 'pa_item')
    item = orderable_items().filter(kode=PA_PREFIX + kode).first()
    if item is None:
        raise _galat('Katalog penunjang Bedah belum aktif atau belum dimuat; jalankan '
                     'seed_poli_bedah_penunjang.', 'pa_item')
    return item


def _kirim_pa(visit, tindakan, actor, kode_item):
    from .penunjang_orders import order_batch
    item = _item_pa(kode_item or PA_ITEM_BAWAAN)
    lokasi = tindakan.regio.strip()
    persiapan = {}
    if lokasi:
        persiapan['site'] = lokasi[:500]
    if tindakan.sisi:
        persiapan['side'] = _SISI[tindakan.sisi]
    indikasi = f'Spesimen {tindakan.master.nama}' + (f', regio {lokasi}' if lokasi else '')
    hasil = order_batch(visit, _workflow(visit), actor, {'items': [{
        'item_id': item.pk, 'prioritas': 'RUTIN', 'indication': indikasi[:4000],
        'preparation': persiapan}]})
    tindakan.pesanan_pa = OrderPenunjang.objects.get(pk=hasil['order_ids'][0])
    tindakan.save(update_fields=['pesanan_pa'])
    from .consent_penunjang import consent_dari_tindakan
    if consent_dari_tindakan(tindakan, actor):
        tindakan.pesanan_pa.refresh_from_db()
    return tindakan.pesanan_pa


@transaction.atomic
def catat_tindakan(visit, actor, data):
    """Catat satu tindakan poli bedah beserta BMHP, stok, tagihan, dan (opsional) pesanan PA.

    ``data['permintaan_id']`` (UUID) menjaga pengiriman ulang: id yang sama mengembalikan tindakan
    yang sudah ada tanpa mengurangi stok atau menagih lagi.
    """
    visit = KunjunganPasien.objects.select_for_update().get(pk=visit.pk)
    try:
        permintaan = UUID(str(data.get('permintaan_id')))
    except (TypeError, ValueError):
        raise _galat('ID permintaan tindakan tidak valid.', 'permintaan_id')
    ada = TindakanBedahPoli.objects.filter(permintaan_id=permintaan).first()
    if ada is not None:
        if ada.kunjungan_id != visit.pk:
            raise _galat('ID permintaan sudah dipakai kunjungan lain.', 'permintaan_id')
        return ada
    _periksa_bedah(visit)
    workflow = _workflow(visit)
    _izin_menulis(actor, visit, workflow)
    from pasien.services.poli_bedah_alur import klasifikasi_urgensi
    master = TindakanPoliMaster.objects.filter(kode=data.get('master_kode'), aktif=True).first()
    if master is None:
        raise _galat('Pilih tindakan dari master tindakan poli bedah.', 'master_kode')
    boleh, alasan = boleh_tindakan(klasifikasi_urgensi(workflow), master)
    if not boleh:
        raise _galat(alasan, 'master_kode')
    pelaksana = data.get('pelaksana')
    _pelaksana(master, pelaksana, data.get('supervisor_nama'))
    asuhan, siki_kode, siki_nama = _tautan_siki(visit, pelaksana, data)
    icd9 = _icd9(master, (data.get('kode_icd9') or '').strip())
    sisi = _sisi(master, data, workflow)
    timeout = _time_out(master, data)
    consent = _informed_consent(master, data)
    pemakaian = _bmhp(master, data)
    lesi = _lesi(data)
    kirim_pa = bool(data.get('kirim_pa'))
    if kirim_pa:
        if not master.picu_pa:
            raise _galat('Kirim jaringan ke PA hanya untuk eksisi, ekstirpasi, atau biopsi.', 'kirim_pa')
        if not _dokter(actor):
            raise PermissionDenied('Pesanan patologi anatomi hanya dapat dikirim oleh dokter.')
        _item_pa(data.get('pa_item') or PA_ITEM_BAWAAN)
    if icd9 is not None and TindakanBedahPoli.objects.filter(kunjungan=visit, icd9=icd9).exists():
        # Satu baris tagihan jasa per kode per kunjungan (penulis tagihan tindakan yang ada);
        # tindakan multipel dicatat lewat jumlah lesi.
        raise _galat('Tindakan dengan kode ICD-9-CM ini sudah dicatat pada kunjungan ini; '
                     'pakai kode lain bila berbeda, atau isi jumlah lesi untuk tindakan multipel.',
                     'kode_icd9')
    _periksa_stok(visit, pemakaian)

    sekarang = timezone.now()
    tindakan = TindakanBedahPoli.objects.create(
        kunjungan=visit, permintaan_id=permintaan, master=master, icd9=icd9, pelaksana=pelaksana,
        supervisor_nama=(data.get('supervisor_nama') or '').strip()[:150], sisi=sisi,
        regio=(data.get('regio') or '').strip()[:200], jumlah_lesi=lesi,
        catatan=(data.get('catatan') or '').strip()[:2000], invasif=master.invasif,
        asuhan=asuhan, siki_kode=siki_kode, siki_nama=siki_nama,
        timeout_pasien=timeout['pasien'], timeout_tindakan=timeout['tindakan'],
        timeout_sisi=timeout['sisi'], timeout_alat=timeout['alat'],
        timeout_at=sekarang if master.invasif else None,
        informed_consent=consent, informed_consent_at=sekarang if consent else None,
        timeout_oleh=actor if master.invasif else None, dicatat_oleh=actor)
    baris = []
    for produk, jumlah in pemakaian:
        baris.append(PemakaianBmhp.objects.create(tindakan=tindakan, produk=produk, jumlah=jumlah))
    if not master.tanpa_tindakan:
        _tagih_jasa(visit, tindakan, master, icd9, actor)
        for item in baris:
            _tagih_bmhp(visit, item, actor)
        _potong_stok(visit, tindakan, baris)
    if kirim_pa:
        _kirim_pa(visit, tindakan, actor, data.get('pa_item') or PA_ITEM_BAWAAN)
    AuditLog.objects.create(user=actor, aksi='CREATE', model_name='TindakanBedahPoli',
                            object_repr=f'{master.nama} ({visit.no_kunjungan})',
                            detail=f'Pelaksana {pelaksana}; sisi {sisi or "-"}; BMHP {len(baris)} item')
    return tindakan


@transaction.atomic
def kirim_jaringan_pa(tindakan, actor, kode_item=None):
    """Pemicu cepat PA untuk tindakan eksisi, ekstirpasi, atau biopsi; idempoten per tindakan."""
    tindakan = TindakanBedahPoli.objects.select_for_update().select_related('master', 'kunjungan').get(
        pk=tindakan.pk)
    visit = tindakan.kunjungan
    _izin_menulis(actor, visit, _workflow(visit))
    if tindakan.pesanan_pa_id:
        return tindakan.pesanan_pa
    if not tindakan.master.picu_pa:
        raise _galat('Kirim jaringan ke PA hanya untuk eksisi, ekstirpasi, atau biopsi.', 'kirim_pa')
    if not _dokter(actor):
        raise PermissionDenied('Pesanan patologi anatomi hanya dapat dikirim oleh dokter.')
    return _kirim_pa(visit, tindakan, actor, kode_item or PA_ITEM_BAWAAN)


@transaction.atomic
def batalkan_tagihan(actor, tindakan_id, request_id, alasan):
    """Void tagihan jasa dan BMHP satu tindakan memakai aturan void tindakan poli yang ada.

    Tagihan tidak dihapus: ``PembatalanTagihan`` menjadi jejak audit dan hak koreksi
    (``VOID_UNPAID_CHARGE``) tetap berlaku. Stok tidak dikembalikan karena BMHP sudah terpakai.
    """
    from .igd_assessment_workflow import WorkflowConflict
    from .professional_billing import void_authorized, void_tindakan_poli

    tindakan = TindakanBedahPoli.objects.select_for_update(of=('self',)).select_related(
        'tindakan_asesmen', 'kunjungan').filter(pk=tindakan_id).first()
    if tindakan is None:
        raise PermissionDenied('Tindakan tidak ditemukan.')
    visit = tindakan.kunjungan
    try:
        kunci = UUID(str(request_id))
    except (TypeError, ValueError):
        raise _galat('ID permintaan tidak valid.', 'request_id')
    baris_bmhp = list(tindakan.pemakaian.select_related('billing_item').filter(billing_item__isnull=False))
    jasa = tindakan.tindakan_asesmen
    ada_jasa = bool(jasa and jasa.billing_item_id)
    if not ada_jasa and not baris_bmhp:
        raise WorkflowConflict('Tindakan ini belum ditagihkan.')
    hasil = {'billing_ids': []}
    if ada_jasa:
        hasil['billing_ids'].append(void_tindakan_poli(actor, jasa.pk, kunci, alasan)['billing_id'])
    else:
        void_authorized(actor, visit, None)
    if not isinstance(alasan, str) or not 5 <= len(alasan.strip()) <= 2000:
        raise ValidationError('Alasan koreksi wajib 5 sampai 2000 karakter.')
    for pemakaian in baris_bmhp:
        item = BillingItem.objects.select_for_update().get(pk=pemakaian.billing_item_id)
        turunan = uuid5(kunci, f'bmhp-{item.pk}')
        sudah = PembatalanTagihan.objects.filter(item=item).first()
        if sudah is not None:
            if sudah.request_id != turunan:
                raise WorkflowConflict('Tagihan BMHP ini sudah dibatalkan dengan permintaan lain.')
            hasil['billing_ids'].append(item.pk)
            continue
        jumlah = item.kuantitas * item.harga_satuan
        PembatalanTagihan.objects.create(item=item, action=jasa, actor=actor, amount=jumlah,
                                         reason=alasan.strip(), request_id=turunan)
        item.is_void = True
        item.save(professional_update=True, update_fields=['is_void'])
        hasil['billing_ids'].append(item.pk)
    return hasil


# ── Bacaan untuk panel ───────────────────────────────────────────────────────

def status_tagihan(tindakan):
    """Label status tagihan jasa: Ditagihkan, Dibatalkan, atau Tarif belum ditetapkan."""
    baris = tindakan.tindakan_asesmen
    if baris is None:
        return 'Tidak ditagihkan'
    return {'POSTED': 'Ditagihkan', 'VOID': 'Tagihan dibatalkan',
            'PENDING': 'Tarif belum ditetapkan'}.get(baris.financial_status, 'Tarif belum ditetapkan')


def opsi_tindakan():
    """Master aktif untuk form: kode ICD-9-CM yang cocok, BMHP komponen, dan penanda alur."""
    hasil = []
    for master in (TindakanPoliMaster.objects.filter(aktif=True)
                   .prefetch_related('kode_icd9__icd9', 'komponen_bmhp__produk')):
        hasil.append({
            'master': master,
            'permintaan_id': uuid4(),
            'icd9': [p.icd9 for p in master.kode_icd9.all()],
            'bmhp': [{'id': k.produk_id, 'nama': k.produk.nama, 'harga': k.produk.price}
                     for k in master.komponen_bmhp.all()],
            'pelaksana': master.pelaksana_boleh(),
        })
    return hasil


PERINGATAN_PENOLAKAN = ('Ada penolakan bertanda tangan untuk tindakan ini, tetapi tindakan dicatat '
                        'dengan informed consent. Periksa kembali persetujuannya.')


def master_ditolak(visit):
    """Id master yang keputusan bertanda tangan terakhirnya pada kunjungan ini adalah penolakan."""
    terakhir = {c.master_id: c.penolakan for c in visit.consent_tindakan.all()}
    return {master_id for master_id, penolakan in terakhir.items() if penolakan}


def ringkasan_tindakan(visit):
    """Tindakan poli yang sudah dicatat pada kunjungan, urut waktu."""
    ditolak = master_ditolak(visit)
    return [{
        'tindakan': t, 'tagihan': status_tagihan(t), 'batal_id': uuid4(),
        'peringatan': (PERINGATAN_PENOLAKAN
                       if t.informed_consent and t.master_id in ditolak else ''),
        'bisa_dibatalkan': bool(t.tindakan_asesmen_id and t.tindakan_asesmen.financial_status == 'POSTED'),
        'pemakaian': list(t.pemakaian.select_related('produk')),
    } for t in visit.tindakan_bedah_poli.select_related(
        'master', 'icd9', 'tindakan_asesmen', 'pesanan_pa')]


def konteks_panel(visit, workflow):
    """Konteks panel tindakan Langkah 9: daftar tindakan, form per master, dan pilihan."""
    from pasien.services.poli_bedah_alur import klasifikasi_urgensi
    klasifikasi = klasifikasi_urgensi(workflow)
    opsi = opsi_tindakan()
    for butir in opsi:
        butir['boleh'], butir['alasan'] = boleh_tindakan(klasifikasi, butir['master'])
    final = getattr(workflow, 'status', None) == 'FINAL'
    return {'daftar': ringkasan_tindakan(visit), 'opsi': opsi, 'final': final,
            'catatan': catatan_klasifikasi(klasifikasi),
            # Sesudah FINAL server menolak setiap tulisan, jadi form dan tombolnya tidak ditampilkan.
            'tersedia': not final and any(butir['boleh'] for butir in opsi),
            'ditutup': [butir['master'].nama for butir in opsi if not butir['boleh']],
            'siki': pilihan_siki(visit),
            'pelaksana': PELAKSANA_CHOICES, 'sisi': SISI_TINDAKAN_CHOICES,
            'pa_item': [(k, k.replace('-', ' ').capitalize()) for k in sorted(PA_ITEM)]}


def tagihan_berjalan(visit, workflow):
    """Tagihan kunjungan untuk panel: baris ``BillingItem`` dan yang tarifnya belum ditetapkan."""
    from .tagihan_rincian import rincian_komponen

    final = getattr(workflow, 'status', None) == 'FINAL'
    items = list(visit.billing.order_by('pk'))
    rincian, komponen = rincian_komponen(visit, items)
    baris = [{'nama': b.nama_item, 'kategori': b.get_kategori_display(), 'kuantitas': b.kuantitas,
              'harga': b.harga_satuan, 'subtotal': b.subtotal, 'batal': b.is_void,
              'rincian': rincian[b.pk]} for b in items]
    tanpa_tarif = []
    for t in (visit.tindakan_bedah_poli.select_related('master', 'tindakan_asesmen')
              .prefetch_related('pemakaian__produk')):
        if not t.master.tanpa_tindakan and status_tagihan(t) in ('Tidak ditagihkan',
                                                                 'Tarif belum ditetapkan'):
            tanpa_tarif.append(t.master.nama)
        tanpa_tarif += [f'BMHP {p.produk.nama}' for p in t.pemakaian.all() if p.billing_item_id is None]
    return {'status': 'Siap Bayar / Final' if final else 'Draft / Berjalan', 'final': final,
            'baris': baris, 'total': sum((b['subtotal'] for b in baris), Decimal('0')),
            'komponen': komponen, 'tanpa_tarif': tanpa_tarif}
