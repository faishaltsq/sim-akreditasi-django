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
  var stage = root.querySelector('[data-poli-anatomy-stage]');
  var zoomBox = root.querySelector('[data-poli-anatomy-zoom]');
  var zoomValue = root.querySelector('[data-poli-zoom-value]');
  var readonly = input ? input.disabled : true;

  var ZOOMS = [1, 1.5, 2, 3];
  var zoomIndex = 0;
  var pending = null;
  var markers = readMarkers();

  function readMarkers() {
    if (!input) return [];
    var text = (input.value || '').trim();
    if (!text) return [];
    try {
      var parsed = JSON.parse(text);
      return Array.isArray(parsed) ? parsed : [];
    } catch (error) {
      return [];
    }
  }

  function activeImage() {
    var tab = root.querySelector('[data-poli-anatomy-tab][aria-selected="true"]');
    var side = tab ? tab.getAttribute('data-poli-anatomy-tab') : 'JANTUNG';
    return root.querySelector('[data-poli-anatomy-image="' + side + '"]');
  }

  function applyZoom() {
    var scale = ZOOMS[zoomIndex];
    if (zoomBox) zoomBox.style.transform = 'scale(' + scale + ')';
    if (zoomValue) zoomValue.textContent = scale + '×';
  }

  function sideForRender(marker) {
    return marker.side === 'FRONT' || marker.side === 'BACK' ? 'JANTUNG' : marker.side;
  }

  function drawPins() {
    if (!zoomBox) return;
    Array.prototype.forEach.call(zoomBox.querySelectorAll('[data-poli-pin]'), function (node) {
      node.remove();
    });
    var image = activeImage();
    if (!image) return;
    var side = image.getAttribute('data-poli-anatomy-image');
    markers.forEach(function (marker, index) {
      if (sideForRender(marker) !== side) return;
      var pin = document.createElement('button');
      pin.type = 'button';
      pin.setAttribute('data-poli-pin', String(index));
      pin.className = 'pj-anatomy__pin';
      pin.style.left = (Number(marker.x) * 100) + '%';
      pin.style.top = (Number(marker.y) * 100) + '%';
      pin.textContent = String(index + 1);
      pin.setAttribute('aria-label', 'Penanda ' + (index + 1) + ': ' + marker.kind + ', ' + marker.label);
      if (!readonly) {
        pin.addEventListener('click', function () {
          removeMarker(index);
        });
      } else {
        pin.disabled = true;
      }
      zoomBox.appendChild(pin);
    });
  }

  function syncOutput() {
    var text = markers.length ? JSON.stringify(markers) : '';
    if (input) input.value = text;
    if (raw) raw.value = text;
    if (!list) return;
    list.innerHTML = '';
    if (!markers.length) {
      var empty = document.createElement('li');
      empty.setAttribute('data-poli-marker-empty', '');
      empty.textContent = 'Belum ada penanda.';
      list.appendChild(empty);
      return;
    }
    markers.forEach(function (marker, index) {
      var row = document.createElement('li');
      row.setAttribute('data-poli-marker-row', '');
      var badge = document.createElement('span');
      badge.className = 'pj-badge pj-badge--neutral';
      badge.textContent = marker.kind;
      var text = document.createElement('span');
      text.setAttribute('data-poli-marker-text', '');
      text.textContent = marker.label;
      var side = document.createElement('small');
      side.className = 'pj-field__hint';
      side.textContent = marker.side +
        (marker.side === 'FRONT' || marker.side === 'BACK' ? ' (diagram tubuh lama)' : '');
      row.appendChild(badge);
      row.appendChild(text);
      row.appendChild(side);
      if (!readonly) {
        var remove = document.createElement('button');
        remove.type = 'button';
        remove.setAttribute('data-poli-marker-remove', '');
        remove.setAttribute('aria-label', 'Hapus penanda ' + marker.label);
        remove.textContent = 'Hapus';
        remove.addEventListener('click', function () { removeMarker(index); });
        row.appendChild(remove);
      }
      list.appendChild(row);
    });
  }

  function removeMarker(index) {
    markers.splice(index, 1);
    syncOutput();
    drawPins();
  }

  function openForm(side, x, y) {
    pending = { side: side, x: x, y: y };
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
    if (form) form.hidden = true;
  }

  function addMarker() {
    if (!pending) return;
    var label = (labelNode && labelNode.value || '').trim();
    if (!label) {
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
    syncOutput();
    drawPins();
    closeForm();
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
    image.addEventListener('click', function (event) {
      placeFromEvent(image, event.clientX, event.clientY);
    });
    image.addEventListener('keydown', function (event) {
      var side = image.getAttribute('data-poli-anatomy-image');
      var cursor = image.__poliCursor || { x: 0.5, y: 0.5 };
      if (event.key === 'ArrowLeft') cursor.x = Math.max(0, cursor.x - 0.02);
      else if (event.key === 'ArrowRight') cursor.x = Math.min(1, cursor.x + 0.02);
      else if (event.key === 'ArrowUp') cursor.y = Math.max(0, cursor.y - 0.02);
      else if (event.key === 'ArrowDown') cursor.y = Math.min(1, cursor.y + 0.02);
      else if (event.key === 'Enter' || event.key === ' ') {
        event.preventDefault();
        openForm(side, cursor.x, cursor.y);
        image.__poliCursor = cursor;
        return;
      } else {
        return;
      }
      event.preventDefault();
      image.__poliCursor = cursor;
      var preview = root.querySelector('[data-poli-cursor]');
      if (preview) {
        preview.style.left = (cursor.x * 100) + '%';
        preview.style.top = (cursor.y * 100) + '%';
      }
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
    if (cancel) cancel.addEventListener('click', closeForm);
  }

  if (raw) {
    raw.addEventListener('change', function () {
      var text = (raw.value || '').trim();
      if (!text) { markers = []; syncOutput(); drawPins(); return; }
      try {
        var parsed = JSON.parse(text);
        if (Array.isArray(parsed)) {
          markers = parsed;
          syncOutput();
          drawPins();
        }
      } catch (error) {
        /* JSON tidak sah: biarkan teks apa adanya, server yang menolak. */
      }
    });
  }

  applyZoom();
  drawPins();
  if (readonly && form) form.hidden = true;
})();
