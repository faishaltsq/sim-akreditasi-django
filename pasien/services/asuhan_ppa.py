"""Asuhan terstruktur per profesi Poli Bedah: satu-satunya jalur tulis ``AsuhanPpa``.

Tidak menyentuh versi maupun draf workflow, sehingga dua profesi yang menyimpan bersamaan
tidak pernah berkonflik versi. Tanda tangan DPJP yang sudah ada menjadi usang karena catatan
aktif ikut dalam salinan klinis yang ditandatangani (``salinan``).
"""
import json
from datetime import timedelta

from django.core.exceptions import PermissionDenied
from django.core.serializers.json import DjangoJSONEncoder
from django.db import transaction
from django.db.models import Q
from django.utils import timezone

from akreditasi.models import AuditLog
from pasien.asuhan_models import PROFESI_ASUHAN, STATUS_ASUHAN, AsuhanPpa
from . import asuhan_bedah
from .igd_assessment_workflow import (
    WorkflowConflict, WorkflowValidation, authorize_visit, get_visit,
)
from .poli_rbac import (
    DPJP, FARMASI, FISIOTERAPI, GIZI, PERAWAT, PSIKOLOG, ROHANIAWAN, _poli_bedah,
    alasan_hanya_baca, authorize_step, resolve_role,
)

BEDAH = 'RAJAL_BEDAH'
#: Asuhan dicatat pada Langkah 8; kewenangan mengisinya mengikuti langkah itu.
LANGKAH = 8
PROFESI = tuple(kode for kode, _ in PROFESI_ASUHAN)
PROFESI_PERAN = {
    PERAWAT: 'PERAWAT', GIZI: 'GIZI', FARMASI: 'FARMASI', FISIOTERAPI: 'FISIOTERAPI',
    PSIKOLOG: 'PSIKOLOGI', ROHANIAWAN: 'ROHANI',
}
STATUS = tuple(kode for kode, _ in STATUS_ASUHAN)
EKSPEKTASI = ('MENINGKAT', 'MENURUN', 'MEMBAIK')
JENIS_SIKI = ('OBSERVASI', 'TERAPEUTIK', 'EDUKASI', 'KOLABORASI')
EKSPEKTASI_LABEL = {kode: kode.capitalize() for kode in EKSPEKTASI}
JENIS_SIKI_LABEL = {kode: kode.capitalize() for kode in JENIS_SIKI}
KEPUTUSAN_DRP = ('SESUAI', 'PERLU_KONFIRMASI_DPJP')
KEPUTUSAN_DRP_LABEL = {
    'SESUAI': 'Sesuai / selesai ditelaah',
    'PERLU_KONFIRMASI_DPJP': 'Perlu konfirmasi DPJP',
}
MAKS_AKTIF = 10
MAKS_SIKI = 20
#: Panjang terbesar: uraian, nama atau label master, dan kode.
URAIAN, NAMA, KODE = 2000, 300, 20
MAKS_ALASAN = 500
WAJIB = 'Wajib diisi.'
DARI_MASTER = 'Pilih dari daftar master.'
BASI = 'Catatan ini sudah diubah orang lain. Muat ulang lalu periksa.'
TIKET_AI = ('Saran AI tidak dapat dipakai (nonaktif, kedaluwarsa, atau bukan untuk diagnosis ini). '
            'Tekan Buang draf usulan, lalu minta saran lagi atau isi sendiri.')
#: Isi salinan yang ditandatangani. Daftar tetap: digest tanda tangan bergantung padanya, jadi
#: kunci tampilan baru ditambahkan di ``_butir``, bukan di sini.
KOLOM_SALINAN = ('pk', 'profesi', 'kode', 'nama', 'status', 'isi', 'sumber', 'disetujui_oleh',
                 'dicatat_oleh', 'dicatat_at', 'diubah_oleh', 'diubah_at')

_UMUM = {'temuan': URAIAN, 'tujuan': URAIAN, 'intervensi': URAIAN, 'evaluasi': URAIAN}
#: Kunci teks ``isi`` yang dikenal per profesi beserta panjang terbesarnya.
ISI = {
    'PERAWAT': {'data_mayor': URAIAN, 'data_minor': URAIAN, 'slki_kode': KODE, 'slki_nama': NAMA,
                'ekspektasi': KODE, 'kriteria': URAIAN, 'target_waktu': NAMA, 'fokus': URAIAN},
    'GIZI': {'etiologi': URAIAN, 'tanda_gejala': URAIAN, 'preskripsi': URAIAN,
             'monitoring': URAIAN},
    'FARMASI': {'masalah': NAMA, 'penyebab': NAMA, 'rencana': URAIAN, 'catatan': URAIAN},
    'FISIOTERAPI': _UMUM, 'PSIKOLOGI': _UMUM, 'ROHANI': _UMUM,
}
#: Jenis master diagnosis utama; profesi lain tidak punya master.
MASTER_UTAMA = {'PERAWAT': 'sdki', 'GIZI': 'idnt', 'FARMASI': 'drp_masalah'}


def _galat(kolom, pesan):
    return WorkflowValidation({kolom: [pesan]})


def _profesi_peran(peran):
    """DPJP menulis semua profesi kecuali rohaniawan; PPA lain hanya profesinya."""
    if peran == DPJP:
        return [p for p in PROFESI if p != 'ROHANI']
    return [PROFESI_PERAN[peran]] if peran in PROFESI_PERAN else []


def profesi_boleh(user, visit, workflow):
    """Profesi yang boleh ditulis akun ini pada kunjungan ini; kosong berarti hanya baca."""
    if visit.jenis_kunjungan != 'RAJAL' or not _poli_bedah(visit):
        return []
    if alasan_hanya_baca(user, visit, LANGKAH, workflow):
        return []
    try:
        authorize_visit(visit, user, write=True, workflow=workflow, service_line=BEDAH,
                        step=LANGKAH)
    except PermissionDenied:
        return []
    return _profesi_peran(resolve_role(user, visit))


def _izin_menulis(visit_pk, actor):
    """Kunci baris kunjungan lalu tegakkan unit, status, workflow, peran, dan DPJP."""
    visit, workflow = get_visit(visit_pk, actor, write=True, lock=True, service_line=BEDAH,
                                step=LANGKAH)
    if workflow is not None and workflow.status == 'FINAL':
        raise WorkflowConflict('Asesmen sudah final; gunakan addendum.')
    peran = authorize_step(actor, visit, LANGKAH, 'fill')
    alasan = alasan_hanya_baca(actor, visit, LANGKAH, workflow)
    if alasan:
        raise PermissionDenied(alasan)
    return visit, peran


def _teks(nilai, maks, terlalu_panjang=None):
    """``(teks, pesan_galat)``; ``None`` dianggap kosong, karakter NUL dibuang."""
    if nilai is None:
        return '', None
    if not isinstance(nilai, str):
        return '', 'Isian harus berupa teks.'
    teks = nilai.replace('\x00', '').strip()
    try:
        teks.encode('utf-8')
    except UnicodeEncodeError:
        return '', 'Isian memuat karakter yang tidak sah.'
    if len(teks) > maks:
        return '', terlalu_panjang or f'Maksimal {maks} karakter.'
    return teks, None


def _siki(nilai):
    """``(daftar, pesan_galat)`` berisi kunci ``kode``, ``nama``, ``jenis`` saja."""
    if nilai in (None, ''):
        return [], None
    if not isinstance(nilai, list):
        return [], 'Intervensi harus berupa daftar.'
    if len(nilai) > MAKS_SIKI:
        return [], f'Maksimal {MAKS_SIKI} intervensi.'
    hasil = []
    for butir in nilai:
        if not isinstance(butir, dict):
            return [], 'Tiap intervensi harus berisi kode atau nama dan jenisnya.'
        bersih = {}
        for nama, maks in (('kode', KODE), ('nama', NAMA), ('jenis', KODE)):
            bersih[nama], pesan = _teks(
                butir.get(nama), maks, DARI_MASTER if nama == 'kode' else None)
            if pesan:
                return [], pesan
        if bersih['jenis'] not in JENIS_SIKI:
            return [], 'Pilih jenis intervensi: Observasi, Terapeutik, Edukasi, atau Kolaborasi.'
        hasil.append(bersih)
    return hasil, None


def _kunci(kode, nama):
    """Identitas satu butir: kodenya, atau namanya bila diisi manual tanpa kode."""
    return (kode, '') if kode else ('', nama)


def _rujuk(jenis, kode, nama, lama):
    """``(kode, nama, pesan_galat)`` satu butir terhadap master ``jenis``.

    Master berisi: kode wajib ada di master dan nama diambil dari master. Master kosong:
    isian manual diterima. ``lama`` adalah ``(kode, nama)`` tersimpan; nilai yang tidak
    berubah tetap diterima walau master sudah berubah (sama seperti ``asuhan_bedah``).
    """
    if asuhan_bedah.master_kosong(jenis):
        if not (kode or nama):
            return kode, nama, WAJIB
        return kode, nama or kode, None
    baris = asuhan_bedah._master_qs(jenis).filter(kode=kode).first() if kode else None
    if baris is not None:
        return kode, baris.nama if hasattr(baris, 'nama') else baris.label, None
    if lama and lama[1] and _kunci(kode, nama) == _kunci(*lama):
        return kode, lama[1], None
    return kode, nama, DARI_MASTER


def _ai_tersimpan(lama, kode, nama):
    """Catatan ini sudah bersumber AI dan diagnosis utamanya tidak berganti."""
    return (lama is not None and lama.sumber == 'AI'
            and _kunci(kode, nama) == _kunci(lama.kode, lama.nama))


def _bersihkan(profesi, data, lama, tiket_sah):
    """Data kiriman menjadi nilai kolom ``AsuhanPpa``; galat per isian dikumpulkan.

    ``tiket_sah(kode)`` menjawab apakah saran AI untuk diagnosis itu boleh dipakai.
    """
    if not isinstance(data, dict):
        raise _galat('__all__', 'Data asuhan tidak sah.')
    errors = {}

    def galat(kolom, pesan):
        if pesan:
            errors.setdefault(kolom, []).append(pesan)

    def teks(sumber_data, kolom, maks):
        # Kode yang kepanjangan adalah nama master yang diketik tanpa dipilih.
        nilai, pesan = _teks(sumber_data.get(kolom), maks,
                             DARI_MASTER if kolom in ('kode', 'slki_kode') else None)
        galat(kolom, pesan)
        return nilai

    kiriman = data.get('isi')
    if kiriman is None:
        kiriman = {}
    elif not isinstance(kiriman, dict):
        galat('isi', 'Isian asuhan tidak sah.')
        kiriman = {}
    isi = {kolom: teks(kiriman, kolom, maks) for kolom, maks in ISI[profesi].items()}
    kode, nama = teks(data, 'kode', KODE), teks(data, 'nama', NAMA)
    status = teks(data, 'status', KODE) or 'AKTIF'
    sumber = teks(data, 'sumber', KODE) or 'MANUAL'

    def wajib(*kolom):
        for nama_kolom in kolom:
            if not isi[nama_kolom] and nama_kolom not in errors:
                galat(nama_kolom, WAJIB)

    lama_utama = (lama.kode, lama.nama) if lama else None
    lama_isi = lama.isi if lama else {}

    if profesi == 'PERAWAT':
        if 'kode' not in errors and 'nama' not in errors:
            kode, nama, pesan = _rujuk('sdki', kode, nama, lama_utama)
            galat('nama' if pesan == WAJIB else 'kode', pesan)
        if 'slki_kode' not in errors and 'slki_nama' not in errors:
            isi['slki_kode'], isi['slki_nama'], pesan = _rujuk(
                'slki', isi['slki_kode'], isi['slki_nama'],
                (lama_isi.get('slki_kode', ''), lama_isi.get('slki_nama', '')) if lama else None)
            galat('slki_nama' if pesan == WAJIB else 'slki_kode', pesan)
        if isi['ekspektasi'] not in EKSPEKTASI and 'ekspektasi' not in errors:
            galat('ekspektasi', 'Pilih ekspektasi: Meningkat, Menurun, atau Membaik.')
        if not (isi['kriteria'] or isi['target_waktu']):
            galat('target_waktu', 'Isi kriteria hasil atau target waktu.')
        siki, pesan = _siki(kiriman.get('siki'))
        galat('siki', pesan)
        lama_siki = {_kunci(b['kode'], b['nama']): (b['kode'], b['nama'])
                     for b in lama_isi.get('siki', [])}
        for butir in siki:
            butir['kode'], butir['nama'], pesan = _rujuk(
                'siki', butir['kode'], butir['nama'],
                lama_siki.get(_kunci(butir['kode'], butir['nama'])))
            galat('siki', pesan)
        if not siki and 'siki' not in errors:
            galat('siki', 'Pilih minimal satu intervensi.')
        isi['siki'] = siki
    elif profesi == 'GIZI':
        if 'kode' not in errors and 'nama' not in errors:
            kode, nama, pesan = _rujuk('idnt', kode, nama, lama_utama)
            galat('nama' if pesan == WAJIB else 'kode', pesan)
        wajib('etiologi', 'tanda_gejala')
        isi['pes'] = ''
        if nama and isi['etiologi'] and isi['tanda_gejala']:
            isi['pes'] = asuhan_bedah.pernyataan_pes(nama, isi['etiologi'], isi['tanda_gejala'])
    elif profesi == 'FARMASI':
        wajib('masalah', 'rencana')
        kode, nama = '', ''
        if isi['masalah']:
            if lama and lama_isi.get('masalah') == isi['masalah']:
                kode, nama = lama_utama
            else:
                manual = asuhan_bedah.master_kosong('drp_masalah')
                kode, nama, pesan = _rujuk(
                    'drp_masalah', '' if manual else isi['masalah'],
                    isi['masalah'] if manual else '', None)
                galat('masalah', pesan)
        isi['penyebab_nama'] = ''
        if isi['penyebab']:
            if lama and lama_isi.get('penyebab') == isi['penyebab']:
                isi['penyebab_nama'] = lama_isi.get('penyebab_nama', '')
            else:
                manual = asuhan_bedah.master_kosong('drp_penyebab')
                _, isi['penyebab_nama'], pesan = _rujuk(
                    'drp_penyebab', '' if manual else isi['penyebab'],
                    isi['penyebab'] if manual else '', None)
                galat('penyebab', pesan)
    else:
        if not nama and 'nama' not in errors:
            galat('nama', WAJIB)
        wajib('temuan', 'intervensi')

    if status not in STATUS:
        galat('status', 'Status tidak dikenal.')
    elif status == 'BERISIKO' and not nama.lower().startswith(('risiko', 'resiko')):
        galat('status', 'Status Berisiko hanya untuk diagnosis risiko.')
    if sumber == 'AI':
        # Tiket yang disertakan harus sah: pengecualian catatan AI tersimpan hanya tanpa tiket,
        # supaya isi dari saran tidak tercatat disetujui orang yang tidak pernah melihatnya.
        sah = tiket_sah(kode) if 'ai_ticket' in data else _ai_tersimpan(lama, kode, nama)
        if not sah:
            galat('sumber', TIKET_AI)
    elif sumber == 'MASTER':
        jenis = MASTER_UTAMA.get(profesi)
        if jenis is None or asuhan_bedah.master_kosong(jenis):
            galat('sumber', 'Master belum tersedia; isian hanya dapat bersumber Manual.')
    elif sumber != 'MANUAL':
        galat('sumber', 'Sumber isian tidak dikenal.')

    if errors:
        raise WorkflowValidation(errors)
    return {'kode': kode, 'nama': nama, 'status': status, 'sumber': sumber, 'isi': isi}


def _ambil(visit, pk, peran, profesi=None):
    """Catatan aktif milik kunjungan ini yang boleh diubah akun ini."""
    baris = None
    if type(pk) is int and 0 < pk < 2 ** 63:
        qs = AsuhanPpa.objects.filter(pk=pk, kunjungan=visit, active=True)
        baris = (qs.filter(profesi=profesi) if profesi else qs).first()
    if baris is None:
        raise _galat('pk', 'Catatan asuhan tidak ditemukan pada kunjungan ini.')
    if baris.profesi not in _profesi_peran(peran):
        raise PermissionDenied('Catatan asuhan profesi ini bukan kewenangan akun Anda.')
    return baris


def penanda(baris):
    """Penanda keadaan catatan yang dibawa formulir: waktu ubah terakhir, atau waktu catat."""
    return (baris.diubah_at or baris.dicatat_at).isoformat()


def _periksa_versi(baris, dibuka):
    """Formulir yang dibuka sebelum perubahan orang lain tidak boleh menimpanya.

    ``None`` berarti pemanggil tidak memegang formulir; rute web selalu mengirim penanda.
    """
    if dibuka is not None and dibuka != penanda(baris):
        raise WorkflowConflict(BASI)


def _nilai(baris):
    return {kolom: getattr(baris, kolom)
            for kolom in ('profesi', 'kode', 'nama', 'status', 'isi', 'sumber', 'active',
                          'disetujui_oleh_id')}


def _audit(actor, aksi, baris, detail):
    AuditLog.objects.create(
        user=actor, aksi=aksi, model_name='AsuhanPpa',
        object_repr=f'Asuhan #{baris.pk} kunjungan #{baris.kunjungan_id}',
        detail=json.dumps(detail, cls=DjangoJSONEncoder))


@transaction.atomic
def simpan(visit, actor, profesi, data, pk=None, versi=None):
    """Buat (``pk`` kosong) atau ubah satu catatan asuhan profesi ``profesi``."""
    visit, peran = _izin_menulis(visit.pk, actor)
    if not isinstance(profesi, str) or profesi not in PROFESI:
        raise _galat('profesi', 'Profesi asuhan tidak dikenal.')
    if profesi not in _profesi_peran(peran):
        raise PermissionDenied('Asuhan profesi ini bukan kewenangan akun Anda.')

    def tiket_sah(kode):
        # Saran AI hanya dibuat untuk asuhan keperawatan.
        from klinis.services.ai_poli import tiket_asuhan_sah

        return profesi == 'PERAWAT' and tiket_asuhan_sah(
            data.get('ai_ticket'), visit, actor, kode)

    if pk is None:
        aktif = AsuhanPpa.objects.filter(kunjungan=visit, profesi=profesi, active=True)
        if aktif.count() >= MAKS_AKTIF:
            raise _galat('__all__', f'Maksimal {MAKS_AKTIF} asuhan aktif per profesi.')
        nilai = _bersihkan(profesi, data, None, tiket_sah)
        baris = AsuhanPpa.objects.create(
            kunjungan=visit, profesi=profesi, dicatat_oleh=actor,
            disetujui_oleh=actor if nilai['sumber'] == 'AI' else None, **nilai)
        _audit(actor, 'CREATE', baris, {'sesudah': _nilai(baris)})
        return baris
    baris = _ambil(visit, pk, peran, profesi)
    _periksa_versi(baris, versi)
    sebelum = _nilai(baris)
    baru = _bersihkan(profesi, data, baris, tiket_sah)
    # Pertahankan jejak telaah farmasi agar suntingan ulang DRP di Langkah 8 tidak menghapusnya.
    if profesi == 'FARMASI' and 'telaah_farmasi' in (sebelum['isi'] or {}):
        baru['isi']['telaah_farmasi'] = sebelum['isi']['telaah_farmasi']
    if all(sebelum[kolom] == nilai for kolom, nilai in baru.items()):
        return baris
    # Penyimpan saran AI adalah penyetujunya; simpan ulang tanpa saran baru mempertahankannya.
    if baru['sumber'] != 'AI':
        baris.disetujui_oleh = None
    elif not _ai_tersimpan(baris, baru['kode'], baru['nama']) or tiket_sah(baru['kode']):
        baris.disetujui_oleh = actor
    for kolom, nilai in baru.items():
        setattr(baris, kolom, nilai)
    baris.diubah_oleh, baris.diubah_at = actor, timezone.now()
    baris.save()
    _audit(actor, 'UPDATE', baris, {'sebelum': sebelum, 'sesudah': _nilai(baris)})
    return baris


@transaction.atomic
def hapus(visit, actor, pk, alasan, versi=None):
    """Tarik satu catatan: dinonaktifkan dengan alasan di jejak audit, tidak dihapus."""
    visit, peran = _izin_menulis(visit.pk, actor)
    baris = _ambil(visit, pk, peran)
    _periksa_versi(baris, versi)
    alasan, pesan = _teks(alasan, MAKS_ALASAN)
    if pesan or not alasan:
        raise _galat('alasan', pesan or 'Alasan penarikan wajib diisi.')
    sebelum = _nilai(baris)
    baris.active, baris.diubah_oleh, baris.diubah_at = False, actor, timezone.now()
    baris.save(update_fields=['active', 'diubah_oleh', 'diubah_at'])
    _audit(actor, 'DELETE', baris, {'alasan': alasan, 'sebelum': sebelum})


def daftar(visit):
    """Catatan aktif per profesi (semua profesi selalu ada sebagai kunci), satu query."""
    hasil = {profesi: [] for profesi in PROFESI}
    for baris in (AsuhanPpa.objects.filter(kunjungan=visit, active=True)
                  .select_related('dicatat_oleh', 'diubah_oleh', 'disetujui_oleh')
                  .order_by('pk')):
        hasil.setdefault(baris.profesi, []).append(baris)
    return hasil


def drp_belum_teratasi(batas):
    """Masalah terkait obat yang masih terbuka lintas kunjungan, terbaru dulu, satu query.

    Hanya kunjungan atau catatan tujuh hari terakhir: catatan kunjungan yang sudah final tidak
    dapat ditutup lagi. Paling banyak ``batas + 1`` baris supaya pemanggil tahu bila daftarnya
    terpotong.
    """
    sejak = timezone.now() - timedelta(days=7)
    return list(AsuhanPpa.objects.filter(Q(kunjungan__tanggal_masuk__gte=sejak)
                                         | Q(dicatat_at__gte=sejak),
                                         profesi='FARMASI', active=True)
                .exclude(status='TERATASI').exclude(kunjungan__status='BATAL')
                .select_related('kunjungan__pasien', 'dicatat_oleh', 'diubah_oleh')
                .order_by('-dicatat_at', '-pk')[:batas + 1])


@transaction.atomic
def tutup_telaah_drp(actor, pk, keputusan, catatan=''):
    """Catat telaah farmasi atas satu DRP Poli Bedah (K-84) tanpa migrasi tabel baru.

    ``SESUAI`` menandai catatan ``TERATASI`` sehingga keluar dari antrean aktif.
    ``PERLU_KONFIRMASI_DPJP`` menyimpan catatan tindak lanjut (min. 5 karakter) sambil
    mempertahankan status aktif sampai ada penyelesaian.
    """
    from pasien.models import PharmacyServiceGrant

    if not PharmacyServiceGrant.objects.filter(user=actor).exists():
        raise PermissionDenied('Telaah DRP hanya untuk petugas dengan hak layanan farmasi.')
    if keputusan not in KEPUTUSAN_DRP:
        raise _galat('keputusan', 'Pilih hasil telaah: Sesuai atau Perlu konfirmasi DPJP.')
    catatan, pesan = _teks(catatan, MAKS_ALASAN)
    if pesan:
        raise _galat('catatan', pesan)
    if keputusan == 'PERLU_KONFIRMASI_DPJP' and len(catatan) < 5:
        raise _galat('catatan', 'Isi catatan tindak lanjut minimal 5 karakter untuk konfirmasi DPJP.')

    baris = (AsuhanPpa.objects.select_for_update()
             .select_related('kunjungan')
             .filter(pk=pk, profesi='FARMASI', active=True)
             .first())
    if baris is None:
        raise _galat('pk', 'Catatan DRP tidak ditemukan atau sudah ditarik.')
    if baris.kunjungan.status == 'BATAL':
        raise WorkflowConflict('Kunjungan sudah dibatalkan; telaah DRP tidak dapat disimpan.')
    if baris.status == 'TERATASI':
        raise WorkflowConflict('Catatan DRP ini sudah teratasi.')

    sebelum = _nilai(baris)
    now = timezone.now()
    isi = dict(baris.isi or {})
    isi['telaah_farmasi'] = {
        'keputusan': keputusan,
        'catatan': catatan,
        'oleh_id': actor.pk,
        'oleh': _orang(actor),
        'at': now.isoformat(),
    }
    baris.isi = isi
    if keputusan == 'SESUAI':
        baris.status = 'TERATASI'
    baris.diubah_oleh = actor
    baris.diubah_at = now
    baris.save(update_fields=['isi', 'status', 'diubah_oleh', 'diubah_at'])
    _audit(actor, 'UPDATE', baris, {
        'aksi_farmasi': 'TELAAH_DRP', 'sebelum': sebelum, 'sesudah': _nilai(baris),
    })
    return baris


def _orang(user):
    return (user.get_full_name() or user.username) if user else ''


def _butir(baris):
    return {
        'pk': baris.pk, 'profesi': baris.profesi, 'kode': baris.kode, 'nama': baris.nama,
        'status': baris.status, 'isi': baris.isi, 'sumber': baris.sumber,
        'disetujui_oleh': _orang(baris.disetujui_oleh),
        'dicatat_oleh': _orang(baris.dicatat_oleh), 'dicatat_at': baris.dicatat_at,
        'diubah_oleh': _orang(baris.diubah_oleh), 'diubah_at': baris.diubah_at,
        'warisan': False, 'versi': penanda(baris),
    }


def salinan(visit):
    """Catatan aktif untuk salinan klinis yang ditandatangani dan revisi final."""
    hasil = []
    for baris_profesi in daftar(visit).values():
        for baris in baris_profesi:
            nilai = {kolom: getattr(baris, kolom) for kolom in KOLOM_SALINAN}
            for kolom in ('disetujui_oleh', 'dicatat_oleh', 'diubah_oleh'):
                nilai[kolom] = _orang(nilai[kolom])
            hasil.append(nilai)
    return hasil


def _warisan(workflow):
    """Asuhan lama dari draf Langkah 9 (satu per profesi), dalam bentuk butir baca-saja."""
    isi9 = ((getattr(workflow, 'draft_payload', None) or {}).get('9')) or {}
    if not any(isi9.get(n) for n in ('asuhan_keperawatan', 'asuhan_gizi', 'asuhan_farmasi')):
        return {}
    lama = asuhan_bedah.ringkasan(isi9)
    hasil = {}

    def butir(profesi, utama, sumber, isi):
        utama = utama or {'kode': '', 'nama': ''}
        hasil[profesi] = [{
            'pk': None, 'profesi': profesi, 'kode': utama['kode'],
            'nama': utama['nama'] or utama['kode'], 'status': '', 'isi': isi,
            'sumber': lama['sumber'].get(sumber) or 'MANUAL', 'disetujui_oleh': '',
            'dicatat_oleh': '', 'dicatat_at': None, 'diubah_oleh': '', 'diubah_at': None,
            'warisan': True,
        }]

    kep, gizi, far = lama['keperawatan'], lama['gizi'], lama['farmasi']
    if any(kep.values()):
        slki, siki = kep['slki'] or {}, kep['siki']
        butir('PERAWAT', kep['sdki'], 'sdki_kode', {
            'data_mayor': '', 'data_minor': '', 'slki_kode': slki.get('kode', ''),
            'slki_nama': slki.get('nama', ''), 'ekspektasi': '', 'kriteria': '',
            'target_waktu': '', 'siki': [{**siki, 'jenis': ''}] if siki else [], 'fokus': ''})
    if any(gizi.values()):
        butir('GIZI', gizi['idnt'], 'idnt_kode', {
            'etiologi': gizi['etiologi'], 'tanda_gejala': gizi['tanda_gejala'],
            'pes': gizi['pes'], 'preskripsi': '', 'monitoring': ''})
    if any(far.values()):
        masalah, penyebab = far['masalah'] or {}, far['penyebab'] or {}
        butir('FARMASI', far['masalah'], 'drp_masalah', {
            'masalah': masalah.get('kode', ''), 'penyebab': penyebab.get('kode', ''),
            'penyebab_nama': penyebab.get('nama') or penyebab.get('kode', ''),
            'rencana': '', 'catatan': far['catatan']})
    return hasil


def untuk_layar(visit, workflow):
    """``{profesi: [butir]}``; asuhan lama (``warisan``) hanya untuk profesi tanpa catatan apa pun."""
    hasil = {profesi: [_butir(baris) for baris in baris_profesi]
             for profesi, baris_profesi in daftar(visit).items()}
    warisan = _warisan(workflow)
    if warisan:
        # Termasuk catatan yang sudah ditarik: data lama tidak boleh muncul lagi.
        pernah = set(AsuhanPpa.objects.filter(kunjungan=visit).values_list('profesi', flat=True))
        hasil.update({p: butir for p, butir in warisan.items() if p not in pernah})
    return hasil


def drp_belum_ditinjau():
    """``{(jenis, kode)}`` master DRP yang belum ditinjau; tampil bertanda "perlu verifikasi"."""
    from klinis.models import MasterDrp

    return set(MasterDrp.objects.filter(perlu_verifikasi=True).values_list('jenis', 'kode'))


def _dua(kode, nama, belum=False):
    """Kode dan nama satu butir master; isian manual cukup sekali."""
    teks = nama if not kode or kode == nama else f'{kode} {nama}'.strip()
    return f'{teks} (perlu verifikasi)' if belum else teks


def judul(butir, belum=frozenset()):
    """Diagnosis atau masalah utama satu catatan, siap dibaca."""
    return _dua(butir['kode'], butir['nama'],
                butir['profesi'] == 'FARMASI' and ('MASALAH', butir['kode']) in belum)


def rincian(butir, belum=frozenset()):
    """``[(label, nilai)]`` isian satu catatan yang terisi, untuk layar dan cetak."""
    isi, profesi = butir['isi'], butir['profesi']
    if profesi == 'PERAWAT':
        baris = [
            ('Data mayor', isi.get('data_mayor')), ('Data minor', isi.get('data_minor')),
            ('Output / Luaran Keperawatan (SLKI)',
             _dua(isi.get('slki_kode', ''), isi.get('slki_nama', ''))),
            ('Ekspektasi', EKSPEKTASI_LABEL.get(isi.get('ekspektasi'))),
            ('Kriteria hasil', isi.get('kriteria')), ('Target waktu', isi.get('target_waktu')),
            *((f"SIKI {JENIS_SIKI_LABEL.get(s.get('jenis'), '')}".strip(),
               _dua(s.get('kode', ''), s.get('nama', ''))) for s in isi.get('siki', [])),
            ('Fokus asuhan', isi.get('fokus'))]
    elif profesi == 'GIZI':
        baris = [
            ('Pernyataan PES', isi.get('pes')), ('Etiologi', isi.get('etiologi')),
            ('Sign/Symptoms', isi.get('tanda_gejala')),
            ('Preskripsi diet', isi.get('preskripsi')),
            ('Monitoring dan evaluasi', isi.get('monitoring'))]
    elif profesi == 'FARMASI':
        penyebab = isi.get('penyebab') or ''
        baris = [
            ('Penyebab', _dua(penyebab, isi.get('penyebab_nama') or penyebab,
                              ('PENYEBAB', penyebab) in belum)),
            ('Rencana tindak lanjut', isi.get('rencana')), ('Catatan', isi.get('catatan'))]
        telaah = isi.get('telaah_farmasi')
        if isinstance(telaah, dict) and telaah.get('keputusan'):
            label_telaah = KEPUTUSAN_DRP_LABEL.get(telaah['keputusan'], telaah['keputusan'])
            ringkas = ' · '.join(p for p in (
                label_telaah, telaah.get('catatan'), telaah.get('oleh')) if p)
            baris.append(('Telaah farmasi', ringkas))
    else:
        baris = [
            ('Temuan / asesmen', isi.get('temuan')), ('Tujuan', isi.get('tujuan')),
            ('Intervensi', isi.get('intervensi')), ('Evaluasi', isi.get('evaluasi'))]
    return [(label, nilai) for label, nilai in baris if nilai]
