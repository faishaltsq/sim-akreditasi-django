# Kutipan sumber: Modul RME Polispesialis Bedah ARIMA v2.3 Final

> Ekstraksi teks dari `Modul_RME_Polispesialis_Bedah_ARIMA_v2.3_Final.docx` (unduhan 2026-12-12) untuk dikutip persis oleh pelaksana plan. Tabel docx menjadi baris `| ... |`. Nama konsultan pada tabel identitas dokumen dan nama dokter contoh diganti penanda. Otoritas desain tetap `docs/superpowers/specs/2026-12-12-poli-bedah-v23-sisa-design.md`.

| SISTEM INFORMASI MANAJEMEN RUMAH SAKIT & AKREDITASI — ARIMA / MODUL RME POLIKLINIK SPESIALIS BEDAH / Spesifikasi Fungsional 10 Langkah (Lapis 1 & Lapis 2), Sinkronisasi Dasbor Antrean Poli, Integrasi Penunjang & Kamar Operasi (IBS), CPPT SOAP Multi-Perangkat Terintegrasi, Billing Kasir, serta Pemetaan Otomatis EP STARKES 2024 |

| Unit Layanan & Kode | Poliklinik Spesialis Bedah (POLI-BEDAH) | Status Dokumen | Final Revisi v2.3 (Terkoreksi & Siap Implementasi) |
| Route & Endpoint UI | /pasien/rajal/?poli=Poli Bedah | Standar Akreditasi | STARKES 2024 (ARK, PP, PAB, HPK, KE, KPS, PMKP, SKP) |
| Arsitektur RME | Navigasi Kiri 10 Langkah + Form Lapis 1 & 2 + Panel Evaluasi | Konsultan Utama | [disamarkan] |

## A. Ringkasan Standarisasi & Sinkronisasi Sistem (Revisi Final v2.3)
Dokumen versi 2.3 ini merupakan penyempurnaan final yang menyelaraskan seluruh spesifikasi fungsional Modul Rekam Medis Elektronik (RME) Poliklinik Spesialis Bedah dengan antarmuka aplikasi ARIMA yang telah berjalan (Dasbor Poli Rawat Jalan), tata laksana klinis bedah dan pra-operasi, serta standar akreditasi STARKES 2024 (termasuk integrasi penuh Bab PAB — Pelayanan Anestesi dan Bedah):
| Aspek / Komponen | Kebutuhan Klinis & Tantangan Operasional Bedah | Standarisasi Final pada Modul ARIMA (v2.3) |
| 1. Simbol Matematis & Notasi Klinis | Penulisan ukuran massa/luka, derajat luka bakar, dan rentang nilai kritis sering tidak seragam atau memakai karakter ASCII kasar. | Dibakukan menggunakan tipografi standar klinis formal: '≤', '≥', '→', '±', ukuran lesi dalam 'cm' (panjang × lebar × kedalaman), serta persentase TBSA luka bakar. |
| 2. Ejaan & Terminologi Akreditasi | Inkonsistensi penulisan istilah RME, penandaan sisi operasi, dan dokumen persetujuan tindakan bedah. | Dibakukan seluruhnya sesuai PUEBI dan terminologi STARKES 2024: RME, EP (Elemen Penilaian), Informed Consent, Site Marking, Cetak PDF, dan Ekspor PDF. |
| 3. Pemeriksaan Fisik & Status Lokalis | Dokumentasi bedah membutuhkan struktur Look-Feel-Move, klasifikasi penyembuhan luka operasi, serta penandaan anatomi visual. | Dilengkapi form Status Lokalis terstruktur (Inspeksi, Palpasi, Gerak), diagram anatomi interaktif dengan Site Marking, klasifikasi luka, serta kalkulasi MAP & IMT otomatis. |
| 4. Validasi Triase & Kegawatdaruratan Bedah | Kasus abdomen akut (peritonitis), hernia inkarserata, atau perdarahan aktif memerlukan respons cepat dan pencatatan waktu triase. | Pemilihan Red Flags bedah otomatis mencatat timestamp skrining awal, memunculkan banner peringatan merah, dan menyediakan pintasan rujukan Cito ke IGD / persiapan IBS. |
| 5. Pemisahan Status Order & Hasil Penunjang | Order penunjang pra-operasi (Lab, USG, CT-Scan, Biopsi PA) memerlukan pelacakan status terpisah dari interpretasi klinis dan nilai kritis. | Dipisahkan tegas antara Status Proses Order (Draft, Diproses, Selesai, Batal), Interpretasi Klinis (Radiologi & Patologi Anatomi), serta Alert Nilai Kritis + waktu lapor DPJP. |
| 6. Skrining Pra-Operasi & Keamanan Obat | Pasien bedah yang mengonsumsi pengencer darah (antikoagulan/antiplatelet) atau wanita hamil berisiko tinggi bila tidak terdeteksi sejak poli. | Ditambahkan flagging khusus riwayat antikoagulan/antiplatelet & jadwal henti obat, status merokok (Indeks Brinkman), skrining kehamilan/menyusui, serta skala risiko jatuh. |
| 7. Tata Kelola CPPT Multi-Perangkat & Billing | Perlu kepastian batas waktu verifikasi DPJP, dukungan layar sentuh/stylus, tanda tangan QR Code/Barcode, serta billing BMHP bedah minor. | Ditetapkan verifikasi DPJP ≤ 24 jam, CPPT SOAP multi-perangkat (PC/Tablet/Stylus ICR) dengan QR Code terenkripsi, mode Addendum, penyesuaian tarif penjamin (BPJS INA-CBGs vs Umum/Asuransi), dan matriks RBAC. |
| 8. Pemetaan Otomatis Bab STARKES | Bukti pemenuhan akreditasi sering terpisah dari alur pelayanan harian poli dan persiapan kamar operasi. | Dilengkapi Matriks Pemetaan Otomatis RME ke 8 Bab STARKES (ARK, PP, PAB, HPK, KE, KPS, PMKP, SKP) beserta otomatisasi dokumen bukti PDF dan indikator mutu PDCA unit. |

## B. Arsitektur Antarmuka & Pola Lapis 1 – Lapis 2
Antarmuka modul mengadopsi tata letak ARIMA Hospital Integrated Control: header identitas kunjungan di bagian atas, panel navigasi bernomor 1–10 di sisi kiri, area pengisian form dinamis di tengah, serta blok Evaluasi Akhir & Versioning di sisi kanan. Pengisian dibagi menjadi dua lapisan:
| Pola Pengisian Dua Lapisan (Progressive Disclosure RME Bedah) / • Lapis 1 (Asesmen Inti & Skrining Cepat / Core Triage): Dirancang untuk kecepatan layanan perawat poli dan dokter spesialis bedah menggunakan dropdown terstandar dan kontrol numerik (minim free-text) guna mendeteksi kegawatdaruratan bedah (Red Flags), menilai stabilitas hemodinamik, serta mendokumentasikan status lokalis utama dan perawatan luka. / • Lapis 2 (Asesmen Bedah Mendalam, Pra-Bedah & Integrasi Mutu/Billing): Aktif secara bertahap atau kontekstual untuk menggali riwayat operasi dan obat pengencer darah, mengevaluasi penunjang (USG, CT-Scan, Patologi Anatomi), melakukan penjadwalan operasi elektif ke Instalasi Bedah Sentral (IBS) beserta e-Informed Consent, peresepan terintegrasi billing kasir, CPPT kolaboratif PPA, dan bukti EP STARKES. |

## C. Spesifikasi Lengkap 10 Langkah Modul Poli Spesialis Bedah
| LANGKAH 1. IDENTITAS PASIEN, VALIDASI KEPESERTAAN & PENJAMIN |

Lapis 1 — Data Utama Kunjungan (Otomatis & Dropdown)
• No. Rekam Medis (No. RM): Otomatis dari master pasien (misal: 00-48-19-05) untuk menjaga riwayat longitudinal dan mencegah duplikasi berkas.
• No. Kunjungan Poli: Otomatis per transaksi kunjungan (misal: RJ-BDH-20261201-0001) dengan validasi otomatis terhadap kunjungan poli yang sama pada hari berjalan.
• Identitas Demografis: Otomatis  dari data sebelumnya, Nama Lengkap Pasien, Tanggal Lahir & Usia (terhitung otomatis), Jenis Kelamin, NIK (16 digit tervalidasi), Nomor Telepon aktif, dan Alamat lengkap dari data pendaftaran.
• Tanggal & Waktu Pemeriksaan: Timestamp otomatis saat registrasi poli dibuka (editable hanya dengan otorisasi Kepala Unit / Rekam Medis dan tercatat di audit log).
• Jenis Kunjungan: Terisi otomatis sesuai data pendaftaran/kunjungan sebelumnya (dapat disesuaikan). Dropdown: Kunjungan Baru | Kontrol Rutin | Kontrol Pasca-Operasi (Post-Op / Rawat Luka) | Konsultasi Pra-Operasi | Konsultasi Antar-Poli.
• Poliklinik Tujuan: Dropdown (default terkunci ke unit aktif): POLI-BEDAH — Poliklinik Spesialis Bedah.
• Penjamin / Cara Bayar: Terisi otomatis sesuai data registrasi pasien. Dropdown: BPJS Kesehatan / JKN | Asuransi Swasta | Umum / Tunai | Perusahaan / Kerja Sama | Jasa Raharja / Kecelakaan Kerja (BPJS TK).
Lapis 2 — Administrasi Rujukan, Bridging BPJS & Kredensial DPJP
• Asal Rujukan: Terisi otomatis sesuai data pendaftaran pasien. Dropdown: FKTP / Puskesmas | IGD | Rawat Inap / Pasca-Operasi | Antar-Poli | Rujukan RS Lain | Datang Sendiri.
• Status Rujukan / SEP / Surat Kontrol: otomatis terisi, Dropdown: Aktif & Terverifikasi (terhubung VClaim BPJS) | Surat Kontrol Pasca-Rawat Inap | Perlu Verifikasi Petugas | Tidak Berlaku (Umum/Tunai).
• DPJP / Dokter Spesialis Bedah: Terisi otomatis sesuai data pendaftaran pasien dan tervalidasi dari master SDM kredensial aktif KPS dengan format gelar lengkap (misal: dr. [Nama DPJP], Sp.B / dr. [Nama], Sp.B, Subsp.BD(K)). Wajib terisi sebelum status antrean berubah menjadi 'Dilayani'.
| LANGKAH 2. SKRINING AWAL, CARA DATANG & RED FLAGS BEDAH |

Lapis 1 — Triase Visual, Waktu Kritis & Deteksi Tanda Bahaya Bedah
• Cara Datang: Dropdown: Jalan Kaki Mandiri | Kursi Roda | Brankar / Dibantu Petugas.
• Skrining Kegawatdaruratan / Red Flags Bedah: Dropdown: Tidak Ada Red Flags | Nyeri Abdomen Akut / Tanda Peritonitis (Defans Muskular) | Perdarahan Aktif / Luka Terbuka Luas | Hernia Inkarserata / Strangulata | Abses Luas / Selulitis dengan Tanda Sepsis | Iskemia Tungkai Akut (6P) / Fraktur Terbuka.
• Pencatatan Waktu Kritis (Respon Kegawatdaruratan Bedah): Jika dipilih Red Flags bedah, sistem otomatis mencatat timestamp skrining awal dan memunculkan indikator prioritas evaluasi segera oleh DPJP.
• Keputusan Alur Awal: Dropdown: Lanjut Pemeriksaan Poli Bedah | Rujuk Segera ke IGD (Cito). Pemilihan red flags berat memicu banner peringatan merah dan tombol pintas transfer langsung ke modul IGD, apabila di transfer IGD data pasien pindah ke IGD.
Lapis 2 — Karakteristik Onset & Riwayat Trauma/Pencetus
• Waktu Onset Gejala / Trauma: Dropdown: < 6 Jam (Akut) | 6 – 24 Jam | > 24 Jam – 7 Hari | > 7 Hari – 1 Bulan | > 1 Bulan / Kronis.
• Mekanisme / Pemicu Keluhan: Dropdown: Spontan / Tanpa Trauma | Trauma Tumpul / Jatuh | Trauma Tajam / Luka Sayat | Luka Bakar | Komplikasi Pasca-Tindakan Sebelumnya.
| LANGKAH 3. ANAMNESIS & RIWAYAT BEDAH / KOMORBID |

Lapis 1 — Keluhan Utama & Karakteristik Lesi/Nyeri
• Keluhan Utama: mengisi manual dan Dropdown: Benjolan / Massa (Tumor) | Nyeri Perut (Abdomen) | Kontrol Luka Pasca-Operasi / Angkat Jahitan | Luka Akut / Luka Kronis / Ulkus | Keluhan Anorektal (Hemoroid / Fistula / Fisura) | Gangguan Saluran Kemih / Prostat | Evaluasi Hasil Penunjang / Rencana Operasi.
• Karakteristik Benjolan / Luka (Jika Ada): Dropdown: Tidak Ada Benjolan/Luka | Benjolan Dapat Keluar-Masuk (Reponibel) | Benjolan Menetap & Nyeri | Benjolan Membesar Cepat | Luka Bersih / Kering | Luka Bernanah (Pus) / Nekrotik.
• Gejala Penyerta Saluran Cerna / Sistemik: Multi-select Dropdown: Tidak Ada | Mual / Muntah | Tidak Bisa BAB / Flatus (Obstipasi) | BAB Berdarah (Hematochezia / Melena) | Demam / Menggigil | Penurunan Berat Badan Signifikan.
Lapis 2 — Riwayat Operasi, Faktor Risiko, Obat Pengencer Darah & Alergi
• Riwayat Operasi & Penyakit Dahulu: mengisi manual dan Multi-select Dropdown: Tidak Pernah Operasi | Riwayat Operasi Abdomen / Laparotomi / Laparoskopi | Riwayat Herniorafi | Riwayat Eksisi Tumor / Biopsi | Diabetes Melitus | Hipertensi | Penyakit Jantung / Paru | Gangguan Pembekuan Darah.
• Kebiasaan Merokok (Faktor Risiko Penyembuhan Luka): Dropdown Status Merokok: Tidak Pernah Merokok | Mantan Perokok | Perokok Aktif (dengan input estimasi batang/hari dan lama merokok untuk kalkulasi Indeks Brinkman).
• Skrining Status Kehamilan & Menyusui (Khusus Pasien Wanita Usia Subur): Dropdown: Tidak Berlaku | Tidak Hamil / Tidak Menyusui | Hamil (Trimester I/II/III) | Menyusui — memicu peringatan pembatasan radiologi (Rontgen/CT-Scan) dan pilihan anestesi/antibiotik.
• Riwayat Obat Rutin & Antikoagulan/Antiplatelet (Kritis Pra-Bedah): Dropdown: Ada & Patuh | Ada & Tidak Patuh | Tidak Ada | Tidak Tahu — dilengkapi penanda khusus (flagging) jika pasien mengonsumsi Aspirin, Clopidogrel, Warfarin, Rivaroxaban, atau Kortikosteroid beserta waktu konsumsi dosis terakhir.
• Riwayat Alergi Obat / Plester / Lateks / Zat Kontras: Dropdown: Tidak Ada Alergi | Alergi Obat (Antibiotik / Analgetik / Anestesi Lokal) | Alergi Plester / Antiseptik (Povidone-Iodine) | Alergi Zat Kontras — wajib mengisi nama zat dan jenis reaksi alergi bila memilih 'Alergi' (memunculkan badge alergi merah permanen di header pasien & baris antrean).
Tambah Menu mengisi bebas:
| LANGKAH 4. TANDA-TANDA VITAL (TTV), MAP & ANTROPOMETRI |

Lapis 1 — Parameter Hemodinamik Utama & Alert Nilai Ekstrem
• Tekanan Darah (mmHg) & MAP Otomatis: Input numerik Sistolik & Diastolik dengan kalkulasi otomatis Mean Arterial Pressure (MAP = [Sistolik + 2 × Diastolik] / 3) serta indikator warna otomatis rentang normal, hipertensi (perhatian pra-operasi), krisis hipertensi (≥ 180/120 mmHg), atau hipotensi (Sistolik < 90 mmHg — waspada syok/perdarahan).
• Frekuensi & Irama Nadi: Input numerik Nadi (bpm) dengan alert takikardia (> 100 bpm) / bradikardia (< 50 bpm) + Dropdown Irama Nadi: Teratur (Reguler) | Tidak Teratur (Ireguler) | Sulit Dinilai. indikator warna otomatis rentang normal
• Respirasi, Saturasi & Suhu: Input numerik Frekuensi Napas / RR (x/menit), Saturasi Oksigen / SpO2 (%) dengan alert hipoksia (< 92%), dan Suhu Tubuh (°C) dengan alert demam/sepsis (≥ 38,0°C atau < 36,0°C). indikator warna otomatis rentang normal
Tambah Menu mengisi bebas:
Lapis 2 — Antropometri & Skala Nyeri
• Berat Badan (kg) & Tinggi Badan (cm): Input numerik dengan kalkulasi Indeks Massa Tubuh (IMT) otomatis serta perbandingan selisih berat badan dengan kunjungan sebelumnya (mendeteksi kaheksia pada kasus keganasan bedah atau penurunan berat badan akibat gangguan saluran cerna).
• Kategori IMT (Klasifikasi Asia-Pasifik): Terisi otomatis: Underweight (< 18,5) | Normal (18,5 – 22,9) | Overweight / Berisiko (23,0 – 24,9) | Obesitas I (25,0 – 29,9) | Obesitas II (≥ 30,0).
• Skala Nyeri (NRS 0–10 / Wong-Baker): Dropdown: 0 (Tidak Nyeri) | 1–3 (Nyeri Ringan) | 4–6 (Nyeri Sedang) | 7–10 (Nyeri Berat). Skor ≥ 4 otomatis membuka kolom asesmen nyeri komprehensif (PQRST) dan rencana evaluasi ulang.
| LANGKAH 5. ASESMEN BIOPSIKOSOSIAL, SPIRITUAL & SKRINING |

Lapis 1 — Skrining Keselamatan & Nutrisi Pra-Bedah
• Skrining Risiko Jatuh (Get Up & Go / Morse Fall Scale): Dropdown: Tidak Berisiko (Rendah) | Risiko Sedang | Risiko Tinggi (otomatis menampilkan instruksi pemasangan penanda/pita kuning risiko jatuh dan edukasi pencegahan jatuh, terutama pada pasien pasca-operasi).
• Status Fungsional / Kemandirian: Dropdown: Mandiri | Ketergantungan Ringan | Ketergantungan Sedang/Berat.
• Skrining Gizi Awal (MST): Dropdown: Tidak Berisiko Malnutrisi | Berisiko Malnutrisi (memicu rekomendasi konsultasi Nutrisionis/Dietisien untuk optimasi penyembuhan luka dan persiapan operasi).
Lapis 2 — Aspek Psikologis, Sosial & Spiritual
• Kondisi Psikologis / Kecemasan Pra-Tindakan: Dropdown: Tenang / Kooperatif | Cemas Ringan–Sedang (Terkait Rencana Operasi/Tindakan) | Cemas Berat / Menolak Tindakan | Depresi / Menarik Diri.
• Dukungan Sosial & Keluarga: Dropdown: Dukungan Keluarga Baik (Ada Penanggung Jawab Tindakan) | Dukungan Terbatas | Tinggal Sendiri / Tanpa Pendamping.
• Kebutuhan Spiritual / Nilai Budaya Khusus: Dropdown: Tidak Ada Kebutuhan Khusus | Ada Kebutuhan Khusus (dilengkapi kolom keterangan pendampingan rohani sebelum operasi atau permintaan khusus penanganan jaringan operasi — terhubung langsung ke EP HPK STARKES).
Tambah Menu mengisi bebas:
| LANGKAH 6. PEMERIKSAAN FISIK BEDAH & STATUS LOKALIS |

Lapis 1 — Pemeriksaan Generalis, Status Lokalis (Look-Feel-Move) & Anatomi Visual
• Keadaan Umum & Kesadaran: Dropdown: Compos Mentis — Tampak Baik | Compos Mentis — Tampak Sakit Ringan | Tampak Sakit Sedang | Tampak Sakit Berat (dilengkapi skor GCS bila diperlukan).
• Pemeriksaan Generalis Ringkas (Kepala/Leher, Toraks, Abdomen Umum): Dropdown: Dalam Batas Normal | Anemis / Ikterik | Distensi Abdomen / Bising Usus Meningkat/Menurun | Nyeri Tekan / Defans Muskular (dilengkapi kolom catatan temuan klinis).
• Status Lokalis — Inspeksi (Look): Dropdown: Tidak Ada Kelainan Lokalis | Tampak Massa / Benjolan | Tampak Luka Terbuka / Ulkus | Luka Pasca-Operasi Baik (Kering, Tepi Rapat) | Tanda Radang Akut (Hiperemis, Edema, Pus) + input dimensi ukuran (panjang × lebar × kedalaman dalam cm).
• Status Lokalis — Palpasi (Feel) & Gerak (Move): Dropdown: Tidak Ada Nyeri Tekan | Nyeri Tekan Lokal | Massa Konsistensi Lunak / Kistik | Massa Konsistensi Padat / Keras, Terfiksir | Fluktuasi (+) (Abses) | Krepitasi / Nyeri Gerak.
• Diagram Anatomi Tubuh Interaktif (Depan/Belakang & Lokal): Canvas gambar anatomi tubuh manusia berwarna dengan kontrol Zoom In/Out, penanda titik/lokasi lesi/benjolan/luka (Site Marking awal), dan anotasi teks singkat yang tersimpan ke RME.
Tambah Menu mengisi bebas:
Lapis 2 — Klasifikasi Luka, Pemeriksaan Khusus & Vaskular Perifer
• Klasifikasi Luka / Penyembuhan Pasca-Operasi: Dropdown: Tidak Ada Luka | Luka Bersih (Clean) | Luka Bersih Terkontaminasi | Luka Terkontaminasi / Kotor (Infeksi) | Luka Bakar (Derajat I / II / III — input % TBSA).
• Pemeriksaan Khusus (Rectal Touche / Hernia / KGB): Dropdown: Tidak Dilakukan | Normal (Sfingter Kuat, Ampula Kolaps/Normal, Darah (-)) | Massa Anorektal / Hemoroid Interna-Eksterna | Pembesaran Kelenjar Getah Bening (KGB) Regional (dengan kolom detail).
• Perfusi & Pulsasi Perifer: Dropdown: Akral Hangat, CRT < 2 detik, Pulsasi Arteri Teraba Kuat | Akral Dingin / CRT ≥ 3 detik / Pulsasi Melemah.
Tambah Menu mengisi bebas:
| LANGKAH 7. PEMERIKSAAN PENUNJANG, ORDER 3-TINGKAT & NILAI KRITIS |

Lapis 1 — Ringkasan Hasil Penunjang Utama, Tata Kelola Order & Alert Nilai Kritis
1. Kategori Penunjang Utama (Dropdown Utama):
Pencitraan Diagnostik Utama
Patologi Anatomi
Sistem Alert & Pelaporan Nilai Kritis
Input Pemeriksaan Penunjang Bebas / Eksternal
2. Alur Order, Pemisahan Jasa & Sinkronisasi Billing Otomatis:
Routing & Timestamp Unit: Setiap order dikirim langsung ke unit pelaksana (RIS/PACS atau LIS/PA) lengkap dengan Prioritas (Reguler / Cito), Timestamp Order, Timestamp Sampel/Tindakan Diterima Unit, dan Timestamp Hasil Tervalidasi.
Pecahan Komponen Tarif Otomatis (Real-Time ke Kasir & Jasa Medis):
Jasa Pelaksana / Expertise: Otomatis masuk ke akun jasa medis Dokter Spesialis Radiologi / Patologi Anatomi / Pelaksana Tindakan.
Sewa Alat & BHP/Reagen: Otomatis masuk ke pendapatan sarana/alat rumah sakit di sistem kasir.
Pembebanan Tagihan: Otomatis menyesuaikan status penjamin pasien—masuk ke paket klaim INA-CBGs (dengan pencatatan shadow billing tarif riil) untuk pasien BPJS Kesehatan, atau masuk ke rincian tagihan kasir pasien untuk Umum / Asuransi Swasta.
Edukasi Pasien (Bantuan AI) & Persetujuan Tindakan (Bab KE & HPK 2):
Brosur Edukasi Penunjang (AI-Assisted): Tombol [Buat & Cetak Brosur Edukasi Penunjang] yang otomatis menyusun penjelasan sesuai jenis pemeriksaan terpilih meliputi: Definisi, Tujuan, Manfaat, Persiapan & Prosedur (misal: instruksi puasa/tahan kencing), Risiko/Efek Samping, serta Estimasi Biaya.
Formulir Informed Consent Otomatis: Khusus pemeriksaan berisiko (misal: CT-Scan Kontras, FNAB, Biopsi), sistem mengaktifkan tombol [Cetak / TTE Informed Consent] yang otomatis terisi identitas pasien, jenis pemeriksaan, dan dokter pemberi informasi, dilengkapi Tanda Tangan Elektronik (TTE) / Barcode pasien, dokter, dan saksi.
3. Pencitraan Diagnostik Utama (USG / Rontgen / CT-Scan / MRI):
Kontrol 1 — Status Pemeriksaan (Dropdown): Belum Diorder | Diorder / Menunggu | Sedang Diperiksa | Selesai Terbaca | Dibatalkan.
Kontrol 2 — Interpretasi Klinis (Dropdown): Normal / Tidak Ada Kelainan Bedah | Massa / Tumor Padat atau Kistik | Inflamasi Akut (Apendisitis / Kolesistitis / Abses) | Ileus Obstruktif / Pneumoperitoneum | Fraktur / Kelainan Muskuloskeletal | Kelainan Lainnya.
Kolom Kesimpulan Hasil & Arsip Multi-File: Terisi otomatis dari hasil expertise unit radiologi (lengkap dengan nama Dokter Sp.Rad), mendukung tombol [Buka PACS Viewer], unggah file multi-dokumen/gambar hasil, di mana nama file otomatis menjadi judul dokumen cetak PDF, serta sinkronisasi tarif otomatis ke kasir.
4. Patologi Anatomi (FNAB / Biopsi / Histopatologi / Sitologi):
Kontrol 1 — Status Pemeriksaan (Dropdown): Belum Diorder | Sampel Dikirim / Diproses | Selesai Terbaca | Sampel Tidak Layak / Ulang.
Kontrol 2 — Interpretasi Klinis (Dropdown): Jinak (Benign) | Atipik / Mencurigakan (Suspicious) | Ganas (Malignant) | Inflamasi Spesifik / Non-Spesifik.
Identitas Sediaan & Arsip Multi-File: Wajib memuat Nomor Sediaan PA, lokasi pengambilan jaringan, Kesimpulan Hasil otomatis dari Dokter Sp.PA, unggah multi-file/gambar mikroskopis (nama file otomatis menjadi judul dokumen cetak PDF), serta sinkronisasi tarif otomatis ke jasa pelaksana dan kasir RS.
5. Sistem Alert & Pelaporan Nilai Kritis (Standar SKP 2 & PP):
Pemicu Otomatis: Aktif seketika apabila hasil LIS/RIS melewati ambang nilai kritis (contoh: Hb kurang dari 7,0 g/dL, Leukosit lebih dari 25.000/µL, Trombosit kurang dari 50.000/µL, INR lebih dari 3,5 pada pasien pra-operasi, atau Pneumoperitoneum / Perdarahan Intrakranial pada pencitraan).
Mekanisme Peringatan & Eskalasi (SLA kurang dari atau sama dengan 30 Menit):
Menampilkan badge merah berkedip pada dasbor poli dan layar RME pasien serta mengirim notifikasi langsung ke perangkat DPJP.
Jika dalam 15 menit belum ada konfirmasi read-back, sistem mengirim peringatan eskalasi ke Dokter Jaga / Kepala Unit.
Log Pelaporan Wajib (Read-Back SKP 2): Mengunci status tindak lanjut hingga terisi lengkap: Jam Hasil Kritis Ditemukan, Jam Lapor ke DPJP, Nama Pelapor (Unit), Nama Penerima Laporan (DPJP), Centang Konfirmasi Tulis-Baca Ulang (Write-Down & Read-Back), serta Instruksi Tindak Lanjut DPJP.
6. Menu Mengisi Bebas (Custom / Non-Katalog & Hasil Luar):
Sub-opsi A — Order Penunjang Khusus / Rujuk Luar: Input manual nama pemeriksaan yang belum masuk katalog master, alasan klinis, unit/lab rujukan tujuan, dan estimasi tarif manual yang tetap terhubung ke kasir.
Sub-opsi B — Pencatatan Hasil Penunjang Bawaan Pasien (Eksternal): Input bebas tanggal pemeriksaan, nama faskes asal, jenis pemeriksaan, ringkasan hasil, dan unggah PDF/foto hasil tanpa membebani tagihan kasir RS.
Lapis 2 — Katalog Master Order Penunjang Bedah (Hierarki Level 1 → 2 → 3)
Akses Cepat: Dapat dibuka langsung dari tombol [Penunjang] pada Dasbor Antrean Poli maupun dari dalam formulir Lapis 1.
Struktur Cascading Dropdown (Level 1 → Level 2 → Level 3):
Level 1 — Kategori Instalasi / Routing Unit:
Laboratorium (Routing ke LIS)
Radiologi & Pencitraan (Routing ke RIS/PACS)
Patologi Anatomi & Mikrobiologi
Penunjang Pra-Anestesi & Kardiopulmoner
Level 2 — Sub-Kelompok Pemeriksaan (Muncul Otomatis Sesuai Level 1):
Jika Laboratorium: Hematologi Rutin & Lengkap | Hemostasis / Koagulasi (PT, APTT, INR) | Kimia Klinik (Gula Darah, Fungsi Ginjal, Fungsi Hati, Elektrolit) | Imunoserologi / Penanda Infeksi & Tumor (HBsAg, Anti-HIV, CRP, CEA, AFP).
Jika Radiologi: Foto Polos (X-Ray Konvensional) | Ultrasonografi (USG) | CT-Scan (Non-Kontras / Kontras) | MRI.
Jika PA & Mikrobiologi: Sitologi / FNAB | Histopatologi Jaringan Kecil / Sedang / Besar | Kultur & Uji Resistensi Antibiotik.
Jika Penunjang Pra-Anestesi: Elektrokardiografi (EKG 12 Lead) | Ekokardiografi | Spirometri.
Level 3 — Item Pemeriksaan & Atribut Master:
Setiap item menampilkan Kode Tarif Master, Tarif Satuan (Pecahan Jasa Pelaksana + Sewa Alat/BHP), Persyaratan Persiapan (Puasa/Kontras), Status Proses Order, serta Timestamp Order & Terima Hasil.
Tampilan Hasil Interaktif & Sinkronisasi Penuh:
Nilai Normal pada Kursor (Tooltip Hover): Saat kursor diarahkan ke angka hasil pemeriksaan, muncul kotak informasi berisi Nilai Rujukan Normal (disesuaikan otomatis dengan usia dan jenis kelamin pasien) beserta indikator tren (naik/turun dari pemeriksaan sebelumnya).
Indikator Nilai Kritis Berkedip: Angka hasil yang melampaui ambang kritis otomatis berwarna merah dengan ikon berkedip dan terhubung langsung ke log pelaporan SKP 2 di Lapis 1.
Kesimpulan Hasil, Multi-Upload & Cetak PDF: Terisi otomatis dari petugas unit pelaksana, mendukung unggah file multi/gambar (nama file otomatis menjadi judul dokumen cetak PDF), serta sinkronisasi biaya otomatis ke tagihan kasir sesuai skema penjamin (BPJS / Umum / Asuransi).
Tombol Quick Order Bundle (Sekali Klik):
[Bundle 1: Paket Pra-Operasi Minor] (Darah Lengkap, Masa Perdarahan/Pembekuan atau PT/APTT, GDS, HBsAg)
[Bundle 2: Paket Pra-Operasi Mayor] (Darah Lengkap, PT/APTT/INR, Ureum, Kreatinin, SGOT/SGPT, GDS, Elektrolit, HBsAg, Anti-HIV, Rontgen Thorax, EKG)
[Bundle 3: Paket Evaluasi Benjolan / Tumor] (Darah Lengkap, USG Regio/Massa, FNAB / Biopsi PA)
[Bundle 4: Paket Nyeri Abdomen Akut] (Darah Lengkap, Amilase/Lipase, Urinalisis, Foto Polos Abdomen 3 Posisi, USG Abdomen)
| Level 1: Kategori Order | Level 2: Kelompok Pemeriksaan | Level 3: Jenis Item Pemeriksaan (menyertakan nilai normal terletak disebelah kanan hasil/muncul saat kursor diletakan dinilai hasil) |
| 1. Laboratorium (Routing ke LIS) | Hematologi & Hemostasis (Pra-Bedah) | • Darah Lengkap (CBC) & Golongan Darah ABO/Rhesus / • Masa Perdarahan (BT) & Masa Pembekuan (CT) / • PT, INR, & APTT |
| 1. Laboratorium (Routing ke LIS) | Kimia Klinik, Ginjal & Elektrolit | • GDS / GDP / HbA1c (kendali gula darah pra-bedah) / • Ureum, Kreatinin (eGFR), SGOT, SGPT / • Elektrolit Lengkap (Na, K, Cl) & Albumin (status nutrisi luka) |
| 1. Laboratorium (Routing ke LIS) | Imunoserologi & Penanda Tumor | • HBsAg, Anti-HCV, Anti-HIV (skrining infeksi pra-operasi) / • CEA, AFP, CA 19-9, CA 125, PSA (sesuai indikasi onkologi) |
| 2. Radiologi & Pencitraan (RIS/PACS) | Radiologi Konvensional & Kontras | • Rontgen Thorax PA (evaluasi pra-anestesi) / • Foto Polos Abdomen 3 Posisi (BNO) / • Barium Enema / Appendicogram / Urografi Intravena (IVP) |
| 2. Radiologi & Pencitraan (RIS/PACS) | Ultrasonografi (USG) & CT-Scan / MRI | • USG Abdomen Atas-Bawah / USG Apendiks / • USG Soft Tissue / Mammae / Tiroid / Doppler Vaskular / • CT-Scan Abdomen / Kepala / Toraks (dengan atau tanpa kontras) |
| 3. Patologi Anatomi & Mikrobiologi | Sitologi, Histopatologi & Kultur | • FNAB (Biopsi Aspirasi Jarum Halus) / • Pemeriksaan Jaringan Biopsi / Operasi (Histopatologi) / • Kultur Pus / Swab Luka & Uji Sensitivitas Antibiotik |
| 4. Penunjang Pra-Anestesi | Evaluasi Kardiopolmonal | • EKG 12-Lead (usia ≥ 40 tahun atau dengan komorbid) / • Konsultasi Pra-Anestesi / Penyakit Dalam / Jantung |

LANGKAH 8. PENETAPAN DIAGNOSIS MEDIS, ASUHAN KEPERAWATAN & MULTIPROFESI
Standar Toolbar Metode Input Langkah 8 & 9 (Seragam)
Diagnosis (sesuai hak akses/ login); pilih: dropdown; dokter, perawat, gizi, apoteker, fisioterpis, psikologi, Rohaniawan.
Manual:
Pengisian langsung oleh DPJP, Perawat/Ners, atau PPA lain sesuai kewenangan klinis (SPK/RKK).
Dilengkapi validasi format klinis (kelengkapan field wajib, format tanggal/angka/satuan baku, serta pencegahan entri kosong pada item inti) dan stempel identitas pencatat + timestamp.
Master (Dropdown):
Pemilihan cepat dari katalog terstandar: ICD-10 & ICD-9-CM Bedah, Katalog Diagnosis Keperawatan (SDKI), Luaran/Output Keperawatan (SLKI), Intervensi Keperawatan (SIKI), Diagnosis Gizi (IDNT), DRP, Formularium Obat RS / Fornas, Master Tindakan, dan Paket Edukasi.
Mendukung pencarian kata kunci maupun kode agar pemilihan cepat dan konsisten untuk pelaporan, asuhan, serta pengkodean klaim.
Bantuan AI (Clinical Decision Support):
Menyusun draf usulan diagnosis medis/diferensial, draf diagnosis keperawatan (SDKI), target luaran/output (SLKI), dan intervensi keperawatan (SIKI), rekomendasi jadwal/persiapan pra-operasi, materi edukasi perawatan luka, dan ringkasan SOAP secara otomatis berdasarkan data terverifikasi dari Langkah 1–7.
Aturan Keamanan & Kendali Klinis AI:
Selalu berstatus Draf Usulan dan wajib ditinjau/disetujui oleh DPJP/PPA/Perawat berwenang sebelum tersimpan sebagai catatan klinis resmi.
Menampilkan ringkasan rujukan data dari Langkah 1–7 yang digunakan untuk menyusun draf, serta peringatan bila ada data pendukung yang belum lengkap.
Jejak Mode Input (Input Provenance): Setiap isian mencatat sumber pengisian (Manual, Master, atau Bantuan AI [Disetujui PPA/Perawat]) untuk mendukung audit trail dan kendali mutu.
Lapis 1 — Penetapan Diagnosis Medis, Diagnosis Keperawatan & Diagnosis Pendamping
1. Diagnosis Medis (ICD-10 Bedah):
Diagnosis Kerja Utama (Dropdown + Pencarian ICD-10):
Hernia Inguinalis / Femoralis / Umbilikalis (K40–K42)
Apendisitis Akut / Kronis (K35–K37)
Kolelitiasis / Kolesistitis (K80–K81)
Hemoroid / Fistula Ani / Abses Perianal (K64 / K60 / K61)
Tumor Jinak Kulit / Lipoma / Ateroma / Kista (D17 / L72)
Tumor / Neoplasma Mammae (D24 / C50)
Ulkus Diabetikum / Infeksi Jaringan Lunak / Selulitis (E11.6 / L03)
Diagnosis Lainnya (Pencarian Kode & Deskripsi ICD-10)
Atribut Tambahan Diagnosis Medis:
Sisi Anatomi (Laterality): Kanan (Dextra) | Kiri (Sinistra) | Bilateral | Tidak Berlaku.
Status Kepastian: Diagnosis Kerja | Diagnosis Banding.
Diagnosis Sekunder / Komorbid & Komplikasi: Multi-select / pencarian ICD-10 untuk kondisi penyerta (misal: Diabetes Melitus, Hipertensi, Anemia, Gangguan Koagulasi) yang memengaruhi risiko perioperatif dan pengelompokan kasus.
2. Diagnosis Keperawatan, Luaran (Output) & Intervensi + PPA Pendamping:
Tab Diagnosis & Rencana Asuhan Keperawatan (SDKI – SLKI – SIKI):
Diagnosis Keperawatan (SDKI): Pemilihan diagnosis aktif (misal: Nyeri Akut, Gangguan Integritas Kulit/Jaringan, Ansietas Pra-Operasi, Risiko Infeksi, Risiko Perdarahan), disertai data mayor/minor penunjang yang ditarik dari pengkajian/hasil penunjang dan status diagnosis (Aktif / Baru / Teratasi / Berisiko).
Output / Luaran Keperawatan (SLKI): Penetapan luaran terukur beserta ekspektasi (Meningkat, Menurun, Membaik) dan kriteria hasil/target waktu (misal: Tingkat Nyeri menurun dalam 24 jam, Integritas Kulit dan Jaringan meningkat).
Intervensi Keperawatan (SIKI): Penyusunan tindakan keperawatan terstandar mencakup Observasi, Terapeutik (termasuk perawatan luka/persiapan tindakan), Edukasi, dan Kolaborasi, yang langsung terhubung ke CPPT Perawat (SOAP) dan Rencana Tata Laksana (Lapis 1).
Tab Diagnosis Gizi (IDNT):
Pencatatan masalah gizi terstandar dalam format PES (Problem, Etiology, Sign/Symptoms) yang terhubung ke asuhan gizi/ADIME.
Tab Masalah Terkait Obat / DRP (Drug-Related Problems):
Pencatatan potensi atau aktual masalah terapi obat (misal: interaksi obat, duplikasi terapi, risiko perdarahan akibat antikoagulan/antiplatelet, ketidaktepatan dosis atau alergi) yang terhubung ke telaah farmasi/PKPO.
Lapis 2 — Klasifikasi Kasus, Urgensi Bedah & Prioritas Asuhan Keperawatan
Klasifikasi Kasus / Urgensi Bedah (Dropdown):
Konservatif / Non-Operatif
Tindakan Bedah Minor di Poliklinik
Rencana Operasi Elektif (IBS)
Operasi Urgensi / Cito (Rawat Inap Segera)
Prioritas & Fokus Asuhan Keperawatan per Klasifikasi:
Menentukan fokus pengawasan perawat (misal: pemantauan nyeri/infeksi/kepatuhan terapi pada kasus konservatif; mini time-out, perawatan luka, dan edukasi rumah pada bedah minor; kesiapan puasa, edukasi pra-bedah, dan manajemen ansietas pada elektif; stabilisasi kondisi, serah terima cepat, dan persiapan darurat pada kasus urgensi/cito).
Kelengkapan Operasional & Trigger Otomatis:
Catatan Indikasi / Dasar Klasifikasi: Ringkasan alasan klinis penentuan tingkat urgensi, pilihan terapi konservatif, serta fokus asuhan keperawatan.
Trigger Alur Lanjutan:
Konservatif / Non-Operatif → Mengarahkan ke rencana terapi medikamentosa/perawatan konservatif, intervensi keperawatan (SIKI), edukasi, dan jadwal kontrol.
Tindakan Bedah Minor di Poliklinik → Mengaktifkan alur tindakan poli, penandaan lokasi bila perlu, informed consent tindakan minor, asuhan keperawatan peri-prosedural, dan pemakaian BMHP/tarif poli.
Rencana Operasi Elektif (IBS) → Mengaktifkan modul penjadwalan operasi elektif, persiapan pra-bedah/anestesi, rencana asuhan keperawatan pra-operasi, dan rencana rawat/masuk sesuai jadwal.
Operasi Urgensi / Cito (Rawat Inap Segera) → Mengaktifkan penanda Prioritas Tinggi / Cito, alur transfer/rawat inap segera, koordinasi IBS/anestesi darurat, serah terima asuhan keperawatan darurat, dan pencatatan persetujuan tindakan sesuai kondisi urgensi.
LANGKAH 9. RENCANA DAN PELAKSANAAN ASUHAN — CPPT MULTIPROFESI, TINDAKAN POLI & BILLING
Lapis 1 — Rencana Tata Laksana, Asuhan Keperawatan, Peresepan Elektronik, Penjadwalan Operasi (IBS) & Edukasi
1. Kategori Rencana Asuhan (Dropdown Utama / Tab Navigasi):
Rencana Tindak Lanjut Utama
Rencana Asuhan Keperawatan & PPA Pendamping (SDKI–SLKI–SIKI / ADIME / DRP)
Terapi Farmakologis / E-Resep
Penjadwalan Operasi (IBS)
Edukasi Pasien & Keluarga
Jadwal Kontrol & Penunjang Lanjutan
2. Rencana Tindak Lanjut Utama:
Dropdown Pilihan (otomatis tersinkronisasi dengan Klasifikasi Kasus & Urgensi Bedah dari Langkah 8):
Rawat Jalan / Kontrol Rawat Luka
Penjadwalan Operasi Elektif (Booking IBS)
Tindakan Operasi Cito / Segera (Transfer IGD / IBS)
Rawat Inap / Persiapan Pre-Op di Ruangan (memicu otomatis Surat Perintah Rawat Inap / SPRI)
Konsul / Rujuk Internal (Antar-Poli / Spesialis Lain)
Rujuk Eksternal (RS Jejaring / Faskes Lebih Tinggi) (memicu form Resume Rujukan & integrasi Sisrute/BPJS)
Selesai Perawatan / Sembuh (Tidak Perlu Kontrol)
3. Rencana Asuhan Keperawatan & PPA Pendamping (Integrasi Langkah 8):
Rencana Asuhan Keperawatan (SDKI – SLKI – SIKI): Menarik diagnosis keperawatan aktif dari Langkah 8, menetapkan luaran/output terukur (SLKI) beserta target waktu, dan menyusun tindakan keperawatan (SIKI: Observasi, Terapeutik, Edukasi, Kolaborasi) yang langsung muncul di form CPPT Perawat maupun lembar serah terima rawat inap/IBS.
Sinkronisasi Gizi & Farmasi Klinis: Menarik target preskripsi diet (ADIME) dan rencana penyelesaian masalah obat (DRP) agar selaras dengan instruksi medis dan e-Resep.
4. Terapi Farmakologis / E-Resep (Integrasi Bab PKPO):
Dropdown Status Terapi:
Diberikan Resep Rawat Jalan
Tindakan / Injeksi / Obat Habis Pakai di Poli
Instruksi Penghentian / Penyesuaian Obat Pra-Operasi (Misal: Stop Antikoagulan/Antiplatelet, Tunda OAD)
Tidak Diberikan Terapi Farmakologis
Fitur & Logika Sistem E-Resep:
Form Input Terstruktur: Pencarian Obat (Formularium RS / Fornas), Dosis, Rute, Signa (Frekuensi), Jumlah, Durasi, dan Instruksi Khusus (Sebelum/Sesudah Makan).
Clinical Decision Support System (CDSS): Pop-up alert otomatis untuk Interaksi Obat (Drug-Drug Interaction), Riwayat Alergi Pasien, Duplikasi Terapi, Penyesuaian Dosis/Fungsi Ginjal-Hati, serta penanda otomatis obat kategori High Alert / LASA.
Audit Trail & Integrasi Billing (PKPO 5 & 6): Rekaman timestamp order dokter, timestamp telaah resep oleh apoteker, timestamp serah terima obat ke pasien, tarif satuan otomatis, serta sinkronisasi langsung ke RME dan tagihan kasir/klaim (paket INA-CBGs untuk BPJS atau tagihan kasir/penjamin untuk Umum/Asuransi Swasta).
5. Modul Penjadwalan Operasi (Integrasi IBS — Bab PAB & SKP 4):
Muncul otomatis (conditional form) jika dipilih Rencana Operasi Elektif atau Cito:
Klasifikasi Urgensi & Ruang: Dropdown Elektif | Cito (Emergensi) dan Jenis Kamar Operasi (OK Bersih / Non-Infeksius | OK Infeksius).
Nama Rencana Tindakan Operasi: Pencarian terstandar kode ICD-9-CM + Free-text spesifikasi sisi/lokasi anatomi (Kanan / Kiri / Bilateral).
Perkiraan Durasi Operasi: Input angka dalam menit/jam (untuk mengunci slot jadwal kamar operasi secara otomatis).
Jenis Anestesi: Dropdown Lokal | Regional (Spinal/Epidural) | General Anestesi (GA) | Sedasi. (Jika Regional/GA/Sedasi, otomatis membuat tiket Konsul Pra-Anestesi untuk Dokter Sp.An — PAB 4).
Kebutuhan Darah (Integrasi Bank Darah): Dropdown Tidak Ada | Siapkan / Crossmatch (PRC / WB / TC — input jumlah kolf) (otomatis mengirim permintaan ke Unit Transfusi Darah).
Instruksi Persiapan Pra-Bedah: Input terstruktur Instruksi Puasa (jam mulai puasa makan padat & cairan jernih), Profilaksis Antibiotik, serta daftar obat rutin yang harus dihentikan/dilanjutkan.
Tombol Aksi & Dokumen Legal (PAB & SKP):
[Cetak / Kirim Surat Pengantar Operasi & Booking IBS]
[Form Asesmen Pra-Bedah & Penandaan Lokasi Operasi (Site Marking)] (SKP 4)
[TTE Informed Consent Tindakan Bedah & Anestesi] (PAB 7.1)
[Checklist Persiapan Pra-Bedah]
6. Edukasi Pasien & Keluarga (Standar Bab KE & PAB STARKES):
Auto-Pull Hambatan Edukasi (KE 2): Menampilkan ringkasan status bahasa, pendengaran, penglihatan, dan tingkat pendidikan dari pengkajian awal.
Multi-select Dropdown Topik Edukasi:
Perawatan Luka di Rumah & Pencegahan Infeksi
Informasi Prosedur Operasi, Risiko, Komplikasi & Alternatif Tindakan (PAB)
Persiapan Pra-Operasi (Puasa, Mandi Antiseptik / Chlorhexidine, Penghentian Obat)
Penggunaan Obat yang Aman & Efek Samping (PKPO)
Diet / Nutrisi Pemulihan Pasca-Tindakan
Tanda Bahaya (Red Flags) Kapan Harus Segera ke IGD
Metode & Media Edukasi (KE 4): Multi-select Penjelasan Lisan | Demonstrasi / Simulasi | Leaflet / Brosur | Video Edukasi.
Evaluasi Pemahaman / Teach-Back (KE 5): Dropdown wajib diisi: Pasien/Keluarga Mampu Menjelaskan Ulang | Mampu Mendemonstrasikan | Perlu Re-Edukasi.
Tombol Aksi & Repositori:
[Simpan & Ekspor PDF Bukti Edukasi] — dilengkapi Tanda Tangan Elektronik (TTE) Pasien/Keluarga (beserta nama & hubungan dengan pasien) dan Edukator (Dokter/Perawat), yang otomatis tersimpan ke repositori Dokumen Bukti Elemen Penilaian KE dengan timestamp valid.
7. Jadwal Kontrol & Penunjang Lanjutan (Integrasi Bab AKP):
Dropdown Waktu Kontrol:
3 Hari (Evaluasi Luka / Kondisi Klinis)
7 Hari (Angkat Jahitan / Evaluasi Terapi / Baca Hasil PA)
14 Hari
30 Hari (Kontrol Rutin / Penyakit Kronis)
Sesuai Jadwal Operasi
Pilih Tanggal Manual (Calendar Picker)
Order Penunjang Sebelum Kontrol (Opsional): Multi-select order Laboratorium / Radiologi yang dijadwalkan untuk H-1 atau hari-H sebelum pasien masuk ruang periksa saat kontrol berikutnya.
Otomatisasi Sistem (AKP 5):
Terhubung otomatis ke pembuatan Surat Kontrol / e-SKDP (BPJS/Umum).
Otomatis memesan slot antrean pada jadwal praktik dokter yang bersangkutan (terintegrasi Anjungan Pendaftaran Mandiri / APM dan Mobile JKN) serta mengirim notifikasi pengingat jadwal ke pasien.
Lapis 2 — Catatan Perkembangan Pasien Terintegrasi (CPPT — Format SOAP / ADIME) & Dukungan Input Multi-Perangkat
1. Identitas Pelaksana (PPA) & Tata Kelola Verifikasi:
Dropdown Profesi PPA:
Dokter (DPJP Utama / DPJP Pendamping / Dokter Ruangan)
Perawat / Ners
Apoteker
Nutrisionis / Dietisien
Fisioterapis
Tenaga Kesehatan Lain sesuai SPK & RKK (misal: Bidan, Terapis Wicara, Okupasi Terapis, Penata Anestesi)
Identitas & Otoritas Pencatat: Otomatis terisi Nama PPA, NIP/NIK/ID Pegawai, Unit/Ruangan, dan peran saat pengisian (Pencatat Langsung vs Entri atas Instruksi/Delegasi sesuai kewenangan klinis).
Dropdown Status CPPT:
Draft (tersimpan sementara, belum masuk antrean verifikasi resmi atau masih dalam penyusunan)
Menunggu Verifikasi DPJP (batas waktu verifikasi kurang dari atau sama dengan 24 jam) (otomatis muncul di daftar tugas DPJP beserta hitung mundur / indikator SLA kurang dari atau sama dengan 24 jam)
Terverifikasi / Final (terkunci dari penghapusan/pengubahan langsung)
Autentikasi, Jejak Waktu & Aturan Koreksi:
Dilengkapi stempel tanggal-waktu otomatis (server timestamp) saat dibuat, diajukan, dan diverifikasi oleh DPJP.
Dilengkapi Tanda Tangan Elektronik (TTE) / QR / Barcode terverifikasi yang memuat identitas penandatangan dan status keabsahan dokumen.
Aturan Koreksi / Addendum Tanpa Menghapus Catatan Asli: Entri Terverifikasi / Final tidak dapat diedit atau dihapus. Koreksi dilakukan melalui fitur Tambah Addendum / Catatan Koreksi yang menambahkan blok baru terhubung ke catatan asal, mewajibkan Alasan Koreksi, mencatat identitas dan timestamp pengoreksi, serta menjaga catatan awal tetap utuh dan terbaca.
2. Struktur Konten CPPT (Format SOAP & ADIME):
Mode SOAP (default untuk Dokter, Perawat/Ners, dan PPA klinis terkait):
S (Subjektif): Keluhan utama, riwayat gejala terbaru, respons nyeri/keluhan pasien.
O (Objektif): Tanda vital, pemeriksaan fisik terfokus, skor klinis/nyeri/risiko jatuh, kondisi luka/drain/balutan (untuk keperawatan), dan ringkasan hasil laboratorium/penunjang terbaru (dengan tombol tarik data otomatis).
A (Asesmen): Analisis kondisi klinis terkini, perkembangan masalah medis/keperawatan/PPA, dan evaluasi respons terapi. Untuk Perawat / Ners, memuat Diagnosa Keperawatan (SDKI) aktif beserta statusnya serta Output / Luaran Keperawatan (SLKI) yang ditargetkan/dievaluasi.
P (Plan / Tata Laksana & Instruksi PPA): Rencana lanjutan, penyesuaian terapi/asuhan, serta Instruksi / Rekomendasi PPA yang ditujukan ke tim asuhan atau DPJP. Untuk Perawat / Ners, memuat Intervensi Keperawatan (SIKI) (Observasi, Terapeutik, Edukasi, Kolaborasi) dan pelaporan/koordinasi lanjutan.
Mode ADIME (default untuk Nutrisionis / Dietisien, dengan opsi beralih format bila diperlukan sesuai kebijakan RS):
A (Assessment): Antropometri, biokimia/lab gizi, klinis/fisik terkait gizi, riwayat asupan diet, dan skrining/status gizi.
D (Diagnosis Gizi): Pernyataan masalah gizi terstandar (PES — Problem, Etiology, Sign/Symptoms).
I (Intervention): Preskripsi diet, bentuk makanan, kebutuhan energi/protein/cairan, rute pemberian, dan edukasi gizi.
M & E (Monitoring & Evaluation): Indikator pemantauan asupan, toleransi gastrointestinal, berat badan/lab, dan target evaluasi.
Riwayat Kronologis Terintegrasi: Tampilan feed kronologis lintas-PPA agar seluruh pemberi asuhan dapat membaca perkembangan pasien secara utuh dalam satu alur.
Lapis 3 (atau Sub-Bagian Operasional) — Tindakan Poliklinik Bedah, Sinkronisasi Billing & Panel Pendukung Kanan
1. Tindakan Poliklinik Bedah & Kode ICD-9-CM (Integrasi KPS, SKP 4, SIKI & MRMIK):
Pelaksana & Validasi Kewenangan (SPK/RKK):
Dropdown Pelaksana: Dokter DPJP | Dokter Umum / Residen (dengan Supervisi) | Perawat / Ners.
Sistem memverifikasi kesesuaian tindakan dengan Rincian Kewenangan Klinis (RKK) pelaksana (misal: tindakan invasif/eksisi/insisi oleh dokter berwenang; perawatan luka/aff hecting/perawatan kateter atau drain sesuai RKK/delegasi keperawatan).
Master Tindakan Poli Bedah & Kode ICD-9-CM (Multi-entry):
Perawatan Luka Sederhana / Sedang / Kompleks [Necrotomy / Debridement]
Angkat Jahitan [Aff Hecting]
Insisi & Drainase Abses
Ekstirpasi / Eksisi Tumor Jinak [Lipoma / Ateroma / Klavus / Kista]
Ekstraksi Kuku [Rosser Plasty / Partial-Total Nail Avulsion]
Sirkumsisi / Biopsi Insisi-Eksisi / FNAB
Perawatan & Ganti Stoma / Kateter / Drain
Tidak Ada Tindakan Tambahan
Atribut Klinis & Keselamatan Tindakan:
Sisi Anatomi (Laterality): Kanan (Dextra) | Kiri (Sinistra) | Bilateral | Median / Tidak Terkait Sisi (sinkron dengan penetapan sisi diagnosis di Langkah 8) + free-text regio tubuh.
Jumlah Tindakan / Lesi: Input angka (default 1) untuk tindakan multipel.
Mini Time-Out Poli (SKP 4): Checklist verifikasi Benar Pasien, Benar Tindakan, Benar Sisi/Lokasi, dan Kesiapan Alat/BMHP sebelum tindakan invasif/prosedural dimulai.
Sinkronisasi Keperawatan & Spesimen PA: Tindakan keperawatan yang dilakukan otomatis dapat ditautkan ke Intervensi Keperawatan (SIKI) dan CPPT SOAP Perawat; untuk tindakan Eksisi / Ekstirpasi / Biopsi, tersedia pemicu cepat Kirim Jaringan ke Patologi Anatomi (PA).
2. Sinkronisasi Tarif, Stok BMHP & Billing Kasir (Real-Time):
Penyesuaian Skema Penjamin Otomatis:
Pasien BPJS Kesehatan: Memetakan diagnosis (ICD-10) dan tindakan (ICD-9-CM) ke estimasi tarif paket klaim INA-CBGs, sekaligus menyimpan tarif riil RS (shadow billing) di latar belakang untuk kendali mutu dan analisis biaya (casemix).
Pasien Umum / Asuransi Swasta: Menarik tarif master rumah sakit yang terurai ke dalam Jasa Sarana, Jasa Medis Pelaksana, dan rincian Bahan Medis Habis Pakai (BMHP) sesuai tindakan (set steril, kassa, benang jahit, bisturi, anestesi lokal).
Kontrol Stok & Akumulasi Tagihan:
Pemakaian BMHP dapat disesuaikan jumlah aktualnya di poli dan otomatis mengurangi stok inventaris depo/ruang tindakan.
Seluruh biaya tindakan, pemeriksaan penunjang, dan e-Resep terakumulasi secara real-time ke sistem kasir/billing dengan status Draft / Berjalan selama kunjungan berlangsung, lalu berubah menjadi Siap Bayar / Final saat penutupan layanan poli.
3. Panel Pendukung Sisi Kanan (Contextual Right-Sidebar: Regulasi, Informed Consent & Multi-Upload):
Konten panel sisi kanan menyesuaikan secara kontekstual berdasarkan tindakan dan klasifikasi kasus yang dipilih:
(1) Menu Regulasi & Panduan Klinis (PPK & SOP): Menampilkan Panduan Praktik Klinis (PPK) Bedah dan SOP Tindakan terkait dalam format PDF, dilengkapi Hover Preview (ringkasan indikasi, kontraindikasi, dan langkah utama saat kursor diarahkan ke judul dokumen).
(2) Formulir Informed Consent Otomatis (HPK 2 & PAB 7.1): Menyediakan draf Persetujuan Tindakan Kedokteran (serta opsi Penolakan Tindakan) yang otomatis terisi identitas pasien, dokter pemberi informasi, jenis tindakan, risiko, komplikasi, dan alternatif tindakan—mendukung cetak langsung maupun Tanda Tangan Elektronik (TTE) pasien/wali, dokter, dan saksi.
(3) Brosur Edukasi Perawatan Luka & Persiapan Operasi (Berbantuan AI): Menghasilkan brosur edukasi siap cetak/kirim yang selaras dengan topik edukasi di Lapis 1, dengan tombol Bantuan AI untuk menyesuaikan bahasa instruksi berdasarkan kondisi klinis pasien (misal: luka pasca-debridement pada pasien dengan komorbid diabetes).
(4) Menu Unggah Dokumen Pendukung Multi-File (MRMIK): Mendukung unggah banyak file sekaligus (foto klinis luka before-after serta hasil USG, CT-Scan, Rontgen, atau PA eksternal), menetapkan nama file otomatis sebagai judul dokumen, mencatat fase/metadata klinis, dan menyediakan fitur lihat, cetak, serta ekspor ke PDF untuk kebutuhan dokumentasi dan audit.
Tabel Master Tindakan Poliklinik Bedah (Langkah 9)
Berikut adalah master tindakan poliklinik bedah untuk konfigurasi katalog tindakan, pemetaan kode ICD-9-CM, hak akses pelaksana berdasarkan SPK/RKK, komponen Bahan Medis Habis Pakai (BMHP) utama untuk billing serta pemotongan stok, dan pemicu dokumen pendukung pada Panel Pendukung Sisi Kanan.
| Nama Tindakan Poli Bedah | Kode ICD-9-CM (Acuan) | Pelaksana Berwenang (SPK/RKK) | Komponen BMHP Utama (Billing & Stok) | Pemicu Dokumen Pendukung & Alur Sistem |
| Perawatan Luka Sederhana (irigasi & ganti balutan luka bersih/terkontrol) | 96.59 / 93.57 (irigasi/balutan luka) | Perawat / Ners (mandiri sesuai RKK) atau Dokter | Kassa steril, larutan pencuci luka (NaCl 0,9% / antiseptik), underpad, sarung tangan bersih/steril, plester/fiksasi | • PPK/SOP: SOP Perawatan Luka /  /  / • Edukasi: Brosur perawatan luka di rumah & tanda infeksi (AI) /  /  / • Multi-Upload: Foto klinis luka kontrol /  /  / • Sinkronisasi: Tautan intervensi keperawatan (SIKI) & CPPT SOAP |
| Perawatan Luka Sedang / Kompleks [Necrotomy / Debridement] | 86.22 (excisional debridement) atau 86.28 (non-excisional debridement) | Dokter (Sp.B / Dokter Berwenang); Perawat / Ners (asistensi / perawatan lanjutan sesuai RKK) | Set debridement/nekrotomi steril, pisau bedah/kuret steril, kassa steril, cairan irigasi/antiseptik, wound dressing khusus/kassa absorbent, sarung tangan steril, anestesi topikal/lokal (bila perlu), underpad | • PPK/SOP: PPK Ulkus/Infeksi Luka & SOP Debridement /  /  / • Persetujuan: Informed Consent tindakan bedah minor + Mini Time-Out (SKP 4) /  /  / • Edukasi: Perawatan luka, pencegahan infeksi & red flags IGD /  /  / • Multi-Upload: Foto luka before-after |
| Angkat Jahitan [Aff Hecting] | 97.83 (abdomen), 97.84 (trunk/badan), 97.38 (kepala/leher), 97.43 (thorax) | Perawat / Ners (mandiri sesuai RKK) atau Dokter | Set aff hecting steril (gunting angkat jahitan & pinset anatomis/chirurgis), kassa steril, antiseptik/NaCl 0,9%, plester/kassa penutup, sarung tangan steril | • PPK/SOP: SOP Pelepasan Jahitan (Aff Hecting) /  /  / • Edukasi: Perawatan pasca-angkat jahitan & red flags /  /  / • Multi-Upload: Foto kondisi luka pasca-angkat jahitan |
| Insisi & Drainase Abses | 86.04 (insisi & drainase kulit/subkutan); 49.01 (abses perianal) | Dokter (Sp.B / Dokter Berwenang); Perawat / Ners (asistensi & mini time-out) | Set bedah minor steril, bisturi/surgical blade, anestesi lokal (lidokain + spuit), kassa steril, gauze packing / penrose drain (bila dipasang), antiseptik, sarung tangan steril, underpad | • PPK/SOP: PPK Abses & SOP Insisi Drainase /  /  / • Persetujuan: Informed Consent tindakan bedah minor + Mini Time-Out (SKP 4) /  /  / • Edukasi: Perawatan luka drainase, jadwal ganti balutan & tanda infeksi /  /  / • Multi-Upload: Foto klinis pra/pasca-insisi |
| Ekstirpasi / Eksisi Tumor Jinak [Lipoma / Ateroma / Klavus / Kista] | 83.39 / 83.49 (eksisi lesi jaringan lunak) atau 86.21 (eksisi kista) | Dokter (Sp.B / Dokter Berwenang); Perawat / Ners (asistensi & mini time-out) | Set bedah minor steril, anestesi lokal (lidokain + spuit), benang jahit absorbable & non-absorbable dengan jarum, bisturi, kassa steril, antiseptik, sarung tangan steril, pot/formalin spesimen PA (bila dikirim) | • PPK/SOP: PPK Tumor Jinak Kulit/Jaringan Lunak & SOP Eksisi /  /  / • Persetujuan: Informed Consent tindakan + Mini Time-Out (SKP 4) /  /  / • Edukasi: Perawatan luka operasi & jadwal kontrol/baca hasil PA /  /  / • Trigger PA & Multi-Upload: Order Patologi Anatomi + foto spesimen/luka |
| Ekstraksi Kuku [Rosser Plasty / Partial-Total Nail Avulsion] | 86.23 (pencabutan kuku/bantalan kuku) atau 86.27 (debridement kuku) | Dokter (Sp.B / Dokter Berwenang); Perawat / Ners (asistensi) | Set ekstraksi kuku steril, anestesi lokal (digital block tanpa epinefrin sesuai protokol), kassa steril, antiseptik/NaCl 0,9%, tulle/dressing non-adheren, perban/fiksasi, sarung tangan steril | • PPK/SOP: SOP Ekstraksi Kuku / Rosser Plasty /  /  / • Persetujuan: Informed Consent tindakan bedah minor + Mini Time-Out (SKP 4) /  /  / • Edukasi: Elevasi jari/ekstremitas, perawatan luka & tanda infeksi /  /  / • Multi-Upload: Foto klinis pra/pasca-tindakan |
| Sirkumsisi / Biopsi Insisi-Eksisi / FNAB | 64.0 (sirkumsisi); 86.11 (biopsi tertutup kulit/subkutan) atau 85.12 (biopsi eksisi mammae) | Dokter (Sp.B / Dokter Berwenang); Perawat / Ners (asistensi) | Set sirkumsisi/biopsi/FNAB steril, anestesi lokal, spuit & jarum aspirasi/biopsi, benang jahit absorbable (untuk sirkumsisi/biopsi terbuka), kassa steril, antiseptik, slide kaca/wadah spesimen PA/sitologi | • PPK/SOP: SOP Tindakan / Biopsi / FNAB /  /  / • Persetujuan: Informed Consent tindakan + Mini Time-Out (SKP 4) /  /  / • Edukasi: Perawatan luka/area tindakan, pembatasan aktivitas & hasil PA /  /  / • Trigger PA & Multi-Upload: Order PA/Sitologi + dokumen penunjang |
| Perawatan & Ganti Stoma / Kateter / Drain | 57.95 (ganti kateter urin); 97.16 (ganti balutan/tampon/drain); 97.82 (aff drain abdomen) | Perawat / Ners (sesuai RKK/kompetensi) atau Dokter | Kateter/kantong stoma/kantong urin baru (sesuai kebutuhan), jelly lubrikan, aquades balon kateter, spuit, kassa steril, antiseptik/NaCl 0,9%, plester/fiksasi, sarung tangan | • PPK/SOP: SOP Perawatan Stoma / Kateter / Drain /  /  / • Edukasi: Kebersihan selang/stoma, pencegahan sumbatan/infeksi & red flags /  /  / • Multi-Upload: Foto kondisi stoma/lokasi insersi selang /  /  / • Sinkronisasi: Tautan intervensi keperawatan (SIKI) & CPPT SOAP |
| Tidak Ada Tindakan Tambahan | (Kosong / Tidak ada kode ICD-9-CM tindakan) | Dokter / Perawat / PPA (sesuai alur layanan) | Tidak ada BMHP tindakan (hanya bila ada pemakaian alat/bahan pemeriksaan rutin) | • Alur Lanjutan: Mengarah langsung ke rencana terapi/e-Resep, edukasi, jadwal kontrol, atau rujukan sesuai Lapis 1 |

Catatan Penerapan di Sistem RME
Fleksibilitas Kode ICD-9-CM: Daftar di atas menyajikan kode acuan umum yang digunakan pada pengkodean prosedur klinis; tim koder & unit rekam medis/casemix rumah sakit dapat menyesuaikan pemetaan sub-kode spesifik sesuai kebijakan internal dan aturan klaim yang berlaku.
Validasi RKK & Sisi Anatomi: Jika pengguna memilih pelaksana Perawat / Ners untuk tindakan yang mensyaratkan kewenangan dokter (seperti Eksisi Tumor atau Insisi Abses), sistem menampilkan peringatan validasi RKK dan mengarahkan ke peran Asistensi Tindakan bila memang mendampingi dokter.
Sinkronisasi Billing: Setiap item BMHP pada tabel ini dapat diatur kuantitas standarnya per tindakan, lalu disesuaikan jumlah pemakaian aktualnya sebelum masuk ke rincian kasir/billing atau dicatat dalam shadow billing untuk pasien penjamin paket.
3. Dukungan Input Multi-Perangkat & Ketahanan Operasional:
Adaptasi Tampilan per Perangkat:
Desktop / Laptop: Tampilan split-view (panel kiri: ringkasan profil pasien, TTV, hasil lab & CPPT sebelumnya; panel kanan: form SOAP/ADIME lengkap, panel verifikasi DPJP, dan batch verification).
Tablet (Ronde Bangsal / Poli): Tata letak responsif dengan tombol aksi besar, quick-pick template/frasa klinis, dan input tanda tangan/verifikasi sentuh.
Smartphone: Fokus pada antrean verifikasi DPJP (peringatan SLA ≤ 24 jam), notifikasi real-time, pembacaan CPPT lintas-PPA, dan verifikasi cepat yang aman.
Dukungan Koneksi & Keamanan Perangkat:
Penyimpanan Draf & Sinkronisasi: Auto-save berkala serta antrean sinkronisasi lokal terenkripsi (local draft queue) bila jaringan bangsal/gedung tidak stabil, dengan penanda status sinkronisasi yang jelas.
Keamanan Akses: Sesi pengguna terikat akun individu (bukan akun bersama), auto-lock saat idle di perangkat bersama, dan log audit akses/perubahan.
1. Spesifikasi Antarmuka & Dukungan Input Multi-Perangkat (Multi-Device Engine)
Perangkat memilih otomatis mode,
Modul CPPT SOAP Terintegrasi dirancang dengan prinsip Responsive Touch-First UI agar dapat dioperasikan secara optimal di PC/Desktop ruangan, Tablet (Android/iPad), maupun Ponsel Android petugas saat visite maupun pelayanan Poli Spesialis Bedah:
• Mode 1 — Pengetikan Standar (Keyboard & Auto-Complete Medis): Mendukung shortcut teks cepat (smart-phrases bedah & perawatan luka), kamus istilah medis otomatis, serta penarikan data langsung dari langkah sebelumnya (Langkah 1–8).
• Mode 2 — Layar Sentuh Tablet & Ponsel Android (Touch-Optimized UI): Tombol aksi minimal berukuran 48×48 px, tata letak 1 kolom adaptif pada layar vertikal, dukungan voice-to-text (dikte suara bahasa Indonesia/istilah medis), serta quick-tap chips untuk keluhan dan status lokalis rutin.
• Mode 3 — Input Tulisan Tangan Stylus / Pena Digital (ICR / Handwriting-to-Text): Menyediakan kanvas tulis bebas (Stylus Ink Canvas) di dalam setiap kolom S, O, A, P menggunakan Pointer Events API. Dilengkapi mesin pengenalan tulisan tangan (Intelligent Character Recognition / ICR) yang mengonversi coretan pena digital menjadi teks terstruktur secara real-time maupun on-demand (tombol 'Konversi ke Teks'), sambil tetap menyimpan salinan coretan asli di log audit bila diperlukan.
2. Struktur Form CPPT Terintegrasi (Format SOAP & Tanda Tangan QR Code / Barcode Otomatis)
Setiap baris entri CPPT dirender dalam bentuk Tabel Terstruktur 2 Kolom dengan header identitas otomatis yang terkunci (immutable setelah final) untuk memenuhi standar akreditasi STARKES (PP 2.1 & KPS):
| Komponen / Kolom | Rincian Data, Fungsionalitas & Otomasi Sistem (Poli Spesialis Bedah) |
| Header Otomatis Entri CPPT | • Hari, Tanggal, Bulan, Tahun: Terisi otomatis dari server timestamp (format: Selasa, 01 Desember 2026). / • Waktu (Jam & Menit): Terisi otomatis saat mulai entri dan dikunci saat simpan (09:34 WIB). / • Identitas Petugas (PPA): Nama lengkap beserta gelar, Profesi (Dokter DPJP Sp.B / Perawat / Apoteker / Nutrisionis / Fisioterapis), dan Nomor SIP/STR aktif sesuai hak akses SPK/RKK. / • Status Verifikasi: Draft | Menunggu Verifikasi DPJP (Timer mundur 24 jam) | Terverifikasi. |
| S — Subjektif | • Keluhan Utama & Tambahan: Ditarik otomatis dari anamnesis awal (Langkah 3) dan dapat diperbarui (keluhan benjolan/massa, nyeri perut/luka, mual/muntah, gangguan BAB/BAK, demam, atau evaluasi pasca-operasi). / • Evaluasi Kepatuhan & Persiapan Pra-Bedah: Status kepatuhan minum obat (antibiotik/analgetik), kepatuhan penghentian obat pengencer darah (antikoagulan/antiplatelet), status puasa pra-operasi, dan kondisi balutan luka di rumah. / • Mode Input: Mendukung ketik manual, pilihan cepat (quick-chips), dikte suara, maupun tulisan tangan stylus. |
| O — Objektif | • Tanda-Tanda Vital (TTV) & Antropometri Otomatis: Ditarik otomatis dari Langkah 4 (TD, MAP, Nadi, RR, Suhu, SpO2, BB, TB, IMT, serta skor skala nyeri NRS). / • Pemeriksaan Fisik Bedah & Status Lokalis: Ringkasan pemeriksaan generalis, status lokalis (Look–Feel–Move, ukuran lesi dalam cm, klasifikasi luka bersih/terkontaminasi/infeksi), serta viewer diagram anatomi bertanda (Site Marking) dari Langkah 6. / • Ringkasan Penunjang Otomatis: Penarikan otomatis hasil terbaru dari Langkah 7 (Lab pra-bedah, USG, Rontgen, CT-Scan, Patologi Anatomi) beserta penanda merah jika terdapat Nilai Kritis. |
| A — Analisis | • Diagnosis Kerja Utama & Sekunder (ICD-10 Bedah): Diisi manual atau melalui master ICD-10, terintegrasi langsung dengan Langkah 8 dan dukungan bantuan AI. / • Evaluasi Klinis & Bantuan AI (CDSS): Penilaian perkembangan penyembuhan luka (membaik/menetap/infeksi), klasifikasi urgensi bedah (konservatif / bedah minor / operasi elektif / cito), kelayakan operasi, serta rekomendasi cerdas berbasis AI terkait penyesuaian terapi atau interaksi obat. |
| P — Plan (Rencana & Instruksi) | • Tindakan Poliklinik Bedah & Terapi Farmakologis: Tersinkronisasi langsung dengan Master Tindakan Poli (perawatan luka, aff hecting, insisi abses, eksisi tumor jinak), modul e-Resep, dan tagihan kasir. / • Penjadwalan Operasi (IBS) & Penunjang Lanjutan: Booking jadwal operasi elektif ke IBS, order lab/radiologi/PA lanjutan, atau konsultasi pra-anestesi. / • Edukasi Non-Farmakologis & Kontrol: Instruksi perawatan luka di rumah, diet TKTP, edukasi red flags ke IGD (terhubung ke tombol cetak PDF Bukti Edukasi KE), serta jadwal kontrol berikutnya (cetak formulir kontrol sesuai identitas pasien). Tersedia mode bantuan AI. |
| Kolom Pengesahan & Tanda Tangan Otomatis (QR Code / Barcode) | • Tanda Tangan Elektronik Otomatis (QR Code / Barcode): Saat petugas menekan tombol 'Simpan & Tanda Tangani', sistem membangkitkan QR Code / Barcode unik yang terenkripsi (memuat Hash ID dokumen, Nama Petugas, SIP/STR, Waktu Simpan, dan No. Kunjungan) sehingga keasliannya dapat dipindai (scan barcode) untuk verifikasi audit maupun klaim. / • Kolom Verifikasi DPJP (Maksimal 24 Jam): Khusus entri yang dibuat oleh PPA non-DPJP (Perawat, Apoteker, Dietisien, Fisioterapis), tersedia tombol 'Verifikasi & Tanda Tangan DPJP' yang membubuhkan QR Code/Barcode kedua beserta waktu verifikasi DPJP. |

3. Matriks Peran Profesional Pemberi Asuhan (PPA) dalam CPPT Poli Bedah
| Profesi PPA | Fokus Pencatatan dalam CPPT | Ketentuan Kewenangan & Akreditasi (KPS/PP/PAB) |
| Dokter (DPJP / Umum) | Asesmen bedah, status lokalis, indikasi operasi/tindakan, laporan tindakan bedah minor poli, serta rencana terapi. | Menulis pada format SOAP; melakukan verifikasi instruksi/asuhan PPA lain maksimal 24 jam sesuai kebijakan DPJP. |
| Perawat dan Ners | Asesmen/evaluasi keperawatan, observasi TTV & nyeri, pelaksanaan perawatan luka (wound care), asistensi tindakan minor, dan edukasi. | Mencatat sesuai kewenangan klinis keperawatan (SPK/RKK) secara tepat waktu dan objektif. |
| Apoteker | Telaah/rekonsiliasi obat, pemantauan terapi obat (PTO) khususnya antibiotik profilaksis/terapeutik, analgetik, dan antikoagulan. | Memastikan keamanan pengobatan pra- dan pasca-tindakan bedah. |
| Nutrisionis / Dietisien | Asesmen status gizi pra-bedah, diagnosis gizi, preskripsi diet tinggi kalori tinggi protein (TKTP) untuk penyembuhan luka. | Menggunakan format ADIME atau SOAP sesuai regulasi internal rumah sakit. |
| Fisioterapis / Nakes Lain | Asesmen mobilisasi dini pasca-operasi, latihan pernapasan pra-bedah, atau rehabilitasi fungsi gerak. | Hak akses CPPT diberikan sesuai Surat Penugasan Klinis (SPK) dan Rincian Kewenangan Klinis (RKK). |

4. Tindakan Poliklinik Bedah, Sinkronisasi Billing & Panel Pendukung Kanan
1. Tindakan Poliklinik Bedah & Kode ICD-9-CM (Integrasi KPS, SKP 4 & MRMIK):
Dropdown Pelaksana & Validasi Kewenangan (SPK/RKK):
Pilihan Pelaksana: Dokter DPJP | Dokter Umum / Residen (dengan Supervisi) | Perawat / Ners.
Sistem memfilter atau memberi peringatan otomatis sesuai Rincian Kewenangan Klinis (RKK) masing-masing profesi.
Master Tindakan Poli Bedah & Kode ICD-9-CM (Multi-entry):
Perawatan Luka Sederhana / Sedang / Kompleks [Necrotomy / Debridement]
Angkat Jahitan [Aff Hecting]
Insisi & Drainase Abses
Ekstirpasi / Eksisi Tumor Jinak [Lipoma / Ateroma / Klavus / Kista]
Ekstraksi Kuku [Rosser Plasty / Partial-Total Nail Avulsion]
Sirkumsisi / Biopsi Insisi-Eksisi / FNAB
Perawatan & Ganti Stoma / Kateter / Drain
Tidak Ada Tindakan Tambahan
Atribut Wajib Tindakan Bedah:
Lokasi / Sisi Anatomi (Laterality): Dropdown Kanan (Dextra) | Kiri (Sinistra) | Bilateral | Median / Tidak Terkait Sisi + free-text regio tubuh.
Jumlah Tindakan / Lesi: Input angka (default 1) untuk tindakan multipel.
Mini Time-Out Poli (SKP 4): Centang cepat verifikasi Benar Pasien, Benar Tindakan, Benar Sisi/Lokasi sebelum tindakan invasif dimulai.
Trigger Spesimen Jaringan (Otomatis): Jika dipilih tindakan Eksisi / Ekstirpasi / Biopsi, muncul opsi cepat Kirim Jaringan ke Patologi Anatomi (PA) yang langsung membuat order laboratorium PA.
2. Sinkronisasi Tarif, Stok BMHP & Billing Kasir (Real-Time):
Deteksi Otomatis Skema Penjamin:
Pasien BPJS Kesehatan: Sistem memetakan kombinasi diagnosis utama (ICD-10) dan tindakan (ICD-9-CM) ke estimasi tarif paket klaim INA-CBGs, sekaligus tetap merekam tarif riil RS (shadow billing) secara transparan di latar belakang untuk analisis efisiensi biaya (casemix).
Pasien Umum / Asuransi Swasta / Perusahaan: Sistem menarik tarif master rumah sakit yang dirinci otomatis ke dalam komponen Jasa Sarana, Jasa Medis Pelaksana, serta rincian Bahan Medis Habis Pakai (BMHP) sesuai paket tindakan (set bedah minor steril, kassa, benang jahit, bisturi, anestesi lokal).
Integrasi Stok & Rincian Tagihan:
Pemakaian BMHP dapat disesuaikan jumlah aktualnya di poli dan otomatis memotong stok inventaris depo poli.
Seluruh biaya tindakan, pemeriksaan penunjang, dan e-Resep terakumulasi secara real-time ke layar kasir/billing dengan indikator status Draft / Berjalan selama pelayanan, dan berubah menjadi Siap Bayar / Final saat dokter menutup kunjungan poli.
3. Panel Pendukung Sisi Kanan (Contextual Right-Sidebar: Regulasi, Informed Consent & Multi-Upload):
Panel di sisi kanan layar otomatis menyesuaikan isi berdasarkan tindakan yang dipilih di kolom utama:
(1) Menu Regulasi & Panduan Klinis (PPK & SOP):
Menampilkan daftar Panduan Praktik Klinis (PPK) Bedah dan SOP Tindakan yang relevan dalam format PDF.
Dilengkapi fitur Hover Preview (ringkasan langkah kritis, indikasi, dan kontraindikasi muncul seketika saat kursor diarahkan ke judul dokumen tanpa perlu membuka tab baru).
(2) Formulir Informed Consent Otomatis (Standar HPK 2 & PAB 7.1):
Formulir Persetujuan Tindakan Kedokteran (maupun opsi Penolakan Tindakan) yang otomatis terisi identitas pasien, nama dokter pemberi informasi, jenis tindakan, tujuan, risiko, komplikasi, dan alternatif tindakan sesuai Master Tindakan.
Mendukung cetak langsung maupun Tanda Tangan Elektronik (TTE) di layar oleh pasien/wali, dokter, dan saksi, lalu otomatis terarsip di RME.
(3) Brosur Edukasi Perawatan Luka & Persiapan Operasi (Berbantuan AI):
Template brosur edukasi pasien siap cetak/kirim (PDF/WhatsApp) yang disesuaikan dengan tindakan hari itu.
Dilengkapi tombol Bantuan AI (Generate Instruksi Personal) untuk menyesuaikan bahasa instruksi perawatan di rumah berdasarkan usia pasien, lokasi luka, dan penyakit penyerta (misal: pasien diabetes dengan luka pasca-debridement).
(4) Menu Unggah Dokumen Pendukung Multi-File (MRMIK):
Mendukung unggah banyak file sekaligus (drag-and-drop / kamera tablet) untuk foto klinis perkembangan luka (before-after) maupun hasil pemeriksaan eksternal (USG, CT-Scan, Rontgen, hasil PA luar).
Nama file otomatis menjadi judul dokumen (dengan opsi sunting cepat), dilengkapi pilihan kategori/fase klinis (Foto Pra-Tindakan, Foto Pasca-Tindakan, Hasil Penunjang Luar), serta fitur Pratinjau (Viewer), Cetak, dan Ekspor Gabungan ke PDF untuk kebutuhan audit akreditasi maupun klaim asuransi.
| LANGKAH 10. EVALUASI AKHIR KUNJUNGAN, DISPOSISI & MUTU STARKES |

Lapis 1 — Kondisi Akhir, TTV Pulang & Alur Disposisi
Versi & Waktu Update: Tercatat otomatis pada panel kanan (contoh: Versi 1 · 02 Des 2026 08:06 WIB), setiap penyimpanan menaikkan nomor versi dan mencatat riwayat pembaruan.
Kondisi Akhir & Respons Tindakan:
Dropdown Kondisi Akhir: Stabil / Membaik | Tetap / Perlu Observasi Lanjutan | Memburuk / Dirujuk ke IGD (disesuaikan agar tidak hanya berfokus pada luka).
Dropdown Respons Tindakan: Baik — Asuhan / Tindakan Poli Selesai Tanpa Komplikasi | Cukup Baik — Dijadwalkan Tindakan / Operasi / Penunjang | Perlu Intervensi Segera.
Tanda Vital Akhir Kunjungan: Input numerik setelah tindakan poli/observasi sebelum pasien meninggalkan poliklinik:
Wajib/Utama: Tekanan Darah Sistolik (mmHg), Tekanan Darah Diastolik (mmHg), dan Nadi (bpm).
Tambahan (dianjurkan untuk Poli Jantung & evaluasi menyeluruh): Frekuensi Napas / RR (x/menit), Suhu (°C), dan Saturasi Oksigen / SpO2 (%).
Validasi rentang klinis: Peringatan visual (warning, bukan blokir keras tanpa alasan) jika nilai di luar rentang normal/aman pulang (misalnya TD sangat tinggi/rendah, takikardia/bradikardia, atau SpO2 rendah).
Disposisi Pasien: Dropdown: Pulang (Selesai) | Rawat Inap / Admisi & Persiapan Operasi | Booking Jadwal Operasi Elektif (Pulang Sementara) | Rujuk Antar-Poli | Rujuk Keluar RS:
Pulang (Selesai): Menampilkan menu cetak/unduh Berkas Pulang (PDF siap cetak sesuai identitas pasien & kunjungan): Resume Rawat Jalan, E-Resep, Surat Kontrol, Bukti Edukasi (termasuk edukasi obat/kepatuhan terapi jantung, gaya hidup/gejala bahaya, atau perawatan luka bila ada), serta brosur dan lembar pernyataan persetujuan/pemahaman pasien/keluarga & pemberi edukasi.
Rawat Inap / Admisi & Persiapan Operasi: Menampilkan formulir PDF siap cetak sesuai identitas pasien (Surat Pengantar Rawat Inap, Persetujuan Rawat Inap / General Consent, Surat Perintah Operasi/Tindakan bila relevan), serta modul Manajemen Bed real-time (pilihan Kelas Perawatan, Bangsal / Rawat Inap / HCU / ICU, indikator Nomor Bed tersedia [hijau] vs penuh/terpakai/proses pembersihan [merah/kuning], dan tarif kamar otomatis dari master tarif bed).
Booking Jadwal Operasi Elektif (Pulang Sementara): Menampilkan form penjadwalan rencana tindakan/operasi elektif (estimasi tanggal/hari tindakan, unit/kamar operasi, persiapan pra-tindakan/pemeriksaan penunjang yang harus dibawa saat datang kembali, serta catatan edukasi pra-tindakan) dan cetak Surat Rencana Jadwal Tindakan/Operasi Elektif.
Rujuk Antar-Poli: Menampilkan pilihan Poliklinik Tujuan internal (PDF siap cetak sesuai identitas pasien, misal: Jantung, Penyakit Dalam, Konsultasi Pra-Anestesi, Gizi, dll.), alasan konsultasi, prioritas (Cito / Elektif), dan ringkasan klinis.
Rujuk Keluar RS: Menampilkan formulir Surat Rujukan Eksternal PDF siap cetak sesuai identitas pasien (RS tujuan, alasan rujukan subspesialistik / fasilitas, kondisi & stabilisasi pra-rujuk, dan resume klinis).
Lapis 2 — Pelaporan Risiko Mutu Unit (STARKES) & Penguncian Rekam Medis
Catatan Insiden Keselamatan / Risiko Mutu Unit:
Dropdown: Tidak Ada Insiden / Risiko Terkendali | Kejadian Nyaris Cedera (KNC) Tercatat | Kejadian Tidak Diharapkan (KTD) / Sentinel (misal: salah pasien/prosedur, reaksi obat/kontras, perdarahan/komplikasi pasca-tindakan poli) | Penundaan Operasi / Tindakan Elektif Tercatat.
Integrasi Mutu & Bukti: Jika memilih selain Tidak Ada Insiden / Risiko Terkendali, muncul form singkat kronologi & tindak lanjut awal, lalu terhubung otomatis ke Matriks PDCA unit dan dilengkapi tombol Ekspor PDF Bukti Pelaksanaan EP (Elemen Penilaian STARKES).
Status Finalisasi & Audit Trail Rekam Medis:
Status & Kontrol: Draft → Menunggu Verifikasi DPJP → Final Terkunci (Read-Only setelah verifikasi DPJP).
Mode Addendum (Pasca-Finalisasi): Setelah berstatus Final Terkunci, form utama tidak dapat diedit langsung; perubahan hanya dapat dilakukan melalui Addendum yang wajib mengisi alasan klinis, tidak menimpa catatan asli, serta mencatat identitas pengguna, peran, dan timestamp dalam log audit versi.
3. Tambahan Kecil yang Berguna di Poli Jantung
Status Stabilitas / Tanda Bahaya Singkat: Di bawah TTV akhir, cukup satu checkbox/toggle ringkas: "Keluhan akut teratasi / pasien stabil untuk disposisi yang dipilih" agar perawat dan DPJP punya dasar objektif saat memilih Pulang (Selesai) vs Rujuk ke IGD / Rawat Inap.
Pengecekan Kelengkapan Sebelum Final: Indikator ringan apakah berkas disposisi yang dipilih (misalnya E-Resep atau Surat Kontrol saat Pulang) sudah terisi/terbentuk sebelum dikunci DPJP.
D. Lampiran Contoh Pengisian CPPT Poli Bedah (Kasus Kontrol Pasca-Operasi Apendektomi)
Contoh penerapan pengisian CPPT format SOAP terstandar pada Langkah 9 untuk pasien kontrol rawat jalan Poliklinik Spesialis Bedah pasca-tindakan Apendektomi:
| Komponen CPPT | Isian Terstandar pada Modul ARIMA |
| Identitas & PPA | Nama Pasien: Tn. Arima | No. RM: 00-48-19-05 | Unit: Poli Spesialis Bedah (POLI-BEDAH) / Tanggal/Jam: 01 Des 2026, 09.30 WIB | Pelaksana: dr. [Nama DPJP], Sp.B (Status: Terverifikasi DPJP) |
| S (Subjektif) | • Kontrol hari ke-7 pasca-operasi Open Appendectomy atas indikasi Apendisitis Akut. / • Nyeri pada luka operasi di perut kanan bawah sudah jauh berkurang (skala nyeri NRS 2/10), tidak mengganggu tidur maupun aktivitas ringan. / • Demam (-), mual (-), muntah (-), nafsu makan baik, flatus dan BAB lancar normal tanpa darah. / • Obat oral (antibiotik dan analgetik) diminum teratur sesuai anjuran; balutan luka dijaga tetap kering. |
| O (Objektif) | • Keadaan Umum & TTV: Compos mentis (GCS 15), tampak baik. TD: 122/78 mmHg (MAP: 93 mmHg); Nadi: 76 bpm (reguler); RR: 18 x/menit; Suhu: 36,5°C; SpO2: 99% udara ruang; BB: 66 kg (IMT: 22,8 kg/m² — Normal Asia-Pasifik). / • Pemeriksaan Abdomen & Status Lokalis: Abdomen datar, supel, bising usus (+) normal, nyeri tekan lepas (-). / • Status Lokalis Regio Iliaka Dextra: Luka insisi McBurney panjang ± 5 cm, tepi luka menyatu rapat, kering, hiperemis (-), edema (-), pus (-), darah (-). / • Penunjang Terlampir: Hasil pemeriksaan Patologi Anatomi (PA) jaringan apendiks: Apendisitis akut supurativa, tidak ditemukan tanda keganasan. |
| A (Analisis) | • Diagnosis Utama: Kontrol Pasca-Operasi Apendektomi (Post-Appendectomy Status, ICD-10: Z48.8 / Riwayat Apendisitis Akut K35.80) — penyembuhan luka baik. / • Diagnosis Sekunder / Komorbid: Tidak ada. / • Evaluasi: Fase penyembuhan luka berjalan optimal tanpa tanda infeksi daerah operasi (IDO), hasil PA telah dikonfirmasi jinak. |
| P (Plan) | • Tindakan Poliklinik (Tersinkronisasi Billing Kasir): Dilakukan perawatan luka steril dan pengangkatan jahitan (aff hecting) seluruhnya (ICD-9-CM: 97.83), ditutup kassa steril. / • Terapi Medikamentosa: Antibiotik oral dihentikan (sudah tuntas 7 hari); diberikan analgetik Paracetamol 500 mg 3x1 tab bila nyeri (k/p). / • Non-Farmakologis & Edukasi: Luka boleh dibuka balutan setelah 24 jam dan dibasuh air bersih saat mandi; diet tinggi kalori tinggi protein (TKTP) dilanjutkan; aktivitas berat/angkat beban > 5 kg dihindari selama 3 minggu ke depan; edukasi tanda infeksi/red flags ke IGD (Bukti Edukasi KE diekspor ke PDF). / • Rencana Kontrol: Kontrol ulang hanya bila ada keluhan (PRN); pasien dinyatakan selesai perawatan pasca-operasi. |

E. Visualisasi Tata Letak Antarmuka (Wireframe Modul ARIMA)
Diagram berikut menggambarkan keselarasan tata letak Modul Poli Spesialis Bedah dengan dashboard ARIMA:
Dalam cetak RM lengkap; tambahkan SOAP
| +---------------------------------------------------------------------------------------+ / | ARIMA  |  ARIMA / Dashboard / Poli Bedah                        [Cari...]   [DPJP]    | / | Control|  Asesmen & Pelayanan Poliklinik Spesialis Bedah                              | / |        |  No. RM: 00-48-19-05 | RJ-BDH-20261201-0001 — Tn. Arima      / +--------+------------------------------------------------------------------------------+ / | DASHBOARD| Rekam Medis Poli Bedah         Mode Tampilan: [Lapis 1]  [Lapis 1 + 2]   /  /                                                                    cetak lengkap RM pdf /  / | AKREDITASI----------------------------------------------------------------------------+ / | - Matriks| 1. Identitas & Penjamin        | 10. Evaluasi Akhir Kunjungan              | / |   PDCA   | 2. Skrining & Red Flags Bedah  | Versi 1 · 01 Des 2026 10:15 WIB           | / | - Elemen | 3. Anamnesis & Riwayat Operasi |                                           | / |   Penilai| 4. Tanda-Tanda Vital & MAP     | Kondisi Akhir Kunjungan:                  | / | - Dokumen| 5. Biopsikososial & Skrining   | [ Stabil / Membaik                    v ] | / |   Bukti  | 6. Fisik & Status Lokalis (+Gbr| Respons Tindakan / Evaluasi Akhir:        | / | BAB UNIT:| 7. Penunjang & Order 3-Level   | [ Baik — Tindakan Poli Selesai...     v ] | / | KE | PP  | 8. Diagnosis Medis & Pendamping| TD Sistolik: [ 122 ] Diastolik: [ 78 ]    | / | ARK| HPK | 9. Rencana, CPPT & Billing     | Nadi (bpm) : [  76 ]                      | / | KPS| PAB | 10. Evaluasi Akhir     [Aktif] | Disposisi  : [ Pulang -> Cetak Berkas v ] | / +---------------------------------------------------------------------------------------+ |
|  |
|  |
|  |

F. Integrasi Alur Kerja dengan Dasbor Poli Rawat Jalan ARIMA & RBAC
Sinkronisasi Master Unit & URL Routing: Kode unit internal POLI-BEDAH dipetakan secara eksplisit ke parameter URL dan label antarmuka 'Poli Bedah' (/pasien/rajal/?poli=Poli Bedah). Hak akses verifikasi akhir otomatis menyesuaikan profil login (Kepala Unit Kerja / DPJP Sp.B / Perawat Poli Bedah).
| Aksi / Tombol di Dasbor Antrean | Target Deep-Link pada Modul RME | Aturan Validasi & Perubahan Status Sistem |
| Tombol '+ Pendaftaran Baru' | Langkah 1 (Identitas & Penjamin) | Membuka modal registrasi kunjungan, mengisi otomatis No. RM/Kunjungan, mewajibkan pemilihan DPJP Sp.B, dan menetapkan status antrean 'Menunggu'. |
| Tombol 'SOAP' | Langkah 2 (Skrining) atau Langkah 8–9 (Diagnosis, Rencana & CPPT) | Jika asesmen awal perawat (Langkah 1–6) belum terisi, membuka Langkah 2; jika sudah terisi, langsung membuka Langkah 8–9. Status antrean otomatis berubah menjadi 'Dilayani'. |
| Tombol 'Penunjang' | Langkah 7 (Penunjang & Order 3-Tingkat) | Membuka drawer atau melompat langsung ke Langkah 7 untuk order cepat Lab Pra-Operasi / USG / Rontgen / PA tanpa harus menggulir form dari Langkah 1. |
| Tombol Disposisi (Dropdown Disposisi) | Langkah 10 (Evaluasi Akhir Kunjungan) | Membuka Langkah 10 dengan pilihan percabangan disposisi sesuai header dasbor: Pulang (Selesai), Booking Operasi Elektif (IBS), Admisi Rawat Inap, Rujuk Antar-Poli, atau Rujuk Keluar. |
| Ikon 'Detail' (Kanan Tabel) | Panel Pratinjau Longitudinal RME | Menampilkan ringkasan riwayat operasi sebelumnya, diagram status lokalis terakhir, hasil Patologi Anatomi, badge alergi, dan status konsumsi obat antikoagulan. |

| Rekomendasi Perbaikan UI Tabel Antrean & Matriks Hak Akses (RBAC) / • 1. Sticky Column: Kolom Identitas Pasien (No. RM & Nama Lengkap) di sisi paling kiri wajib menggunakan CSS position: sticky; left: 0 agar tidak terpotong pada resolusi layar laptop standar. / • 2. Validasi DPJP: Kolom DPJP pada antrean tidak boleh kosong ('-') saat status sudah 'Dilayani'; sistem wajib memvalidasi DPJP sejak pendaftaran atau saat klik tombol SOAP. / • 3. Indikator Keselamatan: Tambahkan ikon peringatan kecil di samping nama pasien apabila terdapat Alergi Obat/Antiseptik, Konsumsi Antikoagulan, atau hasil Nilai Kritis Penunjang yang belum dibaca. / • 4. Hak Akses Berbasis Peran (RBAC): Perawat Poli Bedah (isi Langkah 1–6, CPPT Keperawatan, pencatatan perawatan luka sesuai delegasi), DPJP Sp.B (akses penuh Langkah 1–10, status lokalis, booking jadwal operasi IBS, e-Informed Consent, verifikasi CPPT, finalisasi/kunci RME), Farmasi/Gizi/Fisioterapi (akses baca RME & tulis CPPT sesuai SPK/RKK profesi), Kasir/Rekam Medis/Admin IBS (akses rincian billing, manajemen jadwal operasi, & ekspor dokumen klaim/audit). |

G. Matriks Pemetaan Otomatis RME ke Elemen Penilaian (EP) STARKES 2024 menjadi menu Pusat dokumen=Dokumen rekaman
Setiap pengisian form dan tombol ekspor PDF pada Modul RME Poli Bedah terhubung langsung dengan fitur Elemen Penilaian, Dokumen Bukti (dapat dilihat dan dicetak ke PDF), serta Matriks PDCA pada sidebar kiri aplikasi ARIMA:
| Bab STARKES | Sumber Data pada Modul RME | Otomatisasi Dokumen Bukti (PDF)  diletakan sebelah kanan dan otomatisasi  link dan mengisi ke EP standar Akreditasi |
| ARK / (Akses & Kontinuitas Pelayanan) | Langkah 1, 2, & 10: Triase Red Flags bedah, alur rujukan Cito ke IGD, surat kontrol pasca-operasi, dan disposisi rawat inap / rujukan eksternal. | PDF Resume Rawat Jalan, Surat Pengantar Rawat Inap, & Surat Rujukan otomatis terindeks ke Dokumen Bukti ARK. |
| PP / (Pelayanan & Asuhan Pasien) | Langkah 3–7 & 9: Asesmen awal terstandar, status lokalis, CPPT multiprofesi (SOAP/ADIME), rekonsiliasi obat, dan alert Nilai Kritis. | Log timestamp pelaporan Nilai Kritis ke DPJP dan kelengkapan pengisian CPPT terverifikasi sebagai bukti EP PP. |
| PAB / (Pelayanan Anestesi & Bedah) | Langkah 6, 8, & 9: Site marking pada diagram anatomi, asesmen pra-bedah, penjadwalan operasi IBS, dan laporan tindakan bedah minor poli. | Bukti PDF Asesmen Pra-Bedah sesuai identitas pasien, Surat Pengantar Operasi, & Laporan Tindakan Bedah Minor otomatis tersimpan ke Dokumen Bukti PAB. |
| HPK / (Hak Pasien & Keterlibatan Keluarga) | Langkah 5 & 8–9: Skrining nilai budaya/kebutuhan spiritual (termasuk penanganan jaringan operasi), persetujuan tindakan bedah (e-Consent), serta privasi akses RME. | e-Consent tindakan bedah minor/operasi sesuai identitas pasien siap cetak dan menu unggahan dokumen link ke EP standar HPK |
| KE / (Komunikasi & Edukasi) | Langkah 9 (Lapis 1): Checklist edukasi terstruktur (perawatan luka di rumah, persiapan puasa/pra-operasi, tanda infeksi/bahaya ke IGD). | Tombol upload/ Ekspor PDF, vidio Bukti Edukasi  berupa brosur edukasi materi sesuai  dan surat pernyataan ,menerima edukasi dengan tanda tangan elektronik pasien/keluarga dan edukator otomatis tersimpan ke Dokumen Bukti KE. |
| KPS / (Kualifikasi & Pendidikan Staf) | Langkah 1, 9, & 10: Validasi master kredensial DPJP (Sp.B / Sp.B Subsp), Perawat Bedah, Apoteker, dan Dietisien sesuai SPK/RKK. | Sistem membatasi hak verifikasi akhir (Langkah 10), booking operasi, dan tanda tangan CPPT medis hanya untuk DPJP dengan kredensial aktif. |
| PMKP & SKP / (Mutu & Keselamatan Pasien) | Langkah 3, 4, 5, 6, 7, & 10: Identifikasi pasien (No. RM + NIK), badge alergi/antikoagulan, risiko jatuh, penandaan lokasi operasi (SKP 4), nilai kritis, & pelaporan KNC/KTD. | Data ditarik otomatis ke Matriks PDCA unit Poli Bedah dan laporan insiden keselamatan pasien unit (ekspor PDF). |

## Tambahkan menu : Pusat berkas= Dokument (letakan diatas kanan), dengan klik; pilih; regulasi; pilih pedoman, prosedur; dapat upload multi dokumen(nama file adalah nama dokumen, system dapat membaca no dokumen dan tanggal berlaku (dan download)
## Dokumen regulasi
Dokumen ini sebagai regulasi dan bukti kegiatan (bisa upload untuk multidokumen; nama file Adalah nama dokumen dan system mampu membaca no dokumen dan masa berlaku, dapat cetak pdf),otomatis link ke Ep standar akreditasi
1. Dokumen Regulasi Acuan
Dokumen regulasi menjadi payung hukum dan kebijakan internal rumah sakit yang mengikat pelaksanaan pelayanan rawat jalan bedah.
## Regulasi Eksternal Nasionalc( buat menu upload multi dokumen; nama file Adalah nama dokumen dan system membaca nomer dokumen dan masa berlaku ):
Undang-Undang dan Peraturan Pemerintah di bidang kesehatan serta penyelenggaraan perumahsakitan ( link ke PP Nomor 47 Tahun 2021).
Peraturan Menteri Kesehatan (Permenkes) terkait penyelenggaraan pelayanan rawat jalan, keselamatan pasien rumah sakit, rekam medis, pencegahan dan pengendalian infeksi (PPI), serta standar akreditasi rumah sakit (link ke KMK Nomor HK.01.07/MENKES/1128/2022).
Ketentuan jaminan kesehatan/BPJS dan rujukan berjenjang (bila berlaku).
## Kelompok Regulasi Internal Rumah Sakit ( buat menu upload multi dokumen; nama file Adalah nama dokumen dan system membaca nomer dokumen dan masa berlaku ):
Surat Keputusan (SK) Direktur tentang penetapan unit pelayanan rawat jalan, jenis layanan poliklinik spesialis bedah, jam buka layanan, dan penetapan tim/penanggung jawab unit.
Kebijakan Pelayanan Rawat Jalan & Bedah: mengatur hak dan kewajiban pasien, persetujuan tindakan kedokteran (informed consent), kewenangan klinis dokter spesialis bedah dan perawat (SPK dan RKK), pengelolaan rekam medis/CPPT, serta tata kelola alat medis dan BMHP.
Pedoman Pelayanan / Pedoman Pengorganisasian Unit Rawat Jalan: memuat struktur organisasi unit, uraian tugas dan kualifikasi SDM, denah/fasilitas ruang pemeriksaan dan tindakan minor, serta indikator mutu unit.
## Kelompok SOP ( buat menu upload multi dokumen; nama file Adalah nama dokumen dan system membaca nomer dokumen dan masa berlaku ):
RS MOSISKAMI ARIMA
Jl. Candiwulan, Kalibuntu, Mangli, Kec. Kuwarasan, Kab. Kebumen, Jawa Tengah  |  Telp: [Nomor Telepon]  |  Email: [info@rsmosiskamiarima.co.id]
PEDOMAN PELAYANAN DAN PEDOMAN PENGORGANISASIAN UNIT RAWAT JALAN
Struktur Organisasi Unit, Uraian Tugas & Kualifikasi SDM, Denah & Fasilitas Ruang Pemeriksaan dan Tindakan Minor, serta Indikator Mutu Unit
| Nomor Dokumen | [PED/RJ-MA/001/2026] | Tanggal Terbit | 01 Desember 2026 |
| Revisi Ke- | [00 / Awal] | Masa Berlaku | [3 Tahun / Sesuai Ketentuan] |
| Instalasi / Unit | Unit Pelayanan Rawat Jalan (termasuk Poliklinik Spesialis Bedah) | Disahkan Oleh | Direktur RS Mosiskami Arima |

BAB I  PENDAHULUAN DAN RUANG LINGKUP PELAYANAN
Pedoman Pelayanan dan Pedoman Pengorganisasian Unit Rawat Jalan RS Mosiskami Arima ini disusun sebagai acuan operasional dan manajerial dalam menyelenggarakan pelayanan rawat jalan yang bermutu, aman, berorientasi pada pasien, dan terintegrasi dengan layanan penunjang serta rujukan rawat inap atau kamar operasi.
•  Tujuan Pedoman: Menetapkan tata kelola organisasi unit rawat jalan, kejelasan peran dan kualifikasi SDM, standar tata ruang serta fasilitas ruang pemeriksaan dan tindakan minor, serta indikator mutu unit sebagai dasar pemantauan dan perbaikan berkelanjutan.
•  Ruang Lingkup Pelayanan: Meliputi registrasi/pendaftaran pasien, skrining awal dan asesmen keperawatan, pemeriksaan dokter spesialis (termasuk Poliklinik Spesialis Bedah dan subspesialisasi/layanan terkait), tindakan bedah minor dan perawatan luka rawat jalan, edukasi pasien/keluarga, perencanaan kontrol atau rujukan, serta pengelolaan logistik/BMHP dan rekam medis rawat jalan.
•  Jam Operasional & Alur Utama: Pelayanan rawat jalan dibuka sesuai jadwal operasional resmi RS Mosiskami Arima dengan alur pelayanan terstruktur: Penerimaan/Pendaftaran → Skrining & Asesmen Awal → Pemeriksaan Klinis / Tindakan Minor → Penunjang / Farmasi / Edukasi & Rencana Tindak Lanjut.
BAB II  STRUKTUR ORGANISASI UNIT RAWAT JALAN
Unit Pelayanan Rawat Jalan RS Mosiskami Arima merupakan unit fungsional di bawah koordinasi [Bidang Pelayanan Medis / Wakil Direktur Pelayanan] yang mengelola operasional harian seluruh poliklinik rawat jalan dan ruang tindakan minor.
| Tingkat / Posisi | Jabatan di Unit Rawat Jalan RS Mosiskami Arima | Garis Koordinasi & Hubungan Kerja |
| Pimpinan Unit | Kepala Instalasi / Unit Rawat Jalan | Bertanggung jawab kepada [Bidang Pelayanan Medis / Direktur]; mengkoordinasikan seluruh sub-fungsi dan staf rawat jalan. |
| Koordinasi Klinis Bedah | Koordinator / Penanggung Jawab Poliklinik Spesialis Bedah | Bekerja sama dengan Kepala Unit Rawat Jalan, Dokter Spesialis Bedah, dan Tim Perawat untuk standar layanan & tindakan bedah rawat jalan. |
| Koordinasi Keperawatan | Kepala Ruangan / Perawat Penanggung Jawab Rawat Jalan | Mengkoordinasikan Tim Perawat Poliklinik/Pemeriksaan dan Tim Perawat Tindakan Minor & Perawatan Luka, serta berkoordinasi dengan PPI/CSSD. |
| Pelaksana Asuhan Klinis | Dokter Spesialis Bedah & Perawat Pelaksana Rawat Jalan | Melaksanakan pemeriksaan medis, asesmen keperawatan, tindakan bedah minor/perawatan luka, edukasi pasien, serta pencatatan CPPT. |
| Dukungan Operasional | Staf Administrasi, Pendaftaran & Penunjang Unit | Mengelola pendaftaran, penjadwalan, kelengkapan berkas/RME, penjaminan, dan penyiapan logistik/BMHP sesuai prosedur. |

BAB III  URAIAN TUGAS DAN KUALIFIKASI SDM
Setiap jabatan di Unit Pelayanan Rawat Jalan RS Mosiskami Arima memiliki uraian tugas pokok dan standar kualifikasi yang jelas untuk memastikan kompetensi, akuntabilitas, dan kepatuhan terhadap kewenangan klinis (SPK & RKK).
| Jabatan | Uraian Tugas Utama | Kualifikasi Minimal SDM |
| Kepala Instalasi / Unit Rawat Jalan | Memimpin dan mengkoordinasikan operasional harian rawat jalan; memantau kepatuhan jam buka layanan dan SPO; mengelola indikator mutu serta pelaporan insiden keselamatan pasien; menyusun kebutuhan SDM, sarana, dan program kerja unit. | Pendidikan sesuai ketentuan [S1/D4 Kesehatan / Dokter / Ners dengan pengalaman manajerial klinis]; memiliki pemahaman tata kelola mutu & keselamatan pasien; ditunjuk melalui SK Direktur. |
| Koordinator / PJ Poliklinik Spesialis Bedah | Mengawal standar pelayanan klinis bedah; menyusun alur konsultasi, evaluasi pra/pasca-operasi, dan tindakan bedah minor rawat jalan; menjadi rujukan koordinasi klinis dokter spesialis bedah. | Dokter Spesialis Bedah (Sp.B) atau subspesialis terkait; memiliki STR dan SIP aktif; memiliki SPK dan RKK yang ditetapkan Direktur. |
| Kepala Ruangan / Perawat PJ Rawat Jalan | Mengatur jadwal dinas dan pembagian tugas perawat; memantau kesiapan ruang pemeriksaan/tindakan minor, alat medis, dan BMHP; mengawasi kepatuhan asesmen keperawatan, PPI, dan pengisian CPPT. | Minimal D3/S1 Keperawatan (diutamakan Ners); memiliki STR dan SIPP aktif; memiliki SPK & RKK Keperawatan serta pelatihan dasar klinik/PPI/BHD. |
| Dokter Spesialis Bedah | Melakukan anamnesis/pemeriksaan fisik bedah, menegakkan diagnosis, memberikan edukasi dan informed consent, melakukan tindakan bedah minor sesuai RKK, mengevaluasi pasca-tindakan/operasi, dan mengisi rekam medis/CPPT. | Dokter Spesialis Bedah / subspesialis terkait; STR & SIP aktif di RS Mosiskami Arima; SPK & RKK sesuai kompetensi yang disahkan. |
| Perawat Pelaksana (Poliklinik & Tindakan Minor) | Melakukan skrining/asesmen keperawatan, identifikasi pasien, penyiapan alat steril & BMHP, pendampingan pemeriksaan/tindakan bedah minor, perawatan luka, edukasi pasien/keluarga, serta pencatatan CPPT. | Minimal D3 Keperawatan (diutamakan S1 Kep./Ners); STR & SIPP aktif; SPK & RKK perawat; tersertifikasi/terlatih BHD, PPI, dan perawatan luka/asisten tindakan. |
| Staf Administrasi & Pendaftaran Unit | Melayani registrasi/penjadwalan pasien, verifikasi data identitas & penjaminan, pengelolaan alur berkas/RME, koordinasi penunjang/farmasi, serta pencatatan administrasi harian unit. | Minimal SMA/SMK sederajat atau D3 Administrasi/Rekam Medis/Kesehatan; menguasai operasional komputer/SIMRS; komunikatif dan memahami kerahasiaan data pasien. |

BAB IV  DENAH DAN FASILITAS RUANG PEMERIKSAAN DAN TINDAKAN MINOR
A. Tata Letak / Zonasi dan Skema Denah Fungsional
Penataan ruang Unit Rawat Jalan RS Mosiskami Arima memisahkan secara jelas zona publik/pendaftaran, zona konsultasi & pemeriksaan klinis, zona tindakan bedah minor/perawatan luka yang menjaga privasi dan asepsis, serta jalur dekontaminasi/limbah sesuai prinsip Pencegahan dan Pengendalian Infeksi (PPI).
| SKEMA DENAH ZONASI UNIT RAWAT JALAN RS MOSISKAMI ARIMA |
| 1. ZONA PENERIMAAN & PENDAFTARAN / • Loket pendaftaran & antrean / • Verifikasi identitas & penjaminan / • Ruang tunggu pasien terintegrasi | 2. AREA SKRINING & ASESMEN AWAL / • Skrining awal & risiko jatuh / • Pengukuran TTV & antropometri / • Triase cepat kondisi gawat darurat | 3. RUANG PEMERIKSAAN / POLI BEDAH / • Meja konsultasi & komputer RME / • Bed pemeriksaan & tirai privasi / • Wastafel cuci tangan & perlengkapan PPI |
| ▼  Alur Masuk Pasien & Berkas/RME | ▼  Identifikasi & Asesmen Awal | ▼  Indikasi Tindakan Minor / Luka |
| 4. RUANG TINDAKAN MINOR & LUKA / • Meja tindakan & lampu sorot / • Set instrumen steril & BMHP / • Obat anestesi lokal & emergency kit | 5. RUANG BERSIH / DEKONTAMINASI / • Penyimpanan BMHP & alat steril / • Pemilahan alat kotor pra-CSSD / • Tempat sampah medis & tajam (safety box) | 6. EDUKASI, FARMASI & PULANG/RUJUK / • Edukasi perawatan luka & kontrol / • Rujukan rawat inap / kamar operasi / • Toilet pasien & akses disabilitas |
| Catatan Denah: Jarak tempuh antar zona dirancang efisien dengan pemisahan alur alat bersih/steril dan alat terkontaminasi/limbah medis, pencahayaan & ventilasi memadai, serta akses mudah bagi pasien kursi roda/brankar. |

B. Standar Fasilitas Ruang Pemeriksaan dan Tindakan Minor
| Area / Ruang | Fasilitas & Sarana Prasarana Utama | Ketentuan Keselamatan, Privasi & PPI |
| Ruang Pemeriksaan / Poliklinik Spesialis Bedah | Meja dan kursi konsultasi, bed periksa pasien, tangga pijakan, lampu periksa, stetoskop, tensimeter, termometer, penlight, komputer/SIMRS, dan tirai/sekat privasi. | Menjaga privasi pasien saat pemeriksaan fisik/area luka; permukaan mudah dibersihkan & didesinfeksi; tersedia hand hygiene/wastafel. |
| Ruang Tindakan Bedah Minor & Perawatan Luka | Meja tindakan/bed prosedur, lampu tindakan/sorot, instrumen bedah minor steril (set hecting, angkat jahitan, insisi/ekstirpasi minor), troli tindakan, suction/oksigen (sesuai kebutuhan), serta lemari alat/BMHP. | Memenuhi prinsip asepsis & keselamatan prosedur invasif (identifikasi pasien, informed consent, sign-in/time-out); pemisahan area bersih dan kotor. |
| Fasilitas Penunjang & Keselamatan | Wastafel cuci tangan dengan air mengalir, sabun cair, tisu sekali pakai, alkohol handrub, safety box jarum/benda tajam, tempat sampah medis infeksius & domestik, APAR/jalur evakuasi. | Penerapan standar PPI secara konsisten; pembuangan limbah tajam langsung ke safety box tanpa recapping; pemeriksaan rutin sarana & alat. |

BAB V  INDIKATOR MUTU UNIT RAWAT JALAN
Kinerja pelayanan dan keselamatan pasien di Unit Rawat Jalan RS Mosiskami Arima (termasuk Poliklinik Spesialis Bedah dan tindakan minor) dipantau secara berkala menggunakan indikator mutu berikut sebagai dasar evaluasi dan perbaikan.
| Indikator Mutu Unit | Definisi Operasional Singkat | Target / Standar | Periode & Sumber Data |
| Ketepatan Jam Buka Pelayanan Rawat Jalan | Persentase poliklinik/layanan rawat jalan yang buka tepat waktu sesuai jadwal yang ditetapkan. | [≥ 80% – 100%] | Bulanan / Log kehadiran & jadwal layanan |
| Waktu Tunggu Rawat Jalan | Rata-rata waktu tunggu pasien sejak mendaftar/check-in hingga diperiksa dokter spesialis sesuai ketentuan unit. | [≤ 60 menit / sesuai standar RS] | Bulanan / SIMRS & rekam medis |
| Kepatuhan Identifikasi Pasien | Persentase pelaksanaan identifikasi pasien (minimal 2 identitas) sebelum pemberian obat, tindakan/prosedur, atau pemeriksaan. | 100% | Bulanan / Observasi & ceklis mutu |
| Kepatuhan Informed Consent Tindakan Bedah Minor | Persentase tindakan bedah minor/invasif yang memiliki dokumen informed consent lengkap dan terisi sebelum tindakan. | 100% | Bulanan / Audit rekam medis & status tindakan |
| Kepatuhan Kelengkapan CPPT & Rekam Medis | Persentase catatan asuhan/kunjungan pasien yang terisi lengkap, jelas, dan tepat waktu oleh PPA. | [≥ 80% – 100%] | Bulanan / Audit rekam medis/RME |
| Kepatuhan Kebersihan Tangan (Hand Hygiene) & PPI | Persentase peluang kebersihan tangan yang dilakukan sesuai 5 momen dan prosedur PPI oleh petugas di area rawat jalan/tindakan. | [≥ 85% / sesuai target PPI] | Bulanan / Surveilans PPI & observasi unit |
| Kejadian Tidak Diharapkan / Infeksi Luka Pasca-Tindakan Minor | Angka kejadian komplikasi/infeksi luka atau insiden keselamatan pasien terkait tindakan bedah minor rawat jalan. | [0% / penurunan konsisten] | Bulanan / Laporan insiden & evaluasi kontrol |
| Kepuasan Pasien Rawat Jalan | Persentase pasien rawat jalan yang menyatakan puas terhadap layanan pendaftaran, klinis, dan fasilitas unit. | [≥ 80% – 85%] | Bulanan / Triwulanan — Survei kepuasan pasien |

BAB VI  PENUTUP DAN PENGESAHAN
Pedoman Pelayanan dan Pedoman Pengorganisasian Unit Rawat Jalan RS Mosiskami Arima ini berlaku sejak tanggal ditetapkan dan dievaluasi secara berkala untuk menyesuaikan dengan perkembangan standar pelayanan, kebutuhan operasional, serta ketentuan yang berlaku.
| Disusun oleh, / Kepala Instalasi / Unit Rawat Jalan / RS Mosiskami Arima /  /  /  / [Nama Lengkap, Gelar] / NIP / NIK: [Nomor Induk] | Ditetapkan di: Kebumen / Pada tanggal: 01 Desember 2026 /  / DIREKTUR RS MOSISKAMI ARIMA, /  /  /  / [Nama Lengkap Direktur, Gelar] / NIP / NIK: [Nomor Induk] |

[RS Monsiskami Arima]
[Alamat Lengkap, Kota, Kode Pos]  |  Telp: [Nomor Telepon]  |  Email: [email@instansi.co.id]  |  Website: [www.instansi.co.id]
KEBIJAKAN PELAYANAN RAWAT JALAN DAN BEDAH
Hak & Kewajiban Pasien, Persetujuan Tindakan Kedokteran (Informed Consent), Kewenangan Klinis (SPK & RKK), Rekam Medis / CPPT, serta Tata Kelola Alat Medis & BMHP
| Nomor Dokumen | [KEB/RJ-BDH/001/2026] | Tanggal Terbit | [01 Desember 2026] |
| Revisi Ke- | [00 / Awal] | Masa Berlaku | [3 Tahun / Sesuai Ketentuan] |
| Unit Pemilik Proses | Instalasi Rawat Jalan & Poliklinik Spesialis Bedah | Disahkan Oleh | Direktur [Nama Rumah Sakit / Klinik] |

BAB I  TUJUAN, RUANG LINGKUP, DAN PRINSIP UMUM
Kebijakan Pelayanan Rawat Jalan dan Bedah ini disusun sebagai acuan tata kelola klinis, manajerial, dan keselamatan pasien dalam penyelenggaraan pelayanan rawat jalan serta pelayanan poliklinik spesialis bedah di [Nama Rumah Sakit / Klinik]. Seluruh PPA (Profesional Pemberi Asuhan), tenaga keperawatan, staf penunjang, dan administrasi wajib melaksanakan kebijakan ini secara konsisten.
1. Tujuan Kebijakan: Menjamin mutu pelayanan dan keselamatan pasien rawat jalan serta tindakan bedah minor/pra- dan pasca-operasi; memastikan kepastian hukum melalui informed consent dan batas kewenangan klinis (SPK/RKK); menjaga keakuratan rekam medis/CPPT; serta mengoptimalkan ketersediaan, sterilitas, dan ketertelusuran alat medis dan Bahan Medis Habis Pakai (BMHP).
2. Ruang Lingkup: Berlaku di seluruh area Unit/Instalasi Rawat Jalan, ruang pendaftaran dan skrining/triase rawat jalan, Poliklinik Spesialis Bedah (termasuk subspesialisasi terkait), ruang tindakan bedah minor/perawatan luka rawat jalan, serta unit pendukung terkait (farmasi/logistik, CSSD/sterilisasi, rekam medis, dan mutu/keselamatan pasien).
3. Prinsip Keselamatan & Mutu: Setiap pelayanan wajib menerapkan identifikasi pasien minimal dua identitas, komunikasi efektif (termasuk read-back/verifikasi instruksi dan hasil kritis), pencegahan dan pengendalian infeksi (PPI), keamanan obat/BMHP, pengurangan risiko jatuh, serta keselamatan pembedahan/tindakan invasif.
BAB II  HAK DAN KEWAJIBAN PASIEN RAWAT JALAN & BEDAH
A. Hak Pasien
•  Informasi Layanan, Tarif, dan Jadwal: Memperoleh informasi yang jelas dan transparan mengenai jenis layanan poliklinik spesialis bedah, jadwal praktik dokter, alur pelayanan, estimasi biaya/penjaminan (BPJS, asuransi, atau umum), serta tata tertib pelayanan.
•  Akses Pelayanan Tanpa Diskriminasi: Memperoleh pelayanan kesehatan yang bermutu, aman, adil, dan manusiawi tanpa diskriminasi berdasarkan suku, agama, status sosial, ekonomi, maupun jenis penjaminan sesuai indikasi medis.
•  Privasi, Kerahasiaan Medis, dan Keamanan: Mendapatkan perlindungan privasi fisik saat pemeriksaan/tindakan luka atau bedah minor, kerahasiaan data medis dan identitas pribadi, serta lingkungan pelayanan yang aman.
•  Penjelasan Medis & Persetujuan/Penolakan Tindakan: Mendapatkan penjelasan lengkap mengenai diagnosis, rencana terapi/tindakan bedah, alternatif tindakan, prognosis, risiko/komplikasi, dan perkiraan pemulihan sebelum memberikan persetujuan (informed consent) atau menolak tindakan.
•  Pendapat Kedua (Second Opinion) & Keluhan: Berhak meminta pendapat medis kedua (second opinion) kepada dokter spesialis lain yang berkompeten serta menyampaikan pengaduan, umpan balik, atau keluhan secara resmi dan memperoleh tanggapan dalam batas waktu yang ditetapkan.
B. Kewajiban Pasien dan Keluarga
•  Memberikan Informasi yang Jujur dan Lengkap: Menyampaikan riwayat penyakit, keluhan, alergi obat/lateks/bahan anestesi, obat yang sedang dikonsumsi (termasuk antikoagulan/antiplatelet), serta riwayat operasi sebelumnya secara akurat.
•  Mematuhi Rencana Terapi, Persiapan Tindakan, dan Kontrol: Mengikuti anjuran dokter dan perawat, termasuk persiapan puasa/kebersihan area operasi bila diperlukan, perawatan luka pasca-tindakan, penggunaan obat sesuai aturan, dan jadwal kontrol.
•  Mematuhi Peraturan dan Tata Tertib Instansi: Menghormati hak pasien lain, menjaga ketenangan dan kebersihan area rawat jalan, serta mematuhi ketentuan kunjungan/pendampingan dan keamanan fasilitas.
•  Menyelesaikan Administrasi & Pembiayaan: Melengkapi dokumen identitas/rujukan/penjaminan dan memenuhi kewajiban administrasi/pembiayaan sesuai ketentuan yang berlaku.
| Ketentuan Pendampingan & Komunikasi Efektif: Pasien berhak didampingi keluarga/wali sesuai kebutuhan klinis dan privasi ruang tindakan. Untuk pasien dengan hambatan bahasa, gangguan pendengaran/penglihatan, atau keterbatasan kognitif, petugas wajib menyediakan penerjemah/media komunikasi yang sesuai agar informasi medis dan persetujuan tindakan dipahami dengan benar. |

BAB III  PERSETUJUAN TINDAKAN KEDOKTERAN (INFORMED CONSENT)
1. Prinsip Dasar Persetujuan: Setiap tindakan kedokteran atau tindakan invasif/bedah minor di Poliklinik Spesialis Bedah wajib memperoleh persetujuan tindakan kedokteran (informed consent) yang diberikan secara sadar dan sukarela oleh pasien yang kompeten, atau oleh keluarga/wali yang sah apabila pasien tidak kompeten atau anak di bawah umur sesuai ketentuan perundang-undangan.
2. Kewajiban Edukasi oleh Dokter Pelaksana: Penjelasan/edukasi sebelum tindakan wajib diberikan langsung oleh Dokter Spesialis Bedah / dokter yang merawat/melakukan tindakan (bukan didelegasikan kepada tenaga non-medis untuk inti informasi medis), mencakup: (a) diagnosis kerja/diagnosis banding; (b) sifat dan prosedur tindakan bedah/anestesi lokal; (c) tujuan dan manfaat tindakan; (d) alternatif tindakan dan konsekuensinya; (e) risiko dan komplikasi yang mungkin terjadi; serta (f) prognosis tindakan dan tindak lanjut pasca-tindakan.
3. Bentuk Persetujuan & Penolakan:
•  Tindakan Invasif / Bedah Minor / Anestesi Lokal: Wajib menggunakan formulir Persetujuan Tindakan Kedokteran tertulis yang ditandatangani oleh pihak yang berhak, dokter pemberi penjelasan, dan saksi.
•  Penolakan Tindakan (Informed Refusal): Pasien/wali berhak menolak tindakan setelah memperoleh penjelasan lengkap mengenai risiko dan konsekuensi penolakan. Penolakan wajib dituangkan dalam formulir penolakan tertulis dan dicatat dalam rekam medis.
4. Situasi Khusus / Gawat Darurat: Apabila pasien berada dalam kondisi gawat darurat yang mengancam jiwa atau kecacatan permanen sedangkan wali/keluarga tidak dapat dihubungi segera, tindakan penyelamatan jiwa dapat dilakukan sesuai ketentuan gawat darurat dan dicatat lengkap dalam rekam medis.
5. Waktu Pelaksanaan & Verifikasi Pra-Tindakan: Informed consent ditandatangani sebelum tindakan dilakukan (idealnya sebelum persiapan tindakan/pemberian obat sedasi atau anestesi lokal) serta diverifikasi kembali bersama proses sign-in/time-out prosedur bedah minor/invasif.
BAB IV  KEWENANGAN KLINIS DOKTER SPESIALIS BEDAH DAN PERAWAT (SPK & RKK)
1. Surat Penugasan Klinis (SPK) dan Rincian Kewenangan Klinis (RKK): Seluruh Dokter Spesialis Bedah (termasuk subspesialis terkait) dan Perawat yang memberikan asuhan di Unit Rawat Jalan dan Poliklinik Spesialis Bedah wajib memiliki SPK dan RKK yang diterbitkan oleh Direktur berdasarkan rekomendasi Komite Medis / Komite Keperawatan setelah melalui proses kredensialing.
2. Batas Praktik Sesuai RKK: Petugas klinis hanya diperbolehkan melakukan pemeriksaan, asuhan, dan tindakan medis/keperawatan yang tercantum dalam RKK masing-masing sesuai level kompetensi (mandiri, supervisi, atau kolaborasi). Tindakan di luar RKK dilarang kecuali dalam kondisi gawat darurat penyelamatan nyawa sesuai ketentuan yang berlaku.
3. Pengawasan, Rekredensialing, dan Pemulihan Kewenangan: Kewenangan klinis dievaluasi secara berkala (rekredensialing) atau sewaktu-waktu apabila terjadi insiden keselamatan pasien, penurunan kinerja klinis, atau perubahan status SIP/STR. Penambahan, pengurangan, atau penangguhan kewenangan klinis ditetapkan melalui mekanisme resmi Komite terkait dan Direktur.
| Kategori Tenaga Klinis | Dasar Kewenangan | Cakupan Peran & Batasan di Rawat Jalan / Bedah |
| Dokter Spesialis Bedah / Subspesialis | STR/SIP aktif, SPK & RKK dari Direktur | Menegakkan diagnosis bedah, menentukan indikasi operasi/tindakan rawat jalan, memberikan edukasi informed consent, melakukan tindakan bedah minor sesuai RKK, mengevaluasi pra/pasca-operasi, serta menerbitkan rujukan/instruksi terapi. |
| Perawat Rawat Jalan & Poliklinik Bedah | STR/SIPP aktif, SPK & RKK Keperawatan | Melakukan asesmen/skrining keperawatan, menyiapkan pasien & instrumen steril, melaksanakan asuhan keperawatan & perawatan luka/tindakan sesuai RKK dan delegasi/mandat yang sah, edukasi pasien, serta pencatatan CPPT. |
| Tenaga Penunjang & Administrasi | Uraian tugas & kompetensi unit | Registrasi, penjadwalan, pengelolaan berkas/SIMRS, penyiapan logistik/BMHP sesuai prosedur, dan dukungan alur layanan tanpa melakukan tindakan klinis. |

BAB V  PENGELOLAAN REKAM MEDIS DAN CPPT
1. Kelengkapan & Ketepatan Waktu Rekam Medis: Setiap kunjungan pasien rawat jalan dan tindakan poliklinik bedah wajib tercatat dalam rekam medis (elektronik/RME dan/atau fisik sesuai sistem instansi) secara lengkap, akurat, terbaca, dan tepat waktu pada setiap kontak pelayanan.
2. Pengisian Catatan Perkembangan Pasien Terintegrasi (CPPT): PPA (dokter, perawat, dan tenaga profesi lain yang terlibat) mengisi CPPT menggunakan format terstandar (misalnya SOAP/ADIME) dengan mencantumkan tanggal dan jam pencatatan, profesi/identitas pemberi asuhan, serta tanda tangan/verifikasi elektronik yang sah.
3. Dokumentasi Khusus Pelayanan Bedah Rawat Jalan: Selain CPPT, pelayanan bedah wajib mendokumentasikan asesmen awal & pra-tindakan/operasi, informed consent, laporan tindakan bedah minor/prosedur, hasil pemeriksaan penunjang/patologi (bila ada jaringan yang dikirim), edukasi perawatan luka & tanda bahaya pasca-tindakan, serta rencana kontrol atau rujukan ke kamar operasi/rawat inap.
4. Kerahasiaan, Akses, dan Retensi: Rekam medis bersifat rahasia. Akses hanya diberikan kepada pihak yang berwenang sesuai peran dan ketentuan perundang-undangan. Peminjaman, transfer, pelepasan informasi medis, dan retensi/pemusnahan dokumen mengikuti prosedur Unit Rekam Medis dan regulasi yang berlaku.
BAB VI  TATA KELOLA ALAT MEDIS DAN BMHP
A. Pengelolaan Alat Medis & Instrumen Bedah
•  Ketersediaan & Kelayakan Pakai: Alat medis diagnostik, pemeriksaan fisik, dan instrumen tindakan bedah minor harus tersedia sesuai kebutuhan layanan, terpelihara dengan baik, dan laik pakai.
•  Kalibrasi & Pemeliharaan Preventif: Alat medis yang memerlukan kalibrasi dan pemeliharaan berkala wajib menjalani jadwal kalibrasi serta pencegahan kerusakan terencana yang terdokumentasi oleh unit sarana/pemeliharaan alat medis.
•  Dekontaminasi, Sterilisasi, dan Penyimpanan Steril: Instrumen bedah/tindakan wajib melalui alur dekontaminasi, pembersihan, pengemasan, dan sterilisasi sesuai standar PPI/CSSD. Kemasan steril wajib diperiksa integritas kemasan, indikator sterilisasi, dan tanggal kedaluwarsa sebelum digunakan.
•  Pelaporan Kerusakan / Insiden Alat: Alat yang rusak, tidak akurat, atau menimbulkan insiden segera diberi penandaan 'RUSAK / JANGAN DIGUNAKAN', dipisahkan dari area pakai, dan dilaporkan untuk perbaikan/penarikan.
B. Pengelolaan Bahan Medis Habis Pakai (BMHP)
•  Perencanaan, Penerimaan, dan Penyimpanan: Kebutuhan BMHP (kasa steril, benang jahit, spuit, sarung tangan, cairan antiseptik/irigasi, obat anestesi lokal, dan bahan habis pakai tindakan) direncanakan berdasarkan pola kunjungan/tindakan, diperiksa saat penerimaan (jumlah, spesifikasi, nomor bets, tanggal kedaluwarsa), dan disimpan sesuai suhu serta kondisi lingkungan yang dipersyaratkan.
•  Prinsip FEFO / FIFO & Pengawasan Kedaluwarsa: Pengeluaran BMHP menerapkan prinsip FEFO (First Expired, First Out) dan FIFO (First In, First Out). Petugas melakukan pemeriksaan stok dan tanggal kedaluwarsa secara berkala; BMHP yang kedaluwarsa atau rusak dipisahkan dan ditarik dari stok pelayanan untuk dimusnahkan/diretur sesuai prosedur.
•  Keterlacakan & Efisiensi Penggunaan: Pemakaian BMHP dicatat secara tertib untuk keperluan penagihan/biaya, audit stok, dan penelusuran mutu apabila terjadi reaksi/kejadian tidak diharapkan terkait produk.
BAB VII  KETENTUAN PENUTUP DAN PENGESAHAN
1. Kepatuhan & Evaluasi: Kepatuhan terhadap kebijakan ini dipantau melalui indikator mutu unit, audit klinis/rekam medis, dan pelaporan insiden keselamatan pasien, serta dievaluasi secara berkala.
2. Pemberlakuan: Kebijakan ini berlaku sejak tanggal ditetapkan oleh Direktur [Nama Rumah Sakit / Klinik], dan apabila di kemudian hari diperlukan penyesuaian terhadap regulasi baru atau kebutuhan operasional akan dilakukan revisi sebagaimana mestinya.
| Disiapkan / Diusulkan oleh, / Kepala Instalasi Rawat Jalan / Koordinator Pelayanan /  /  /  / [Nama Lengkap, Gelar] / NIP / NIK: [Nomor Induk] | Ditetapkan di: [Kota] / Pada tanggal: [Tanggal, Bulan, Tahun] /  / DIREKTUR [NAMA RUMAH SAKIT / KLINIK], /  /  /  / [Nama Lengkap Direktur, Gelar] / NIP / NIK: [Nomor Induk] |

[RS Monsiskami Arima]
[Alamat Lengkap, Kota, Kode Pos]  |  Telp: [Nomor Telepon]  |  Email: [email@instansi.co.id]  |  Website: [www.instansi.co.id]
SURAT KEPUTUSAN DIREKTUR [NAMA RUMAH SAKIT / KLINIK]
NOMOR: [445/SK-DIR/RS/XII/2026]
TENTANG
PENETAPAN UNIT PELAYANAN RAWAT JALAN, JENIS LAYANAN POLIKLINIK SPESIALIS BEDAH, JAM BUKA LAYANAN, DAN TIM PENANGGUNG JAWAB UNIT
DIREKTUR [NAMA RUMAH SAKIT / KLINIK],
| Menimbang | : | a. bahwa dalam rangka meningkatkan mutu, keselamatan pasien, serta efisiensi penyelenggaraan pelayanan kesehatan rujukan di [Nama Rumah Sakit / Klinik], perlu ditetapkan struktur dan operasional Unit Pelayanan Rawat Jalan secara jelas dan terukur; / b. bahwa Poliklinik Spesialis Bedah merupakan salah satu layanan unggulan dan rujukan yang membutuhkan pengaturan jenis layanan, jadwal operasional, serta pembagian tugas penanggung jawab yang pasti; / c. bahwa berdasarkan pertimbangan sebagaimana dimaksud pada huruf a dan b, perlu ditetapkan dengan Surat Keputusan Direktur [Nama Rumah Sakit / Klinik]. |
| Mengingat | : | 1. Undang-Undang Republik Indonesia yang berlaku di bidang Kesehatan dan Perumahsakitan; / 2. Peraturan Menteri Kesehatan yang mengatur tentang Standar Pelayanan Minimal, Izin dan Penyelenggaraan Pelayanan Rawat Jalan, serta Penyelenggaraan Rekam Medis dan Keselamatan Pasien; / 3. Peraturan Internal Rumah Sakit (Hospital Bylaws) / Statuta [Nama Rumah Sakit / Klinik]; / 4. Struktur Organisasi dan Tata Kelola (SOTK) [Nama Rumah Sakit / Klinik]. |

MEMUTUSKAN:
| Menetapkan | : | KEPUTUSAN DIREKTUR [NAMA RUMAH SAKIT / KLINIK] TENTANG PENETAPAN UNIT PELAYANAN RAWAT JALAN, JENIS LAYANAN POLIKLINIK SPESIALIS BEDAH, JAM BUKA LAYANAN, DAN TIM PENANGGUNG JAWAB UNIT. |

PASAL 1
Penetapan Unit Pelayanan Rawat Jalan
1. Menetapkan Unit Pelayanan Rawat Jalan sebagai unit fungsional di bawah koordinasi [Bidang Pelayanan Medis / Wakil Direktur Pelayanan] yang menyelenggarakan pelayanan promotif, preventif, kuratif, dan rehabilitatif rawat jalan.
2. Unit Pelayanan Rawat Jalan bertugas mengelola alur pasien rawat jalan mulai dari pendaftaran, triase/skrining awal, pemeriksaan dokter spesialis, tindakan medis rawat jalan, rujukan internal/eksternal, hingga edukasi dan perencanaan pulang/kontrol.
PASAL 2
Jenis Layanan Poliklinik Spesialis Bedah
1. Di dalam Unit Pelayanan Rawat Jalan diselenggarakan Poliklinik Spesialis Bedah yang melayani konsultasi, pemeriksaan diagnostik awal, perawatan luka, tindakan bedah minor rawat jalan, serta evaluasi pra- dan pasca-operasi.
2. Jenis subspesialisasi/layanan yang dibuka di Poliklinik Spesialis Bedah meliputi:
•  Bedah Umum: Konsultasi dan tindakan bedah umum, penanganan benjolan/tumor superfisial, hernia, abses, perawatan luka akut/kronis, serta persiapan tindakan operatif.
•  Bedah Orthopedi & Traumatologi (opsional, sesuaikan): Penanganan kelainan muskuloskeletal, cedera olahraga/fraktur non-akut, kontrol pasca-tindakan orthopedi.
•  Bedah Urologi (opsional, sesuaikan): Konsultasi dan evaluasi saluran kemih, prostat, batu saluran kemih, serta tindakan urologi rawat jalan.
•  Bedah Digestif / Onkologi / Anak / Vaskular (sesuaikan dengan ketersediaan dokter spesialis): Layanan konsultasi dan tindak lanjut sesuai kompetensi dokter spesialis terkait.
PASAL 3
Jam Buka Layanan
1. Jam buka layanan Unit Pelayanan Rawat Jalan dan Poliklinik Spesialis Bedah ditetapkan sebagai berikut:
•  Senin – Kamis: [08.00 – 14.00 WIB] (atau sesuai pembagian sesi pagi/sore)
•  Jumat: [08.00 – 11.30 WIB / 13.00 – 16.00 WIB]
•  Sabtu: [08.00 – 12.00 WIB] (opsional)
•  Minggu & Hari Libur Nasional: Tutup (pelayanan gawat darurat dialihkan ke IGD)
2. Jadwal praktik masing-masing Dokter Spesialis Bedah diatur lebih lanjut dalam jadwal praktik dokter yang disahkan oleh [Kepala Bidang Pelayanan Medis / Direktur] dan diinformasikan kepada pasien.
3. Perubahan jadwal buka layanan atau cuti dokter spesialis wajib diinformasikan kepada unit terkait dan pasien paling lambat [H-2 / 2 x 24 jam] kecuali dalam keadaan darurat/mendesak.
PASAL 4
Penetapan Tim / Penanggung Jawab Unit
1. Menetapkan susunan Tim / Penanggung Jawab Unit Pelayanan Rawat Jalan dan Poliklinik Spesialis Bedah sebagai berikut:
•  Penanggung Jawab / Kepala Instalasi Rawat Jalan: [Nama Lengkap, Gelar]
•  Koordinator / Penanggung Jawab Poliklinik Spesialis Bedah: [Nama Lengkap, Gelar, Sp.B]
•  Kepala Ruangan / Perawat Penanggung Jawab Rawat Jalan: [Nama Lengkap, Gelar, S.Kep., Ns. / A.Md.Kep.]
•  Tim Keperawatan Poliklinik Bedah & Tindakan Minor: [Nama Perawat 1], [Nama Perawat 2]
•  Staf Administrasi & Pendaftaran Rawat Jalan: [Nama Petugas Administrasi]
2. Uraian tugas pokok penanggung jawab unit sebagaimana tercantum pada Lampiran I yang merupakan bagian tidak terpisahkan dari Surat Keputusan ini.
PASAL 5
Pembiayaan dan Evaluasi
1. Segala biaya yang timbul akibat pelaksanaan Surat Keputusan ini dibebankan pada anggaran operasional [Nama Rumah Sakit / Klinik] tahun berjalan.
2. Evaluasi kinerja layanan, ketepatan jam buka, dan mutu pelayanan Poliklinik Spesialis Bedah dilaksanakan secara berkala setiap [bulan / triwulan] dan dilaporkan kepada Direktur.
PASAL 6
Ketentuan Penutup
1. Keputusan ini mulai berlaku sejak tanggal ditetapkan, dengan ketentuan apabila di kemudian hari terdapat kekeliruan dalam penetapannya akan dilakukan perbaikan sebagaimana mestinya.
2. Dengan berlakunya Keputusan ini, maka ketentuan terdahulu yang bertentangan dengan Surat Keputusan ini dicabut dan dinyatakan tidak berlaku.
|  | Ditetapkan di: [Kota] / Pada tanggal: [Tanggal, Bulan, Tahun] /  / DIREKTUR [NAMA RUMAH SAKIT / KLINIK], /  /  /  / [Nama Lengkap Direktur, Gelar] / NIP / NIK: [Nomor Induk] |

LAMPIRAN I
KEPUTUSAN DIREKTUR [NAMA RUMAH SAKIT / KLINIK]
NOMOR: [445/SK-DIR/RS/XII/2026]
TENTANG PENETAPAN UNIT PELAYANAN RAWAT JALAN, JENIS LAYANAN POLIKLINIK SPESIALIS BEDAH, JAM BUKA LAYANAN, DAN TIM PENANGGUNG JAWAB UNIT
RINCIAN TUGAS TIM / PENANGGUNG JAWAB UNIT
| Jabatan / Peran | Tugas & Tanggung Jawab Utama |
| Kepala Instalasi Rawat Jalan | Mengkoordinasikan operasional harian rawat jalan, memastikan kepatuhan jam buka layanan, memantau indikator mutu & keselamatan pasien, serta melaporkannya kepada Direktur. |
| Koordinator / Penanggung Jawab Poliklinik Spesialis Bedah | Mengawal standar pelayanan medis bedah, menyusun alur konsultasi & tindakan bedah rawat jalan, serta menjadi rujukan koordinasi klinis dokter spesialis bedah. |
| Kepala Ruangan / Perawat Penanggung Jawab Rawat Jalan | Mengatur penjadwalan dan pembagian tugas perawat rawat jalan, memantau ketersediaan sarana-prasarana medis, serta mengawasi kepatuhan standar operasional prosedur. |
| Tim Keperawatan Poliklinik Bedah & Tindakan Minor | Melakukan skrining/asesmen keperawatan, menyiapkan alat steril & tindakan bedah minor, menjaga pencegahan dan pengendalian infeksi (PPI), serta mengedukasi pasien pra- dan pasca-tindakan. |
| Staf Administrasi & Pendaftaran Rawat Jalan | Mengelola registrasi pasien, penjadwalan kontrol/tindakan, kelengkapan berkas rekam medis, dan koordinasi penjaminan (BPJS/asuransi/umum). |

Ditetapkan di: [Kota]
Pada tanggal: [Tanggal, Bulan, Tahun]

DIREKTUR [NAMA RUMAH SAKIT / KLINIK],



[Nama Lengkap Direktur, Gelar]
NIP / NIK: [Nomor Induk]
## 2. Kelompok SPO/SOP Utama di Poli Bedah Rawat Jalan
SPO di poliklinik spesialis bedah disusun agar setiap langkah asuhan klinis, keselamatan pasien, dan dukungan operasional berjalan seragam dan terukur.
Alur Pasien & Asuhan Klinis:
Penerimaan dan pemanggilan pasien sesuai nomor antrean serta verifikasi identitas pasien.
Skrining awal, pengukuran tanda-tanda vital, anamnesis/pengkajian keperawatan dan medis, serta pengisian Catatan Perkembangan Pasien Terintegrasi (CPPT) pada rekam medis.
Konsultasi dokter spesialis bedah, penetapan diagnosis, rencana terapi operatif maupun non-operatif, penerbitan resep, serta penjadwalan kontrol, pemeriksaan penunjang, rujukan, atau rawat inap/tindakan operasi.
Tindakan Bedah Minor & Keselamatan Pasien:
Persiapan pasien dan pemberian informed consent sebelum tindakan bedah minor (seperti wound toilet/perawatan luka, debridement, insisi abses, eksisi, sirkumsisi, atau angkat jahitan).
Identifikasi pasien, penandaan lokasi operasi (site marking) bila relevan, komunikasi efektif, serta pencegahan risiko jatuh dan infeksi terkait layanan kesehatan.
Edukasi pra- dan pascatindakan serta discharge instruction tertulis (perawatan luka di rumah, tanda bahaya infeksi/perdarahan, jadwal kontrol, dan penggunaan obat).
PPI, Alat Kesehatan, Logistik & Kondisi Darurat:
Kebersihan tangan, penggunaan Alat Pelindung Diri (APD), dekontaminasi permukaan ruang pemeriksaan/tindakan, serta pengelolaan limbah medis tajam dan infeksius.
Penyiapan, sterilisasi/CSSD, penyimpanan (prinsip FIFO/FEFO dan pengecekan kedaluwarsa), pencatatan pemakaian BMHP/alkes, serta kalibrasi/pemeliharaan alat medis.
Penanganan kegawatdaruratan/perburukan kondisi pasien di poli bedah (stabilisasi awal dan transfer cepat ke IGD/ruang tindakan/kamar operasi), pelaporan insiden keselamatan pasien, serta penanganan gangguan SIMRS (down system).
3. Kelengkapan Dokumen Pendukung di Unit
Selain regulasi dan SPO, audit atau evaluasi mutu unit biasanya memeriksa kelengkapan operasional berikut:
| Kategori Dokumen | Contoh Isi / Fungsi di Poli Bedah |
| Dokumen Kredensial & Legalitas SDM | Bukti STR, SIP, SPK, dan RKK aktif bagi dokter spesialis bedah serta perawat pelaksana. |
| Formulir & Rekam Medis | Lembar skrining, asesmen awal, CPPT, lembar informed consent tindakan, formulir permintaan penunjang, dan lembar edukasi/kontrol. |
| Logbook & Daftar Inventaris | Logbook pemakaian alkes/BMHP, kartu stok/pemantauan kedaluwarsa, jadwal pembersihan/sterilisasi alat, dan daftar inventaris ruang. |
| Pencatatan Mutu & Keselamatan | Rekap indikator mutu unit (misalnya waktu tunggu rawat jalan, kepatuhan identifikasi, kepatuhan informed consent atau site marking), laporan insiden keselamatan pasien, dan evaluasi kepatuhan SPO. |

## Dokumen Aktifitas
dibuat pdf siap cetak otomatis sesuai identitas pasien, siap cetak/ pdf;
## 1. TRIASE RED FLAGS BEDAH
## 2. SOP ALUR RUJUKAN CITO KE IGD
## 3. SURAT KONTROL PASCA-OPERASI
## 4. DISPOSISI RAWAT INAP
## 5. SURAT RUJUKAN EKSTERNAL
## 6. SURAT RESUME RAWAT JALAN
## 7. SURAT PENGANTAR RAWAT INAP
8. ASESMEN PRA-BEDAH (PRE-OPERATIVE ASSESSMENT)
9. SURAT PENGANTAR OPERASI
| PAKET DOKUMEN KLINIS BEDAH, RUJUKAN & RAWAT INAP  |  BAGIAN 1 / TRIASE RED FLAGS BEDAH / Identifikasi tanda bahaya klinis (red flags) pada pasien bedah (pra-operasi, pasca-operasi, maupun rawat jalan bedah) |

A. Parameter Klinis dan Tanda Bahaya (Red Flags)
| Sistem / Domain | Tanda Bahaya (Red Flags) | Implikasi Klinis & Tindakan Segera |
| Hemodinamik & Perdarahan | Perdarahan aktif/masif pada luka atau drain; nadi cepat/lemah (takikardia); tekanan darah turun/hipotensi; akral dingin & pucat; CRT > 3 detik; syok hemoragik. | Risiko syok hipovolemik/hemoragik. Aktifkan alur Cito ke IGD, pasang akses IV besar, resusitasi cairan, lapor DPJP bedah segera. |
| Jalan Napas & Pernapasan | Stridor, retraksi dinding dada, sesak napas berat/takipnea, sianosis, saturasi O2 < 92% (atau turun drastis), emfisema subkutis, hematoma leher/trakea. | Ancaman obstruksi jalan napas/gagal napas. Berikan oksigen tinggi, posisi aman, rujuk Cito ke IGD / tim resusitasi. |
| Neurologis & Kesadaran | Penurunan kesadaran tiba-tiba (GCS turun), gelisah/agitasi berat, lateralisasi/defisit neurologis fokal, nyeri kepala hebat mendadak pasca-tindakan/cedera. | Dugaan hipoksia serebral, perdarahan intrakranial, atau komplikasi anestesi/bedah. Transfer Cito ke IGD dengan pemantauan ketat. |
| Nyeri & Perfusi Ekstremitas | Nyeri hebat yang tidak responsif analgesik standar, nyeri meningkat tajam pasca-operasi, 5P pada ekstremitas (Pain, Pallor, Pulselessness, Paresthesia, Paralysis), sindrom kompartemen. | Dugaan iskemia akut, sindrom kompartemen, atau komplikasi vaskular/bedah. Evaluasi segera ke IGD / DPJP bedah. |
| Infeksi & Sepsis | Demam tinggi (>= 38,5°C) atau hipotermia (< 36°C), menggigil, kemerahan menyebar cepat (selulitis progresif), pus/nanah berbau, dehisen luka, tanda sepsis/syok septik. | Risiko sepsis/fasilitis nekrotikans. Lakukan stabilisasi awal, kultur/antibiotik sesuai indikasi, rujuk Cito ke IGD / rawat inap. |
| Gastrointestinal & Genitourinaria | Abdomen tegang/defans muskular, nyeri perut akut progresif, muntah berulang/muntah darah/feses hitam, distensi abdomen hebat, retensi urin akut/anuria (< 0,5 mL/kg/jam). | Dugaan peritonitis, obstruksi/perforasi, ileus, atau gagal ginjal akut pasca-bedah. Rujuk Cito ke IGD untuk evaluasi bedah. |

B. Keputusan Triase Cepat
| KLASIFIKASI TRIASE CEPAT PASIEN BEDAH / • Merah (Kritis / Cito): Terdapat minimal 1 tanda red flag mayor (syok, gangguan jalan napas/napas, penurunan kesadaran, perdarahan aktif tidak terkendali, tanda iskemia/kompartemen, atau syok septik). Segera jalankan SOP Alur Rujukan Cito ke IGD. / • Kuning (Urgent): Gejala bedah akut atau nyeri signifikan tanpa tanda syok/gagal napas/penurunan kesadaran. Perlu pemeriksaan dokter/DPJP segera dan observasi ketat. / • Hijau (Non-Urgent / Kontrol): Kondisi stabil, luka operasi baik, tanda vital normal, tanpa red flags. Dapat dijadwalkan kontrol atau edukasi rawat jalan. |

| PAKET DOKUMEN KLINIS BEDAH, RUJUKAN & RAWAT INAP  |  BAGIAN 2 / SOP ALUR RUJUKAN CITO KE IGD / Pemindahan pasien kondisi gawat darurat atau red flags bedah ke Instalasi Gawat Darurat (IGD) secara cepat dan terkoordinasi |

| Tujuan | Menjamin pemindahan pasien dengan kondisi gawat darurat atau red flags bedah dari unit rawat jalan/poliklinik/ruang tindakan ke Instalasi Gawat Darurat (IGD) secara cepat, aman, dan terkoordinasi. |
| Ruang Lingkup | Seluruh staf medis, perawat, dan petugas pendukung di poliklinik/rawat jalan/unit tindakan yang menangani pasien dengan indikasi rujukan Cito ke IGD. |

A. Prosedur / Langkah-Langkah
| Langkah | Tahap Prosedur | Uraian Pelaksanaan |
| 1 | Identifikasi Red Flags & Keputusan Cito | Petugas/dokter melakukan penilaian cepat ABCDE dan skrining Triase Red Flags Bedah. Jika ditemukan tanda bahaya kritis, tetapkan status rujukan CITO. |
| 2 | Stabilisasi Awal di Lokasi Asal | Amankan jalan napas, berikan suplementasi oksigen sesuai kebutuhan, kendalikan perdarahan eksternal dengan balut tekan, pasang akses intravena bila diperlukan, dan posisikan pasien secara aman. |
| 3 | Komunikasi & Serah Terima (SBAR) ke IGD | Perawat/dokter unit asal menghubungi perawat/dokter triase IGD secara langsung (telepon/interkom) menggunakan metode SBAR (Situation, Background, Assessment, Recommendation) serta menginformasikan perkiraan waktu tiba. |
| 4 | Penyiapan Transportasi & Pendampingan | Siapkan brankar/kursi roda/alat bantu transfer yang sesuai, oksigen portabel, dan peralatan darurat dasar. Pasien dengan kondisi kritis wajib didampingi perawat/tenaga medis kompeten selama perjalanan. |
| 5 | Serah Terima Pasien di IGD | Petugas pendamping menyerahkan pasien beserta ringkasan kondisi klinis, hasil pemeriksaan yang ada, dan catatan tindakan awal kepada perawat/dokter IGD secara langsung dan terdokumentasi. |
| 6 | Pencatatan & Evaluasi Waktu Tanggap | Catat waktu keputusan Cito, waktu komunikasi ke IGD, waktu keberangkatan, dan waktu tiba di IGD pada rekam medis/buku register sebagai indikator mutu keselamatan pasien. |

| PAKET DOKUMEN KLINIS BEDAH, RUJUKAN & RAWAT INAP  |  BAGIAN 3 / SURAT KONTROL PASCA-OPERASI / Surat tindak lanjut pemeriksaan dan kontrol pasca-operasi di poliklinik / DPJP |

SURAT KONTROL PASCA-OPERASI
| KOP FASILITAS KESEHATAN / RUMAH SAKIT / Alamat: [Alamat Fasilitas Kesehatan]  |  Telp: [Nomor Telepon]  |  Nomor Surat: [Nomor Surat Kontrol]  |  Tanggal: [DD/MM/YYYY] |

Kepada Yth.
Dokter Penanggung Jawab Pelayanan (DPJP) / Poliklinik Bedah
Di tempat

Dengan hormat,
Mohon pemeriksaan dan tindak lanjut kontrol pasca-operasi bagi pasien berikut:
| Nama Pasien | [Nama Lengkap Pasien] |
| Nomor Rekam Medis (No. RM) | [Nomor RM] |
| Tanggal Lahir / Usia / Jenis Kelamin | [DD/MM/YYYY] / [Usia] th / [L/P] |
| Diagnosis Pra / Pasca-Operasi | [Diagnosis] |
| Jenis Tindakan / Tanggal Operasi | [Nama Tindakan Operasi]  |  Tanggal Operasi: [DD/MM/YYYY] |
| Jadwal Kontrol Berikutnya | Hari/Tanggal: [Hari, DD/MM/YYYY]  |  Jam: [Pukul WIB]  |  Unit: [Poliklinik Bedah] |
| Instruksi & Catatan Perawatan Luka | [Jadwal ganti balutan, perawatan luka, aktivitas fisik, obat yang dibawa pulang] |
| Tanda Bahaya (Segera ke IGD) | Perdarahan aktif/tembus balutan, demam tinggi, nyeri hebat bertambah, bengkak/kemerahan/pus pada luka, sesak napas, atau keluhan gawat darurat lainnya. |

Atas perhatian dan kerja samanya kami ucapkan terima kasih.
|  | [Kota], [DD/MM/YYYY] / Dokter yang Merawat / DPJP /  /  /  / ( _____________________________ ) / Nama Lengkap & SIP / Identitas |

| PAKET DOKUMEN KLINIS BEDAH, RUJUKAN & RAWAT INAP  |  BAGIAN 4 / DISPOSISI RAWAT INAP / Formulir disposisi rawat inap pasien dari unit asal ke ruang perawatan atau rujukan lanjutan |

| FORMULIR DISPOSISI RAWAT INAP / Unit Asal: [Poliklinik / IGD / Unit Tindakan]  |  Tanggal & Jam: [DD/MM/YYYY - HH:MM WIB] |

| Nama Pasien / No. RM | [Nama Lengkap Pasien] / [Nomor RM] |
| Usia / Jenis Kelamin / Penjamin | [Usia] th / [L/P] / [BPJS / Umum / Asuransi] |
| Ringkasan Temuan Klinis & Tanda Vital | TD: [mmHg] | Nadi: [x/mnt] | Napas: [x/mnt] | Suhu: [°C] | SpO2: [%] / Keluhan & pemeriksaan fisik singkat: [Ringkasan] |
| Diagnosis Kerja / Diagnosis Utama | [Diagnosis Kerja] (ICD-10: [Kode bila ada]) |
| Keputusan Disposisi | [ ] Rawat Inap Ruang Biasa / Bangsal    [ ] Rawat Inap High Care / ICU / HCU / [ ] Rawat Inap Isolasi                   [ ] Rujuk ke Fasilitas Kesehatan Lanjutan |
| DPJP / Dokter Konsulen | [Nama DPJP] (Spesialis [Bidang]) |
| Prioritas / Kelas / Ruang Tujuan | Prioritas: [Cito / Segera / Terencana] | Hak Kelas: [Kelas] | Ruang: [Nama Ruang / Menunggu Tempat Tidur] |
| Instruksi Awal & Terapi Sementara | [Puasa / Diet, IVFD, O2, obat awal, pemeriksaan penunjang yang belum/sedang berjalan] |

| Petugas / Perawat Pemberi Disposisi /  /  /  / ( _____________________________ ) / Nama Lengkap & SIP / Identitas | Dokter Pemeriksa / DPJP /  /  /  / ( _____________________________ ) / Nama Lengkap & SIP / Identitas |

| PAKET DOKUMEN KLINIS BEDAH, RUJUKAN & RAWAT INAP  |  BAGIAN 5 / SURAT RUJUKAN EKSTERNAL / Surat rujukan antar-fasilitas kesehatan untuk penanganan atau pemeriksaan lebih lanjut |

| KOP FASILITAS KESEHATAN PERUJUK / Alamat: [Alamat Lengkap]  |  Telp: [Nomor Telepon]  |  Kode Faskes: [Kode] / Nomor Rujukan: [Nomor Surat Rujukan]  |  Tanggal: [DD/MM/YYYY] |

Kepada Yth.
Direktur / Kepala IGD / Dokter Spesialis
Di [Nama Rumah Sakit / Fasilitas Kesehatan Tujuan]
[Alamat Faskes Tujuan]

Dengan hormat,
Bersama ini kami rujuk pasien dengan kondisi klinis sebagai berikut untuk penanganan/pemeriksaan lebih lanjut sesuai kompetensi:
| Nama Pasien | [Nama Lengkap Pasien] |
| Nomor Rekam Medis / NIK / JKN | RM: [No. RM] | NIK: [NIK] | No. Kartu: [No. JKN/Asuransi] |
| Tanggal Lahir / Usia / Jenis Kelamin | [DD/MM/YYYY] / [Usia] th / [L/P] |
| Anamnesis & Pemeriksaan Fisik | [Keluhan utama, riwayat penyakit/tindakan, tanda vital saat dirujuk, status kesadaran] |
| Hasil Penunjang & Tindakan yang Telah Diberikan | [Hasil lab/radiologi/EKG, cairan infus, obat, oksigen, balut tekan/stabilisasi] |
| Diagnosis Kerja | [Diagnosis Kerja] |
| Alasan / Tujuan Rujukan | [Kebutuhan tindakan operatif/spesialistik, fasilitas ICU/penunjang lanjutan, atau keterbatasan sarana] |
| Kategori Rujukan | [ ] Rujukan Gawat Darurat / Cito    [ ] Rujukan Rawat Jalan / Spesialistik Terencana |

Demikian surat rujukan ini kami sampaikan. Mohon informasi balik atas penanganan pasien selanjutnya. Terima kasih atas bantuannya.
|  | [Kota], [DD/MM/YYYY] / Dokter yang Merujuk /  /  /  / ( _____________________________ ) / Nama Lengkap & SIP / Identitas |

| PAKET DOKUMEN KLINIS BEDAH, RUJUKAN & RAWAT INAP  |  BAGIAN 6 / SURAT RESUME RAWAT JALAN / Ringkasan pelayanan rawat jalan, hasil pemeriksaan, terapi, dan rencana tindak lanjut |

| KOP FASILITAS KESEHATAN — RINGKASAN PELAYANAN RAWAT JALAN (RESUME RAWAT JALAN) / Alamat: [Alamat Lengkap]  |  Telp: [Nomor Telepon]  |  Tanggal Kunjungan: [DD/MM/YYYY]  |  Poliklinik/Unit: [Nama Poliklinik] |

| Nama Pasien / No. RM | [Nama Lengkap Pasien] / [Nomor RM] |
| Tanggal Lahir / Usia / Jenis Kelamin | [DD/MM/YYYY] / [Usia] th / [L/P] |
| Keluhan Utama & Riwayat Singkat | [Keluhan utama dan perjalanan penyakit/tindakan sebelumnya] |
| Pemeriksaan Fisik & Tanda Vital | TD: [mmHg] | Nadi: [x/mnt] | Napas: [x/mnt] | Suhu: [°C] | SpO2: [%] / Temuan penting: [Hasil pemeriksaan fisik] |
| Hasil Pemeriksaan Penunjang | [Ringkasan hasil laboratorium, pencitraan/radiologi, atau pemeriksaan lain] |
| Diagnosis (Utama & Penyerta) | Diagnosis Utama: [Diagnosis Utama] / Diagnosis Penyerta: [Diagnosis Penyerta / Tidak ada] |
| Tindakan / Terapi yang Diberikan | [Tindakan medis/keperawatan di rawat jalan dan resep/obat yang diberikan] |
| Rencana Tindak Lanjut & Edukasi | [Jadwal kontrol ulang, pemeriksaan lanjutan, anjuran perawatan/diet/aktivitas, serta edukasi tanda bahaya] |

|  | [Kota], [DD/MM/YYYY] / Dokter Penanggung Jawab Pelayanan (DPJP) /  /  /  / ( _____________________________ ) / Nama Lengkap & SIP / Identitas |

| PAKET DOKUMEN KLINIS BEDAH, RUJUKAN & RAWAT INAP  |  BAGIAN 7 / SURAT PENGANTAR RAWAT INAP / Surat pengantar penerimaan pasien rawat inap ke bagian admisi atau ruang perawatan tujuan |

| KOP FASILITAS KESEHATAN / Alamat: [Alamat Lengkap]  |  Telp: [Nomor Telepon]  |  Nomor: [Nomor Surat Pengantar]  |  Tanggal & Jam: [DD/MM/YYYY - HH:MM WIB] |

Kepada Yth.
Petugas Admisi / Ruang Rawat Inap
Di [Nama Rumah Sakit / Ruang Perawatan Tujuan]

Dengan hormat,
Mohon penerimaan pasien berikut untuk menjalani perawatan inap:
| Nama Pasien | [Nama Lengkap Pasien] |
| Nomor Rekam Medis / NIK | [Nomor RM] / [NIK] |
| Tanggal Lahir / Usia / Jenis Kelamin | [DD/MM/YYYY] / [Usia] th / [L/P] |
| Alamat & No. Telepon Keluarga | [Alamat]  |  Telp: [Nomor Telepon] |
| Diagnosis Masuk | [Diagnosis Masuk] |
| Indikasi Rawat Inap | [Alasan medis memerlukan perawatan inap, observasi, tindakan, atau terapi parenteral] |
| Jenis Perawatan & Kelas | Jenis: [Rawat Inap Umum / Bedah / High Care / Isolasi] | Kelas Perawatan: [Kelas] |
| Instruksi / Tindakan Awal | [Terapi cairan, obat, oksigen, puasa, atau persiapan pemeriksaan penunjang] |

Demikian surat pengantar rawat inap ini dibuat untuk dipergunakan sebagaimana mestinya. Atas bantuannya kami ucapkan terima kasih.
| Penerima / Petugas Admisi /  /  /  / ( _____________________________ ) / Nama Lengkap & SIP / Identitas | Dokter yang Memeriksa / DPJP /  /  /  / ( _____________________________ ) / Nama Lengkap & SIP / Identitas |

| FORMULIR & DOKUMEN KLINIS BEDAH  |  DOC-BED-01 / ASESMEN PRA-BEDAH (PRE-OPERATIVE ASSESSMENT) / Evaluasi klinis, risiko perioperatif, kesiapan anestesi/tindakan, dan verifikasi keselamatan pasien sebelum pembedahan |

A. Identitas Pasien & Informasi Kunjungan
| Nama Lengkap Pasien / No. RM | [Nama Lengkap Pasien]   |   No. RM: [Nomor Rekam Medis] |
| Tanggal Lahir / Usia / Jenis Kelamin | [DD/MM/YYYY]   |   [Usia] Tahun   |   [ Laki-laki / Perempuan ] |
| Tanggal & Jam Asesmen | [DD/MM/YYYY]   |   Pukul: [HH:MM WIB] |
| Unit Asal / Penjamin | [Poliklinik Bedah / IGD / Ruang Rawat Inap]   |   [BPJS / Umum / Asuransi] |
| Diagnosis Pra-Operasi | [Diagnosis Pra-Operasi]   |   Kode ICD-10: [Kode ICD-10] |
| Rencana Tindakan / Operasi | [Nama Tindakan / Operasi]   |   Sisi/Lokasi: [Kanan / Kiri / Bilateral / Medial] |
| DPJP Bedah & Dokter Anestesi | DPJP Bedah: [Nama & Gelar]   |   Anestesi: [Nama & Gelar / Lokal] |

B. Anamnesis Terfokus Pra-Bedah & Tanda Vital
| Keluhan Utama & Riwayat Penyakit Sekarang | [Keluhan utama, onset, durasi, perkembangan gejala, riwayat benjolan/nyeri/infeksi/trauma] |
| Riwayat Operasi & Anestesi Sebelumnya | [ ] Tidak ada   [ ] Ada: Jenis operasi [____], Tahun [____], Komplikasi: [Tidak / Mual muntah / Sulit jalan napas / Lainnya] |
| Riwayat Penyakit Komorbid | [ ] Hipertensi   [ ] Diabetes Melitus   [ ] Penyakit Jantung   [ ] Asma/PPOK   [ ] Gangguan Ginjal/Hepar   [ ] Gangguan Koagulasi   [ ] Lainnya: [____] |
| Riwayat Alergi (Obat / Makanan / Lateks) | [ ] Tidak ada alergi yang diketahui   [ ] Alergi: [Nama Zat/Obat] — Reaksi: [Ruam / Sesak / Syok anafilaksis / Lainnya] |
| Riwayat Penggunaan Obat & Antikoagulan | [Antihipertensi, insulin/OHO, antiplatelet/aspirin/clopidogrel, antikoagulan warfarin/NOAC, kortikosteroid, suplemen/herbal — Instruksi penghentian/penyesuaian: ____] |
| Status Puasa (NPO) | Makan padat terakhir: [DD/MM/YYYY - HH:MM] | Cairan bening terakhir: [DD/MM/YYYY - HH:MM] | Memenuhi syarat puasa: [ Ya / Tidak ] |
| Tanda Vital & Antropometri | TD: [___/___ mmHg] | Nadi: [___ x/mnt] | Napas: [___ x/mnt] | Suhu: [___ °C] | SpO2: [___ %] | BB: [___ kg] | TB: [___ cm] | IMT: [___ kg/m²] |

C. Pemeriksaan Fisik Sistemik & Penilaian Risiko Perioperatif
| Domain / Sistem | Hasil Pemeriksaan & Skrining | Catatan Risiko / Tindak Lanjut |
| Kesadaran & Jalan Napas | GCS: E[__]V[__]M[__] | Jalan napas bebas/paten | Mallampati: [I/II/III/IV] | Gigi palsu/gigi goyang/perhiasan: [Tidak / Ya — dilepas] | Evaluasi risiko kesulitan intubasi/sedasi bila anestesi umum/regional. |
| Kardiorespirasi | Bunyi jantung: [Normal/Bising] | Suara napas: [Vesikuler/Ronki/Wheezing] | Toleransi aktivitas (METs): [< 4 METs / >= 4 METs] | Konsultasi jantung/paru bila terdapat tanda dekompensasi atau risiko tinggi. |
| Abdomen & Area Operasi | Status lokalis area operasi: [Uraikan ukuran, konsistensi, nyeri tekan, tanda radang, integritas kulit, penandaan lokasi/site marking] | Pastikan penandaan area operasi (site marking) jelas dan terverifikasi. |
| Risiko Perdarahan & Tromboemboli | Riwayat mudah memar/perdarahan: [Ya/Tidak] | Skor Caprini / Risiko DVT-PE: [Rendah / Sedang / Tinggi] | Siapkan pemeriksaan koagulasi/darah lengkap & profilaksis tromboemboli sesuai indikasi. |
| Status Fungsional & Nyeri | Skor Nyeri (VAS/NRS): [0 - 10] | Skor Risiko Jatuh: [Rendah / Sedang / Tinggi] | Status Gizi / Risiko Dekubitus: [Normal / Berisiko] | Terapkan pencegahan jatuh, manajemen nyeri awal, dan perlindungan kulit. |

D. Pemeriksaan Penunjang & Kesimpulan Kelaikan Operasi
| Hasil Laboratorium & Penunjang | Hb: [___ g/dL] | Leukosit: [___ /uL] | Trombosit: [___ /uL] | GDS: [___ mg/dL] | PT/APTT/INR: [___] | Ur/Cr: [___] | EKG/Ro/USG: [Hasil] |
| Klasifikasi Status Fisik ASA | [ ] ASA I (Sehat)   [ ] ASA II (Penyakit sistemik ringan)   [ ] ASA III (Penyakit sistemik berat)   [ ] ASA IV (Ancaman jiwa konstan) |
| Kesimpulan Asesmen Pra-Bedah | [ ] Laik / Siap Operasi sesuai jadwal   [ ] Laik dengan catatan/persiapan khusus   [ ] Tunda operasi untuk optimalisasi/konsultasi lanjutan |
| Rencana Persiapan Pra-Operasi | [Cukur/persiapan kulit sesuai SOP, antibiotik profilaksis, infus/cairan, persediaan darah, informed consent/e-Consent, edukasi pasien] |

| Perawat / Tenaga Kesehatan Pengkaji /  /  /  / ( _____________________________ ) / Nama Lengkap & SIP / NIK / Timestamp | Dokter Penanggung Jawab Pelayanan (DPJP) Bedah /  /  /  / ( _____________________________ ) / Nama Lengkap & SIP / NIK / Timestamp |

| FORMULIR & DOKUMEN KLINIS BEDAH  |  DOC-BED-02 / SURAT PENGANTAR OPERASI / Instruksi dan pengantar pelaksanaan tindakan pembedahan / operasi ke Instalasi Bedah Sentral (IBS) / Ruang Tindakan |

A. Identitas Pasien & Tujuan Pengantar
| Nomor Surat / Tanggal & Jam | [Nomor Surat Pengantar Operasi]   |   [DD/MM/YYYY] — Pukul: [HH:MM WIB] |
| Kepada Yth. | Kepala Instalasi Bedah Sentral (IBS) / Koordinator Ruang Tindakan / Tim Kamar Operasi |
| Nama Lengkap Pasien / No. RM | [Nama Lengkap Pasien]   |   No. RM: [Nomor Rekam Medis] |
| Tanggal Lahir / Usia / Jenis Kelamin | [DD/MM/YYYY]   |   [Usia] Tahun   |   [ Laki-laki / Perempuan ] |
| Asal Ruangan / Kelas Perawatan | [Poliklinik Bedah / IGD / Nama Ruang Rawat Inap]   |   Kelas: [Kelas Perawatan] |
| Penjamin Pembiayaan | [ ] BPJS Kesehatan / JKN   [ ] Asuransi Swasta   [ ] Umum / Mandiri   [ ] Jaminan Lainnya: [____] |

B. Rincian Rencana Operasi & Kesiapan Pra-Operasi
| Diagnosis Pra-Operasi | [Diagnosis Pra-Operasi Lengkap]   |   ICD-10: [Kode] |
| Rencana Tindakan / Nama Operasi | [Nama Tindakan / Operasi]   |   ICD-9-CM: [Kode bila ada] |
| Lokasi / Sisi Operasi (Site Marking) | [Kanan / Kiri / Bilateral / Garis Tengah / Organ Spesifik] — Sudah ditandai & diverifikasi: [ Ya / Tidak ] |
| Jenis Operasi & Kategori Jadwal | Jenis: [Elektif / Cito / Darurat]   |   Kategori: [Bedah Mayor / Sedang / Minor]   |   Rencana Jadwal: [DD/MM/YYYY - HH:MM WIB] |
| Jenis Anestesi yang Direncanakan | [ ] Anastesi Umum (GA)   [ ] Anastesi Regional (Spinal/Epidural/Blok)   [ ] Anastesi Lokal (LA)   [ ] Sedasi |
| DPJP Operator & Tim Pendukung | DPJP Operator: [Nama & Gelar] | Asisten: [Nama] | Dokter Anestesi: [Nama / Tidak perlu] |
| Kelengkapan Persiapan Pra-Operasi | [ ] Persetujuan Tindakan / e-Consent   [ ] Asesmen Pra-Bedah   [ ] Hasil Lab & Penunjang   [ ] Puasa Terpenuhi   [ ] Akses IV Terpasang   [ ] Persiapan Darah: [___ kantong]   [ ] Pelepasan Protesa/Perhiasan |

| CATATAN PENTING UNTUK TIM KAMAR OPERASI / RUANG TINDAKAN / Mohon dilakukan verifikasi ulang identitas pasien, diagnosis, rencana tindakan, penandaan area operasi (site marking), kelengkapan informed consent/e-Consent, serta pelaksanaan Sign-In, Time-Out, dan Sign-Out sesuai prosedur keselamatan pasien bedah. |

| Petugas Ruangan / Perawat Pengantar /  /  /  / ( _____________________________ ) / Nama Lengkap & SIP / NIK / Timestamp | Dokter Operator / DPJP Bedah /  /  /  / ( _____________________________ ) / Nama Lengkap & SIP / NIK / Timestamp |
