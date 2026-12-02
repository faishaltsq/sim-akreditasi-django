"""Frasa cepat CPPT kardiologi (Task 20).

Seluruh frasa diambil dari istilah yang tertulis pada spesifikasi Langkah 9
(tabel struktur CPPT dan contoh pengisian CHF). Tidak ada istilah klinis yang
ditambahkan di luar itu; daftar baru memerlukan sumber tertulis.
"""

FRASA_CEPAT = {
    'subjektif': (
        'Nyeri dada tipikal', 'Nyeri dada atipikal', 'Sesak napas', 'Orthopnea',
        'PND (paroxysmal nocturnal dyspnea)', 'Berdebar / palpitasi', 'Edema tungkai',
        'Pusing / sinkop', 'Patuh minum obat harian', 'Patuh diet rendah garam',
        'Pembatasan cairan dipatuhi', 'Keluhan efek samping obat',
    ),
    'objektif': (
        'JVP tidak meningkat', 'JVP meningkat', 'BJ I-II reguler', 'Gallop S3 (-)',
        'Gallop S3 (+)', 'Gallop S4', 'Murmur sistolik', 'Ronkhi basah basal',
        'Ronkhi (-)', 'Wheezing (-)', 'Hepatomegali', 'Edema pretibial minimal',
        'Akral hangat, CRT < 2 detik',
    ),
    'asesmen': (
        'Respons terapi membaik', 'Respons terapi menetap', 'Respons terapi memburuk',
        'NYHA Kelas I', 'NYHA Kelas II', 'NYHA Kelas III', 'NYHA Kelas IV',
        'HFrEF', 'Angina Pektoris Stabil', 'Atrial Fibrilasi',
        'Hipertensi Esensial terkontrol',
    ),
    'plan': (
        'Diet rendah garam', 'Pembatasan cairan', 'Timbang BB tiap pagi',
        'Lapor jika BB naik >= 2 kg dalam 2-3 hari', 'Edukasi red flags ke IGD',
        'Aktivitas fisik ringan terukur', 'Kontrol ulang ke Poli Jantung',
    ),
}
