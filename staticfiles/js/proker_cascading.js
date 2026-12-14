/* Pilihan unit berantai L1 -> L4 untuk modul Program Kerja. Tanpa pustaka. */
(function () {
    'use strict';

    function inisialisasi(wadah) {
        var kotak = wadah.querySelector('#proker-cascading-js');
        if (!kotak) { return; }
        kotak.hidden = false;
        var selects = [1, 2, 3, 4].map(function (n) { return kotak.querySelector('#proker-l' + n); });
        if (selects.some(function (s) { return !s; })) { return; }

        function kosongkan(select) {
            var label = select.options.length ? select.options[0].textContent : '';
            select.innerHTML = '';
            var kosong = document.createElement('option');
            kosong.value = '';
            kosong.textContent = label;
            select.appendChild(kosong);
        }

        function isi(select, daftar) {
            kosongkan(select);
            daftar.forEach(function (u) {
                var opsi = document.createElement('option');
                opsi.value = String(u.id);
                opsi.textContent = u.nama;
                select.appendChild(opsi);
            });
        }

        // Pengaman respons usang: hanya permintaan terakhir per select yang boleh mengisi.
        var urutan = selects.map(function () { return 0; });

        selects.forEach(function (select, indeks) {
            select.addEventListener('change', function () {
                for (var i = indeks + 1; i < selects.length; i++) { kosongkan(selects[i]); urutan[i]++; }
                var nomor = urutan[indeks + 1];
                var berikut = selects[indeks + 1];
                if (!berikut || !select.value) { return; }
                var url = select.getAttribute('data-url') + '?induk=' +
                    encodeURIComponent(select.value) + '&jenjang=' + (indeks + 2);
                fetch(url, { credentials: 'same-origin', headers: { 'Accept': 'application/json' } })
                    .then(function (resp) { return resp.ok ? resp.json() : { unit: [] }; })
                    .then(function (data) { if (nomor === urutan[indeks + 1]) { isi(berikut, data.unit || []); } })
                    .catch(function () { if (nomor === urutan[indeks + 1]) { isi(berikut, []); } });
            });
        });
    }

    document.addEventListener('DOMContentLoaded', function () {
        document.querySelectorAll('.pmkp-cascading').forEach(inisialisasi);
    });
}());
