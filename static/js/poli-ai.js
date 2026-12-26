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
  if (!blok.length) return;

  function buat(tag, kelas, teks) {
    var node = document.createElement(tag);
    if (kelas) node.className = kelas;
    if (teks !== undefined && teks !== null) node.textContent = teks;
    return node;
  }

  function minta(url, token) {
    return fetch(url, {
      method: 'POST',
      credentials: 'same-origin',
      headers: { 'Accept': 'application/json', 'X-CSRFToken': token }
    }).then(function (response) {
      return response.json().then(function (data) { return { ok: response.ok, data: data }; });
    });
  }

  function tambahKeAsesmen(teks) {
    var kolom = document.querySelector('[data-cppt-field="asesmen"]');
    if (!kolom) return;
    var sekarang = kolom.value.replace(/\s+$/, '');
    kolom.value = sekarang ? sekarang + '\n' + teks : teks;
    kolom.dispatchEvent(new Event('input', { bubbles: true }));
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
})();
