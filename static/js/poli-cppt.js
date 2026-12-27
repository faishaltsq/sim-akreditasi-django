/* Langkah 9: CPPT multiprofesi, TTE kanvas, tindakan poli, unggahan panel (F6).
 *
 * Semua keputusan klinis tetap di server: berkas ini hanya merakit payload dan
 * menampilkan balasan. Tidak ada dosis, kode, atau status yang ditentukan di
 * sini: chip, status kepatuhan, dan pilihan tindakan dirender server dari
 * matriks/katalog.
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

  // Hitung mundur batas verifikasi DPJP 24 jam pada catatan yang sudah ditandatangani;
  // juga dipakai antrean verifikasi CPPT yang tidak punya akar layar poli.
  function perbaruiHitungMundur() {
    document.querySelectorAll('[data-cppt-countdown]').forEach(function (node) {
      var batas = Date.parse(node.getAttribute('data-cppt-countdown'));
      if (isNaN(batas)) return;
      var sisa = batas - Date.now();
      if (sisa <= 0) {
        node.textContent = 'melewati batas 24 jam';
        node.classList.add('pj-cppt-lewat');
        return;
      }
      var menit = Math.floor(sisa / 60000);
      node.textContent = 'sisa ' + Math.floor(menit / 60) + ' jam ' + (menit % 60) + ' menit';
    });
  }
  perbaruiHitungMundur();
  setInterval(perbaruiHitungMundur, 60000);

  var root = document.querySelector('[data-poli-root]');
  if (!root) return;

  var actionUrl = root.getAttribute('data-action-url');

  // Versi bersama dengan skrip langkah dan resep (lihat poli-workflow.js).
  function currentVersion() { return Number(root.getAttribute('data-version') || 0); }

  function applyVersion(next) {
    if (next === undefined || next === null) return;
    root.setAttribute('data-version', String(Number(next)));
    var badge = root.querySelector('[data-poli-version]');
    if (badge) badge.textContent = String(Number(next));
  }

  // Isian CPPT yang belum tersimpan: dihitung, supaya ketikan selama simpan
  // berjalan tetap dianggap belum tersimpan.
  var cpptEdits = 0;

  function touchCppt() {
    cpptEdits += 1;
    cpptForm.setAttribute('data-poli-unsaved', 'Catatan CPPT');
  }

  function cpptSaved(sent) {
    if (sent === cpptEdits) cpptForm.removeAttribute('data-poli-unsaved');
    // Draf lokal (poli-draf-lokal.js) dihapus, atau dipertahankan bila ada ketikan baru.
    beriTahuDraf('poli:draf-tersimpan', { kotor: sent !== cpptEdits });
  }

  function beriTahuDraf(nama, detail) {
    cpptForm.dispatchEvent(new CustomEvent(nama, { detail: detail }));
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
      var v = c === 'x' ? r : (r & 0x3) | 0x8;
      return v.toString(16);
    });
  }

  function setStatus(node, message, isError) {
    if (!node) return;
    node.textContent = message;
    // Warna status dari token CSS (DESIGN.md), bukan hex.
    node.style.color = isError ? 'var(--danger)' : 'var(--success)';
  }

  function postJson(url, body) {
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

  function postForm(url, formData) {
    formData.append('csrfmiddlewaretoken', csrfToken());
    return fetch(url, {
      method: 'POST',
      credentials: 'same-origin',
      headers: { 'X-CSRFToken': csrfToken() },
      body: formData
    }).then(function (response) {
      return response.json().then(function (data) {
        return { ok: response.ok, status: response.status, data: data };
      });
    });
  }

  /* ── CPPT: chip S, kepatuhan, TTE kanvas ─────────────────────────────── */
  var cpptForm = root.querySelector('[data-poli-cppt-form]');
  var canvas = root.querySelector('[data-cppt-canvas]');
  var drawing = false;
  var dirty = false;
  // Pegangan draf CPPT: satu catatan per penulisan. Setelah cppt_create,
  // simpan berikutnya memakai cppt_save pada catatan yang sama.
  var cpptDraft = null;

  function activeFormat() {
    var select = root.querySelector('[data-cppt-service]');
    if (!select || !select.value) return 'SOAP';
    var option = select.options[select.selectedIndex];
    // Layanan gizi (Poli Bedah) boleh beralih format; selain itu format mengikuti layanan.
    var pilih = root.querySelector('[data-cppt-format-select]');
    if (pilih && option.getAttribute('data-beralih')) return pilih.value;
    return option.getAttribute('data-format') || 'SOAP';
  }

  // Draf yang dilanjutkan sesudah muat ulang: isi yang tidak punya kolom di layar (goresan, alasan
  // "tidak tercatat", penandaan obat lama) dibawa kembali saat disimpan.
  var lanjutan = null;

  function bawaIsiLama(payload) {
    if (!lanjutan || !cpptDraft || lanjutan.id !== cpptDraft.id) return;
    var alasan = lanjutan.isi.unavailable_reasons;
    if (alasan && Object.keys(alasan).length) payload.unavailable_reasons = alasan;
    if (activeFormat() !== 'SOAP') return;
    // Obat yang tidak lagi ada pada daftar aktif tidak punya baris di layar.
    var obat = lanjutan.isi.kepatuhan_obat || {};
    Object.keys(obat).forEach(function (id) {
      if (!root.querySelector('[data-cppt-drugs] [data-drug-id="' + id + '"]')) payload.kepatuhan_obat[id] = obat[id];
    });
    var lama = lanjutan.isi.goresan;
    if (!lama) return;
    var baru = payload.goresan || {};
    var gabung = {};
    Object.keys(lama).forEach(function (bagian) { gabung[bagian] = lama[bagian]; });
    Object.keys(baru).forEach(function (bagian) { gabung[bagian] = (gabung[bagian] || []).concat(baru[bagian]); });
    payload.goresan = gabung;
  }

  function payloadFromForm() {
    var payload = isiCatatan();
    bawaIsiLama(payload);
    // Hanya formulir Bedah yang punya pilihan peran pencatat.
    var pencatat = root.querySelector('[data-cppt-pencatat]');
    if (pencatat) payload.instruksi_dari = pencatat.value;
    return payload;
  }

  function isiCatatan() {
    var format = activeFormat();
    // Format selain SOAP (ADIME) hanya membawa kolomnya sendiri: server menolak
    // kunci SOAP, chip, dan kepatuhan pada catatan non-SOAP.
    if (format !== 'SOAP') {
      var own = {};
      root.querySelectorAll('[data-cppt-format="' + format + '"] [data-cppt-field]').forEach(function (node) {
        own[node.getAttribute('data-cppt-field')] = node.value;
      });
      return own;
    }
    var payload = {
      subjektif: '', objektif: '', asesmen: '', plan: '',
      keluhan_chips: [], kepatuhan_terapi: '', kepatuhan_obat: {}
    };
    root.querySelectorAll('[data-cppt-format="SOAP"] [data-cppt-field]').forEach(function (node) {
      payload[node.getAttribute('data-cppt-field')] = node.value;
    });
    // Goresan tinta (poli-input.js) disimpan bersama revisi catatan untuk audit.
    if (window.poliCpptInk) {
      var tinta = window.poliCpptInk.get();
      if (Object.keys(tinta).length) payload.goresan = tinta;
    }
    root.querySelectorAll('[data-cppt-chip]').forEach(function (node) {
      if (node.checked) payload.keluhan_chips.push(node.value);
    });
    var compliance = root.querySelector('[data-cppt-compliance]');
    if (compliance) payload.kepatuhan_terapi = compliance.value;
    root.querySelectorAll('[data-cppt-drugs] [data-drug-id]').forEach(function (row) {
      var status = row.querySelector('[data-drug-status]');
      var note = row.querySelector('[data-drug-note]');
      if (!status || !status.value) return;
      payload.kepatuhan_obat[row.getAttribute('data-drug-id')] = {
        status: status.value,
        catatan: note ? note.value : ''
      };
    });
    return payload;
  }

  function tteImage() {
    if (!canvas || !dirty) return '';
    return canvas.toDataURL('image/png');
  }

  function selectedService() {
    var select = root.querySelector('[data-cppt-service]');
    if (!select || !select.value) return null;
    return { id: select.value, format: activeFormat() };
  }

  // Buat draf bila belum ada, lalu serahkan pegangan draf ke siap(); siap(null)
  // menandakan kegagalan dan pemanggil wajib membuka kembali tombol.
  function ensureDraft(statusNode, ready) {
    if (cpptDraft) {
      ready(cpptDraft);
      return;
    }
    var service = selectedService();
    if (!service) {
      setStatus(statusNode, 'Pilih layanan/profesi lebih dulu.', true);
      ready(null);
      return;
    }
    postJson(actionUrl, {
      operation: 'cppt_create',
      fields: { service_id: service.id, format_code: service.format, payload: payloadFromForm() },
      version: currentVersion(),
      request_id: newRequestId()
    }).then(function (result) {
      if (!result.ok) {
        setStatus(statusNode, pesanGalat(result.data) || 'CPPT gagal dibuat.', true);
        ready(null);
        return;
      }
      applyVersion(result.data.version);
      cpptDraft = { id: result.data.cppt_id, version: result.data.note_version };
      ready(cpptDraft);
    }).catch(function () {
      beriTahuDraf('poli:draf-gagal-kirim');
      setStatus(statusNode, 'CPPT gagal dibuat: koneksi terputus.', true);
      ready(null);
    });
  }

  // Simpan isi terbaru ke draf yang sama; siap(null) bila gagal.
  function pushDraft(statusNode, draft, ready) {
    postJson(actionUrl, {
      operation: 'cppt_save',
      fields: { note_id: draft.id, note_version: draft.version, payload: payloadFromForm() },
      version: currentVersion(),
      request_id: newRequestId()
    }).then(function (result) {
      if (!result.ok) {
        setStatus(statusNode, pesanGalat(result.data) || 'Draft CPPT gagal disimpan.', true);
        ready(null);
        return;
      }
      applyVersion(result.data.version);
      // Versi catatan ikut naik setiap simpan; pegangan diperbarui.
      cpptDraft = { id: result.data.cppt_id, version: result.data.note_version };
      ready(cpptDraft);
    }).catch(function () {
      beriTahuDraf('poli:draf-gagal-kirim');
      setStatus(statusNode, 'Draft CPPT gagal disimpan: koneksi terputus.', true);
      ready(null);
    });
  }

  // Cegah klik ganda: kedua tombol CPPT dinonaktifkan selama permintaan,
  // termasuk ketika permintaan ditolak atau jaringan terputus.
  function lockCppt(locked) {
    if (!cpptForm) return;
    cpptForm.querySelectorAll('[data-cppt-save], [data-cppt-sign]').forEach(function (button) {
      button.disabled = locked;
    });
  }

  function saveNote(statusNode) {
    var sent = cpptEdits;
    lockCppt(true);
    ensureDraft(statusNode, function (draft) {
      if (!draft) {
        lockCppt(false);
        return;
      }
      pushDraft(statusNode, draft, function (saved) {
        lockCppt(false);
        if (!saved) return;
        cpptSaved(sent);
        setStatus(statusNode, 'Draft CPPT tersimpan. Muat ulang untuk melihat catatan.', false);
      });
    });
  }

  function signNote(statusNode) {
    var credential = root.querySelector('[data-cppt-credential]');
    var image = tteImage();
    if (!image) {
      setStatus(statusNode, 'Tanda tangan pada kanvas wajib diisi sebelum menandatangani.', true);
      return;
    }
    if (!credential || !credential.checked) {
      setStatus(statusNode, 'Konfirmasi kredensial penanda tangan wajib dicentang.', true);
      return;
    }
    var sent = cpptEdits;
    lockCppt(true);
    ensureDraft(statusNode, function (draft) {
      if (!draft) {
        lockCppt(false);
        return;
      }
      pushDraft(statusNode, draft, function (saved) {
        if (!saved) {
          lockCppt(false);
          return;
        }
        postJson(actionUrl, {
          operation: 'cppt_sign',
          fields: {
            note_id: saved.id,
            note_version: saved.version,
            ttd_image: image,
            credential_confirmed: true
          },
          version: currentVersion(),
          request_id: newRequestId()
        }).then(function (result) {
          if (!result.ok) {
            setStatus(statusNode, pesanGalat(result.data) || 'Tanda tangan gagal.', true);
            return;
          }
          applyVersion(result.data.version);
          // Catatan sudah bertanda tangan: penulisan berikutnya draf baru.
          cpptDraft = null;
          cpptSaved(sent);
          setStatus(statusNode, 'Catatan ditandatangani; batas verifikasi DPJP 24 jam tercatat.', false);
          // Muat ulang agar QR pengesahan catatan baru tampil di daftar CPPT.
          window.setTimeout(function () { window.location.reload(); }, 900);
        }).catch(function () {
          beriTahuDraf('poli:draf-gagal-kirim');
          setStatus(statusNode, 'Tanda tangan gagal: koneksi terputus.', true);
        }).then(function () {
          lockCppt(false);
        });
      });
    });
  }

  if (cpptForm) {
    var cpptStatus = cpptForm.querySelector('[data-poli-status]');

    cpptForm.addEventListener('input', touchCppt);
    cpptForm.addEventListener('change', touchCppt);

    // Ganti layanan memulai penulisan baru: pegangan draf lama dikosongkan.
    var serviceSelect = root.querySelector('[data-cppt-service]');
    var profesiSelect = root.querySelector('[data-cppt-profesi]');

    var formatSelect = root.querySelector('[data-cppt-format-select]');

    // Format catatan mengikuti layanan: SOAP atau ADIME menampilkan bagiannya.
    function terapkanFormat() {
      var pilihan = root.querySelector('[data-cppt-format-pilih]');
      if (pilihan && serviceSelect) {
        var layanan = serviceSelect.options[serviceSelect.selectedIndex];
        pilihan.hidden = !(serviceSelect.value && layanan.getAttribute('data-beralih'));
      }
      var format = activeFormat();
      root.querySelectorAll('[data-cppt-format]').forEach(function (section) {
        section.hidden = section.getAttribute('data-cppt-format') !== format;
      });
    }

    // Daftar layanan disaring menurut profesi yang dipilih.
    function saringLayanan() {
      if (!serviceSelect) return;
      var profesi = profesiSelect ? profesiSelect.value : '';
      Array.prototype.forEach.call(serviceSelect.options, function (option) {
        if (!option.value) return;
        var cocok = !profesi || option.getAttribute('data-profesi') === profesi;
        option.hidden = !cocok;
        option.disabled = !cocok;
      });
      var terpilih = serviceSelect.options[serviceSelect.selectedIndex];
      if (terpilih && terpilih.value && terpilih.disabled) serviceSelect.value = '';
      terapkanFormat();
    }

    if (serviceSelect) {
      serviceSelect.addEventListener('change', function () {
        cpptDraft = null;
        terapkanFormat();
      });
    }
    if (profesiSelect) {
      profesiSelect.addEventListener('change', function () {
        cpptDraft = null;
        saringLayanan();
      });
    }
    if (formatSelect) {
      // Format melekat pada catatan: menggantinya memulai catatan baru.
      formatSelect.addEventListener('change', function () {
        cpptDraft = null;
        terapkanFormat();
      });
    }
    terapkanFormat();

    /* Draf di server dilanjutkan penulisnya sesudah muat ulang: isi catatan kembali ke formulir
       dan simpan berikutnya memperbarui catatan yang sama. */
    function isiDraf(isi, format) {
      cpptForm.querySelectorAll('[data-cppt-format="' + format + '"] [data-cppt-field]').forEach(function (node) {
        node.value = isi[node.getAttribute('data-cppt-field')] || '';
      });
      var kepatuhan = cpptForm.querySelector('[data-cppt-compliance]');
      if (kepatuhan) kepatuhan.value = isi.kepatuhan_terapi || '';
      var obat = isi.kepatuhan_obat || {};
      cpptForm.querySelectorAll('[data-cppt-drugs] [data-drug-id]').forEach(function (baris) {
        var data = obat[baris.getAttribute('data-drug-id')] || {};
        baris.querySelector('[data-drug-status]').value = data.status || '';
        baris.querySelector('[data-drug-note]').value = data.catatan || '';
      });
      var pencatat = cpptForm.querySelector('[data-cppt-pencatat]');
      if (!pencatat) return;
      var instruksi = isi.instruksi;
      var pemberi = instruksi ? String(instruksi.pemberi_id) : '';
      if (pemberi && !Array.prototype.some.call(pencatat.options, function (o) { return o.value === pemberi; })) {
        var pilihan = document.createElement('option');
        pilihan.value = pemberi;
        pilihan.textContent = instruksi.pemberi_nama;
        pencatat.appendChild(pilihan);
      }
      pencatat.value = pemberi;
    }

    root.querySelectorAll('[data-cppt-lanjut]').forEach(function (tombol) {
      tombol.addEventListener('click', function () {
        var layanan = tombol.getAttribute('data-service');
        var option = Array.prototype.filter.call(serviceSelect.options, function (o) {
          return o.value === layanan;
        })[0];
        if (!option) {
          setStatus(cpptStatus, 'Layanan catatan ini tidak tersedia lagi untuk akun Anda.', true);
          return;
        }
        if (cpptForm.getAttribute('data-poli-unsaved') &&
            !window.confirm('Isian CPPT yang belum tersimpan akan diganti dengan isi draf. Lanjutkan?')) return;
        var isi = JSON.parse(document.getElementById(tombol.getAttribute('data-isi-id')).textContent);
        var format = tombol.getAttribute('data-format');
        if (profesiSelect) profesiSelect.value = option.getAttribute('data-profesi');
        saringLayanan();
        serviceSelect.value = layanan;
        if (formatSelect) formatSelect.value = format;
        terapkanFormat();
        isiDraf(isi, format);
        cpptDraft = { id: Number(tombol.getAttribute('data-cppt-lanjut')),
                      version: Number(tombol.getAttribute('data-note-version')) };
        lanjutan = { id: cpptDraft.id, isi: isi };
        setStatus(cpptStatus, 'Draf dibuka. Periksa, lalu simpan atau tanda tangani.', false);
        cpptForm.scrollIntoView();
      });
    });

    cpptForm.querySelector('[data-cppt-save]').addEventListener('click', function () {
      saveNote(cpptStatus);
    });
    cpptForm.querySelector('[data-cppt-sign]').addEventListener('click', function () {
      signNote(cpptStatus);
    });

    // Chip keluhan menambah teks S supaya penulis tidak mengetik ulang.
    root.querySelectorAll('[data-cppt-chip]').forEach(function (chip) {
      chip.addEventListener('change', function () {
        var subjektif = root.querySelector('[data-cppt-field="subjektif"]');
        if (!subjektif) return;
        var label = chip.parentNode.textContent.trim();
        var lines = subjektif.value.split('\n').map(function (line) { return line.trim(); });
        if (chip.checked) {
          if (lines.indexOf(label) === -1) lines.push(label);
        } else {
          lines = lines.filter(function (line) { return line !== label; });
        }
        subjektif.value = lines.filter(Boolean).join('\n');
      });
    });

    if (canvas) {
      var context = canvas.getContext('2d');
      context.lineWidth = 2;
      context.lineCap = 'round';
      // Kanvas tidak menerima var(): nilai token dibaca dari :root.
      context.strokeStyle =
        getComputedStyle(document.documentElement).getPropertyValue('--ink-900').trim() || 'black';

      function position(event) {
        var rect = canvas.getBoundingClientRect();
        var point = event.touches ? event.touches[0] : event;
        return {
          x: (point.clientX - rect.left) * (canvas.width / rect.width),
          y: (point.clientY - rect.top) * (canvas.height / rect.height)
        };
      }

      function start(event) {
        event.preventDefault();
        drawing = true;
        dirty = true;
        touchCppt();
        var p = position(event);
        context.beginPath();
        context.moveTo(p.x, p.y);
      }

      function move(event) {
        if (!drawing) return;
        event.preventDefault();
        var p = position(event);
        context.lineTo(p.x, p.y);
        context.stroke();
      }

      function stop() { drawing = false; }

      canvas.addEventListener('mousedown', start);
      canvas.addEventListener('mousemove', move);
      canvas.addEventListener('mouseup', stop);
      canvas.addEventListener('mouseleave', stop);
      canvas.addEventListener('touchstart', start);
      canvas.addEventListener('touchmove', move);
      canvas.addEventListener('touchend', stop);

      // Jalur keyboard: nama akun ditulis ke kanvas yang sama dengan goresan,
      // sehingga server menerima gambar tanda tangan tanpa perlu penunjuk.
      var typed = root.querySelector('[data-cppt-type-signature]');
      if (typed) {
        typed.addEventListener('click', function () {
          var name = canvas.getAttribute('data-cppt-signer');
          context.clearRect(0, 0, canvas.width, canvas.height);
          context.fillStyle = context.strokeStyle;
          context.textBaseline = 'middle';
          var size = 28;
          do {
            context.font = 'italic ' + size + 'px "IBM Plex Sans", sans-serif';
            size -= 2;
          } while (size > 12 && context.measureText(name).width > canvas.width - 24);
          context.fillText(name, 12, canvas.height / 2, canvas.width - 24);
          dirty = true;
          touchCppt();
          setStatus(cpptForm.querySelector('[data-poli-status]'),
            'Nama ditulis sebagai tanda tangan: ' + name, false);
        });
      }

      var clear = root.querySelector('[data-cppt-clear]');
      if (clear) {
        clear.addEventListener('click', function () {
          context.clearRect(0, 0, canvas.width, canvas.height);
          dirty = false;
        });
      }
    }
  }

  /* ── CPPT Bedah: tarik data terbaru menurut profesi ──────────────────── */
  var bedahCppt = root.querySelector('[data-poli-cppt][data-isian-url]');
  var tarik = cpptForm && cpptForm.querySelector('[data-cppt-tarik]');
  if (bedahCppt && tarik) {
    var tarikStatus = cpptForm.querySelector('[data-cppt-tarik-status]');
    var profesiPilih = cpptForm.querySelector('[data-cppt-profesi]');
    var isianNodes = Array.prototype.slice.call(cpptForm.querySelectorAll('[data-cppt-field]'));
    // Isian terakhir dari sistem; bila berbeda, penulis sudah menyunting.
    var dasar = isianNodes.map(function (node) { return node.value; });

    var tarikData = function () {
      var profesi = (profesiPilih && profesiPilih.value) || tarik.getAttribute('data-profesi-aktor');
      var disunting = isianNodes.some(function (node, i) { return node.value !== dasar[i]; });
      if (disunting && !window.confirm('Isian CPPT sudah diubah. Ganti dengan data terbaru?')) return;
      setStatus(tarikStatus, 'Menarik data...', false);
      fetch(bedahCppt.getAttribute('data-isian-url') + '?profesi=' + encodeURIComponent(profesi),
        { credentials: 'same-origin' })
        .then(function (response) {
          return response.json().then(function (data) { return { ok: response.ok, data: data }; });
        })
        .then(function (result) {
          if (!result.ok) {
            setStatus(tarikStatus, pesanGalat(result.data) || 'Data gagal ditarik.', true);
            return;
          }
          var isian = result.data.isian;
          isianNodes.forEach(function (node, i) {
            var nilai = isian[node.getAttribute('data-cppt-field')];
            if (typeof nilai !== 'string') return;
            node.value = nilai;
            dasar[i] = node.value;
          });
          var penanda = cpptForm.querySelector('[data-cppt-penanda]');
          if (penanda) {
            penanda.textContent = '';
            (isian.penanda || []).forEach(function (p) {
              var butir = document.createElement('li');
              butir.textContent = p.parameter + (p.kritis ? ' (nilai kritis)' : '');
              if (p.kritis) butir.className = 'pj-cppt-kritis';
              penanda.appendChild(butir);
            });
          }
          // Sama seperti diketik: ditandai belum tersimpan dan masuk draf lokal.
          cpptForm.dispatchEvent(new Event('input', { bubbles: true }));
          setStatus(tarikStatus, 'Data terbaru diisikan. Periksa sebelum menyimpan.', false);
        })
        .catch(function () { setStatus(tarikStatus, 'Data gagal ditarik: koneksi terputus.', true); });
    };

    tarik.addEventListener('click', tarikData);
    if (profesiPilih) {
      profesiPilih.addEventListener('change', function () { if (profesiPilih.value) tarikData(); });
    }
  }

  /* ── CPPT Bedah: addendum atas catatan bertanda tangan ───────────────── */
  root.querySelectorAll('[data-cppt-addendum]').forEach(function (box) {
    var button = box.querySelector('[data-addendum-simpan]');
    var status = box.querySelector('[data-addendum-status]');
    button.addEventListener('click', function () {
      var alasan = box.querySelector('[data-addendum-alasan]').value.trim();
      if (alasan.length < 5) {
        setStatus(status, 'Alasan koreksi wajib diisi, minimal 5 karakter.', true);
        return;
      }
      // Isi catatan sekarang menjadi dasar; hanya bagian di formulir yang diganti.
      var payload = JSON.parse(document.getElementById(box.getAttribute('data-isi-id')).textContent);
      box.querySelectorAll('[data-addendum-field]').forEach(function (node) {
        payload[node.getAttribute('data-addendum-field')] = node.value;
      });
      button.disabled = true;
      postJson(actionUrl, {
        operation: 'cppt_correct',
        fields: {
          note_id: Number(box.getAttribute('data-cppt-addendum')),
          note_version: Number(box.getAttribute('data-note-version')),
          payload: payload,
          reason: alasan
        },
        version: currentVersion(),
        request_id: newRequestId()
      }).then(function (result) {
        if (!result.ok) {
          setStatus(status, pesanGalat(result.data) || 'Addendum ditolak.', true);
          button.disabled = false;
          return;
        }
        applyVersion(result.data.version);
        setStatus(status, 'Addendum tersimpan.', false);
        window.setTimeout(function () { window.location.reload(); }, 800);
      }).catch(function () {
        setStatus(status, 'Addendum gagal disimpan: koneksi terputus.', true);
        button.disabled = false;
      });
    });
  });

  root.querySelectorAll('[data-poli-verify]').forEach(function (button) {
    button.addEventListener('click', function () {
      var noteId = button.getAttribute('data-poli-verify');
      var noteVersion = button.getAttribute('data-note-version');
      // Bedah menaruh status di catatannya sendiri; jalur lain di status pertama halaman.
      var diCatatan = button.parentNode.querySelector('[data-cppt-verify-status]');
      var statusNode = diCatatan || root.querySelector('[data-poli-status]');
      button.disabled = true;
      postJson(actionUrl, {
        operation: 'cppt_verify',
        fields: { note_id: Number(noteId), note_version: Number(noteVersion) },
        version: currentVersion(),
        request_id: newRequestId()
      }).then(function (result) {
        if (!result.ok) {
          setStatus(statusNode, pesanGalat(result.data) || 'Verifikasi ditolak.', true);
          button.disabled = false;
          return;
        }
        applyVersion(result.data.version);
        setStatus(statusNode, 'Catatan terverifikasi DPJP.', false);
        // Muat ulang agar status dan QR catatan diperbarui; isian yang belum tersimpan tidak dibuang.
        if (diCatatan && !root.querySelector('[data-poli-unsaved]')) {
          window.setTimeout(function () { window.location.reload(); }, 800);
        }
      }).catch(function () {
        setStatus(statusNode, 'Verifikasi gagal: koneksi terputus.', true);
        button.disabled = false;
      });
    });
  });

  /* ── Tindakan poli: tambah + void beralasan ──────────────────────────── */
  var tindakan = root.querySelector('[data-poli-tindakan]');
  if (tindakan) {
    var addUrl = tindakan.getAttribute('data-add-url');
    var voidUrl = tindakan.getAttribute('data-void-url');
    var tindakanForm = tindakan.querySelector('[data-tindakan-form]');
    var tindakanStatus = tindakan.querySelector('[data-poli-status]');

    if (tindakanForm) {
      tindakanForm.addEventListener('submit', function (event) {
        event.preventDefault();
        var formData = new FormData();
        formData.append('kode', tindakanForm.querySelector('[data-tindakan-code]').value);
        formData.append('pelaksana', tindakanForm.querySelector('[data-tindakan-pelaksana]').value);
        formData.append('quantity', tindakanForm.querySelector('[data-tindakan-qty]').value);
        postForm(addUrl, formData).then(function (result) {
          if (!result.ok) {
            setStatus(tindakanStatus, pesanGalat(result.data) || 'Tindakan gagal ditambahkan.', true);
            return;
          }
          var billed = result.data.billing_amount
            ? 'tagihan Rp ' + result.data.billing_amount : 'tagihan belum ditetapkan';
          setStatus(tindakanStatus,
            'Tindakan ' + result.data.kode + ' tercatat; ' + billed +
            (result.data.ep_code ? '; EP ' + result.data.ep_code : '') + '.', false);
        });
      });
    }

    tindakan.querySelectorAll('[data-tindakan-void]').forEach(function (button) {
      button.addEventListener('click', function () {
        var reason = window.prompt('Alasan pembatalan tagihan (5–2000 karakter):');
        if (!reason) return;
        var formData = new FormData();
        formData.append('line_id', button.getAttribute('data-tindakan-void'));
        formData.append('reason', reason);
        formData.append('request_id', newRequestId());
        postForm(voidUrl, formData).then(function (result) {
          if (!result.ok) {
            setStatus(tindakanStatus, pesanGalat(result.data) || 'Pembatalan ditolak.', true);
            return;
          }
          setStatus(tindakanStatus, 'Tagihan dibatalkan dengan alasan tercatat; baris asli dipertahankan.', false);
        });
      });
    });
  }

  /* ── Panel kanan: unggahan pendukung dengan SHA-256 ──────────────────── */
  var support = root.querySelector('[data-poli-support]');
  if (support) {
    var uploadUrl = support.getAttribute('data-upload-url');
    var uploadForm = support.querySelector('[data-poli-upload-form]');
    var uploadStatus = support.querySelector('[data-poli-upload-status]');

    function sha256Hex(buffer) {
      if (!window.crypto || !window.crypto.subtle) return Promise.resolve('');
      return window.crypto.subtle.digest('SHA-256', buffer).then(function (digest) {
        return Array.prototype.map.call(new Uint8Array(digest), function (byte) {
          return byte.toString(16).padStart(2, '0');
        }).join('');
      });
    }

    // Poli Bedah: berkas dipilih, difoto, atau diseret ke kotak; judul tiap berkas dapat disunting.
    var dropzone = uploadForm && uploadForm.querySelector('[data-poli-dropzone]');
    var antrean = [];
    if (dropzone) {
      var daftar = uploadForm.querySelector('[data-poli-upload-daftar]');
      var tambah = function (berkas) {
        Array.prototype.forEach.call(berkas, function (file) {
          var baris = document.createElement('li');
          var label = document.createElement('label');
          var judul = document.createElement('input');
          var keluarkan = document.createElement('button');
          label.textContent = 'Judul untuk ' + file.name;
          judul.type = 'text';
          judul.maxLength = 255;
          judul.value = file.name;
          label.appendChild(judul);
          keluarkan.type = 'button';
          keluarkan.className = 'btn btn-sm btn-outline-secondary';
          keluarkan.textContent = 'Keluarkan';
          var item = { file: file, judul: judul };
          keluarkan.addEventListener('click', function () {
            antrean.splice(antrean.indexOf(item), 1);
            daftar.removeChild(baris);
          });
          antrean.push(item);
          baris.appendChild(label);
          baris.appendChild(keluarkan);
          daftar.appendChild(baris);
        });
      };
      dropzone.querySelectorAll('input[type="file"]').forEach(function (input) {
        input.addEventListener('change', function () {
          tambah(input.files);
          input.value = '';
        });
      });
      ['dragenter', 'dragover'].forEach(function (nama) {
        dropzone.addEventListener(nama, function (event) {
          event.preventDefault();
          dropzone.classList.add('is-over');
        });
      });
      dropzone.addEventListener('dragleave', function () { dropzone.classList.remove('is-over'); });
      dropzone.addEventListener('drop', function (event) {
        event.preventDefault();
        dropzone.classList.remove('is-over');
        tambah(event.dataTransfer.files);
      });
    }

    if (uploadForm) {
      uploadForm.addEventListener('submit', function (event) {
        event.preventDefault();
        var input = uploadForm.querySelector('input[type="file"]');
        var files = dropzone ? antrean.slice() : Array.prototype.map.call(input ? input.files : [],
          function (file) { return { file: file }; });
        if (!files.length) {
          setStatus(uploadStatus, 'Pilih berkas lebih dulu.', true);
          return;
        }
        var jenis = uploadForm.querySelector('select[name="jenis"]');
        var fase = uploadForm.querySelector('select[name="fase"]');
        var berhasil = 0;
        // Berkas diunggah satu per satu: nama asli menjadi judul dokumen dan
        // satu berkas yang ditolak tidak menggagalkan berkas lainnya.
        function unggah(indeks) {
          if (indeks >= files.length) {
            setStatus(uploadStatus, berhasil + ' dari ' + files.length + ' dokumen tersimpan.', berhasil !== files.length);
            if (berhasil) window.setTimeout(function () { window.location.reload(); }, 800);
            return Promise.resolve();
          }
          var file = files[indeks].file;
          var judul = files[indeks].judul;
          setStatus(uploadStatus, 'Mengunggah ' + file.name + ' (' + (indeks + 1) + '/' + files.length + ')...', false);
          return file.arrayBuffer().then(function (buffer) {
            return sha256Hex(buffer).then(function (hash) {
              if (!hash) {
                setStatus(uploadStatus, 'Peramban ini tidak menyediakan SHA-256; unggahan ditolak.', true);
                return null;
              }
              var formData = new FormData();
              if (jenis) formData.append('jenis', jenis.value);
              if (fase) formData.append('fase', fase.value);
              if (judul) formData.append('judul', judul.value);
              formData.append('filename', file.name);
              formData.append('size', String(file.size));
              formData.append('sha256', hash);
              formData.append('file', file);
              return postForm(uploadUrl, formData).then(function (result) {
                if (result.ok) berhasil += 1;
                else setStatus(uploadStatus, file.name + ': ' + (pesanGalat(result.data) || 'ditolak.'), true);
              });
            });
          }).then(function () { return unggah(indeks + 1); });
        }
        unggah(0);
      });
    }

  }


  // Panel "Fokus catatan per profesi": tombol membuka dan menutup tabel.
  var fokusToggle = root.querySelector('[data-cppt-fokus-toggle]');
  var fokusPanel = root.querySelector('[data-cppt-fokus]');
  if (fokusToggle && fokusPanel) {
    fokusToggle.addEventListener('click', function () {
      var buka = fokusToggle.getAttribute('aria-expanded') !== 'true';
      fokusToggle.setAttribute('aria-expanded', buka ? 'true' : 'false');
      fokusPanel.hidden = !buka;
    });
  }
})();
