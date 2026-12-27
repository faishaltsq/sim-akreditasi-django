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
 * Formulir CPPT memakai modul yang sama (kunci "kunjungan:{pk}:cppt") dan punya
 * penanda status di [data-cppt-draf-status]. Draf CPPT tidak menimpa catatan di
 * server (menyimpan membuat catatan baru), jadi tanpa peringatan versi. Kanvas
 * tanda tangan dan konfirmasi kredensial tidak pernah disimpan.
 *
 * Isi cipher teks: {versi, waktu, isian}. "versi" adalah data-version halaman
 * saat draf ditulis; bila halaman kini bersiklus versi lebih baru (kolega sudah
 * menyimpan), tawaran pemulihan memakai varian peringatan dan fokus di
 * "Buang". Rekaman lama berupa larik tanpa versi dianggap lebih tua.
 *
 * Kaitan dengan poli-workflow.js dan poli-cppt.js: peristiwa "poli:draf-tersimpan" (simpan
 * sukses) menghapus rekaman; "poli:draf-gagal-kirim" menandai bahwa peristiwa
 * "online" berikutnya menawarkan pemulihan. Bila IndexedDB atau crypto.subtle
 * tidak ada, modul mati tanpa pesan.
 */
(function () {
  'use strict';

  var root = document.querySelector('[data-poli-root][data-draf-kunci]');
  if (!root) { return; }
  if (!window.indexedDB || !window.crypto || !window.crypto.subtle || !window.TextEncoder) { return; }

  var rahasia = root.getAttribute('data-draf-kunci');
  var kunjungan = root.getAttribute('data-draf-kunjungan');
  var langkah = root.getAttribute('data-step');
  if (!rahasia || !kunjungan || !langkah) { return; }

  var NAMA_DB = 'poli-draf';
  var NAMA_STORE = 'draf';
  var JEDA_MS = 1000;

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

  function picu(el) {
    el.dispatchEvent(new Event('input', { bubbles: true }));
    el.dispatchEvent(new Event('change', { bubbles: true }));
  }

  function senyap() {}

  // Satu formulir, satu rekaman. aturan: kunci, kumpulkan(), pulihkan(isian),
  // teks tawaran, cekVersi, dan penanda status (boleh kosong).
  function pasang(form, aturan) {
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

    function tandai(pesan) {
      if (aturan.status) { aturan.status.textContent = pesan; }
    }

    function antri(kerja) {
      var p = rantai.then(kerja);
      rantai = p.then(function () {}, function () {});
      return p;
    }

    function hapus() {
      return antri(function () {
        return transaksi('readwrite', function (store) { return store.delete(aturan.kunci); });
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
      var teks = JSON.stringify({ versi: versiHalaman(), waktu: Date.now(), isian: aturan.kumpulkan() });
      return enkripsi(teks).then(function (rekaman) {
        return antri(function () {
          if (g !== generasi || u !== urutan) { return; }
          return transaksi('readwrite', function (store) { return store.put(rekaman, aturan.kunci); })
            .then(function () {
              tandai(perluTawar
                ? 'Belum terkirim ke server. Draf aman di perangkat ini; kirim lagi saat jaringan pulih.'
                : 'Draf tersimpan terenkripsi di perangkat ini pukul ' +
                  new Date().toLocaleTimeString('id-ID', { hour: '2-digit', minute: '2-digit' }) +
                  ', belum tersimpan ke server.');
            });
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
      teks.textContent = usang ? aturan.teksUsang : aturan.teks;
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
        aturan.pulihkan(daftar);
        tutupTawaran();
        // Rekaman tetap ada sampai isian benar-benar tersimpan ke server.
      });
      buang.addEventListener('click', function () {
        tutupTawaran();
        batalkan().catch(senyap);
      });
      tawaran.appendChild(teks);
      tawaran.appendChild(pulih);
      tawaran.appendChild(buang);
      form.parentNode.insertBefore(tawaran, form);
      if (usang) { buang.focus(); }
    }

    function periksa() {
      return transaksi('readonly', function (store) { return store.get(aturan.kunci); }).then(function (rekaman) {
        if (!rekaman) { return; }
        return dekripsi(rekaman).then(function (teks) {
          var isi = JSON.parse(teks);
          var daftar = Array.isArray(isi) ? isi : (isi && isi.isian);
          if (!Array.isArray(daftar)) { return; }
          var versi = Array.isArray(isi) ? null : isi.versi;
          var usang = aturan.cekVersi && (typeof versi !== 'number' || versi < versiHalaman());
          tampilTawaran(daftar, usang);
        }, function () {
          // Sesi lain atau pengguna lain: tidak bisa dibuka, buang tanpa suara.
          return hapus();
        });
      });
    }

    function jadwalkan() {
      if (pengatur) { window.clearTimeout(pengatur); }
      pengatur = window.setTimeout(function () {
        pengatur = null;
        simpan().catch(senyap);
      }, JEDA_MS);
    }

    form.addEventListener('input', jadwalkan);
    if (aturan.cekPilihan) { form.addEventListener('change', jadwalkan); }

    form.addEventListener('poli:draf-tersimpan', function (event) {
      if (pengatur) { window.clearTimeout(pengatur); pengatur = null; }
      perluTawar = false;
      if (event.detail && event.detail.kotor) {
        // Ada ketikan setelah permintaan simpan dikirim: server belum memuatnya,
        // jadi rekaman dipertahankan dan diperbarui dengan keadaan formulir kini.
        simpan().catch(senyap);
        return;
      }
      tutupTawaran();
      batalkan().then(function () { tandai('Tersimpan ke server.'); }).catch(senyap);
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
  }

  // Cermin collectFields di poli-workflow.js, tetapi apa adanya per elemen
  // supaya bisa dipulihkan; tidak pernah dikirim ke server.
  function kumpulkanLangkah(form) {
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

  function pulihkanLangkah(form, daftar) {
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

  // Isian CPPT tidak bernama; dikenali dari atribut datanya. Kanvas dan konfirmasi
  // kredensial sengaja tidak ikut. Layanan dipulihkan lebih dulu karena menentukan format.
  function kendaliCppt(form) {
    var daftar = [];
    function tambah(kunci, el) { if (el) { daftar.push([kunci, el]); } }
    tambah('layanan', form.querySelector('[data-cppt-service]'));
    tambah('format', form.querySelector('[data-cppt-format-select]'));
    tambah('profesi', form.querySelector('[data-cppt-profesi]'));
    tambah('pencatat', form.querySelector('[data-cppt-pencatat]'));
    Array.prototype.forEach.call(form.querySelectorAll('[data-cppt-field]'), function (el) {
      tambah('isi:' + el.getAttribute('data-cppt-field'), el);
    });
    tambah('kepatuhan', form.querySelector('[data-cppt-compliance]'));
    Array.prototype.forEach.call(form.querySelectorAll('[data-drug-id]'), function (baris) {
      var id = baris.getAttribute('data-drug-id');
      tambah('obat:' + id, baris.querySelector('[data-drug-status]'));
      tambah('catatan-obat:' + id, baris.querySelector('[data-drug-note]'));
    });
    return daftar;
  }

  function kumpulkanCppt(form) {
    return kendaliCppt(form).map(function (pasangan) { return { n: pasangan[0], v: pasangan[1].value }; });
  }

  function pulihkanCppt(form, daftar) {
    var tersimpan = {};
    daftar.forEach(function (item) { tersimpan[item.n] = item.v; });
    kendaliCppt(form).forEach(function (pasangan) {
      var el = pasangan[1];
      var nilai = tersimpan[pasangan[0]];
      if (nilai === undefined || el.value === nilai) { return; }
      el.value = nilai;
      // Profesi tanpa peristiwa: "change"-nya menarik data server dan menimpa isian.
      if (pasangan[0] === 'layanan' || pasangan[0] === 'format') {
        el.dispatchEvent(new Event('change', { bubbles: true }));
      }
      else if (pasangan[0] !== 'profesi') { el.dispatchEvent(new Event('input', { bubbles: true })); }
    });
  }

  // Halaman final tidak menulis atau menawarkan apa pun.
  if (root.querySelector('.pj-banner--final')) { return; }

  var formLangkah = document.getElementById('poli-step-form');
  if (formLangkah && !root.querySelector('[data-poli-readonly]')) {
    pasang(formLangkah, {
      kunci: 'kunjungan:' + kunjungan + ':langkah:' + langkah,
      kumpulkan: function () { return kumpulkanLangkah(formLangkah); },
      pulihkan: function (daftar) { pulihkanLangkah(formLangkah, daftar); },
      teks: 'Ada draf lokal yang belum tersimpan ke server untuk langkah ini.',
      teksUsang: 'Ada draf lokal untuk langkah ini, tetapi server sudah memiliki versi yang lebih baru (mungkin disimpan rekan lain). Memulihkan draf akan menimpa isian terbaru di server saat Anda menyimpan.',
      cekVersi: true
    });
  }

  // Formulir CPPT hanya dirender bagi yang berwenang menulisnya, juga pada halaman
  // hanya-baca milik dokter bukan DPJP.
  var formCppt = root.querySelector('[data-poli-cppt-form]');
  if (formCppt) {
    pasang(formCppt, {
      kunci: 'kunjungan:' + kunjungan + ':cppt',
      kumpulkan: function () { return kumpulkanCppt(formCppt); },
      pulihkan: function (daftar) { pulihkanCppt(formCppt, daftar); },
      teks: 'Ada draf lokal CPPT yang belum tersimpan ke server.',
      cekVersi: false,
      cekPilihan: true,
      status: formCppt.querySelector('[data-cppt-draf-status]')
    });
  }
})();
