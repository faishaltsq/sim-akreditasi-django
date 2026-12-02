"""Data dan validator Lapis 2 Jenis Tindakan Poli Jantung.

Modul murni Python tanpa impor Django. Seluruh teks antarmuka memakai
bahasa Indonesia.
"""

KATEGORI = (
    ('INVASIF', 'Tindakan Invasif'),
    ('NON_INVASIF', 'Tindakan Non-Invasif'),
    ('RESEP', 'Pemberian Resep (Farmakologis)'),
    ('NON_FARMAKOLOGIS', 'Non-Farmakologis'),
)

SUBJENIS = {
    'INVASIF': (
        ('DIAGNOSTIK_INVASIF', 'Diagnostik Invasif'),
        ('PCI', 'Intervensi Koroner Perkutan (PCI)'),
        ('EP_PACU', 'Elektrofisiologi & Pacu Jantung'),
        ('PERIKARDIAL_VASKULAR', 'Tindakan Perikardial / Vaskular'),
    ),
    'NON_INVASIF': (
        ('EKG_MONITORING', 'Elektrokardiografi & Monitoring'),
        ('IMAGING', 'Pencitraan Kardiovaskular (Imaging)'),
        ('UJI_LATIH', 'Uji Latih Jantung (Stress Test)'),
        ('VASKULAR_NONINVASIF', 'Pemeriksaan Vaskular Non-Invasif'),
    ),
    'RESEP': (
        ('TERAPI_KRONIS', 'Terapi Kardiovaskular Rutin/Kronis'),
        ('ANTITROMBOTIK', 'Terapi Antitrombotik & Antikoagulan'),
        ('GAGAL_JANTUNG_ARITMIA', 'Terapi Gagal Jantung & Aritmia'),
        ('EMERGENSI', 'Terapi Emergensi / Loading Dose'),
    ),
    'NON_FARMAKOLOGIS': (
        ('EDUKASI_GAYA_HIDUP', 'Edukasi & Modifikasi Gaya Hidup'),
        ('REHABILITASI', 'Rehabilitasi Kardiovaskular Fase I/II'),
        ('KONSELING_NUTRISI', 'Konseling Nutrisi & Manajemen Cairan'),
        ('RUJUKAN', 'Rujukan & Tindak Lanjut Klinis'),
    ),
}

PELAKSANA = (
    ('DOKTER', 'Dokter'),
    ('PERAWAT', 'Perawat'),
    ('NAKES_LAIN', 'Nakes Lain'),
)

STATUS_PELAKSANAAN = (
    ('DILAKUKAN_DI_POLI', 'Dilakukan di Poli'),
    ('DIJADWALKAN_CATH_LAB', 'Dijadwalkan ke Cath Lab'),
    ('RUJUK_RAWAT_INAP', 'Rujuk Rawat Inap'),
)

JENIS_PEMERIKSAAN = (
    ('EKG', 'EKG'),
    ('TTE', 'TTE'),
    ('TREADMILL', 'Treadmill'),
    ('HOLTER', 'Holter'),
    ('ABPM', 'ABPM'),
    ('DOPPLER', 'Doppler'),
)

STATUS_HASIL = (
    ('LANGSUNG_DIBACA', 'Langsung Dibaca'),
    ('MENUNGGU_EKSPERTISE', 'Menunggu Ekspertise'),
    ('JADWAL_ULANG', 'Jadwal Ulang'),
)

TIPE_RESEP = (
    ('RESEP_BARU', 'Resep Baru'),
    ('LANJUT_TERAPI_ITER', 'Lanjut Terapi/Iter'),
    ('PENYESUAIAN_DOSIS', 'Penyesuaian Dosis'),
    ('RESEP_CITO', 'Resep Cito'),
)

FOKUS_EDUKASI = (
    ('DIET_RENDAH_GARAM_LEMAK', 'Diet Rendah Garam/Lemak'),
    ('PEMBATASAN_CAIRAN', 'Pembatasan Cairan'),
    ('AKTIVITAS_FISIK', 'Aktivitas Fisik'),
    ('BERHENTI_MEROKOK', 'Berhenti Merokok'),
    ('PANTAU_TD_BB_MANDIRI', 'Pantau TD/BB Mandiri'),
)

EVALUASI_PEMAHAMAN = (
    ('PAHAM_MENGULANG', 'Paham & Mengulang'),
    ('EDUKASI_ULANG', 'Edukasi Ulang'),
    ('LIBATKAN_KELUARGA', 'Libatkan Keluarga'),
)


def _kolom(nama, jenis, label, wajib, pilihan=()):
    """Bangun satu definisi kolom dinamis."""
    return {
        'name': nama,
        'kind': jenis,
        'label': label,
        'required': wajib,
        'choices': tuple(pilihan),
    }


KOLOM_PER_KATEGORI = {
    'INVASIF': (
        _kolom(
            'status_pelaksanaan',
            'select',
            'Status Pelaksanaan',
            True,
            STATUS_PELAKSANAAN,
        ),
        _kolom('kode_icd9', 'icd9', 'Kode ICD-9-CM', False),
        _kolom(
            'informed_consent',
            'boolean',
            'Informed consent dilakukan',
            True,
        ),
        _kolom(
            'catatan_risiko',
            'text',
            'Catatan Risiko & Komplikasi',
            False,
        ),
    ),
    'NON_INVASIF': (
        _kolom(
            'jenis_pemeriksaan',
            'multiselect',
            'Jenis Pemeriksaan Spesifik',
            True,
            JENIS_PEMERIKSAAN,
        ),
        _kolom('status_hasil', 'select', 'Status Hasil', True, STATUS_HASIL),
        _kolom(
            'ringkasan_hasil',
            'text',
            'Ringkasan Hasil Klinis',
            False,
        ),
    ),
    'RESEP': (
        _kolom('tipe_resep', 'select', 'Tipe Resep', True, TIPE_RESEP),
    ),
    'NON_FARMAKOLOGIS': (
        _kolom(
            'fokus_edukasi',
            'multiselect',
            'Fokus Edukasi',
            False,
            FOKUS_EDUKASI,
        ),
        _kolom(
            'evaluasi_pemahaman',
            'select',
            'Evaluasi Pemahaman',
            False,
            EVALUASI_PEMAHAMAN,
        ),
    ),
}

MAKS_BARIS = 20
MAKS_PANJANG_TEKS = 2000
MAKS_PANJANG_ICD9 = 20

_LABEL_KATEGORI = dict(KATEGORI)
_PETA_SUBJENIS = {
    kategori: dict(daftar) for kategori, daftar in SUBJENIS.items()
}
_PETA_PELAKSANA = dict(PELAKSANA)


def _pemilik_subjenis(kode):
    """Kembalikan kode kategori pemilik sub-jenis, atau None."""
    for kategori, daftar in SUBJENIS.items():
        if any(item[0] == kode for item in daftar):
            return kategori
    return None


def validasi_rencana_tindakan(rows, icd9_ada=None) -> tuple[list, dict]:
    """Validasi daftar rencana tindakan Lapis 2.

    Mengembalikan pasangan (baris_bersih, galat). Bila ada galat, baris_bersih
    selalu list kosong dan galat berisi kunci indeks baris serta '__all__'
    untuk galat tingkat daftar.
    """
    if not isinstance(rows, list):
        return [], {'__all__': ['Rencana tindakan harus berupa daftar.']}

    if len(rows) > MAKS_BARIS:
        return [], {'__all__': ['Rencana tindakan maksimal 20 baris.']}

    galat = {}
    baris_bersih = []

    for indeks, baris in enumerate(rows):
        galat_baris = {}

        if not isinstance(baris, dict):
            galat[indeks] = {'detail': 'Baris rencana harus berupa objek.'}
            continue

        kategori = baris.get('kategori')
        subjenis = baris.get('subjenis')
        pelaksana = baris.get('pelaksana')
        detail = baris.get('detail')
        detail_bersih = {}

        if not isinstance(kategori, str) or kategori not in _LABEL_KATEGORI:
            galat_baris['kategori'] = 'Kategori tindakan tidak dikenal.'
            kategori = None
        else:
            if (
                not isinstance(subjenis, str)
                or subjenis not in _PETA_SUBJENIS[kategori]
            ):
                if isinstance(subjenis, str):
                    pemilik = _pemilik_subjenis(subjenis)
                else:
                    pemilik = None
                if pemilik is not None and pemilik != kategori:
                    galat_baris['subjenis'] = (
                        f'Sub-jenis {subjenis} bukan bagian dari kategori '
                        f'{_LABEL_KATEGORI[kategori]}.'
                    )
                else:
                    galat_baris['subjenis'] = (
                        'Sub-jenis tindakan tidak dikenal.'
                    )

        if not isinstance(pelaksana, str) or pelaksana not in _PETA_PELAKSANA:
            galat_baris['pelaksana'] = 'Pelaksana tindakan tidak dikenal.'

        if not isinstance(detail, dict):
            galat_baris['detail'] = 'Detail tindakan harus berupa objek.'
            detail = None

        if kategori is not None and detail is not None:
            daftar_kolom = KOLOM_PER_KATEGORI[kategori]
            nama_sah = {kolom['name'] for kolom in daftar_kolom}

            for nama in detail:
                if nama not in nama_sah:
                    galat_baris[nama] = (
                        'Kolom tidak dikenal untuk kategori ini.'
                    )

            for kolom in daftar_kolom:
                nama = kolom['name']
                jenis = kolom['kind']

                if nama not in detail:
                    if kolom['required']:
                        galat_baris[nama] = 'Kolom ini wajib diisi.'
                    continue

                nilai = detail[nama]

                if jenis == 'select':
                    pilihan_sah = {kode for kode, _ in kolom['choices']}
                    if not isinstance(nilai, str) or nilai not in pilihan_sah:
                        galat_baris[nama] = 'Pilihan tidak sah.'
                    else:
                        detail_bersih[nama] = nilai

                elif jenis == 'multiselect':
                    if not isinstance(nilai, list) or not all(
                        isinstance(item, str) for item in nilai
                    ):
                        galat_baris[nama] = (
                            'Nilai harus berupa daftar pilihan.'
                        )
                        continue
                    if len(set(nilai)) != len(nilai):
                        galat_baris[nama] = 'Pilihan tidak boleh duplikat.'
                        continue
                    pilihan_sah = {kode for kode, _ in kolom['choices']}
                    if any(item not in pilihan_sah for item in nilai):
                        galat_baris[nama] = 'Ada pilihan yang tidak sah.'
                        continue
                    if not nilai:
                        if kolom['required']:
                            galat_baris[nama] = 'Pilih minimal satu.'
                        continue
                    detail_bersih[nama] = list(nilai)

                elif jenis == 'text':
                    if not isinstance(nilai, str):
                        galat_baris[nama] = 'Nilai harus berupa teks.'
                        continue
                    teks = nilai.strip()
                    if len(teks) > MAKS_PANJANG_TEKS:
                        galat_baris[nama] = 'Teks maksimal 2000 karakter.'
                        continue
                    if not teks:
                        if kolom['required']:
                            galat_baris[nama] = 'Kolom ini wajib diisi.'
                        continue
                    detail_bersih[nama] = teks

                elif jenis == 'icd9':
                    if not isinstance(nilai, str):
                        galat_baris[nama] = (
                            'Kode ICD-9-CM harus berupa teks.'
                        )
                        continue
                    kode = nilai.strip()
                    if len(kode) > MAKS_PANJANG_ICD9:
                        galat_baris[nama] = (
                            'Kode ICD-9-CM maksimal 20 karakter.'
                        )
                        continue
                    if not kode:
                        if kolom['required']:
                            galat_baris[nama] = 'Kolom ini wajib diisi.'
                        continue
                    if (
                        icd9_ada is not None
                        and callable(icd9_ada)
                        and not icd9_ada(kode)
                    ):
                        galat_baris[nama] = 'Kode ICD-9-CM tidak ditemukan.'
                        continue
                    detail_bersih[nama] = kode

                elif jenis == 'boolean':
                    if not isinstance(nilai, bool):
                        galat_baris[nama] = (
                            'Nilai harus berupa boolean (True/False).'
                        )
                        continue
                    detail_bersih[nama] = nilai

            if kategori == 'INVASIF':
                if (
                    'informed_consent' not in detail
                    or detail.get('informed_consent') is False
                ):
                    galat_baris['informed_consent'] = (
                        'Tindakan invasif wajib informed consent.'
                    )

        if galat_baris:
            galat[indeks] = galat_baris
        else:
            baris_bersih.append({
                'kategori': kategori,
                'subjenis': subjenis,
                'pelaksana': pelaksana,
                'detail': detail_bersih,
            })

    if galat:
        return [], galat
    return baris_bersih, {}


def ringkas_rencana(rows) -> list[dict]:
    """Bentuk daftar ringkas siap tampil dari baris rencana tervalidasi."""
    if not isinstance(rows, (list, tuple)):
        return []

    hasil = []
    for baris in rows:
        if not isinstance(baris, dict):
            continue

        kategori = baris.get('kategori')
        subjenis = baris.get('subjenis')
        pelaksana = baris.get('pelaksana')
        detail = baris.get('detail')
        if not isinstance(detail, dict):
            detail = {}

        if isinstance(kategori, str):
            label_kategori = _LABEL_KATEGORI.get(kategori, kategori)
            peta_subjenis = _PETA_SUBJENIS.get(kategori, {})
            daftar_kolom = KOLOM_PER_KATEGORI.get(kategori, ())
        else:
            label_kategori = str(kategori)
            peta_subjenis = {}
            daftar_kolom = ()

        if isinstance(subjenis, str):
            label_subjenis = peta_subjenis.get(subjenis, subjenis)
        else:
            label_subjenis = str(subjenis)

        if isinstance(pelaksana, str):
            label_pelaksana = _PETA_PELAKSANA.get(pelaksana, pelaksana)
        else:
            label_pelaksana = str(pelaksana)

        rincian = []
        for kolom in daftar_kolom:
            nama = kolom['name']
            if nama not in detail:
                continue
            nilai = detail[nama]
            if kolom['kind'] == 'multiselect':
                if isinstance(nilai, list):
                    peta_pilihan = dict(kolom['choices'])
                    teks = ', '.join(
                        peta_pilihan.get(item, item)
                        if isinstance(item, str)
                        else str(item)
                        for item in nilai
                    )
                else:
                    teks = str(nilai)
            elif kolom['kind'] == 'boolean':
                teks = 'Ya' if nilai else 'Tidak'
            elif kolom['kind'] == 'select':
                teks = dict(kolom['choices']).get(nilai, str(nilai))
            else:
                teks = str(nilai)
            rincian.append((kolom['label'], teks))

        hasil.append({
            'kategori': label_kategori,
            'subjenis': label_subjenis,
            'pelaksana': label_pelaksana,
            'detail': rincian,
        })

    return hasil


def skema_ui() -> dict:
    """Skema siap serialisasi JSON untuk editor Lapis 2 di peramban.

    Hanya data tampilan: validasi tetap dilakukan server oleh
    ``validasi_rencana_tindakan``.
    """
    return {
        'kategori': [
            {
                'kode': kode,
                'label': label,
                'subjenis': [{'kode': k, 'label': teks} for k, teks in SUBJENIS[kode]],
                'kolom': [
                    {
                        'name': kolom['name'],
                        'kind': kolom['kind'],
                        'label': kolom['label'],
                        'required': kolom['required'],
                        'choices': [{'kode': k, 'label': teks} for k, teks in kolom['choices']],
                    }
                    for kolom in KOLOM_PER_KATEGORI[kode]
                ],
            }
            for kode, label in KATEGORI
        ],
        'pelaksana': [{'kode': k, 'label': teks} for k, teks in PELAKSANA],
        'maks_baris': MAKS_BARIS,
    }
