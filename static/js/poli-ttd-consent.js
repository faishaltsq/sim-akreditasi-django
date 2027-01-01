/*
 * Kanvas tanda tangan consent: operasi (pasien atau wali, saksi) dan pemeriksaan
 * penunjang (ditambah dokter). Tiap kanvas mengisi input "ttd_<nama kanvas>".
 * Kotak teks ber-"data-ttd-cermin" juga disalin ke elemen cetaknya.
 * Pointer Events (sentuh, pena, tetikus). Saat formulir dikirim, kanvas yang digores diisi ke
 * input tersembunyi sebagai data URL PNG; kanvas kosong tidak mengirim apa pun.
 */
(function () {
  'use strict';

  // Teks yang disunting ikut ke salinan cetaknya (formulir untuk tanda tangan basah).
  Array.prototype.forEach.call(document.querySelectorAll('[data-ttd-cermin]'), function (kotak) {
    var salinan = document.getElementById(kotak.getAttribute('data-ttd-cermin'));
    if (!salinan) return;
    function salin() { salinan.textContent = kotak.value || 'belum ditetapkan'; }
    kotak.addEventListener('input', salin);
    salin();
  });

  var wadah = document.querySelectorAll('[data-ttd-consent]');
  if (!wadah.length) return;
  var tinta = getComputedStyle(document.documentElement).getPropertyValue('--ink-900').trim() || 'black';

  Array.prototype.forEach.call(wadah, function (akar) {
    var form = akar.closest('form');
    var pad = {};

    Array.prototype.forEach.call(akar.querySelectorAll('[data-ttd-consent-kanvas]'), function (kanvas) {
      var nama = kanvas.getAttribute('data-ttd-consent-kanvas');
      var konteks = kanvas.getContext('2d');
      konteks.lineWidth = 2;
      konteks.lineCap = 'round';
      konteks.strokeStyle = tinta;
      var menggambar = false;
      pad[nama] = { kanvas: kanvas, kotor: false };

      function titik(event) {
        var kotak = kanvas.getBoundingClientRect();
        return {
          x: (event.clientX - kotak.left) * (kanvas.width / kotak.width),
          y: (event.clientY - kotak.top) * (kanvas.height / kotak.height)
        };
      }
      kanvas.addEventListener('pointerdown', function (event) {
        event.preventDefault();
        menggambar = true;
        pad[nama].kotor = true;
        try { if (kanvas.setPointerCapture) kanvas.setPointerCapture(event.pointerId); } catch (error) { /* penunjuk sintetis */ }
        var p = titik(event);
        konteks.beginPath();
        konteks.moveTo(p.x, p.y);
        konteks.lineTo(p.x + 0.01, p.y);
        konteks.stroke();
      });
      kanvas.addEventListener('pointermove', function (event) {
        if (!menggambar) return;
        event.preventDefault();
        var p = titik(event);
        konteks.lineTo(p.x, p.y);
        konteks.stroke();
      });
      function selesai() { menggambar = false; }
      kanvas.addEventListener('pointerup', selesai);
      kanvas.addEventListener('pointercancel', selesai);
    });

    Array.prototype.forEach.call(akar.querySelectorAll('[data-ttd-consent-hapus]'), function (tombol) {
      tombol.addEventListener('click', function () {
        var item = pad[tombol.getAttribute('data-ttd-consent-hapus')];
        if (!item) return;
        item.kanvas.getContext('2d').clearRect(0, 0, item.kanvas.width, item.kanvas.height);
        item.kotor = false;
      });
    });

    if (form) {
      form.addEventListener('submit', function () {
        Object.keys(pad).forEach(function (nama) {
          var isian = akar.querySelector('input[name="ttd_' + nama + '"]');
          if (isian) isian.value = pad[nama].kotor ? pad[nama].kanvas.toDataURL('image/png') : '';
        });
      });
    }
  });
})();
