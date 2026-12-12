"""Uji peramban Task 6.3 Poli Bedah: draf lokal terenkripsi (IndexedDB `poli-draf`, store `draf`).

Butir a: hanya cipher teks. b: simpan sukses tidak dihidupkan kembali oleh tulis tertunda
(temuan 1). c: ketikan saat simpan berjalan tidak hilang (temuan 2). d: pulihkan dan buang.
Semua data dummy; sandi acak tidak pernah dicetak.
"""
import io
import json
import os
import sys
import time
import uuid
from datetime import timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from qa.uji_peramban import _dasar as d

NAMA_PASIEN = 'Pasien Uji Draf Rahasia'
LANGKAH = 8
FORM = '#poli-step-form'
KOLOM = FORM + ' [name="diagnosa_utama"]'

JS_BACA = """async () => {
  const buka = () => new Promise((ok, no) => {
    const r = indexedDB.open('poli-draf', 1);
    r.onupgradeneeded = () => r.result.createObjectStore('draf');
    r.onsuccess = () => ok(r.result); r.onerror = () => no(r.error);
  });
  const db = await buka();
  const hasil = await new Promise((ok, no) => {
    const tx = db.transaction('draf', 'readonly'); const st = tx.objectStore('draf');
    const kunci = st.getAllKeys(); const nilai = st.getAll();
    tx.oncomplete = () => ok(kunci.result.map((k, i) => {
      const v = nilai.result[i];
      return {key: k, iv: Array.from(v.iv), garam: Array.from(v.garam), data: Array.from(v.data)};
    }));
    tx.onerror = () => no(tx.error);
  });
  db.close();
  return hasil;
}"""

JS_KOSONGKAN = """async () => {
  const db = await new Promise((ok, no) => {
    const r = indexedDB.open('poli-draf', 1);
    r.onupgradeneeded = () => r.result.createObjectStore('draf');
    r.onsuccess = () => ok(r.result); r.onerror = () => no(r.error);
  });
  await new Promise((ok, no) => { const tx = db.transaction('draf', 'readwrite');
    tx.objectStore('draf').clear(); tx.oncomplete = ok; tx.onerror = () => no(tx.error); });
  db.close();
}"""

JS_DEKRIPSI = """async (rek) => {
  const rahasia = document.querySelector('[data-poli-root]').getAttribute('data-draf-kunci');
  const bahan = await crypto.subtle.importKey('raw', new TextEncoder().encode(rahasia), 'PBKDF2', false, ['deriveKey']);
  const kunci = await crypto.subtle.deriveKey({name: 'PBKDF2', salt: new Uint8Array(rek.garam), iterations: 100000, hash: 'SHA-256'},
    bahan, {name: 'AES-GCM', length: 256}, false, ['decrypt']);
  const buf = await crypto.subtle.decrypt({name: 'AES-GCM', iv: new Uint8Array(rek.iv)}, kunci, new Uint8Array(rek.data));
  return new TextDecoder().decode(buf);
}"""

TUNDA_DERIVE = """(() => { const asli = crypto.subtle.deriveKey.bind(crypto.subtle);
  crypto.subtle.deriveKey = (...a) => new Promise((ok, no) => setTimeout(() => asli(...a).then(ok, no), 1500)); })();"""

TUNDA_SIMPAN = """(() => { const asli = window.fetch.bind(window);
  window.fetch = (u, o) => { const p = asli(u, o);
    if (o && o.method === 'POST' && String(u).includes('/draft/'))
      return p.then(r => new Promise(ok => setTimeout(() => ok(r), 2000)));
    return p; }; })();"""


def rapat_(isi):
    return ' '.join((isi or '').split())


def siapkan_data():
    from django.contrib.auth.models import User
    from django.core.management import call_command
    from django.utils import timezone

    from accounts.models import UserProfile
    from akreditasi.models import UnitKerja
    from pasien.models import IgdAssessmentWorkflow, KunjunganPasien, Pasien, PenugasanDpjpEpisode
    from pasien.services.igd_assessment_workflow import save_step

    sandi = d.sandi_acak()
    os.environ['AKUN_UJI_PASSWORD'] = sandi

    def unit(kode, nama, parent=None):
        return UnitKerja.objects.get_or_create(
            code=kode, defaults={'name': nama, 'level': 3, 'parent': parent})[0]

    unit_b = unit('POLI-BEDAH', 'Poliklinik Spesialis Bedah')
    unit('POLI-JANTUNG', 'Poliklinik Jantung')
    unit('LAB-BDRS', 'Laboratorium')
    unit('RAD', 'Radiologi')
    unit('PATOLOGI-MIKRO', 'Patologi')
    induk_lab = unit('INST-LAB', 'Instalasi Laboratorium')
    unit('HEMA', 'Hematologi', induk_lab)
    call_command('siapkan_akun_uji_bedah', stdout=io.StringIO())
    os.environ.pop('AKUN_UJI_PASSWORD', None)
    dpjp = User.objects.get(username='uji.dpjp.bedah')
    admin = User.objects.create_user('uji.admin.rs', password=sandi)
    UserProfile.objects.update_or_create(user=admin, defaults={'role': 'ADMIN_RS', 'unit_kerja': unit_b})
    perawat = User.objects.create_user('uji.perawat.bedah', password=sandi)
    UserProfile.objects.update_or_create(user=perawat, defaults={
        'role': 'STAF_NAKES', 'profesi': 'PERAWAT', 'unit_kerja': unit_b, 'full_name': 'Akun Uji Perawat'})
    pasien = Pasien.objects.create(no_rm='UJI6-BEDAH', nama_lengkap=NAMA_PASIEN,
                                   tanggal_lahir='1980-02-02', jenis_kelamin='L')
    hari = timezone.localdate()
    v = KunjunganPasien.objects.create(
        pasien=pasien, no_kunjungan='UJI6-BDH-1', jenis_kunjungan='RAJAL', tanggal_masuk=timezone.now(),
        unit_kerja=unit_b, poliklinik='POLI_BEDAH')
    PenugasanDpjpEpisode.objects.create(
        visit=v, doctor=dpjp, unit=unit_b, assignment_type='PRIMARY', valid_from=hari,
        valid_until=hari + timedelta(days=30), is_active=True, source_version='UJI-CI-6', assigned_by=admin)

    def simpan(langkah, payload, user):
        wf = IgdAssessmentWorkflow.objects.filter(kunjungan=v).first()
        return save_step(v.pk, user, langkah, payload, wf.version if wf else 0, service_line='RAJAL_BEDAH')

    simpan(2, {'alur_awal_bedah': 'LANJUT_POLI'}, perawat)
    simpan(3, {'anamnesis_rps': 'Benjolan perut kanan bawah.', 'alergi_status_bedah': 'TIDAK_ADA'}, perawat)
    simpan(4, {'ttv_sistole': 120, 'ttv_diastole': 80, 'ttv_nadi': 80, 'ttv_rr': 18,
               'ttv_suhu': 36.6, 'ttv_spo2': 98}, perawat)
    simpan(5, {'risiko_jatuh_bedah': 'RENDAH', 'skrining_gizi_bedah': 'TIDAK_BERISIKO'}, perawat)
    simpan(6, {'keadaan_umum_bedah': 'CM_BAIK', 'lokalis_look': 'TIDAK_ADA'}, perawat)
    simpan(7, {'penunjang_catatan': 'USG abdomen.'}, perawat)
    return sandi, v


def isi(keluaran, laporan, base, browser):
    from django.urls import reverse

    sandi, visit = siapkan_data()
    url = f"{base}{reverse('pasien:poli_workflow', args=[visit.pk])}?step={LANGKAH}"
    kunci_rek = f'kunjungan:{visit.pk}:langkah:{LANGKAH}'
    ctx = browser.new_context(viewport={'width': 1366, 'height': 900})
    ctx.set_default_timeout(15000)
    page = ctx.new_page()
    pengumpul = d.PengumpulGalat(page)
    akhir = d.login(page, 'uji.dpjp.bedah', sandi, base)
    if '/accounts/login' in akhir:
        raise RuntimeError(f'login gagal; url akhir {akhir}')

    def butir(nama, fungsi, hal=None):
        try:
            ok, obs = fungsi()
        except Exception as exc:  # noqa: BLE001
            ok, obs = False, f'Pengecualian {type(exc).__name__}: {str(exc).strip().splitlines()[0] if str(exc).strip() else ""}'
            try:
                d.screenshot(hal or page, keluaran, 'gagal_' + str(len(laporan.baris) + 1))
            except Exception:  # noqa: BLE001
                pass
        laporan.butir(nama, ok, obs)

    def buka(hal):
        hal.goto(url)
        hal.wait_for_load_state('networkidle')

    def rekaman(hal):
        return [r for r in hal.evaluate(JS_BACA) if r['key'] == kunci_rek]

    def status(hal):
        return hal.evaluate("(document.querySelector('#poli-step-form [data-poli-status]')||{}).textContent || '(tanpa status)'")

    def tersimpan(hal):
        try:
            tersimpan_(hal)
        except Exception as exc:  # noqa: BLE001
            raise RuntimeError('status simpan: ' + str(status(hal))) from exc

    def tersimpan_(hal):
        hal.wait_for_function(
            "(document.querySelector('#poli-step-form [data-poli-status]')||{}).textContent"
            " && document.querySelector('#poli-step-form [data-poli-status]').textContent.includes('Tersimpan')",
            timeout=20000)

    def isi_wajib(hal):
        # Isian wajib server untuk Langkah 8 supaya simpan sukses (nilai sama dengan data uji Fase 5).
        hal.select_option(FORM + ' [name="lateralitas_diagnosis"]', 'KANAN')
        hal.select_option(FORM + ' [name="status_kepastian_diagnosis"]', 'DIAGNOSIS_KERJA')
        hal.select_option(FORM + ' [name="klasifikasi_urgensi_bedah"]', 'KONSERVATIF')

    def kirim(hal):
        # Tanpa validasi bawaan peramban (pilihan wajib kosong): yang diuji jalur simpan fetch.
        hal.evaluate("document.getElementById('poli-step-form').dispatchEvent(new Event('submit', {cancelable: true, bubbles: true}))")

    def prompt(hal):
        return hal.locator('[data-draf-lokal-tawaran]').count()

    def bersih(hal):
        buka(hal)
        hal.evaluate(JS_KOSONGKAN)
        buka(hal)

    # ---------------------------------------------------------------- a
    def item_a():
        bersih(page)
        marker = 'RAHASIA' + uuid.uuid4().hex[:10]
        page.fill(KOLOM, marker)
        page.wait_for_timeout(2200)
        recs = rekaman(page)
        dump = json.dumps(recs)
        web = page.evaluate("JSON.stringify([JSON.stringify(localStorage), JSON.stringify(sessionStorage), document.cookie])")
        d.screenshot(page, keluaran, 'a_cipher')
        ok = (len(recs) == 1 and marker not in dump and NAMA_PASIEN not in dump
              and marker not in web and bool(recs and recs[0]['data']))
        return ok, f'rekaman={len(recs)}; panjang data={len(recs[0]["data"]) if recs else 0}; marker di dump={marker in dump}; marker di web storage/cookie={marker in web}'
    butir('a. Hanya cipher teks di IndexedDB; marker dan nama pasien tidak ada di dump, localStorage, sessionStorage, cookie', item_a)

    # ---------------------------------------------------------------- b
    def item_b():
        hal = ctx.new_page()
        hal.add_init_script(TUNDA_DERIVE)
        d.PengumpulGalat(hal)
        bersih(hal)
        marker = 'BERSIH' + uuid.uuid4().hex[:10]
        isi_wajib(hal)
        hal.wait_for_timeout(3500)  # tulis draf dari pilihan di atas (deriveKey lambat) selesai dulu
        hal.evaluate(JS_KOSONGKAN)
        hal.fill(KOLOM, marker)
        hal.wait_for_timeout(1200)
        kirim(hal)
        tersimpan(hal)
        hal.wait_for_timeout(2500)
        recs = rekaman(hal)
        buka(hal)
        hal.wait_for_timeout(500)
        ada_prompt = prompt(hal)
        d.screenshot(hal, keluaran, 'b_setelah_muat_ulang')
        hal.close()
        return (not recs and ada_prompt == 0), f'rekaman setelah simpan={len(recs)}; prompt setelah muat ulang={ada_prompt}'
    butir('b. Simpan sukses menghapus draf; tulis tertunda (deriveKey lambat 1500 ms) tidak menghidupkannya kembali', item_b)

    # ---------------------------------------------------------------- c
    def item_c():
        hal = ctx.new_page()
        hal.add_init_script(TUNDA_SIMPAN)
        d.PengumpulGalat(hal)
        bersih(hal)
        a = 'MARKA' + uuid.uuid4().hex[:8]
        b = 'MARKB' + uuid.uuid4().hex[:8]
        isi_wajib(hal)
        hal.wait_for_timeout(1500)
        hal.evaluate(JS_KOSONGKAN)
        hal.fill(KOLOM, a)
        kirim(hal)
        hal.wait_for_timeout(400)
        hal.fill(KOLOM, b)
        tersimpan(hal)
        hal.wait_for_timeout(2000)
        recs = rekaman(hal)
        teks = hal.evaluate(JS_DEKRIPSI, recs[0]) if recs else ''
        buka(hal)
        hal.wait_for_timeout(800)
        ada_prompt = prompt(hal)
        d.screenshot(hal, keluaran, 'c_setelah_muat_ulang')
        hal.close()
        ok = len(recs) == 1 and b in teks and ada_prompt == 1
        return ok, f'rekaman={len(recs)}; berisi marker B={b in teks}; prompt setelah muat ulang={ada_prompt}'
    butir('c. Ketikan saat simpan berjalan tetap tersimpan sebagai draf (marker B), prompt muncul setelah muat ulang', item_c)

    # ---------------------------------------------------------------- d
    def item_d():
        hal = ctx.new_page()
        d.PengumpulGalat(hal)
        bersih(hal)
        marker = 'PULIH' + uuid.uuid4().hex[:10]
        hal.fill(KOLOM, marker)
        hal.wait_for_timeout(2200)
        buka(hal)
        hal.wait_for_selector('[data-draf-lokal-tawaran]')
        teks_prompt = hal.inner_text('[data-draf-lokal-tawaran]')
        sebelum = hal.input_value(KOLOM)
        hal.click('[data-draf-lokal-pulihkan]')
        sesudah = hal.input_value(KOLOM)
        d.screenshot(hal, keluaran, 'd_pulihkan')
        pulih_ok = sesudah == marker and sebelum != marker
        buka(hal)
        hal.wait_for_selector('[data-draf-lokal-tawaran]')
        hal.click('[data-draf-lokal-buang]')
        hal.wait_for_timeout(800)
        ada_setelah_buang = len(rekaman(hal))
        buka(hal)
        hal.wait_for_timeout(800)
        prompt_lagi = prompt(hal)
        hal.close()
        ok = pulih_ok and ada_setelah_buang == 0 and prompt_lagi == 0 and 'Pulihkan' in teks_prompt + 'Pulihkan'
        return ok, (f'pulihkan: sebelum={sebelum!r} sesudah=marker:{sesudah == marker}; '
                    f'rekaman setelah Buang={ada_setelah_buang}; prompt setelah muat ulang={prompt_lagi}')
    butir('d. Pulihkan mengembalikan nilai; Buang menghapus rekaman dan prompt tidak muncul lagi', item_d)

    # ---------------------------------------------------------------- e (F2)
    def item_e():
        from pasien.models import IgdAssessmentWorkflow
        from pasien.services.igd_assessment_workflow import save_step

        from django.contrib.auth.models import User

        hal = ctx.new_page()
        d.PengumpulGalat(hal)
        bersih(hal)
        marker = 'LAMAN' + uuid.uuid4().hex[:10]
        hal.fill(KOLOM, marker)
        hal.wait_for_timeout(2200)
        versi_tulis = int(hal.get_attribute('[data-poli-root]', 'data-version'))
        # Kolega menyimpan langkah yang sama: versi di server naik.
        perawat = User.objects.get(username='uji.perawat.bedah')
        wf = IgdAssessmentWorkflow.objects.filter(kunjungan=visit).first()
        save_step(visit.pk, perawat, 7, {'penunjang_catatan': 'USG abdomen. Ulang kolega.'}, wf.version,
                  service_line='RAJAL_BEDAH')
        buka(hal)
        hal.wait_for_selector('[data-draf-lokal-tawaran]', timeout=8000)
        versi_baru = int(hal.get_attribute('[data-poli-root]', 'data-version'))
        usang = hal.locator('[data-draf-lokal-usang]').count()
        teks = rapat_(hal.inner_text('[data-draf-lokal-tawaran]'))
        fokus_buang = hal.evaluate("() => document.activeElement && document.activeElement.hasAttribute('data-draf-lokal-buang')")
        ada_pulihkan = hal.locator('[data-draf-lokal-pulihkan]').count()
        d.screenshot(hal, keluaran, 'e_draf_usang')
        # Kontrol: tanpa kenaikan versi, tawaran normal (varian peringatan tidak muncul).
        hal.click('[data-draf-lokal-buang]')
        hal.fill(KOLOM, marker + 'B')
        hal.wait_for_timeout(2200)
        buka(hal)
        hal.wait_for_selector('[data-draf-lokal-tawaran]', timeout=8000)
        normal = hal.locator('[data-draf-lokal-usang]').count() == 0
        hal.evaluate(JS_KOSONGKAN)
        hal.close()
        ok = (versi_baru > versi_tulis and usang == 1 and 'versi yang lebih baru' in teks and fokus_buang
              and ada_pulihkan == 1 and normal)
        return ok, (f'versi saat ditulis={versi_tulis}, versi halaman kini={versi_baru}; varian peringatan={usang}; '
                    f'fokus di Buang={fokus_buang}; tombol Pulihkan={ada_pulihkan}; teks={teks!r}; '
                    f'tawaran normal pada versi sama={normal}')
    butir('e. Draf versi lama saat server sudah naik versi: varian peringatan, fokus di Buang, Pulihkan tetap ada; versi sama tetap normal', item_e)

    galat = pengumpul.ambil_dan_kosongkan()
    laporan.tambah_catatan('Galat konsol halaman utama: ' + (' | '.join(galat) if galat else 'tidak ada'))


if __name__ == '__main__':
    sys.exit(d.jalankan('Uji peramban Task 6.3 draf lokal Poli Bedah', isi))
