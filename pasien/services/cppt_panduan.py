"""Panduan CPPT (Task 16): fokus catatan per profesi dan contoh pengisian.

Isi dua tabel ini disalin dari spesifikasi ARIMA v2.2 (Langkah 9) tanpa
penyuntingan. Contoh pengisian adalah DATA CONTOH, bukan data pasien: setiap
tampilan dan ekspor wajib memberi label contoh.
"""

HEADER_FOKUS = ('Profesi PPA', 'Fokus Pencatatan dalam CPPT', 'Ketentuan Kewenangan & Akreditasi (KPS / PP)')

FOKUS_PROFESI = [('Dokter (DPJP / Umum)',
  'Asesmen medis, diagnosis/masalah medis, evaluasi perkembangan klinis, rencana terapi/GDMT, '
  'serta instruksi medis.',
  'Menulis pada format SOAP; melakukan verifikasi instruksi/asuhan PPA lain maksimal 24 jam sesuai '
  'kebijakan DPJP.'),
 ('Perawat dan Ners',
  'Asesmen/evaluasi keperawatan, observasi TTV & risiko jatuh, respons pasien terhadap tindakan, '
  'serta edukasi keperawatan.',
  'Mencatat sesuai kewenangan klinis keperawatan (SPK/RKK) secara tepat waktu dan objektif.'),
 ('Apoteker',
  'Telaah/rekonsiliasi obat, pemantauan terapi obat (PTO), potensi interaksi/efek samping, dan '
  'konseling farmasi.',
  'Memastikan keamanan pengobatan (terutama antikoagulan, antiplatelet, diuretik, dan digoksin).'),
 ('Nutrisionis / Dietisien',
  'Asesmen status gizi, diagnosis gizi, preskripsi diet jantung (rendah natrium/lemak), dan '
  'evaluasi asupan.',
  'Menggunakan format ADIME atau SOAP sesuai regulasi internal rumah sakit.'),
 ('Fisioterapis / Nakes Lain',
  'Asesmen fungsi gerak/toleransi aktivitas, program rehabilitasi jantung fase rawat jalan, atau '
  'asuhan klinis lain.',
  'Hak akses CPPT diberikan sesuai Surat Penugasan Klinis (SPK) dan Rincian Kewenangan Klinis '
  '(RKK).')]

HEADER_CONTOH = ('Komponen CPPT', 'Isian Terstandar pada Modul ARIMA')

CONTOH_CPPT = [('Identitas & PPA',
  'Nama Pasien: Ny. Arima | No. RM: 00-45-82-19 | Unit: Poli Jantung & Pembuluh Darah '
  '(POLI-JANTUNG)\n'
  'Tanggal/Jam: 24 Nov 2026, 09.15 WIB | Pelaksana: dr. Bambang, Sp.JP, FIHA (Status: '
  'Terverifikasi DPJP)'),
 ('S (Subjektif)',
  '• Kontrol rutin gagal jantung; mengeluh sedikit cepat lelah saat berjalan menanjak atau naik '
  'tangga 1 lantai (sesuai NYHA Kelas II).\n'
  '• Sesak napas saat berbaring datar (orthopnea) berkurang dibanding bulan lalu; tidur memakai 1 '
  'bantal. Tidak ada PND.\n'
  '• Edema pada kedua tungkai minimal; berat badan stabil (kenaikan < 1 kg dalam 2 minggu '
  'terakhir).\n'
  '• Batuk kering ringan sesekali tidak mengganggu; tidak ada nyeri dada tipikal, pusing berputar, '
  'maupun palpitasi berat.\n'
  '• Patuh minum obat harian sesuai jadwal, diet rendah natrium, dan pembatasan cairan ± 1,5 '
  'L/hari.'),
 ('O (Objektif)',
  '• Keadaan Umum & TTV: Compos mentis (GCS 15), tampak tenang. TD: 118/74 mmHg (MAP: 89 mmHg); '
  'Nadi: 68 bpm (reguler, isi cukup); RR: 18 x/menit; Suhu: 36,6°C; SpO2: 98% udara ruang; BB: 58 '
  'kg (IMT: 22,6 kg/m² — Normal Asia-Pasifik).\n'
  '• Fisik Kardiopulmonal: JVP Tidak Meningkat (5 + 2 cmH2O); Cor: iktus kordis di ICS VI LMC '
  'sinistra, BJ I–II reguler, murmur sistolik grade 2/6 di apeks, gallop S3 (-); Pulmo: vesikuler '
  'normal, ronkhi (-), wheezing (-); Ekstremitas: akral hangat, CRT < 2 detik, edema pretibial '
  'minimal.\n'
  '• Penunjang Terlampir: EKG Sinus rhythm 68 bpm, LVH; Ekokardiografi terakhir LVEF 35% (HFrEF); '
  'Ureum/Kreatinin & elektrolit (Na, K) dalam batas aman; NT-proBNP menurun.'),
 ('A (Analisis)',
  '• Diagnosis Utama: Congestive Heart Failure (CHF), kronik stabil (NYHA Kelas II; HFrEF — '
  'ICD-10: I50.9).\n'
  '• Diagnosis Sekunder / Komorbid: Hipertensi Esensial terkontrol (ICD-10: I10).\n'
  '• Evaluasi: Respons terapi GDMT baik, tanda kongesti paru dan perifer terkendali, toleransi '
  'dosis obat optimal.'),
 ('P (Plan)',
  '• Terapi Medikamentosa (GDMT — tersinkronisasi e-Resep & Kasir): Ramipril 5 mg 1x1 pagi; '
  'Bisoprolol 2,5 mg 1x1 pagi; Spironolakton 25 mg 1x1 pagi; Empagliflozin 10 mg 1x1 pagi; '
  'Furosemide 20 mg 1x1 pagi (evaluasi status volume).\n'
  '• Non-Farmakologis & Edukasi: Pertahankan diet rendah garam & pembatasan cairan; timbang BB '
  'tiap pagi (lapor jika naik ≥ 2 kg dalam 2–3 hari); aktivitas fisik ringan terukur; edukasi red '
  'flags ke IGD (Bukti Edukasi KE diekspor ke PDF).\n'
  '• Rencana Kontrol: Cek lab darah rutin, fungsi ginjal (ureum/kreatinin), dan elektrolit sebelum '
  'kontrol berikutnya; kontrol ulang ke Poli Jantung 30 hari lagi.')]

LABEL_CONTOH = 'CONTOH PENGISIAN, BUKAN DATA PASIEN'
CATATAN_KODE_DIAGNOSIS = 'Kode ICD-10 pada contoh ini perlu konfirmasi koder sebelum dipakai sebagai acuan klaim.'


def fokus_per_profesi():
    """Baris tabel fokus: profesi, fokus pencatatan, ketentuan kewenangan."""
    return [
        {'profesi': profesi, 'fokus': fokus, 'ketentuan': ketentuan}
        for profesi, fokus, ketentuan in FOKUS_PROFESI
    ]


def contoh_cppt():
    """Baris tabel contoh: komponen dan isian terstandar."""
    return [{'komponen': komponen, 'isian': isian} for komponen, isian in CONTOH_CPPT]

#: Poli Bedah: matriks peran PPA dalam CPPT (dokumen pembenaran Bedah, Langkah 9 Lapis 2).
FOKUS_BEDAH = [
    ('Dokter (DPJP / Umum)',
     'Asesmen bedah, status lokalis, indikasi operasi/tindakan, laporan tindakan bedah minor poli, '
     'serta rencana terapi.',
     'Menulis pada format SOAP; melakukan verifikasi instruksi/asuhan PPA lain maksimal 24 jam sesuai '
     'kebijakan DPJP.'),
    ('Perawat dan Ners',
     'Asesmen/evaluasi keperawatan, observasi TTV & nyeri, pelaksanaan perawatan luka (wound care), '
     'asistensi tindakan minor, dan edukasi.',
     'Mencatat sesuai kewenangan klinis keperawatan (SPK/RKK) secara tepat waktu dan objektif.'),
    ('Apoteker',
     'Telaah/rekonsiliasi obat, pemantauan terapi obat (PTO) khususnya antibiotik '
     'profilaksis/terapeutik, analgetik, dan antikoagulan.',
     'Memastikan keamanan pengobatan pra- dan pasca-tindakan bedah.'),
    ('Nutrisionis / Dietisien',
     'Asesmen status gizi pra-bedah, diagnosis gizi, preskripsi diet tinggi kalori tinggi protein '
     '(TKTP) untuk penyembuhan luka.',
     'Menggunakan format ADIME atau SOAP sesuai regulasi internal rumah sakit.'),
    ('Fisioterapis / Nakes Lain',
     'Asesmen mobilisasi dini pasca-operasi, latihan pernapasan pra-bedah, atau rehabilitasi fungsi '
     'gerak.',
     'Hak akses CPPT diberikan sesuai Surat Penugasan Klinis (SPK) dan Rincian Kewenangan Klinis '
     '(RKK).'),
]
