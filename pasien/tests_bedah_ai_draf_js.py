"""Perilaku layar draf bantuan AI Poli Bedah (``static/js/poli-ai.js``), dijalankan dengan node."""
import json
import subprocess
from pathlib import Path

from django.test import SimpleTestCase

_DOM = r"""
const fs = require('fs'), vm = require('vm');
class El {
  constructor(tag) { this.tag = tag; this.children = []; this.listeners = {}; this.attrs = {}; this.cari = {};
    this._teks = ''; this.value = ''; this.hidden = false; this.disabled = false; this.checked = false; }
  set textContent(t) { this._teks = String(t); this.children = []; }
  get textContent() { return this._teks + this.children.map(c => c.textContent).join(''); }
  appendChild(c) { this.children.push(c); return c; }
  addEventListener(nama, f) { this.listeners[nama] = f; }
  dispatchEvent() { return true; }
  scrollIntoView() {}
  getAttribute(nama) { return nama in this.attrs ? this.attrs[nama] : null; }
  querySelector(s) { return this.cari[s] || null; }
  semua() { return this.children.flatMap(c => [c, ...c.semua()]); }
  querySelectorAll(s) { return s === 'input:checked' ? this.semua().filter(c => c.tag === 'input' && c.checked) : []; }
}
function kotak(jenis) {
  const k = new El('div');
  k.attrs = {'data-poli-draf': jenis, 'data-ai-url': '/ai', 'data-simpan-url': '/simpan'};
  for (const s of ['[data-draf-minta]', '[data-draf-info]', '[data-draf-hasil]', 'input[name="csrfmiddlewaretoken"]'])
    k.cari[s] = new El('x');
  return k;
}
function muat(draf, cppt, jawaban, konfirmasi) {
  const kirim = [], tanya = [];
  const document = {
    querySelectorAll: s => s === '[data-poli-draf]' ? [draf] : [],
    querySelector: s => s === '[data-cppt-format="SOAP"]' ? cppt : null,
    createElement: t => new El(t),
  };
  const fetch = (url, o) => {
    kirim.push({url, body: o.body});
    const j = jawaban(url);
    return Promise.resolve({ok: j.ok, json: () => Promise.resolve(j.data)});
  };
  const window = {confirm: pesan => { tanya.push(pesan); return konfirmasi; }};
  vm.runInNewContext(fs.readFileSync('static/js/poli-ai.js', 'utf8'),
    {document, window, fetch, Event: class {}, URLSearchParams});
  return {kirim, tanya};
}
const klik = async el => { el.listeners.click(); await new Promise(r => setTimeout(r, 10)); };
const tombol = (el, teks) => el.semua().find(c => c.tag === 'button' && c.textContent === teks);
const sumber = {dipakai: [], kurang: []};
"""

_BROSUR = r"""
const k = kotak('praop');
const r = muat(k, null, url => url === '/simpan'
  ? {ok: false, data: {success: false, error: 'Data langkah belum valid.',
                       fields: {__all__: ['Data pasien sudah berubah. Minta draf baru.']}}}
  : {ok: true, data: {success: true, ticket: 't', sumber_data: sumber, butir: [
      {kode: 'WAJIB', teks: 'satu', wajib: true}, {kode: 'PILIHAN', teks: 'dua', wajib: false}]}}, true);
(async () => {
  await klik(k.cari['[data-draf-minta]']);
  const hasil = k.cari['[data-draf-hasil]'];
  const centang = hasil.semua().filter(c => c.tag === 'input');
  await klik(tombol(hasil, 'Sudah ditinjau: masukkan ke brosur'));
  console.log(JSON.stringify({
    info: k.cari['[data-draf-info]'].textContent,
    centang: centang.map(c => [c.value, c.checked, c.disabled]),
    teks: hasil.textContent,
    kirim: JSON.parse(r.kirim[r.kirim.length - 1].body),
  }));
})();
"""

_SOAP = r"""
const BAGIAN = ['subjektif', 'objektif', 'asesmen', 'plan'];
const k = kotak('soap');
const cppt = new El('div');
for (const n of BAGIAN) {
  const kolom = new El('textarea');
  kolom.value = 'isian ' + n;
  cppt.cari['[data-cppt-field="' + n + '"]'] = kolom;
}
const soap = {subjektif: 'S baru', objektif: 'O baru', asesmen: 'A baru', plan: ''};
const r = muat(k, cppt, () => ({ok: true, data: {success: true, soap, sumber_data: sumber}}), KONFIRMASI);
(async () => {
  await klik(k.cari['[data-draf-minta]']);
  const salin = tombol(k.cari['[data-draf-hasil]'], 'Salin ke formulir CPPT');
  await klik(salin);
  console.log(JSON.stringify({
    isi: Object.fromEntries(BAGIAN.map(n => [n, cppt.cari['[data-cppt-field="' + n + '"]'].value])),
    tanya: r.tanya, terkunci: salin.disabled,
  }));
})();
"""


def node(skrip):
    hasil = subprocess.run(
        ['node', '-e', _DOM + skrip], cwd=Path(__file__).resolve().parents[1],
        capture_output=True, text=True, encoding='utf-8', timeout=30)
    if hasil.returncode:
        raise AssertionError(hasil.stderr)
    return json.loads(hasil.stdout)


class DrafBrosurDiLayarTest(SimpleTestCase):
    def test_pesan_penolakan_dari_server_ditampilkan(self):
        self.assertEqual(node(_BROSUR)['info'], 'Data pasien sudah berubah. Minta draf baru.')

    def test_butir_wajib_tidak_bisa_dihapus(self):
        hasil = node(_BROSUR)
        self.assertEqual(hasil['centang'], [['WAJIB', True, True], ['PILIHAN', True, False]])
        self.assertIn('(wajib)', hasil['teks'])
        self.assertEqual(hasil['kirim']['butir'], ['WAJIB', 'PILIHAN'])


class SalinSoapKeCpptTest(SimpleTestCase):
    def test_isian_diganti_setelah_konfirmasi(self):
        hasil = node(_SOAP.replace('KONFIRMASI', 'true'))
        self.assertEqual(len(hasil['tanya']), 1)
        self.assertIn('ditimpa', hasil['tanya'][0])
        self.assertEqual(hasil['isi'], {
            'subjektif': 'S baru', 'objektif': 'O baru',
            'asesmen': 'A baru\n(Ringkasan dibantu AI, ditinjau pencatat)',
            # bagian tanpa ringkasan tidak dikosongkan
            'plan': 'isian plan',
        })
        self.assertTrue(hasil['terkunci'])

    def test_batal_tidak_mengubah_isian(self):
        hasil = node(_SOAP.replace('KONFIRMASI', 'false'))
        self.assertEqual(hasil['isi'], {n: f'isian {n}' for n in (
            'subjektif', 'objektif', 'asesmen', 'plan')})
        self.assertFalse(hasil['terkunci'])
