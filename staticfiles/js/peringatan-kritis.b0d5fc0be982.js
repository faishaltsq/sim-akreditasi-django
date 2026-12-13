/* Lencana eskalasi nilai kritis di topbar (Task 6.1): periksa tiap 30 detik. */
(function () {
  'use strict';

  var INTERVAL_MS = 30000;
  var root = document.querySelector('[data-peringatan-root]');
  if (!root) { return; }
  var url = root.getAttribute('data-peringatan-url');
  var countEl = root.querySelector('[data-peringatan-count]');

  function muat() {
    return fetch(url, {
      credentials: 'same-origin',
      headers: { 'Accept': 'application/json' }
    }).then(function (resp) {
      return resp.ok ? resp.json() : null;
    }).then(function (data) {
      if (data && countEl) { countEl.textContent = String(data.jumlah || 0); }
    }).catch(function () {
      /* Jaringan gagal: biarkan angka terakhir, tanpa log berulang. */
    });
  }

  muat();
  setInterval(function () {
    if (!document.hidden) { muat(); }
  }, INTERVAL_MS);
})();
