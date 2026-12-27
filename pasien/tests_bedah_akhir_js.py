"""Perilaku layar Poli Bedah Langkah 7 sampai 9 yang dirapikan pada tahap akhir, dijalankan node."""
import json
import shutil
import subprocess
from pathlib import Path
from unittest import skipUnless

from django.conf import settings
from django.test import SimpleTestCase

from pasien.tests_bedah_ai_draf_js import _SOAP, node
from pasien.tests_bedah_langkah8_bantuan import DOM_TIRUAN

#: Tambahan DOM tiruan: jawaban jaringan ditahan sampai skenario menjawabnya.
_KENDALI = DOM_TIRUAN + r"""
const tertunda = [], pendengar = {};
const akar = el({ 'data-action-url': '/aksi/', 'data-version': '1' });
class Peristiwa { constructor(type) { this.type = type; } }
function hidupkan(root) {
  const document = {
    querySelector: (s) => (s === '[data-l8]' ? root : s === '[data-poli-root]' ? akar : null),
    getElementById: (id) => daftarId[id] || null, createElement: () => el(),
    addEventListener: (j, f) => { pendengar[j] = f; },
  };
  const window = { setTimeout: (f) => { f(); return 1; }, clearTimeout: () => {},
    confirm: () => true, location: { href: '/halaman' } };
  const fetch = (url, opsi) => new Promise((selesai) => tertunda.push({ url,
    jawab: (ok, data) => selesai({ ok, json: () => Promise.resolve(data),
                                   text: () => Promise.resolve('') }) }));
  class DOMParser { parseFromString() { return { querySelector: () => null }; } }
  vm.runInNewContext(fs.readFileSync(process.argv[1], 'utf8'),
    { window, document, fetch, Event: Peristiwa, DOMParser });
}
function ambilTertunda(awalan) {
  const i = tertunda.findIndex((t) => String(t.url).startsWith(awalan));
  if (i < 0) throw new Error('tidak ada permintaan ' + awalan + ' di ' + tertunda.map((t) => t.url));
  return tertunda.splice(i, 1)[0];
}
function bisaDikirim(node) {
  node.dispatchEvent = function (e) { this.pemicu(e.type, this); return true; };
  return node;
}
function tag(nama, node) { node.tagName = nama; return node; }

function formulirPerawat() {
  const diagnosis = tag('INPUT', kolom('diagnosis', 'sdki'));
  const catatan = tag('TEXTAREA', kolom('data_mayor'));
  const luaran = tag('INPUT', kolom('slki', 'slki'));
  const pilih = tag('SELECT', el({ 'data-l8-kunci': 'ekspektasi' }));
  const simpan = tag('BUTTON', el()), ambil = tag('BUTTON', el()), mati = tag('BUTTON', el());
  mati.disabled = true;
  simpan.dekat.button = simpan;
  const pemetaan = el(), slki = el(), siki = el();
  const barisSiki = () => el({}, { '[data-l8-ref]': tag('INPUT', el()) });
  const hasil = layar('PERAWAT', [diagnosis, catatan, luaran, pilih], {
    '[data-l8-simpan]': simpan, '[data-l8-pemetaan]': pemetaan, '[data-l8-form-judul]': el(),
    '[data-l8-batal]': el(), '[data-l8-usulan="slki"]': slki, '[data-l8-usulan="siki"]': siki,
    '[data-l8-siki]': el(), '[data-l8-buang-draf]': el(),
    '[data-l8-siki-baris]': { content: { firstElementChild: { cloneNode: barisSiki } } } });
  const { form, root } = hasil;
  root.attrs['data-l8-simpan-url'] = '/simpan/';
  const semuaKontrol = [diagnosis, catatan, luaran, pilih, simpan, ambil, mati];
  form.dekat['[data-l8-panel]'] = el({}, {}, { 'input, textarea, select, button': semuaKontrol });
  form.banyak['[data-l8-kunci]'] = [diagnosis, catatan, luaran, pilih];
  form.banyak['input, textarea'] = [diagnosis, catatan, luaran];
  form.banyak['input, textarea, select'] = [diagnosis, catatan, luaran, pilih];
  form.scrollIntoView = () => {};
  bisaDikirim(diagnosis);
  bisaDikirim(form);
  return { root, form, diagnosis, catatan, luaran, pilih, simpan, ambil, mati, pemetaan, slki };
}
const keadaan = (f) => ({ diagnosis: !!f.diagnosis.readOnly, catatan: !!f.catatan.readOnly, luaran: !!f.luaran.readOnly,
  pilih: !!f.pilih.disabled, simpan: !!f.simpan.disabled, ambil: !!f.ambil.disabled,
  mati: !!f.mati.disabled });
"""


def jalankan(skrip, skenario, awal=_KENDALI):
    hasil = subprocess.run(
        [shutil.which('node'), '-e', f'{awal}\n(async () => {{ {skenario} }})();',
         str(Path(settings.BASE_DIR) / 'static/js' / skrip)],
        capture_output=True, text=True, encoding='utf-8', timeout=60)
    if hasil.returncode:
        raise AssertionError(hasil.stderr)
    return json.loads(hasil.stdout)


def langkah8(skenario):
    return jalankan('poli-bedah-langkah8.js', skenario)


@skipUnless(shutil.which('node'), 'node tidak tersedia')
class SimpanAsuhanTest(SimpleTestCase):
    def test_isian_dikunci_selama_menyimpan_lalu_dibuka(self):
        for diterima in (True, False):
            with self.subTest(diterima=diterima):
                hasil = langkah8("""
                  const f = formulirPerawat();
                  hidupkan(f.root);
                  f.catatan.value = 'nyeri';
                  f.form.pemicu('click', f.simpan);
                  await tunggu();
                  const selama = keadaan(f);
                  pendengar['poli:saran-keperawatan']({ detail: { ticket: 't', saran: {
                    sdki: { kode: 'D.0077' }, slki: { kode: 'L.1' }, siki: [] } } });
                  const saran = f.diagnosis.value;
                  ambilTertunda('/simpan/').jawab(%s, { fields: {} });
                  await tunggu(); await tunggu();
                  console.log(JSON.stringify({ selama, saran, sesudah: keadaan(f) }));
                """ % ('true' if diterima else 'false'))
                self.assertEqual(hasil['selama'], dict.fromkeys(hasil['selama'], True))
                # Draf usulan yang dipakai selagi menyimpan tidak ditimpakan lalu ikut terhapus.
                self.assertEqual(hasil['saran'], '')
                self.assertEqual(hasil['sesudah'], {
                    'diagnosis': False, 'catatan': False, 'luaran': False, 'pilih': False, 'simpan': False,
                    'ambil': False, 'mati': True})


#: Kotak diagnosis utama beserta tombol tambahnya.
_DIAGNOSIS = """
  const diag = bisaDikirim(el({ 'data-icd10-url': '/icd/' }));
  const kode = el(), teks = el(), tombol = el(), pesan = el(), info = el();
  const wadah = el({ 'data-l8-dx-tambah': 'utama' }, { '[data-l8-dx-cari]': kode,
    '[data-l8-dx-teks]': teks, '[data-l8-dx-tombol]': tombol, '[data-l8-status]': pesan });
  const root = el({}, { '[data-l8-profesi]': el(), '[data-poli-diagnosis]': diag,
    '[data-l8-dx-utama]': el(),
    '[data-poli-ai="diagnosis"]': el({}, { '[data-poli-ai-hasil]': el(), '[data-poli-ai-info]': info }) },
    { '[data-l8-dx-tambah]': [wadah] });
  hidupkan(root);
  kode.value = 'K40.9';
  diag.pemicu('input', kode);
"""


@skipUnless(shutil.which('node'), 'node tidak tersedia')
class TambahDiagnosisTest(SimpleTestCase):
    def tambah(self, ketikan):
        return langkah8(_DIAGNOSIS + """
          tombol.pemicu('click', tombol);
          await tunggu();
          %s
          ambilTertunda('/aksi/').jawab(true, { version: 2 });
          await tunggu();
          ambilTertunda('/halaman').jawab(false, {});
          await tunggu(); await tunggu();
          console.log(JSON.stringify({ kode: kode.value, teks: teks.value,
            tertanda: diag.hasAttribute('data-poli-unsaved') }));
        """ % ketikan)

    def test_ketikan_selama_menyimpan_tidak_terhapus(self):
        self.assertEqual(self.tambah("kode.value = 'K35.8'; teks.value = 'catatan baru';"),
                         {'kode': 'K35.8', 'teks': 'catatan baru', 'tertanda': True})

    def test_yang_terkirim_dikosongkan(self):
        self.assertEqual(self.tambah(''), {'kode': '', 'teks': '', 'tertanda': False})

    def test_saran_yang_dibuang_tidak_lagi_dianggap_belum_disimpan(self):
        hasil = langkah8(_DIAGNOSIS + """
          diag.dataset.aiTicket = 't'; diag.dataset.aiCode = 'K40.9';
          const sebelum = diag.hasAttribute('data-poli-unsaved');
          tombol.pemicu('click', tombol);
          await tunggu();
          ambilTertunda('/aksi/').jawab(false, { fields: { __all__: ['Kandidat AI kedaluwarsa.'] } });
          await tunggu(); await tunggu();
          console.log(JSON.stringify({ sebelum, kode: kode.value,
            tertanda: diag.hasAttribute('data-poli-unsaved') }));
        """)
        self.assertEqual(hasil, {'sebelum': True, 'kode': '', 'tertanda': False})


@skipUnless(shutil.which('node'), 'node tidak tersedia')
class ModeInputTest(SimpleTestCase):
    def test_draf_ai_dibuang_hanya_bila_mode_berganti(self):
        hasil = langkah8("""
          const f = formulirPerawat();
          const master = el({ 'data-poli-mode': 'MASTER' }), manual = el({ 'data-poli-mode': 'MANUAL' });
          f.root.banyak['[data-poli-mode]'] = [master, manual];
          f.root.attrs['data-l8-mode'] = 'MASTER';
          f.form.cari['.poli-l8-siki'] = el();
          hidupkan(f.root);
          f.form.attrs['data-l8-ai-tiket'] = 't';
          f.form.attrs['data-l8-ai-kode'] = 'D.0077';
          f.form.attrs['data-l8-ai-siki'] = '';
          f.diagnosis.value = 'D.0077';
          master.pemicu('click', master);
          const tetap = f.diagnosis.value;
          manual.pemicu('click', manual);
          console.log(JSON.stringify({ tetap, sesudah: f.diagnosis.value }));
        """)
        self.assertEqual(hasil, {'tetap': 'D.0077', 'sesudah': ''})


_TANPA_PEMETAAN = "{ sdki: { kode: 'D.9100', nama: 'Tanpa pemetaan' }, slki: [], siki: [] }"
_PESAN = 'Pemetaan 3S untuk diagnosis ini belum tersedia.'


@skipUnless(shutil.which('node'), 'node tidak tersedia')
class PesanPemetaanLayarTest(SimpleTestCase):
    def minta(self, skenario):
        return langkah8("""
          const f = formulirPerawat();
          f.root.attrs['data-l8-mode'] = 'MANUAL';
          hidupkan(f.root);
          const ganti = async (nilai) => {
            f.diagnosis.value = nilai;
            f.form.pemicu('change', f.diagnosis);
            await tunggu();
          };
        """ + skenario)

    def test_tampil_pada_mode_manual_dan_kosong_saat_isian_dikosongkan(self):
        hasil = self.minta("""
          await ganti('D.9100');
          ambilTertunda('/usulan/').jawab(true, %s);
          await tunggu();
          const tampil = f.pemetaan.textContent;
          await ganti('');
          console.log(JSON.stringify({ tampil, kosong: f.pemetaan.textContent,
            tertunda: tertunda.length }));
        """ % _TANPA_PEMETAAN)
        self.assertEqual(hasil, {'tampil': _PESAN, 'kosong': '', 'tertunda': 0})

    def test_balasan_usang_diabaikan(self):
        hasil = self.minta("""
          await ganti('D.9100');
          await ganti('D.0077');
          const lama = tertunda.shift(), baru = tertunda.shift();
          baru.jawab(true, { sdki: { kode: 'D.0077' }, slki: [{ kode: 'L.1', nama: 'Luaran' }], siki: [] });
          await tunggu();
          lama.jawab(true, %s);
          await tunggu();
          console.log(JSON.stringify({ pesan: f.pemetaan.textContent, usulan: f.slki.textContent }));
        """ % _TANPA_PEMETAAN)
        self.assertEqual(hasil['pesan'], '')
        self.assertIn('L.1 Luaran', hasil['usulan'])

    def test_gagal_dimuat_diberi_tahu(self):
        hasil = self.minta("""
          await ganti('D.9100');
          ambilTertunda('/usulan/').jawab(false, {});
          await tunggu();
          console.log(JSON.stringify({ pesan: f.pemetaan.textContent }));
        """)
        self.assertIn('gagal dimuat', hasil['pesan'])


#: Panel penunjang tiruan dengan satu tombol paket.
_KERANJANG = r"""
const daftar = el(), kotak = el(), paket = el({
  'data-bundle-items': '[{"id": 1, "nama": "Darah lengkap"}]' });
const panel = el({ 'data-poli-can-order': '1' },
  { '[data-poli-cart]': kotak, '[data-poli-cart-list]': daftar, '[data-poli-order-status]': el() },
  { '[data-poli-bundle]': [paket] });
const root = el(BEDAH ? { 'data-poli-bedah': '' } : {});
const document = {
  querySelector: (s) => (s === '[data-poli-root]' ? root
    : s === '[data-poli-layer-penunjang]' ? panel : null),
  createElement: () => el(),
};
vm.runInNewContext(fs.readFileSync(process.argv[1], 'utf8'), { window: {}, document });
const tanda = () => ({ panel: panel.getAttribute('data-poli-unsaved'),
                       akar: root.getAttribute('data-poli-unsaved') });
paket.pemicu('click', paket);
const terisi = tanda();
const baris = daftar.anak[0].anak;
baris[baris.length - 1].pemicu('click');
console.log(JSON.stringify({ terisi, kosong: tanda() }));
"""


@skipUnless(shutil.which('node'), 'node tidak tersedia')
class KeranjangOrderTest(SimpleTestCase):
    def keranjang(self, bedah):
        return jalankan('poli-penunjang.js', '', awal=DOM_TIRUAN + _KERANJANG.replace(
            'BEDAH', 'true' if bedah else 'false'))

    def test_bedah_menandai_panel_dengan_label_terbaca(self):
        self.assertEqual(self.keranjang(True), {
            'terisi': {'panel': 'Keranjang order', 'akar': None},
            'kosong': {'panel': None, 'akar': None}})

    def test_poli_lain_tidak_berubah(self):
        self.assertEqual(self.keranjang(False), {
            'terisi': {'panel': None, 'akar': '1'}, 'kosong': {'panel': None, 'akar': None}})


class KonfirmasiSalinSoapTest(SimpleTestCase):
    def test_konfirmasi_menyebut_baris_penanda_dan_isian_awal(self):
        tanya = node(_SOAP.replace('KONFIRMASI', 'false'))['tanya'][0]
        for bagian in ('ditimpa', '(Ringkasan dibantu AI, ditinjau pencatat)', 'ditambahkan ke A',
                       'obat', 'order', 'hasil', 'anamnesis'):
            self.assertIn(bagian, tanya)
