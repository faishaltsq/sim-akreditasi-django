/* Saran AI isian naratif Program Kerja. Usulan tampil di panel terpisah dan baru masuk ke isian
 * lewat tombol "Pakai teks ini". Teks AI hanya ditulis sebagai teks (textContent dan value).
 * Tanpa skrip ini tombolnya tetap tersembunyi. Tanpa pustaka.
 */
(function () {
    'use strict';

    var GAGAL = 'Permintaan gagal. Salin tulisan Anda lebih dulu, lalu coba lagi.';
    var SESI = 'Sesi berakhir. Salin tulisan Anda, masuk lagi, lalu buka ulang halaman ini.';

    var GAGAL_UNGGAH = 'Permintaan gagal. Coba lagi sebentar.';
    var GAGAL_SIMPAN = 'Gagal menyimpan. Salin tulisan Anda, muat ulang halaman, lalu coba lagi.';

    // 403 rute AI berupa JSON berpesan sendiri. Token formulir usang (csrf_error) berarti
    // pengguna sudah masuk lagi di tab lain.
    function ditolak(respons) {
        return respons.json().then(function (hasil) {
            return hasil.csrf_error ? { success: false, error: SESI } : hasil;
        }).catch(function () {
            return { success: false, error: SESI };
        });
    }

    function isian(kotak, nama) {
        return kotak.closest('form').querySelector('[name="' + nama + '"]');
    }

    function minta(kotak, tombol) {
        var status = kotak.querySelector('[data-ai-status]');
        var panel = kotak.querySelector('[data-ai-panel]');
        var bidang = kotak.getAttribute('data-bidang');
        var data = new URLSearchParams();
        data.set('jenis', kotak.getAttribute('data-jenis'));
        data.set('bidang', bidang);
        data.set('objek', kotak.getAttribute('data-objek'));
        // Formulir tambah belum punya objek: judul atau rincian yang diketik ikut dikirim.
        ['metode', 'judul', 'rincian'].forEach(function (nama) {
            var lain = isian(kotak, nama);
            data.set(nama, lain ? lain.value : '');
        });
        data.set('teks', isian(kotak, bidang).value);
        tombol.disabled = true;
        panel.hidden = true;
        status.textContent = 'Menyusun usulan, tunggu sebentar.';
        fetch(kotak.getAttribute('data-url'), {
            method: 'POST',
            body: data,
            headers: {
                'Accept': 'application/json',
                'X-CSRFToken': isian(kotak, 'csrfmiddlewaretoken').value
            }
        }).then(function (respons) {
            // Sesi habis: dialihkan ke halaman masuk, atau ditolak (token formulir usang).
            if (respons.redirected || respons.status === 401) {
                return { success: false, error: SESI };
            }
            if (respons.status === 403) { return ditolak(respons); }
            return respons.json();
        }).then(function (hasil) {
            if (!hasil.success) { status.textContent = hasil.error || GAGAL; return; }
            status.textContent = 'Usulan siap diperiksa.';
            panel.querySelector('[data-ai-teks]').textContent = hasil.teks;
            panel.setAttribute('data-hash', hasil.hash);
            panel.hidden = false;
        }).catch(function () {
            status.textContent = GAGAL;
        }).then(function () {
            tombol.disabled = false;
        });
    }

    function pakai(kotak) {
        var panel = kotak.querySelector('[data-ai-panel]');
        var tujuan = isian(kotak, kotak.getAttribute('data-bidang'));
        var teks = panel.querySelector('[data-ai-teks]').textContent;
        if (tujuan.value.trim() && tujuan.value !== teks
                && !window.confirm('Isian ini sudah berisi teks. Ganti dengan usulan AI?')) {
            return;
        }
        tujuan.value = teks;
        kotak.querySelector('[data-ai-hash]').value = panel.getAttribute('data-hash');
        panel.hidden = true;
        kotak.querySelector('[data-ai-status]').textContent =
            'Usulan dimasukkan ke isian. Periksa, lalu simpan.';
        tujuan.focus();
    }

    // Usulan masalah dari PDF. Berkas hanya dikirim; usulan disimpan lewat "Jadikan masalah".
    function kirim(url, data, csrf) {
        return fetch(url, {
            method: 'POST',
            body: data,
            headers: { 'Accept': 'application/json', 'X-CSRFToken': csrf }
        }).then(function (respons) {
            if (respons.redirected || respons.status === 401) { return { error: SESI }; }
            if (respons.status === 403) { return ditolak(respons); }
            return respons.json();
        });
    }

    function tampilkan(kotak, usulan) {
        var daftar = kotak.querySelector('[data-dokumen-hasil]');
        var contoh = kotak.querySelector('[data-dokumen-contoh]');
        usulan.forEach(function (satu) {
            var butir = contoh.content.cloneNode(true);
            ['judul', 'uraian', 'sumber_data'].forEach(function (nama) {
                butir.querySelector('[name="' + nama + '"]').value = satu[nama];
            });
            daftar.appendChild(butir);
        });
    }

    function mintaDokumen(formulir) {
        var kotak = formulir.closest('[data-ai-dokumen]');
        var status = kotak.querySelector('[data-dokumen-status]');
        var tombol = formulir.querySelector('[data-dokumen-minta]');
        if (formulir.berkas.files[0].size > 4 * 1024 * 1024) {
            status.textContent = 'Ukuran PDF melebihi 4 MB.';
            return;
        }
        if (kotak.querySelector('[data-dokumen-simpan]:not([data-tersimpan])')
                && !window.confirm('Usulan yang belum disimpan akan diganti. Lanjutkan?')) {
            return;
        }
        tombol.disabled = true;
        status.textContent = 'Membaca dokumen dan menyusun usulan, tunggu sebentar.';
        kirim(formulir.action, new FormData(formulir), formulir.csrfmiddlewaretoken.value)
            .then(function (hasil) {
                if (!hasil.success) { status.textContent = hasil.error || GAGAL_UNGGAH; return; }
                // Daftar lama baru diganti setelah usulan baru ada.
                kotak.querySelector('[data-dokumen-hasil]').textContent = '';
                tampilkan(kotak, hasil.usulan);
                status.textContent = hasil.usulan.length + ' usulan. Periksa dan sesuaikan, lalu '
                    + 'simpan yang diperlukan.' + (hasil.terpotong
                        ? ' Dokumen panjang: hanya bagian awalnya yang dibaca.' : '');
            }).catch(function () {
                status.textContent = GAGAL_UNGGAH;
            }).then(function () {
                tombol.disabled = false;
            });
    }

    function simpan(formulir) {
        var kotak = formulir.closest('[data-ai-dokumen]');
        var status = formulir.querySelector('[data-simpan-status]');
        var tombol = formulir.querySelector('button');
        var csrf = kotak.querySelector('[name="csrfmiddlewaretoken"]').value;
        tombol.disabled = true;
        status.textContent = 'Menyimpan.';
        kirim(kotak.getAttribute('data-url-simpan'), new URLSearchParams(new FormData(formulir)), csrf)
            .then(function (hasil) {
                status.textContent = hasil.pesan || hasil.error || GAGAL_SIMPAN;
                if (!hasil.success) { tombol.disabled = false; return; }
                formulir.setAttribute('data-tersimpan', '');
                formulir.querySelectorAll('input, textarea, select').forEach(function (isi) {
                    isi.disabled = true;
                });
                var muat = kotak.querySelector('[data-dokumen-muat]');
                muat.querySelector('a').href = kotak.getAttribute('data-url-muat');
                muat.hidden = false;
            }).catch(function () {
                status.textContent = GAGAL_SIMPAN;
                tombol.disabled = false;
            });
    }

    // Pernyataan berlaku untuk satu berkas; berkas lain harus dinyatakan lagi.
    document.addEventListener('change', function (e) {
        if (e.target.matches('[data-dokumen-form] input[type="file"]')) {
            e.target.form.querySelector('[name="setuju"]').checked = false;
        }
    });

    document.addEventListener('submit', function (e) {
        if (e.target.matches('[data-dokumen-form]')) {
            e.preventDefault();
            mintaDokumen(e.target);
        } else if (e.target.matches('[data-dokumen-simpan]')) {
            e.preventDefault();
            simpan(e.target);
        }
    });

    document.addEventListener('click', function (e) {
        var tombol = e.target.closest('[data-ai-minta], [data-ai-pakai]');
        if (!tombol) { return; }
        var kotak = tombol.closest('[data-ai]');
        if (tombol.hasAttribute('data-ai-minta')) { minta(kotak, tombol); } else { pakai(kotak); }
    });

    document.querySelectorAll('[data-ai], [data-ai-dokumen]').forEach(function (kotak) { kotak.hidden = false; });
}());
