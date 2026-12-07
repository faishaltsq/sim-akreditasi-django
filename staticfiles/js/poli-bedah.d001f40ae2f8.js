/* Poli Spesialis Bedah: pintasan kode diagnosis mengisi kolom kode di panel diagnosis. */
(function () {
  'use strict';
  document.addEventListener('click', function (event) {
    var tombol = event.target.closest('[data-poli-dx-pintasan]');
    if (!tombol) { return; }
    var kolom = document.querySelector('[data-poli-dx-code]');
    if (!kolom) { return; }
    kolom.value = tombol.getAttribute('data-poli-dx-pintasan');
    kolom.dispatchEvent(new Event('input', { bubbles: true }));
    kolom.focus();
  });
}());
