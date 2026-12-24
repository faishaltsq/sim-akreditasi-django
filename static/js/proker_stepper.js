/* Zona 1 Program Kerja: isi unit terpilih (jenjang terdalam) dan tampilkan jenis dokumennya.
 * Stepper sendiri berupa tautan biasa (?tahap=n) dan tidak memerlukan skrip. Tanpa pustaka.
 */
(function () {
    'use strict';

    function inisialisasi(form) {
        var jenis = {};
        (form.getAttribute('data-jenis') || '').split('|').forEach(function (pasang) {
            var bagian = pasang.split('=');
            if (bagian.length === 2) { jenis[bagian[0]] = bagian[1]; }
        });
        var tersembunyi = form.querySelector('input[name="unit"]');
        var label = form.querySelector('.pmkp-jenis-terpilih');
        var selects = [1, 2, 3, 4].map(function (n) { return form.querySelector('#proker-l' + n); });
        if (!tersembunyi || !label || selects.some(function (s) { return !s; })) { return; }

        function sinkron() {
            var dalam = null;
            selects.forEach(function (s, i) { if (s.value) { dalam = { id: s.value, n: i + 1 }; } });
            tersembunyi.value = dalam ? dalam.id : '';
            label.textContent = dalam && jenis[dalam.n] ? jenis[dalam.n] : 'Pilih unit';
        }

        form.addEventListener('change', function (e) {
            if (selects.indexOf(e.target) !== -1) { sinkron(); }
        });
        sinkron();
    }

    // Tombol ber-data-konfirmasi (Tetapkan program). Peristiwa submit dipakai agar kirim lewat tombol
    // Enter, yang memakai tombol pertama sebagai submitter, juga dikonfirmasi.
    document.addEventListener('submit', function (e) {
        var pesan = e.submitter && e.submitter.getAttribute('data-konfirmasi');
        if (pesan && !window.confirm(pesan)) { e.preventDefault(); }
    });

    document.addEventListener('DOMContentLoaded', function () {
        document.querySelectorAll('.pmkp-form-buat').forEach(inisialisasi);
    });
}());
