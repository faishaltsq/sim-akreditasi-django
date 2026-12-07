/*
 * Dua kanvas tanda tangan bukti edukasi dan tombol ekspor PDF (Task 22).
 * Gambar dikirim sebagai data URL PNG; validasi dan penyimpanan di server.
 */
(function () {
  'use strict';

  var root = document.querySelector('[data-edukasi-ttd]');
  if (!root) return;
  var url = root.getAttribute('data-ekspor-url');
  var status = root.querySelector('[data-ttd-status]');
  var tombolEkspor = root.querySelector('[data-ttd-ekspor]');
  var token = root.querySelector('input[name="csrfmiddlewaretoken"]');
  var pad = {};

  function pesan(teks, galat) {
    if (!status) return;
    status.textContent = teks;
    status.classList.toggle('poli-status--error', !!galat);
  }

  Array.prototype.forEach.call(root.querySelectorAll('[data-ttd-kanvas]'), function (kanvas) {
    var nama = kanvas.getAttribute('data-ttd-kanvas');
    var konteks = kanvas.getContext('2d');
    konteks.lineWidth = 2;
    konteks.lineCap = 'round';
    konteks.strokeStyle = getComputedStyle(document.documentElement).getPropertyValue('--ink-900').trim() || 'black';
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

  Array.prototype.forEach.call(root.querySelectorAll('[data-ttd-hapus]'), function (tombol) {
    tombol.addEventListener('click', function () {
      var item = pad[tombol.getAttribute('data-ttd-hapus')];
      if (!item) return;
      item.kanvas.getContext('2d').clearRect(0, 0, item.kanvas.width, item.kanvas.height);
      item.kotor = false;
    });
  });

  if (tombolEkspor) {
    tombolEkspor.addEventListener('click', function () {
      if (!pad.penerima || !pad.edukator || !pad.penerima.kotor || !pad.edukator.kotor) {
        pesan('Kedua tanda tangan wajib diisi sebelum ekspor.', true);
        return;
      }
      tombolEkspor.disabled = true;
      pesan('Membuat PDF bukti edukasi...', false);
      fetch(url, {
        method: 'POST',
        credentials: 'same-origin',
        headers: {
          'Content-Type': 'application/json',
          'Accept': 'application/json',
          'X-CSRFToken': token ? token.value : ''
        },
        body: JSON.stringify({
          ttd_penerima: pad.penerima.kanvas.toDataURL('image/png'),
          ttd_edukator: pad.edukator.kanvas.toDataURL('image/png')
        })
      }).then(function (response) {
        return response.json().then(function (data) { return { ok: response.ok, data: data }; });
      }).then(function (hasil) {
        if (!hasil.ok || !hasil.data.success) {
          pesan(hasil.data.error || 'Ekspor ditolak.', true);
          return;
        }
        pesan('', false);
        var tautan = document.createElement('a');
        tautan.href = hasil.data.url;
        tautan.target = '_blank';
        tautan.rel = 'noopener';
        tautan.textContent = 'Bukti edukasi tersimpan, buka PDF';
        status.textContent = '';
        status.appendChild(tautan);
      }).catch(function () {
        pesan('Ekspor gagal: koneksi terputus.', true);
      }).then(function () {
        tombolEkspor.disabled = false;
      });
    });
  }
})();
