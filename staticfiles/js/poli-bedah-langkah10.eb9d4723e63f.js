/* Langkah 10 Poli Bedah dan panel "Penutupan episode": TTV terakhir, isian per cabang,
 * tanda disposisi yang tidak sesuai, bed tujuan, galat penutupan bertautan, dan penyegaran
 * daftar yang masih kurang sesudah simpan. Server tetap yang memutuskan. */
(function () {
  'use strict';
  var root = document.querySelector('[data-poli-root]');
  if (!root) { return; }
  var form = document.getElementById('poli-step-form');

  function kontrol(nama) { return form ? form.querySelector('[name="' + nama + '"]') : null; }
  function nilai(nama) { var node = kontrol(nama); return node ? node.value : ''; }
  function data(id) {
    var node = document.getElementById(id);
    return node ? JSON.parse(node.textContent) : null;
  }

  // Galat tanda tangan dan finalisasi: tiap baris bertautan ke langkah dan lapisnya.
  var kotakGalat = document.querySelector('[data-poli-galat-penutupan]');
  function kosongkanGalat() {
    kotakGalat.textContent = '';
    kotakGalat.hidden = true;
  }
  if (kotakGalat) {
    root.addEventListener('click', function (event) {
      if (event.target.closest('[data-poli-action]')) { kosongkanGalat(); }
    }, true);
    root.addEventListener('poli:aksi-ditolak', function (event) {
      var hasil = event.detail || {};
      var fields = hasil.fields || {};
      var rincian = hasil.rincian || Object.keys(fields).reduce(function (semua, kunci) {
        return semua.concat([].concat(fields[kunci]).map(function (teks) { return { teks: teks }; }));
      }, []);
      kosongkanGalat();
      if (!rincian.length) { return; }
      var daftar = document.createElement('ul');
      daftar.className = 'l10-daftar';
      rincian.forEach(function (butir) {
        var baris = document.createElement('li');
        var isi = baris;
        if (butir.url) {
          isi = baris.appendChild(document.createElement('a'));
          isi.href = butir.url;
          isi.setAttribute('data-poli-lapis-tetap', '');
        }
        isi.textContent = butir.teks;
        daftar.appendChild(baris);
      });
      kotakGalat.appendChild(daftar);
      kotakGalat.hidden = false;
    });
  }

  // Sesudah admisi layar poli menolak kunjungan ini: pesan tampil, halaman tidak dimuat ulang.
  var dirawat = document.querySelector('[data-l10-dirawat]');
  if (dirawat) {
    root.addEventListener('poli:aksi-selesai', function (event) {
      if ((event.detail || {}).disposition !== 'RAWAT_INAP') { return; }
      event.preventDefault();
      Array.prototype.forEach.call(document.querySelectorAll(
        '[data-poli-action], #poli-step-form button[type="submit"]'), function (tombol) {
        tombol.disabled = true;
      });
      dirawat.hidden = false;
      dirawat.focus();
    });
  }

  // Bed tujuan hanya untuk cabang Rawat Inap; pilihan yang belum disimpan ikut diikuti.
  var bed = document.querySelector('[data-l10-bed]');
  var disposisi = kontrol('disposisi_bedah');
  if (bed && disposisi) {
    disposisi.addEventListener('change', function () { bed.hidden = disposisi.value !== 'RAWAT_INAP'; });
  }

  var tombolTtv = form && form.querySelector('[data-l10-ambil-ttv]');
  if (!tombolTtv) { return; }

  // Ambil TTV Langkah 4 sebagai TTV akhir; baru tersimpan saat langkah disimpan.
  var ttv = data('l10-ttv4') || {};
  var statusTtv = form.querySelector('[data-l10-ttv-status]');
  var ttvDiambil = false;
  tombolTtv.addEventListener('click', function () {
    Object.keys(ttv).forEach(function (nama) {
      var node = kontrol(nama);
      if (!node || node.disabled) { return; }
      node.value = ttv[nama];
      node.dispatchEvent(new Event('input', { bubbles: true }));
    });
    ttvDiambil = true;
    statusTtv.textContent = 'TTV dari Langkah 4 sudah terisi, belum disimpan.';
  });

  // Isian rujukan dan rincian insiden hanya tampil untuk cabangnya. Yang disembunyikan
  // dikosongkan supaya tidak ikut tersimpan, dan dikembalikan bila cabangnya dipilih lagi.
  var simpanan = {};
  function cabangAktif(kode) {
    if (kode === 'INSIDEN') {
      var insiden = nilai('insiden_mutu_bedah');
      return insiden !== '' && insiden !== 'TIDAK_ADA';
    }
    return kode.split(' ').indexOf(nilai('disposisi_bedah')) !== -1;
  }
  function sesuaikanCabang() {
    Array.prototype.forEach.call(form.querySelectorAll('[data-l10-bila]'), function (kotak) {
      var tampil = cabangAktif(kotak.getAttribute('data-l10-bila'));
      var node = kotak.querySelector('textarea, select, input');
      if (node && !node.disabled) {
        if (!tampil && node.value) {
          simpanan[node.name] = node.value;
          node.value = '';
        } else if (tampil && !node.value && simpanan[node.name]) {
          node.value = simpanan[node.name];
        }
      }
      kotak.hidden = !tampil;
    });
  }

  // Disposisi yang tidak sesuai Langkah 8 dan 9 ditandai beserta sebabnya sebelum disimpan.
  var aturan = data('l10-aturan');
  var sebab = form.querySelector('[data-l10-sebab]');
  var tinjau = form.querySelector('[data-l10-tinjau]');
  function tandaiDisposisi() {
    if (!aturan || !disposisi) { return; }
    var memburuk = nilai('kondisi_akhir_bedah') === 'MEMBURUK_IGD';
    var boleh = aturan[memburuk ? 'boleh_memburuk' : 'boleh'];
    var sesuai = [];
    Array.prototype.forEach.call(disposisi.options, function (pilihan) {
      if (!pilihan.value) { return; }
      var asli = pilihan.textContent.replace(/ \(tidak sesuai\)$/, '');
      var cocok = boleh.indexOf(pilihan.value) !== -1;
      pilihan.textContent = cocok ? asli : asli + ' (tidak sesuai)';
      if (cocok) { sesuai.push(asli); }
    });
    if (sebab) {
      sebab.hidden = !disposisi.value || boleh.indexOf(disposisi.value) !== -1;
      sebab.textContent = sebab.hidden ? ''
        : aturan.sebab + (sesuai.length ? ' Yang sesuai: ' + sesuai.join('; ') + '.' : '');
    }
    if (tinjau) { tinjau.hidden = !(memburuk && disposisi.value === 'PULANG'); }
  }

  form.addEventListener('change', function (event) {
    var nama = event.target.name;
    if (nama === 'disposisi_bedah' || nama === 'insiden_mutu_bedah') { sesuaikanCabang(); }
    if (nama === 'disposisi_bedah' || nama === 'kondisi_akhir_bedah') { tandaiDisposisi(); }
  });

  // Tombol Finalisasi tidak diganti (pendengarnya tetap), hanya kalimat konfirmasinya.
  function segarkanKonfirmasi(dokumen) {
    var pemilih = '[data-poli-action="finalize"]';
    var baru = dokumen.querySelector(pemilih);
    var lama = document.querySelector(pemilih);
    if (!baru || !lama) { return; }
    var teks = baru.getAttribute('data-poli-konfirmasi');
    if (teks) { lama.setAttribute('data-poli-konfirmasi', teks); }
    else { lama.removeAttribute('data-poli-konfirmasi'); }
  }

  // Sesudah simpan, daftar yang kurang, peringatan, dan panel Langkah 10 diambil ulang.
  var permintaan = 0;
  form.addEventListener('poli:draf-tersimpan', function (event) {
    if (ttvDiambil && !(event.detail && event.detail.kotor)) {
      ttvDiambil = false;
      statusTtv.textContent = 'TTV akhir tersimpan.';
    }
    var urutan = ++permintaan;
    fetch(window.location.href, { credentials: 'same-origin' }).then(function (response) {
      return response.ok ? response.text() : '';
    }).then(function (html) {
      if (!html || urutan !== permintaan) { return; }
      var dokumen = new DOMParser().parseFromString(html, 'text/html');
      ['[data-poli-step10]', '[data-l10-kotak-usulan]'].forEach(function (pemilih) {
        var baru = dokumen.querySelector(pemilih);
        var lama = document.querySelector(pemilih);
        if (baru && lama) { lama.replaceWith(document.importNode(baru, true)); }
      });
      segarkanKonfirmasi(dokumen);
    }).catch(function () { /* Daftar lama tetap terbaca; muat ulang halaman memperbaruinya. */ });
  });
}());
