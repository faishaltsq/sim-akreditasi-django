/* Simpan draft & aksi asesmen POLI-JANTUNG (F1.7).
 * Versi optimistik: setiap POST membawa versi yang dirender server; balasan
 * 409 berarti draft sudah bergerak dan pengguna harus memuat ulang.
 */
(function () {
  'use strict';

  var root = document.querySelector('[data-poli-root]');
  if (!root) return;

  var step = root.getAttribute('data-step');
  var draftUrl = root.getAttribute('data-draft-url');
  var actionUrl = root.getAttribute('data-action-url');

  // Django mengirim csrftoken sebagai cookie HttpOnly (CSRF_COOKIE_HTTPONLY=True),
  // jadi document.cookie tidak pernah memuatnya: token dibaca dari input
  // tersembunyi yang dirender tag csrf_token di formulir.
  // Perubahan isian langkah yang belum tersimpan. Hitungan, bukan boolean:
  // isian yang diubah saat simpan masih berjalan tetap dianggap belum tersimpan.
  // Diagnosis, resep, dan CPPT punya alur simpan sendiri; bagiannya menandai
  // diri dengan data-poli-unsaved.
  var changes = 0;
  var savedChanges = 0;

  function pendingMarker() {
    var box = root.querySelector('[data-poli-marker-form]');
    var label = box && box.querySelector('[data-poli-marker-label]');
    return Boolean(label && !box.hidden && label.value.trim());
  }

  function isDirty() { return changes !== savedChanges || pendingMarker(); }

  function unsavedSections() {
    return Array.prototype.map.call(root.querySelectorAll('[data-poli-unsaved]'), function (node) {
      return node.getAttribute('data-poli-unsaved');
    });
  }

  // Versi draft dipakai bersama oleh skrip resep dan CPPT: sumbernya atribut
  // data-version, bukan salinan di tiap berkas, supaya tidak saling basi.
  function currentVersion() { return Number(root.getAttribute('data-version') || 0); }

  function csrfToken() {
    var input = document.querySelector('input[name="csrfmiddlewaretoken"]');
    return input ? input.value : '';
  }

  function statusNode(node) {
    return node || root.querySelector('[data-poli-status]');
  }

  function setStatus(node, message, isError) {
    var target = statusNode(node);
    if (!target) return;
    target.textContent = message;
    // Warna status dari token CSS, bukan hex: tema tunggal DESIGN.md.
    target.style.color = isError ? 'var(--danger)' : 'var(--success)';
  }

  function applyVersion(next) {
    var val = String(Number(next));
    root.setAttribute('data-version', val);
    Array.prototype.forEach.call(root.querySelectorAll('[data-poli-version]'), function (badge) {
      badge.textContent = val;
    });
  }

  function post(url, body) {
    return fetch(url, {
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

  function newRequestId() {
    if (window.crypto && window.crypto.randomUUID) return window.crypto.randomUUID();
    return 'xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx'.replace(/[xy]/g, function (c) {
      var r = (Math.random() * 16) | 0;
      var v = c === 'x' ? r : (r & 0x3) | 0x8;
      return v.toString(16);
    });
  }

  function assign(payload, name, value) {
    // ``fisik_kardio.murmur_derajat`` → payload.fisik_kardio.murmur_derajat;
    // layanan menyatukan dict ini kembali sebelum validasi.
    var parts = name.split('.');
    var target = payload;
    for (var i = 0; i < parts.length - 1; i += 1) {
      if (!target[parts[i]] || typeof target[parts[i]] !== 'object') target[parts[i]] = {};
      target = target[parts[i]];
    }
    target[parts[parts.length - 1]] = value;
  }

  function collectFields(form) {
    var payload = {};
    var checked = {};
    Array.prototype.forEach.call(form.querySelectorAll('[name]'), function (field) {
      if (field.disabled) return;
      // Token CSRF bukan isian langkah: mengirimnya membuat server menolak
      // seluruh payload sebagai field asing.
      if (field.name === 'csrfmiddlewaretoken') return;
      if (field.type === 'checkbox') {
        // Multi-select: satu kunci berisi daftar nilai yang dicentang. Daftar
        // kosong tetap dikirim, supaya melepas semua centang tersimpan.
        if (!checked[field.name]) { checked[field.name] = []; assign(payload, field.name, checked[field.name]); }
        if (field.checked) checked[field.name].push(field.value);
        return;
      }
      if (field.hasAttribute('data-poli-json')) {
        var raw = field.value.trim();
        if (!raw) { assign(payload, field.name, []); return; }
        try {
          assign(payload, field.name, JSON.parse(raw));
        } catch (error) {
          assign(payload, field.name, raw);
        }
        return;
      }
      if (field.type === 'number') {
        assign(payload, field.name, field.value === '' ? null : Number(field.value));
      } else {
        assign(payload, field.name, field.value);
      }
    });
    return payload;
  }

  // Galat server menyebut nama field; pengguna membaca labelnya di layar.
  function fieldLabel(name) {
    var control = root.querySelector('[name="' + name + '"], #poli-field-' + name);
    var box = control && control.closest('.pj-field');
    return box ? labelText(box) : '';
  }

  // Mode tampilan Lapis (kumulatif). Setiap bagian bertanda data-poli-layer
  // dilipat (tidak dibuang) bila nomornya di atas mode, di dalam maupun di luar
  // formulir. Isian yang dilipat diringkas dari kontrol di layar, sehingga
  // ringkasan tidak pernah basi. Pilihan ditulis ke URL dan ke setiap tautan.
  var layerToggle = root.querySelector('[data-poli-layer-toggle]');

  function labelText(box) {
    var label = box.querySelector(':scope > label, :scope > fieldset > legend');
    return label ? label.textContent.trim() : '';
  }

  function controlText(box) {
    var control = box.querySelector(
      ':scope > select, :scope > textarea, :scope > input:not([type="hidden"]):not([type="checkbox"])');
    if (!control || control.value.trim() === '') return '';
    if (control.tagName === 'SELECT') return control.options[control.selectedIndex].text.trim();
    if (control.type === 'number') return control.value.replace('.', ',');
    return control.value.trim();
  }

  function fieldSummary(box) {
    var multi = box.querySelector(':scope > fieldset.pj-multi');
    if (!multi) return controlText(box);
    var children = multi.querySelectorAll(':scope > .pj-field');
    if (children.length) {
      return Array.prototype.map.call(children, function (child) {
        var text = child.hidden ? '' : controlText(child);
        return text ? labelText(child) + ': ' + text : '';
      }).filter(Boolean).join('; ');
    }
    return Array.prototype.map.call(multi.querySelectorAll('input[type="checkbox"]:checked'), function (check) {
      return check.parentNode.textContent.trim();
    }).join(', ');
  }

  function modeLabel(mode) {
    var button = layerToggle.querySelector('[data-poli-layer-mode="' + mode + '"]');
    return button ? button.textContent.trim() : '';
  }

  // Mengembalikan true bila ada isian lapis ``nomor`` yang diringkas.
  function renderLayerRead(read, nomor) {
    var list = read.querySelector('dl');
    list.textContent = '';
    var boxes = root.querySelectorAll('fieldset[data-poli-layer="' + nomor + '"] > .pj-grid > .pj-field');
    Array.prototype.forEach.call(boxes, function (box) {
      var text = fieldSummary(box);
      if (!text) return;
      var term = document.createElement('dt');
      term.textContent = labelText(box);
      var detail = document.createElement('dd');
      detail.textContent = text;
      list.appendChild(term);
      list.appendChild(detail);
    });
    var hint = read.querySelector('[data-poli-layer' + nomor + '-hint]');
    if (hint) {
      hint.textContent = (isDirty() ? 'Ada perubahan yang belum disimpan. ' : '') +
        'Pilih "' + modeLabel(nomor === 2 ? 'L12' : 'L123') + '" untuk menyunting isian ini.';
    }
    return list.children.length > 0;
  }

  // "L1" = 1, "L12" = 2, "L123" = 3.
  function layerCount(mode) { return mode.length - 1; }

  function setLayer(mode, persist) {
    var shown = layerCount(mode);
    Array.prototype.forEach.call(root.querySelectorAll('[data-poli-layer]'), function (node) {
      node.hidden = Number(node.getAttribute('data-poli-layer')) > shown;
    });
    [2, 3].forEach(function (nomor) {
      var read = root.querySelector('[data-poli-layer' + nomor + '-read]');
      if (read) read.hidden = !(nomor > shown && renderLayerRead(read, nomor));
    });
    // Ringkasan panel yang dilipat (CPPT, tindakan) dirender server; tampil selagi lapisnya tertutup.
    Array.prototype.forEach.call(root.querySelectorAll('[data-poli-ringkas-lipat]'), function (node) {
      node.hidden = Number(node.getAttribute('data-poli-ringkas-lipat')) <= shown;
    });
    Array.prototype.forEach.call(layerToggle.querySelectorAll('[data-poli-layer-mode]'), function (button) {
      button.setAttribute('aria-pressed', String(button.getAttribute('data-poli-layer-mode') === mode));
    });
    root.setAttribute('data-layer', mode);
    // "Semua lapis" tetap berarti semua lapis di langkah tujuan. Tautan
    // bertanda data-poli-lapis-tetap selalu membuka semua lapis: tidak diubah.
    var all = shown === layerToggle.querySelectorAll('[data-poli-layer-mode]').length;
    // Poli Bedah: tautan baru membawa lapis setelah pengguna menekan tombol;
    // sebelumnya bawaan peran di langkah tujuan yang berlaku.
    var bedah = layerToggle.classList.contains('pj-toggle--bedah');
    var links = persist || !bedah
      ? root.querySelectorAll('a[href^="?step="]:not([data-poli-lapis-tetap])') : [];
    Array.prototype.forEach.call(links, function (link) {
      var maks = Number(link.getAttribute('data-poli-lapis-maks'));
      var query = new URLSearchParams(link.getAttribute('href').slice(1));
      query.set('lapis', all && maks ? 'L' + '123'.slice(0, maks) : mode);
      link.setAttribute('href', '?' + query.toString());
    });
    if (persist && window.history && window.history.replaceState) {
      var url = new URL(window.location.href);
      url.searchParams.set('lapis', mode.slice(1));
      window.history.replaceState({}, '', url);
    }
  }

  // Buka lapis yang memuat ``node`` supaya galat tidak tersembunyi di lipatan.
  function revealLayer(node) {
    // Layar berkategori (Langkah 9 Poli Bedah) membuka sendiri kategori yang memuat node.
    if (node) node.dispatchEvent(new CustomEvent('poli:tampilkan', { bubbles: true }));
    var box = node && node.closest('[data-poli-layer]');
    if (!box || !box.hidden || !layerToggle) return;
    var nomor = Number(box.getAttribute('data-poli-layer'));
    setLayer(nomor === 3 ? 'L123' : 'L12', false);
  }

  if (layerToggle) {
    Array.prototype.forEach.call(layerToggle.querySelectorAll('[data-poli-layer-mode]'), function (button) {
      button.addEventListener('click', function () {
        setLayer(button.getAttribute('data-poli-layer-mode'), true);
      });
    });
    setLayer(root.getAttribute('data-layer'), false);
  }

  // Pemilih langkah ponsel: tutup setelah memilih, dan Escape menutupnya.
  var picker = root.querySelector('[data-poli-step-picker]');
  if (picker) {
    document.addEventListener('keydown', function (event) {
      if (event.key !== 'Escape' || !picker.open) return;
      var inside = picker.contains(document.activeElement);
      picker.open = false;
      // Fokus tidak boleh tertinggal pada tautan yang sudah tersembunyi.
      if (inside) picker.querySelector('summary').focus();
    });
  }

  // Strip langkah tablet: bawa item aktif ke tengah supaya posisi tidak hilang.
  // Dicari di dalam strip (rail desktop memuat tautan aktif yang sama), dan
  // hanya strip yang digulir, bukan halaman.
  var strip = root.querySelector('.pj-steps-strip');
  var activeStep = strip && strip.querySelector('[aria-current="step"]');
  if (activeStep) {
    var box = activeStep.getBoundingClientRect();
    var frame = strip.getBoundingClientRect();
    strip.scrollLeft += box.left - frame.left - (frame.width - box.width) / 2;
  }

  // Nilai turunan dihitung server: setelah simpan teksnya diganti dengan
  // balasan, dan selama isian sumbernya berubah ditandai belum dihitung ulang
  // supaya angka lama tidak terbaca sebagai hasil isian baru.
  function applyDerived(derived) {
    if (!derived) return;
    Array.prototype.forEach.call(root.querySelectorAll('[data-poli-derived]'), function (node) {
      var key = node.getAttribute('data-poli-derived');
      if (Object.prototype.hasOwnProperty.call(derived, key)) node.textContent = derived[key];
    });
  }

  function markDerivedStale(name) {
    Array.prototype.forEach.call(root.querySelectorAll('[data-poli-derived-sources]'), function (node) {
      if (node.getAttribute('data-poli-derived-sources').split(',').indexOf(name) === -1) return;
      var target = node.querySelector('[data-poli-derived]');
      if (target) target.textContent = 'dihitung ulang setelah langkah disimpan';
    });
  }

  var stepForm = document.getElementById('poli-step-form');
  if (stepForm) {
    stepForm.addEventListener('input', function (event) {
      if (event.target.name) markDerivedStale(event.target.name);
    });
    var trackChange = function (event) {
      // Formulir penanda yang belum ditambahkan dinilai lewat pendingMarker().
      if (event.target.closest('[data-poli-marker-form]')) return;
      changes += 1;
    };
    stepForm.addEventListener('input', trackChange);
    stepForm.addEventListener('change', trackChange);
    // AMBIGU-17(b): sub-field teks hanya tampil untuk satu nilai pemicu, dan
    // nilainya dikosongkan saat disembunyikan supaya teks basi tidak pernah
    // ikut terkirim bersama kode lokasi lain.
    Array.prototype.forEach.call(stepForm.querySelectorAll('[data-poli-show-when]'), function (node) {
      var trigger = stepForm.querySelector('[name="' + node.getAttribute('data-poli-show-when') + '"]');
      if (!trigger) return;
      var expected = node.getAttribute('data-poli-show-value');
      function sync() {
        var show = trigger.value === expected;
        node.hidden = !show;
        if (!show) {
          var input = node.querySelector('input, textarea');
          if (input) input.value = '';
        }
      }
      trigger.addEventListener('change', sync);
      sync();
    });
    // S4-L2-03: PQRST hanya terbuka saat NRS mencapai ambang. Server sudah merender
    // keadaan awal; listener ini menjaga tampilan ikut berubah saat skor diubah.
    Array.prototype.forEach.call(stepForm.querySelectorAll('[data-poli-show-min]'), function (node) {
      var source = stepForm.querySelector('[name="' + node.getAttribute('data-poli-show-source') + '"]');
      if (!source) return;
      var minimum = Number(node.getAttribute('data-poli-show-min'));
      function sync() {
        var score = Number(source.value);
        var text = node.querySelector('textarea, input, select');
        // Hanya disembunyikan bila kosong: mengetik "10" melewati "1", dan teks
        // PQRST yang sudah ditulis tetap terlihat karena ikut tersimpan.
        node.hidden = !(source.value !== '' && !isNaN(score) && score >= minimum)
          && !(text && text.value.trim());
      }
      source.addEventListener('input', sync);
      source.addEventListener('change', sync);
      sync();
    });
    // Galat bawaan peramban (mis. angka di luar batas) pada lapis terlipat.
    stepForm.addEventListener('invalid', function (event) { revealLayer(event.target); }, true);
    // Menyimpan draf langkah. Hasilnya '' bila isian yang tampil sudah tersimpan,
    // selain itu kalimat sebabnya, supaya aksi lain dapat menunggu simpan ini.
    var berjalan = null;
    var dikirim = 0;
    function simpan() {
      // Poli Bedah: Simpan lalu ekspor yang ditekan berurutan tidak mengirim versi yang sama.
      if (berjalan && root.hasAttribute('data-poli-bedah')) {
        return berjalan.then(function (sebab) {
          return berjalan || changes !== dikirim ? simpan() : sebab;
        });
      }
      var node = stepForm.querySelector('[data-poli-status]') ||
        root.querySelector('.pj-step7-footer [data-poli-status]');
      setStatus(node, 'Menyimpan…', false);
      var sending = changes;
      dikirim = sending;
      var janji = post(draftUrl, { fields: collectFields(stepForm), version: currentVersion() }).then(function (result) {
        if (result.ok) {
          savedChanges = sending;
          // kotor: ada ketikan setelah permintaan dikirim; draf lokal harus dipertahankan.
          var kotor = changes !== savedChanges;
          applyVersion(result.data.version);
          applyDerived(result.data.derived);
          // Peringatan tidak menahan simpan: isian milik peran lain yang perlu ditinjau.
          var warnings = result.data.warnings || [];
          setStatus(node, ['Tersimpan. Versi ' + result.data.version + '.'].concat(warnings).join(' '),
            warnings.length > 0);
          // Draf lokal terenkripsi (poli-draf-lokal.js) dihapus setelah simpan sukses.
          stepForm.dispatchEvent(new CustomEvent('poli:draf-tersimpan', { detail: { kotor: kotor } }));
          return kotor ? 'Ada isian yang berubah saat menyimpan; tekan tombol sekali lagi.' : '';
        }
        if (result.status === 409) {
          var konflik = 'Konflik versi: muat ulang halaman sebelum menyimpan lagi.';
          setStatus(node, konflik, true);
          return konflik;
        }
        var fields = result.data.fields || {};
        Object.keys(fields).reverse().forEach(function (name) {
          revealLayer(stepForm.querySelector(
            '[name="' + name + '"], [name^="' + name + '."], #poli-field-' + name));
        });
        var first = Object.keys(fields)[0];
        var label = first ? fieldLabel(first) : '';
        var reason = first && fields[first].join ? fields[first].join(' ') : '';
        var sebab = (label ? label + ': ' : '') + (reason || result.data.error || 'Gagal menyimpan.');
        setStatus(node, sebab, true);
        return sebab;
      }).catch(function () {
        setStatus(node, 'Gagal menghubungi server.', true);
        // Draf lokal ditawarkan kembali saat peramban online lagi.
        stepForm.dispatchEvent(new CustomEvent('poli:draf-gagal-kirim'));
        return 'Gagal menghubungi server.';
      }).then(function (sebab) {
        berjalan = null;
        return sebab;
      });
      berjalan = janji;
      return janji;
    }
    stepForm.addEventListener('submit', function (event) {
      event.preventDefault();
      simpan();
    });
    // Aksi di luar formulir (ekspor bukti edukasi) menyimpan lewat jalur yang sama,
    // dengan pemeriksaan isian bawaan peramban yang sama dengan tombol Simpan.
    stepForm.addEventListener('poli:simpan', function (event) {
      event.detail.hasil = stepForm.reportValidity()
        ? simpan() : Promise.resolve('Periksa isian yang ditandai pada formulir.');
    });
  }

  // Aksi formulir biasa yang berdampak nyata (transfer cito) dikonfirmasi dulu.
  Array.prototype.forEach.call(root.querySelectorAll('form[data-poli-confirm]'), function (form) {
    form.addEventListener('submit', function (event) {
      if (!window.confirm(form.getAttribute('data-poli-confirm'))) event.preventDefault();
    });
  });

  window.addEventListener('beforeunload', function (event) {
    if (!isDirty() && !unsavedSections().length) return;
    event.preventDefault();
    event.returnValue = '';
  });

  Array.prototype.forEach.call(root.querySelectorAll('[data-poli-action]'), function (button) {
    button.addEventListener('click', function () {
      var operation = button.getAttribute('data-poli-action');
      var node = button.parentNode.querySelector('[data-poli-status]');
      var payload;
      // Tanda tangan dan finalisasi memakai versi tersimpan; finalisasi memuat
      // ulang halaman, jadi isian yang belum disimpan akan hilang.
      if (operation !== 'addendum' && changes !== savedChanges) {
        setStatus(node, 'Ada isian langkah yang belum disimpan. Simpan langkah lebih dulu.', true);
        return;
      }
      if (operation !== 'addendum' && pendingMarker()) {
        setStatus(node, 'Ada penanda anatomi yang belum ditambahkan. Pilih Tambahkan atau Batal.', true);
        return;
      }
      var side = unsavedSections();
      if (operation === 'finalize' && side.length) {
        // Finalisasi memuat ulang halaman: tanyakan dulu, jangan buang diam-diam.
        if (!window.confirm(side.join(' dan ') + ' belum disimpan dan akan hilang. Lanjutkan finalisasi?')) return;
        Array.prototype.forEach.call(root.querySelectorAll('[data-poli-unsaved]'), function (section) {
          section.removeAttribute('data-poli-unsaved');
        });
      }
      var tanya = button.getAttribute('data-poli-konfirmasi');
      if (tanya && !window.confirm(tanya)) return;
      if (operation === 'sign') {
        payload = { section: 'MEDIS' };
        // Catatan asuhan yang tampil saat halaman dimuat; server menolak bila sudah berubah.
        var penanda = button.getAttribute('data-poli-penanda-asuhan');
        if (penanda) payload.asuhan = penanda;
      } else if (operation === 'addendum') {
        var reasonNode = document.querySelector('[data-addendum-field="reason"]');
        var textNode = document.querySelector('[data-addendum-field="text"]');
        payload = {
          section: 'MEDIS',
          reason: reasonNode ? reasonNode.value : '',
          text: textNode ? textNode.value : ''
        };
      } else {
        var resume = document.getElementById('poli-resume');
        var bed = document.getElementById('poli-bed');
        payload = { resume: resume ? resume.value : '' };
        // S10-L1-05 cabang Admisi Rawat Inap: bed dipilih di panel penutupan.
        if (bed && bed.value !== '') payload.bed_id = Number(bed.value);
      }
      setStatus(node, 'Memproses…', false);
      post(actionUrl, {
        operation: operation,
        fields: payload,
        version: currentVersion(),
        request_id: newRequestId()
      }).then(function (result) {
        if (result.ok) {
          applyVersion(result.data.version);
          setStatus(node, 'Selesai. Versi ' + result.data.version + '.', false);
          // Halaman boleh menolak muat ulang (Poli Bedah sesudah pasien masuk rawat inap).
          if ((operation === 'finalize' || operation === 'addendum') && button.dispatchEvent(
            new CustomEvent('poli:aksi-selesai', { bubbles: true, cancelable: true, detail: result.data })
          )) window.location.reload();
          return;
        }
        setStatus(node, result.data.error || 'Aksi ditolak.', true);
        button.dispatchEvent(new CustomEvent('poli:aksi-ditolak', { bubbles: true, detail: result.data }));
      }).catch(function () {
        setStatus(node, 'Gagal menghubungi server.', true);
      });
    });
  });
})();
