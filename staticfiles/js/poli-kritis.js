/* Badge nilai kritis (Task 13): periksa tiap 30 detik, tanpa pustaka. */
(function () {
  'use strict';

  var INTERVAL_MS = 30000;
  var root = document.querySelector('[data-kritis-root]');
  if (!root) { return; }

  var url = root.getAttribute('data-kritis-url');
  var toggle = root.querySelector('[data-kritis-toggle]');
  var list = root.querySelector('[data-kritis-list]');
  var countEl = root.querySelector('[data-kritis-count]');
  var tokenInput = root.querySelector('input[name="csrfmiddlewaretoken"]');
  var sedangMuat = false;

  function csrfToken() {
    return tokenInput && tokenInput.value ? tokenInput.value : '';
  }

  function buat(tag, kelas, teks) {
    var node = document.createElement(tag);
    if (kelas) { node.className = kelas; }
    if (teks !== undefined && teks !== null) { node.textContent = teks; }
    return node;
  }

  function setBuka(buka) {
    if (!toggle || !list) { return; }
    toggle.setAttribute('aria-expanded', buka ? 'true' : 'false');
    if (buka) {
      list.removeAttribute('hidden');
    } else {
      list.setAttribute('hidden', 'hidden');
    }
  }

  function kirimAkui(akuiUrl, tombol) {
    if (!akuiUrl || !tombol) { return; }
    tombol.disabled = true;
    fetch(akuiUrl, {
      method: 'POST',
      credentials: 'same-origin',
      headers: { 'Accept': 'application/json', 'X-CSRFToken': csrfToken() }
    }).then(function (resp) {
      if (!resp.ok) { tombol.disabled = false; return; }
      return muat();
    }).catch(function () {
      tombol.disabled = false;
    });
  }

  function barisItem(item) {
    var li = buat('li', 'pj-kritis__item');
    li.appendChild(buat('p', 'pj-kritis__line',
      (item.pasien || '') + ' (' + (item.no_rm || '') + ')'));
    li.appendChild(buat('p', 'pj-kritis__line', item.pemeriksaan || ''));
    if (item.eskalasi) {
      li.appendChild(buat('p', 'pj-kritis__catatan', 'Eskalasi: belum ada konfirmasi read-back lebih dari ' +
        item.menit_eskalasi + ' menit.'));
    }
    if (item.catatan) {
      li.appendChild(buat('p', 'pj-kritis__catatan', item.catatan));
    }
    var aksi = buat('div', 'pj-kritis__aksi');
    if (item.kunjungan_url) {
      var tautan = buat('a', 'pj-kritis__tautan', 'Buka kunjungan');
      tautan.href = item.kunjungan_url;
      aksi.appendChild(tautan);
    }
    var tombol = buat('button', 'pj-kritis__akui', 'Saya sudah menerima');
    tombol.type = 'button';
    tombol.addEventListener('click', function () {
      kirimAkui(item.akui_url, tombol);
    });
    aksi.appendChild(tombol);
    li.appendChild(aksi);
    return li;
  }

  function muat() {
    if (sedangMuat || !url) { return Promise.resolve(); }
    sedangMuat = true;
    return fetch(url, {
      credentials: 'same-origin',
      headers: { 'Accept': 'application/json' }
    }).then(function (resp) {
      if (!resp.ok) { return null; }
      return resp.json();
    }).then(function (data) {
      if (!data) { return; }
      var jumlah = data.count || 0;
      if (countEl) { countEl.textContent = String(jumlah); }
      if (!jumlah) {
        root.hidden = true;
        setBuka(false);
        if (list) { list.textContent = ''; }
        return;
      }
      if (list) {
        list.textContent = '';
        (data.items || []).forEach(function (item) {
          list.appendChild(barisItem(item));
        });
      }
      root.hidden = false;
    }).catch(function () {
      /* Jaringan gagal: badge dibiarkan apa adanya, tanpa log berulang. */
    }).then(function () {
      sedangMuat = false;
    });
  }

  if (toggle) {
    toggle.addEventListener('click', function () {
      setBuka(toggle.getAttribute('aria-expanded') !== 'true');
    });
  }

  function berkala() {
    if (document.hidden) { return; }
    muat();
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', muat);
  } else {
    muat();
  }
  setInterval(berkala, INTERVAL_MS);
})();
