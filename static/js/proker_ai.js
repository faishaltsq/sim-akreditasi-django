/* Saran AI isian naratif Program Kerja. Usulan tampil di panel terpisah dan baru masuk ke isian
 * lewat tombol "Pakai teks ini". Teks AI hanya ditulis sebagai teks (textContent dan value).
 * Tanpa skrip ini tombolnya tetap tersembunyi. Tanpa pustaka.
 */
(function () {
    'use strict';

    var GAGAL = 'Permintaan gagal. Salin tulisan Anda lebih dulu, lalu coba lagi.';
    var SESI = 'Sesi berakhir. Salin tulisan Anda, lalu masuk lagi di tab lain.';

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
            // 403 berisi JSON berpesan sendiri bila hak sunting dicabut.
            if (respons.status === 403) {
                return respons.json().catch(function () {
                    return { success: false, error: SESI };
                });
            }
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

    document.addEventListener('click', function (e) {
        var tombol = e.target.closest('[data-ai-minta], [data-ai-pakai]');
        if (!tombol) { return; }
        var kotak = tombol.closest('[data-ai]');
        if (tombol.hasAttribute('data-ai-minta')) { minta(kotak, tombol); } else { pakai(kotak); }
    });

    document.querySelectorAll('[data-ai]').forEach(function (kotak) { kotak.hidden = false; });
}());
