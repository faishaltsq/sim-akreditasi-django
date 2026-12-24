/* Formulir validasi Tahap 2: isian mengikuti pemicu yang dipilih, dan baris kasus bisa ditambah
 * atau dihapus. Tanpa skrip ini semua isian tampil dengan lima baris kasus.
 */
(function () {
    'use strict';
    var form = document.querySelector('[data-form-validasi]');
    if (!form) { return; }
    var pemicu = form.querySelector('[name="pemicu"]');
    var daftar = form.querySelector('[data-daftar-kasus]');
    var tambah = form.querySelector('[data-tambah-baris]');
    var hapus = form.querySelector('[data-hapus-baris]');

    function tampilkan() {
        form.querySelectorAll('[data-untuk]').forEach(function (el) {
            el.hidden = el.getAttribute('data-untuk').split(' ').indexOf(pemicu.value) < 0;
        });
    }

    var maks = Number(daftar.getAttribute('data-maks'));
    var kirim = form.querySelector('button[type="submit"]');

    function baris() { return daftar.querySelectorAll('[data-baris-kasus]'); }
    function batasi() { tambah.disabled = baris().length >= maks; }

    tambah.hidden = hapus.hidden = false;
    tambah.addEventListener('click', function () {
        var semua = baris();
        var baru = semua[semua.length - 1].cloneNode(true);
        baru.querySelectorAll('input, textarea').forEach(function (el) {
            el.value = '';
            el.setAttribute('aria-label', el.getAttribute('aria-label').replace(/\d+$/, semua.length + 1));
        });
        daftar.appendChild(baru);
        baru.querySelector('input').focus();
        batasi();
    });
    hapus.addEventListener('click', function () {
        var semua = baris();
        if (semua.length > 1) {
            semua[semua.length - 1].remove();
        } else {
            semua[0].querySelectorAll('input, textarea').forEach(function (el) { el.value = ''; });
        }
        batasi();
    });
    pemicu.addEventListener('change', tampilkan);
    // Cegah kirim ganda; aktif lagi bila halaman dipulihkan lewat tombol kembali.
    form.addEventListener('submit', function () { kirim.disabled = true; });
    window.addEventListener('pageshow', function () { kirim.disabled = false; });
    tampilkan();
    batasi();
})();
