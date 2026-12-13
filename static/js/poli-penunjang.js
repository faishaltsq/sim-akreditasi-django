(function () {
  'use strict';

  var root = document.querySelector('[data-poli-root]');
  var panel = document.querySelector('[data-poli-layer-penunjang]');
  if (!root || !panel) return;

  var katalogUrl = panel.getAttribute('data-poli-katalog-url') || '';
  var actionUrl = panel.getAttribute('data-action-url') || root.getAttribute('data-action-url') || '';
  var canOrder = panel.getAttribute('data-poli-can-order') === '1';
  var prefix = panel.getAttribute('data-poli-prefix') || 'kardio-';
  // Task 7.3: tanggal rencana (order pra-kontrol) hanya untuk Poli Bedah.
  var tanggalRencanaAktif = panel.getAttribute('data-poli-tanggal-rencana-aktif') === '1';

  var kategori = panel.querySelector('[data-poli-kategori]');
  var katalogBox = panel.querySelector('[data-poli-katalog]');
  var kelompok = panel.querySelector('[data-poli-katalog-kelompok]');
  var sub = panel.querySelector('[data-poli-katalog-sub]');
  var itemSelect = panel.querySelector('[data-poli-katalog-item]');
  var katalogStatus = panel.querySelector('[data-poli-katalog-status]');
  var cartBox = panel.querySelector('[data-poli-cart]');
  var cartList = panel.querySelector('[data-poli-cart-list]');
  var submitButton = panel.querySelector('[data-poli-order-submit]');
  var orderStatus = panel.querySelector('[data-poli-order-status]');

  var branches = [];
  var cart = [];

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
      setStatus(katalogStatus, 'Pemeriksaan sudah ada di keranjang.', true);
      return;
    }
    cart.push({
      item_id: itemId,
      nama: row.nama || 'Pemeriksaan',
      prioritas: 'RUTIN',
      indication: '',
      tanggal_rencana: '',
      preparation: {},
      specimen: needsSpecimen(row)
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
    if (katalogBox) katalogBox.hidden = true;
  }

  function isoHari(tambah) {
    var d = new Date();
    d.setDate(d.getDate() + tambah);
    var bulan = String(d.getMonth() + 1).padStart(2, '0');
    var hari = String(d.getDate()).padStart(2, '0');
    return d.getFullYear() + '-' + bulan + '-' + hari;
  }

  function renderCart() {
    if (!cartList || !cartBox) return;
    cartList.innerHTML = '';
    cart.forEach(function (row, index) {
      var li = document.createElement('li');
      li.className = 'pj-cart__row';

      var judul = document.createElement('p');
      judul.className = 'pj-cart__nama';
      judul.textContent = row.nama;
      li.appendChild(judul);

      var indikasi = document.createElement('textarea');
      indikasi.className = 'form-control';
      indikasi.rows = 2;
      indikasi.placeholder = 'Indikasi klinis (wajib)';
      indikasi.value = row.indication;
      indikasi.addEventListener('input', function () {
        row.indication = indikasi.value;
      });
      li.appendChild(indikasi);

      var prioritas = document.createElement('select');
      prioritas.className = 'form-select';
      [['RUTIN', 'Rutin'], ['CITO', 'CITO']].forEach(function (pasangan) {
        var option = document.createElement('option');
        option.value = pasangan[0];
        option.textContent = pasangan[1];
        prioritas.appendChild(option);
      });
      prioritas.value = row.prioritas;
      prioritas.addEventListener('change', function () {
        row.prioritas = prioritas.value;
      });
      li.appendChild(prioritas);

      if (row.specimen) {
        var spesimen = document.createElement('input');
        spesimen.type = 'text';
        spesimen.className = 'form-control';
        spesimen.placeholder = 'Jenis spesimen (wajib)';
        spesimen.value = row.preparation.specimen || '';
        spesimen.addEventListener('input', function () {
          row.preparation.specimen = spesimen.value.trim();
        });
        li.appendChild(spesimen);
      }

      if (tanggalRencanaAktif) {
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
        li.appendChild(tanggalLabel);
        li.appendChild(tanggal);
      }

      var hapus = document.createElement('button');
      hapus.type = 'button';
      hapus.className = 'btn btn-outline-secondary';
      hapus.textContent = 'Hapus';
      hapus.addEventListener('click', function () {
        cart.splice(index, 1);
        renderCart();
      });
      li.appendChild(hapus);

      cartList.appendChild(li);
    });
    cartBox.hidden = cart.length === 0;
    if (cart.length) root.setAttribute('data-poli-unsaved', '1');
    else root.removeAttribute('data-poli-unsaved');
  }

  function kirimOrder() {
    if (!submitButton || !cart.length) return;
    for (var i = 0; i < cart.length; i += 1) {
      if (!cart[i].indication.trim()) {
        setStatus(orderStatus, 'Indikasi klinis wajib diisi untuk setiap pemeriksaan.', true);
        return;
      }
      if (cart[i].specimen && !cart[i].preparation.specimen) {
        setStatus(orderStatus, 'Jenis spesimen wajib diisi untuk pemeriksaan laboratorium.', true);
        return;
      }
    }
    var body = {
      operation: 'order_batch',
      fields: {
        items: cart.map(function (row) {
          var entri = {
            item_id: row.item_id,
            prioritas: row.prioritas,
            indication: row.indication.trim(),
            preparation: row.preparation
          };
          if (tanggalRencanaAktif && row.tanggal_rencana) entri.tanggal_rencana = row.tanggal_rencana;
          return entri;
        })
      },
      version: currentVersion(),
      request_id: newRequestId()
    };
    submitButton.disabled = true;
    setStatus(orderStatus, 'Mengirim order...', false);
    requestJson(actionUrl, {
      method: 'POST',
      credentials: 'same-origin',
      headers: { 'Content-Type': 'application/json', 'X-CSRFToken': csrfToken() },
      body: JSON.stringify(body)
    }).then(function (data) {
      if (data && data.version !== undefined) {
        root.setAttribute('data-version', String(data.version));
      }
      root.removeAttribute('data-poli-unsaved');
      window.location.reload();
    }).catch(function (error) {
      submitButton.disabled = false;
      setStatus(orderStatus, error.message, true);
    });
  }

  function muatCabang() {
    if (!katalogUrl || !kategori) return;
    getKatalog(null).then(function (data) {
      branches = (data.results || []).filter(function (row) {
        return String(row.kode || '').indexOf(prefix) === 0;
      });
      if (!branches.length) {
        setStatus(katalogStatus, 'Katalog penunjang poli ini belum dimuat.', true);
      }
    }).catch(function (error) {
      setStatus(katalogStatus, error.message, true);
    });
  }

  function muatTingkat(select, parentId, label) {
    if (!select) return;
    setStatus(katalogStatus, 'Memuat pilihan...', false);
    getKatalog(parentId).then(function (data) {
      fillSelect(select, data.results || [], label);
      setStatus(katalogStatus, '', false);
    }).catch(function (error) {
      setStatus(katalogStatus, error.message, true);
    });
  }

  if (canOrder && kategori) {
    kategori.addEventListener('change', function () {
      var nilai = kategori.value;
      resetSelect(kelompok, 'Pilih kelompok');
      resetSelect(sub, 'Pilih subkelompok');
      resetSelect(itemSelect, 'Pilih pemeriksaan');
      if (katalogBox) katalogBox.hidden = true;
      setStatus(katalogStatus, '', false);
      if (!nilai) return;
      if (nilai === 'EKG' || nilai === 'TTE') {
        var kartu = panel.querySelector('[data-poli-kartu="' + nilai.toLowerCase() + '"]');
        if (kartu) addCard(kartu);
        else setStatus(katalogStatus, 'Item katalog untuk kartu ini belum tersedia.', true);
        return;
      }
      var cabang = branchFor(nilai);
      if (!cabang) {
        setStatus(katalogStatus, 'Cabang katalog tidak ditemukan.', true);
        return;
      }
      if (katalogBox) katalogBox.hidden = false;
      muatTingkat(kelompok, cabang.id, 'Pilih kelompok');
    });

    kelompok.addEventListener('change', function () {
      resetSelect(sub, 'Pilih subkelompok');
      resetSelect(itemSelect, 'Pilih pemeriksaan');
      if (kelompok.value) muatTingkat(sub, kelompok.value, 'Pilih subkelompok');
    });

    sub.addEventListener('change', function () {
      resetSelect(itemSelect, 'Pilih pemeriksaan');
      if (sub.value) muatTingkat(itemSelect, sub.value, 'Pilih pemeriksaan');
    });

    itemSelect.addEventListener('change', function () {
      var baris = itemSelect._rows || [];
      var dipilih = itemSelect.value;
      for (var i = 0; i < baris.length; i += 1) {
        if (String(baris[i].id) === dipilih) {
          addItem(baris[i]);
          break;
        }
      }
      itemSelect.value = '';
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
          preparation_schema: row.specimen ? { required: ['specimen'] } : {}
        });
        ditambah += 1;
      });
      setStatus(orderStatus, ditambah + ' pemeriksaan paket ditambahkan ke keranjang.', false);
    });
  });

  if (submitButton) submitButton.addEventListener('click', kirimOrder);

  muatCabang();
})();
