/* Cek rujukan BPJS: nomor diketik manual, hasil hanya ditampilkan (tidak disimpan). */
(function () {
  'use strict';
  var panel = document.querySelector('[data-poli-cek-rujukan]');
  if (!panel) { return; }
  var masukan = panel.querySelector('[data-poli-cek-rujukan-input]');
  var tombol = panel.querySelector('[data-poli-cek-rujukan-tombol]');
  var hasil = panel.querySelector('[data-poli-cek-rujukan-hasil]');
  var baris = [
    ['nama_peserta', 'Nama peserta'], ['no_kartu', 'No. kartu'], ['jenis_rujukan', 'Jenis rujukan'],
    ['tgl_rujukan', 'Tanggal rujukan'], ['nama_ppk_rujukan', 'Perujuk'], ['nama_ppk_tujuan', 'Tujuan'],
    ['nama_poli_tujuan', 'Poli tujuan'], ['nama_diagnosa_awal', 'Diagnosis awal'], ['mode', 'Mode']
  ];

  function csrfToken() {
    var input = document.querySelector('input[name="csrfmiddlewaretoken"]');
    return input ? input.value : '';
  }

  function tampil(pesan, ok, data) {
    hasil.textContent = '';
    hasil.setAttribute('data-ok', ok ? '1' : '0');
    var p = document.createElement('p');
    p.className = 'poli-cek-rujukan__pesan';
    p.textContent = pesan;
    hasil.appendChild(p);
    if (!data) { return; }
    var dl = document.createElement('dl');
    dl.className = 'poli-cek-rujukan__data';
    baris.forEach(function (b) {
      if (!data[b[0]]) { return; }
      var dt = document.createElement('dt');
      dt.textContent = b[1];
      var dd = document.createElement('dd');
      dd.textContent = String(data[b[0]]);
      dl.appendChild(dt);
      dl.appendChild(dd);
    });
    if (dl.childNodes.length) { hasil.appendChild(dl); }
  }

  function cek() {
    var nomor = (masukan.value || '').trim();
    if (!nomor) { tampil('Ketik nomor rujukan terlebih dahulu.', false); masukan.focus(); return; }
    tombol.disabled = true;
    tampil('Memeriksa rujukan...', false);
    var badan = new URLSearchParams();
    badan.set('no_rujukan', nomor);
    fetch(panel.getAttribute('data-url'), {
      method: 'POST', credentials: 'same-origin', body: badan,
      headers: { 'X-CSRFToken': csrfToken(), 'Accept': 'application/json' }
    }).then(function (res) {
      return res.json().catch(function () { return null; });
    }).then(function (data) {
      if (!data) { tampil('Pengecekan rujukan gagal. Coba lagi nanti.', false); return; }
      tampil(data.pesan || 'Pengecekan rujukan gagal.', !!data.ok, data.data);
    }).catch(function () {
      tampil('Pengecekan rujukan gagal. Periksa koneksi lalu coba lagi.', false);
    }).then(function () { tombol.disabled = false; });
  }

  tombol.addEventListener('click', cek);
  masukan.addEventListener('keydown', function (event) {
    if (event.key === 'Enter') { event.preventDefault(); cek(); }
  });
}());

/* Poli Spesialis Bedah: "Alur lanjutan kasus" mengikuti klasifikasi tersimpan tanpa muat ulang.
 * Hanya bagian itu yang diganti, jadi isian yang belum disimpan tidak tersentuh. */
(function () {
  'use strict';
  var formulir = document.getElementById('poli-step-form');
  if (!formulir || !document.querySelector('[data-poli-urgensi]')) { return; }
  var permintaan = 0;
  formulir.addEventListener('poli:draf-tersimpan', function () {
    var urutan = ++permintaan;
    fetch(window.location.href, { credentials: 'same-origin' }).then(function (response) {
      return response.ok ? response.text() : '';
    }).then(function (html) {
      if (!html || urutan !== permintaan) { return; }
      var baru = new DOMParser().parseFromString(html, 'text/html')
        .querySelector('[data-poli-urgensi]');
      var lama = document.querySelector('[data-poli-urgensi]');
      if (!baru || !lama || baru.textContent === lama.textContent) { return; }
      baru = document.importNode(baru, true);
      // Konfirmasi transfer dipasang saat muat halaman; formulir yang baru memerlukannya lagi.
      Array.prototype.forEach.call(baru.querySelectorAll('form[data-poli-confirm]'), function (form) {
        form.addEventListener('submit', function (event) {
          if (!window.confirm(form.getAttribute('data-poli-confirm'))) { event.preventDefault(); }
        });
      });
      lama.replaceWith(baru);
    }).catch(function () { /* Panel lama tetap tampil; muat ulang halaman memperbaruinya. */ });
  });
}());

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

/* Langkah 9 Lapis 1: satu kategori rencana asuhan tampil; isian lain tetap di formulir. */
(function () {
  'use strict';
  var pilih = document.querySelector('[data-poli-kategori-pilih]');
  if (!pilih) { return; }

  function kotak(node) { return node && node.closest ? node.closest('[data-poli-kategori]') : null; }

  function tampilkan(kode) {
    pilih.value = kode;
    Array.prototype.forEach.call(document.querySelectorAll('[data-poli-kategori]'), function (node) {
      node.hidden = node.getAttribute('data-poli-kategori') !== kode;
    });
    var url = new URL(window.location.href);
    url.searchParams.set('kategori', kode);
    window.history.replaceState(window.history.state, '', url);
  }

  // Tautan ke judul di bagian tersembunyi (mis. dari Langkah 8) membuka kategorinya.
  function ikutiJangkar() {
    var target = window.location.hash && document.getElementById(window.location.hash.slice(1));
    var bagian = kotak(target);
    if (!bagian) { return; }
    tampilkan(bagian.getAttribute('data-poli-kategori'));
    target.scrollIntoView();
  }

  pilih.addEventListener('change', function () { tampilkan(pilih.value); });
  document.addEventListener('poli:tampilkan', function (event) {
    var bagian = kotak(event.target);
    if (bagian) { tampilkan(bagian.getAttribute('data-poli-kategori')); }
  });
  window.addEventListener('hashchange', ikutiJangkar);
  ikutiJangkar();

  var formulir = document.getElementById('poli-step-form');
  if (formulir) {
    formulir.addEventListener('poli:draf-tersimpan', function () {
      var usulan = document.querySelector('[data-poli-usulan-rencana]');
      if (usulan) { usulan.remove(); }
    });
  }
}());

/* Langkah 9: panel kanan mengikuti tindakan yang sedang dibuka (isi consent dan urutan regulasi). */
(function () {
  'use strict';
  var rincian = document.querySelectorAll('[data-poli-tindakan-master]');
  if (!rincian.length) { return; }
  var daftar = document.querySelector('[data-poli-regulasi-daftar]');
  var urutanAsal = daftar ? Array.prototype.slice.call(daftar.children) : [];
  var kosong = document.querySelector('[data-poli-consent-kosong]');

  function ikuti() {
    var terbuka = [];
    Array.prototype.forEach.call(rincian, function (r) {
      if (r.open) { terbuka.push(r.getAttribute('data-poli-tindakan-master')); }
    });
    var kata = [];
    var tampil = 0;
    Array.prototype.forEach.call(document.querySelectorAll('[data-poli-consent-master]'), function (blok) {
      var dibuka = terbuka.indexOf(blok.getAttribute('data-poli-consent-master')) !== -1;
      blok.hidden = !(dibuka || blok.hasAttribute('data-poli-tercatat'));
      if (!blok.hidden) { tampil += 1; }
      if (dibuka) { kata = kata.concat(blok.getAttribute('data-kata').split(' ')); }
    });
    if (kosong) { kosong.hidden = tampil > 0; }
    function skor(li) {
      var judul = (li.getAttribute('data-kata-judul') || '').split(' ');
      return judul.filter(function (k) { return k && kata.indexOf(k) !== -1; }).length;
    }
    // Urutan dari server dipertahankan untuk skor yang sama.
    urutanAsal.slice().sort(function (a, b) { return skor(b) - skor(a); })
      .forEach(function (li) { daftar.appendChild(li); });
  }

  Array.prototype.forEach.call(rincian, function (r) { r.addEventListener('toggle', ikuti); });
}());

/* IBS: pencarian kode ICD-9-CM dari master tanpa menghalangi isian manual. */
(function () {
  'use strict';
  var kolom = document.querySelector('[data-icd9-url]');
  var daftar = document.getElementById('ibs-icd9-list');
  if (!kolom || !daftar) { return; }
  var tindakan = document.getElementById('ibs-tindakan');
  var timer = null;
  var permintaan = 0;
  var petaNama = {};

  function isi(baris) {
    daftar.textContent = '';
    petaNama = {};
    baris.forEach(function (item) {
      petaNama[item.kode] = item.nama;
      var opt = document.createElement('option');
      opt.value = item.kode;
      opt.textContent = item.kode + ' - ' + item.nama;
      daftar.appendChild(opt);
    });
  }

  function cari() {
    var q = (kolom.value || '').trim();
    if (q.length < 2) { permintaan++; daftar.textContent = ''; return; }
    var nomor = ++permintaan;
    fetch(kolom.getAttribute('data-icd9-url') + '?q=' + encodeURIComponent(q), {
      credentials: 'same-origin', headers: { 'Accept': 'application/json' }
    }).then(function (res) { return res.ok ? res.json() : []; })
      .then(function (data) { if (nomor === permintaan && Array.isArray(data)) { isi(data); } })
      .catch(function () { /* Isian manual tetap dapat dikirim dan diperiksa server. */ });
  }

  kolom.addEventListener('input', function () {
    var kode = (kolom.value || '').trim();
    if (tindakan && !tindakan.value.trim() && petaNama[kode]) {
      tindakan.value = petaNama[kode];
    }
    window.clearTimeout(timer);
    timer = window.setTimeout(cari, 250);
  });
}());
