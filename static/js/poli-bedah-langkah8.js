/*
 * Layar Langkah 8 Poli Bedah: pilihan profesi, tab, catatan asuhan, dan diagnosis medis.
 *
 * Catatan asuhan dan diagnosis disimpan lewat rutenya sendiri, bukan draf langkah. Halaman tidak
 * pernah dimuat ulang: hanya daftar yang berubah yang ditukar, sehingga isian lain yang belum
 * disimpan tetap ada. Semua teks dibuat dengan textContent.
 */
(function () {
  'use strict';

  var layar = document.querySelector('[data-l8]');
  var root = document.querySelector('[data-poli-root]');
  if (!layar || !root) return;

  function semua(induk, pemilih) {
    return Array.prototype.slice.call(induk.querySelectorAll(pemilih));
  }

  function buat(tag, kelas, teks) {
    var node = document.createElement(tag);
    if (kelas) node.className = kelas;
    if (teks !== undefined) node.textContent = teks;
    return node;
  }

  function status(node, pesan, galat) {
    if (!node) return;
    node.textContent = pesan;
    node.style.color = galat ? 'var(--danger)' : 'var(--success)';
  }

  function kirim(url, isi) {
    var token = document.querySelector('input[name="csrfmiddlewaretoken"]');
    return fetch(url, {
      method: 'POST',
      credentials: 'same-origin',
      headers: {
        'Content-Type': 'application/json',
        'Accept': 'application/json',
        'X-CSRFToken': token ? token.value : ''
      },
      body: JSON.stringify(isi)
    }).then(function (response) {
      return response.json().then(function (data) { return { ok: response.ok, data: data }; });
    });
  }

  function ambil(url) {
    // Saran hanya bantuan: galat jaringan tidak menghentikan pengisian.
    return fetch(url, { credentials: 'same-origin' })
      .then(function (response) { return response.ok ? response.json() : null; })
      .catch(function () { return null; });
  }

  /* Ambil ulang halaman dan tukar hanya bagian yang disebut. */
  function segarkan(pemilih, pesanNode) {
    return fetch(window.location.href, { credentials: 'same-origin' })
      .then(function (response) {
        if (!response.ok) throw new Error('halaman');
        return response.text();
      })
      .then(function (html) {
        var baru = new DOMParser().parseFromString(html, 'text/html');
        pemilih.forEach(function (satu) {
          var lama = layar.querySelector(satu);
          var pengganti = baru.querySelector(satu);
          if (!lama || !pengganti) throw new Error('bagian');
          lama.replaceWith(document.importNode(pengganti, true));
        });
      })
      .catch(function () {
        status(pesanNode, 'Tersimpan. Muat ulang halaman untuk melihat daftar terbaru.', false);
      });
  }

  var BELUM_DITINJAU = ' (perlu verifikasi)';

  function datalist(node, baris) {
    if (!node) return;
    node.textContent = '';
    baris.forEach(function (satu) {
      var opsi = document.createElement('option');
      opsi.value = satu.kode || '';
      opsi.label = (satu.label || satu.nama || '') + (satu.perlu_verifikasi ? BELUM_DITINJAU : '');
      node.appendChild(opsi);
    });
  }

  function tunda(fungsi) {
    var penunda = null;
    return function (target) {
      window.clearTimeout(penunda);
      penunda = window.setTimeout(function () { fungsi(target); }, 250);
    };
  }

  // Isian di luar draf langkah tidak boleh menandai formulir langkah berubah, dan Enter di
  // kolom teks tidak boleh mengirim formulir langkah.
  semua(layar, '[data-l8-luar-draf]').forEach(function (node) {
    ['input', 'change'].forEach(function (jenis) {
      node.addEventListener(jenis, function (event) { event.stopPropagation(); });
    });
    node.addEventListener('keydown', function (event) {
      if (event.key === 'Enter' && event.target.tagName === 'INPUT') event.preventDefault();
    });
  });

  /* ── Pilihan profesi, tab, metode input ──────────────────────────────── */
  var tab = semua(layar, '[data-l8-tab]');
  var panel = semua(layar, '[data-l8-panel]');
  var pilihan = layar.querySelector('[data-l8-profesi]');
  var petunjukProfesi = layar.querySelector('[data-l8-profesi-hint]');

  function pilihTab(kode) {
    tab.forEach(function (node) {
      var aktif = node.getAttribute('data-l8-tab') === kode;
      node.setAttribute('aria-selected', aktif ? 'true' : 'false');
      node.tabIndex = aktif ? 0 : -1;
    });
    panel.forEach(function (node) { node.hidden = node.getAttribute('data-l8-panel') !== kode; });
  }

  tab.forEach(function (node, urutan) {
    node.addEventListener('click', function () { pilihTab(node.getAttribute('data-l8-tab')); });
    node.addEventListener('keydown', function (event) {
      var geser = { ArrowRight: 1, ArrowLeft: -1 }[event.key];
      if (!geser) return;
      var berikut = tab[(urutan + geser + tab.length) % tab.length];
      event.preventDefault();
      pilihTab(berikut.getAttribute('data-l8-tab'));
      berikut.focus();
    });
  });

  pilihan.addEventListener('change', function () {
    var opsi = pilihan.options[pilihan.selectedIndex];
    var kode = opsi.value;
    petunjukProfesi.textContent = opsi.getAttribute('data-l8-bisa')
      ? 'Anda dapat mengisi bagian ' + opsi.textContent.trim() + '.'
      : 'Hanya baca. Diisi oleh ' + opsi.getAttribute('data-l8-pengisi') + '.';
    var tujuan = layar.querySelector('[data-l8-lapis="' + (kode === 'DOKTER' ? 1 : 2) + '"]');
    if (kode !== 'DOKTER') {
      pilihTab(kode);
      var tombol = root.querySelector('[data-poli-layer-mode="L12"]');
      if (tujuan.hidden && tombol) tombol.click();
    }
    tujuan.scrollIntoView({ block: 'start' });
  });

  // Bantuan AI tetap memakai pencarian master: draf usulan disunting dari sana.
  function modeMaster() { return layar.getAttribute('data-l8-mode') !== 'MANUAL'; }

  // Metode Manual melepas saran master; metode lain memasangnya kembali.
  function pasangSaran(induk) {
    semua(induk, '[data-l8-ref]').forEach(function (input) {
      var daftar = input.getAttribute('list') || input.getAttribute('data-l8-list');
      input.setAttribute('data-l8-list', daftar);
      if (modeMaster()) input.setAttribute('list', daftar);
      else input.removeAttribute('list');
    });
    semua(induk, '[data-l8-usulan]').forEach(function (node) {
      node.hidden = !modeMaster() || !node.childNodes.length;
    });
  }

  semua(layar, '[data-poli-mode]').forEach(function (tombol) {
    tombol.addEventListener('click', function () {
      var mode = tombol.getAttribute('data-poli-mode');
      if (tombol.disabled || mode === layar.getAttribute('data-l8-mode')) return;
      layar.setAttribute('data-l8-mode', mode);
      pasangSaran(layar);
      // Beralih ke Manual atau Master berarti tidak memakai draf usulan.
      if (mode !== 'AI') buangDraf();
    });
  });

  /* ── Catatan asuhan ──────────────────────────────────────────────────── */
  var masterUrl = layar.getAttribute('data-l8-master-url');
  var kamus = {};
  var belum = {};

  function ingat(master, baris) {
    kamus[master] = kamus[master] || {};
    belum[master] = belum[master] || {};
    baris.forEach(function (satu) {
      kamus[master][satu.kode] = satu.label || satu.nama;
      belum[master][satu.kode] = !!satu.perlu_verifikasi;
    });
  }

  function kodeDariNama(master, teks) {
    var cari = teks.toLowerCase();
    return Object.keys(kamus[master] || {}).filter(function (kode) {
      return String(kamus[master][kode]).toLowerCase() === cari;
    })[0];
  }

  /* Nama butir master yang sedang tertulis di satu kolom rujukan, bila dikenal. */
  function namaRujukan(input) {
    var nilai = input.value.trim();
    return nilai === input.getAttribute('data-l8-awal')
      ? input.getAttribute('data-l8-nama')
      : (kamus[input.getAttribute('data-l8-ref')] || {})[nilai];
  }

  /* Gizi: kalimat PES seperti yang akan disusun server saat disimpan. */
  function pratinjauPes(form) {
    var node = form && form.querySelector('[data-l8-pes]');
    if (!node) return;
    var bagian = ['diagnosis', 'etiologi', 'tanda_gejala'].map(function (kunci) {
      return form.querySelector('[data-l8-kunci="' + kunci + '"]').value.trim();
    });
    bagian[0] = namaRujukan(form.querySelector('[data-l8-kunci="diagnosis"]')) || bagian[0];
    node.textContent = bagian.every(Boolean)
      ? bagian[0] + ' berkaitan dengan ' + bagian[1] + ' ditandai dengan ' + bagian[2] : '';
  }

  function tulisTerpilih(input) {
    var wadah = input.closest('.poli-l8-siki') || input.closest('.pj-field');
    var node = wadah && wadah.querySelector('[data-l8-terpilih]');
    if (!node) return;
    var nilai = input.value.trim();
    var nama = namaRujukan(input);
    var tanda = (belum[input.getAttribute('data-l8-ref')] || {})[nilai] ? BELUM_DITINJAU : '';
    node.textContent = nama && nama !== nilai ? 'Terpilih: ' + nama + tanda : '';
  }

  var cariMaster = tunda(function (input) {
    var master = input.getAttribute('data-l8-ref');
    if (!modeMaster() || input.getAttribute('data-l8-kosong')) return;
    var url = masterUrl + '?jenis=' + encodeURIComponent(master) +
      '&q=' + encodeURIComponent(input.value.trim());
    ambil(url).then(function (data) {
      if (!data) return;
      ingat(master, data.hasil);
      // Nilai yang sudah berupa satu kode tidak mengganti daftar yang sedang dipilih.
      datalist(document.getElementById(input.getAttribute('data-l8-list')), data.hasil);
      tulisTerpilih(input);
      pratinjauPes(input.closest('[data-l8-form]'));
    });
  });

  function tombolUsulan(form, jenis, baris) {
    var wadah = form.querySelector('[data-l8-usulan="' + jenis + '"]');
    if (!wadah) return;
    wadah.textContent = '';
    if (baris.length) wadah.appendChild(buat('span', 'poli-hint', 'Usulan pemetaan 3S:'));
    baris.forEach(function (satu) {
      var tombol = buat('button', 'btn btn-sm btn-outline-secondary', satu.kode + ' ' + satu.nama);
      tombol.type = 'button';
      tombol.setAttribute('data-l8-pakai', satu.kode);
      wadah.appendChild(tombol);
    });
    wadah.hidden = !modeMaster() || !baris.length;
  }

  var nomorUsulan = 0;

  /* Buang usulan dan pesan milik diagnosis sebelumnya; balasan yang masih di jalan diabaikan. */
  function lupakanUsulan(form) {
    var pesan = form.querySelector('[data-l8-pemetaan]');
    if (!pesan) return;
    nomorUsulan += 1;
    pesan.textContent = '';
    tombolUsulan(form, 'slki', []);
    tombolUsulan(form, 'siki', []);
  }

  function mintaUsulan(form, kode) {
    lupakanUsulan(form);
    if (!kode) return;
    var nomor = nomorUsulan;
    var pesan = form.querySelector('[data-l8-pemetaan]');
    var url = layar.getAttribute('data-l8-usulan-url') + '?sdki=' + encodeURIComponent(kode);
    ambil(url).then(function (data) {
      if (nomor !== nomorUsulan) return;
      if (!data) {
        pesan.textContent = 'Usulan pemetaan 3S gagal dimuat. Pilih luaran dan intervensi dari master.';
        return;
      }
      ingat('slki', data.slki);
      ingat('siki', data.siki);
      tombolUsulan(form, 'slki', data.slki);
      tombolUsulan(form, 'siki', data.siki);
      // Tanpa usulan tidak ada tombol; sebabnya dikatakan saat mengetik, juga pada metode Manual.
      if (!data.slki.length) {
        pesan.textContent = data.sdki
          ? 'Pemetaan 3S untuk diagnosis ini belum tersedia.'
          : 'Kode SDKI belum ada di master; usulan luaran dan intervensi tidak tersedia.';
      }
    });
  }

  function barisSiki(form, butir) {
    var wadah = form.querySelector('[data-l8-siki]');
    var baris = form.querySelector('[data-l8-siki-baris]').content.firstElementChild.cloneNode(true);
    wadah.appendChild(baris);
    var input = baris.querySelector('[data-l8-ref]');
    if (butir) {
      baris.querySelector('[data-l8-siki-jenis]').value = butir.jenis || '';
      setRujukan(input, butir.kode, butir.nama);
    }
    pasangSaran(baris);
    return input;
  }

  function setRujukan(input, kode, nama) {
    input.value = kode || nama || '';
    input.setAttribute('data-l8-awal', input.value);
    input.setAttribute('data-l8-kode', kode || '');
    input.setAttribute('data-l8-nama', nama || '');
    tulisTerpilih(input);
  }

  /* (kode, nama) yang dikirim untuk satu kolom rujukan master. */
  function rujukan(input) {
    var nilai = input.value.trim();
    if (nilai && nilai === input.getAttribute('data-l8-awal')) {
      return { kode: input.getAttribute('data-l8-kode'), nama: input.getAttribute('data-l8-nama') };
    }
    if (input.getAttribute('data-l8-kosong')) return { kode: '', nama: nilai };
    return { kode: kodeDariNama(input.getAttribute('data-l8-ref'), nilai) || nilai, nama: '' };
  }

  function kosongkan(form) {
    semua(form, 'input, textarea, select').forEach(function (node) {
      if (node.tagName === 'SELECT') node.selectedIndex = 0;
      else node.value = '';
      if (node.tagName === 'TEXTAREA') node.style.height = '';
      ['data-l8-awal', 'data-l8-kode', 'data-l8-nama'].forEach(function (atribut) {
        node.removeAttribute(atribut);
      });
    });
    semua(form, '[data-l8-terpilih]').forEach(function (node) { node.textContent = ''; });
    lupakanUsulan(form);
    if (form.querySelector('[data-l8-siki]')) {
      form.querySelector('[data-l8-siki]').textContent = '';
      barisSiki(form);
    }
    bersihkanGalat(form);
    ['data-l8-pk', 'data-l8-versi', 'data-l8-sumber', 'data-poli-unsaved'].forEach(function (atribut) {
      form.removeAttribute(atribut);
    });
    lepasPenandaDraf(form);
    form.querySelector('[data-l8-form-judul]').textContent = 'Tambah catatan';
    form.querySelector('[data-l8-batal]').hidden = true;
    pratinjauPes(form);
  }

  function isiFormulir(form, data) {
    kosongkan(form);
    var isi = data.isi || {};
    form.setAttribute('data-l8-pk', data.pk);
    form.setAttribute('data-l8-versi', data.versi);
    form.setAttribute('data-l8-sumber', data.sumber);
    semua(form, '[data-l8-kunci]').forEach(function (node) {
      var kunci = node.getAttribute('data-l8-kunci');
      var rujuk = node.getAttribute('data-l8-ref');
      if (kunci === 'siki') return;
      if (kunci === 'diagnosis') {
        if (rujuk) setRujukan(node, data.kode, data.nama);
        else node.value = data.nama;
      } else if (kunci === 'slki') {
        setRujukan(node, isi.slki_kode, isi.slki_nama);
      } else if (kunci === 'masalah') {
        setRujukan(node, isi.masalah, data.nama);
      } else if (kunci === 'penyebab') {
        setRujukan(node, isi.penyebab, isi.penyebab_nama);
      } else {
        node.value = kunci === 'status' ? data.status : (isi[kunci] || '');
      }
    });
    if (form.querySelector('[data-l8-siki]')) {
      form.querySelector('[data-l8-siki]').textContent = '';
      (isi.siki && isi.siki.length ? isi.siki : [null]).forEach(function (butir) {
        barisSiki(form, butir);
      });
    }
    form.querySelector('[data-l8-form-judul]').textContent = 'Ubah catatan';
    form.querySelector('[data-l8-batal]').hidden = false;
    pratinjauPes(form);
    var pertama = form.querySelector('[data-l8-kunci]');
    pertama.focus();
    form.scrollIntoView({ block: 'start' });
  }

  function susunKiriman(form) {
    var data = { kode: '', nama: '', isi: {} };
    var utama = null;
    semua(form, '[data-l8-kunci]').forEach(function (node) {
      var kunci = node.getAttribute('data-l8-kunci');
      var rujuk = node.getAttribute('data-l8-ref');
      var nilai;
      if (kunci === 'diagnosis') {
        utama = node;
        nilai = rujuk ? rujukan(node) : { kode: '', nama: node.value.trim() };
        data.kode = nilai.kode;
        data.nama = nilai.nama;
      } else if (kunci === 'slki') {
        nilai = rujukan(node);
        data.isi.slki_kode = nilai.kode;
        data.isi.slki_nama = nilai.nama;
      } else if (kunci === 'siki') {
        data.isi.siki = semua(node, '.poli-l8-siki').map(function (baris) {
          var input = baris.querySelector('[data-l8-ref]');
          var butir = input.value.trim() ? rujukan(input) : { kode: '', nama: '' };
          butir.jenis = baris.querySelector('[data-l8-siki-jenis]').value;
          return butir;
        }).filter(function (butir) { return butir.kode || butir.nama || butir.jenis; });
      } else if (kunci === 'status') {
        data.status = node.value;
      } else {
        // DRP menyimpan kode (atau teks bila master kosong) langsung di isi.
        if (kunci === 'masalah') utama = node;
        nilai = node.value.trim();
        if (rujuk && nilai && !node.getAttribute('data-l8-kosong') &&
            nilai !== node.getAttribute('data-l8-awal')) {
          nilai = kodeDariNama(rujuk, nilai) || nilai;
        }
        data.isi[kunci] = nilai;
      }
    });
    // Sumber: tidak berubah tetap seperti tersimpan; pilihan master hanya pada metode Master.
    var berMaster = utama && utama.getAttribute('data-l8-ref') && !utama.getAttribute('data-l8-kosong');
    var tetap = berMaster && utama.value.trim() === utama.getAttribute('data-l8-awal');
    data.sumber = !berMaster ? 'MANUAL'
      : tetap ? form.getAttribute('data-l8-sumber') : (modeMaster() ? 'MASTER' : 'MANUAL');
    // Draf AI hanya berlaku bila diagnosisnya masih yang disarankan; server memeriksa tiketnya.
    var tiket = form.getAttribute('data-l8-ai-tiket');
    if (tiket && data.kode === form.getAttribute('data-l8-ai-kode')) {
      data.sumber = 'AI';
      data.ai_ticket = tiket;
    }
    var kiriman = { profesi: form.getAttribute('data-l8-form'), data: data };
    if (form.getAttribute('data-l8-pk')) {
      kiriman.pk = Number(form.getAttribute('data-l8-pk'));
      kiriman.versi = form.getAttribute('data-l8-versi');
    }
    return kiriman;
  }

  /* Lepas tanda galat; keterangan tetap isian terhubung lagi. */
  function lepasGalat(node) {
    node.removeAttribute('aria-invalid');
    var keterangan = node.getAttribute('data-l8-ket');
    if (keterangan) node.setAttribute('aria-describedby', keterangan);
    else node.removeAttribute('aria-describedby');
  }

  function bersihkanGalat(form) {
    semua(form, '[data-l8-galat]').forEach(function (node) {
      node.textContent = '';
      node.hidden = true;
    });
    semua(form, '[aria-invalid]').forEach(lepasGalat);
  }

  /* Galat per isian di bawah kolomnya; yang tanpa kolom masuk baris status. */
  function tampilGalat(form, data) {
    var peta = { nama: 'diagnosis', kode: 'diagnosis', slki_nama: 'slki', slki_kode: 'slki' };
    var lain = [];
    var pertama = null;
    Object.keys(data.fields || {}).forEach(function (kunci) {
      var tujuan = peta[kunci] || kunci;
      if (form.getAttribute('data-l8-form') === 'FARMASI' && tujuan === 'diagnosis') tujuan = 'masalah';
      var node = form.querySelector('[data-l8-galat="' + tujuan + '"]');
      var pesan = [].concat(data.fields[kunci]).join(' ');
      if (!node) {
        lain.push(pesan);
        return;
      }
      node.textContent = node.textContent ? node.textContent + ' ' + pesan : pesan;
      node.hidden = false;
      var kolom = node.closest('.pj-field').querySelector('input, select, textarea');
      if (kolom) {
        kolom.setAttribute('aria-invalid', 'true');
        kolom.setAttribute('aria-describedby', node.id);
        pertama = pertama || kolom;
      }
    });
    var ringkas = pertama ? 'Periksa isian yang ditandai.' : (data.error || 'Catatan ditolak.');
    status(form.querySelector('[data-l8-status]'), lain.length ? lain.join(' ') : ringkas, true);
    if (pertama) pertama.focus();
  }

  /* Isian yang diperbaiki tidak lagi menampilkan galat lamanya. */
  function hapusGalat(kolom) {
    var wadah = kolom.closest('.pj-field');
    if (!wadah) return;
    var pesan = wadah.querySelector('[data-l8-galat]');
    if (pesan) {
      pesan.textContent = '';
      pesan.hidden = true;
    }
    semua(wadah, '[aria-invalid]').forEach(lepasGalat);
  }

  // Tombol kartu membawa penanda versi saat dimuat: dikunci sampai daftarnya segar lagi.
  function kunciKartu(profesi, terkunci) {
    semua(layar, '[data-l8-daftar="' + profesi + '"] [data-l8-butir] button').forEach(function (node) {
      node.disabled = terkunci;
    });
  }

  function segarkanProfesi(profesi, pesanNode) {
    return segarkan(['[data-l8-daftar="' + profesi + '"]', '[data-l8-ringkasan]'], pesanNode);
  }

  // Selama menyimpan, isian panel dikunci supaya ketikan baru tidak ikut terhapus sesudahnya.
  function kunciIsian(form) {
    var wadah = form.closest('[data-l8-panel]') || form;
    var dikunci = semua(wadah, 'input, textarea, select, button').filter(function (node) {
      return !node.disabled && !node.readOnly;
    });
    function atur(terkunci) {
      dikunci.forEach(function (node) {
        if (node.tagName === 'INPUT' || node.tagName === 'TEXTAREA') node.readOnly = terkunci;
        else node.disabled = terkunci;
      });
    }
    form.setAttribute('data-l8-menyimpan', '');
    atur(true);
    return function () {
      form.removeAttribute('data-l8-menyimpan');
      atur(false);
    };
  }

  semua(layar, '[data-l8-form]').forEach(function (form) {
    var profesi = form.getAttribute('data-l8-form');
    var pesan = form.querySelector('[data-l8-status]');
    var simpan = form.querySelector('[data-l8-simpan]');
    if (form.querySelector('[data-l8-siki]')) barisSiki(form);

    // Formulir baru yang dikosongkan lagi bukan isian yang belum disimpan.
    function tandai() {
      var terisi = form.getAttribute('data-l8-pk') ||
        semua(form, 'input, textarea').some(function (node) { return node.value.trim(); }) ||
        semua(form, 'select').some(function (node) { return node.selectedIndex > 0; });
      if (terisi) form.setAttribute('data-poli-unsaved', form.getAttribute('data-l8-label'));
      else form.removeAttribute('data-poli-unsaved');
    }
    form.addEventListener('input', function (event) {
      tandai();
      hapusGalat(event.target);
      if (event.target.getAttribute('data-l8-ref')) {
        tulisTerpilih(event.target);
        cariMaster(event.target);
      }
      pratinjauPes(form);
    });
    form.addEventListener('change', function (event) {
      tandai();
      hapusGalat(event.target);
      var input = event.target;
      if (input.getAttribute('data-l8-ref') === 'sdki' && !input.getAttribute('data-l8-kosong')) {
        mintaUsulan(form, rujukan(input).kode);
      }
    });
    form.addEventListener('focusin', function (event) {
      if (event.target.getAttribute('data-l8-ref')) cariMaster(event.target);
    });
    form.addEventListener('click', function (event) {
      var tombol = event.target.closest('button');
      if (!tombol) return;
      if (tombol.hasAttribute('data-l8-siki-tambah')) {
        barisSiki(form).focus();
        tandai();
      } else if (tombol.hasAttribute('data-l8-siki-hapus')) {
        tombol.closest('.poli-l8-siki').remove();
        if (!form.querySelector('.poli-l8-siki')) barisSiki(form);
        tandai();
      } else if (tombol.hasAttribute('data-l8-pakai')) {
        var kode = tombol.getAttribute('data-l8-pakai');
        var input;
        if (tombol.closest('[data-l8-usulan]').getAttribute('data-l8-usulan') === 'slki') {
          input = form.querySelector('[data-l8-kunci="slki"]');
        } else {
          input = semua(form, '[data-l8-ref="siki"]').filter(function (node) {
            return !node.value;
          })[0] || barisSiki(form);
        }
        input.value = kode;
        tulisTerpilih(input);
        tandai();
      } else if (tombol.hasAttribute('data-l8-batal')) {
        kosongkan(form);
        status(pesan, '', false);
      } else if (tombol.hasAttribute('data-l8-buang-draf')) {
        buangDraf();
      } else if (tombol === simpan) {
        bersihkanGalat(form);
        status(pesan, 'Menyimpan catatan…', false);
        kunciKartu(profesi, true);
        var kiriman = susunKiriman(form);
        var bukaIsian = kunciIsian(form);
        kirim(layar.getAttribute('data-l8-simpan-url'), kiriman)
          .then(function (hasil) {
            bukaIsian();
            if (!hasil.ok) {
              kunciKartu(profesi, false);
              tampilGalat(form, hasil.data);
              return null;
            }
            kosongkan(form);
            status(pesan, 'Catatan tersimpan.', false);
            return segarkanProfesi(profesi, pesan);
          })
          .catch(function () {
            bukaIsian();
            kunciKartu(profesi, false);
            status(pesan, 'Gagal menghubungi server.', true);
          });
      }
    });
  });

  // Daftar ditukar setelah menyimpan, jadi tombol barisnya didengar dari atas.
  layar.addEventListener('click', function (event) {
    var tombol = event.target.closest('button');
    var kartu = tombol && tombol.closest('[data-l8-butir]');
    if (!kartu) return;
    var profesi = kartu.closest('[data-l8-daftar]').getAttribute('data-l8-daftar');
    var form = layar.querySelector('[data-l8-form="' + profesi + '"]');
    var data = JSON.parse(kartu.querySelector('script').textContent);
    var isian = kartu.querySelector('[data-l8-tarik-isian]');
    var pesan = kartu.querySelector('[data-l8-tarik-status]');
    if (tombol.hasAttribute('data-l8-ubah')) {
      if (form.hasAttribute('data-poli-unsaved') &&
          !window.confirm('Isian yang belum disimpan di formulir ini akan diganti. Lanjutkan?')) return;
      isiFormulir(form, data);
    } else if (tombol.hasAttribute('data-l8-tarik-buka')) {
      isian.hidden = false;
      isian.querySelector('[data-l8-alasan]').focus();
    } else if (tombol.hasAttribute('data-l8-tarik-batal')) {
      isian.hidden = true;
    } else if (tombol.hasAttribute('data-l8-tarik')) {
      status(pesan, 'Menarik catatan…', false);
      kunciKartu(profesi, true);
      kirim(layar.getAttribute('data-l8-hapus-url'), {
        pk: data.pk, versi: data.versi, alasan: isian.querySelector('[data-l8-alasan]').value
      }).then(function (hasil) {
        if (!hasil.ok) {
          kunciKartu(profesi, false);
          var galat = hasil.data.fields || {};
          status(pesan, [].concat(galat.alasan || galat.pk || hasil.data.error).join(' '), true);
          return null;
        }
        if (form.getAttribute('data-l8-pk') === String(data.pk)) kosongkan(form);
        var baris = form.querySelector('[data-l8-status]');
        status(baris, 'Catatan ditarik.', false);
        return segarkanProfesi(profesi, baris);
      }).catch(function () {
        kunciKartu(profesi, false);
        status(pesan, 'Gagal menghubungi server.', true);
      });
    }
  });

  pasangSaran(layar);

  /* ── Data pengkajian dan draf AI untuk asuhan keperawatan ────────────── */
  var formPerawat = layar.querySelector('[data-l8-form="PERAWAT"]');

  // Draf usulan hanya mengisi formulir; tersimpan setelah perawat menekan Simpan.
  function pakaiSaran(saran, tiket) {
    if (formPerawat.hasAttribute('data-l8-menyimpan')) {
      status(formPerawat.querySelector('[data-l8-status]'),
        'Catatan sedang disimpan. Pakai draf usulan sesudah selesai.', true);
      return;
    }
    var sdki = formPerawat.querySelector('[data-l8-kunci="diagnosis"]');
    var slki = formPerawat.querySelector('[data-l8-kunci="slki"]');
    var terisi = [sdki, slki].concat(semua(formPerawat, '[data-l8-ref="siki"]'))
      .some(function (input) { return input.value.trim(); });
    if (formPerawat.getAttribute('data-l8-pk')) {
      // Catatan tersimpan tidak pernah ditimpa draf.
      var diubah = sdki.getAttribute('data-l8-nama') || sdki.getAttribute('data-l8-awal');
      if (!window.confirm('Catatan "' + diubah + '" sedang diubah. Draf usulan diisikan sebagai ' +
        'catatan baru; catatan itu tetap seperti tersimpan dan perubahan yang belum disimpan ' +
        'dibuang. Lanjutkan?')) return;
      kosongkan(formPerawat);
    } else if (terisi && !window.confirm(
      'Diagnosis, luaran, dan intervensi yang sudah terisi akan diganti draf usulan. Lanjutkan?')) return;
    function isi(input, butir) {
      ingat(input.getAttribute('data-l8-ref'), [butir]);
      input.value = butir.kode;
      tulisTerpilih(input);
    }
    isi(sdki, saran.sdki);
    isi(slki, saran.slki);
    formPerawat.querySelector('[data-l8-siki]').textContent = '';
    saran.siki.forEach(function (butir) { isi(barisSiki(formPerawat), butir); });
    formPerawat.setAttribute('data-l8-ai-tiket', tiket);
    formPerawat.setAttribute('data-l8-ai-kode', saran.sdki.kode);
    formPerawat.setAttribute('data-l8-ai-slki', saran.slki.kode);
    formPerawat.setAttribute('data-l8-ai-siki',
      saran.siki.map(function (butir) { return butir.kode; }).join(','));
    formPerawat.querySelector('[data-l8-buang-draf]').hidden = false;
    sdki.dispatchEvent(new Event('change', { bubbles: true }));
    status(formPerawat.querySelector('[data-l8-status]'),
      'Draf usulan AI diisikan. Lengkapi ekspektasi, kriteria atau target waktu, dan jenis ' +
      'intervensi, lalu tinjau sebelum menyimpan.', false);
    formPerawat.scrollIntoView({ block: 'start' });
  }

  function lepasPenandaDraf(form) {
    ['data-l8-ai-tiket', 'data-l8-ai-kode', 'data-l8-ai-slki', 'data-l8-ai-siki'].forEach(function (atribut) {
      form.removeAttribute(atribut);
    });
    var tombol = form.querySelector('[data-l8-buang-draf]');
    if (tombol) tombol.hidden = true;
  }

  // Lepas tiket dan isian yang masih sama dengan draf; ketikan perawat tetap.
  function buangDraf() {
    var form = formPerawat;
    if (!form || form.hasAttribute('data-l8-menyimpan') || !form.getAttribute('data-l8-ai-tiket')) return;
    var siki = form.getAttribute('data-l8-ai-siki').split(',');
    [['diagnosis', 'data-l8-ai-kode'], ['slki', 'data-l8-ai-slki']].forEach(function (pasangan) {
      var input = form.querySelector('[data-l8-kunci="' + pasangan[0] + '"]');
      if (input.value.trim() !== form.getAttribute(pasangan[1])) return;
      input.value = '';
      ['data-l8-awal', 'data-l8-kode', 'data-l8-nama'].forEach(function (atribut) {
        input.removeAttribute(atribut);
      });
      tulisTerpilih(input);
    });
    semua(form, '.poli-l8-siki').forEach(function (baris) {
      if (siki.indexOf(baris.querySelector('[data-l8-ref]').value.trim()) >= 0) baris.remove();
    });
    if (!form.querySelector('.poli-l8-siki')) barisSiki(form);
    lupakanUsulan(form);
    lepasPenandaDraf(form);
    bersihkanGalat(form);
    // Memperbarui penanda isian yang belum disimpan.
    form.dispatchEvent(new Event('input', { bubbles: true }));
    status(form.querySelector('[data-l8-status]'),
      'Draf usulan dibuang. Data, kriteria, dan isian lain tetap.', false);
  }

  function ambilDataPengkajian() {
    var pesan = layar.querySelector('[data-l8-data-status]');
    var data = JSON.parse(document.getElementById('l8-data-pengkajian').textContent);
    var ganti = ['data_mayor', 'data_minor'].map(function (kunci) {
      return { input: formPerawat.querySelector('[data-l8-kunci="' + kunci + '"]'), teks: data[kunci] };
    }).filter(function (satu) { return satu.teks && satu.input.value.trim() !== satu.teks; });
    if (!data.data_mayor && !data.data_minor) {
      status(pesan, 'Belum ada pilihan atau tanda vital pengkajian untuk diambil.', true);
      return;
    }
    var tertimpa = ganti.some(function (satu) { return satu.input.value.trim(); });
    if (tertimpa && !window.confirm(
      'Data mayor atau minor yang sudah diisi akan diganti. Lanjutkan?')) return;
    ganti.forEach(function (satu) {
      satu.input.value = satu.teks;
      // Seluruh isi terlihat supaya dapat diperiksa sebelum disimpan.
      satu.input.style.height = 'auto';
      satu.input.style.height = (satu.input.scrollHeight + 2) + 'px';
      satu.input.dispatchEvent(new Event('input', { bubbles: true }));
    });
    status(pesan, 'Data pengkajian diisikan. Periksa sebelum menyimpan.', false);
  }

  if (formPerawat) {
    document.addEventListener('poli:saran-keperawatan', function (event) {
      pakaiSaran(event.detail.saran, event.detail.ticket);
    });
    var tombolData = layar.querySelector('[data-l8-ambil-data]');
    if (tombolData) tombolData.addEventListener('click', ambilDataPengkajian);
  }

  /* ── Lapis 3: trigger alur lanjutan ─────────────────────────────────── */
  // Kalimat dokumen. Disimpan di sini, bukan di HTML, supaya penanda Cito tidak ikut
  // termuat pada kasus yang bukan Cito.
  var PEMICU = {
    KONSERVATIF: 'Mengarahkan ke rencana terapi medikamentosa/perawatan konservatif, intervensi keperawatan (SIKI), edukasi, dan jadwal kontrol.',
    BEDAH_MINOR: 'Mengaktifkan alur tindakan poli, penandaan lokasi bila perlu, informed consent tindakan minor, asuhan keperawatan peri-prosedural, dan pemakaian BMHP/tarif poli.',
    OPERASI_ELEKTIF: 'Mengaktifkan modul penjadwalan operasi elektif, persiapan pra-bedah/anestesi, rencana asuhan keperawatan pra-operasi, dan rencana rawat/masuk sesuai jadwal.',
    OPERASI_CITO: 'Mengaktifkan penanda Prioritas Tinggi / Cito, alur transfer/rawat inap segera, koordinasi IBS/anestesi darurat, serah terima asuhan keperawatan darurat, dan pencatatan persetujuan tindakan sesuai kondisi urgensi.'
  };
  var klasifikasi = document.getElementById('poli-field-klasifikasi_urgensi_bedah');
  var teksPemicu = layar.querySelector('[data-l8-pemicu-teks]');
  if (klasifikasi && teksPemicu) {
    var belumPilih = teksPemicu.textContent;
    var tulisPemicu = function () {
      teksPemicu.textContent = PEMICU[klasifikasi.value] || belumPilih;
    };
    klasifikasi.addEventListener('change', tulisPemicu);
    tulisPemicu();
  }
  var indikasi = document.getElementById('poli-field-indikasi_klasifikasi');
  if (indikasi) indikasi.setAttribute('aria-describedby', 'l8-indikasi-ket');

  layar.addEventListener('click', function (event) {
    if (!event.target.closest('[data-l8-ke-siki]')) return;
    event.preventDefault();
    pilihTab('PERAWAT');
    document.getElementById('l8-lapis2').scrollIntoView({ block: 'start' });
    document.getElementById('l8-tab-PERAWAT').focus({ preventScroll: true });
  });

  // "Terpilih", tautan Langkah 9, dan pencatat mengikuti draf langkah yang baru disimpan.
  var formulirLangkah = document.getElementById('poli-step-form');
  if (formulirLangkah) {
    formulirLangkah.addEventListener('poli:draf-tersimpan', function () {
      segarkan(['[data-l8-klasifikasi]', '[data-l8-tautan]', '[data-l8-stempel-medis]',
        '[data-l8-stempel-klasifikasi]'], layar.querySelector('[data-l8-pemicu-status]'));
    });
  }

  /* ── Diagnosis medis ─────────────────────────────────────────────────── */
  var diagnosis = layar.querySelector('[data-poli-diagnosis]');
  var urlIcd = diagnosis.getAttribute('data-icd10-url');
  var kelompok = document.getElementById('poli-field-diagnosis_utama_bedah');
  var pesanDaftar = layar.querySelector('[data-l8-dx-status]');

  function kelompokUntuk(input) {
    var utama = input.closest('[data-l8-dx-tambah="utama"]');
    return utama && kelompok ? kelompok.value : '';
  }

  var cariIcd = tunda(function (input) {
    var q = input.value.trim();
    var grup = kelompokUntuk(input);
    var daftar = document.getElementById(input.getAttribute('list'));
    if (q.length < 2 && (!grup || grup === 'LAINNYA')) {
      datalist(daftar, []);
      return;
    }
    var url = urlIcd + '?kategori=' + encodeURIComponent(grup) + '&q=' + encodeURIComponent(q);
    ambil(url).then(function (data) { if (data) datalist(daftar, data); });
  });

  semua(layar, '[data-l8-dx-cari]').forEach(function (input) {
    input.addEventListener('input', function () { cariIcd(input); });
    input.addEventListener('focus', function () { cariIcd(input); });
  });
  if (kelompok) {
    kelompok.addEventListener('change', function () {
      var input = layar.querySelector('[data-l8-dx-tambah="utama"] [data-l8-dx-cari]');
      if (input) cariIcd(input);
    });
  }

  function idPermintaan() {
    if (window.crypto && window.crypto.randomUUID) return window.crypto.randomUUID();
    return 'xxxxxxxx-xxxx-4xxx-yxxx-xxxxxxxxxxxx'.replace(/[xy]/g, function (c) {
      var r = (Math.random() * 16) | 0;
      return (c === 'x' ? r : (r & 0x3) | 0x8).toString(16);
    });
  }

  /* Janji bernilai benar bila server menerima perubahan. */
  function aksiDiagnosis(changes, pesan, berhasil) {
    status(pesan, 'Menyimpan diagnosis…', false);
    return kirim(root.getAttribute('data-action-url'), {
      operation: 'diagnosis_set',
      fields: { changes: changes },
      version: Number(root.getAttribute('data-version') || 0),
      request_id: idPermintaan()
    }).then(function (hasil) {
      if (!hasil.ok) {
        var galat = hasil.data.fields
          ? Object.keys(hasil.data.fields).map(function (kunci) {
            return [].concat(hasil.data.fields[kunci]).join(' ');
          }).join(' ') : '';
        status(pesan, galat || hasil.data.error || 'Diagnosis ditolak.', true);
        return false;
      }
      var versi = String(Number(hasil.data.version));
      root.setAttribute('data-version', versi);
      var lencana = root.querySelector('[data-poli-version]');
      if (lencana) lencana.textContent = versi;
      status(pesan, berhasil, false);
      return segarkan(['[data-l8-dx-utama]', '[data-l8-dx-sekunder]'], pesan)
        .then(function () { return true; });
    }).catch(function () {
      status(pesan, 'Gagal menghubungi server.', true);
      return false;
    });
  }

  function buangSaranDiagnosis(kode) {
    delete diagnosis.dataset.aiTicket;
    delete diagnosis.dataset.aiCode;
    kode.value = '';
    var kotak = layar.querySelector('[data-poli-ai="diagnosis"]');
    var hasil = kotak.querySelector('[data-poli-ai-hasil]');
    hasil.textContent = '';
    hasil.hidden = true;
    kotak.querySelector('[data-poli-ai-info]').textContent =
      'Saran sudah tidak berlaku. Minta saran lagi, atau pilih kode sendiri.';
  }

  semua(layar, '[data-l8-dx-tambah]').forEach(function (wadah) {
    var utama = wadah.getAttribute('data-l8-dx-tambah') === 'utama';
    var kode = wadah.querySelector('[data-l8-dx-cari]');
    var teks = wadah.querySelector('[data-l8-dx-teks]');
    var tombol = wadah.querySelector('[data-l8-dx-tombol]');
    var pesan = wadah.querySelector('[data-l8-status]');
    var penanda = utama ? diagnosis : wadah;
    // Kotak pencarian yang dikosongkan lagi bukan isian yang belum disimpan.
    function tandaiIsian() {
      if (kode.value.trim() || teks.value.trim()) {
        penanda.setAttribute('data-poli-unsaved', 'Isian diagnosis');
      } else {
        penanda.removeAttribute('data-poli-unsaved');
      }
    }
    penanda.addEventListener('input', tandaiIsian);
    tombol.addEventListener('click', function () {
      var code = kode.value.trim();
      var text = teks.value.trim();
      if (!code && !text) {
        status(pesan, 'Isi kode diagnosis atau teks diagnosis.', true);
        return;
      }
      var baru = {
        op: 'upsert', temp_id: 'dx-' + idPermintaan(), ranah: 'MEDIS',
        mode: code ? 'MASTER' : 'MANUAL', code: code, text: text, is_primary: utama
      };
      // Saran AI hanya diterima bila kodenya masih sama; server memeriksa tiketnya lagi.
      if (utama && diagnosis.dataset.aiTicket && code && code === diagnosis.dataset.aiCode) {
        baru.mode = 'AI';
        baru.ai_ticket = diagnosis.dataset.aiTicket;
      }
      var changes = [];
      // Satu diagnosis utama: yang lama turun menjadi sekunder dalam permintaan yang sama.
      var lama = layar.querySelector('[data-l8-dx-utama]');
      if (utama && lama.getAttribute('data-l8-primary-id')) {
        changes.push({
          op: 'upsert', id: Number(lama.getAttribute('data-l8-primary-id')),
          mode: lama.getAttribute('data-l8-primary-mode'),
          code: lama.getAttribute('data-l8-primary-code') || '',
          text: lama.getAttribute('data-l8-primary-text') || '', is_primary: false
        });
      }
      changes.push(baru);
      var tiket = diagnosis.dataset.aiTicket;
      tombol.disabled = true;
      aksiDiagnosis(changes, pesan, 'Diagnosis tersimpan.').then(function (diterima) {
        tombol.disabled = false;
        if (!diterima) {
          // Galat server untuk tiket saran: "Kandidat AI kedaluwarsa atau tidak sesuai ...".
          if (baru.ai_ticket && pesan.textContent.indexOf('Kandidat AI') >= 0) {
            buangSaranDiagnosis(kode);
            tandaiIsian();
          }
          return;
        }
        // Yang diketik selagi menyimpan tetap; hanya nilai yang terkirim yang dikosongkan.
        if (kode.value.trim() === code) kode.value = '';
        if (teks.value.trim() === text) teks.value = '';
        if (utama && diagnosis.dataset.aiTicket === tiket) {
          delete diagnosis.dataset.aiTicket;
          delete diagnosis.dataset.aiCode;
        }
        tandaiIsian();
      });
    });
  });

  layar.addEventListener('click', function (event) {
    var tombol = event.target.closest('[data-l8-dx-hapus]');
    if (!tombol || !window.confirm(tombol.getAttribute('aria-label') + '?')) return;
    aksiDiagnosis([{ op: 'cancel', id: Number(tombol.getAttribute('data-l8-dx-hapus')) }],
      pesanDaftar, 'Diagnosis dihapus.');
  });
}());
