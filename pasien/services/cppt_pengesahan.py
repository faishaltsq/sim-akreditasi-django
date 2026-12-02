"""QR pengesahan CPPT (Task 19).

QR hanya memuat tautan ke halaman verifikasi dengan token bertanda tangan
``django.core.signing`` (id catatan, versi, digest, jenis). Tidak ada data
pasien di dalam QR maupun di token. Halaman verifikasi mewajibkan login dan hak
baca episode, lalu membandingkan digest token dengan revisi yang tersimpan.
"""
from django.core import signing
from django.urls import reverse

SALT = 'poli-cppt-pengesahan'
JENIS_TTE = 'TTE'
JENIS_DPJP = 'DPJP'
ZONA_TENANG = 4


def buat_token(jenis, note_id, version, digest, verifikasi_id=None):
    isi = {'j': jenis, 'n': note_id, 'v': version, 'd': digest}
    if verifikasi_id is not None:
        isi['k'] = verifikasi_id
    return signing.dumps(isi, salt=SALT, compress=True)


def baca_token(token):
    """Isi token, atau ``signing.BadSignature`` bila diubah atau bukan miliknya."""
    isi = signing.loads(token, salt=SALT)
    if (not isinstance(isi, dict) or isi.get('j') not in (JENIS_TTE, JENIS_DPJP)
            or not isinstance(isi.get('n'), int) or not isinstance(isi.get('v'), int)
            or not isinstance(isi.get('d'), str)):
        raise signing.BadSignature('Isi token tidak sah.')
    return isi


def tautan(token):
    return reverse('pasien:poli_cppt_pengesahan', args=[token])


def qr_svg(teks):
    """SVG QR (koreksi galat M) dari encoder reportlab; tanpa pustaka baru."""
    from reportlab.graphics.barcode.qrencoder import QRCode, QRErrorCorrectLevel

    kode = QRCode(None, QRErrorCorrectLevel.M)
    kode.addData(teks)
    kode.make()
    n = kode.getModuleCount()
    ukuran = n + 2 * ZONA_TENANG
    jalur = []
    for baris in range(n):
        for kolom in range(n):
            if kode.isDark(baris, kolom):
                jalur.append(f'M{kolom + ZONA_TENANG} {baris + ZONA_TENANG}h1v1h-1z')
    return (
        f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {ukuran} {ukuran}" '
        f'width="132" height="132" role="img" aria-label="QR pengesahan" '
        f'shape-rendering="crispEdges"><rect width="{ukuran}" height="{ukuran}" fill="#fff"/>'
        f'<path d="{"".join(jalur)}" fill="#000"/></svg>'
    )


def lampirkan_pengesahan(notes, base_url):
    """Tambahkan ``pengesahan`` (QR penulis dan QR DPJP) ke catatan bertanda tangan.

    ``notes`` adalah daftar dict catatan dari panel profesional; diubah di
    tempat. Catatan draf atau historis dilewati.
    """
    from pasien.models import CpptRevision, VerifikasiCppt

    for note in notes:
        if note.get('status') != 'SIGNED' or not note.get('id'):
            continue
        revisi = (CpptRevision.objects.filter(note_id=note['id'])
                  .order_by('-version').first())
        if revisi is None:
            continue
        token = buat_token(JENIS_TTE, note['id'], revisi.version, revisi.digest)
        hasil = {'tte': {'svg': qr_svg(base_url + tautan(token)), 'url': tautan(token)}, 'dpjp': None}
        verifikasi = VerifikasiCppt.objects.filter(revision=revisi).first()
        if verifikasi is not None:
            token_dpjp = buat_token(JENIS_DPJP, note['id'], revisi.version, revisi.digest,
                                    verifikasi_id=verifikasi.pk)
            hasil['dpjp'] = {'svg': qr_svg(base_url + tautan(token_dpjp)), 'url': tautan(token_dpjp)}
        note['pengesahan'] = hasil


def verifikasi_token(token):
    """Data halaman verifikasi dari token. ``BadSignature`` bila tidak sah.

    Mengembalikan dict berisi catatan, revisi, penanda tangan (identitas dan
    SIP/STR pada waktu simpan), kecocokan digest, dan data verifikasi DPJP bila
    token berjenis DPJP. ``None`` bila revisi yang dirujuk tidak ada.
    """
    from pasien.models import CPPT, CpptRevision, VerifikasiCppt
    from .cppt_isian_awal import header_cppt
    from .igd_actions import digest

    isi = baca_token(token)
    revisi = (CpptRevision.objects.select_related('author')
              .filter(note_id=isi['n'], version=isi['v']).first())
    if revisi is None:
        return None
    catatan = CPPT.objects.select_related('kunjungan__pasien').get(pk=isi['n'])
    cocok = revisi.digest == isi['d'] and digest(revisi.snapshot) == revisi.digest
    pengesah = revisi.author
    waktu = revisi.signed_at
    verifikasi = None
    if isi['j'] == JENIS_DPJP:
        verifikasi = (VerifikasiCppt.objects.select_related('verifier')
                      .filter(pk=isi.get('k'), revision=revisi).first())
        if verifikasi is None:
            return None
        pengesah = verifikasi.verifier
        waktu = verifikasi.performed_at
    identitas = header_cppt(pengesah, catatan.kunjungan, waktu)
    return {
        'jenis': isi['j'],
        'catatan': catatan,
        'revisi': revisi,
        'kunjungan': catatan.kunjungan,
        'penanda_tangan': identitas,
        'waktu': waktu,
        'digest_cocok': cocok,
        'digest': revisi.digest,
        'verifikasi': verifikasi,
    }
