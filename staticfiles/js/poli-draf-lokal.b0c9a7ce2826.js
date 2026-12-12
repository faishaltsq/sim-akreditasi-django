/* Draf lokal terenkripsi RME Poli Bedah (Task 6.3).
 *
 * Isian langkah yang sedang diketik disimpan sebagai cipher teks (AES-GCM 256
 * bit) di IndexedDB "poli-draf", store "draf", kunci rekaman
 * "kunjungan:{pk}:langkah:{n}", berisi {iv, garam, data}. Kunci AES diturunkan
 * dengan PBKDF2 (SHA-256, 100000 iterasi, garam acak per rekaman) dari
 * data-draf-kunci, rahasia per sesi login yang dibuat server. Tidak ada data
 * klinis di localStorage, sessionStorage, atau cookie, dan tidak ada yang
 * dikirim ke server dari modul ini.
 *
 * Batasan S11: draf lokal hanya melindungi data di peramban setelah logout atau
 * sesi berakhir (rekaman lama tidak bisa dibuka dengan kunci sesi baru). Ia
 * tidak melindungi dari skrip di halaman yang sama, karena kunci per sesi
 * terlihat oleh JS halaman (kelas paparan sama dengan token CSRF). Cakupan
 * hanya halaman RME Poli Bedah.
 *
 * Isi cipher teks: {versi, waktu, isian}. "versi" adalah data-version halaman
 * saat draf ditulis; bila halaman kini bersiklus versi lebih baru (kolega sudah
 * menyimpan), tawaran pemulihan memakai varian peringatan dan fokus di
 * "Buang". Rekaman lama berupa larik tanpa versi dianggap lebih tua.
 *
 * Kaitan dengan poli-workflow.js: peristiwa "poli:draf-tersimpan" (simpan
 * sukses) menghapus rekaman; "poli:draf-gagal-kirim" menandai bahwa peristiwa
 * "online" berikutnya menawarkan pemulihan. Bila IndexedDB atau crypto.subtle
 * tidak ada, modul mati tanpa pesan.
 */
(function () {
  'use strict';

  var root = document.querySelector('[data-poli-root][data-draf-kunci]');
  var form = document.getElementById('poli-step-form');
  if (!root || !form) { return; }
  if (!window.indexedDB || !window.crypto || !window.crypto.subtle || !window.TextEncoder) { return; }
  // Halaman final atau hanya-baca: tidak ada yang ditulis atau ditawarkan.
  if (root.querySelector('[data-poli-readonly], .pj-banner--final')) { return; }

  var rahasia = root.getAttribute('data-draf-kunci');
  var kunjungan = root.getAttribute('data-draf-kunjungan');
  var langkah = root.getAttribute('data-step');
  if (!rahasia || !kunjungan || !langkah) { return; }

  var NAMA_DB = 'poli-draf';
  var NAMA_STORE = 'draf';
  var KUNCI_REKAMAN = 'kunjungan:' + kunjungan + ':langkah:' + langkah;
  var JEDA_MS = 1000;
  var pengatur = null;
  var perluTawar = false;
  var tawaran = null;
  // Semua tulis dan hapus rekaman lewat satu rantai janji supaya berlaku sesuai
  // urutan permintaan. "generasi" naik tiap rekaman dibatalkan (hapus); tulis
  // yang dimulai sebelumnya dilewati. "urutan" membuat hanya tulis terbaru yang
  // dipakai bila enkripsi beberapa simpan selesai tidak berurutan.
  var rantai = Promise.resolve();
  var generasi = 0;
  var urutan = 0;

  function antri(kerja) {
    var p = rantai.then(kerja);
    rantai = p.then(function () {}, function () {});
    return p;
  }

  function bukaDb() {
    return new Promise(function (selesai, gagal) {
      var req = window.indexedDB.open(NAMA_DB, 1);
      req.onupgradeneeded = function () { req.result.createObjectStore(NAMA_STORE); };
      req.onsuccess = function () { selesai(req.result); };
      req.onerror = function () { gagal(req.error); };
    });
  }

  function transaksi(mode, kerja) {
    return bukaDb().then(function (db) {
      return new Promise(function (selesai, gagal) {
        var tx = db.transaction(NAMA_STORE, mode);
        var hasil = kerja(tx.objectStore(NAMA_STORE));
        tx.oncomplete = function () { db.close(); selesai(hasil && hasil.result); };
        tx.onerror = tx.onabort = function () { db.close(); gagal(tx.error); };
      });
    });
  }

  function turunkanKunci(teksRahasia, garam) {
    return crypto.subtle.importKey('raw', new TextEncoder().encode(teksRahasia), 'PBKDF2', false, ['deriveKey'])
      .then(function (bahan) {
        return crypto.subtle.deriveKey(
          { name: 'PBKDF2', salt: garam, iterations: 100000, hash: 'SHA-256' },
          bahan, { name: 'AES-GCM', length: 256 }, false, ['encrypt', 'decrypt']);
      });
  }

  function enkripsi(teks) {
    var garam = crypto.getRandomValues(new Uint8Array(16));
    var iv = crypto.getRandomValues(new Uint8Array(12));
    return turunkanKunci(rahasia, garam).then(function (kunci) {
      return crypto.subtle.encrypt({ name: 'AES-GCM', iv: iv }, kunci, new TextEncoder().encode(teks));
    }).then(function (data) {
      return { iv: iv, garam: garam, data: new Uint8Array(data) };
    });
  }

  function dekripsi(rekaman) {
    return turunkanKunci(rahasia, rekaman.garam).then(function (kunci) {
      return crypto.subtle.decrypt({ name: 'AES-GCM', iv: rekaman.iv }, kunci, rekaman.data);
    }).then(function (buf) { return new TextDecoder().decode(buf); });
  }

  function versiHalaman() { return Number(root.getAttribute('data-version') || 0); }

  // Cermin collectFields di poli-workflow.js, tetapi apa adanya per elemen
  // supaya bisa dipulihkan; tidak pernah dikirim ke server.
  function kumpulkan() {
    var daftar = [];
    Array.prototype.forEach.call(form.querySelectorAll('[name]'), function (el) {
      if (el.disabled || el.name === 'csrfmiddlewaretoken' || el.type === 'file') { return; }
      if (el.type === 'checkbox' || el.type === 'radio') {
        daftar.push({ n: el.name, w: el.value, c: el.checked });
      } else {
        daftar.push({ n: el.name, v: el.value });
      }
    });
    return daftar;
  }

  function pulihkan(daftar) {
    var indeks = {};
    daftar.forEach(function (item) {
      var semua = form.querySelectorAll('[name="' + item.n.replace(/"/g, '\\"') + '"]');
      var urut = indeks[item.n] || 0;
      Array.prototype.some.call(semua, function (el) {
        if (el.disabled) { return false; }
        if (item.w !== undefined) {
          if (el.value !== item.w) { return false; }
          if (el.checked !== item.c) { el.checked = item.c; picu(el); }
          return true;
        }
        if (el.type === 'checkbox' || el.type === 'radio') { return false; }
        if (semua.length > 1 && indeks[item.n] !== undefined && el !== semua[urut]) { return false; }
        if (el.value !== item.v) { el.value = item.v; picu(el); }
        return true;
      });
      indeks[item.n] = urut + 1;
    });
  }

  function picu(el) {
    el.dispatchEvent(new Event('input', { bubbles: true }));
    el.dispatchEvent(new Event('change', { bubbles: true }));
  }

  function hapus() {
    return antri(function () {
      return transaksi('readwrite', function (store) { return store.delete(KUNCI_REKAMAN); });
    });
  }

  function batalkan() {
    generasi += 1;
    if (pengatur) { window.clearTimeout(pengatur); pengatur = null; }
    return hapus();
  }

  function simpan() {
    var g = generasi;
    var u = (urutan += 1);
    var teks = JSON.stringify({ versi: versiHalaman(), waktu: Date.now(), isian: kumpulkan() });
    return enkripsi(teks).then(function (rekaman) {
      return antri(function () {
        if (g !== generasi || u !== urutan) { return; }
        return transaksi('readwrite', function (store) { return store.put(rekaman, KUNCI_REKAMAN); });
      });
    });
  }

  function tutupTawaran() {
    if (tawaran && tawaran.parentNode) { tawaran.parentNode.removeChild(tawaran); }
    tawaran = null;
  }

  function tampilTawaran(daftar, usang) {
    if (tawaran) { return; }
    tawaran = document.createElement('div');
    tawaran.className = 'pj-draf-lokal';
    tawaran.setAttribute('role', usang ? 'alert' : 'status');
    tawaran.setAttribute('data-draf-lokal-tawaran', '');
    if (usang) {
      tawaran.classList.add('pj-draf-lokal--peringatan');
      tawaran.setAttribute('data-draf-lokal-usang', '');
    }
    var teks = document.createElement('p');
    teks.className = 'pj-draf-lokal__teks';
    teks.textContent = usang
      ? 'Ada draf lokal untuk langkah ini, tetapi server sudah memiliki versi yang lebih baru (mungkin disimpan rekan lain). Memulihkan draf akan menimpa isian terbaru di server saat Anda menyimpan.'
      : 'Ada draf lokal yang belum tersimpan ke server untuk langkah ini.';
    var pulih = document.createElement('button');
    pulih.type = 'button';
    pulih.className = 'btn btn-sm btn-primary';
    pulih.setAttribute('data-draf-lokal-pulihkan', '');
    pulih.textContent = 'Pulihkan';
    var buang = document.createElement('button');
    buang.type = 'button';
    buang.className = 'btn btn-sm btn-outline-secondary';
    buang.setAttribute('data-draf-lokal-buang', '');
    buang.textContent = 'Buang';
    pulih.addEventListener('click', function () {
      pulihkan(daftar);
      tutupTawaran();
      // Rekaman tetap ada sampai isian benar-benar tersimpan ke server.
    });
    buang.addEventListener('click', function () {
      tutupTawaran();
      batalkan().catch(function () {});
    });
    tawaran.appendChild(teks);
    tawaran.appendChild(pulih);
    tawaran.appendChild(buang);
    form.parentNode.insertBefore(tawaran, form);
    if (usang) { buang.focus(); }
  }

  function periksa() {
    return transaksi('readonly', function (store) { return store.get(KUNCI_REKAMAN); }).then(function (rekaman) {
      if (!rekaman) { return; }
      return dekripsi(rekaman).then(function (teks) {
        var isi = JSON.parse(teks);
        var daftar = Array.isArray(isi) ? isi : (isi && isi.isian);
        if (!Array.isArray(daftar)) { return; }
        var versi = Array.isArray(isi) ? null : isi.versi;
        var usang = typeof versi !== 'number' || versi < versiHalaman();
        tampilTawaran(daftar, usang);
      }, function () {
        // Sesi lain atau pengguna lain: tidak bisa dibuka, buang tanpa suara.
        return hapus();
      });
    });
  }

  function senyap() {}

  form.addEventListener('input', function () {
    if (pengatur) { window.clearTimeout(pengatur); }
    pengatur = window.setTimeout(function () {
      pengatur = null;
      simpan().catch(senyap);
    }, JEDA_MS);
  });

  form.addEventListener('poli:draf-tersimpan', function (event) {
    if (pengatur) { window.clearTimeout(pengatur); pengatur = null; }
    if (event.detail && event.detail.kotor) {
      // Ada ketikan setelah permintaan simpan dikirim: server belum memuatnya,
      // jadi rekaman dipertahankan dan diperbarui dengan keadaan formulir kini.
      simpan().catch(senyap);
      return;
    }
    perluTawar = false;
    tutupTawaran();
    batalkan().catch(senyap);
  });

  form.addEventListener('poli:draf-gagal-kirim', function () {
    perluTawar = true;
    // Simpan segera, tanpa menunggu jeda, supaya isian terakhir terbawa.
    if (pengatur) { window.clearTimeout(pengatur); pengatur = null; }
    simpan().catch(senyap);
  });

  window.addEventListener('online', function () {
    if (perluTawar) { periksa().catch(senyap); }
  });

  periksa().catch(senyap);
})();
