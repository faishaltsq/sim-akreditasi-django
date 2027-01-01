/*
 * Masukan multiperangkat untuk formulir CPPT (Task 20).
 *
 * - Frasa cepat kardiologi per bagian S/O/A/P (daftar dari server, bersumber
 *   istilah pada spesifikasi).
 * - Kanvas tinta per bagian dengan Pointer Events (jari, stylus, mouse).
 *   Goresan dikirim bersama catatan lewat window.poliCpptInk dan disimpan
 *   server bersama revisi untuk audit.
 * - "Konversi ke Teks" hanya muncul bila peramban menyediakan
 *   navigator.createHandwritingRecognizer; bila tidak, layar menyarankan
 *   tulisan tangan bawaan perangkat.
 * - Dikte suara bahasa Indonesia hanya bila server mengaktifkan
 *   POLI_DIKTE_ENABLED (data-dikte="1") dan peramban mendukung; pengguna
 *   diberi tahu bahwa suara diproses penyedia peramban.
 *
 * Tidak ada pengiriman ke layanan luar dari berkas ini.
 */
(function () {
  'use strict';

  var form = document.querySelector('[data-poli-cppt-form]');
  if (!form) return;

  var BAGIAN = ['subjektif', 'objektif', 'asesmen', 'plan'];
  var JUDUL = { subjektif: 'S', objektif: 'O', asesmen: 'A', plan: 'P' };
  var frasaNode = document.getElementById('poli-frasa-cepat');
  var frasa = {};
  try { frasa = frasaNode ? JSON.parse(frasaNode.textContent) : {}; } catch (error) { frasa = {}; }
  var diktePadaServer = form.getAttribute('data-dikte') === '1';
  var Pengenal = window.SpeechRecognition || window.webkitSpeechRecognition;
  var diktePadaPeramban = !!Pengenal;
  var konversiTersedia = !!(navigator && typeof navigator.createHandwritingRecognizer === 'function');

  // Goresan per bagian: { subjektif: [ [[x,y],...], ... ], ... }
  var goresan = {};
  var lukisUlang = {}; // per bagian: gambar ulang goresan pada kanvasnya

  function buat(tag, kelas, teks) {
    var node = document.createElement(tag);
    if (kelas) node.className = kelas;
    if (teks !== undefined && teks !== null) node.textContent = teks;
    return node;
  }

  window.poliCpptInk = {
    get: function () {
      var keluar = {};
      BAGIAN.forEach(function (b) {
        if (goresan[b] && goresan[b].length) keluar[b] = goresan[b];
      });
      return keluar;
    },
    // Draf yang dilanjutkan: goresannya ditampilkan lagi dan dapat dihapus seperti tulisan baru.
    muat: function (lama) {
      BAGIAN.forEach(function (b) {
        goresan[b] = ((lama || {})[b] || []).map(function (garis) { return garis.slice(); });
        if (lukisUlang[b]) lukisUlang[b]();
      });
    }
  };

  function tandaiUbah(textarea) {
    textarea.dispatchEvent(new Event('input', { bubbles: true }));
  }

  function tambahTeks(textarea, teks) {
    var sekarang = textarea.value.replace(/\s+$/, '');
    textarea.value = sekarang ? sekarang + '\n' + teks : teks;
    tandaiUbah(textarea);
  }

  function pasangFrasa(textarea, bagian, wadah) {
    var daftar = frasa[bagian] || [];
    if (!daftar.length) return;
    var grup = buat('div', 'pj-frasa');
    grup.setAttribute('role', 'group');
    grup.setAttribute('aria-label', 'Frasa cepat ' + JUDUL[bagian]);
    daftar.forEach(function (teks) {
      var tombol = buat('button', '', teks);
      tombol.type = 'button';
      tombol.addEventListener('click', function () { tambahTeks(textarea, teks); });
      grup.appendChild(tombol);
    });
    wadah.appendChild(grup);
  }

  function pasangTinta(textarea, bagian, wadah) {
    var alat = buat('div', 'pj-input-alat');
    var tombolTulis = buat('button', 'btn btn-sm btn-outline-secondary', 'Tulisan tangan');
    tombolTulis.type = 'button';
    tombolTulis.setAttribute('aria-expanded', 'false');
    var tombolHapus = buat('button', 'btn btn-sm btn-outline-secondary', 'Hapus tulisan');
    tombolHapus.type = 'button';
    tombolHapus.hidden = true;
    alat.appendChild(tombolTulis);
    alat.appendChild(tombolHapus);

    var kanvas = buat('canvas', 'pj-tinta');
    kanvas.hidden = true;
    kanvas.width = 640;
    kanvas.height = 180;
    kanvas.setAttribute('aria-label', 'Kanvas tulisan tangan bagian ' + JUDUL[bagian]);
    var konteks = kanvas.getContext('2d');
    konteks.lineWidth = 2;
    konteks.lineCap = 'round';
    konteks.strokeStyle = getComputedStyle(document.documentElement).getPropertyValue('--ink-900').trim() || 'black';

    var catatan = buat('p', 'pj-input-catatan');
    catatan.hidden = true;
    if (konversiTersedia) {
      var tombolKonversi = buat('button', 'btn btn-sm btn-outline-primary', 'Konversi ke Teks');
      tombolKonversi.type = 'button';
      tombolKonversi.hidden = true;
      tombolKonversi.addEventListener('click', function () {
        konversiKeTeks(bagian, textarea, catatan);
      });
      alat.appendChild(tombolKonversi);
      kanvas._konversi = tombolKonversi;
    } else {
      catatan.textContent = 'Konversi tulisan ke teks belum tersedia di peramban ini. ' +
        'Gunakan fitur tulisan tangan bawaan perangkat pada kolom teks, atau simpan goresan ini sebagai lampiran tulisan tangan.';
    }

    var menggambar = false;
    function titik(event) {
      var kotak = kanvas.getBoundingClientRect();
      return [
        (event.clientX - kotak.left) * (kanvas.width / kotak.width),
        (event.clientY - kotak.top) * (kanvas.height / kotak.height)
      ];
    }
    kanvas.addEventListener('pointerdown', function (event) {
      event.preventDefault();
      menggambar = true;
      try { if (kanvas.setPointerCapture) kanvas.setPointerCapture(event.pointerId); } catch (error) { /* penunjuk sintetis */ }
      var p = titik(event);
      if (!goresan[bagian]) goresan[bagian] = [];
      goresan[bagian].push([p]);
      konteks.beginPath();
      konteks.moveTo(p[0], p[1]);
    });
    kanvas.addEventListener('pointermove', function (event) {
      if (!menggambar) return;
      event.preventDefault();
      var p = titik(event);
      var terakhir = goresan[bagian][goresan[bagian].length - 1];
      if (terakhir.length >= 2000) return;
      terakhir.push(p);
      konteks.lineTo(p[0], p[1]);
      konteks.stroke();
    });
    function selesai(event) {
      if (!menggambar) return;
      menggambar = false;
      if (kanvas.releasePointerCapture && event.pointerId !== undefined) {
        try { kanvas.releasePointerCapture(event.pointerId); } catch (error) { /* abaikan */ }
      }
      tombolHapus.hidden = false;
      if (kanvas._konversi) kanvas._konversi.hidden = false;
      tandaiUbah(textarea);
    }
    kanvas.addEventListener('pointerup', selesai);
    kanvas.addEventListener('pointercancel', selesai);

    function tampilkan(buka) {
      kanvas.hidden = !buka;
      catatan.hidden = !buka || konversiTersedia;
      tombolTulis.setAttribute('aria-expanded', buka ? 'true' : 'false');
    }
    tombolTulis.addEventListener('click', function () { tampilkan(kanvas.hidden); });
    lukisUlang[bagian] = function () {
      var daftar = goresan[bagian];
      konteks.clearRect(0, 0, kanvas.width, kanvas.height);
      daftar.forEach(function (garis) {
        konteks.beginPath();
        konteks.moveTo(garis[0][0], garis[0][1]);
        garis.slice(1).forEach(function (p) { konteks.lineTo(p[0], p[1]); });
        konteks.stroke();
      });
      tombolHapus.hidden = !daftar.length;
      if (kanvas._konversi) kanvas._konversi.hidden = !daftar.length;
      if (daftar.length) tampilkan(true);
    };
    tombolHapus.addEventListener('click', function () {
      goresan[bagian] = [];
      konteks.clearRect(0, 0, kanvas.width, kanvas.height);
      tombolHapus.hidden = true;
      if (kanvas._konversi) kanvas._konversi.hidden = true;
      tandaiUbah(textarea);
    });

    wadah.appendChild(alat);
    wadah.appendChild(kanvas);
    wadah.appendChild(catatan);
  }

  // Konversi memakai API peramban bila ada; hasilnya hanya ditambahkan ke
  // teks sebagai saran yang dapat disunting, bukan menggantikan isian.
  function konversiKeTeks(bagian, textarea, catatan) {
    var strokes = goresan[bagian] || [];
    if (!strokes.length) return;
    catatan.hidden = false;
    catatan.textContent = 'Mengonversi tulisan...';
    navigator.createHandwritingRecognizer({ languages: ['id'] }).then(function (pengenal) {
      var gambar = pengenal.startDrawing({ recognitionType: 'text' });
      strokes.forEach(function (garis) {
        var goresanBaru = new window.HandwritingStroke();
        garis.forEach(function (p, i) { goresanBaru.addPoint({ x: p[0], y: p[1], t: i }); });
        gambar.addStroke(goresanBaru);
      });
      return gambar.getPrediction().then(function (hasil) {
        gambar.clear();
        pengenal.finish();
        if (hasil && hasil[0] && hasil[0].text) {
          tambahTeks(textarea, hasil[0].text);
          catatan.textContent = 'Hasil konversi ditambahkan ke teks; periksa dan sunting sebelum disimpan.';
        } else {
          catatan.textContent = 'Tulisan tidak dapat dikonversi. Ketik manual atau gunakan tulisan tangan bawaan perangkat.';
        }
      });
    }).catch(function () {
      catatan.textContent = 'Konversi tidak tersedia saat ini. Gunakan tulisan tangan bawaan perangkat.';
    });
  }

  function pasangDikte(textarea, wadah) {
    if (!diktePadaServer || !diktePadaPeramban) return;
    var alat = buat('div', 'pj-input-alat');
    var tombol = buat('button', 'btn btn-sm btn-outline-secondary', 'Dikte suara');
    tombol.type = 'button';
    tombol.setAttribute('aria-pressed', 'false');
    var info = buat('p', 'pj-input-catatan',
      'Suara diproses oleh penyedia peramban Anda, bukan oleh server rumah sakit. Jangan mendikte data yang tidak boleh keluar dari perangkat.');
    var pengenal = null;
    tombol.addEventListener('click', function () {
      if (pengenal) { pengenal.stop(); return; }
      pengenal = new Pengenal();
      pengenal.lang = 'id-ID';
      pengenal.interimResults = false;
      pengenal.onresult = function (event) {
        var teks = '';
        for (var i = event.resultIndex; i < event.results.length; i++) teks += event.results[i][0].transcript;
        if (teks.trim()) tambahTeks(textarea, teks.trim());
      };
      pengenal.onend = function () {
        pengenal = null;
        tombol.setAttribute('aria-pressed', 'false');
        tombol.textContent = 'Dikte suara';
      };
      tombol.setAttribute('aria-pressed', 'true');
      tombol.textContent = 'Hentikan dikte';
      pengenal.start();
    });
    alat.appendChild(tombol);
    wadah.appendChild(alat);
    wadah.appendChild(info);
  }

  BAGIAN.forEach(function (bagian) {
    var textarea = form.querySelector('[data-cppt-format="SOAP"] [data-cppt-field="' + bagian + '"]');
    if (!textarea) return;
    var wadah = buat('div', 'pj-input');
    textarea.parentNode.insertBefore(wadah, textarea.nextSibling);
    pasangFrasa(textarea, bagian, wadah);
    pasangTinta(textarea, bagian, wadah);
    pasangDikte(textarea, wadah);
  });

})();
