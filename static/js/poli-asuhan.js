/* Poli Spesialis Bedah, Langkah 9: panel asuhan terstruktur.
 *
 * Panel ini hanya membantu mengisi: usulan SLKI/SIKI dari pemetaan 3S, daftar master IDNT
 * dan DRP, pratinjau kalimat PES, dan sumber tiap isian (MANUAL, MASTER, AI) yang dikirim
 * bersama formulir langkah. Server menghitung ulang PES dan memvalidasi semuanya.
 */
(function () {
  'use strict';

  var root = document.querySelector('[data-poli-asuhan]');
  if (!root) { return; }

  var aiAktif = root.getAttribute('data-ai-aktif') === '1';
  var masterUrl = root.getAttribute('data-master-url') || '';
  var usulanUrl = root.getAttribute('data-usulan-url') || '';

  // Isian berdaftar master -> jenis pencarian di server (satu endpoint untuk semuanya).
  var JENIS_MASTER = { sdki_kode: 'sdki', slki_kode: 'slki', siki_kode: 'siki', idnt_kode: 'idnt', drp_masalah: 'drp_masalah', drp_penyebab: 'drp_penyebab' };
  // kode -> {nama, perlu} per isian, diisi dari daftar yang terakhir dimuat.
  var katalog = {};
  var urutan = {};
  var timer = {};

  function sumberInput(nama) {
    return root.querySelector('[data-poli-asuhan-sumber="' + nama + '"]');
  }

  function isianInput(nama) {
    return root.querySelector('[data-poli-asuhan-isian="' + nama + '"]');
  }

  // Sumber hanya ada untuk isian milik pengguna; kontrol milik profesi lain tidak dirender.
  function setSumber(nama, nilai) {
    var kotak = sumberInput(nama);
    if (!kotak || kotak.value === nilai) { return; }
    kotak.value = nilai;
    // Nilai diubah lewat skrip: beri tahu formulir langkah ada perubahan.
    kotak.dispatchEvent(new Event('change', { bubbles: true }));
  }

  function tampilNama(nama, entri) {
    var kotak = root.querySelector('[data-poli-asuhan-nama="' + nama + '"]');
    if (!kotak) { return; }
    kotak.textContent = entri ? entri.nama + (entri.perlu ? ' (perlu verifikasi)' : '') : '';
  }

  function tampilGalat(grup, teks) {
    var kotak = root.querySelector('[data-poli-asuhan-galat="' + grup + '"]');
    if (kotak) { kotak.textContent = teks || ''; }
  }

  function ambilJson(url) {
    return fetch(url, { credentials: 'same-origin' })
      .then(function (respons) { return respons.ok ? respons.json() : null; })
      .catch(function () { return null; });
  }

  function urlSaran(nama, q) {
    var enc = encodeURIComponent(q);
    return masterUrl ? masterUrl + '?jenis=' + JENIS_MASTER[nama] + '&q=' + enc : '';
  }

  function isiSaran(nama, baris) {
    var daftar = root.querySelector('[data-poli-asuhan-saran="' + nama + '"]');
    katalog[nama] = {};
    if (daftar) { daftar.innerHTML = ''; }
    baris.forEach(function (b) {
      var nilai = b.label;
      var perlu = !!b.perlu_verifikasi;
      katalog[nama][b.kode] = { nama: nilai || '', perlu: perlu };
      if (!daftar) { return; }
      var opsi = document.createElement('option');
      opsi.value = b.kode;
      opsi.label = (nilai || '') + (perlu ? ' (perlu verifikasi)' : '');
      daftar.appendChild(opsi);
    });
  }

  // SLKI dan SIKI dipilih dari usulan 3S (select) atau dicari di master lewat kotak cari.
  function cariInput(nama) {
    return root.querySelector('[data-poli-asuhan-cari="' + nama + '"]');
  }

  function muatSaran(nama) {
    var kotak = cariInput(nama) || isianInput(nama);
    if (!kotak) { return; }
    var url = urlSaran(nama, kotak.value.trim());
    if (!url) { return; }
    var nomor = (urutan[nama] || 0) + 1;
    urutan[nama] = nomor;
    // Saran hanya bantuan: galat jaringan tidak menghentikan pengisian manual.
    ambilJson(url).then(function (data) {
      if (nomor !== urutan[nama] || !data) { return; }
      isiSaran(nama, Array.isArray(data) ? data : (data.hasil || []));
      if (!cariInput(nama)) { perbaruiSumber(nama); }
    });
  }

  // Cara nilai masuk: ada di daftar master berarti MASTER, selain itu MANUAL.
  function perbaruiSumber(nama) {
    var kotak = isianInput(nama);
    if (!kotak) { return; }
    var nilai = kotak.value.trim();
    if (!nilai) {
      setSumber(nama, '');
      tampilNama(nama, null);
      return;
    }
    var entri = (katalog[nama] || {})[nilai];
    setSumber(nama, entri ? 'MASTER' : 'MANUAL');
    tampilNama(nama, entri || null);
  }

  /* ── Keperawatan: usulan SLKI dan SIKI dari pemetaan 3S ─────────────── */
  function isiPilihan(select, daftar, kosongTeks) {
    select.innerHTML = '';
    var awal = document.createElement('option');
    awal.value = '';
    awal.textContent = kosongTeks;
    select.appendChild(awal);
    daftar.forEach(function (x) {
      var opsi = document.createElement('option');
      opsi.value = x.kode;
      opsi.textContent = x.kode + (x.nama ? ' - ' + x.nama : '');
      select.appendChild(opsi);
    });
    select.value = '';
  }

  function muatUsulan(kode) {
    var slki = isianInput('slki_kode');
    var siki = isianInput('siki_kode');
    if (!slki || !siki || !usulanUrl) { return; }
    if (!kode) {
      isiPilihan(slki, [], 'Pilih luaran');
      isiPilihan(siki, [], 'Pilih intervensi');
      setSumber('slki_kode', '');
      setSumber('siki_kode', '');
      tampilGalat('keperawatan', '');
      return;
    }
    ambilJson(usulanUrl + '?sdki=' + encodeURIComponent(kode)).then(function (data) {
      var sekarang = isianInput('sdki_kode');
      if (!sekarang || sekarang.value.trim() !== kode) { return; }
      if (!data) {
        tampilGalat('keperawatan', 'Usulan luaran dan intervensi tidak dapat dimuat.');
        return;
      }
      var ada = !!data.sdki;
      isiPilihan(slki, data.slki || [], 'Pilih luaran');
      isiPilihan(siki, data.siki || [], 'Pilih intervensi');
      setSumber('slki_kode', '');
      setSumber('siki_kode', '');
      if (ada) { tampilNama('sdki_kode', { nama: data.sdki.nama, perlu: false }); }
      tampilGalat('keperawatan', !ada
        ? 'Kode SDKI belum ada di master; usulan luaran dan intervensi tidak tersedia.'
        : ((data.slki || []).length ? '' : 'Pemetaan 3S untuk diagnosis ini belum tersedia.'));
    });
  }

  /* ── Gizi: pratinjau PES ────────────────────────────────────────────── */
  var idnt = isianInput('idnt_kode');
  var pesKotak = root.querySelector('[data-poli-asuhan-pes]');
  var pesBagian = root.querySelectorAll('[data-poli-asuhan-pes-bagian]');
  var idntAwal = idnt ? { kode: idnt.value.trim(), label: idnt.getAttribute('data-label-awal') || '' } : null;

  function labelIdnt() {
    var kode = idnt.value.trim();
    var entri = (katalog.idnt_kode || {})[kode];
    if (entri && entri.nama) { return entri.nama; }
    if (idntAwal && idntAwal.label && kode === idntAwal.kode) { return idntAwal.label; }
    return kode;
  }

  function perbaruiPes() {
    if (!idnt || !pesKotak) { return; }
    var bagian = [labelIdnt()];
    Array.prototype.forEach.call(pesBagian, function (kotak) { bagian.push(kotak.value.trim()); });
    var lengkap = bagian.every(function (teks) { return teks; });
    pesKotak.textContent = lengkap
      ? bagian[0] + ' berkaitan dengan ' + bagian[1] + ' ditandai dengan ' + bagian[2]
      : '';
  }

  /* ── Pemasangan ─────────────────────────────────────────────────────── */
  ['sdki_kode', 'idnt_kode', 'drp_masalah', 'drp_penyebab'].forEach(function (nama) {
    var kotak = isianInput(nama);
    if (!kotak) { return; }
    kotak.addEventListener('input', function () {
      clearTimeout(timer[nama]);
      timer[nama] = setTimeout(function () { muatSaran(nama); }, 250);
      perbaruiSumber(nama);
      if (nama === 'idnt_kode') { perbaruiPes(); }
    });
    kotak.addEventListener('change', function () {
      perbaruiSumber(nama);
      if (nama === 'sdki_kode') { muatUsulan(kotak.value.trim()); }
      if (nama === 'idnt_kode') { perbaruiPes(); }
    });
  });

  ['slki_kode', 'siki_kode'].forEach(function (nama) {
    var kotak = isianInput(nama);
    if (!kotak) { return; }
    kotak.addEventListener('change', function () {
      setSumber(nama, kotak.value ? 'MASTER' : '');
    });
    var cari = cariInput(nama);
    if (!cari) { return; }
    cari.addEventListener('input', function () {
      clearTimeout(timer[nama]);
      timer[nama] = setTimeout(function () { muatSaran(nama); }, 250);
      pilihDariMaster(nama, kotak, cari);
    });
    cari.addEventListener('change', function () { pilihDariMaster(nama, kotak, cari); });
  });

  // Kode yang cocok dengan baris master dimasukkan ke select dan bersumber MASTER.
  function pilihDariMaster(nama, select, cari) {
    var kode = cari.value.trim();
    var entri = (katalog[nama] || {})[kode];
    if (!entri) { return; }
    var opsi = Array.prototype.filter.call(select.options, function (o) { return o.value === kode; })[0];
    if (!opsi) {
      opsi = document.createElement('option');
      opsi.value = kode;
      opsi.textContent = kode + (entri.nama ? ' - ' + entri.nama : '');
      select.appendChild(opsi);
    }
    select.value = kode;
    cari.value = '';
    setSumber(nama, 'MASTER');
    select.dispatchEvent(new Event('change', { bubbles: true }));
  }

  Array.prototype.forEach.call(pesBagian, function (kotak) {
    kotak.addEventListener('input', perbaruiPes);
  });

  // Penerimaan usulan AI oleh pengguna: sumber AI hanya bila AI poli menyala.
  root.addEventListener('poli-asuhan:ai-terima', function (event) {
    var detail = event.detail || {};
    var kotak = isianInput(detail.isian);
    if (!kotak) { return; }
    kotak.value = detail.nilai || '';
    kotak.dispatchEvent(new Event('change', { bubbles: true }));
    if (kotak.value.trim()) { setSumber(detail.isian, aiAktif ? 'AI' : 'MANUAL'); }
  });
}());
