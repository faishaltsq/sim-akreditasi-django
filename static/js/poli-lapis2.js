/*
 * Editor rencana tindakan Lapis 2 (Task 17).
 *
 * Mengubah daftar baris {kategori, subjenis, pelaksana, detail} menjadi form
 * bertingkat (kategori -> sub-jenis -> kolom dinamis) dan menuliskan hasilnya
 * ke input tersembunyi JSON. Keputusan klinis dan validasi tetap di server;
 * berkas ini hanya merakit isian. Semua teks dibuat dengan textContent.
 */
(function () {
  'use strict';

  var root = document.querySelector('[data-poli-lapis2]');
  if (!root) return;
  var skemaNode = document.getElementById('poli-lapis2-skema');
  var input = root.querySelector('[data-poli-lapis2-input]');
  var wadah = root.querySelector('[data-poli-lapis2-baris]');
  var tombolTambah = root.querySelector('[data-poli-lapis2-tambah]');
  if (!skemaNode || !input || !wadah) return;

  var skema;
  try { skema = JSON.parse(skemaNode.textContent); } catch (error) { return; }
  var readonly = root.hasAttribute('data-poli-lapis2-readonly');
  var rows = [];
  try { rows = JSON.parse(input.value || '[]'); } catch (error) { rows = []; }
  if (!Array.isArray(rows)) rows = [];

  function kategoriByKode(kode) {
    for (var i = 0; i < skema.kategori.length; i++) {
      if (skema.kategori[i].kode === kode) return skema.kategori[i];
    }
    return null;
  }

  function buat(tag, kelas, teks) {
    var node = document.createElement(tag);
    if (kelas) node.className = kelas;
    if (teks !== undefined && teks !== null) node.textContent = teks;
    return node;
  }

  function simpan() {
    input.value = rows.length ? JSON.stringify(rows) : '';
    input.dispatchEvent(new Event('input', { bubbles: true }));
    var kosong = root.querySelector('[data-poli-lapis2-kosong]');
    if (kosong) kosong.hidden = rows.length > 0;
  }

  function pilihan(nama, label, daftar, nilai, onChange, kosongTeks) {
    var kolom = buat('div', 'pj-lapis2__kolom');
    var id = 'poli-lapis2-' + nama + '-' + Math.random().toString(36).slice(2, 8);
    var lbl = buat('label', 'pj-field__label', label);
    lbl.setAttribute('for', id);
    var select = document.createElement('select');
    select.id = id;
    var awal = buat('option', '', kosongTeks || 'Pilih');
    awal.value = '';
    select.appendChild(awal);
    daftar.forEach(function (item) {
      var opt = buat('option', '', item.label);
      opt.value = item.kode;
      if (item.kode === nilai) opt.selected = true;
      select.appendChild(opt);
    });
    select.disabled = readonly;
    select.addEventListener('change', function () { onChange(select.value); });
    kolom.appendChild(lbl);
    kolom.appendChild(select);
    return kolom;
  }

  function kolomDinamis(baris, kolom) {
    var lebar = kolom.kind === 'text' || kolom.kind === 'multiselect';
    var box = buat('div', 'pj-lapis2__kolom' + (lebar ? ' pj-lapis2__kolom--lebar' : ''));
    var nilai = baris.detail[kolom.name];
    var judul = kolom.label + (kolom.required ? ' (wajib)' : '');

    if (kolom.kind === 'select') {
      return pilihan(kolom.name, judul, kolom.choices, nilai, function (v) {
        if (v) baris.detail[kolom.name] = v; else delete baris.detail[kolom.name];
        simpan();
      });
    }
    if (kolom.kind === 'multiselect') {
      box.appendChild(buat('span', 'pj-field__label', judul));
      var grup = buat('div', 'pj-lapis2__pilihan');
      var terpilih = Array.isArray(nilai) ? nilai : [];
      kolom.choices.forEach(function (c) {
        var lbl = buat('label');
        var cek = document.createElement('input');
        cek.type = 'checkbox';
        cek.checked = terpilih.indexOf(c.kode) !== -1;
        cek.disabled = readonly;
        cek.addEventListener('change', function () {
          var sekarang = Array.isArray(baris.detail[kolom.name]) ? baris.detail[kolom.name].slice() : [];
          var idx = sekarang.indexOf(c.kode);
          if (cek.checked && idx === -1) sekarang.push(c.kode);
          if (!cek.checked && idx !== -1) sekarang.splice(idx, 1);
          if (sekarang.length) baris.detail[kolom.name] = sekarang; else delete baris.detail[kolom.name];
          simpan();
        });
        lbl.appendChild(cek);
        lbl.appendChild(document.createTextNode(' ' + c.label));
        grup.appendChild(lbl);
      });
      box.appendChild(grup);
      return box;
    }
    if (kolom.kind === 'boolean') {
      var lblB = buat('label', 'pj-lapis2__pilihan');
      var cekB = document.createElement('input');
      cekB.type = 'checkbox';
      cekB.checked = nilai === true;
      cekB.disabled = readonly;
      cekB.addEventListener('change', function () {
        baris.detail[kolom.name] = cekB.checked;
        simpan();
      });
      lblB.appendChild(cekB);
      lblB.appendChild(document.createTextNode(' ' + judul));
      box.appendChild(lblB);
      return box;
    }
    // text dan icd9
    var id = 'poli-lapis2-' + kolom.name + '-' + Math.random().toString(36).slice(2, 8);
    var lblT = buat('label', 'pj-field__label', judul);
    lblT.setAttribute('for', id);
    var campur = document.createElement('input');
    campur.type = 'text';
    campur.id = id;
    campur.value = typeof nilai === 'string' ? nilai : '';
    campur.disabled = readonly;
    if (kolom.kind === 'icd9') {
      campur.setAttribute('inputmode', 'decimal');
      campur.maxLength = 20;
      campur.placeholder = 'Contoh: 37.22';
    }
    campur.addEventListener('input', function () {
      var v = campur.value.trim();
      if (v) baris.detail[kolom.name] = v; else delete baris.detail[kolom.name];
      simpan();
    });
    box.appendChild(lblT);
    box.appendChild(campur);
    return box;
  }

  function gambarBaris(baris, indeks) {
    var kartu = buat('div', 'pj-lapis2__baris');
    kartu.setAttribute('data-poli-lapis2-row', String(indeks));
    var kat = kategoriByKode(baris.kategori);

    kartu.appendChild(pilihan('kategori', 'Jenis tindakan', skema.kategori, baris.kategori, function (v) {
      baris.kategori = v;
      baris.subjenis = '';
      baris.detail = {};
      simpan();
      gambarSemua();
    }));
    kartu.appendChild(pilihan('subjenis', 'Sub-jenis', kat ? kat.subjenis : [], baris.subjenis, function (v) {
      baris.subjenis = v;
      simpan();
    }, kat ? 'Pilih sub-jenis' : 'Pilih jenis tindakan dulu'));
    kartu.appendChild(pilihan('pelaksana', 'Pelaksana', skema.pelaksana, baris.pelaksana, function (v) {
      baris.pelaksana = v;
      simpan();
    }));
    if (kat) {
      kat.kolom.forEach(function (kolom) { kartu.appendChild(kolomDinamis(baris, kolom)); });
    }
    if (kat && kat.kode === 'RESEP') {
      var info = buat('p', 'pj-field__hint pj-lapis2__kolom--lebar');
      info.appendChild(document.createTextNode('Obat, dosis, frekuensi, rute, dan peringatan interaksi ditulis di '));
      var tautan = buat('a', '', 'komposer e-resep');
      tautan.href = '#poli-rx-heading';
      info.appendChild(tautan);
      info.appendChild(document.createTextNode('.'));
      kartu.appendChild(info);
    }
    if (!readonly) {
      var aksi = buat('div', 'pj-lapis2__aksi pj-lapis2__kolom--lebar');
      var hapus = buat('button', 'btn btn-sm btn-outline-danger', 'Hapus baris');
      hapus.type = 'button';
      hapus.addEventListener('click', function () {
        rows.splice(indeks, 1);
        simpan();
        gambarSemua();
      });
      aksi.appendChild(hapus);
      kartu.appendChild(aksi);
    }
    return kartu;
  }

  function gambarSemua() {
    wadah.textContent = '';
    rows.forEach(function (baris, indeks) {
      if (!baris.detail || typeof baris.detail !== 'object') baris.detail = {};
      wadah.appendChild(gambarBaris(baris, indeks));
    });
    if (tombolTambah) tombolTambah.disabled = rows.length >= skema.maks_baris;
  }

  if (tombolTambah) {
    tombolTambah.addEventListener('click', function () {
      if (rows.length >= skema.maks_baris) return;
      rows.push({ kategori: '', subjenis: '', pelaksana: '', detail: {} });
      simpan();
      gambarSemua();
    });
  }

  // Ringkasan statis dari server diganti editor interaktif begitu JS aktif.
  var ringkas = root.querySelector('[data-poli-lapis2-ringkas]');
  if (ringkas && !readonly) ringkas.hidden = true;
  gambarSemua();
})();
