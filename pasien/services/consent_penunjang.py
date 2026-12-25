"""Task 5.5 (Poli Bedah): consent penunjang berisiko.

Order item ``butuh_consent`` lahir DRAFT dan belum ditagih. Hanya dokter DPJP
episode yang mencatat consent; pada saat itu order pindah ke DIPROSES dan
ditagih tepat sekali, dalam satu transaksi. Bila pasien menolak, order
dibatalkan tanpa tagihan. Formulir cetak bertanda tangan memuat QR yang membuka
halaman verifikasi (pola ``cppt_pengesahan``).
"""
import hashlib
import json

from django.core import signing
from django.core.exceptions import PermissionDenied, ValidationError
from django.db import transaction
from django.urls import reverse

from akreditasi.models import AuditLog
from pasien.models import ConsentPenunjang, KunjunganPasien, OrderPenunjang

from . import ttd_consent
from .cppt_isian_awal import header_cppt
from .cppt_pengesahan import qr_svg
from .igd_assessment_workflow import WorkflowConflict, WorkflowValidation
from .penunjang_billing import charge_order
from .poli_rbac import DPJP, dpjp_tunggal, resolve_role

DOKTER = ('DOKTER_UMUM', 'DOKTER_SPESIALIS')
ALASAN_TOLAK = 'Pasien menolak pemeriksaan'
SALT = 'poli-consent-penunjang'
#: Awalan ``pemberi`` pada consent yang diambil dari informed consent tindakan poli.
AWALAN_TERCAKUP = 'Tercakup informed consent tindakan poli'
TUTUP = 'Consent tidak dapat dicatat. Kunjungan ini sudah ditutup.'
#: Pernyataan yang berlaku sekarang; salinannya disimpan pada tiap consent yang dicatat.
PERNYATAAN = (
    'Saya telah menerima penjelasan dari dokter mengenai tujuan, tata cara, manfaat, risiko, dan '
    'pilihan lain dari pemeriksaan tersebut di atas, telah diberi kesempatan bertanya, dan memahami '
    'bahwa persetujuan dapat ditarik sebelum pemeriksaan dimulai. Keputusan saya seperti tertulis '
    'pada formulir ini.')


def _teks(nilai, batas):
    return nilai.strip()[:batas] if isinstance(nilai, str) else ''


def _wajib_dpjp(actor, visit, pesan):
    profile = getattr(actor, 'profile', None)
    if getattr(profile, 'profesi', None) not in DOKTER or resolve_role(actor, visit) != DPJP:
        raise PermissionDenied(pesan)


def _siapkan_ttd(data):
    """``({penanda: (byte, sha)}, galat)``: pasien atau wali dan saksi, ditambah dokter."""
    hasil, galat = ttd_consent.siapkan(data)
    dokter = (data.get('ttd_dokter') or '').strip()
    if dokter:
        try:
            hasil['DOKTER'] = ttd_consent.dekode_png(dokter)
        except ValidationError as exc:
            galat['ttd_dokter'] = list(exc.messages)
    return hasil, galat


@transaction.atomic
def catat_consent(order, actor, pemberi, hubungan='', saksi='', ttd=None, penolakan=False):
    """Catat persetujuan (order DIPROSES, ditagih sekali) atau penolakan (order BATAL).

    ``ttd`` berisi data URL kanvas: ``ttd_pasien_wali`` dengan ``ttd_penanda``,
    ``ttd_saksi``, dan ``ttd_dokter``.
    """
    _wajib_dpjp(actor, order.kunjungan, 'Consent penunjang dicatat oleh dokter DPJP episode.')
    pemberi, saksi = _teks(pemberi, 150), _teks(saksi, 150)
    if not pemberi:
        raise WorkflowValidation({'pemberi': ['Nama pemberi persetujuan wajib diisi.']})
    tanda, galat = _siapkan_ttd(ttd or {})
    if 'SAKSI' in tanda and not saksi:
        galat['saksi'] = ['Nama saksi wajib diisi bila saksi menandatangani.']
    if galat:
        raise WorkflowValidation(galat)
    visit = KunjunganPasien.objects.select_for_update().get(pk=order.kunjungan_id)
    # Pasien rawat jalan yang sudah pulang tetap dapat kembali untuk pemeriksaan terjadwal.
    if visit.status in ('BATAL', 'MENINGGAL'):
        raise WorkflowConflict(TUTUP)
    order = OrderPenunjang.objects.select_for_update(of=('self',)).select_related(
        'kunjungan', 'catalogue_item').get(pk=order.pk)
    item = order.catalogue_item
    if item is None or not item.butuh_consent:
        raise WorkflowConflict('Pemeriksaan ini tidak memerlukan consent.')
    if ConsentPenunjang.objects.filter(order=order).exists():
        raise WorkflowConflict('Consent penunjang sudah tercatat.')
    if order.status != 'DRAFT' or not order.can_transition_to('DIPROSES'):
        raise WorkflowConflict('Consent hanya dicatat untuk order yang menunggu consent.')
    data = {'pemberi': pemberi, 'hubungan': _teks(hubungan, 50), 'saksi': saksi, 'dicatat_oleh': actor,
            'pemberi_info': header_cppt(actor, visit)['nama'][:150], 'pernyataan': PERNYATAAN}
    if penolakan:
        consent = ConsentPenunjang.objects.create(order=order, penolakan=True, **data)
        _batalkan(order, actor, ALASAN_TOLAK)
    else:
        consent = _proses(order, actor, **data)
    ttd_consent.terapkan(consent, actor, tanda)
    if tanda:
        # Sidik dibekukan sekarang, dari isi yang tersimpan; cetakan tidak menghitungnya lagi.
        consent.sidik = hitung_sidik(ConsentPenunjang.objects.select_related('order').get(pk=consent.pk))
        consent.save(update_fields=['sidik'])
    AuditLog.objects.create(
        user=actor, aksi='CREATE', model_name='ConsentPenunjang', object_repr=f'Order #{order.pk}',
        detail=('Penolakan' if penolakan else 'Persetujuan')
        + (f'; tanda tangan {", ".join(sorted(tanda))}' if tanda else ''))
    return consent


def _proses(order, actor, **data):
    """Simpan consent, pindahkan order ke DIPROSES, tagih."""
    consent = ConsentPenunjang.objects.create(order=order, **data)
    order.status = 'DIPROSES'
    order.save(update_fields=['status'])
    charge_order(order, user=actor)
    return consent


@transaction.atomic
def consent_dari_tindakan(tindakan, actor):
    """Informed consent tindakan poli yang sudah tercatat berlaku untuk pesanan PA-nya.

    Dasarnya hanya rekaman tindakan di basis data, bukan isian pemanggil. Tanpa consent
    tindakan, order tetap menunggu consent DPJP (``catat_consent``).
    """
    from pasien.tindakan_models import TindakanBedahPoli

    tindakan = TindakanBedahPoli.objects.select_related('master').get(pk=tindakan.pk)
    if not tindakan.informed_consent or not tindakan.pesanan_pa_id:
        return None
    order = OrderPenunjang.objects.select_for_update(of=('self',)).select_related(
        'kunjungan', 'catalogue_item').get(pk=tindakan.pesanan_pa_id, kunjungan_id=tindakan.kunjungan_id)
    item = order.catalogue_item
    if order.status != 'DRAFT' or item is None or not item.butuh_consent:
        return None
    consent = _proses(
        order, actor, dicatat_oleh=tindakan.dicatat_oleh, diberikan_at=tindakan.informed_consent_at,
        pemberi=f'{AWALAN_TERCAKUP} #{tindakan.pk}: {tindakan.master.nama}'[:150])
    AuditLog.objects.create(
        user=actor, aksi='CREATE', model_name='ConsentPenunjang', object_repr=f'Order #{order.pk}',
        detail=consent.pemberi)
    return consent


def order_terjadwal_terbuka(order):
    """Order katalog berstatus DIPROSES dengan tanggal rencana, belum ditagih, belum ada hasil."""
    return bool(not order.non_katalog and order.status == 'DIPROSES' and order.tanggal_rencana
                and not order.billing_item_id and not order.hasil_pemeriksaan and not order.interpretasi)


@transaction.atomic
def batalkan_order_bedah(visit, order_id, actor, alasan):
    """Batalkan order DRAFT (menunggu consent), order non-katalog terbuka, atau order katalog terjadwal.

    Order terjadwal: DIPROSES, ada tanggal rencana, belum ditagih, belum ada hasil.
    Hanya dokter DPJP episode. Order katalog DIPROSES lainnya tetap lewat jalur hasil. Tidak
    membuat tagihan; satu baris AuditLog mencatat alasan.
    """
    _wajib_dpjp(actor, visit, 'Order dibatalkan oleh dokter DPJP episode.')
    alasan = _teks(alasan, 5000)
    if not 8 <= len(alasan) <= 500:
        raise WorkflowValidation({'alasan': ['Alasan pembatalan wajib diisi, 8 sampai 500 karakter.']})
    KunjunganPasien.objects.select_for_update().get(pk=visit.pk)
    order = OrderPenunjang.objects.select_for_update().filter(pk=order_id, kunjungan=visit).first()
    if order is None:
        raise WorkflowConflict('Order tidak ditemukan pada kunjungan ini.')
    draft = order.status == 'DRAFT'
    non_katalog_terbuka = order.non_katalog and not order.hasil_eksternal and order.status == 'DIPROSES'
    if not (draft or non_katalog_terbuka or order_terjadwal_terbuka(order)) or not order.can_transition_to('BATAL'):
        raise WorkflowConflict('Hanya order yang menunggu consent, order non-katalog terbuka, atau order terjadwal yang belum ditagih dan belum berhasil yang dapat dibatalkan.')
    _batalkan(order, actor, alasan)
    return order


def _batalkan(order, actor, alasan):
    """Set BATAL dan catat satu jejak audit beralasan; hak dan status diperiksa pemanggil."""
    sebelum = order.status
    order.status = 'BATAL'
    order.save(update_fields=['status'])
    AuditLog.objects.create(
        user=actor, aksi='UPDATE', model_name='OrderPenunjang', object_repr=f'Order #{order.pk}',
        detail=json.dumps({'before': {'status': sebelum}, 'after': {'status': 'BATAL'},
                           'alasan_batal': alasan}))


# ── Formulir cetak dan verifikasi QR ─────────────────────────────────────────

def hitung_sidik(consent):
    """Digest isi persetujuan dan gambar tanda tangannya; berubah bila salah satunya diubah."""
    from .igd_actions import digest

    return digest({
        'order': consent.order_id, 'kunjungan': consent.order.kunjungan_id,
        'pemeriksaan': consent.order.nama_pemeriksaan, 'pemberi': consent.pemberi,
        'hubungan': consent.hubungan, 'saksi': consent.saksi, 'pemberi_info': consent.pemberi_info,
        'penolakan': consent.penolakan, 'pernyataan': consent.pernyataan,
        'diberikan_at': consent.diberikan_at,
        'dicatat_oleh': consent.dicatat_oleh_id,
        'ttd': sorted((t.penanda, hashlib.sha256(bytes(t.gambar)).hexdigest()) for t in consent.ttd.all()),
    })


def data_cetak(order, base_url):
    """Isi formulir cetak, atau ``None`` bila order ini tidak punya formulir persetujuan.

    Sebelum dicatat: formulir kosong untuk order yang menunggu consent. Sesudahnya:
    isian dan tanda tangan tersimpan; QR hanya bila sidiknya dibekukan saat tanda tangan.
    Consent yang diambil dari tindakan poli hanya keterangan (``tercakup``).
    """
    consent = ConsentPenunjang.objects.filter(order=order).first()
    if consent is None:
        item = order.catalogue_item
        if order.status != 'DRAFT' or item is None or not item.butuh_consent:
            return None
        dpjp = dpjp_tunggal(order.kunjungan)
        dokter = header_cppt(dpjp.doctor, order.kunjungan)['nama'] if dpjp else ''
        return {'consent': None, 'dokter': dokter, 'ttd': {}, 'pengesahan': None,
                'pernyataan': PERNYATAAN}
    # Consent yang dicatat di layar selalu memuat dokter pemberi informasi.
    if not consent.pemberi_info and consent.pemberi.startswith(AWALAN_TERCAKUP):
        return {'consent': consent, 'tercakup': True, 'tindakan': consent.pemberi.partition(': ')[2]}
    ttd = {baris['penanda']: baris for baris in ttd_consent.ttd_cetak(consent)}
    pengesahan = None
    if consent.sidik:
        token = signing.dumps({'c': consent.pk, 'd': consent.sidik}, salt=SALT, compress=True)
        url = reverse('pasien:poli_consent_penunjang_verifikasi', args=[token])
        pengesahan = {'url': url, 'svg': qr_svg(base_url + url)}
    return {'consent': consent, 'dokter': consent.pemberi_info, 'ttd': ttd, 'pengesahan': pengesahan,
            'pernyataan': consent.pernyataan or PERNYATAAN}


def verifikasi_token(token):
    """Data halaman verifikasi; ``BadSignature`` bila token diubah, ``None`` bila tidak ada lagi."""
    isi = signing.loads(token, salt=SALT)
    if not isinstance(isi, dict) or not isinstance(isi.get('c'), int) or not isinstance(isi.get('d'), str):
        raise signing.BadSignature('Isi token tidak sah.')
    consent = ConsentPenunjang.objects.select_related('order__kunjungan').filter(pk=isi['c']).first()
    if consent is None:
        return None
    return {
        'consent': consent, 'order': consent.order, 'kunjungan': consent.order.kunjungan,
        # Sidik di QR, yang tersimpan saat tanda tangan, dan isi sekarang harus sama.
        'cocok': isi['d'] == consent.sidik == hitung_sidik(consent), 'digest': isi['d'],
        'penanda': [baris['label'] for baris in ttd_consent.ttd_cetak(consent)],
    }
