// Survei kepuasan: cegah kiriman ganda dan tombol cetak QR. Halaman tetap berfungsi tanpa skrip.
(function () {
  "use strict";
  var formulir = document.querySelector("form[data-sekali]");
  if (formulir) {
    var tombol = formulir.querySelector("button[type=submit]");
    var label = tombol.textContent;
    formulir.addEventListener("submit", function () {
      tombol.disabled = true;
      tombol.textContent = "Mengirim...";
    });
    // Kembali lewat tombol peramban memulihkan halaman dari cache dengan tombol masih mati.
    window.addEventListener("pageshow", function () {
      tombol.disabled = false;
      tombol.textContent = label;
    });
  }
  document.querySelectorAll("[data-cetak]").forEach(function (el) {
    el.hidden = false;
    el.addEventListener("click", function () { window.print(); });
  });
})();
