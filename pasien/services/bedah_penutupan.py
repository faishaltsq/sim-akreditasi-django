"""Penutupan episode Poli Bedah (Langkah 10): yang masih kurang, di mana, dan data layarnya."""
from django.core.exceptions import PermissionDenied
from django.db import transaction

from pasien import schemas_bedah as _sb
from pasien.models import POLIKLINIK_CHOICES, Bed, IgdAssessmentWorkflow
from pasien.services import asuhan_ppa, poli_bedah_alur
from pasien.services.igd_actions import digest
from pasien.services.igd_finalization import missing_rajal_sections
from pasien.services.poli_completeness import data_wajib_kurang_rinci
from pasien.workflow_schemas import RAJAL_BEDAH_STEPS

#: Langkah 4 (triase) menjadi sumber tombol "Ambil TTV terakhir".
TTV_DARI_LANGKAH_4 = {f'ttv_{n}': f'ttv_pulang_{n}'
                      for n in ('sistole', 'diastole', 'nadi', 'rr', 'suhu', 'spo2')}
_JENIS_SIKI = {'OBSERVASI': 'Observasi', 'TERAPEUTIK': 'Terapeutik', 'EDUKASI': 'Edukasi',
               'KOLABORASI': 'Kolaborasi'}
_EKSPEKTASI = {'MENINGKAT': 'Meningkat', 'MENURUN': 'Menurun', 'MEMBAIK': 'Membaik'}


def butir(langkah, isian, pesan, ekor=None):
    """Satu hal yang menahan penutupan: kalimat dan tautan yang membuka langkah dan lapisnya."""
    if isian is None and ekor is None:
        # Langkah yang masih kosong seluruhnya tidak menunjuk satu lapis.
        return {'langkah': langkah, 'lapis': None, 'url': f'?step={langkah}',
                'teks': f'Langkah {langkah}: {pesan}'}
    lapis = next((f.layer for f in RAJAL_BEDAH_STEPS[langkah].fields if f.name == isian), 1)
    if ekor is None:
        ekor = f'#poli-field-{isian}' if isian else ''
    return {'langkah': langkah, 'lapis': lapis, 'url': f'?step={langkah}&lapis={"123"[:lapis]}{ekor}',
            'teks': f'Langkah {langkah}, Lapis {lapis}: {pesan}'}


def _draf(workflow, nomor):
    return ((workflow.draft_payload if workflow else None) or {}).get(str(nomor)) or {}


def cppt_menunggu_verifikasi(visit):
    """Catatan CPPT bertanda tangan yang belum diverifikasi DPJP (termasuk yang baru dikoreksi)."""
    return visit.cppt.filter(status='SIGNED', verifikasi_dpjp=False).order_by('tanggal', 'pk')


def dpjp_dapat_verifikasi(visit):
    """True bila DPJP aktif episode memegang mandat verifikasi CPPT yang berlaku.

    ``verification_authority`` mengunci baris, sedangkan layar penutupan memanggil ini juga saat
    hanya dibaca, jadi pemeriksaannya berjalan dalam transaksinya sendiri.
    """
    from .poli_rbac import active_dpjp_assignments
    from .professional_cppt import verification_authority

    penugasan = active_dpjp_assignments(visit).first()
    if penugasan is None:
        return False
    try:
        with transaction.atomic():
            verification_authority(penugasan.doctor, visit, None)
    except PermissionDenied:
        return False
    return True


def peringatan_cppt(visit):
    """Catatan belum diverifikasi yang tidak menahan penutupan karena DPJP tidak dapat memverifikasi."""
    from .poli_rbac import active_dpjp_assignments

    jumlah = cppt_menunggu_verifikasi(visit).count()
    if not jumlah or dpjp_dapat_verifikasi(visit):
        return []
    if not active_dpjp_assignments(visit).exists():
        return [f'{jumlah} catatan CPPT belum diverifikasi DPJP.']
    return [f'{jumlah} catatan CPPT belum diverifikasi: akun DPJP episode ini belum memiliki mandat '
            'verifikasi CPPT. Penutupan tidak ditahan, dan catatan itu tercetak dengan tanda belum '
            'diverifikasi.']


def peringatan_draf_cppt(visit):
    """Draf CPPT tidak menahan penutupan, tetapi sesudah final tidak dapat ditandatangani lagi."""
    penulis = list(visit.cppt.filter(status='DRAFT').order_by('pk').values_list('nama_ppa', flat=True))
    if not penulis:
        return ''
    return (f'{len(penulis)} catatan CPPT masih berupa draf (penulis: '
            f'{", ".join(dict.fromkeys(penulis))}). Sesudah finalisasi draf tidak dapat '
            'ditandatangani dan tidak tercetak pada rekam medis.')


def _butir_cppt(note):
    """Verifikasi hanya bisa dilakukan sebelum FINAL, jadi catatan menunggu menahan penutupan."""
    return {'langkah': 9, 'lapis': 2, 'url': f'?step=9&lapis=12#cppt-note-{note.pk}',
            'teks': f'Langkah 9, Lapis 2: CPPT {note.get_profesi_display()} oleh {note.nama_ppa} '
                    'menunggu verifikasi DPJP'}


def kurang_penutupan(visit, workflow):
    """Semua yang menahan penutupan selain tanda tangan, berurut langkah."""
    workflow = workflow or IgdAssessmentWorkflow(kunjungan=visit, service_line='RAJAL_BEDAH')
    hasil, sudah = [], set()
    for langkah, isian, label in data_wajib_kurang_rinci(workflow):
        sudah.add((langkah, isian))
        hasil.append(butir(langkah, isian, f'{label} belum diisi'))
    for kunci in missing_rajal_sections(workflow):
        langkah = int(kunci.removeprefix('step_'))
        if not any(item['langkah'] == langkah for item in hasil):
            hasil.append(butir(langkah, None, 'belum ada isian'))
    for langkah, isian, pesan in poli_bedah_alur.galat_final_rinci(
            visit, workflow, _draf(workflow, 10)):
        if (langkah, isian) not in sudah:
            # Satu-satunya galat tanpa isian: booking operasi yang belum punya jadwal.
            hasil.append(butir(langkah, isian, pesan,
                               None if isian else '&kategori=operasi#poli-kategori-operasi'))
    # Ditahan hanya bila verifikasinya memang bisa dilakukan; selain itu cukup diperingatkan.
    menunggu = cppt_menunggu_verifikasi(visit)
    if menunggu and dpjp_dapat_verifikasi(visit):
        hasil += [_butir_cppt(note) for note in menunggu]
    return sorted(hasil, key=lambda item: item['langkah'])


def peringatan_disposisi(workflow):
    """Isian disposisi yang tidak lagi cocok; dihitung ulang tiap halaman dimuat (B-R6)."""
    nilai = _draf(workflow, 10)
    if not nilai.get('disposisi_bedah'):
        return []
    galat = poli_bedah_alur.galat_langkah10(nilai, workflow.draft_payload)
    return [f'Disposisi perlu ditinjau DPJP: {teks}'
            for nama, pesan in galat.items() if nama.startswith('disposisi') for teks in pesan]


def aturan_disposisi(workflow):
    """Disposisi yang sesuai Langkah 8 dan 9, dengan dan tanpa kondisi memburuk, beserta sebabnya."""
    klasifikasi = _draf(workflow, 8).get('klasifikasi_urgensi_bedah') or None
    rencana = _draf(workflow, 9).get('rencana_tindak_lanjut_bedah') or None
    label = _sb.LABELS
    if rencana:
        nama = label['rencana_tindak_lanjut_bedah'].get(rencana, rencana)
        sebab = f'Tidak sesuai dengan rencana tindak lanjut di Langkah 9 ({nama}).'
    elif klasifikasi:
        nama = label['klasifikasi_urgensi_bedah'].get(klasifikasi, klasifikasi)
        sebab = f'Tidak sesuai dengan klasifikasi di Langkah 8 ({nama}).'
    else:
        sebab = 'Klasifikasi di Langkah 8 dan rencana tindak lanjut di Langkah 9 belum dipilih.'
    return {
        'boleh': sorted(poli_bedah_alur.disposisi_diizinkan(klasifikasi, rencana, None)),
        'boleh_memburuk': sorted(poli_bedah_alur.disposisi_diizinkan(
            klasifikasi, rencana, _sb.KONDISI_MEMBURUK)),
        'sebab': sebab,
    }


def ttv_langkah4(workflow):
    nilai = _draf(workflow, 4)
    return {tujuan: nilai[asal] for asal, tujuan in TTV_DARI_LANGKAH_4.items()
            if nilai.get(asal) not in (None, '')}


def bed_tersedia():
    """``[(pk, label)]`` tempat tidur rawat inap yang bisa dipilih sekarang."""
    beds = (Bed.objects.filter(status='TERSEDIA', ruangan__jenis__in=('RANAP', 'ICU'),
                               ruangan__unit_kerja__isnull=False)
            .select_related('ruangan').order_by('ruangan__nama', 'kode_bed'))
    return [(bed.pk, f'{bed.ruangan.label}, bed {bed.kode_bed}') for bed in beds]


def penanda_asuhan(visit):
    """Sidik catatan asuhan yang tampil di layar; berubah bila satu catatan berubah."""
    return digest(asuhan_ppa.salinan(visit))


def asuhan_keperawatan_aktif(visit, workflow):
    """Diagnosis keperawatan yang belum teratasi beserta luaran dan tindakannya."""
    return [b for b in asuhan_ppa.untuk_layar(visit, workflow)['PERAWAT']
            if b['status'] != 'TERATASI']


def baris_asuhan(visit, workflow):
    """``[(SDKI|SLKI|SIKI, teks)]`` untuk lembar serah terima rawat inap dan operasi."""
    hasil = []
    for catatan in asuhan_keperawatan_aktif(visit, workflow):
        isi = catatan['isi']
        luaran = ' '.join(filter(None, (isi.get('slki_kode'), isi.get('slki_nama'))))
        luaran = '; '.join(filter(None, (
            luaran, _EKSPEKTASI.get(isi.get('ekspektasi')), isi.get('kriteria'),
            f"target {isi['target_waktu']}" if isi.get('target_waktu') else '')))
        tindakan = '; '.join(
            ' '.join(filter(None, (_JENIS_SIKI.get(s.get('jenis')), s.get('kode'), s.get('nama'))))
            for s in isi.get('siki') or [])
        hasil += [('SDKI', f"{catatan['kode']} {catatan['nama']}".strip()),
                  ('SLKI', luaran or '-'), ('SIKI', tindakan or '-')]
    return hasil


def konteks_panel(visit, workflow):
    """Data panel "Penutupan episode", yang tampil bagi DPJP di setiap langkah."""
    return {
        'disposisi': _draf(workflow, 10).get('disposisi_bedah') or '',
        'beds': bed_tersedia(),
        'usulan_menunggu': visit.usulan_penunjang.filter(status='MENUNGGU').count(),
        'penanda_asuhan': penanda_asuhan(visit),
        'asuhan': baris_asuhan(visit, workflow),
        'draf_cppt': peringatan_draf_cppt(visit),
    }


def konteks_langkah10(visit, workflow):
    """Data tambahan layar Langkah 10: yang kurang, peringatan, TTV, dan aturan disposisi."""
    final = bool(workflow and workflow.status == 'FINAL')
    nilai = _draf(workflow, 10)
    aturan = aturan_disposisi(workflow)
    disposisi = nilai.get('disposisi_bedah') or ''
    memburuk = nilai.get('kondisi_akhir_bedah') == _sb.KONDISI_MEMBURUK
    boleh = aturan['boleh_memburuk' if memburuk else 'boleh']
    sesuai = '; '.join(_sb.LABELS['disposisi_bedah'][k]
                       for k in _sb.CHOICES['disposisi_bedah'] if k in boleh)
    sebab = f"{aturan['sebab']} Yang sesuai: {sesuai}." if sesuai else aturan['sebab']
    draf = '' if final else peringatan_draf_cppt(visit)
    return {
        'kurang': [] if final else kurang_penutupan(visit, workflow),
        'peringatan': [] if final else (peringatan_disposisi(workflow) + peringatan_cppt(visit)
                                        + ([draf] if draf else [])),
        'ttv4': ttv_langkah4(workflow),
        'aturan': aturan,
        'sebab': sebab if disposisi and disposisi not in boleh else '',
        'boleh': boleh,
        'tinjau_pulang': memburuk and disposisi == 'PULANG',
        'cabang': _sb.LABELS['disposisi_bedah'].get(disposisi, disposisi),
        'cabang_poli': dict(POLIKLINIK_CHOICES).get(nilai.get('disposisi_poli'), ''),
    }
