"""Dokumen wajib bangsal (Bab 8): status 14 kategori per unit rawat inap (jenjang 4).

Tautan memakai ``TautanKelengkapanUnit`` berdasarkan kode unit, sehingga berlaku lintas
tahun program. Judul kategori ada di model; ``contoh`` disalin dari
docs/sumber/2026-12-12-kutipan-proker-v5.md bagian II sampai V.
"""
from django.utils import timezone

from akreditasi.models import TautanKelengkapanUnit, UnitKerja
from akreditasi.pusat_berkas import KELOMPOK
from akreditasi.pusat_berkas_regulasi import status_dari, status_kelengkapan
from akreditasi.proker_services.struktur import cakupan_ids, unit_rawat_inap

KELOMPOK_DOKUMEN = (
    ('REGULASI', 'Regulasi'),
    ('PANDUAN', 'Panduan / Pedoman'),
    ('SPO', 'Standar Prosedur Operasional (SPO)'),
    ('REKAMAN', 'Rekaman / Bukti Pelaksanaan'),
)

_JUDUL = dict(TautanKelengkapanUnit.KATEGORI_BANGSAL_CHOICES)


def _kategori(kode, kelompok, *contoh):
    return {'kode': kode, 'label': _JUDUL[kode], 'kelompok': kelompok, 'contoh': contoh}


KATEGORI_BANGSAL = (
    _kategori(
        'BGS_REG_PENGORGANISASIAN', 'REGULASI',
        'SK penetapan ruang/bangsal rawat inap, struktur organisasi unit, dan uraian tugas, wewenang, serta tanggung jawab (Kepala Ruang/Bangsal, Ketua Tim/perawat penanggung jawab asuhan, perawat pelaksana, pekarya/tenaga penunjang, dan koordinator mutu/keselamatan pasien unit).',
        'Kebijakan jam berkunjung, tata tertib ruang rawat, serta pengaturan shift dinas dan pelimpahan tugas/kewenangan.',
    ),
    _kategori(
        'BGS_REG_SDM', 'REGULASI',
        'Kebijakan kualifikasi ketenagaan, rincian kewenangan klinis (RKK) / penugasan klinis perawat/bidan sesuai jenjang klinis (PK I–V) dan kompetensi.',
        'Kebijakan orientasi pegawai baru/staf pindahan/mahasiswa praktik serta kewajiban pelatihan dasar/wajib (BHD, PPI, K3RS, patient safety, dan kompetensi klinis sesuai karakteristik bangsal).',
    ),
    _kategori(
        'BGS_REG_MUTU_PPI', 'REGULASI',
        'Kebijakan pelaksanaan program Peningkatan Mutu dan Keselamatan Pasien (PMKP), penetapan indikator mutu unit (IMP-Unit), dan sistem pelaporan insiden keselamatan pasien (KPCS, KNC, KTC, KTD, dan Kejadian Sentinel) serta prinsip just culture.',
        'Kebijakan Pencegahan dan Pengendalian Infeksi (PPI), kewaspadaan standar/berbasis transmisi, serta manajemen fasilitas dan keselamatan (MFK), K3, pengelolaan B3/limbah, dan kesiapsiagaan darurat di ruang perawatan.',
    ),
    _kategori(
        'BGS_REG_PROGRAM', 'REGULASI',
        'Program kerja tahunan bangsal rawat inap yang memuat analisis situasi/data dasar, prioritas masalah, sasaran & target indikator, rincian kegiatan, jadwal 12 bulan, penanggung jawab, dan Rencana Anggaran Biaya (RAB).',
    ),
    _kategori(
        'BGS_PDM_PELAYANAN', 'PANDUAN',
        'Pedoman pengorganisasian dan pedoman pelayanan rawat inap.',
        'Panduan / Standar Asuhan Keperawatan (SAK), Panduan Praktik Klinis (PPK), dan Clinical Pathway (CP) sesuai 10 kasus/diagnosis terbanyak atau kekhususan bangsal (penyakit dalam, bedah, anak, maternitas, isolasi, dll.).',
        'Panduan asesmen dan re-asesmen pasien, manajemen nyeri, pemenuhan kebutuhan nutrisi/cairan, serta pemantauan tanda bahaya/perburukan kondisi pasien.',
    ),
    _kategori(
        'BGS_PDM_HAK_PASIEN', 'PANDUAN',
        'Panduan pemenuhan hak pasien dan keluarga (HPK), privasi, kerahasiaan informasi medis, serta persetujuan tindakan (informed consent).',
        'Panduan komunikasi efektif antar-PPA dan antar-shift (SBAR / TBAK / handover), edukasi pasien & keluarga, serta perencanaan pemulangan (discharge planning) dan rujukan.',
    ),
    _kategori(
        'BGS_PDM_OBAT_MUTU', 'PANDUAN',
        'Panduan pengelolaan obat di ruang rawat, termasuk obat high-alert, elektrolit konsentrat, dan obat look-alike sound-alike (LASA).',
        'Panduan pengukuran, validasi, dan analisis indikator mutu serta pelaporan dan investigasi insiden keselamatan pasien.',
        'Panduan PPI (hand hygiene, APD, isolasi/kohort, pencegahan infeksi terkait pemasangan alat/tindakan), pengelolaan B3 & limbah medis, serta keselamatan/keamanan fasilitas dan tanggap darurat.',
    ),
    _kategori(
        'BGS_SPO_ALUR', 'SPO',
        'Penerimaan pasien baru masuk rawat inap (dari IGD, rawat jalan/poli, ruang lain, atau rujukan) dan orientasi lingkungan/aturan bangsal kepada pasien & keluarga.',
        'Pemberian informasi hak dan kewajiban pasien/keluarga serta pendampingan/pelaksanaan persetujuan tindakan (informed consent).',
        'Transfer pasien antar-ruang (termasuk ke ICU/HCU/ruang tindakan), rujukan keluar rumah sakit, dan pemulangan pasien / edukasi pulang.',
    ),
    _kategori(
        'BGS_SPO_SKP', 'SPO',
        'Identifikasi pasien secara tepat (menggunakan minimal dua identitas, tanpa nomor kamar/tempat tidur) sebelum pemberian obat, transfusi darah/produk darah, pengambilan spesimen, tindakan/prosedur, atau penyerahan bayi/pasien.',
        'Pelaksanaan komunikasi efektif (SBAR / TBAK) saat serah terima tugas antar-shift, transfer pasien, dan pelaporan nilai kritis/kondisi darurat kepada DPJP/dokter jaga.',
        'Pengelolaan obat high-alert dan elektrolit konsentrat (pelabelan, penyimpanan terpisah/terkunci, double check sebelum pemberian) serta keamanan pemberian obat/terapi intravena.',
        'Skrining dan pencegahan risiko jatuh pada pasien rawat inap (asesmen awal, re-asesmen, pemasangan penanda/gelang risiko, dan intervensi pencegahan jatuh).',
        'Asesmen awal dan re-asesmen keperawatan, pengkajian dan manajemen nyeri, pemantauan tanda vital & tanda perburukan klinis, serta tindakan keperawatan rutin/khusus sesuai kebutuhan pasien dan Clinical Pathway.',
    ),
    _kategori(
        'BGS_SPO_PPI', 'SPO',
        'Kebersihan tangan (hand hygiene 6 langkah sesuai 5 momen), penggunaan dan pelepasan Alat Pelindung Diri (APD), serta penempatan pasien isolasi/kohort.',
        'Bundle pencegahan infeksi (seperti pencegahan ISK terkait kateter urin, ILO terkait luka operasi, atau VAP/IADP bila relevan dengan kasus bangsal).',
        'Pelaporan insiden keselamatan pasien (KPCS, KNC, KTC, KTD, dan Sentinel) serta pelaporan kecelakaan kerja/pajanan infeksius (seperti tertusuk jarum/percikan cairan tubuh).',
        'Pemilahan, penyimpanan sementara, dan penyerahan limbah infeksius/B3 serta benda tajam (safety box), serta prosedur evakuasi/tanggap darurat kebakaran, kegagalan utilitas (listrik/oksigen/air), dan keamanan ruang rawat.',
    ),
    _kategori(
        'BGS_SPO_LOGISTIK', 'SPO',
        'Pemeriksaan fungsi harian/berkala alat medis & keperawatan (seperti infusion pump, syringe pump, bedside monitor, oksigen, bed pasien, nurse call) dan pelaporan alat rusak/kebutuhan kalibrasi.',
        'Pengelolaan stok, masa kedaluwarsa, penyimpanan, dan pemakaian BMHP/BHP serta linen di bangsal.',
        'Pengumpulan data, validasi data, pencatatan capaian indikator mutu unit, serta penanganan keluhan/komplain pasien dan keluarga.',
    ),
    _kategori(
        'BGS_REK_ASUHAN', 'REKAMAN',
        'Asesmen awal keperawatan, re-asesmen, rencana asuhan keperawatan, dan Catatan Perkembangan Pasien Terintegrasi (CPPT).',
        'Catatan pemberian obat/cairan, pemantauan tanda vital & balance cairan, formulir skrining risiko jatuh & nyeri, serta catatan edukasi pasien/keluarga.',
        'Ringkasan pasien pulang (discharge summary) / rencana pemulangan dan formulir informed consent / transfer pasien.',
    ),
    _kategori(
        'BGS_REK_MUTU', 'REKAMAN',
        'Lembar/form pengumpulan data numerator & denominator indikator mutu (INM, IMP-RS, IMP-Unit), Berita Acara / lembar validasi data, grafik/rekap capaian bulanan/triwulanan, dan story board / papan informasi mutu di ruang rawat.',
        'Log/formulir laporan insiden keselamatan pasien (KPCS, KNC, KTC, KTD, Sentinel), dokumen investigasi sederhana atau Root Cause Analysis (RCA) / 5-Why, serta matriks Rencana Tindak Lanjut (RTL / CAPA) dan pemantauannya.',
        'Catatan surveilans PPI, log/ceklis kepatuhan hand hygiene & bundle infeksi, serta Risk Register bangsal dan rekap pemantauannya.',
    ),
    _kategori(
        'BGS_REK_OPERASIONAL', 'REKAMAN',
        'Sensus harian rawat inap serta rekap indikator utilisasi tempat tidur (BOR, AvLOS, TOI, BTO) dan rekap 10 diagnosis/kasus terbanyak serta tingkat ketergantungan pasien.',
        'Jadwal dinas/shift dan rekap beban kerja/rasio tenaga per shift, daftar SDM unit beserta kualifikasi/jenjang klinis/pelatihan/kredensial, serta bukti orientasi staf baru/mahasiswa praktik.',
        'Buku/log inventaris alat kesehatan, ceklis fungsi alat & nurse call, log stok BMHP/obat/linen, serta log pengelolaan B3/limbah dan laporan kerusakan/pemeliharaan fasilitas/MFK.',
        'Undangan, daftar hadir, dan notulen rapat (rapat rutin/serah terima shift, rapat bulanan/triwulanan unit, sosialisasi regulasi/SPO, pembahasan hasil audit/mutu/insiden), rekap survei kepuasan & penanganan keluhan/komplain pasien, serta laporan evaluasi program kerja & RTL.',
    ),
)
KODE_BANGSAL = frozenset(k['kode'] for k in KATEGORI_BANGSAL)


def ada_dokumen_wajib(unit):
    """Apakah layar unit ini punya isi: unit rawat inap, atau membawahi setidaknya satu."""
    if unit.jenjang_proker is None:
        return False
    if unit.jenjang_proker == 4:
        ids = [unit.pk]
    else:
        ids = list(UnitKerja.objects.filter(
            pk__in=cakupan_ids(unit), is_active=True, jenjang_proker=4,
        ).values_list('pk', flat=True))
    return bool(unit_rawat_inap(ids))


def _tautan_dihitung(kode_unit):
    """Tautan yang dihitung layar per unit dan ringkasan: berkas induk Pusat Berkas saja."""
    return TautanKelengkapanUnit.objects.filter(
        unit_kode__in=kode_unit, kategori__in=KODE_BANGSAL,
        berkas__requirement__isnull=True, berkas__kelompok__in=KELOMPOK)


def tandai_kedaluwarsa(berkas):
    """Isi ``kedaluwarsa`` pada tiap berkas: masa berlakunya sudah lewat."""
    hari_ini = timezone.localdate()
    for b in berkas:
        b.kedaluwarsa = b.berlaku_sampai is not None and b.berlaku_sampai < hari_ini


def _status(berkas):
    """``status_dari`` atas berkas yang masih berlaku; hanya kedaluwarsa berarti DRAF."""
    tandai_kedaluwarsa(berkas)
    berlaku = [b for b in berkas if not b.kedaluwarsa]
    return 'DRAF' if berkas and not berlaku else status_dari(berlaku)


def status_bangsal(unit_kode):
    hasil = status_kelengkapan(unit_kode, KATEGORI_BANGSAL, _tautan_dihitung([unit_kode]))
    for k in hasil:
        k['status'] = _status(k['berkas'])
        k['semua_kedaluwarsa'] = bool(k['berkas']) and all(b.kedaluwarsa for b in k['berkas'])
    return hasil


def ringkasan_dokumen_wajib(unit_ids):
    """{unit_id: {'ada', 'draf', 'belum', 'status': {kode: status}}}; lima kueri.

    Unit yang bukan rawat inap tidak dimuat. Pemanggil yang menentukan unit mana yang boleh
    dilihat penggunanya.
    """
    kode_unit = dict(UnitKerja.objects.filter(pk__in=unit_rawat_inap(unit_ids))
                     .values_list('pk', 'code'))
    berkas = {}
    for t in _tautan_dihitung(kode_unit.values()).select_related('berkas'):
        berkas.setdefault((t.unit_kode, t.kategori), []).append(t.berkas)
    hasil = {}
    for pk, kode in kode_unit.items():
        status = {k['kode']: _status(berkas.get((kode, k['kode']), [])) for k in KATEGORI_BANGSAL}
        nilai = list(status.values())
        hasil[pk] = {'ada': nilai.count('ADA'), 'draf': nilai.count('DRAF'),
                     'belum': nilai.count('BELUM'), 'status': status}
    return hasil
