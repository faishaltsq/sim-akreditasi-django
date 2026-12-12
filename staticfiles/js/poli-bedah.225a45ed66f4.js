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

  /* Pratinjau berkas Regulasi & SOP: pencarian di panel kanan dan ringkasan saat disorot. */
  var kotak = document.querySelector('[data-poli-pratinjau]');
  if (!kotak) { return; }
  var url = kotak.getAttribute('data-url');
  var masukan = kotak.querySelector('[data-poli-pratinjau-q]');
  var daftar = kotak.querySelector('[data-poli-pratinjau-hasil]');
  var timer = null;
  var permintaan = 0;

  function ambil(params, selesai) {
    fetch(url + '?' + new URLSearchParams(params).toString(), {
      credentials: 'same-origin', headers: { 'Accept': 'application/json' }
    }).then(function (res) { return res.ok ? res.json() : null; })
      .then(function (data) { selesai(data ? (data.hasil || []) : [], !!data); })
      .catch(function () { selesai([], false); });
  }

  function kartu(baris) {
    var li = document.createElement('li');
    li.className = 'poli-doc poli-doc--pratinjau';
    var judul = document.createElement(baris.url_unduh ? 'a' : 'strong');
    judul.textContent = baris.nama;
    if (baris.url_unduh) {
      judul.href = baris.url_unduh;
      judul.target = '_blank';
      judul.rel = 'noopener';
    }
    li.appendChild(judul);
    var meta = document.createElement('small');
    meta.className = 'text-muted d-block';
    meta.textContent = (baris.nomor || 'Tanpa nomor') + ' · berlaku sampai ' + (baris.berlaku_sampai || 'tidak tercatat');
    li.appendChild(meta);
    var ringkas = document.createElement('small');
    ringkas.className = 'd-block';
    ringkas.textContent = baris.ringkasan || 'Ringkasan isi tidak tersedia.';
    li.appendChild(ringkas);
    return li;
  }

  function cari() {
    var nomor = ++permintaan;
    ambil({ q: masukan.value.trim() }, function (hasil) {
      if (nomor !== permintaan) { return; }
      daftar.textContent = '';
      if (!hasil.length) {
        var kosong = document.createElement('li');
        kosong.className = 'poli-hint';
        kosong.textContent = 'Tidak ada berkas yang cocok.';
        daftar.appendChild(kosong);
        return;
      }
      hasil.forEach(function (baris) { daftar.appendChild(kartu(baris)); });
    });
  }

  masukan.addEventListener('input', function () {
    window.clearTimeout(timer);
    if (!masukan.value.trim()) { permintaan++; daftar.textContent = ''; return; }
    timer = window.setTimeout(cari, 250);
  });

  function sorot(event) {
    var li = event.target.closest ? event.target.closest('[data-poli-regulasi]') : null;
    if (!li || li.getAttribute('data-ringkas-dimuat') || li.getAttribute('data-ringkas-memuat')) { return; }
    li.setAttribute('data-ringkas-memuat', '1');
    var isi = li.querySelector('[data-poli-ringkas-isi]');
    ambil({ id: li.getAttribute('data-doc-id') }, function (hasil, berhasil) {
      li.removeAttribute('data-ringkas-memuat');
      if (!isi || !berhasil) { return; }
      li.setAttribute('data-ringkas-dimuat', '1');
      var baris = hasil[0];
      isi.textContent = baris
        ? (baris.nomor ? baris.nomor + ' · ' : '') + 'berlaku sampai ' + (baris.berlaku_sampai || 'tidak tercatat') +
          '. ' + (baris.ringkasan || 'Ringkasan isi tidak tersedia.')
        : '';
    });
  }
  document.addEventListener('mouseover', sorot);
  document.addEventListener('focusin', sorot);
}());
