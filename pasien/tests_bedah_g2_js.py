"""Perilaku layar Task G2 (format CPPT, lanjutkan draf, tulisan tangan, baris e-Resep), dijalankan dengan node."""
import json
import subprocess
from pathlib import Path

from django.test import SimpleTestCase

# DOM tiruan seperlunya: tiap elemen menjawab selektor dari daftar yang diisi tes.
_DOM = r"""
const fs = require('fs'), vm = require('vm');
class El {
  constructor(attrs = {}, value = '') {
    this.attrs = {...attrs}; this.value = value; this.cari = {}; this.daftar = {}; this.anak = [];
    this.listeners = {}; this.hidden = false; this.disabled = false; this.textContent = ''; this.style = {};
    this.parentNode = {insertBefore() {}};
  }
  getContext() {
    const lukisan = this.lukisan = this.lukisan || [];
    return {beginPath() {}, stroke() {}, clearRect() { lukisan.push(['c']); },
            moveTo(x, y) { lukisan.push(['m', x, y]); }, lineTo(x, y) { lukisan.push(['l', x, y]); }};
  }
  getAttribute(n) { return n in this.attrs ? this.attrs[n] : null; }
  setAttribute(n, v) { this.attrs[n] = String(v); }
  removeAttribute(n) { delete this.attrs[n]; }
  hasAttribute(n) { return n in this.attrs; }
  querySelector(s) { return this.cari[s] || null; }
  querySelectorAll(s) { return this.daftar[s] || []; }
  addEventListener(n, f) { (this.listeners[n] = this.listeners[n] || []).push(f); }
  dispatchEvent() { return true; }
  appendChild(c) { this.anak.push(c); if (this.options) this.options.push(c); return c; }
  scrollIntoView() {}
  picu(n) { (this.listeners[n] || []).forEach(f => f({preventDefault() {}, target: this})); }
}
class Pilih extends El {
  constructor(opsi, value = '') { super({}, value); this.options = opsi; }
  get selectedIndex() { return this.options.findIndex(o => o.value === this.value); }
}
const tunggu = () => new Promise(r => setTimeout(r, 10));
function jalankan(berkas, root, ids = {}) {
  const kirim = [], dibuat = [];
  const document = {
    querySelector: s => s === '[data-poli-root]' ? root : root.querySelector(s),
    querySelectorAll: () => [], getElementById: id => ids[id] || null, documentElement: new El(),
    createElement: () => { const e = new El(); dibuat.push(e); return e; },
  };
  const fetch = (url, o) => {
    kirim.push(JSON.parse(o.body));
    return Promise.resolve({ok: true, status: 200, json: () => Promise.resolve(
      {version: 2, cppt_id: 7, note_version: 2, prescription_id: 5,
       jumlah_tersimpan: {'1': '6', '2': '6', '3': '6', '4': '6', '5': '7'}})});
  };
  const window = {confirm: () => true, setTimeout: () => 0, clearTimeout() {}, location: {reload() {}}};
  const konteks = vm.createContext({document, window, fetch, setInterval() {}, Event: class {},
    CustomEvent: class {}, navigator: {}, getComputedStyle: () => ({getPropertyValue: () => ''})});
  for (const f of [].concat(berkas)) vm.runInContext(fs.readFileSync(f, 'utf8'), konteks);
  kirim.dibuat = dibuat;
  return kirim;
}
"""

_CPPT = r"""
const opsi = (value, attrs) => new El(attrs, value);
const layanan = new Pilih([opsi('', {}), opsi('3', {'data-format': 'ADIME', 'data-beralih': '1',
                                                     'data-profesi': 'NUTRISIONIS'}),
                           opsi('4', {'data-format': 'SOAP', 'data-profesi': 'PERAWAT'})], AWAL);
const profesi = new Pilih([]), format = new Pilih([], 'ADIME'), pencatat = new Pilih([opsi('', {})]);
const bungkus = new El(); bungkus.hidden = true;
const bagian = {SOAP: new El({'data-cppt-format': 'SOAP'}), ADIME: new El({'data-cppt-format': 'ADIME'})};
const kolom = {};
for (const n of ['subjektif', 'objektif', 'asesmen', 'plan']) kolom[n] = new El({'data-cppt-field': n}, 'awal ' + n);
const gizi = new El({'data-cppt-field': 'asesmen_gizi'}, 'awal gizi');
const simpan = new El(), ttd = new El(), status = new El();
const tombol = new El({'data-cppt-lanjut': '7', 'data-note-version': '1', 'data-service': '4',
                       'data-format': 'SOAP', 'data-isi-id': 'cppt-isi-7'});
const form = new El();
const root = new El({'data-action-url': '/aksi', 'data-version': '1'});
root.cari = {'[data-poli-cppt-form]': form, '[data-cppt-service]': layanan, '[data-cppt-profesi]': profesi,
             '[data-cppt-format-select]': format, '[data-cppt-format-pilih]': bungkus,
             '[data-cppt-pencatat]': pencatat};
root.daftar = {'[data-cppt-format]': [bagian.SOAP, bagian.ADIME], '[data-cppt-lanjut]': [tombol],
               '[data-cppt-format="SOAP"] [data-cppt-field]': Object.values(kolom),
               '[data-cppt-format="ADIME"] [data-cppt-field]': [gizi]};
form.cari = {'[data-cppt-save]': simpan, '[data-cppt-sign]': ttd, '[data-poli-status]': status,
             '[data-cppt-pencatat]': pencatat};
form.daftar = {...root.daftar, '[data-cppt-save], [data-cppt-sign]': [simpan, ttd]};
for (const [n, e] of Object.entries(kolom)) form.cari['[data-cppt-format="SOAP"] [data-cppt-field="' + n + '"]'] = e;
const isi = {subjektif: 'S draf', objektif: 'O draf', asesmen: 'A draf', plan: 'P draf',
             goresan: {plan: [[[1, 2], [3, 4]]]}, instruksi: {pemberi_id: 9, pemberi_nama: 'dr. Uji'},
             kepatuhan_obat: {'55': {status: 'PATUH_PENUH', catatan: 'Obat sudah dihentikan.'}}};
const kirim = jalankan(['static/js/poli-input.js', 'static/js/poli-cppt.js'], root,
                       {'cppt-isi-7': {textContent: JSON.stringify(isi)}});
const layar = () => ({pilihan: !bungkus.hidden, soap: !bagian.SOAP.hidden, adime: !bagian.ADIME.hidden});
"""

_FORMAT = r"""
(async () => {
  const awal = layar();
  format.value = 'SOAP'; format.picu('change');
  const beralih = layar();
  simpan.picu('click'); await tunggu();
  console.log(JSON.stringify({awal, beralih, kirim: kirim[0]}));
})();
"""

_LANJUT = r"""
(async () => {
  const kanvas = kirim.dibuat.find(e => e.getAttribute('aria-label') === 'Kanvas tulisan tangan bagian P');
  const hapus = kirim.dibuat.filter(e => e.textContent === 'Hapus tulisan')[3];
  const sebelum = [!kanvas.hidden, !hapus.hidden];
  tombol.picu('click');
  const tulisan = {sebelum, kanvas: !kanvas.hidden, hapus: !hapus.hidden,
                   garis: (kanvas.lukisan || []).filter(c => c[0] !== 'c')};
  const sesudah = {layanan: layanan.value, profesi: profesi.value, pencatat: pencatat.value,
                   isi: Object.fromEntries(Object.entries(kolom).map(([n, e]) => [n, e.value]))};
  simpan.picu('click'); await tunggu();
  hapus.picu('click');
  simpan.picu('click'); await tunggu();
  console.log(JSON.stringify({sesudah, tulisan, terhapus: (kanvas.lukisan || []).slice(-1)[0], kirim}));
})();
"""

_RESEP = r"""
function baris(produk, rinci) {
  const tr = new El({'data-product-id': produk});
  for (const n of ['dose', 'dose-unit', 'times', 'days', 'route'])
    tr.cari['[data-poli-rx-' + n + ']'] = new El({}, '1');
  for (const [n, v] of Object.entries(rinci)) tr.cari['[data-poli-rx-' + n + ']'] = new El({}, v);
  return tr;
}
const rows = new El();
rows.daftar['[data-poli-rx-row]'] = [
  baris('1', {timing: 'Sesudah makan', qty: ' 1,5 ', 'qty-reason': ' Dibulatkan '}),
  baris('2', {timing: '', qty: '', 'qty-reason': 'tidak dipakai'}),
  baris('3', {}),
];
const simpan = new El();
const rx = new El();
rx.cari = {'[data-poli-rx-rows]': rows, '[data-poli-rx-save]': simpan, '[data-poli-status]': new El()};
const root = new El({'data-action-url': '/aksi', 'data-version': '1', 'data-step': '9'});
root.cari = {'[data-poli-rx]': rx};
const kirim = jalankan('static/js/poli-prescription.js', root);
(async () => {
  simpan.picu('click'); await tunggu();
  console.log(JSON.stringify(kirim[0].fields.lines));
})();
"""


_JUMLAH = r"""
function baris(produk, kolom) {
  const tr = new El({'data-product-id': produk});
  const isi = {dose: '1', 'dose-unit': 'tablet', times: '3', days: '2', route: 'PO', timing: '',
               qty: '', 'qty-reason': '', 'qty-info': '', ...kolom};
  for (const [n, v] of Object.entries(isi)) {
    const e = tr.cari['[data-poli-rx-' + n + ']'] = new El({['data-poli-rx-' + n]: ''}, v);
    e.closest = () => tr;
  }
  return tr;
}
const manual = {qty: '7', 'qty-reason': 'Dibulatkan'};
const rows = new El();
const daftar = rows.daftar['[data-poli-rx-row]'] = ['1', '2', '3', '4', '5'].map(p => baris(p, manual));
const simpan = new El();
const rx = new El({'data-poli-rx-rinci': ''});
rx.cari = {'[data-poli-rx-rows]': rows, '[data-poli-rx-save]': simpan, '[data-poli-status]': new El()};
const root = new El({'data-action-url': '/aksi', 'data-version': '1', 'data-step': '9'});
root.cari = {'[data-poli-rx]': rx};
const kirim = jalankan('static/js/poli-prescription.js', root);
const ketik = (tr, n) => (rows.listeners.input || []).forEach(f => f({target: tr.cari['[data-poli-rx-' + n + ']']}));
const nilai = tr => ['qty', 'qty-reason'].map(n => tr.cari['[data-poli-rx-' + n + ']'].value);
const info = tr => tr.cari['[data-poli-rx-qty-info]'].textContent;
(async () => {
  ['dose', 'dose-unit', 'times', 'days', 'route'].forEach((n, i) => ketik(daftar[i], n));
  const diubah = daftar.map(tr => [...nilai(tr), info(tr)]);
  simpan.picu('click'); await tunggu();
  console.log(JSON.stringify({diubah, baris: kirim[0].fields.lines, tersimpan: daftar.map(info)}));
})();
"""


def node(skrip):
    hasil = subprocess.run(
        ['node', '-e', _DOM + skrip], cwd=Path(__file__).resolve().parents[1],
        capture_output=True, text=True, encoding='utf-8', timeout=30)
    if hasil.returncode:
        raise AssertionError(hasil.stderr)
    return json.loads(hasil.stdout)


class FormatCpptDiLayarTest(SimpleTestCase):
    def test_layanan_gizi_beralih_dari_adime_ke_soap(self):
        hasil = node(_CPPT.replace('AWAL', "'3'") + _FORMAT)
        self.assertEqual(hasil['awal'], {'pilihan': True, 'soap': False, 'adime': True})
        self.assertEqual(hasil['beralih'], {'pilihan': True, 'soap': True, 'adime': False})
        fields = hasil['kirim']['fields']
        self.assertEqual((hasil['kirim']['operation'], fields['format_code']), ('cppt_create', 'SOAP'))
        self.assertEqual(fields['payload']['subjektif'], 'awal subjektif')
        self.assertNotIn('asesmen_gizi', fields['payload'])

    def test_layanan_biasa_tanpa_pilihan_format(self):
        hasil = node(_CPPT.replace('AWAL', "'4'") + "console.log(JSON.stringify(layar()));")
        self.assertEqual(hasil, {'pilihan': False, 'soap': True, 'adime': False})


class LanjutkanDrafDiLayarTest(SimpleTestCase):
    def test_draf_dimuat_ke_formulir_dan_disimpan_ke_catatan_yang_sama(self):
        hasil = node(_CPPT.replace('AWAL', "''") + _LANJUT)
        self.assertEqual(hasil['sesudah'], {
            'layanan': '4', 'profesi': 'PERAWAT', 'pencatat': '9',
            'isi': {'subjektif': 'S draf', 'objektif': 'O draf', 'asesmen': 'A draf', 'plan': 'P draf'}})
        self.assertEqual([k['operation'] for k in hasil['kirim']], ['cppt_save', 'cppt_save'])
        fields = hasil['kirim'][0]['fields']
        self.assertEqual((fields['note_id'], fields['note_version']), (7, 1))
        self.assertEqual(fields['payload']['plan'], 'P draf')
        self.assertEqual(fields['payload']['goresan'], {'plan': [[[1, 2], [3, 4]]]})
        self.assertEqual(fields['payload']['instruksi_dari'], '9')
        # Obat yang sudah tidak ada pada daftar aktif tidak kehilangan penandaannya.
        self.assertEqual(fields['payload']['kepatuhan_obat'],
                         {'55': {'status': 'PATUH_PENUH', 'catatan': 'Obat sudah dihentikan.'}})


class TulisanTanganDrafDiLayarTest(SimpleTestCase):
    def test_goresan_lama_tampil_saat_draf_dibuka_dan_dapat_dihapus(self):
        hasil = node(_CPPT.replace('AWAL', "''") + _LANJUT)
        self.assertEqual(hasil['tulisan'], {'sebelum': [False, False], 'kanvas': True, 'hapus': True,
                                            'garis': [['m', 1, 2], ['l', 3, 4]]})
        self.assertEqual(hasil['terhapus'], ['c'])
        self.assertNotIn('goresan', hasil['kirim'][1]['fields']['payload'])


class JumlahManualDiLayarTest(SimpleTestCase):
    def test_jumlah_manual_dikosongkan_bila_dosis_frekuensi_atau_durasi_berubah(self):
        hasil = node(_JUMLAH)
        for qty, alasan, info in hasil['diubah'][:4]:
            self.assertEqual((qty, alasan), ('', ''))
            self.assertIn('Isi ulang', info)
        self.assertEqual(hasil['diubah'][4], ['7', 'Dibulatkan', ''])  # rute tidak mengubah jumlah
        for baris in hasil['baris'][:4]:
            self.assertNotIn('quantity', baris)
            self.assertNotIn('quantity_reason', baris)
        self.assertEqual(hasil['baris'][4]['quantity'], '7')

    def test_keterangan_tersimpan_mengikuti_hasil_simpan(self):
        self.assertEqual(node(_JUMLAH)['tersimpan'], ['Tersimpan: 6'] * 4 + [''])


class BarisResepDiLayarTest(SimpleTestCase):
    def test_waktu_makan_jumlah_dan_alasan_ikut_dikirim(self):
        satu, dua, tiga = node(_RESEP)
        self.assertEqual((satu['regimen']['timing'], satu['quantity'], satu['quantity_reason']),
                         ('Sesudah makan', '1.5', 'Dibulatkan'))
        for baris in (dua, tiga):
            self.assertNotIn('timing', baris['regimen'])
            self.assertNotIn('quantity', baris)
            self.assertNotIn('quantity_reason', baris)
