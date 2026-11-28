/* Diagram anatomi POLI-JANTUNG (S6-L1-05/S6-L2-03).
 *
 * Menggantikan textarea JSON: penanda ditaruh dengan klik/ketuk atau keyboard,
 * ditampilkan sebagai tombol bernomor, dan disimpan ke satu input tersembunyi
 * dalam bentuk JSON yang sama seperti sebelumnya. Tidak ada pustaka tambahan.
 */
(function () {
  'use strict';

  var root = document.querySelector('[data-poli-anatomy]');
  if (!root) return;

  var input = root.querySelector('[data-poli-marker-input]');
  var raw = root.querySelector('[data-poli-marker-raw]');
  var list = root.querySelector('[data-poli-marker-list]');
  var form = root.querySelector('[data-poli-marker-form]');
  var kindNode = root.querySelector('[data-poli-marker-kind]');
  var labelNode = root.querySelector('[data-poli-marker-label]');
  var zoomBox = root.querySelector('[data-poli-anatomy-zoom]');
  var zoomValue = root.querySelector('[data-poli-zoom-value]');
  var cursorNode = root.querySelector('[data-poli-cursor]');
  var live = root.querySelector('[data-poli-anatomy-live]');
  var readonly = input ? input.disabled : true;
  // Label datang dari server (anatomy_markers) supaya tidak ada daftar kedua.
  var kindLabels = readLabels('data-kind-labels');
  var sideLabels = readLabels('data-side-labels');

  var ZOOMS = [1, 1.5, 2, 3];
  var zoomIndex = 0;
  var pending = null;
  var cursors = {};
  var markers = readMarkers();

  function readLabels(attribute) {
    try {
      return JSON.parse(root.getAttribute(attribute) || '{}');
    } catch (error) {
      return {};
    }
  }

  // null berarti isi input tidak dapat dibaca: daftar dari server dibiarkan.
  function readMarkers() {
    if (!input) return [];
    var text = (input.value || '').trim();
    if (!text) return [];
    try {
      var parsed = JSON.parse(text);
      return Array.isArray(parsed) ? parsed : null;
    } catch (error) {
      return null;
    }
  }

  function kindLabel(code) { return kindLabels[code] || code; }
  function sideLabel(code) { return sideLabels[code] || code; }
  function describe(marker, index) {
    return 'Penanda ' + (index + 1) + ': ' + kindLabel(marker.kind) + ', ' + marker.label;
  }
  function announce(message) { if (live) live.textContent = message; }

  function activeSide() {
    var tab = root.querySelector('[data-poli-anatomy-tab][aria-selected="true"]');
    return tab ? tab.getAttribute('data-poli-anatomy-tab') : 'JANTUNG';
  }

  function activeImage() {
    return root.querySelector('[data-poli-anatomy-image="' + activeSide() + '"]');
  }

  function showCursor(point) {
    if (!cursorNode) return;
    cursorNode.style.left = (point.x * 100) + '%';
    cursorNode.style.top = (point.y * 100) + '%';
    cursorNode.hidden = false;
  }

  function hideCursor() { if (cursorNode) cursorNode.hidden = true; }

  function applyZoom() {
    var scale = ZOOMS[zoomIndex];
    if (zoomBox) zoomBox.style.transform = 'scale(' + scale + ')';
    if (zoomValue) zoomValue.textContent = scale + '×';
  }

  function drawPins() {
    if (!zoomBox || !markers) return;
    Array.prototype.forEach.call(zoomBox.querySelectorAll('[data-poli-pin]'), function (node) {
      node.remove();
    });
    var side = activeSide();
    markers.forEach(function (marker, index) {
      // Penanda tubuh lama (FRONT/BACK) tidak punya tempat di diagram ini:
      // hanya tampil di daftar, tanpa titik.
      if (marker.side !== side) return;
      var pin = document.createElement('button');
      pin.type = 'button';
      pin.setAttribute('data-poli-pin', String(index));
      pin.className = 'pj-anatomy__pin';
      pin.style.left = (Number(marker.x) * 100) + '%';
      pin.style.top = (Number(marker.y) * 100) + '%';
      var dot = document.createElement('span');
      dot.className = 'pj-anatomy__pin-dot';
      dot.textContent = String(index + 1);
      pin.appendChild(dot);
      pin.setAttribute('aria-label', describe(marker, index) +
        (readonly ? '' : '. Pilih untuk menyorot di daftar'));
      if (readonly) {
        pin.disabled = true;
      } else {
        pin.addEventListener('click', function () { selectMarker(index); });
      }
      zoomBox.appendChild(pin);
    });
  }

  function textNode(tag, className, text) {
    var node = document.createElement(tag);
    if (className) node.className = className;
    node.textContent = text;
    return node;
  }

  function renderList() {
    if (!list || !markers) return;
    list.textContent = '';
    if (!markers.length) {
      var empty = textNode('li', '', 'Belum ada penanda.');
      empty.setAttribute('data-poli-marker-empty', '');
      list.appendChild(empty);
      return;
    }
    markers.forEach(function (marker, index) {
      var row = document.createElement('li');
      row.setAttribute('data-poli-marker-row', '');
      row.tabIndex = -1;
      row.appendChild(textNode('span', 'pj-badge pj-badge--neutral pj-mono', String(index + 1)));
      row.appendChild(textNode('span', 'pj-badge pj-badge--neutral', kindLabel(marker.kind)));
      var label = textNode('span', '', marker.label);
      label.setAttribute('data-poli-marker-text', '');
      row.appendChild(label);
      row.appendChild(textNode('small', 'pj-field__hint', sideLabel(marker.side)));
      if (!readonly) {
        var remove = textNode('button', '', 'Hapus');
        remove.type = 'button';
        remove.setAttribute('data-poli-marker-remove', '');
        remove.setAttribute('aria-label', 'Hapus penanda ' + (index + 1) + ': ' + marker.label);
        remove.addEventListener('click', function () { removeMarker(index); });
        row.appendChild(remove);
      }
      list.appendChild(row);
    });
  }

  // Mengaktifkan titik tidak pernah menghapus: barisnya disorot dan difokuskan,
  // penghapusan hanya lewat tombol Hapus yang bertuliskan demikian.
  function selectMarker(index) {
    var rows = list.querySelectorAll('[data-poli-marker-row]');
    Array.prototype.forEach.call(rows, function (row, position) {
      if (position === index) row.setAttribute('aria-current', 'true');
      else row.removeAttribute('aria-current');
    });
    if (rows[index]) rows[index].focus();
    announce(describe(markers[index], index) + ' dipilih. Tombol Hapus ada di barisnya.');
  }

  function syncOutput() {
    var text = markers.length ? JSON.stringify(markers) : '';
    if (raw) raw.value = text;
    if (input) {
      input.value = text;
      // Memberi tahu formulir bahwa ada perubahan yang belum disimpan.
      input.dispatchEvent(new Event('input', { bubbles: true }));
    }
    renderList();
    drawPins();
  }

  function removeMarker(index) {
    var removed = markers[index];
    markers.splice(index, 1);
    syncOutput();
    announce(describe(removed, index) + ' dihapus. Simpan langkah agar penghapusan tersimpan.');
    var buttons = list.querySelectorAll('[data-poli-marker-remove]');
    var next = buttons[Math.min(index, buttons.length - 1)] || activeImage();
    if (next) next.focus();
  }

  function openForm(side, x, y) {
    pending = { side: side, x: x, y: y };
    showCursor(pending);
    if (form) {
      form.hidden = false;
      if (labelNode) {
        labelNode.value = '';
        labelNode.focus();
      }
    }
  }

  function closeForm() {
    pending = null;
    if (labelNode) labelNode.value = '';
    if (form) form.hidden = true;
    hideCursor();
  }

  function addMarker() {
    if (!pending || !markers) return;
    var label = (labelNode && labelNode.value || '').trim();
    if (!label) {
      announce('Isi label penanda lebih dulu.');
      if (labelNode) labelNode.focus();
      return;
    }
    markers.push({
      side: pending.side,
      x: Number(pending.x.toFixed(4)),
      y: Number(pending.y.toFixed(4)),
      kind: (kindNode && kindNode.value) || 'LAINNYA',
      label: label
    });
    var index = markers.length - 1;
    closeForm();
    syncOutput();
    announce(describe(markers[index], index) + ' ditambahkan.');
    var image = activeImage();
    if (image) image.focus();
  }

  function placeFromEvent(image, clientX, clientY) {
    if (readonly) return;
    var box = image.getBoundingClientRect();
    if (!box.width || !box.height) return;
    var x = (clientX - box.left) / box.width;
    var y = (clientY - box.top) / box.height;
    if (x < 0 || x > 1 || y < 0 || y > 1) return;
    openForm(image.getAttribute('data-poli-anatomy-image'), x, y);
  }

  Array.prototype.forEach.call(root.querySelectorAll('[data-poli-anatomy-image]'), function (image) {
    image.style.cursor = readonly ? 'default' : 'crosshair';
    if (readonly) return;
    var side = image.getAttribute('data-poli-anatomy-image');
    cursors[side] = { x: 0.5, y: 0.5 };
    image.addEventListener('click', function (event) {
      placeFromEvent(image, event.clientX, event.clientY);
    });
    image.addEventListener('focus', function () {
      // Kursor silang hanya untuk keyboard; klik mouse menaruh titik langsung.
      if (image.matches(':focus-visible')) showCursor(cursors[side]);
    });
    image.addEventListener('blur', function () {
      if (!pending) hideCursor();
    });
    image.addEventListener('keydown', function (event) {
      var point = cursors[side];
      if (event.key === 'ArrowLeft') point.x = Math.max(0, point.x - 0.02);
      else if (event.key === 'ArrowRight') point.x = Math.min(1, point.x + 0.02);
      else if (event.key === 'ArrowUp') point.y = Math.max(0, point.y - 0.02);
      else if (event.key === 'ArrowDown') point.y = Math.min(1, point.y + 0.02);
      else if (event.key === 'Enter' || event.key === ' ') {
        event.preventDefault();
        openForm(side, point.x, point.y);
        return;
      } else {
        return;
      }
      event.preventDefault();
      showCursor(point);
      announce('Kursor ' + Math.round(point.x * 100) + '% mendatar, ' +
        Math.round(point.y * 100) + '% tegak.');
    });
  });

  Array.prototype.forEach.call(root.querySelectorAll('[data-poli-anatomy-tab]'), function (tab) {
    tab.addEventListener('click', function () {
      var side = tab.getAttribute('data-poli-anatomy-tab');
      Array.prototype.forEach.call(root.querySelectorAll('[data-poli-anatomy-tab]'), function (other) {
        other.setAttribute('aria-selected', String(other === tab));
      });
      Array.prototype.forEach.call(root.querySelectorAll('[data-poli-anatomy-image]'), function (image) {
        image.hidden = image.getAttribute('data-poli-anatomy-image') !== side;
      });
      closeForm();
      drawPins();
    });
  });

  Array.prototype.forEach.call(root.querySelectorAll('[data-poli-zoom]'), function (button) {
    button.addEventListener('click', function () {
      var action = button.getAttribute('data-poli-zoom');
      if (action === 'in') zoomIndex = Math.min(ZOOMS.length - 1, zoomIndex + 1);
      else if (action === 'out') zoomIndex = Math.max(0, zoomIndex - 1);
      else zoomIndex = 0;
      applyZoom();
    });
  });

  if (form) {
    var save = root.querySelector('[data-poli-marker-save]');
    var cancel = root.querySelector('[data-poli-marker-cancel]');
    if (save) save.addEventListener('click', addMarker);
    if (cancel) {
      cancel.addEventListener('click', function () {
        closeForm();
        var image = activeImage();
        if (image) image.focus();
      });
    }
    // Formulir penanda berada di dalam formulir langkah: Enter harus menambah
    // penanda, bukan menyimpan seluruh langkah dan membuang penanda ini.
    form.addEventListener('keydown', function (event) {
      if (event.key === 'Enter' && event.target.tagName !== 'BUTTON') {
        event.preventDefault();
        if (!event.isComposing) addMarker();
      } else if (event.key === 'Escape') {
        event.preventDefault();
        closeForm();
        var image = activeImage();
        if (image) image.focus();
      }
    });
  }

  if (raw) {
    raw.addEventListener('change', function () {
      var text = (raw.value || '').trim();
      if (!text) { markers = []; syncOutput(); return; }
      try {
        var parsed = JSON.parse(text);
        if (Array.isArray(parsed)) {
          markers = parsed;
          syncOutput();
        }
      } catch (error) {
        /* JSON tidak sah: biarkan teks apa adanya, server yang menolak. */
      }
    });
  }

  applyZoom();
  // Baris dari server dirender ulang supaya tombol Hapus punya perilaku.
  renderList();
  drawPins();
})();
