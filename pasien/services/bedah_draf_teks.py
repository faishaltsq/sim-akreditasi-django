"""Butir baku draf bantuan AI Poli Bedah: persiapan operasi dan perawatan luka di rumah.

Ditulis tim pengembang, umum dan konservatif, tanpa angka klinis: dosis, lama puasa, dan
jadwal mengikuti instruksi dokter. Penyedia AI hanya memilih kode; kalimatnya selalu dari sini.
``TERTINJAU`` diubah menjadi True setelah klinisi RS mengesahkan isinya.

``syarat`` adalah penanda data pasien (lihat ``ai_bedah_draf.tanda`` dan ``_calon``); kosong
berarti butir berlaku umum. ``wajib`` masuk ke draf walau tidak dipilih AI dan tidak dapat
dibuang saat ditinjau.
"""
from collections import namedtuple

TERTINJAU = False

Butir = namedtuple('Butir', 'kode syarat wajib teks')

LOKASI_LUKA = {
    'KEPALA_LEHER': 'Kepala atau leher',
    'DADA_PAYUDARA': 'Dada atau payudara',
    'PERUT': 'Perut',
    'LIPAT_PAHA': 'Lipat paha atau kemaluan',
    'PERIANAL': 'Sekitar dubur',
    'PUNGGUNG_BOKONG': 'Punggung atau bokong',
    'LENGAN_TANGAN': 'Lengan atau tangan',
    'TUNGKAI_KAKI': 'Tungkai atau kaki',
}

PRAOP = (
    Butir('JADWAL_ELEKTIF', 'ELEKTIF', True,
          'Jadwal: operasi terencana. Tanggal ditetapkan dokter bersama kamar operasi sesudah '
          'pemeriksaan penunjang dan kajian pra-anestesi selesai.'),
    Butir('JADWAL_CITO', 'CITO', True,
          'Jadwal: operasi segera. Persiapan dimulai sekarang; waktunya ditentukan dokter bedah '
          'bersama kamar operasi dan dokter anestesi.'),
    Butir('PUASA', 'ELEKTIF', True,
          'Puasa makan dan minum mengikuti instruksi dokter anestesi. Tanyakan jam mulai puasa '
          'kepada petugas.'),
    Butir('PUASA_CITO', 'CITO', True,
          'Jangan makan dan minum sampai dokter atau petugas mengizinkan.'),
    Butir('PERSETUJUAN', '', True,
          'Persetujuan tindakan ditandatangani sesudah penjelasan dokter dipahami.'),
    Butir('LAPOR_KELUHAN', '', True,
          'Beri tahu petugas bila demam, batuk, pilek, atau keluhan memberat sebelum hari operasi.'),
    Butir('PENUNJANG', '', False,
          'Selesaikan pemeriksaan penunjang pra-operasi yang diminta dokter dan bawa hasilnya.'),
    Butir('ANESTESI', 'ELEKTIF', False,
          'Jalani kajian pra-anestesi sebelum hari operasi.'),
    Butir('TANDA_LOKASI', '', False,
          'Lokasi operasi ditandai oleh dokter bersama pasien. Jangan menghapus tandanya.'),
    Butir('MANDI', '', False,
          'Mandi dan bersihkan badan sesuai petunjuk petugas, memakai sabun antiseptik bila diminta.'),
    Butir('LEPAS_BENDA', '', False,
          'Lepas perhiasan, gigi palsu, lensa kontak, dan cat kuku sebelum masuk kamar operasi.'),
    Butir('OBAT_RUTIN', '', False,
          'Bawa semua obat yang sedang diminum, termasuk obat bebas dan jamu.'),
    Butir('PENDAMPING', '', False,
          'Datang bersama keluarga atau penanggung jawab.'),
    Butir('PENGENCER', 'PENGENCER', True,
          'Obat pengencer darah: dokter menentukan apakah dan kapan dihentikan. Jangan '
          'menghentikan sendiri.'),
    Butir('GULA', 'DM', True,
          'Diabetes: obat atau insulin dan pemeriksaan gula darah sebelum operasi mengikuti '
          'instruksi dokter.'),
    Butir('TEKANAN', 'HIPERTENSI', True,
          'Tekanan darah tinggi: obat diminum atau ditunda sesuai instruksi dokter anestesi.'),
    Butir('JANTUNG_PARU', 'JANTUNG_PARU', True,
          'Penyakit jantung atau paru: jalani konsultasi yang diminta dokter dan segera sampaikan '
          'bila sesak atau nyeri dada.'),
    Butir('PEMBEKUAN', 'PEMBEKUAN', True,
          'Gangguan pembekuan darah: ingatkan dokter bedah dan dokter anestesi.'),
    Butir('KORTIKOSTEROID', 'KORTIKOSTEROID', True,
          'Obat kortikosteroid: jangan dihentikan sendiri dan sampaikan kepada dokter anestesi.'),
    Butir('ALERGI', 'ALERGI', True,
          'Sampaikan riwayat alergi kepada setiap petugas, terutama sebelum pembiusan.'),
    Butir('ROKOK', 'ROKOK', True,
          'Berhenti merokok sebelum operasi karena merokok mengganggu pembiusan dan penyembuhan.'),
    Butir('HAMIL', 'HAMIL', True,
          'Kehamilan: sampaikan kepada dokter bedah dan dokter anestesi sebelum tindakan apa pun.'),
    Butir('MENYUSUI', 'MENYUSUI', True,
          'Menyusui: tanyakan kapan boleh menyusui kembali sesudah pembiusan.'),
    Butir('ANAK', 'ANAK', True,
          'Orang tua atau wali mendampingi, memberi persetujuan, dan mengawasi puasa anak.'),
    Butir('LANSIA', 'LANSIA', True,
          'Keluarga membantu mengingat jadwal, obat, dan puasa.'),
)

LUKA = (
    Butir('BERSIH_KERING', '', True,
          'Jaga luka dan balutan tetap bersih dan kering, kecuali saat dibersihkan atau '
          'direndam sesuai anjuran dokter atau petugas.'),
    Butir('CUCI_TANGAN', '', True,
          'Cuci tangan dengan sabun sebelum dan sesudah menyentuh luka atau balutan.'),
    Butir('GANTI_BALUT', '', False,
          'Ganti balutan sesuai jadwal dan cara yang diajarkan petugas. Segera ganti bila basah '
          'atau kotor.'),
    Butir('TANPA_BAHAN', '', False,
          'Jangan mengoleskan ramuan, bedak, atau obat apa pun pada luka tanpa saran dokter.'),
    Butir('JAHITAN', '', False,
          'Jangan melepas jahitan atau penutup luka sendiri.'),
    Butir('OBAT', '', False,
          'Minum obat sesuai resep. Jangan menambah atau menghentikan obat sendiri.'),
    Butir('GIZI', '', False,
          'Makan bergizi dengan cukup protein dan cukup minum, kecuali dokter memberi batasan.'),
    Butir('KONTROL', '', True,
          'Datang kontrol sesuai jadwal yang diberikan.'),
    Butir('TANDA_BAHAYA', '', True,
          'Segera ke IGD bila demam, nyeri bertambah hebat, kemerahan atau bengkak meluas, keluar '
          'nanah atau bau busuk, luka terbuka, atau perdarahan tidak berhenti.'),
    Butir('KEPALA_LEHER', 'KEPALA_LEHER', True,
          'Luka di kepala atau leher: lindungi dari air saat mandi dan jangan digaruk. Segera ke '
          'IGD bila leher membengkak, sulit menelan, atau sulit bernapas.'),
    Butir('DADA_PAYUDARA', 'DADA_PAYUDARA', True,
          'Luka di dada atau payudara: pakai pakaian longgar atau penyangga yang disarankan, dan '
          'gerakkan lengan sesuai instruksi dokter.'),
    Butir('PERUT', 'PERUT', True,
          'Luka di perut: tahan luka dengan bantal saat batuk, jangan mengangkat beban berat atau '
          'mengejan sampai dokter mengizinkan.'),
    Butir('LIPAT_PAHA', 'LIPAT_PAHA', True,
          'Luka di lipat paha atau kemaluan: jangan mengangkat beban berat atau mengejan, dan '
          'pakai pakaian dalam yang bersih dan tidak ketat.'),
    Butir('PERIANAL', 'PERIANAL', True,
          'Luka di sekitar dubur: bersihkan dengan air mengalir sesudah buang air, keringkan dengan '
          'tepukan lembut, cegah sembelit, dan rendam duduk air hangat bila dianjurkan petugas.'),
    Butir('PUNGGUNG_BOKONG', 'PUNGGUNG_BOKONG', True,
          'Luka di punggung atau bokong: jangan menekan luka terlalu lama, ubah posisi secara '
          'berkala, dan minta keluarga membantu memeriksa luka.'),
    Butir('LENGAN_TANGAN', 'LENGAN_TANGAN_TINGGI', True,
          'Luka di lengan atau tangan: lepas cincin atau gelang, tinggikan lengan yang bengkak '
          'hanya bila dokter menganjurkannya, dan segera ke IGD bila jari pucat, kebiruan, atau '
          'mati rasa.'),
    Butir('LENGAN_TANGAN_PERFUSI', 'LENGAN_TANGAN_TANPA_TINGGI', True,
          'Luka di lengan atau tangan: lepas cincin atau gelang, dan segera ke IGD bila jari '
          'pucat, kebiruan, atau mati rasa.'),
    Butir('TUNGKAI_KAKI', 'TUNGKAI_KAKI_TINGGI', True,
          'Luka di tungkai atau kaki: tinggikan kaki saat istirahat hanya bila dokter '
          'menganjurkannya, kurangi beban pada daerah luka, pakai alas kaki, dan segera ke IGD '
          'bila jari pucat, dingin, atau mati rasa.'),
    Butir('TUNGKAI_KAKI_PERFUSI', 'TUNGKAI_KAKI_TANPA_TINGGI', True,
          'Luka di tungkai atau kaki: kurangi beban pada daerah luka, pakai alas kaki, dan segera '
          'ke IGD bila jari pucat, dingin, atau mati rasa.'),
    Butir('DIABETES', 'DM', True,
          'Diabetes: pantau gula darah sesuai anjuran, minum obat teratur, dan periksa luka serta '
          'kedua kaki setiap hari. Luka dapat memburuk tanpa terasa nyeri.'),
    Butir('HIPERTENSI', 'HIPERTENSI', True,
          'Tekanan darah tinggi: minum obat tekanan darah seperti biasa kecuali dokter mengubahnya.'),
    Butir('JANTUNG_PARU', 'JANTUNG_PARU', True,
          'Penyakit jantung atau paru: segera ke IGD bila sesak, nyeri dada, atau berdebar.'),
    Butir('PENGENCER', 'PENGENCER', True,
          'Obat pengencer darah: jangan menghentikan sendiri, dan ikuti instruksi dokter tentang '
          'obat ini. Bila luka berdarah, tekan dengan kain bersih dan segera ke IGD bila tidak '
          'berhenti.'),
    Butir('PEMBEKUAN', 'PEMBEKUAN', True,
          'Gangguan pembekuan darah: waspadai perdarahan dan lebam, dan segera ke IGD bila '
          'perdarahan tidak berhenti.'),
    Butir('KORTIKOSTEROID', 'KORTIKOSTEROID', True,
          'Obat kortikosteroid dapat memperlambat penyembuhan dan menyamarkan tanda infeksi. '
          'Periksa luka dengan teliti dan jangan menghentikan obat sendiri.'),
    Butir('ROKOK', 'ROKOK', True,
          'Jangan merokok selama luka belum sembuh.'),
    Butir('LUKA_KOTOR', 'LUKA_KOTOR', True,
          'Luka terinfeksi: ikuti jadwal perawatan luka dengan ketat dan habiskan antibiotik bila '
          'diresepkan.'),
    Butir('LUKA_BAKAR', 'LUKA_BAKAR', True,
          'Luka bakar: jangan memecahkan lepuh dan jangan mengoleskan pasta gigi, minyak, atau '
          'mentega.'),
    Butir('ALERGI', 'ALERGI', True,
          'Sampaikan riwayat alergi saat menerima obat atau bahan balutan. Segera lapor bila '
          'timbul gatal atau ruam.'),
    Butir('HAMIL_MENYUSUI', 'HAMIL_MENYUSUI', True,
          'Hamil atau menyusui: tanyakan keamanan setiap obat sebelum diminum.'),
    Butir('ANAK', 'ANAK', True,
          'Anak: orang tua atau pengasuh yang merawat luka dan menjaga agar balutan tidak digaruk '
          'atau dibasahi.'),
    Butir('LANSIA', 'LANSIA', True,
          'Lanjut usia: minta keluarga membantu merawat luka, mengingatkan obat, dan mencegah jatuh.'),
)
