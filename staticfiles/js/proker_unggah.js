/* Unggah banyak berkas Program Kerja Unit, satu per satu dengan status per nama.
 * Per berkas: minta tiket, PUT langsung ke penyimpanan, lalu lapor selesai. Bila unggah
 * langsung tidak tersedia, berkas dikirim lewat rute formulir biasa. Tanpa pustaka;
 * tanpa skrip ini formulir tetap berjalan sebagai multipart biasa.
 */
(function () {
    'use strict';

    var berjalan = 0; // jumlah formulir yang sedang mengunggah
    var PESAN_PUTUS = 'Koneksi terputus. Coba lagi.';

    function kirim(metode, url, isi, header, kemajuan) {
        return new Promise(function (selesai, gagal) {
            var xhr = new XMLHttpRequest(); // fetch tidak melaporkan kemajuan unggah
            xhr.open(metode, url);
            Object.keys(header).forEach(function (k) { xhr.setRequestHeader(k, header[k]); });
            if (kemajuan) {
                xhr.upload.addEventListener('progress', function (e) {
                    if (e.lengthComputable) { kemajuan(Math.floor(e.loaded * 100 / e.total)); }
                });
            }
            xhr.onload = function () { selesai({ status: xhr.status, teks: xhr.responseText }); };
            xhr.onerror = xhr.onabort = function () { gagal(new Error(PESAN_PUTUS)); };
            xhr.send(isi);
        });
    }

    // 403, 404, 413, dan 5xx berupa HTML; JSON hanya diharapkan dari 200 dan 400.
    function bacaJawaban(res) {
        var data = null;
        try { data = JSON.parse(res.teks); } catch (e) { data = null; }
        if (res.status === 200 && data) { return data; }
        var pesan;
        if (data && data.error) { pesan = data.error; }
        else if (res.status === 403) { pesan = 'Anda tidak berhak mengunggah di sini, atau status program sudah berubah.'; }
        else if (res.status === 404) { pesan = 'Data tujuan unggahan tidak ditemukan.'; }
        else if (res.status === 413) { pesan = 'Berkas terlalu besar untuk dikirim lewat server.'; }
        else if (res.status === 200) { pesan = 'Jawaban server tidak dikenali. Muat ulang halaman lalu coba lagi.'; }
        else { pesan = 'Server menolak permintaan (kode ' + res.status + ').'; }
        var galat = new Error(pesan);
        // Ditolak setelah diperiksa (400): tiket tidak dipakai lagi.
        galat.ditolak = res.status === 400;
        throw galat;
    }

    function inisialisasi(form) {
        var input = form.querySelector('input[type="file"][name="berkas"]');
        var tombol = form.querySelector('button[type="submit"]');
        var area = form.querySelector('[data-status-unggah]');
        if (!input || !tombol || !area) { return; }
        var daftar = [];

        function isian(tambahan) {
            var data = new FormData(form);
            data.delete('berkas');
            Object.keys(tambahan).forEach(function (k) { data.append(k, tambahan[k]); });
            return data;
        }

        function keServer(url, data, kemajuan) {
            return kirim('POST', url, data, { 'X-Requested-With': 'XMLHttpRequest' }, kemajuan)
                .then(bacaJawaban);
        }

        function tulis(item, teks) { item.status.textContent = teks; }

        function persen(item) {
            var terakhir = -10;
            return function (n) {
                // Tiap 10% saja, agar pembaca layar tidak dibanjiri.
                if (n >= terakhir + 10 || (n === 100 && terakhir !== 100)) {
                    terakhir = n;
                    tulis(item, 'Mengunggah ' + n + '%');
                }
            };
        }

        function periksaUkuran(berkas) {
            var batas = Number(form.getAttribute('data-batas-dokumen'));
            var video = Number(form.getAttribute('data-batas-video'));
            if (video && /\.mp4$/i.test(berkas.name)) { batas = video; }
            if (batas && berkas.size > batas) {
                throw new Error('Ukuran berkas melebihi batas maksimal ' + Math.floor(batas / 1048576) + ' MB.');
            }
        }

        function laporSelesai(item) {
            tulis(item, 'Memeriksa');
            return keServer(form.getAttribute('data-url-selesai'), isian({ tiket: item.tiket }))
                .catch(function (galat) {
                    // Putus atau 5xx: tiket disimpan agar "Coba lagi" tidak menggandakan berkas.
                    if (galat.ditolak) { item.tiket = null; }
                    throw galat;
                });
        }

        function unggah(item) {
            var berkas = item.berkas;
            return Promise.resolve().then(function () {
                if (item.tiket) { return laporSelesai(item); }
                periksaUkuran(berkas);
                tulis(item, 'Mengunggah 0%');
                return keServer(form.getAttribute('data-url-tiket'),
                    isian({ nama: berkas.name, ukuran: String(berkas.size) }))
                    .then(function (jawab) {
                        if (!jawab.langsung) {
                            var data = isian({});
                            data.append('berkas', berkas, berkas.name);
                            return keServer(form.getAttribute('action'), data, persen(item));
                        }
                        return kirim('PUT', jawab.url_unggah, berkas,
                            { 'Content-Type': jawab.content_type }, persen(item))
                            .then(function (res) {
                                if (res.status < 200 || res.status > 299) {
                                    throw new Error('Penyimpanan menolak berkas (kode ' + res.status + ').');
                                }
                                item.tiket = jawab.tiket;
                                return laporSelesai(item);
                            });
                    });
            });
        }

        function tambahTombol(induk, teks, aksi) {
            var t = document.createElement('button');
            t.type = 'button';
            t.className = 'btn btn-sm btn-outline-secondary ms-2';
            t.textContent = teks;
            t.addEventListener('click', aksi);
            induk.appendChild(t);
        }

        function buatBaris(berkas) {
            var baris = document.createElement('li');
            var nama = document.createElement('span');
            var status = document.createElement('span');
            nama.textContent = berkas.name + ': ';
            status.textContent = 'Menunggu';
            baris.appendChild(nama);
            baris.appendChild(status);
            return { berkas: berkas, baris: baris, status: status, tiket: null, beres: false };
        }

        function akhiri() {
            var gagal = daftar.filter(function (i) { return !i.beres; });
            var lama = area.querySelector('[data-muat-ulang]');
            if (lama) { lama.remove(); }
            if (!gagal.length) {
                area.removeAttribute('data-ada-gagal');
                // Jangan memotong formulir lain yang sedang berjalan atau membuang daftar gagalnya.
                if (!berjalan && !document.querySelector('[data-ada-gagal]')) {
                    window.location.reload();
                    return;
                }
            } else {
                area.setAttribute('data-ada-gagal', '');
            }
            var wadah = document.createElement('div');
            wadah.setAttribute('data-muat-ulang', '');
            wadah.className = 'mt-1';
            tambahTombol(wadah, 'Muat ulang halaman', function () { window.location.reload(); });
            area.appendChild(wadah);
        }

        function jalankan(antrean) {
            if (tombol.disabled) { return; }
            tombol.disabled = true;
            berjalan += 1;
            if (form.querySelector('input[name="pemilik"][value="dokumen"]')) {
                // Daftar centang di halaman ini belum memuat dokumen baru; menyimpannya
                // akan melepas dokumen itu dari acuan. Aktif lagi setelah dimuat ulang.
                document.querySelectorAll('[data-tombol-regulasi]').forEach(function (t) { t.disabled = true; });
            }
            area.querySelectorAll('button').forEach(function (t) { t.remove(); });
            antrean.forEach(function (item) { tulis(item, 'Menunggu'); });
            // Berurutan; kegagalan satu berkas tidak menghentikan yang lain.
            antrean.reduce(function (rantai, item) {
                return rantai.then(function () {
                    return unggah(item).then(function () {
                        item.beres = true;
                        tulis(item, 'Selesai');
                    }, function (galat) {
                        tulis(item, 'Gagal: ' + galat.message);
                    });
                });
            }, Promise.resolve()).then(function () {
                tombol.disabled = false;
                berjalan -= 1;
                daftar.forEach(function (item) {
                    if (!item.beres) {
                        tambahTombol(item.baris, 'Coba lagi', function () { jalankan([item]); });
                        item.baris.lastChild.setAttribute('aria-label', 'Coba lagi ' + item.berkas.name);
                    }
                });
                akhiri();
            });
        }

        form.addEventListener('submit', function (e) {
            var berkas = Array.prototype.slice.call(input.files);
            if (!berkas.length) { return; }
            e.preventDefault();
            if (tombol.disabled) { return; }
            var maks = Number(form.getAttribute('data-maks-berkas'));
            area.textContent = '';
            if (maks && berkas.length > maks) {
                area.textContent = 'Paling banyak ' + maks + ' berkas sekali unggah. Tidak ada berkas yang disimpan.';
                return;
            }
            var ul = document.createElement('ul');
            ul.className = 'list-unstyled mb-0';
            daftar = berkas.map(buatBaris);
            daftar.forEach(function (item) { ul.appendChild(item.baris); });
            area.appendChild(ul);
            // Dikosongkan agar kirim ulang tidak mengunggah dua kali yang sudah selesai.
            input.value = '';
            jalankan(daftar);
        });
    }

    document.querySelectorAll('form[data-unggah-langsung]').forEach(inisialisasi);
}());
