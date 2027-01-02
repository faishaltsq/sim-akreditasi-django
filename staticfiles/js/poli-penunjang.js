(function () {
  'use strict';

  var root = document.querySelector('[data-poli-root]');
  var panel = document.querySelector('[data-poli-layer-penunjang]');
  if (!root || !panel) return;

  // Poli Bedah: keranjang yang terisi ditandai pada panel, supaya ikut ditanyakan sebagai isian
  // yang belum disimpan.
  var bedah = root.hasAttribute('data-poli-bedah');
  var pemilikTanda = bedah ? panel : root;

  var katalogUrl = panel.getAttribute('data-poli-katalog-url') || '';
  var actionUrl = panel.getAttribute('data-action-url') || root.getAttribute('data-action-url') || '';
  var canOrder = panel.getAttribute('data-poli-can-order') === '1';
  var prefix = panel.getAttribute('data-poli-prefix') || 'kardio-';
  // Poli Bedah: perawat mengusulkan, keranjang merinci tarif dan bisa mencetak brosur.
  var canPropose = panel.getAttribute('data-poli-can-propose') === '1';
  var usulanUrl = panel.getAttribute('data-poli-usulan-url') || '';
  var brosurUrl = panel.getAttribute('data-poli-brosur-url') || '';
  // Task 7.3: tanggal rencana (order pra-kontrol) hanya untuk Poli Bedah.
  var tanggalRencanaAktif = panel.getAttribute('data-poli-tanggal-rencana-aktif') === '1';
  var indikasiAwal = (panel.getAttribute('data-poli-indikasi-awal') || '').trim();
  var penjaminLabel = (panel.getAttribute('data-poli-penjamin') || '').trim();

  var kategori = panel.querySelector('[data-poli-kategori]');
  var kotak = Array.prototype.map.call(panel.querySelectorAll('[data-poli-katalog]'), pasangKatalog);
  // Kotak berkategori tetap dimuat langsung; yang lain mengikuti dropdown kategori.
  var tetap = kotak.filter(function (k) { return k.kategori; });
  var pilihan = kotak.filter(function (k) { return !k.kategori; })[0] || null;
  var cartBox = panel.querySelector('[data-poli-cart]');
  var cartList = panel.querySelector('[data-poli-cart-list]');
  var cartCount = panel.querySelector('[data-poli-cart-count]');
  var submitButton = panel.querySelector('[data-poli-order-submit]');
  var orderStatus = panel.querySelector('[data-poli-order-status]');
  var usulanDialog = panel.querySelector('[data-poli-usulan-dialog]');
  var usulanRingkas = panel.querySelector('[data-poli-usulan-ringkas]');
  var usulanKonfirmasi = panel.querySelector('[data-poli-usulan-konfirmasi]');
  var usulanTutup = panel.querySelector('[data-poli-usulan-tutup]');
  var cariInput = panel.querySelector('[data-poli-cari]');
  var cariHasil = panel.querySelector('[data-poli-cari-hasil]');
  // Pesan keranjang: Bedah di baris status order, Jantung tetap di baris status katalog.
  var statusPilih = brosurUrl ? orderStatus : (pilihan && pilihan.status);

  var branches = [];
  var cabangPromise = null;
  var cart = [];
  var SPESIMEN_BAKU = [
    'Darah EDTA', 'Darah Citrat (PT/APTT)', 'Serum', 'Plasma',
    'Urin sewaktu', 'Urin 24 jam', 'Swab luka', 'Pus / cairan tubuh',
    'Feses', 'Sputum', 'Jaringan biopsi'
  ];
  if (bedah && !document.getElementById('poli-spesimen-baku')) {
    var dl = document.createElement('datalist');
    dl.id = 'poli-spesimen-baku';
    SPESIMEN_BAKU.forEach(function (nama) {
      var opt = document.createElement('option');
      opt.value = nama;
      dl.appendChild(opt);
    });
    panel.appendChild(dl);
  }

  var BRANCH_KEYWORD = {
    LABORATORIUM: 'laboratorium',
    RADIOLOGI: 'radiologi',
    KARDIOLOGI: 'kardiologi',
    INVASIF: 'invasif',
    PA: 'patologi',
    PRAANESTESI: 'anestesi'
  };

  function csrfToken() {
    var input = document.querySelector('input[name="csrfmiddlewaretoken"]');
    return input ? input.value : '';
  }

  function currentVersion() {
    return Number(root.getAttribute('data-version') || 0);
  }

  function newRequestId() {
    if (window.crypto && window.crypto.randomUUID) return window.crypto.randomUUID();
    return 'xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx'.replace(/[xy]/g, function (c) {
      var r = (Math.random() * 16) | 0;
      var v = c === 'x' ? r : (r & 0x3) | 0x8;
      return v.toString(16);
    });
  }

  function setStatus(node, message, isError) {
    if (!node) return;
    node.textContent = message || '';
    node.style.color = isError ? 'var(--danger)' : 'var(--success)';
  }

  function errorMessage(data) {
    if (!data) return 'Permintaan gagal.';
    if (typeof data.detail === 'string') return data.detail;
    // Galat tanggal rencana: tampilkan pesan server per isian (teks biasa, bukan HTML).
    var tgl = data.fields && data.fields.tanggal_rencana;
    if (tgl) {
      var pesanTgl = [].concat(tgl).map(function (item) {
        return String(item && typeof item === 'object' ? item.message : item || '');
      }).filter(Boolean).join(' ');
      if (pesanTgl) return pesanTgl;
    }
    if (data.errors) {
      var pesan = [];
      Object.keys(data.errors).forEach(function (key) {
        var nilai = data.errors[key];
        if (Array.isArray(nilai)) pesan.push(nilai.join(' '));
        else if (nilai) pesan.push(String(nilai));
      });
      if (pesan.length) return pesan.join(' ');
    }
    if (typeof data.error === 'string') return data.error;
    return 'Permintaan gagal.';
  }

  function requestJson(url, options) {
    return fetch(url, options).then(function (response) {
      return response.text().then(function (teks) {
        var data = null;
        try { data = teks ? JSON.parse(teks) : null; } catch (error) { data = null; }
        if (!response.ok) throw new Error(errorMessage(data));
        return data || {};
      });
    });
  }

  function getKatalog(parentId) {
    var url = katalogUrl;
    if (parentId) url += '?parent=' + encodeURIComponent(parentId);
    return requestJson(url, {
      credentials: 'same-origin',
      headers: { Accept: 'application/json' }
    });
  }

  function resetSelect(select, label) {
    if (!select) return;
    select.innerHTML = '';
    var option = document.createElement('option');
    option.value = '';
    option.textContent = label;
    select.appendChild(option);
    select.disabled = true;
    select._rows = [];
  }

  function fillSelect(select, rows, label) {
    if (!select) return;
    resetSelect(select, label);
    rows.forEach(function (row) {
      var option = document.createElement('option');
      option.value = String(row.id);
      option.textContent = row.nama;
      select.appendChild(option);
    });
    select._rows = rows;
    select.disabled = rows.length === 0;
  }

  function branchFor(kode) {
    var keyword = BRANCH_KEYWORD[kode];
    if (!keyword) return null;
    for (var i = 0; i < branches.length; i += 1) {
      var nama = String(branches[i].nama || '').toLowerCase();
      if (nama.indexOf(keyword) !== -1) return branches[i];
    }
    return null;
  }

  function needsSpecimen(row) {
    var schema = row && row.preparation_schema;
    return Boolean(schema && Array.isArray(schema.required) && schema.required.indexOf('specimen') !== -1);
  }

  function findCart(itemId) {
    for (var i = 0; i < cart.length; i += 1) {
      if (cart[i].item_id === itemId) return cart[i];
    }
    return null;
  }

  function addItem(row) {
    if (!row || !row.id) return;
    var itemId = Number(row.id);
    if (findCart(itemId)) {
      setStatus(statusPilih, 'Pemeriksaan sudah ada di keranjang.', true);
      return;
    }
    cart.push({
      item_id: itemId,
      nama: row.nama || 'Pemeriksaan',
      prioritas: 'RUTIN',
      indication: '',
      tanggal_rencana: '',
      preparation: {},
      specimen: needsSpecimen(row),
      estimasi: row.estimasi || null
    });
    renderCart();
  }

  function addCard(card) {
    var itemId = Number(card.getAttribute('data-item-id') || 0);
    if (!itemId) return;
    addItem({
      id: itemId,
      nama: card.getAttribute('data-item-nama') || 'Pemeriksaan',
      preparation_schema: card.getAttribute('data-item-specimen') === '1' ? { required: ['specimen'] } : {}
    });
    if (kategori) kategori.value = '';
    if (pilihan) pilihan.box.hidden = true;
  }

  function beriLabel(node, teks) {
    if (brosurUrl) node.setAttribute('aria-label', teks);
  }

  function rupiah(nilai) {
    if (nilai === null || nilai === undefined) return 'belum ditetapkan';
    return 'Rp ' + Number(nilai).toLocaleString('id-ID', { maximumFractionDigits: 0 });
  }

  function barisEstimasi(estimasi) {
    var box = document.createElement('div');
    box.className = 'pj-cart__tarif pj-field__hint';
    var belumAda = estimasi.jasa === null || estimasi.jasa === undefined ||
      estimasi.alat === null || estimasi.alat === undefined;
    [
      'Jasa pelaksana: ' + rupiah(estimasi.jasa),
      'Sewa alat dan BHP: ' + rupiah(estimasi.alat),
      'Pembebanan: ' + estimasi.pembebanan
    ].forEach(function (teks) {
      var baris = document.createElement('span');
      baris.textContent = teks;
      box.appendChild(baris);
    });
    if (belumAda) {
      var warn = document.createElement('span');
      warn.className = 'pj-tarif-warn';
      warn.textContent = 'Tarif belum ditetapkan — konfirmasi kasir/unit sebelum billing.';
      box.appendChild(warn);
    }
    return box;
  }

  function isoHari(tambah) {
    var d = new Date();
    d.setDate(d.getDate() + tambah);
    var bulan = String(d.getMonth() + 1).padStart(2, '0');
    var hari = String(d.getDate()).padStart(2, '0');
    return d.getFullYear() + '-' + bulan + '-' + hari;
  }

  function setInlineError(input, errNode, pesan) {
    if (!input || !errNode) return;
    if (pesan) {
      input.setAttribute('aria-invalid', 'true');
      input.classList.add('is-invalid');
      errNode.textContent = pesan;
      errNode.hidden = false;
    } else {
      input.removeAttribute('aria-invalid');
      input.classList.remove('is-invalid');
      errNode.textContent = '';
      errNode.hidden = true;
    }
  }

  function renderCart() {
    if (!cartList || !cartBox) return;
    cartList.innerHTML = '';
    if (cartCount) cartCount.textContent = cart.length + ' item';
    cart.forEach(function (row, index) {
      var li = document.createElement('li');
      li.className = bedah ? 'pj-cart__row pj-cart__row--bedah' : 'pj-cart__row';
      li.setAttribute('data-poli-cart-item', String(row.item_id));

      var judul = document.createElement('p');
      judul.className = 'pj-cart__nama';
      judul.textContent = row.nama;

      var prioritas = document.createElement('select');
      prioritas.className = 'form-select';
      [['RUTIN', 'Rutin'], ['CITO', 'CITO']].forEach(function (pasangan) {
        var option = document.createElement('option');
        option.value = pasangan[0];
        option.textContent = pasangan[1];
        prioritas.appendChild(option);
      });
      prioritas.value = row.prioritas;
      beriLabel(prioritas, 'Prioritas ' + row.nama);
      prioritas.addEventListener('change', function () {
        row.prioritas = prioritas.value;
      });

      var hapus = document.createElement('button');
      hapus.type = 'button';
      hapus.className = 'btn btn-outline-secondary';
      hapus.textContent = 'Hapus';
      hapus.addEventListener('click', function () {
        cart.splice(index, 1);
        renderCart();
      });

      var indikasi = document.createElement('textarea');
      indikasi.className = 'form-control';
      indikasi.rows = 2;
      indikasi.placeholder = 'Indikasi klinis (wajib)';
      indikasi.value = row.indication;
      indikasi.setAttribute('data-cart-field', 'indication');
      beriLabel(indikasi, 'Indikasi klinis ' + row.nama);
      var indikasiErr = document.createElement('p');
      indikasiErr.className = 'pj-field__error';
      indikasiErr.hidden = true;
      indikasi.addEventListener('input', function () {
        row.indication = indikasi.value;
        if (row.indication.trim()) setInlineError(indikasi, indikasiErr, '');
      });

      var spesimen = null;
      var spesimenErr = null;
      if (row.specimen) {
        spesimen = document.createElement('input');
        spesimen.type = 'text';
        spesimen.className = 'form-control';
        spesimen.placeholder = 'Jenis spesimen (wajib)';
        spesimen.value = row.preparation.specimen || '';
        spesimen.setAttribute('data-cart-field', 'specimen');
        if (bedah) spesimen.setAttribute('list', 'poli-spesimen-baku');
        beriLabel(spesimen, 'Jenis spesimen ' + row.nama);
        spesimenErr = document.createElement('p');
        spesimenErr.className = 'pj-field__error';
        spesimenErr.hidden = true;
        spesimen.addEventListener('input', function () {
          row.preparation.specimen = spesimen.value.trim();
          if (row.preparation.specimen) setInlineError(spesimen, spesimenErr, '');
        });
      }

      if (bedah) {
        var head = document.createElement('div');
        head.className = 'pj-cart__head';
        head.appendChild(judul);
        var kontrolKanan = document.createElement('div');
        kontrolKanan.className = 'pj-cart__head-actions';
        kontrolKanan.appendChild(prioritas);
        kontrolKanan.appendChild(hapus);
        head.appendChild(kontrolKanan);
        li.appendChild(head);
        if (brosurUrl && row.estimasi) li.appendChild(barisEstimasi(row.estimasi));

        var fields = document.createElement('div');
        fields.className = 'pj-cart__fields';

        var indBox = document.createElement('div');
        indBox.className = 'pj-cart__field';
        var indLabel = document.createElement('label');
        indLabel.className = 'pj-field__label';
        indLabel.textContent = 'Indikasi klinis (wajib)';
        indikasi.id = 'poli-indikasi-' + index;
        indLabel.setAttribute('for', indikasi.id);
        indBox.appendChild(indLabel);
        indBox.appendChild(indikasi);
        if (indikasiAwal && !row.indication.trim()) {
          var autoBtn = document.createElement('button');
          autoBtn.type = 'button';
          autoBtn.className = 'btn btn-sm btn-outline-secondary mt-1';
          autoBtn.textContent = 'Pakai indikasi kunjungan';
          autoBtn.addEventListener('click', function () {
            row.indication = indikasiAwal;
            indikasi.value = indikasiAwal;
            setInlineError(indikasi, indikasiErr, '');
            autoBtn.remove();
          });
          indBox.appendChild(autoBtn);
        }
        indBox.appendChild(indikasiErr);
        fields.appendChild(indBox);

        if (spesimen) {
          var specBox = document.createElement('div');
          specBox.className = 'pj-cart__field';
          var specLabel = document.createElement('label');
          specLabel.className = 'pj-field__label';
          specLabel.textContent = 'Jenis spesimen (wajib)';
          spesimen.id = 'poli-spesimen-' + index;
          specLabel.setAttribute('for', spesimen.id);
          specBox.appendChild(specLabel);
          specBox.appendChild(spesimen);
          specBox.appendChild(spesimenErr);
          fields.appendChild(specBox);
        }

        if (tanggalRencanaAktif && canOrder) {
          var tglBox = document.createElement('div');
          tglBox.className = 'pj-cart__field';
          var tanggalLabel = document.createElement('label');
          tanggalLabel.className = 'pj-field__label';
          tanggalLabel.textContent = 'Tanggal rencana (kosong = hari ini)';
          var tanggal = document.createElement('input');
          tanggal.type = 'date';
          tanggal.className = 'form-control';
          tanggal.setAttribute('data-poli-tanggal-rencana', '');
          tanggal.name = 'tanggal_rencana';
          tanggal.id = 'poli-tanggal-rencana-' + index;
          tanggalLabel.setAttribute('for', tanggal.id);
          tanggal.min = isoHari(0);
          tanggal.max = isoHari(90);
          tanggal.value = row.tanggal_rencana;
          tanggal.addEventListener('input', function () {
            row.tanggal_rencana = tanggal.value;
          });
          tglBox.appendChild(tanggalLabel);
          tglBox.appendChild(tanggal);
          fields.appendChild(tglBox);
        }
        li.appendChild(fields);
      } else {
        li.appendChild(judul);
        if (brosurUrl && row.estimasi) li.appendChild(barisEstimasi(row.estimasi));
        li.appendChild(indikasi);
        li.appendChild(indikasiErr);
        li.appendChild(prioritas);
        if (spesimen) {
          li.appendChild(spesimen);
          li.appendChild(spesimenErr);
        }
        li.appendChild(hapus);
      }

      row._ui = { indikasi: indikasi, indikasiErr: indikasiErr, spesimen: spesimen, spesimenErr: spesimenErr };
      cartList.appendChild(li);
    });
    cartBox.hidden = cart.length === 0;
    if (cart.length) pemilikTanda.setAttribute('data-poli-unsaved', bedah ? 'Keranjang order' : '1');
    else pemilikTanda.removeAttribute('data-poli-unsaved');
  }

  function validasiKeranjang() {
    var jumlahGalat = 0;
    var fokusPertama = null;
    for (var i = 0; i < cart.length; i += 1) {
      var row = cart[i];
      var ui = row._ui || {};
      if (!row.indication.trim()) {
        jumlahGalat += 1;
        setInlineError(ui.indikasi, ui.indikasiErr, 'Indikasi klinis wajib diisi untuk ' + row.nama + '.');
        if (!fokusPertama) fokusPertama = ui.indikasi;
      } else {
        setInlineError(ui.indikasi, ui.indikasiErr, '');
      }
      if (row.specimen && !row.preparation.specimen) {
        jumlahGalat += 1;
        setInlineError(ui.spesimen, ui.spesimenErr, 'Jenis spesimen wajib diisi untuk ' + row.nama + '.');
        if (!fokusPertama) fokusPertama = ui.spesimen;
      } else if (row.specimen) {
        setInlineError(ui.spesimen, ui.spesimenErr, '');
      }
    }
    if (jumlahGalat > 0) {
      setStatus(orderStatus, 'Lengkapi ' + jumlahGalat + ' kolom wajib yang ditandai merah pada keranjang.', true);
      if (fokusPertama && fokusPertama.focus) fokusPertama.focus();
      return false;
    }
    return true;
  }

  function kirimPayload() {
    var daftar = cart.map(function (row) {
      var entri = {
        item_id: row.item_id,
        prioritas: row.prioritas,
        indication: row.indication.trim(),
        preparation: row.preparation
      };
      if (canOrder && tanggalRencanaAktif && row.tanggal_rencana) entri.tanggal_rencana = row.tanggal_rencana;
      return entri;
    });
    submitButton.disabled = true;
    if (canOrder) {
      setStatus(orderStatus, 'Mengirim order...', false);
      kirimJson(actionUrl, {
        operation: 'order_batch',
        fields: { items: daftar },
        version: currentVersion(),
        request_id: newRequestId()
      });
    } else {
      setStatus(orderStatus, 'Mengirim usulan...', false);
      kirimJson(usulanUrl, { items: daftar });
    }
  }

  function kirimOrder() {
    if (!submitButton || !cart.length) return;
    if (!validasiKeranjang()) return;
    if (canPropose && usulanDialog && usulanRingkas && typeof usulanDialog.showModal === 'function') {
      usulanRingkas.textContent = '';
      cart.forEach(function (row) {
        var li = document.createElement('li');
        var teks = row.nama + ' (' + (row.prioritas === 'CITO' ? 'CITO' : 'Rutin') + ')';
        if (row.specimen && row.preparation.specimen) teks += ' · Spesimen: ' + row.preparation.specimen;
        teks += ' · Indikasi: ' + row.indication.trim();
        if (penjaminLabel) teks += ' · Penjamin: ' + penjaminLabel;
        li.textContent = teks;
        usulanRingkas.appendChild(li);
      });
      usulanDialog.showModal();
      return;
    }
    kirimPayload();
  }

  function kirimJson(url, body) {
    requestJson(url, {
      method: 'POST',
      credentials: 'same-origin',
      headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrfToken() },
      body: JSON.stringify(body)
    }).then(function (data) {
      if (data && data.version !== undefined) {
        root.setAttribute('data-version', String(data.version));
      }
      pemilikTanda.removeAttribute('data-poli-unsaved');
      window.location.reload();
    }).catch(function (error) {
      submitButton.disabled = false;
      setStatus(orderStatus, error.message, true);
    });
  }

  function cetakBrosurKeranjang() {
    var query = cart.map(function (row) { return 'item=' + encodeURIComponent(row.item_id); });
    if (query.length) {
      query.push('draf=1');
      window.open(brosurUrl + '?' + query.join('&'), '_blank', 'noopener');
    }
  }

  function muatCabang() {
    if (!katalogUrl || !kotak.length) return Promise.resolve([]);
    return getKatalog(null).then(function (data) {
      branches = (data.results || []).filter(function (row) {
        return String(row.kode || '').indexOf(prefix) === 0;
      });
      if (!branches.length) {
        setStatus(kotak[0].status, 'Katalog penunjang poli ini belum dimuat.', true);
        return branches;
      }
      tetap.forEach(function (k) { k.muat(k.kategori); });
      return branches;
    }).catch(function (error) {
      setStatus(kotak[0].status, error.message, true);
      return [];
    });
  }

  /* Satu rangkaian dropdown katalog: kategori, kelompok, pemeriksaan. */
  function pasangKatalog(box) {
    var kelompok = box.querySelector('[data-poli-katalog-kelompok]');
    var sub = box.querySelector('[data-poli-katalog-sub]');
    var itemSelect = box.querySelector('[data-poli-katalog-item]');
    var status = box.querySelector('[data-poli-katalog-status]');
    // Poli Bedah: tingkat yang hanya punya satu pilihan dilewati.
    var tingkat = box.querySelector('[data-poli-tingkat]');
    var labelKelompok = kelompok.options[0].textContent;
    var labelSub = sub.options[0].textContent;

    function muatTingkat(select, parentId, label) {
      setStatus(status, 'Memuat pilihan...', false);
      return getKatalog(parentId).then(function (data) {
        fillSelect(select, data.results || [], label);
        setStatus(status, '', false);
        return data.results || [];
      }).catch(function (error) {
        setStatus(status, error.message, true);
        return [];
      });
    }

    function pilihKelompok() {
      resetSelect(sub, labelSub);
      resetSelect(itemSelect, 'Pilih pemeriksaan');
      if (kelompok.value) muatTingkat(sub, kelompok.value, labelSub);
    }

    function kosong() {
      resetSelect(kelompok, labelKelompok);
      resetSelect(sub, labelSub);
      resetSelect(itemSelect, 'Pilih pemeriksaan');
      if (tingkat) tingkat.hidden = false;
      setStatus(status, '', false);
    }

    function muat(kategoriKode) {
      var cabang = branchFor(kategoriKode);
      if (!cabang) {
        setStatus(status, 'Cabang katalog tidak ditemukan.', true);
        return;
      }
      muatTingkat(kelompok, cabang.id, labelKelompok).then(function (rows) {
        if (!tingkat || rows.length !== 1) return;
        kelompok.value = String(rows[0].id);
        tingkat.hidden = true;
        pilihKelompok();
      });
    }

    kelompok.addEventListener('change', pilihKelompok);
    sub.addEventListener('change', function () {
      resetSelect(itemSelect, 'Pilih pemeriksaan');
      if (sub.value) muatTingkat(itemSelect, sub.value, 'Pilih pemeriksaan');
    });
    itemSelect.addEventListener('change', function () {
      var baris = itemSelect._rows || [];
      for (var i = 0; i < baris.length; i += 1) {
        if (String(baris[i].id) === itemSelect.value) {
          addItem(baris[i]);
          break;
        }
      }
      itemSelect.value = '';
    });

    return {
      box: box,
      status: status,
      kategori: box.getAttribute('data-poli-katalog-kategori') || '',
      kosong: kosong,
      muat: muat
    };
  }

  if ((canOrder || canPropose) && kategori && pilihan) {
    kategori.addEventListener('change', function () {
      var nilai = kategori.value;
      pilihan.kosong();
      pilihan.box.hidden = true;
      if (!nilai) return;
      if (nilai === 'EKG' || nilai === 'TTE') {
        var kartu = panel.querySelector('[data-poli-kartu="' + nilai.toLowerCase() + '"]');
        if (kartu) addCard(kartu);
        else setStatus(pilihan.status, 'Item katalog untuk kartu ini belum tersedia.', true);
        return;
      }
      pilihan.box.hidden = false;
      var siap = cabangPromise || Promise.resolve(branches);
      siap.then(function () {
        if (kategori.value === nilai) pilihan.muat(nilai);
      });
    });
  }

  Array.prototype.forEach.call(panel.querySelectorAll('[data-poli-kartu-pilih]'), function (tombol) {
    tombol.addEventListener('click', function () {
      var kartu = tombol.closest('[data-poli-kartu]');
      if (kartu) addCard(kartu);
    });
  });

  Array.prototype.forEach.call(panel.querySelectorAll('[data-poli-bundle]'), function (tombol) {
    tombol.addEventListener('click', function () {
      var daftar = [];
      try { daftar = JSON.parse(tombol.getAttribute('data-bundle-items') || '[]'); } catch (error) { daftar = []; }
      var ditambah = 0;
      daftar.forEach(function (row) {
        if (findCart(Number(row.id))) return;
        addItem({
          id: row.id,
          nama: row.nama,
          estimasi: row.estimasi,
          preparation_schema: row.specimen ? { required: ['specimen'] } : {}
        });
        ditambah += 1;
      });
      setStatus(orderStatus, ditambah + ' pemeriksaan paket ditambahkan ke keranjang.', false);
    });
  });

  if (submitButton) submitButton.addEventListener('click', kirimOrder);
  if (usulanKonfirmasi) usulanKonfirmasi.addEventListener('click', function () {
    if (usulanDialog && usulanDialog.open) usulanDialog.close();
    kirimPayload();
  });
  if (usulanTutup) usulanTutup.addEventListener('click', function () {
    if (usulanDialog && usulanDialog.open) usulanDialog.close();
  });

  if (cariInput && cariHasil && katalogUrl) {
    var cariTimer = null;
    var cariUrutan = 0;
    cariInput.addEventListener('input', function () {
      window.clearTimeout(cariTimer);
      var q = (cariInput.value || '').trim();
      if (q.length < 2) {
        cariUrutan += 1;
        cariHasil.textContent = '';
        cariHasil.hidden = true;
        return;
      }
      cariTimer = window.setTimeout(function () {
        var nomor = ++cariUrutan;
        requestJson(katalogUrl + '?q=' + encodeURIComponent(q), {
          credentials: 'same-origin',
          headers: { Accept: 'application/json' }
        }).then(function (data) {
          if (nomor !== cariUrutan) return;
          cariHasil.textContent = '';
          var rows = data.results || [];
          if (!rows.length) {
            var kosong = document.createElement('li');
            kosong.className = 'pj-field__hint p-2';
            kosong.textContent = 'Tidak ada pemeriksaan yang cocok.';
            cariHasil.appendChild(kosong);
            cariHasil.hidden = false;
            return;
          }
          rows.forEach(function (row) {
            var li = document.createElement('li');
            li.className = 'pj-cari-hasil__item';
            var info = document.createElement('div');
            var nm = document.createElement('strong');
            nm.textContent = row.nama;
            info.appendChild(nm);
            var meta = document.createElement('small');
            meta.className = 'd-block pj-field__hint';
            meta.textContent = (row.kode || '') + (row.path && row.path[0] ? ' · ' + row.path[0].nama : '');
            info.appendChild(meta);
            var btn = document.createElement('button');
            btn.type = 'button';
            btn.className = 'btn btn-sm btn-outline-primary';
            btn.textContent = 'Tambah';
            btn.addEventListener('click', function () {
              addItem(row);
              setStatus(orderStatus, row.nama + ' ditambahkan ke keranjang.', false);
            });
            li.appendChild(info);
            li.appendChild(btn);
            cariHasil.appendChild(li);
          });
          cariHasil.hidden = false;
        }).catch(function () {
          if (nomor !== cariUrutan) return;
          cariHasil.textContent = '';
          cariHasil.hidden = true;
        });
      }, 250);
    });
  }

  var brosurKeranjang = panel.querySelector('[data-poli-brosur-keranjang]');
  if (brosurKeranjang) brosurKeranjang.addEventListener('click', cetakBrosurKeranjang);

  var brosurOrder = panel.querySelector('[data-poli-brosur-order]');
  if (brosurOrder) brosurOrder.addEventListener('submit', function (event) {
    if (!panel.querySelector('input[form="poli-brosur-order"]:checked')) {
      event.preventDefault();
      setStatus(brosurOrder.querySelector('.pj-field__hint'), 'Centang minimal satu pemeriksaan pada tabel.', true);
    }
  });

  cabangPromise = muatCabang();
})();
