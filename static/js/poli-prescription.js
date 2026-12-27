/* Langkah 8 POLI-JANTUNG: diagnosis, komposer resep, pintasan GDMT, toolbar (F5).
 *
 * Aturan yang dijaga di sini hanya tata kelola formulir; semua penegakan tetap
 * di server (unique diagnosis utama, validasi regimen, jumlah baris per produk).
 * Karena itu kegagalan server ditampilkan apa adanya, bukan ditelan.
 */
(function () {
  'use strict';

  // Pesan galat server: alasan per isian (fields) ikut ditampilkan, bukan hanya
  // kalimat umum "Data langkah belum valid."
  function pesanGalat(data) {
    if (!data) return '';
    var rinci = [];
    var fields = data.fields;
    if (fields && typeof fields === 'object') {
      Object.keys(fields).forEach(function (kunci) {
        [].concat(fields[kunci]).forEach(function (item) {
          var teks = item && typeof item === 'object' ? item.message : item;
          if (teks) rinci.push(String(teks));
        });
      });
    }
    return [data.error || ''].concat(rinci).filter(Boolean).join(' ');
  }

  var root = document.querySelector('[data-poli-root]');
  if (!root) return;

  var actionUrl = root.getAttribute('data-action-url');
  var step = root.getAttribute('data-step');

  // Versi bersama dengan skrip langkah dan CPPT (lihat poli-workflow.js).
  function currentVersion() { return Number(root.getAttribute('data-version') || 0); }

  /* Menandai bagian yang punya isian belum tersimpan. ``snapshot`` diambil saat
     kirim, sehingga isian yang diubah selama simpan berjalan tetap ditandai. */
  function trackUnsaved(section, label) {
    var edits = 0;
    function touch() {
      edits += 1;
      section.setAttribute('data-poli-unsaved', label);
    }
    section.addEventListener('input', touch);
    section.addEventListener('change', touch);
    return {
      touch: touch,
      snapshot: function () { return edits; },
      saved: function (sent) { if (sent === edits) section.removeAttribute('data-poli-unsaved'); }
    };
  }

  function csrfToken() {
    // Cookie csrftoken bersifat HttpOnly; token diambil dari form.
    var input = document.querySelector('input[name="csrfmiddlewaretoken"]');
    return input ? input.value : '';
  }

  function newRequestId() {
    if (window.crypto && window.crypto.randomUUID) return window.crypto.randomUUID();
    return 'xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx'.replace(/[xy]/g, function (c) {
      var r = (Math.random() * 16) | 0;
      return (c === 'x' ? r : (r & 0x3) | 0x8).toString(16);
    });
  }

  function post(body) {
    return fetch(actionUrl, {
      method: 'POST',
      credentials: 'same-origin',
      headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrfToken() },
      body: JSON.stringify(body)
    }).then(function (response) {
      return response.json().then(function (data) {
        return { ok: response.ok, status: response.status, data: data };
      });
    });
  }

  function setStatus(node, message, isError) {
    var target = node || root.querySelector('[data-poli-status]');
    if (!target) return;
    target.textContent = message;
    // Warna status dari token CSS (DESIGN.md), bukan hex.
    target.style.color = isError ? 'var(--danger)' : 'var(--success)';
  }

  function applyVersion(next) {
    root.setAttribute('data-version', String(Number(next)));
    var badge = root.querySelector('[data-poli-version]');
    if (badge) badge.textContent = String(Number(next));
  }

  /* ── Toolbar metode input (F5.7) ──────────────────────────────────────── */
  var toolbar = root.querySelector('[data-poli-toolbar]');
  var modeInput = root.querySelector('#poli-field-input_mode');
  var modeValue = root.querySelector('[data-poli-mode-value]');

  if (toolbar) {
    toolbar.addEventListener('click', function (event) {
      var button = event.target.closest('[data-poli-mode]');
      if (!button || button.disabled) return;
      var mode = button.getAttribute('data-poli-mode');
      if (modeInput) {
        modeInput.value = mode;
        // Nilai diubah lewat skrip: beri tahu formulir langkah ada perubahan.
        modeInput.dispatchEvent(new Event('change', { bubbles: true }));
      }
      if (modeValue) modeValue.textContent = mode;
      toolbar.querySelectorAll('[data-poli-mode]').forEach(function (node) {
        var active = node === button;
        node.classList.toggle('is-active', active);
        node.setAttribute('aria-pressed', active ? 'true' : 'false');
      });
    });
  }

  /* ── Diagnosis (F5.1) ─────────────────────────────────────────────────── */
  var dxSection = root.querySelector('[data-poli-diagnosis]');
  // Layar Langkah 8 Bedah (data-l8) mengurus kotak diagnosisnya sendiri.
  if (dxSection && !dxSection.closest('[data-l8]')) {
    var dxTracker = trackUnsaved(dxSection, 'Isian diagnosis');
    var dxRanah = dxSection.querySelector('[data-poli-dx-ranah]');
    var dxKode = dxSection.querySelector('[data-poli-dx-code]');
    var dxTeks = dxSection.querySelector('[data-poli-dx-text]');
    var dxOptions = dxSection.querySelector('[data-poli-dx-code-options]');
    var dxGiziHint = dxSection.querySelector('[data-poli-dx-gizi]');
    var dxKategori = document.getElementById('poli-field-diagnosis_utama_kategori');
    var dxIcdUrl = dxSection.getAttribute('data-poli-icd10-url') || '';
    var dxSdkiUrl = dxSection.getAttribute('data-poli-sdki-url') || '';
    var dxTimer = null;
    var dxSeq = 0;

    function dxRanahValue() {
      return dxRanah ? dxRanah.value : 'MEDIS';
    }

    function dxSaranBase() {
      var ranah = dxRanahValue();
      var base = ranah === 'KEPERAWATAN' ? dxSdkiUrl : dxIcdUrl;
      if (!base) return '';
      var kategori = ranah === 'MEDIS' && dxKategori ? (dxKategori.value || '') : '';
      if (kategori) {
        base += (base.indexOf('?') === -1 ? '?' : '&') + 'kategori=' + encodeURIComponent(kategori);
      }
      return base;
    }

    function dxIsiSaran(data) {
      if (!dxOptions) return;
      var rows = Array.isArray(data) ? data : ((data && data.results) || []);
      dxOptions.innerHTML = '';
      rows.forEach(function (row) {
        var option = document.createElement('option');
        option.value = row.kode || '';
        option.label = row.nama || '';
        dxOptions.appendChild(option);
      });
    }

    function dxMintaSaran() {
      var q = (dxKode && dxKode.value ? dxKode.value : '').trim();
      var base = dxSaranBase();
      if (!dxOptions || !base || q.length < 2) {
        dxIsiSaran([]);
        return;
      }
      var seq = ++dxSeq;
      var url = base + (base.indexOf('?') === -1 ? '?' : '&') + 'q=' + encodeURIComponent(q);
      // Saran hanya bantuan: galat jaringan tidak menghentikan pengisian manual.
      fetch(url, { credentials: 'same-origin' })
        .then(function (response) { return response.ok ? response.json() : []; })
        .then(function (data) { if (seq === dxSeq) dxIsiSaran(data); })
        .catch(function () { /* abaikan galat jaringan saran */ });
    }

    function dxJadwalkanSaran() {
      if (dxTimer) window.clearTimeout(dxTimer);
      dxTimer = window.setTimeout(dxMintaSaran, 250);
    }

    function dxSegarkanRanah() {
      var ranah = dxRanahValue();
      if (dxGiziHint) dxGiziHint.hidden = ranah !== 'GIZI';
      if (dxKode) {
        dxKode.placeholder = ranah === 'MEDIS' ? 'mis. I50.0'
          : (ranah === 'KEPERAWATAN' ? 'mis. D.0005' : 'kode diagnosis');
      }
      var primaryBox = dxSection.querySelector('[data-poli-dx-primary]');
      if (primaryBox && ranah !== 'MEDIS') primaryBox.checked = false;
      dxJadwalkanSaran();
    }

    if (dxRanah) {
      dxRanah.addEventListener('change', dxSegarkanRanah);
      dxSegarkanRanah();
    }
    if (dxKode) dxKode.addEventListener('input', dxJadwalkanSaran);
    if (dxKategori) dxKategori.addEventListener('change', dxJadwalkanSaran);

    var dxAdd = dxSection.querySelector('[data-poli-dx-add]');
    if (dxAdd) {
      dxAdd.addEventListener('click', function () {
        var ranah = dxRanahValue();
        var code = (dxKode.value || '').trim();
        var text = (dxTeks.value || '').trim();
        var primaryBox = dxSection.querySelector('[data-poli-dx-primary]');
        var primary = Boolean(primaryBox && primaryBox.checked) && ranah === 'MEDIS';
        var status = dxSection.querySelector('[data-poli-status]');
        if (!code && !text) {
          setStatus(status, 'Isi kode diagnosis atau teks diagnosis.', true);
          return;
        }
        var change = {
          op: 'upsert',
          temp_id: 'dx-' + newRequestId(),
          ranah: ranah,
          // Master hanya dipakai ranah medis; ranah lain selalu teks bebas.
          mode: ranah === 'MEDIS' && code ? 'MASTER' : 'MANUAL',
          code: code,
          text: text,
          is_primary: primary
        };
        // Saran AI (Task 25): hanya diterima bila kode masih sama dengan yang
        // disarankan; server memeriksa ulang tiket bertanda tangan.
        if (dxSection.dataset.aiTicket && ranah === 'MEDIS' && code && code === dxSection.dataset.aiCode) {
          change.mode = 'AI';
          change.ai_ticket = dxSection.dataset.aiTicket;
        }
        var changes = [];
        // Satu diagnosis utama aktif: mempromosikan diagnosis baru sekaligus
        // menurunkan yang lama dalam satu permintaan, karena server menolak dua
        // diagnosis utama dalam satu keadaan.
        var currentPrimaryId = primaryBox && primaryBox.getAttribute('data-poli-primary-id');
        if (primary && currentPrimaryId) {
          changes.push({
            op: 'upsert',
            id: Number(currentPrimaryId),
            mode: primaryBox.getAttribute('data-poli-primary-mode'),
            code: primaryBox.getAttribute('data-poli-primary-code') || '',
            text: primaryBox.getAttribute('data-poli-primary-text') || '',
            is_primary: false
          });
        }
        changes.push(change);
        setStatus(status, 'Menyimpan diagnosis…', false);
        var sent = dxTracker.snapshot();
        post({ operation: 'diagnosis_set', fields: { changes: changes }, version: currentVersion(), request_id: newRequestId() })
          .then(function (result) {
            if (result.ok) {
              dxTracker.saved(sent);
              window.location.reload();
              return;
            }
            setStatus(status, pesanGalat(result.data) || 'Diagnosis ditolak.', true);
          })
          .catch(function () { setStatus(status, 'Gagal menghubungi server.', true); });
      });
    }
  }

  /* ── Komposer resep + pintasan GDMT (F5.3/F5.4) ───────────────────────── */
  var rxSection = root.querySelector('[data-poli-rx]');
  if (!rxSection) return;

  var rowsBody = rxSection.querySelector('[data-poli-rx-rows]');
  var depo = rxSection.querySelector('[data-poli-rx-depo]');
  var rxStatus = rxSection.querySelector('[data-poli-status]');
  // Draf yang sudah ada harus dikirim balik supaya penyimpanan berikutnya
  // memperbarui baris yang sama, bukan membuat resep kedua.
  var prescriptionId = Number(rxSection.getAttribute('data-prescription-id') || 0) || null;
  var rxTracker = trackUnsaved(rxSection, 'Draf resep');

  function rowFor(productId) {
    return rowsBody.querySelector('[data-poli-rx-row][data-product-id="' + productId + '"]');
  }

  // Lencana keselamatan obat (daftar milik RS lewat admin ProdukFarmasi).
  // Hanya dirender bila wadah resep membawa penanda dari template Poli Bedah.
  var FLAG_BADGES = [
    { flag: 'HIGH_ALERT', cls: 'pj-flag--high-alert', label: 'High Alert' },
    { flag: 'LASA', cls: 'pj-flag--lasa', label: 'LASA' }
  ];

  function appendFlagBadges(cell, flags) {
    if (!rxSection.hasAttribute('data-poli-rx-flags')) return;
    FLAG_BADGES.forEach(function (badge) {
      if ((flags || []).indexOf(badge.flag) === -1) return;
      var span = document.createElement('span');
      span.className = 'pj-flag ' + badge.cls;
      span.setAttribute('data-flag', badge.flag);
      span.textContent = badge.label;
      cell.appendChild(document.createTextNode(' '));
      cell.appendChild(span);
    });
  }

  function makeRow(product) {
    var tr = document.createElement('tr');
    tr.setAttribute('data-poli-rx-row', '');
    tr.setAttribute('data-product-id', product.id);
    tr.innerHTML =
      '<td><input type="radio" name="poli-rx-selected" aria-label="Pilih baris"></td>' +
      '<td data-poli-rx-name></td>' +
      '<td><input type="text" data-poli-rx-dose></td>' +
      '<td><input type="text" data-poli-rx-dose-unit></td>' +
      '<td><input type="text" data-poli-rx-times></td>' +
      '<td><input type="text" data-poli-rx-days></td>' +
      '<td><input type="text" data-poli-rx-route></td>' +
      '<td><button type="button" class="btn btn-sm btn-outline-danger" data-poli-rx-remove aria-label="Hapus baris">×</button></td>';
    tr.querySelector('[data-poli-rx-name]').textContent = product.name;
    appendFlagBadges(tr.querySelector('[data-poli-rx-name]'), product.flags);
    tr.querySelector('[data-poli-rx-dose-unit]').value = product.unit || '';
    tr.querySelector('[data-poli-rx-route]').value = (product.routes && product.routes[0]) || '';
    if (rxSection.hasAttribute('data-poli-rx-rinci')) tambahRinci(tr, product.name || '');
    return tr;
  }

  // Poli Bedah: waktu makan, jumlah, dan alasan jumlah, sama dengan baris dari server.
  var WAKTU_MAKAN = ['', 'Sebelum makan', 'Sesudah makan'];

  function tambahRinci(tr, nama) {
    var hapus = tr.querySelector('[data-poli-rx-remove]').parentNode;
    function sel(node, atribut, label) {
      node.setAttribute(atribut, '');
      node.setAttribute('aria-label', label + ' ' + nama);
      var td = document.createElement('td');
      td.appendChild(node);
      tr.insertBefore(td, hapus);
    }
    var waktu = document.createElement('select');
    WAKTU_MAKAN.forEach(function (teks) {
      var pilihan = document.createElement('option');
      pilihan.value = teks;
      pilihan.textContent = teks || 'Tidak ditentukan';
      waktu.appendChild(pilihan);
    });
    sel(waktu, 'data-poli-rx-timing', 'Waktu makan');
    var jumlah = document.createElement('input');
    jumlah.type = 'text';
    jumlah.inputMode = 'decimal';
    jumlah.placeholder = 'Otomatis';
    sel(jumlah, 'data-poli-rx-qty', 'Jumlah');
    var info = document.createElement('small');
    info.className = 'text-muted d-block';
    info.setAttribute('data-poli-rx-qty-info', '');
    info.setAttribute('role', 'status');
    jumlah.parentNode.appendChild(info);
    var alasan = document.createElement('input');
    alasan.type = 'text';
    alasan.maxLength = 2000;
    sel(alasan, 'data-poli-rx-qty-reason', 'Alasan jumlah');
  }

  rowsBody.addEventListener('click', function (event) {
    var remove = event.target.closest('[data-poli-rx-remove]');
    if (remove) {
      var row = remove.closest('[data-poli-rx-row]');
      if (row) { row.remove(); rxTracker.touch(); }
    }
  });

  // Jumlah manual dihitung dokter untuk dosis dan durasi tertentu. Bila isian itu berubah, jumlah
  // dan alasannya dikosongkan supaya tidak terkirim lagi tanpa diisi ulang.
  var ISIAN_JUMLAH = ['data-poli-rx-dose', 'data-poli-rx-dose-unit', 'data-poli-rx-times', 'data-poli-rx-days'];

  rowsBody.addEventListener('input', function (event) {
    if (!ISIAN_JUMLAH.some(function (atribut) { return event.target.hasAttribute(atribut); })) return;
    var row = event.target.closest('[data-poli-rx-row]');
    var jumlah = row && row.querySelector('[data-poli-rx-qty]');
    if (!jumlah) return;
    var alasan = row.querySelector('[data-poli-rx-qty-reason]');
    if (!jumlah.value && !alasan.value) return;
    jumlah.value = '';
    alasan.value = '';
    row.querySelector('[data-poli-rx-qty-info]').textContent =
      'Jumlah manual dikosongkan karena dosis, frekuensi, atau durasi berubah. Isi ulang bila tetap perlu.';
  });

  function tampilkanTersimpan(jumlah) {
    if (!jumlah) return;
    rowsBody.querySelectorAll('[data-poli-rx-row]').forEach(function (row) {
      var info = row.querySelector('[data-poli-rx-qty-info]');
      if (!info) return;
      var manual = row.querySelector('[data-poli-rx-qty]').value.trim();
      var angka = jumlah[row.getAttribute('data-product-id')];
      info.textContent = !manual && angka ? 'Tersimpan: ' + angka : '';
    });
  }

  // Satu baris per produk: pilihan kedua memperbarui baris yang sama, bukan
  // menambah baris ganda (S9-L1-19 "satu sumber kebenaran").
  function pilihProduk(product) {
    var existing = rowFor(product.id);
    if (!existing) {
      rowsBody.appendChild(makeRow(product));
    }
    var target = rowFor(product.id);
    if (target) {
      var radio = target.querySelector('input[type="radio"]');
      if (radio) radio.checked = true;
    }
    if (!existing) rxTracker.touch();
    setStatus(rxStatus, existing ? 'Baris diperbarui.' : 'Baris ditambahkan.', false);
  }

  rxSection.querySelectorAll('[data-poli-gdmt-add]').forEach(function (button) {
    button.addEventListener('click', function () {
      pilihProduk({
        id: button.getAttribute('data-product-id'),
        name: button.getAttribute('data-product-name'),
        unit: button.getAttribute('data-product-unit'),
        routes: (button.getAttribute('data-product-routes') || '').split(',').filter(Boolean)
      });
    });
  });

  /* ── Pencarian produk e-resep Poli Bedah (Task 4.5) ───────────────────── */
  // Kotak cari hanya dirender template Poli Bedah untuk DPJP peresep. Semua
  // teks dari data ditulis lewat textContent; baris dibuat oleh makeRow.
  var cariInput = rxSection.querySelector('[data-poli-rx-cari]');
  var cariHasil = rxSection.querySelector('[data-poli-rx-cari-hasil]');
  if (cariInput && cariHasil) {
    var cariTimer = null;
    var cariSeq = 0;

    function cariIsi(rows) {
      cariHasil.textContent = '';
      if (!rows.length) {
        var kosong = document.createElement('li');
        kosong.className = 'poli-rx-cari-kosong';
        kosong.textContent = 'Tidak ada obat yang cocok.';
        cariHasil.appendChild(kosong);
        return;
      }
      rows.forEach(function (row) {
        var item = document.createElement('li');
        var button = document.createElement('button');
        button.type = 'button';
        button.className = 'btn btn-sm btn-outline-secondary';
        button.setAttribute('data-poli-rx-cari-pilih', String(row.id));
        var nama = document.createElement('span');
        nama.className = 'poli-rx-cari-nama';
        nama.textContent = row.nama || '';
        button.appendChild(nama);
        if (row.unit) {
          var unit = document.createElement('span');
          unit.className = 'poli-rx-cari-unit';
          unit.textContent = ' (' + row.unit + ')';
          button.appendChild(unit);
        }
        appendFlagBadges(button, row.flags);
        button.addEventListener('click', function () {
          pilihProduk({ id: row.id, name: row.nama, unit: row.unit, routes: row.allowed_routes || [], flags: row.flags || [] });
        });
        item.appendChild(button);
        cariHasil.appendChild(item);
      });
    }

    function cariMinta() {
      var q = (cariInput.value || '').trim();
      var seq = ++cariSeq;
      if (!q) { cariHasil.textContent = ''; return; }
      var url = cariInput.getAttribute('data-url') + '?q=' + encodeURIComponent(q);
      fetch(url, { credentials: 'same-origin' })
        .then(function (response) {
          if (!response.ok) throw new Error('gagal');
          return response.json();
        })
        .then(function (data) { if (seq === cariSeq) cariIsi((data && data.results) || []); })
        .catch(function () {
          if (seq === cariSeq) setStatus(rxStatus, 'Pencarian obat gagal.', true);
        });
    }

    cariInput.addEventListener('input', function () {
      if (cariTimer) window.clearTimeout(cariTimer);
      cariTimer = window.setTimeout(cariMinta, 250);
    });
  }

  var applyButton = rxSection.querySelector('[data-poli-gdmt-apply]');
  if (applyButton) {
    applyButton.addEventListener('click', function () {
      var selected = rowsBody.querySelector('input[name="poli-rx-selected"]:checked');
      if (!selected) {
        setStatus(rxStatus, 'Pilih satu baris terlebih dahulu.', true);
        return;
      }
      var adjust = rxSection.querySelector('[data-poli-gdmt-adjust]').value;
      var note = (rxSection.querySelector('[data-poli-gdmt-note]').value || '').trim();
      if (!adjust) {
        setStatus(rxStatus, 'Pilih penyesuaian dosis.', true);
        return;
      }
      var row = selected.closest('[data-poli-rx-row]');
      row.setAttribute('data-gdmt-adjust', adjust);
      row.setAttribute('data-gdmt-note', note);
      rxTracker.touch();
      setStatus(rxStatus, 'Penyesuaian diterapkan pada baris terpilih; simpan draf untuk menyimpan.', false);
    });
  }

  function collectLines() {
    var lines = [];
    rowsBody.querySelectorAll('[data-poli-rx-row]').forEach(function (row) {
      var regimen = {
        schema_version: 1,
        frequency: 'FIXED',
        dose: (row.querySelector('[data-poli-rx-dose]').value || '').trim(),
        dose_unit: (row.querySelector('[data-poli-rx-dose-unit]').value || '').trim(),
        times_per_day: (row.querySelector('[data-poli-rx-times]').value || '').trim(),
        duration_days: (row.querySelector('[data-poli-rx-days]').value || '').trim(),
        route: (row.querySelector('[data-poli-rx-route]').value || '').trim()
      };
      var adjust = row.getAttribute('data-gdmt-adjust');
      if (adjust) {
        // Catatan klinis penyesuaian ikut ke ``regimen.instructions``: kunci
        // yang sudah diterima ``calculate_quantity`` dan ikut tersimpan di
        // snapshot resep serta audit.
        var note = row.getAttribute('data-gdmt-note') || '';
        regimen.instructions = 'GDMT: ' + adjust + (note ? '; ' + note : '');
      }
      var line = {
        product_id: Number(row.getAttribute('data-product-id')),
        kind: 'OBAT',
        regimen: regimen
      };
      var waktu = row.querySelector('[data-poli-rx-timing]');
      if (waktu && waktu.value) regimen.timing = waktu.value;
      // Jumlah kosong: server menghitungnya dari dosis, frekuensi, dan durasi.
      var jumlah = row.querySelector('[data-poli-rx-qty]');
      var isian = jumlah ? (jumlah.value || '').trim().replace(',', '.') : '';
      if (isian) {
        line.quantity = isian;
        line.quantity_reason = (row.querySelector('[data-poli-rx-qty-reason]').value || '').trim();
      }
      lines.push(line);
    });
    return lines;
  }

  function saveDraft(status) {
    var lines = collectLines();
    if (!lines.length) {
      setStatus(status, 'Belum ada baris obat.', true);
      return Promise.resolve(null);
    }
    var serving = depo ? depo.value : '';
    var fields = { lines: lines, catatan_dokter: '' };
    if (prescriptionId) fields.prescription_id = prescriptionId;
    if (serving) fields.serving_unit_id = Number(serving);
    setStatus(status, 'Menyimpan draf resep…', false);
    var sent = rxTracker.snapshot();
    return post({ operation: 'prescription_save', fields: fields, version: currentVersion(), request_id: newRequestId() })
      .then(function (result) {
        if (result.ok) {
          rxTracker.saved(sent);
          applyVersion(result.data.version);
          prescriptionId = result.data.prescription_id || prescriptionId;
          rxSection.setAttribute('data-prescription-id', String(prescriptionId || ''));
          tampilkanTersimpan(result.data.jumlah_tersimpan);
          setStatus(status, 'Draf resep tersimpan (versi ' + result.data.version + ').', false);
          return result.data.prescription_id;
        }
        setStatus(status, pesanGalat(result.data) || 'Draf resep ditolak.', true);
        return null;
      });
  }

  var saveButton = rxSection.querySelector('[data-poli-rx-save]');
  if (saveButton) {
    saveButton.addEventListener('click', function () { saveDraft(rxStatus); });
  }

  var submitButton = rxSection.querySelector('[data-poli-rx-submit]');
  if (submitButton) {
    submitButton.addEventListener('click', function () {
      saveDraft(rxStatus).then(function (prescriptionId) {
        if (!prescriptionId) return;
        setStatus(rxStatus, 'Mengirim ke farmasi…', false);
        // Alasan konfirmasi hanya dikirim untuk temuan yang kolomnya diisi;
        // server yang memutuskan temuan mana yang wajib dikonfirmasi.
        var acknowledgements = [];
        rxSection.querySelectorAll('[data-poli-rx-ack]').forEach(function (box) {
          var reason = (box.value || '').trim();
          if (reason) acknowledgements.push({ code: box.getAttribute('data-poli-rx-ack'), reason: reason });
        });
        post({
          operation: 'prescription_submit',
          fields: { prescription_id: prescriptionId, acknowledgements: acknowledgements },
          version: currentVersion(),
          request_id: newRequestId()
        }).then(function (result) {
          if (result.ok) {
            applyVersion(result.data.version);
            setStatus(rxStatus, 'Resep terkirim ke farmasi.', false);
            window.location.reload();
            return;
          }
          var alasan = pesanGalat(result.data) || 'Pengiriman ditolak.';
          if (alasan.indexOf('Konfirmasi beralasan diperlukan') !== -1 && !rxSection.querySelector('[data-poli-rx-ack]')) {
            // Draf sudah tersimpan; muat ulang supaya kolom alasan konfirmasi tampil.
            setStatus(rxStatus, alasan + ' Halaman dimuat ulang untuk menampilkan kolom alasan konfirmasi.', true);
            window.setTimeout(function () { window.location.reload(); }, 2500);
            return;
          }
          setStatus(rxStatus, alasan, true);
        });
      });
    });
  }
})();
