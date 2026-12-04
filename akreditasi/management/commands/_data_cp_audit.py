"""Data jalur klinis dan sub-kriteria audit kepatuhan clinical pathway.

Seluruh nilai mengikuti spec bagian 7. Target LOS DM tipe 2 sengaja kosong
karena belum ada rujukan, dan tarif acuan hanya berupa kode tarif, tanpa
nominal. Berkas ini hanya memuat data; penulisan ke basis data dilakukan
oleh perintah seed_cp_audit.
"""

ACUAN_PMK = "PMK 30/2022"
ACUAN_SKP = "Kepmenkes 1128/2022 (SKP)"
ACUAN_ANTIBIOTIK = "ASHP/IDSA/SIS/SHEA 2013"
ACUAN_STROKE = "KMK HK.01.07/MENKES/304/2026 (PNPK Stroke)"
ACUAN_DBD = (
    "KMK HK.01.07/MENKES/9845/2020 (PNPK Infeksi Dengue Dewasa); "
    "pasien anak memakai pedoman anak"
)
ACUAN_DM = "PNPK DM tipe 2 dan ADA Standards of Care"


JALUR = [
    {
        "kode": "CP-SC",
        "nama": "Seksio sesarea non-komplikasi",
        "icd10_prefix": ["O82"],
        "target_sampel": 36,
        "target_los_hari": 3,
        "kode_tarif_acuan": "O-6-10",
        "sumber_acuan": (
            "LOS 3 hari: studi CP SC RS Nirmala Suri (LOS <= 3 hari); pembanding CP RSI NU Demak 4 hari. "
            "Acuan literatur, bukan CP rumah sakit; ditetapkan Komite Medik."
        ),
    },
    {
        "kode": "CP-STROKE",
        "nama": "Stroke iskemik",
        "icd10_prefix": ["I63"],
        "target_sampel": 26,
        "target_los_hari": 8,
        "kode_tarif_acuan": "G-4-13/G-4-14/G-4-15",
        "sumber_acuan": (
            "LOS 8 hari: titik potong ROC tiga RS Indonesia (rentang median 6-9 hari), titik potong penelitian bukan target CP. "
            "Acuan literatur, bukan CP rumah sakit; ditetapkan Komite Medik."
        ),
    },
    {
        "kode": "CP-DBD",
        "nama": "Demam berdarah dengue",
        "icd10_prefix": ["A91"],
        "target_sampel": 23,
        "target_los_hari": 5,
        "kode_tarif_acuan": "",
        "sumber_acuan": (
            "LOS 5 hari: CP DBD RSI NU Demak 2025 dan RSUP Fatmawati (<= 5 hari); pembanding CP RSUD Koja 6 hari. "
            "Acuan literatur, bukan CP rumah sakit; ditetapkan Komite Medik."
        ),
    },
    {
        "kode": "CP-APPENDISITIS",
        "nama": "Apendisitis akut",
        "icd10_prefix": ["K35"],
        "target_sampel": 21,
        "target_los_hari": 3,
        "kode_tarif_acuan": "",
        "sumber_acuan": (
            "LOS 3 hari: studi CP apendisitis RS Aulia Pekanbaru (<= 3 hari). "
            "Acuan literatur, bukan CP rumah sakit; ditetapkan Komite Medik."
        ),
    },
    {
        "kode": "CP-DM2",
        "nama": "Diabetes melitus tipe 2",
        "icd10_prefix": ["E11"],
        "target_sampel": 18,
        "target_los_hari": None,
        "kode_tarif_acuan": "E-4-10",
        "sumber_acuan": (
            "Target LOS belum ditemukan pada referensi; wajib diisi Komite Medik "
            "sebelum audit DM tipe 2 dapat difinalkan."
        ),
    },
]


SUB_KRITERIA = [
    # Komponen K1: kesesuaian diagnosis dan kriteria inklusi (generik).
    {
        "kode": "K1.1",
        "komponen": "K1",
        "jalur": None,
        "uraian": "Diagnosis utama sesuai ICD-10 jalur klinis",
        "acuan": ACUAN_PMK,
        "urutan": 1,
    },
    {
        "kode": "K1.2",
        "komponen": "K1",
        "jalur": None,
        "uraian": "Kriteria inklusi pasien terdokumentasi",
        "acuan": ACUAN_PMK,
        "urutan": 2,
    },
    {
        "kode": "K1.3",
        "komponen": "K1",
        "jalur": None,
        "uraian": "Asesmen awal medis lengkap",
        "acuan": ACUAN_PMK,
        "urutan": 3,
    },
    # Komponen K2: pemeriksaan penunjang (generik dan khusus diagnosis).
    {
        "kode": "K2.1",
        "komponen": "K2",
        "jalur": None,
        "uraian": "Pemeriksaan laboratorium sesuai jadwal CP",
        "acuan": ACUAN_PMK,
        "urutan": 4,
    },
    {
        "kode": "K2.2",
        "komponen": "K2",
        "jalur": None,
        "uraian": "Pemeriksaan radiologi atau diagnostik sesuai jadwal CP",
        "acuan": ACUAN_PMK,
        "urutan": 5,
    },
    {
        "kode": "K2.3",
        "komponen": "K2",
        "jalur": None,
        "uraian": "Hasil kritis dilaporkan dan terdokumentasi",
        "acuan": ACUAN_PMK,
        "urutan": 6,
    },
    {
        "kode": "STR-1",
        "komponen": "K2",
        "jalur": "CP-STROKE",
        "uraian": (
            "CT-scan kepala tanpa kontras pada dugaan stroke akut, "
            "dalam 20 menit pertama untuk kandidat reperfusi"
        ),
        "acuan": ACUAN_STROKE,
        "urutan": 7,
    },
    {
        "kode": "STR-3",
        "komponen": "K2",
        "jalur": "CP-STROKE",
        "uraian": "EKG 12 lead",
        "acuan": ACUAN_STROKE,
        "urutan": 8,
    },
    {
        "kode": "STR-4",
        "komponen": "K2",
        "jalur": "CP-STROKE",
        "uraian": "Gula darah sewaktu diperiksa di IGD",
        "acuan": ACUAN_STROKE,
        "urutan": 9,
    },
    {
        "kode": "STR-5",
        "komponen": "K2",
        "jalur": "CP-STROKE",
        "uraian": (
            "Pemeriksaan rutin rawat inap: profil lipid, gula darah puasa, "
            "gula darah 2 jam post-prandial"
        ),
        "acuan": ACUAN_STROKE,
        "urutan": 10,
    },
    {
        "kode": "DBD-1",
        "komponen": "K2",
        "jalur": "CP-DBD",
        "uraian": "Hb, Ht, dan trombosit diperiksa tiap 24 jam (PNPK dewasa)",
        "acuan": ACUAN_DBD,
        "urutan": 11,
    },
    {
        "kode": "DBD-2",
        "komponen": "K2",
        "jalur": "CP-DBD",
        "uraian": (
            "Pemantauan tiap 12 jam bila Ht naik 5-10% dan trombosit < 100.000 "
            "(PNPK dewasa)"
        ),
        "acuan": ACUAN_DBD,
        "urutan": 12,
    },
    {
        "kode": "DM-1",
        "komponen": "K2",
        "jalur": "CP-DM2",
        "uraian": "HbA1c diperiksa bila belum diperiksa dalam 3 bulan terakhir",
        "acuan": ACUAN_DM,
        "urutan": 13,
    },
    {
        "kode": "DM-2",
        "komponen": "K2",
        "jalur": "CP-DM2",
        "uraian": "Pemantauan glukosa darah terencana",
        "acuan": ACUAN_DM,
        "urutan": 14,
    },
    # Komponen K3: obat dan terapi (generik dan khusus diagnosis).
    {
        "kode": "K3.1",
        "komponen": "K3",
        "jalur": None,
        "uraian": "Obat sesuai formularium (Fornas atau formularium RS)",
        "acuan": ACUAN_PMK,
        "urutan": 15,
    },
    {
        "kode": "K3.2",
        "komponen": "K3",
        "jalur": None,
        "uraian": "Jenis obat sesuai protokol CP",
        "acuan": ACUAN_PMK,
        "urutan": 16,
    },
    {
        "kode": "K3.3",
        "komponen": "K3",
        "jalur": None,
        "uraian": "Dosis, frekuensi, dan rute sesuai",
        "acuan": ACUAN_PMK,
        "urutan": 17,
    },
    {
        "kode": "SC-1",
        "komponen": "K3",
        "jalur": "CP-SC",
        "uraian": "Antibiotik profilaksis diberikan dalam 60 menit sebelum insisi",
        "acuan": ACUAN_ANTIBIOTIK,
        "urutan": 18,
    },
    {
        "kode": "APP-1",
        "komponen": "K3",
        "jalur": "CP-APPENDISITIS",
        "uraian": "Antibiotik profilaksis diberikan dalam 60 menit sebelum insisi",
        "acuan": ACUAN_ANTIBIOTIK,
        "urutan": 19,
    },
    {
        "kode": "DBD-3",
        "komponen": "K3",
        "jalur": "CP-DBD",
        "uraian": (
            "Volume cairan rumatan sesuai rumus 1500 + 20 x (BB - 20) ml/24 jam "
            "(PNPK dewasa)"
        ),
        "acuan": ACUAN_DBD,
        "urutan": 20,
    },
    {
        "kode": "DM-3",
        "komponen": "K3",
        "jalur": "CP-DM2",
        "uraian": "Tidak memakai insulin sliding scale tunggal",
        "acuan": ACUAN_DM,
        "urutan": 21,
    },
    {
        "kode": "DM-4",
        "komponen": "K3",
        "jalur": "CP-DM2",
        "uraian": "Glukosa darah < 70 mg/dL ditangani",
        "acuan": ACUAN_DM,
        "urutan": 22,
    },
    # Komponen K4: asuhan keperawatan dan keselamatan pasien.
    {
        "kode": "K4.1",
        "komponen": "K4",
        "jalur": None,
        "uraian": "Intervensi keperawatan terdokumentasi",
        "acuan": ACUAN_PMK,
        "urutan": 23,
    },
    {
        "kode": "K4.2",
        "komponen": "K4",
        "jalur": None,
        "uraian": "Edukasi terintegrasi terdokumentasi",
        "acuan": ACUAN_PMK,
        "urutan": 24,
    },
    {
        "kode": "K4.3",
        "komponen": "K4",
        "jalur": None,
        "uraian": "Identifikasi pasien",
        "acuan": ACUAN_SKP,
        "urutan": 25,
    },
    {
        "kode": "K4.4",
        "komponen": "K4",
        "jalur": None,
        "uraian": "Skrining risiko jatuh",
        "acuan": ACUAN_SKP,
        "urutan": 26,
    },
    {
        "kode": "K4.5",
        "komponen": "K4",
        "jalur": None,
        "uraian": "Double check obat high alert",
        "acuan": ACUAN_SKP,
        "urutan": 27,
    },
    {
        "kode": "STR-2",
        "komponen": "K4",
        "jalur": "CP-STROKE",
        "uraian": "Skrining disfagia sebelum makan, minum, atau obat oral",
        "acuan": ACUAN_STROKE,
        "urutan": 28,
    },
]
