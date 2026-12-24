/* Unggah banyak berkas Program Kerja Unit, satu per satu dengan status per nama.
 * Per berkas: minta tiket, PUT langsung ke penyimpanan, lalu lapor selesai. Bila server tidak
 * memberi tiket (berkas kecil selain video, atau penyimpanan tidak diatur), berkas dikirim
 * lewat rute formulir biasa. Tanpa pustaka;
 * tanpa skrip ini formulir tetap berjalan sebagai multipart biasa.
 */
(function () {
    'use strict';

    // Halaman hasil POST yang ditolak: kembalikan alamat ke layar agar muat ulang tidak mengirim ulang.
    var ditolak = document.querySelector('[data-url-layar]');
    if (ditolak) { window.history.replaceState(null, '', ditolak.getAttribute('data-url-layar')); }

    var berjalan = 0; // jumlah formulir yang sedang mengunggah
    var PESAN_PUTUS = 'Koneksi terputus. Coba lagi.';
    var KUNCI_RINGKASAN = 'proker-unggah:' + window.location.pathname;
    var terunggah = 0;    // berkas berhasil sejak halaman ini dibuka
    var formulirAsal = null; // isian pemilik formulir yang terakhir dipakai

    function isianPemilik(form, nama) {
        var el = form.querySelector('input[name="' + nama + '"]');
        return el ? el.value : '';
    }

    // Ringkasan dititipkan ke sessionStorage; bila diblokir, muat ulang tetap berjalan tanpanya.
    function muatUlang() {
        if (terunggah) {
            try {
                window.sessionStorage.setItem(KUNCI_RINGKASAN,
                    JSON.stringify({ n: terunggah, asal: formulirAsal }));
            } catch (e) { /* tanpa ringkasan */ }
        }
        window.location.reload();
    }

    function tampilkanRingkasan() {
        var isi = null;
        try {
            var mentah = window.sessionStorage.getItem(KUNCI_RINGKASAN);
            window.sessionStorage.removeItem(KUNCI_RINGKASAN);
            isi = JSON.parse(mentah);
        } catch (e) { return; }
        if (!isi || !isi.n) { return; }
        var form = Array.prototype.filter.call(
            document.querySelectorAll('form[data-unggah-langsung]'),
            function (f) {
                return isi.asal === isianPemilik(f, 'pemilik') + ':' + isianPemilik(f, 'pemilik_id');
            })[0];
        var kotak = document.createElement('div');
        kotak.className = 'alert alert-success small py-1 mt-2 mb-1';
        kotak.setAttribute('role', 'status');
        kotak.setAttribute('data-ringkasan-unggah', '');
        if (form) {
            // Formulir bisa berada di dalam rincian yang tertutup sesudah muat ulang: taruh di luarnya.
            var acuan = form;
            for (var el = form.parentElement; el; el = el.parentElement) {
                if (el.tagName === 'DETAILS' && !el.open) { acuan = el; }
            }
            acuan.parentNode.insertBefore(kotak, acuan);
        } else {
            var modul = document.querySelector('.modul-pmkp');
            if (!modul) { return; }
            modul.insertBefore(kotak, modul.firstChild);
        }
        // Teks diisi sesudah elemen terpasang agar pembaca layar mengumumkannya.
        window.setTimeout(function () {
            kotak.textContent = Number(isi.n) + ' berkas berhasil diunggah.';
        }, 100);
    }

    function jagaHalaman(e) {
        e.preventDefault();
        e.returnValue = '';
    }

    function berubah(el) {
        if (el.type === 'checkbox') { return el.checked !== el.defaultChecked; }
        if (el.tagName === 'SELECT') {
            // Tanpa atribut selected, peramban memilih opsi pertama.
            var opsi = Array.prototype.slice.call(el.options);
            var bawaan = opsi.filter(function (o) { return o.defaultSelected; });
            if (el.multiple) { return opsi.some(function (o) { return o.selected !== o.defaultSelected; }); }
            return el.selectedIndex !== (bawaan.length ? bawaan[bawaan.length - 1].index : 0);
        }
        return el.value !== el.defaultValue;
    }

    // Isian yang akan hilang bila halaman dimuat ulang. Formulir unggah, pemilih Zona 1, dan
    // isian cari tidak dihitung. Halaman hasil isian yang ditolak selalu dihitung.
    function adaIsianBelumDisimpan() {
        if (ditolak) { return true; }
        return Array.prototype.some.call(
            document.querySelectorAll(
                'textarea, select, input[type="text"], input[type="number"], input[type="checkbox"]'),
            function (el) {
                return !el.closest('form[data-unggah-langsung], [data-zona="1"], [role="search"]')
                    && berubah(el);
            });
    }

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
        galat.tiketMati = Boolean(data && data.tiket_mati);
        throw galat;
    }

    function inisialisasi(form) {
        var input = form.querySelector('input[type="file"][name="berkas"]');
        var tombol = form.querySelector('button[type="submit"]');
        var area = form.querySelector('[data-status-unggah]');
        if (!input || !tombol || !area) { return; }
        var daftar = [];

        // Isian dipotret saat dikirim: mengubah formulir di tengah antrean tidak berpengaruh.
        function potretIsian() {
            return Array.from(new FormData(form)).filter(function (p) { return p[0] !== 'berkas'; });
        }

        function isian(item, tambahan) {
            var data = new FormData();
            item.isian.forEach(function (p) { data.append(p[0], p[1]); });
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
            return keServer(form.getAttribute('data-url-selesai'), isian(item, { tiket: item.tiket }))
                .catch(function (galat) {
                    // Tiket disimpan agar "Coba lagi" tidak mengunggah ulang atau menggandakan berkas,
                    // kecuali server menyatakan tiketnya sendiri tidak berlaku.
                    if (galat.tiketMati) { item.tiket = null; }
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
                    isian(item, { nama: berkas.name, ukuran: String(berkas.size) }))
                    .then(function (jawab) {
                        if (!jawab.langsung) {
                            var data = isian(item, {});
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

        function buatBaris(berkas, potret) {
            var baris = document.createElement('li');
            var nama = document.createElement('span');
            var status = document.createElement('span');
            nama.textContent = berkas.name + ': ';
            status.textContent = 'Menunggu';
            baris.appendChild(nama);
            baris.appendChild(status);
            return { berkas: berkas, isian: potret, baris: baris, status: status, tiket: null, beres: false };
        }

        function akhiri() {
            var gagal = daftar.filter(function (i) { return !i.beres; });
            var lama = area.querySelector('[data-muat-ulang]');
            if (lama) { lama.remove(); }
            var belumDisimpan = adaIsianBelumDisimpan();
            if (!gagal.length) {
                area.removeAttribute('data-ada-gagal');
                // Jangan memotong formulir lain yang sedang berjalan, membuang daftar gagalnya,
                // atau membuang isian yang belum disimpan.
                if (!berjalan && !document.querySelector('[data-ada-gagal]') && !belumDisimpan) {
                    muatUlang();
                    return;
                }
            } else {
                area.setAttribute('data-ada-gagal', '');
            }
            var wadah = document.createElement('div');
            wadah.setAttribute('data-muat-ulang', '');
            wadah.className = 'mt-1';
            if (belumDisimpan) {
                wadah.textContent = 'Ada isian yang belum disimpan; muat ulang akan membuangnya.';
            }
            tambahTombol(wadah, 'Muat ulang halaman', muatUlang);
            area.appendChild(wadah);
        }

        function jalankan(antrean) {
            if (tombol.disabled) { return; }
            tombol.disabled = true;
            formulirAsal = isianPemilik(form, 'pemilik') + ':' + isianPemilik(form, 'pemilik_id');
            berjalan += 1;
            window.addEventListener('beforeunload', jagaHalaman);
            area.querySelectorAll('button').forEach(function (t) { t.remove(); });
            antrean.forEach(function (item) { tulis(item, 'Menunggu'); });
            // Berurutan; kegagalan satu berkas tidak menghentikan yang lain.
            antrean.reduce(function (rantai, item) {
                return rantai.then(function () {
                    return unggah(item).then(function () {
                        item.beres = true;
                        terunggah += 1;
                        tulis(item, 'Selesai');
                    }, function (galat) {
                        tulis(item, 'Gagal: ' + galat.message);
                    });
                });
            }, Promise.resolve()).then(function () {
                tombol.disabled = false;
                berjalan -= 1;
                if (!berjalan) { window.removeEventListener('beforeunload', jagaHalaman); }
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
            var potret = potretIsian();
            daftar = berkas.map(function (f) { return buatBaris(f, potret); });
            daftar.forEach(function (item) { ul.appendChild(item.baris); });
            area.appendChild(ul);
            // Dikosongkan agar kirim ulang tidak mengunggah dua kali yang sudah selesai.
            input.value = '';
            jalankan(daftar);
        });
    }

    document.querySelectorAll('form[data-unggah-langsung]').forEach(inisialisasi);
    tampilkanRingkasan();
}());
