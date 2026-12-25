"""Teks brosur edukasi pemeriksaan penunjang Poli Bedah (Langkah 7).

Teks baku per kelompok pemeriksaan, umum dan konservatif, tanpa angka klinis:
lama puasa dan sejenisnya mengikuti petunjuk petugas. ``TERTINJAU`` diubah
menjadi True setelah klinisi RS mengesahkan isinya.
"""
from .poli_penunjang import estimasi_massal

TERTINJAU = False

_PETUGAS = 'sesuai petunjuk petugas'
_DARAH_PROSEDUR = ('Petugas mengambil sedikit darah dari pembuluh darah di lengan atau ujung jari. '
                   'Sampel diperiksa di laboratorium.')
_DARAH_RISIKO = ('Nyeri ringan saat ditusuk, memar kecil, atau pusing sebentar. '
                 'Beri tahu petugas bila Anda mudah pingsan atau mudah berdarah.')
_MANFAAT_PERSIAPAN = ('Membantu dokter menilai kondisi Anda dan merencanakan tindakan atau operasi '
                      'dengan lebih aman.')
_MANFAAT_GAMBAR = 'Membantu dokter melihat bagian dalam tubuh sebelum menentukan tindakan.'
_BERITAHU_HAMIL = 'Beri tahu petugas bila Anda hamil atau mungkin hamil. Lepas benda logam di area yang diperiksa.'
_RADIASI = 'Menggunakan sinar X dalam jumlah kecil. Pemeriksaan pada kehamilan hanya bila dokter menilai perlu.'
_KONTRAS_PERSIAPAN = ('Sampaikan riwayat alergi, asma, penyakit ginjal, kencing manis dan obat yang '
                      f'diminum sebelum diberi zat kontras. Puasa dan persiapan lain {_PETUGAS}.')
_KONTRAS_RISIKO = ('Zat kontras dapat menimbulkan rasa hangat, mual, gatal atau reaksi alergi, dan pada '
                   'sebagian orang mengganggu fungsi ginjal. Segera beri tahu petugas bila muncul keluhan.')


def _blok(definisi, tujuan, manfaat, persiapan, prosedur, risiko):
    return {'definisi': definisi, 'tujuan': tujuan, 'manfaat': manfaat, 'persiapan': persiapan,
            'prosedur': prosedur, 'risiko': risiko}


DARAH = _blok(
    'Pemeriksaan laboratorium dari contoh darah.',
    'Mengetahui keadaan darah dan fungsi organ yang berkaitan dengan keluhan atau rencana tindakan.',
    _MANFAAT_PERSIAPAN,
    f'Umumnya tanpa persiapan khusus. Bila diminta puasa, lakukan {_PETUGAS} laboratorium. '
    'Sampaikan obat yang sedang diminum, terutama pengencer darah.',
    _DARAH_PROSEDUR, _DARAH_RISIKO)
URINE = dict(DARAH, definisi='Pemeriksaan laboratorium dari contoh air kencing.',
             persiapan=f'Bersihkan area kemaluan dan tampung urine {_PETUGAS} laboratorium.',
             prosedur='Anda menampung sedikit urine pada wadah yang diberikan petugas.',
             risiko='Tidak menimbulkan nyeri atau efek samping.')
RONTGEN = _blok(
    'Foto bagian tubuh memakai sinar X.',
    'Melihat keadaan paru, jantung, tulang atau rongga perut.', _MANFAAT_GAMBAR, _BERITAHU_HAMIL,
    'Anda berdiri atau berbaring di depan alat. Petugas meminta Anda diam sebentar saat foto diambil.',
    _RADIASI)
FOTO_KONTRAS = _blok(
    'Foto sinar X dengan bantuan zat kontras agar saluran tubuh tampak jelas.',
    'Melihat bentuk dan aliran pada saluran cerna atau saluran kemih.', _MANFAAT_GAMBAR,
    f'{_BERITAHU_HAMIL} {_KONTRAS_PERSIAPAN}',
    'Zat kontras diberikan lewat mulut, dubur atau pembuluh darah sesuai jenis pemeriksaan, '
    'lalu foto diambil beberapa kali.',
    f'{_RADIASI} {_KONTRAS_RISIKO} Perut dapat terasa kembung atau tidak nyaman.')
BARIUM = _blok(
    'Foto sinar X dengan bantuan barium, cairan putih yang membuat usus tampak jelas.',
    'Melihat bentuk usus besar atau usus buntu.', _MANFAAT_GAMBAR,
    'Beri tahu petugas sebelum pemeriksaan bila Anda mengalami nyeri perut hebat, diduga ada kebocoran '
    f'usus, sedang hamil atau mungkin hamil. Obat pencahar atau pembersihan usus dan jadwal minum {_PETUGAS}.',
    'Barium diberikan lalu foto diambil.',
    f'{_RADIASI} Sesudahnya tinja dapat berwarna pucat dan dapat terjadi sembelit, jadi minum air '
    f'{_PETUGAS}. Segera laporkan bila nyeri hebat atau terjadi perdarahan.')
BARIUM_ENEMA = dict(
    BARIUM, prosedur='Barium dimasukkan lewat dubur, lalu foto diambil dalam beberapa posisi.',
    risiko=f'{BARIUM["risiko"]} Meski jarang, dapat terjadi cedera pada usus.')
APPENDICOGRAM = dict(
    BARIUM, prosedur='Barium biasanya diminum beberapa jam sebelum foto diambil, sehingga Anda mungkin '
    f'perlu datang kembali pada waktu yang ditentukan {_PETUGAS}.')
USG = _blok(
    'Pemeriksaan gambar tubuh memakai gelombang suara, tanpa sinar X.',
    'Melihat organ atau jaringan di bawah kulit.', _MANFAAT_GAMBAR,
    f'Umumnya tanpa persiapan khusus. Bila diminta puasa, lakukan {_PETUGAS}.',
    'Petugas mengoleskan gel lalu menggerakkan alat kecil di atas kulit.',
    'Tidak memakai radiasi. Dapat terasa sedikit tekanan atau dingin karena gel.')
CT = _blok(
    'Pemindaian sinar X yang menghasilkan gambar irisan tubuh.',
    'Melihat organ dan jaringan lebih rinci daripada foto rontgen biasa.', _MANFAAT_GAMBAR,
    _BERITAHU_HAMIL,
    'Anda berbaring di meja yang bergerak masuk ke alat berbentuk cincin dan diminta tidak bergerak.',
    'Menggunakan sinar X dengan jumlah lebih besar daripada foto rontgen biasa. '
    'Pemeriksaan pada kehamilan hanya bila dokter menilai perlu.')
CT_KONTRAS = dict(
    CT, definisi='Pemindaian sinar X gambar irisan tubuh dengan bantuan zat kontras.',
    persiapan=f'{_BERITAHU_HAMIL} {_KONTRAS_PERSIAPAN}',
    prosedur=f'{CT["prosedur"]} Zat kontras diberikan lewat pembuluh darah atau diminum.',
    risiko=f'{CT["risiko"]} {_KONTRAS_RISIKO}')
MRI = _blok(
    'Pemindaian memakai medan magnet kuat dan gelombang radio, tanpa sinar X.',
    'Melihat jaringan lunak, saraf dan sendi secara rinci.', _MANFAAT_GAMBAR,
    'Beri tahu petugas bila memakai alat pacu jantung, implan atau benda logam di dalam tubuh, '
    'sedang hamil, atau takut ruang sempit. Lepas semua benda logam.',
    'Anda berbaring di dalam alat berbentuk terowongan dan diminta tidak bergerak.',
    'Alat berbunyi keras dan ruangnya sempit. Benda logam di tubuh dapat berbahaya bila tidak diberitahukan.')
JARINGAN = _blok(
    'Pemeriksaan sel atau jaringan tubuh di bawah mikroskop.',
    'Mengetahui jenis kelainan pada benjolan atau jaringan.',
    'Membantu dokter memastikan diagnosis dan memilih pengobatan yang sesuai.',
    'Sampaikan riwayat mudah berdarah, alergi obat bius, dan obat yang diminum, terutama pengencer darah. '
    f'Jangan menghentikan obat tanpa petunjuk dokter. Puasa atau persiapan lain {_PETUGAS}.',
    'Contoh jaringan diambil saat biopsi atau operasi, lalu diperiksa di laboratorium patologi.',
    'Nyeri, memar, perdarahan atau infeksi pada tempat pengambilan. Hasil dapat belum memberi '
    'kesimpulan sehingga perlu pemeriksaan lanjutan.')
FNAB = dict(
    JARINGAN, definisi='Pengambilan sel dari benjolan memakai jarum halus untuk diperiksa di bawah mikroskop.',
    prosedur='Dokter menusukkan jarum halus ke benjolan untuk mengambil sedikit sel.')
KULTUR = _blok(
    'Pembiakan kuman dari nanah atau usapan luka.',
    'Mengetahui kuman penyebab infeksi dan antibiotik yang masih mempan.',
    'Membantu dokter memilih antibiotik yang tepat.',
    'Sampaikan antibiotik yang sedang atau baru diminum. Jangan mengoleskan obat pada luka sebelum '
    'sampel diambil.',
    'Petugas mengusap luka atau mengambil cairan nanah. Hasil perlu waktu karena kuman harus tumbuh dulu.',
    'Rasa perih atau tidak nyaman saat luka diusap.')
EKG = _blok(
    'Perekaman aktivitas listrik jantung.', 'Memeriksa irama dan keadaan jantung.',
    _MANFAAT_PERSIAPAN,
    'Tanpa puasa. Kenakan pakaian yang mudah dibuka dan jangan memakai losion di dada.',
    'Anda berbaring tenang, lalu lempeng kecil ditempel di dada, tangan dan kaki.',
    'Tidak menimbulkan nyeri. Kulit dapat sedikit kemerahan bekas tempelan.')
JANTUNG_PARU = _blok(
    'Pemeriksaan fungsi jantung atau paru.', 'Menilai kesiapan jantung dan paru.', _MANFAAT_PERSIAPAN,
    f'Persiapan {_PETUGAS}.', 'Petugas menjelaskan langkahnya sebelum pemeriksaan dimulai.',
    'Umumnya ringan. Beri tahu petugas bila sesak, pusing atau nyeri dada.')
KONSULTASI = _blok(
    'Pertemuan dengan dokter untuk menilai kesiapan Anda sebelum tindakan atau operasi.',
    'Menilai penyakit penyerta dan risiko pembiusan atau operasi.', _MANFAAT_PERSIAPAN,
    'Bawa daftar obat, hasil pemeriksaan sebelumnya, dan catat riwayat penyakit serta alergi.',
    'Dokter bertanya tentang keluhan dan riwayat, memeriksa badan, lalu dapat meminta pemeriksaan tambahan.',
    'Konsultasi tidak menimbulkan efek samping.')

UMUM = _blok(
    'Pemeriksaan tambahan untuk membantu dokter menilai kondisi Anda.',
    'Melengkapi pemeriksaan dokter.', _MANFAAT_PERSIAPAN, f'Persiapan {_PETUGAS}.',
    'Petugas menjelaskan langkahnya sebelum pemeriksaan dimulai.',
    'Tanyakan risiko dan efek sampingnya kepada dokter sebelum pemeriksaan.')

#: Teks per kelompok, termasuk kelompok katalog lama.
PER_KELOMPOK = {
    'lab-hematologi': DARAH, 'lab-hemostasis': DARAH, 'lab-kimia': DARAH, 'lab-imunoserologi': DARAH,
    'rad-foto-polos': RONTGEN, 'rad-usg': USG, 'rad-ct': CT, 'rad-mri': MRI,
    'pa-sitologi': JARINGAN, 'pa-histopatologi': JARINGAN, 'pa-kultur': KULTUR,
    'anestesi-kardiopulmoner': JANTUNG_PARU,
}
#: Item yang teksnya berbeda dari kelompoknya.
PER_ITEM = {
    'urinalisis': URINE,
    'barium-enema': BARIUM_ENEMA, 'appendicogram': APPENDICOGRAM, 'ivp': FOTO_KONTRAS,
    **{f'ct-{regio}': CT for regio in ('abdomen', 'kepala', 'toraks')},
    **{f'ct-{regio}-kontras': CT_KONTRAS for regio in ('abdomen', 'kepala', 'toraks')},
    'ct-scan-non-kontras': CT, 'ct-scan-kontras': CT_KONTRAS, 'mri': MRI,
    'fnab': FNAB, 'kultur-resistensi': KULTUR,
    'ekg-12-lead': EKG,
    'konsultasi-pra-anestesi': KONSULTASI, 'konsultasi-penyakit-dalam': KONSULTASI,
    'konsultasi-jantung': KONSULTASI,
}
#: Persiapan khusus yang menggantikan persiapan baku.
PERSIAPAN = {
    'gds': 'Tidak ada persiapan khusus. Sampaikan waktu makan terakhir dan obat yang sedang diminum.',
    'gdp': f'Puasa sebelum darah diambil, lamanya {_PETUGAS} laboratorium. Selama puasa umumnya hanya '
           'boleh minum air putih. Tanyakan dulu tentang obat kencing manis atau insulin.',
    'usg-abdomen': f'Untuk perut bagian atas, puasa makanan {_PETUGAS}; air putih boleh atau justru '
                   f'diminta diminum {_PETUGAS}. Untuk perut bagian bawah, minum air putih {_PETUGAS} '
                   'dan tahan kencing sampai pemeriksaan selesai.',
}


def _teks(item):
    kode = item.kode.removeprefix('bedah-')
    blok = PER_ITEM.get(kode) or PER_KELOMPOK.get(item.group.kode.removeprefix('bedah-')) or UMUM
    hasil = dict(blok)
    if kode in PERSIAPAN:
        hasil['persiapan'] = PERSIAPAN[kode]
    return hasil


#: Pengganti istilah internal pembebanan BPJS pada brosur pasien.
PEMBEBANAN_BPJS_PASIEN = 'Termasuk paket klaim BPJS. Angka ini tarif rumah sakit sebagai informasi'


def susun(items, penjamin):
    """Isi brosur beberapa item sekaligus, dengan satu query tarif."""
    estimasi = estimasi_massal([item.pk for item in items], penjamin)
    if penjamin == 'BPJS':
        estimasi = {pk: dict(e, pembebanan=PEMBEBANAN_BPJS_PASIEN) for pk, e in estimasi.items()}
    return [{'nama': item.nama, **_teks(item), 'estimasi': estimasi[item.pk]} for item in items]


def isi(item, penjamin):
    hasil = susun([item], penjamin)[0]
    del hasil['nama']
    return hasil
