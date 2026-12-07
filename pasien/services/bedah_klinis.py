"""Nilai turunan klinis Poli Bedah (dokumen v2.3, Langkah 3 sampai 6).

Fungsi murni tanpa akses basis data. Ambang yang sudah dipakai Jantung
(krisis hipertensi, hipotensi, nadi, SpO2, IMT Asia-Pasifik) dibaca dari
``pasien.models`` supaya angkanya tidak ada dua; hanya yang baru untuk Bedah
(suhu, kategori nyeri, ambang PQRST) didefinisikan di sini, di satu tempat.
Pengesahan klinis ambang ini tetap dibutuhkan sebelum produksi (G6).
"""
from pasien.models import imt_kategori, ttv_alerts
from pasien.schemas_bedah import KEHAMILAN_BATAS_RADIOLOGI, NRS_BUKA_PQRST

#: Alert suhu (dokumen Langkah 4 Lapis 1): demam/sepsis >= 38,0 atau < 36,0 °C.
SUHU_DEMAM_MIN = 38.0
SUHU_HIPOTERMIA_MAKS = 36.0


def alert_ttv(nilai):
    """Daftar alert TTV dari nilai Langkah 4: ``[{'code','label','nilai'}]``.

    Dasar (tekanan darah, nadi, SpO2) memakai ``ttv_alerts`` yang sama dengan
    Jantung; suhu ditambahkan karena dokumen Bedah menetapkan ambangnya.
    """
    alerts = ttv_alerts(
        sistole=nilai.get('ttv_sistole'), diastole=nilai.get('ttv_diastole'),
        nadi=nilai.get('ttv_nadi'), spo2=nilai.get('ttv_spo2'),
        skala_nyeri=nilai.get('ttv_skala_nyeri'),
    )
    suhu = nilai.get('ttv_suhu')
    if suhu is not None and (suhu >= SUHU_DEMAM_MIN or suhu < SUHU_HIPOTERMIA_MAKS):
        arah = 'Demam/sepsis' if suhu >= SUHU_DEMAM_MIN else 'Hipotermia'
        alerts.append({
            'code': 'SUHU_ABNORMAL',
            'label': f'{arah} (suhu {str(suhu).replace(".", ",")} °C; '
                     f'ambang ≥ 38,0 atau < 36,0)',
            'nilai': suhu,
        })
    return alerts


def kategori_imt(imt):
    """Kategori Asia-Pasifik; kode sama dengan ``schemas_bedah.CHOICES['kategori_imt']``."""
    return imt_kategori(imt)


def kategori_nyeri(skor):
    """``TIDAK_NYERI`` (0), ``RINGAN`` (1-3), ``SEDANG`` (4-6), ``BERAT`` (7-10); kosong tanpa skor."""
    if skor is None:
        return ''
    if skor <= 0:
        return 'TIDAK_NYERI'
    if skor <= 3:
        return 'RINGAN'
    if skor <= 6:
        return 'SEDANG'
    return 'BERAT'


def pqrst_terbuka(skor):
    """True bila skor NRS membuka asesmen nyeri komprehensif (PQRST)."""
    return skor is not None and skor >= NRS_BUKA_PQRST


def peringatan_kehamilan(status):
    """Peringatan pembatasan radiologi dan pilihan anestesi/antibiotik; kosong bila tak berlaku."""
    if status not in KEHAMILAN_BATAS_RADIOLOGI:
        return ''
    kondisi = 'Hamil' if status == 'HAMIL' else 'Menyusui'
    return (f'{kondisi}: batasi pemeriksaan radiologi (Rontgen/CT-Scan) dan tinjau '
            'pilihan anestesi serta antibiotik.')


def instruksi_jatuh(kategori):
    """Instruksi penanda untuk risiko jatuh tinggi; kosong untuk kategori lain."""
    if kategori != 'TINGGI':
        return ''
    return ('Pasang pita kuning risiko jatuh dan beri edukasi pencegahan jatuh, '
            'terutama pada pasien pasca-operasi.')


def alert_ttv_akhir(nilai):
    """Peringatan TTV akhir kunjungan (Langkah 10); tidak pernah memblokir simpan.

    Memakai ambang dan kode alert yang sama dengan Langkah 4 (``alert_ttv``): tekanan darah,
    nadi, SpO2, dan suhu. Laju napas tidak punya ambang pada sumber, jadi tidak diperingatkan.
    """
    return alert_ttv({
        'ttv_sistole': nilai.get('ttv_pulang_sistole'),
        'ttv_diastole': nilai.get('ttv_pulang_diastole'),
        'ttv_nadi': nilai.get('ttv_pulang_nadi'),
        'ttv_spo2': nilai.get('ttv_pulang_spo2'),
        'ttv_suhu': nilai.get('ttv_pulang_suhu'),
    })
