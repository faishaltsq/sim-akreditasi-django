"""Bantuan baca saat mengisi asuhan Langkah 8: pratinjau PES, tanda master belum ditinjau,
dan pemberitahuan bila pemetaan 3S belum ada."""
import json
import shutil
import subprocess
from pathlib import Path
from unittest import skipUnless

from django.conf import settings
from django.test import SimpleTestCase, override_settings

from klinis.models import MasterDrp, MasterIdnt
from pasien.tests_bedah_asuhan_ppa import data_farmasi
from pasien.tests_bedah_langkah8_ui import Layar
from pasien.tests_poli_workflow import TEST_STORAGES


@override_settings(STORAGES=TEST_STORAGES)
class LayarBantuanTest(Layar):
    @classmethod
    def setUpTestData(cls):
        super().setUpTestData()
        MasterDrp.objects.create(jenis='MASALAH', kode='P1.2', label='Efek terapi tidak optimal',
                                 sumber='uji', perlu_verifikasi=True)
        MasterDrp.objects.create(jenis='PENYEBAB', kode='C1.1', label='Obat tidak sesuai pedoman',
                                 sumber='uji', perlu_verifikasi=False)
        MasterIdnt.objects.create(kode='NI-2.1', domain='NI', label='Asupan uji', sumber='uji',
                                  perlu_verifikasi=False)

    def test_kartu_drp_menandai_master_yang_belum_ditinjau(self):
        self.simpan_asuhan('FARMASI', data_farmasi(isi={
            'masalah': 'P1.2', 'penyebab': 'C1.1', 'rencana': 'Konfirmasi DPJP'}))
        daftar = self.pohon(self.farmasi_b).satu('data-l8-daftar', 'FARMASI').teks()
        self.assertIn('P1.2 Efek terapi tidak optimal (perlu verifikasi)', daftar)
        self.assertIn('C1.1 Obat tidak sesuai pedoman', daftar)
        self.assertNotIn('C1.1 Obat tidak sesuai pedoman (perlu verifikasi)', daftar)

    def test_formulir_gizi_menyediakan_pratinjau_pes(self):
        akar = self.pohon(self.gizi_b)
        self.assertIsNotNone(akar.satu('data-l8-form', 'GIZI').satu('data-l8-pes'))
        for profesi in ('PERAWAT', 'FARMASI'):
            panel = akar.satu('data-l8-panel', profesi)
            self.assertIsNone(panel.satu('data-l8-pes'), profesi)


#: DOM tiruan seperlunya untuk menjalankan ``poli-bedah-langkah8.js`` di node.
DOM_TIRUAN = r"""
const fs = require('fs'), vm = require('vm');
function el(attrs, cari, banyak) {
  let teks = '';
  const node = {
    attrs: Object.assign({}, attrs), cari: cari || {}, banyak: banyak || {}, anak: [], dengar: {},
    hidden: false, value: '', style: {}, dataset: {}, dekat: {},
    get textContent() { return teks + this.anak.map((a) => a.textContent).join(' '); },
    set textContent(v) { teks = String(v); this.anak = []; },
    get childNodes() { return this.anak; },
    getAttribute(n) { return n in this.attrs ? this.attrs[n] : null; },
    setAttribute(n, v) { this.attrs[n] = String(v); },
    removeAttribute(n) { delete this.attrs[n]; },
    hasAttribute(n) { return n in this.attrs; },
    addEventListener(j, f) { (this.dengar[j] = this.dengar[j] || []).push(f); },
    appendChild(a) { this.anak.push(a); return a; },
    querySelector(s) { return this.cari[s] || null; },
    querySelectorAll(s) { return this.banyak[s] || []; },
    closest(s) { return this.dekat[s] || null; },
    pemicu(j, target) { (this.dengar[j] || []).forEach((f) => f({ target })); },
  };
  return node;
}
const daftarId = {};
function kolom(kunci, master) {
  const attrs = { 'data-l8-kunci': kunci };
  const petunjuk = el();
  if (master) Object.assign(attrs, { 'data-l8-ref': master, list: 'daftar-' + kunci });
  const node = el(attrs);
  node.petunjuk = petunjuk;
  node.dekat['.pj-field'] = el({}, { '[data-l8-terpilih]': petunjuk });
  if (master) daftarId['daftar-' + kunci] = el();
  return node;
}
function layar(profesi, isian, tambahan) {
  const cari = { '[data-l8-status]': el(), '[data-l8-simpan]': el() };
  isian.forEach((n) => { cari['[data-l8-kunci="' + n.attrs['data-l8-kunci'] + '"]'] = n; });
  Object.assign(cari, tambahan);
  const form = el({ 'data-l8-form': profesi }, cari);
  const root = el({ 'data-l8-master-url': '/master/', 'data-l8-usulan-url': '/usulan/' }, {
    '[data-l8-profesi]': el(), '[data-poli-diagnosis]': el({ 'data-icd10-url': '/icd/' }),
  }, {
    '[data-l8-form]': [form], '[data-l8-ref]': isian.filter((n) => n.attrs['data-l8-ref']),
  });
  if (profesi === 'PERAWAT') root.cari['[data-l8-form="PERAWAT"]'] = form;
  return { root, form };
}
function jalankan(root, jawaban) {
  const document = {
    querySelector: (s) => (s === '[data-l8]' ? root : s === '[data-poli-root]' ? el() : null),
    getElementById: (id) => daftarId[id] || null, createElement: () => el(), addEventListener: () => {},
  };
  const window = { setTimeout: (f) => { f(); return 1; }, clearTimeout: () => {} };
  const fetch = () => Promise.resolve({ ok: true, json: () => Promise.resolve(jawaban) });
  vm.runInNewContext(fs.readFileSync(process.argv[1], 'utf8'), { window, document, fetch });
}
const tunggu = () => new Promise((selesai) => setImmediate(() => setImmediate(selesai)));
"""


@skipUnless(shutil.which('node'), 'node tidak tersedia')
class SkripBantuanTest(SimpleTestCase):
    def jalankan(self, skenario):
        hasil = subprocess.run(
            [shutil.which('node'), '-e', f'{DOM_TIRUAN}\n(async () => {{ {skenario} }})();',
             str(Path(settings.BASE_DIR) / 'static/js/poli-bedah-langkah8.js')],
            capture_output=True, text=True, encoding='utf-8', timeout=60)
        self.assertEqual(hasil.returncode, 0, hasil.stderr)
        return json.loads(hasil.stdout)

    def test_saran_master_menandai_baris_belum_ditinjau(self):
        hasil = self.jalankan("""
          const masalah = kolom('masalah', 'drp_masalah');
          const { root, form } = layar('FARMASI', [masalah], {});
          jalankan(root, { hasil: [
            { kode: 'P1.2', label: 'Efek terapi', perlu_verifikasi: true },
            { kode: 'C1.1', label: 'Obat lain', perlu_verifikasi: false }] });
          form.pemicu('focusin', masalah);
          await tunggu();
          const opsi = daftarId['daftar-masalah'].anak.map((o) => o.label);
          masalah.value = 'P1.2';
          form.pemicu('input', masalah);
          await tunggu();
          console.log(JSON.stringify({ opsi, terpilih: masalah.petunjuk.textContent }));
        """)
        self.assertEqual(hasil['opsi'], ['Efek terapi (perlu verifikasi)', 'Obat lain'])
        self.assertEqual(hasil['terpilih'], 'Terpilih: Efek terapi (perlu verifikasi)')

    def test_pratinjau_pes_mengikuti_ketikan(self):
        hasil = self.jalankan("""
          const diagnosis = kolom('diagnosis', 'idnt');
          const etiologi = kolom('etiologi'), tanda = kolom('tanda_gejala');
          const pes = el();
          const { root, form } = layar('GIZI', [diagnosis, etiologi, tanda], { '[data-l8-pes]': pes });
          jalankan(root, { hasil: [{ kode: 'NI-2.1', label: 'Asupan uji', perlu_verifikasi: false }] });
          diagnosis.value = 'NI-2.1';
          etiologi.value = 'nyeri';
          form.pemicu('input', diagnosis);
          await tunggu();
          const belumLengkap = pes.textContent;
          tanda.value = ' asupan 40 persen ';
          form.pemicu('input', tanda);
          await tunggu();
          console.log(JSON.stringify({ belumLengkap, lengkap: pes.textContent }));
        """)
        self.assertEqual(hasil, {
            'belumLengkap': '',
            'lengkap': 'Asupan uji berkaitan dengan nyeri ditandai dengan asupan 40 persen'})

    def test_diagnosis_tanpa_pemetaan_diberi_tahu(self):
        hasil = self.jalankan("""
          const diagnosis = kolom('diagnosis', 'sdki');
          const slki = el(), siki = el();
          const { root, form } = layar('PERAWAT', [diagnosis], {
            '[data-l8-usulan="slki"]': slki, '[data-l8-usulan="siki"]': siki });
          jalankan(root, { sdki: { kode: 'D.9100', nama: 'Tanpa pemetaan' }, slki: [], siki: [], hasil: [] });
          diagnosis.value = 'D.9100';
          form.pemicu('change', diagnosis);
          await tunggu();
          console.log(JSON.stringify({ pesan: slki.textContent, tersembunyi: slki.hidden }));
        """)
        self.assertEqual(hasil, {'pesan': 'Pemetaan 3S untuk diagnosis ini belum tersedia.',
                                 'tersembunyi': False})

    def test_kode_sdki_di_luar_master_diberi_tahu(self):
        hasil = self.jalankan("""
          const diagnosis = kolom('diagnosis', 'sdki');
          const slki = el(), siki = el();
          const { root, form } = layar('PERAWAT', [diagnosis], {
            '[data-l8-usulan="slki"]': slki, '[data-l8-usulan="siki"]': siki });
          jalankan(root, { sdki: null, slki: [], siki: [], hasil: [] });
          diagnosis.value = 'D.0000';
          form.pemicu('change', diagnosis);
          await tunggu();
          console.log(JSON.stringify({ pesan: slki.textContent, tersembunyi: slki.hidden }));
        """)
        self.assertEqual(hasil, {
            'pesan': 'Kode SDKI belum ada di master; usulan luaran dan intervensi tidak tersedia.',
            'tersembunyi': False})
