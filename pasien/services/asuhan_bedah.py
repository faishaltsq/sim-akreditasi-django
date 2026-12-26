"""Asuhan terstruktur Langkah 9 Poli Bedah: usulan SDKI-SLKI-SIKI, kalimat PES IDNT, dan validasi.

Fungsi di sini hanya membaca master; tidak menyimpan apa pun. ``validasi`` dipanggil
``validate_bedah_rules`` untuk Langkah 9 dan ``terapkan_pes`` oleh jalur simpan.
"""
SUMBER_PILIHAN = ('MANUAL', 'MASTER', 'AI')

#: Isian yang sumbernya dicatat di ``sumber_isian``: nama isian -> kelompok induknya.
ISIAN_BERSUMBER = {
    'sdki_kode': 'asuhan_keperawatan',
    'slki_kode': 'asuhan_keperawatan',
    'siki_kode': 'asuhan_keperawatan',
    'idnt_kode': 'asuhan_gizi',
    'drp_masalah': 'asuhan_farmasi',
    'drp_penyebab': 'asuhan_farmasi',
}


def _pemilik():
    from pasien.services.poli_rbac import DPJP, FARMASI, GIZI, PERAWAT
    return {
        'sdki_kode': frozenset({PERAWAT, DPJP}), 'slki_kode': frozenset({PERAWAT, DPJP}),
        'siki_kode': frozenset({PERAWAT, DPJP}), 'idnt_kode': frozenset({GIZI, DPJP}),
        'drp_masalah': frozenset({FARMASI, DPJP}), 'drp_penyebab': frozenset({FARMASI, DPJP}),
    }


def periksa_pemilik_sumber(peran, tersimpan, payload):
    """Tolak perubahan entri ``sumber_isian`` milik profesi lain (entri tak berubah lolos)."""
    from django.core.exceptions import PermissionDenied

    from pasien.services.poli_rbac import peran_pesan

    lama = (tersimpan or {}).get('sumber_isian') or {}
    baru = payload.get('sumber_isian')
    if not isinstance(baru, dict):
        return
    pemilik = _pemilik()
    for nama, nilai in baru.items():
        if (nilai or None) == (lama.get(nama) or None):
            continue
        boleh = pemilik.get(nama)
        if boleh is not None and peran not in boleh:
            raise PermissionDenied(
                f'Sumber isian {nama} hanya dapat diubah {peran_pesan(boleh)}.')


def gabung_sumber(tersimpan, payload, isi_baru):
    """Gabungkan ``sumber_isian`` per entri: entri yang tidak dikirim dipertahankan."""
    if 'sumber_isian' not in payload:
        return isi_baru
    if not isinstance(payload['sumber_isian'], dict):
        # None atau '' berarti tanpa perubahan: kamus tersimpan dipertahankan.
        lama = (tersimpan or {}).get('sumber_isian')
        return {**isi_baru, 'sumber_isian': dict(lama)} if lama else isi_baru
    gabungan = dict((tersimpan or {}).get('sumber_isian') or {})
    for nama, nilai in payload['sumber_isian'].items():
        if nilai in (None, ''):
            gabungan.pop(nama, None)
        else:
            gabungan[nama] = nilai
    hasil = {**isi_baru, 'sumber_isian': gabungan}
    if not gabungan:
        hasil.pop('sumber_isian')
    return hasil


def _terisi(nilai):
    return nilai not in (None, '', [], {})


def usulan_3s(sdki_kode):
    """Usulan SLKI/SIKI untuk satu kode SDKI, terurut ``prioritas`` pemetaan."""
    from klinis.models import Pemetaan3S, SdkiDiagnosis

    sdki = SdkiDiagnosis.objects.filter(kode=sdki_kode).first()
    if sdki is None:
        return {'sdki': None, 'slki': [], 'siki': []}
    baris = list(Pemetaan3S.objects.filter(sdki=sdki)
                 .select_related('slki', 'siki').order_by('prioritas', 'pk'))
    return {
        'sdki': {'kode': sdki.kode, 'nama': sdki.nama},
        'slki': [{'kode': b.slki.kode, 'nama': b.slki.nama, 'prioritas': b.prioritas}
                 for b in baris],
        'siki': [{'kode': b.siki.kode, 'nama': b.siki.nama, 'prioritas': b.prioritas}
                 for b in baris],
    }


def pernyataan_pes(problem, etiologi, tanda_gejala):
    """Kalimat PES IDNT; bagian kosong memunculkan ``ValueError``."""
    bagian = [(teks or '').strip() for teks in (problem, etiologi, tanda_gejala)]
    if not all(bagian):
        raise ValueError('Problem, etiologi, dan tanda/gejala wajib diisi untuk pernyataan PES.')
    return f'{bagian[0]} berkaitan dengan {bagian[1]} ditandai dengan {bagian[2]}'


def _label_idnt(kode):
    from klinis.models import MasterIdnt

    label = MasterIdnt.objects.filter(kode=kode, aktif=True).values_list('label', flat=True).first()
    return label or kode


def terapkan_pes(isi_langkah):
    """Salinan isi Langkah 9 dengan ``idnt_pes`` dihitung server (kiriman klien dibuang)."""
    gizi = dict(isi_langkah.get('asuhan_gizi') or {})
    if 'asuhan_gizi' not in isi_langkah:
        return isi_langkah
    gizi.pop('idnt_pes', None)
    if all(_terisi(gizi.get(n)) for n in ('idnt_kode', 'idnt_etiologi', 'idnt_tanda_gejala')):
        gizi['idnt_pes'] = pernyataan_pes(
            _label_idnt(gizi['idnt_kode']), gizi['idnt_etiologi'], gizi['idnt_tanda_gejala'])
    return {**isi_langkah, 'asuhan_gizi': gizi}


def validasi(values, tersimpan=None):
    """Galat Langkah 9 asuhan terstruktur: ``{field: [pesan]}`` (kosong bila sah).

    ``tersimpan`` adalah isi Langkah 9 sebelum penyimpanan ini. Aturan keanggotaan master
    dan aturan sumber hanya berlaku untuk nilai dan entri sumber yang berubah; nilai
    lama dibiarkan (grandfathered) supaya perubahan master atau konfigurasi AI tidak
    memblokir profesi lain. Aturan bentuk berlaku pada hasil gabungan.
    """
    from klinis.models import (
        MasterDrp, MasterIdnt, SdkiDiagnosis, SikiIntervensi, SlkiLuaran,
    )
    from klinis.services.ai_poli import ai_poli_aktif

    errors = {}
    kelompok = {nama: values.get(nama) or {} for nama in
                ('asuhan_keperawatan', 'asuhan_gizi', 'asuhan_farmasi')}
    sumber = values.get('sumber_isian') or {}
    lama = tersimpan or {}
    sumber_lama = lama.get('sumber_isian') or {}
    #: Isian yang divalidasi terhadap master berisi -> True bila master dipakai.
    memakai_master = {}

    def galat(nama, pesan):
        errors.setdefault(nama, []).append(pesan)

    def periksa(nama, daftar_kode, kosong_boleh_bebas, label_master):
        """Cek satu isian; kembalikan True bila master berisi (kode wajib ada)."""
        kode = kelompok[ISIAN_BERSUMBER[nama]].get(nama)
        if not _terisi(kode):
            return
        master_berisi = daftar_kode.exists()
        memakai_master[nama] = master_berisi
        if kode == (lama.get(ISIAN_BERSUMBER[nama]) or {}).get(nama):
            return
        if master_berisi:
            if not daftar_kode.filter(kode=kode).exists():
                galat(nama, f'Kode tidak ada di master {label_master}.')
        elif not kosong_boleh_bebas:
            galat(nama, f'Kode tidak ada di master {label_master}.')

    periksa('sdki_kode', SdkiDiagnosis.objects.all(), False, 'SDKI')
    periksa('slki_kode', SlkiLuaran.objects.all(), False, 'SLKI')
    periksa('siki_kode', SikiIntervensi.objects.all(), False, 'SIKI')
    periksa('idnt_kode', MasterIdnt.objects.filter(aktif=True), True, 'IDNT')
    periksa('drp_masalah', MasterDrp.objects.filter(jenis='MASALAH', aktif=True), True,
            'masalah DRP')
    periksa('drp_penyebab', MasterDrp.objects.filter(jenis='PENYEBAB', aktif=True), True,
            'penyebab DRP')

    gizi = kelompok['asuhan_gizi']
    if _terisi(gizi.get('idnt_kode')):
        for nama, label in (('idnt_etiologi', 'Etiologi'), ('idnt_tanda_gejala', 'Tanda dan gejala')):
            if not _terisi(gizi.get(nama)):
                galat(nama, f'{label} wajib diisi bila diagnosis gizi dipilih.')

    for nama, asal in sumber.items():
        if nama not in ISIAN_BERSUMBER:
            continue
        if not _terisi(kelompok[ISIAN_BERSUMBER[nama]].get(nama)):
            galat('sumber_isian', f'Sumber untuk {nama} ditolak: isian belum diisi.')
        elif asal == sumber_lama.get(nama):
            continue
        elif asal == 'AI' and not ai_poli_aktif():
            galat('sumber_isian', 'Bantuan AI belum diaktifkan administrator; pilih Manual atau Master.')
        elif asal == 'MASTER' and memakai_master.get(nama) is False:
            galat('sumber_isian',
                  f'Master untuk {nama} masih kosong; isian hanya dapat bersumber Manual.')
    return errors


#: Jenis daftar master yang dapat dicari panel.
JENIS_MASTER = ('sdki', 'slki', 'siki', 'idnt', 'drp_masalah', 'drp_penyebab')
BATAS_MASTER = 15


#: Master 3S: kolom nama bernama ``nama`` dan tanpa penanda verifikasi.
_MODEL_3S = ('sdki', 'slki', 'siki')


def _master_qs(jenis):
    from klinis.models import MasterDrp, MasterIdnt, SdkiDiagnosis, SikiIntervensi, SlkiLuaran

    if jenis in _MODEL_3S:
        return {'sdki': SdkiDiagnosis, 'slki': SlkiLuaran, 'siki': SikiIntervensi}[jenis].objects.all()
    if jenis == 'idnt':
        return MasterIdnt.objects.filter(aktif=True)
    return MasterDrp.objects.filter(
        aktif=True, jenis='MASALAH' if jenis == 'drp_masalah' else 'PENYEBAB')


def master_kosong(jenis):
    """True bila master jenis itu belum punya baris aktif (panel jatuh ke isian manual)."""
    return not _master_qs(jenis).exists()


def cari_master(jenis, q=''):
    """``(baris, master_kosong)`` untuk pencarian panel; maksimal ``BATAS_MASTER`` baris aktif."""
    from django.db.models import Q

    if jenis not in JENIS_MASTER:
        raise ValueError('Jenis master tidak dikenal.')
    qs = _master_qs(jenis)
    kosong = master_kosong(jenis)
    q = (q or '').strip()
    if q:
        qs = qs.filter(Q(kode__icontains=q) | Q(**{'nama__icontains' if jenis in _MODEL_3S
                                                   else 'label__icontains': q}))
    baris = [{'kode': b.kode, 'label': b.nama if jenis in _MODEL_3S else b.label,
              'perlu_verifikasi': False if jenis in _MODEL_3S else b.perlu_verifikasi}
             for b in qs.order_by('kode')[:BATAS_MASTER]]
    return baris, kosong


def _nama(model, kode, atribut):
    if not _terisi(kode):
        return None
    nama = model.objects.filter(kode=kode).values_list(atribut, flat=True).first()
    return {'kode': kode, 'nama': nama or ''}


def ringkasan(isi_langkah):
    """Isian asuhan Langkah 9 dengan nama dari master, untuk layar baca-saja dan cetak.

    Nama kosong berarti kode tidak ditemukan di master (mis. teks bebas saat master kosong).
    """
    from klinis.models import (
        MasterDrp, MasterIdnt, SdkiDiagnosis, SikiIntervensi, SlkiLuaran,
    )

    kep = isi_langkah.get('asuhan_keperawatan') or {}
    gizi = isi_langkah.get('asuhan_gizi') or {}
    far = isi_langkah.get('asuhan_farmasi') or {}

    def drp(jenis, kode):
        if not _terisi(kode):
            return None
        baris = MasterDrp.objects.filter(jenis=jenis, kode=kode).first()
        return {'kode': kode, 'nama': baris.label if baris else '',
                'perlu_verifikasi': bool(baris and baris.perlu_verifikasi)}

    return {
        'keperawatan': {
            'sdki': _nama(SdkiDiagnosis, kep.get('sdki_kode'), 'nama'),
            'slki': _nama(SlkiLuaran, kep.get('slki_kode'), 'nama'),
            'siki': _nama(SikiIntervensi, kep.get('siki_kode'), 'nama'),
        },
        'gizi': {
            'idnt': _nama(MasterIdnt, gizi.get('idnt_kode'), 'label'),
            'etiologi': gizi.get('idnt_etiologi') or '',
            'tanda_gejala': gizi.get('idnt_tanda_gejala') or '',
            'pes': gizi.get('idnt_pes') or '',
        },
        'farmasi': {
            'masalah': drp('MASALAH', far.get('drp_masalah')),
            'penyebab': drp('PENYEBAB', far.get('drp_penyebab')),
            'catatan': far.get('drp_catatan') or '',
        },
        'sumber': dict(isi_langkah.get('sumber_isian') or {}),
    }


TIDAK_DICATAT = 'Tidak dicatat'


def hambatan_pasien(visit, workflow):
    """Ringkasan baca-saja hambatan edukasi (KE 2) dari pengkajian awal.

    Bahasa, pendengaran, dan penglihatan dari draf Langkah 5; tingkat pendidikan dan
    catatan hambatan dari data pasien dan kunjungan.
    """
    from pasien.schemas_bedah import LABELS

    pasien = visit.pasien
    awal = ((getattr(workflow, 'draft_payload', None) or {}).get('5')) or {}
    catatan = [(teks or '').strip() for teks in (visit.hambatan_komunikasi, visit.hambatan_edukasi)]
    nilai = (
        *((butir, LABELS[nama].get(awal.get(nama), '')) for butir, nama in (
            ('Bahasa', 'bahasa_edukasi'), ('Pendengaran', 'pendengaran_edukasi'),
            ('Penglihatan', 'penglihatan_edukasi'))),
        ('Tingkat pendidikan',
         pasien.get_pendidikan_terakhir_display() if pasien.pendidikan_terakhir else ''),
        ('Hambatan komunikasi dan edukasi', '; '.join(dict.fromkeys(filter(None, catatan)))),
    )
    return [{'butir': butir, 'nilai': (isi or '').strip() or TIDAK_DICATAT} for butir, isi in nilai]
