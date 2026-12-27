/*
 * Bantuan AI opsional Poli Jantung (Task 25) dan Langkah 8 Poli Bedah.
 *
 * Meminta saran ke server lalu menampilkannya sebagai daftar untuk ditinjau.
 * Tidak ada yang tersimpan dari berkas ini: penerimaan memakai jalur simpan
 * biasa (diagnosis dengan tiket, atau salin manual ke kolom A). Semua teks
 * dibuat dengan textContent.
 */
(function () {
  'use strict';

  var blok = document.querySelectorAll('[data-poli-ai]');

  function buat(tag, kelas, teks) {
    var node = document.createElement(tag);
    if (kelas) node.className = kelas;
    if (teks !== undefined && teks !== null) node.textContent = teks;
    return node;
  }

  function minta(url, token, isi, jenisIsi) {
    var headers = { 'Accept': 'application/json', 'X-CSRFToken': token };
    if (jenisIsi) headers['Content-Type'] = jenisIsi;
    return fetch(url, {
      method: 'POST',
      credentials: 'same-origin',
      headers: headers,
      body: isi
    }).then(function (response) {
      return response.json().then(function (data) { return { ok: response.ok, data: data }; });
    });
  }

  function tambahKeKolom(kolom, teks) {
    var sekarang = kolom.value.replace(/\s+$/, '');
    kolom.value = sekarang ? sekarang + '\n' + teks : teks;
    kolom.dispatchEvent(new Event('input', { bubbles: true }));
  }

  function tambahKeAsesmen(teks) {
    var kolom = document.querySelector('[data-cppt-field="asesmen"]');
    if (kolom) tambahKeKolom(kolom, teks);
  }

  function tampilDiagnosis(hasil, data) {
    var diagnosis = document.querySelector('[data-poli-diagnosis]');
    var kode = document.querySelector('[data-poli-dx-code]');
    (data.saran || []).forEach(function (baris) {
      var li = buat('li');
      li.appendChild(buat('strong', '', baris.kode + ' ' + baris.nama));
      if (baris.alasan) li.appendChild(buat('p', 'poli-hint', baris.alasan));
      var tombol = buat('button', 'btn btn-sm btn-outline-primary', 'Pakai kode ini');
      tombol.type = 'button';
      tombol.addEventListener('click', function () {
        if (!diagnosis || !kode) return;
        kode.value = baris.kode;
        diagnosis.dataset.aiTicket = data.ticket;
        diagnosis.dataset.aiCode = baris.kode;
        kode.dispatchEvent(new Event('input', { bubbles: true }));
      });
      li.appendChild(tombol);
      hasil.appendChild(li);
    });
  }

  // Poli Bedah: data Langkah 1 sampai 7 yang dipakai, dan data pendukung yang belum ada.
  function tampilSumber(hasil, sumber) {
    if (!sumber) return;
    function sebut(baris) { return 'Langkah ' + baris.langkah + ': ' + baris.butir; }
    var li = buat('li');
    var lipatan = buat('details');
    lipatan.appendChild(buat('summary', '', 'Lihat data yang digunakan (' + sumber.dipakai.length + ')'));
    var daftar = buat('ul');
    sumber.dipakai.forEach(function (baris) { daftar.appendChild(buat('li', '', sebut(baris))); });
    lipatan.appendChild(daftar);
    li.appendChild(lipatan);
    if (sumber.kurang.length) {
      li.appendChild(buat('strong', '', 'Data pendukung belum lengkap:'));
      var belum = buat('ul');
      sumber.kurang.forEach(function (baris) { belum.appendChild(buat('li', '', sebut(baris))); });
      li.appendChild(belum);
    }
    hasil.appendChild(li);
  }

  function sebutKode(butir) { return butir.kode + ' ' + butir.nama; }

  // Draf hanya mengisi formulir asuhan (poli-bedah-langkah8.js); perawat yang menyimpannya.
  function tampilKeperawatan(hasil, data) {
    (data.saran || []).forEach(function (baris) {
      var li = buat('li');
      li.appendChild(buat('strong', '', 'SDKI ' + sebutKode(baris.sdki)));
      li.appendChild(buat('p', '', 'SLKI ' + sebutKode(baris.slki)));
      li.appendChild(buat('p', '', 'SIKI ' + baris.siki.map(sebutKode).join('; ')));
      var tombol = buat('button', 'btn btn-sm btn-outline-primary', 'Isi formulir dengan draf ini');
      tombol.type = 'button';
      tombol.addEventListener('click', function () {
        document.dispatchEvent(new CustomEvent('poli:saran-keperawatan', {
          detail: { saran: baris, ticket: data.ticket }
        }));
      });
      li.appendChild(tombol);
      hasil.appendChild(li);
    });
  }

  function tampilEvaluasi(hasil, data) {
    var saran = data.saran || {};
    var li = buat('li');
    var ringkas = 'Respons terapi: ' + saran.respons.label + '; ' + saran.klasifikasi.label + '.';
    li.appendChild(buat('strong', '', ringkas));
    if (saran.alasan) li.appendChild(buat('p', 'poli-hint', saran.alasan));
    var tombol = buat('button', 'btn btn-sm btn-outline-primary', 'Salin ke kolom A setelah ditinjau');
    tombol.type = 'button';
    tombol.addEventListener('click', function () { tambahKeAsesmen(ringkas + ' (saran AI, ditinjau dokter)'); });
    li.appendChild(tombol);
    hasil.appendChild(li);
  }

  function tampilBrosur(hasil, data) {
    (data.saran || []).forEach(function (baris) {
      var li = buat('li');
      li.appendChild(buat('strong', '', baris.judul));
      li.appendChild(buat('p', '', baris.teks));
      hasil.appendChild(li);
    });
  }

  Array.prototype.forEach.call(blok, function (kotak) {
    var jenis = kotak.getAttribute('data-poli-ai');
    var url = kotak.getAttribute('data-ai-url');
    var tombol = kotak.querySelector('[data-poli-ai-tombol]');
    var info = kotak.querySelector('[data-poli-ai-info]');
    var hasil = kotak.querySelector('[data-poli-ai-hasil]');
    var token = kotak.querySelector('input[name="csrfmiddlewaretoken"]');
    if (!tombol || !hasil) return;

    tombol.addEventListener('click', function () {
      tombol.disabled = true;
      info.textContent = 'Meminta saran...';
      hasil.hidden = true;
      hasil.textContent = '';
      minta(url, token ? token.value : '').then(function (respons) {
        if (!respons.ok || !respons.data.success) {
          info.textContent = respons.data.error || 'Saran AI tidak tersedia.';
          return;
        }
        info.textContent = 'Saran untuk ditinjau petugas. Tidak tersimpan sebelum Anda menerimanya.';
        tampilSumber(hasil, respons.data.sumber_data);
        if (jenis === 'diagnosis') tampilDiagnosis(hasil, respons.data);
        else if (jenis === 'keperawatan') tampilKeperawatan(hasil, respons.data);
        else if (jenis === 'evaluasi') tampilEvaluasi(hasil, respons.data);
        else tampilBrosur(hasil, respons.data);
        hasil.hidden = false;
      }).catch(function () {
        info.textContent = 'Saran AI gagal: koneksi terputus.';
      }).then(function () {
        tombol.disabled = false;
      });
    });
  });

  // ── Draf bantuan AI Langkah 9 Poli Bedah ────────────────────────────────
  // Draf brosur baru tersimpan setelah butirnya ditinjau lalu disetujui. Ringkasan SOAP hanya
  // disalin ke formulir CPPT; disimpan dan ditandatangani di sana.

  function tampilButir(kotak, hasil, data, info, token) {
    var li = buat('li');
    var daftar = buat('ul', 'pj-ai__pilihan');
    data.butir.forEach(function (butir) {
      var baris = buat('li');
      var label = buat('label', 'poli-check');
      var centang = buat('input');
      centang.type = 'checkbox';
      centang.value = butir.kode;
      centang.checked = true;
      centang.disabled = !!butir.wajib;
      label.appendChild(centang);
      label.appendChild(buat('span', '', butir.teks + (butir.wajib ? ' (wajib)' : '')));
      baris.appendChild(label);
      daftar.appendChild(baris);
    });
    li.appendChild(daftar);
    if (data.perlu_tinjau) {
      li.appendChild(buat('p', 'poli-hint', 'Teks baku ini perlu ditinjau klinisi sebelum dipakai resmi.'));
    }
    var tombol = buat('button', 'btn btn-sm btn-outline-primary', 'Sudah ditinjau: masukkan ke brosur');
    tombol.type = 'button';
    tombol.addEventListener('click', function () {
      var pilih = Array.prototype.map.call(daftar.querySelectorAll('input:checked'), function (node) {
        return node.value;
      });
      if (!pilih.length) {
        info.textContent = 'Pilih minimal satu butir.';
        return;
      }
      tombol.disabled = true;
      simpanDraf(kotak, token, { jenis: kotak.getAttribute('data-poli-draf'), ticket: data.ticket, butir: pilih })
        .then(function (jawaban) {
          tampilTersimpan(kotak, jawaban.draf);
          hasil.hidden = true;
          hasil.textContent = '';
          info.textContent = 'Tersimpan. Ikut tercetak pada brosur edukasi.';
        }).catch(function (galat) {
          info.textContent = galat.message;
          tombol.disabled = false;
        });
    });
    li.appendChild(tombol);
    hasil.appendChild(li);
  }

  function simpanDraf(kotak, token, isi) {
    return minta(kotak.getAttribute('data-simpan-url'), token, JSON.stringify(isi), 'application/json')
      .then(function (respons) {
        if (!respons.ok) {
          var rinci = respons.data.fields && respons.data.fields.__all__;
          throw new Error((rinci && rinci[0]) || respons.data.error || 'Draf gagal disimpan.');
        }
        return respons.data;
      }, function () {
        throw new Error('Draf gagal disimpan: koneksi terputus.');
      });
  }

  function tampilTersimpan(kotak, draf) {
    var wadah = kotak.querySelector('[data-draf-tersimpan]');
    wadah.querySelector('[data-draf-status]').textContent = 'Masuk brosur:';
    var lokasi = wadah.querySelector('[data-draf-lokasi-tersimpan]');
    lokasi.hidden = !draf.lokasi_label;
    lokasi.querySelector('span').textContent = draf.lokasi_label;
    var daftar = wadah.querySelector('[data-draf-teks]');
    daftar.textContent = '';
    draf.teks.forEach(function (teks) { daftar.appendChild(buat('li', '', teks)); });
    wadah.querySelector('[data-draf-cap]').textContent =
      'Sumber: Bantuan AI · Disetujui: ' + draf.disetujui_nama + ', ' + draf.disetujui_pada;
    wadah.hidden = false;
  }

  var BAGIAN_SOAP = [['subjektif', 'S'], ['objektif', 'O'], ['asesmen', 'A'], ['plan', 'P']];

  // Formulir CPPT sudah terisi awal dari data yang sama, jadi isinya diganti, bukan ditambah.
  // Kolom tanpa ringkasan dibiarkan.
  function salinKeCppt(soap, wadah) {
    BAGIAN_SOAP.forEach(function (bagian) {
      var kolom = wadah.querySelector('[data-cppt-field="' + bagian[0] + '"]');
      var teks = soap[bagian[0]];
      if (!kolom) return;
      if (teks) kolom.value = '';
      if (bagian[0] === 'asesmen') teks = (teks ? teks + '\n' : '') + '(Ringkasan dibantu AI, ditinjau pencatat)';
      if (teks) tambahKeKolom(kolom, teks);
    });
  }

  function tampilSoap(hasil, data, info) {
    var li = buat('li');
    BAGIAN_SOAP.forEach(function (bagian) {
      li.appendChild(buat('strong', '', bagian[1]));
      li.appendChild(buat('p', 'pj-ai__soap', data.soap[bagian[0]] || 'Belum ada data.'));
    });
    var tombol = buat('button', 'btn btn-sm btn-outline-primary', 'Salin ke formulir CPPT');
    tombol.type = 'button';
    tombol.addEventListener('click', function () {
      var wadah = document.querySelector('[data-cppt-format="SOAP"]');
      if (!wadah || wadah.hidden) {
        info.textContent = 'Formulir CPPT format SOAP tidak tersedia untuk akun atau profesi ini.';
        return;
      }
      if (!window.confirm('Isi formulir CPPT yang sekarang akan ditimpa dengan ringkasan ini, '
                          + 'termasuk rincian isian awal (obat, order, hasil, anamnesis). Baris '
                          + '"(Ringkasan dibantu AI, ditinjau pencatat)" ditambahkan ke A. Kolom lain '
                          + 'yang tanpa ringkasan tidak diubah. Lanjutkan?')) return;
      salinKeCppt(data.soap, wadah);
      tombol.disabled = true;
      info.textContent = 'Disalin ke formulir CPPT. Periksa lalu simpan di sana.';
      wadah.scrollIntoView({ block: 'center' });
    });
    li.appendChild(tombol);
    hasil.appendChild(li);
  }

  Array.prototype.forEach.call(document.querySelectorAll('[data-poli-draf]'), function (kotak) {
    var tombol = kotak.querySelector('[data-draf-minta]');
    var info = kotak.querySelector('[data-draf-info]');
    var hasil = kotak.querySelector('[data-draf-hasil]');
    var lokasi = kotak.querySelector('[data-draf-lokasi]');
    var hapus = kotak.querySelector('[data-draf-hapus]');
    var token = kotak.querySelector('input[name="csrfmiddlewaretoken"]');
    if (!token) return;

    if (hapus) hapus.addEventListener('click', function () {
      if (!window.confirm('Hapus draf ini dari brosur?')) return;
      hapus.disabled = true;
      simpanDraf(kotak, token.value, { jenis: kotak.getAttribute('data-poli-draf'), hapus: true })
        .then(function () {
          kotak.querySelector('[data-draf-tersimpan]').hidden = true;
          info.textContent = 'Draf dihapus dari brosur.';
        }).catch(function (galat) {
          info.textContent = galat.message;
        }).then(function () {
          hapus.disabled = false;
        });
    });

    if (tombol) tombol.addEventListener('click', function () {
      tombol.disabled = true;
      info.textContent = 'Menyusun draf...';
      hasil.hidden = true;
      hasil.textContent = '';
      var isi = lokasi ? new URLSearchParams({ lokasi: lokasi.value }) : undefined;
      minta(kotak.getAttribute('data-ai-url'), token.value, isi).then(function (respons) {
        if (!respons.ok || !respons.data.success) {
          info.textContent = respons.data.error || 'Draf AI tidak tersedia.';
          return;
        }
        info.textContent = 'Draf usulan untuk ditinjau. Belum tersimpan.';
        tampilSumber(hasil, respons.data.sumber_data);
        if (respons.data.soap) tampilSoap(hasil, respons.data, info);
        else tampilButir(kotak, hasil, respons.data, info, token.value);
        hasil.hidden = false;
      }).catch(function () {
        info.textContent = 'Draf AI gagal: koneksi terputus.';
      }).then(function () {
        tombol.disabled = false;
      });
    });
  });
})();
