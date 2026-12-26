"""Persetujuan atau penolakan tindakan poli bedah yang ditandatangani di layar.

Dicatat dokter DPJP episode selama asesmen belum final. Penjelasan diambil dari Master Tindakan
Poli lalu dibekukan bersama pernyataannya, sehingga cetakan selalu sama dengan yang dibaca saat
tanda tangan. Formulir cetak tanpa tanda tangan layar tetap tersedia untuk tanda tangan basah.
"""
import hashlib

from django.core.exceptions import PermissionDenied
from django.db import transaction

from akreditasi.models import AuditLog
from pasien.tindakan_models import ConsentTindakanPoli, TindakanPoliMaster

from . import ttd_consent
from .cppt_isian_awal import header_cppt
from .igd_assessment_workflow import WorkflowConflict, WorkflowValidation, get_visit
from .poli_rbac import CLOSED_VISIT_STATUSES, DPJP, resolve_role

DOKTER = ('DOKTER_UMUM', 'DOKTER_SPESIALIS')
JENIS = {'persetujuan': False, 'penolakan': True}
#: Pernyataan per keputusan (kunci ``penolakan``); dipakai formulir layar dan cetak kosong.
PERNYATAAN = {
    False: ('Saya yang bertanda tangan di bawah ini, setelah mendapat penjelasan mengenai tujuan, '
            'risiko, komplikasi, dan alternatif tindakan di atas serta diberi kesempatan bertanya, '
            'menyatakan SETUJU dilakukan tindakan tersebut. Persetujuan dapat ditarik sebelum '
            'tindakan dimulai.'),
    True: ('Saya yang bertanda tangan di bawah ini, setelah mendapat penjelasan mengenai tindakan '
           'di atas beserta akibat bila tindakan tidak dilakukan, menyatakan MENOLAK tindakan '
           'tersebut.'),
}
#: Penjelasan yang dibacakan: (isian, label, wajib terisi sebelum ditandatangani).
PENJELASAN = (('tujuan', 'Tujuan', True), ('risiko', 'Risiko', True),
              ('komplikasi', 'Komplikasi', False), ('alternatif', 'Alternatif tindakan', False))
BATAS_PENJELASAN = 5000
BACA_ULANG = ('Nama tindakan atau pernyataan di halaman ini tidak cocok lagi. Bacakan ulang isinya, '
              'lalu tandatangani kembali.')


def boleh_mencatat(actor, visit):
    """True bila akun ini dokter DPJP episode; status kunjungan diperiksa saat mencatat."""
    profesi = getattr(getattr(actor, 'profile', None), 'profesi', None)
    return profesi in DOKTER and resolve_role(actor, visit) == DPJP


def _teks(data, nama, batas):
    nilai = data.get(nama)
    return nilai.strip()[:batas] if isinstance(nilai, str) else ''


def sidik(master, penolakan):
    """Sidik nama tindakan dan pernyataan yang tampil; penjelasannya dikirim utuh oleh formulir."""
    return hashlib.sha256(f'{master.nama}\n{PERNYATAAN[penolakan]}'.encode()).hexdigest()


def identitas(visit):
    """Identitas pasien dan penjamin seperti tercetak; dibekukan pada keputusan yang disimpan."""
    pasien = visit.pasien
    lahir = pasien.tanggal_lahir
    return {
        'nama': pasien.nama_lengkap, 'no_rm': pasien.no_rm,
        'tanggal_lahir': lahir.strftime('%d/%m/%Y') if lahir else '',
        'alamat': pasien.alamat or '', 'penjamin': visit.get_penjamin_display(),
        'no_kunjungan': visit.no_kunjungan,
    }


def _penjelasan(data, galat):
    """Teks penjelasan seperti tampil di layar; terlalu panjang ditolak, tidak dipotong."""
    hasil = {}
    for nama, label, wajib in PENJELASAN:
        nilai = data.get(nama)
        hasil[nama] = nilai.replace('\r\n', '\n').strip() if isinstance(nilai, str) else ''
        if wajib and not hasil[nama]:
            galat[nama] = [f'{label} wajib diisi sebelum ditandatangani.']
        elif len(hasil[nama]) > BATAS_PENJELASAN:
            galat[nama] = [f'{label} paling banyak {BATAS_PENJELASAN} karakter.']
    return hasil


def _isian(data):
    """``(isian, penjelasan, {penanda: (byte, sha)})`` tervalidasi; tidak menulis apa pun."""
    tanda, galat = ttd_consent.siapkan_dengan_dokter(data)
    jenis = data.get('jenis')
    if jenis not in JENIS:
        galat['jenis'] = ['Pilih persetujuan atau penolakan.']
    penjelasan = _penjelasan(data, galat)
    isian = {
        'penolakan': JENIS.get(jenis, False),
        'pemberi': _teks(data, 'pemberi', 150),
        'hubungan': _teks(data, 'hubungan', 50),
        'saksi': _teks(data, 'saksi', 150),
        'alasan_penolakan': _teks(data, 'alasan_penolakan', 500) if JENIS.get(jenis) else '',
    }
    if not isian['pemberi']:
        galat['pemberi'] = ['Nama pasien atau wali yang menandatangani wajib diisi.']
    if not set(tanda) & set(ttd_consent.PENANDA_UTAMA):
        galat.setdefault('ttd_pasien_wali', ['Tanda tangan pasien atau wali wajib diisi.'])
    if 'DOKTER' not in tanda:
        galat.setdefault('ttd_dokter', ['Tanda tangan dokter wajib diisi.'])
    if 'WALI' not in tanda:
        isian['hubungan'] = ''
    elif not isian['hubungan']:
        galat['hubungan'] = ['Hubungan wali dengan pasien wajib diisi.']
    if 'SAKSI' in tanda and not isian['saksi']:
        galat['saksi'] = ['Nama saksi wajib diisi bila saksi menandatangani.']
    if galat:
        raise WorkflowValidation(galat)
    return isian, penjelasan, tanda


def _sama(rekam, isian, penjelasan, tanda):
    """Kiriman yang sama persis dengan catatan terakhir (tombol ditekan dua kali)."""
    return (rekam is not None and all(getattr(rekam, k) == v for k, v in isian.items())
            and all(rekam.isi.get(k) == v for k, v in penjelasan.items())
            and {t.penanda: t.sha256 for t in rekam.ttd.all()}
            == {penanda: sha for penanda, (_raw, sha) in tanda.items()})


@transaction.atomic
def catat(visit, actor, data):
    """Simpan satu keputusan bertanda tangan atas tindakan ``data['master_kode']``."""
    visit, workflow = get_visit(visit.pk, actor, write=True, lock=True, service_line='RAJAL_BEDAH')
    if not boleh_mencatat(actor, visit):
        raise PermissionDenied('Persetujuan tindakan dicatat oleh dokter DPJP episode.')
    if visit.status in CLOSED_VISIT_STATUSES or (workflow and workflow.status == 'FINAL'):
        raise WorkflowConflict('Kunjungan sudah ditutup atau final; persetujuan tidak dapat dicatat.')
    master = TindakanPoliMaster.objects.filter(
        kode=data.get('master_kode'), aktif=True, tanpa_tindakan=False).first()
    if master is None:
        raise WorkflowValidation({'master_kode': ['Pilih tindakan dari Master Tindakan Poli.']})
    isian, penjelasan, tanda = _isian(data)
    if data.get('sidik') != sidik(master, isian['penolakan']):
        raise WorkflowConflict(BACA_ULANG)
    terakhir = ConsentTindakanPoli.objects.filter(kunjungan=visit, master=master).last()
    if _sama(terakhir, isian, penjelasan, tanda):
        return terakhir
    rekam = ConsentTindakanPoli.objects.create(
        kunjungan=visit, master=master, dicatat_oleh=actor,
        pemberi_info=header_cppt(actor, visit)['nama'][:150],
        isi={'tindakan': master.nama, **penjelasan, 'pernyataan': PERNYATAAN[isian['penolakan']],
             'identitas': identitas(visit)},
        **isian)
    ttd_consent.terapkan(rekam, actor, tanda)
    AuditLog.objects.create(
        user=actor, aksi='CREATE', model_name='ConsentTindakanPoli',
        object_repr=f'{master.nama} ({visit.no_kunjungan})',
        detail=f'{"Penolakan" if rekam.penolakan else "Persetujuan"}; tanda tangan '
               f'{", ".join(sorted(tanda))}')
    return rekam
