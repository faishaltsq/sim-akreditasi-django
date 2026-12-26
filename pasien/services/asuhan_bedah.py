"""Asuhan Poli Bedah: usulan SDKI-SLKI-SIKI, kalimat PES IDNT, master, dan isian lama.

Fungsi di sini hanya membaca; tidak menyimpan apa pun. Asuhan kini dicatat di
Langkah 8 (``asuhan_ppa``); isian asuhan di draf Langkah 9 hanya dibaca.
"""
#: Isian asuhan draf Langkah 9 versi lama: tidak lagi menerima nilai baru.
ISIAN_ASUHAN_LAMA = ('asuhan_keperawatan', 'asuhan_gizi', 'asuhan_farmasi', 'sumber_isian')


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
