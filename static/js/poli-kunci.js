/* Kunci layar idle RME Poli Bedah (Task 6.2).
 *
 * Batasan: ini layar privasi sisi klien, bukan batas keamanan server. Sesi
 * tetap aktif dan nilai formulir tetap berada di DOM; lapisan hanya menutupi
 * dan menonaktifkan isi halaman (inert) sampai sandi pengguna terverifikasi.
 *
 * Hitung mundur hanya direset oleh aktivitas pengguna (penunjuk, papan ketik,
 * gulir, sentuh). Polling latar lencana nilai kritis bukan aktivitas.
 *
 * Perangkat yang tidur menghentikan setTimeout, jadi batas dibandingkan dengan
 * stempel aktivitas terakhir (Date.now) saat timer berbunyi dan saat halaman
 * kembali terlihat (visibilitychange, pageshow, focus).
 */
(function () {
  'use strict';

  var root = document.querySelector('[data-poli-root][data-idle-menit]');
  if (!root) { return; }
  var menit = parseInt(root.getAttribute('data-idle-menit'), 10);
  if (!(menit > 0)) { return; }
  var url = root.getAttribute('data-kunci-url');
  var lapisan = root.querySelector('[data-kunci-lapisan]');
  if (!lapisan || !url) { return; }
  var form = lapisan.querySelector('[data-kunci-form]');
  var sandi = lapisan.querySelector('[data-kunci-sandi]');
  var galat = lapisan.querySelector('[data-kunci-galat]');
  var tombol = lapisan.querySelector('[data-kunci-buka]');
  var token = form.querySelector('input[name="csrfmiddlewaretoken"]');
  var batasMs = menit * 60 * 1000;
  var terkunci = false;
  var pengatur = null;
  var terakhirReset = 0;
  var terakhirAktif = Date.now();
  var semula = [];

  function tampilGalat(teks) {
    galat.textContent = teks || '';
    galat.hidden = !teks;
  }

  function setIsi(nonaktif) {
    if (nonaktif) {
      semula = [];
      Array.prototype.forEach.call(root.children, function (anak) {
        if (anak === lapisan) { return; }
        semula.push([anak, anak.inert, anak.getAttribute('aria-hidden')]);
        anak.inert = true;
        anak.setAttribute('aria-hidden', 'true');
      });
    } else {
      semula.forEach(function (item) {
        item[0].inert = item[1];
        if (item[2] === null) { item[0].removeAttribute('aria-hidden'); }
        else { item[0].setAttribute('aria-hidden', item[2]); }
      });
      semula = [];
    }
  }

  function kunci() {
    if (terkunci) { return; }
    terkunci = true;
    setIsi(true);
    lapisan.hidden = false;
    sandi.value = '';
    tampilGalat('');
    sandi.focus();
  }

  function periksaIdle() {
    if (terkunci) { return; }
    if (Date.now() - terakhirAktif >= batasMs) { kunci(); return; }
    clearTimeout(pengatur);
    pengatur = setTimeout(periksaIdle, Math.max(1000, batasMs - (Date.now() - terakhirAktif)));
  }

  function jadwalkan() {
    clearTimeout(pengatur);
    terakhirAktif = Date.now();
    pengatur = setTimeout(periksaIdle, batasMs);
  }

  function aktivitas() {
    if (terkunci) { return; }
    var sekarang = Date.now();
    if (sekarang - terakhirReset < 1000) { return; }  // batasi biaya mousemove
    terakhirReset = sekarang;
    jadwalkan();
  }

  function buka(event) {
    event.preventDefault();
    if (!sandi.value) { tampilGalat('Masukkan sandi.'); return; }
    tombol.disabled = true;
    var data = new FormData();
    data.append('password', sandi.value);
    fetch(url, {
      method: 'POST',
      credentials: 'same-origin',
      headers: { 'Accept': 'application/json', 'X-CSRFToken': token ? token.value : '' },
      body: data
    }).then(function (resp) {
      return resp.json().catch(function () { return {}; }).then(function (isi) {
        return { status: resp.status, ok: isi.ok === true };
      });
    }).then(function (hasil) {
      if (hasil.ok) {
        terkunci = false;
        lapisan.hidden = true;
        sandi.value = '';
        setIsi(false);
        jadwalkan();
      } else if (hasil.status === 429) {
        tampilGalat('Terlalu banyak percobaan. Coba lagi beberapa menit lagi.');
      } else if (hasil.status === 400) {
        tampilGalat('Sandi salah.');
      } else {
        tampilGalat('Tidak dapat memverifikasi sandi. Muat ulang halaman bila berulang.');
      }
    }).catch(function () {
      tampilGalat('Jaringan bermasalah. Coba lagi.');
    }).then(function () {
      tombol.disabled = false;
      if (terkunci) { sandi.value = ''; sandi.focus(); }
    });
  }

  ['pointerdown', 'pointermove', 'keydown', 'wheel', 'touchstart', 'scroll'].forEach(function (nama) {
    document.addEventListener(nama, aktivitas, { passive: true, capture: true });
  });
  document.addEventListener('visibilitychange', function () {
    if (document.visibilityState !== 'hidden') { periksaIdle(); }
  });
  window.addEventListener('pageshow', periksaIdle);
  window.addEventListener('focus', periksaIdle);
  form.addEventListener('submit', buka);
  jadwalkan();
})();
