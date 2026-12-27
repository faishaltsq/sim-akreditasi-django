"""Draf bantuan AI Langkah 9 Poli Bedah: persiapan operasi, perawatan luka, dan ringkasan SOAP.

Aturannya sama dengan ``ai_poli`` (Langkah 8):

* mati bila ``ai_poli_aktif()`` salah;
* ke penyedia hanya kelompok umur, jenis kelamin, istilah terkode, angka, dan kandidat buatan
  server; tidak ada nama, nomor RM, tanggal lahir, atau teks bebas pasien;
* jawaban hanya boleh menunjuk kandidat; kalimatnya selalu dari server, dan satu kode asing
  menggagalkan seluruh jawaban;
* draf tidak tersimpan sendiri. Persiapan operasi dan perawatan luka masuk brosur hanya setelah
  ditinjau lalu disetujui (``setujui``, dengan tiket bertanda tangan). Ringkasan SOAP disalin ke
  formulir CPPT dan tersimpan lewat jalur CPPT biasa.

Draf yang disetujui disimpan di ``draft_payload['draf_ai_bedah']``, di luar isian langkah.
"""
import json

from django.core import signing
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.utils import timezone
from django.utils.dateparse import parse_datetime

from akreditasi.models import AuditLog
from klinis.models import MasterIcd10, SdkiDiagnosis
from klinis.services import ai_poli
from pasien.models import AsuhanPpa, DiagnosisKunjungan
from pasien.services import bedah_draf_teks as baku
from pasien.services.igd_assessment_workflow import (
    WorkflowConflict, WorkflowValidation, authorize_visit, get_visit,
)
from pasien.services.poli_bedah_alur import klasifikasi_urgensi
from pasien.services.poli_rbac import DPJP, PERAWAT, _poli_bedah, alasan_hanya_baca, resolve_role
from pasien.services.poli_rencana import nilai_rencana

PESAN_NONAKTIF = ai_poli.PESAN_NONAKTIF
BEDAH = 'RAJAL_BEDAH'
LANGKAH = 9
KUNCI = 'draf_ai_bedah'
SALT_TIKET = 'poli-ai-draf-bedah'
#: Draf yang masuk brosur; kunci = nama jenis pada rute dan penyimpanan.
BROSUR = {
    'praop': ('Jadwal dan persiapan pra-operasi', baku.PRAOP),
    'luka': ('Perawatan luka di rumah', baku.LUKA),
}
JENIS = (*BROSUR, 'soap')
_OPERATIF = {'OPERASI_ELEKTIF': 'ELEKTIF', 'OPERASI_CITO': 'CITO'}
_PENYERTA = {'DM': 'DM', 'HIPERTENSI': 'HIPERTENSI', 'JANTUNG_PARU': 'JANTUNG_PARU',
             'GANGGUAN_PEMBEKUAN': 'PEMBEKUAN'}
#: Data penyerta yang disebut bila belum ada; ``sumber_data`` Langkah 8 tidak memeriksanya.
_PENYERTA_DIPERIKSA = ((3, 'riwayat_operasi'), (3, 'antikoagulan_status'))

#: Ringkasan SOAP: bagian menurut isian terkode; isian lain masuk objektif.
_SUBJEKTIF = frozenset(
    ('keluhan_utama_bedah', 'onset_gejala_bedah', 'mekanisme_keluhan', 'karakteristik_lesi',
     'gejala_penyerta_bedah', 'riwayat_operasi', 'status_merokok_bedah', 'kehamilan_bedah',
     'antikoagulan_status', 'obat_pengencer', 'alergi_status_bedah', 'ttv_skala_nyeri'))
#: Butir yang selalu masuk ringkasan, apa pun pilihan AI.
_SOAP_WAJIB = frozenset(
    ('keluhan_utama_bedah', 'red_flag_bedah', 'alergi_status_bedah', 'antikoagulan_status',
     'obat_pengencer', 'riwayat_operasi', 'kehamilan_bedah', 'keadaan_umum_bedah', 'lokalis_look',
     'lokalis_feel_move', 'klasifikasi_luka', 'perfusi_bedah', 'interpretasi_radiologi_bedah',
     'interpretasi_pa_bedah', *ai_poli.VITAL_KUNCI, 'ttv_skala_nyeri'))
_BAGIAN_SOAP = ('subjektif', 'objektif', 'asesmen', 'plan')
_ISIAN_PLAN = ('rencana_tindak_lanjut_bedah', 'terapi_status_bedah', 'jadwal_kontrol_bedah',
               'edukasi_topik_bedah')


def pengisi(user, visit, workflow):
    """True bila akun ini DPJP atau perawat yang boleh menulis Langkah 9 kunjungan Bedah ini."""
    if visit.jenis_kunjungan != 'RAJAL' or not _poli_bedah(visit):
        return False
    if alasan_hanya_baca(user, visit, LANGKAH, workflow):
        return False
    try:
        authorize_visit(visit, user, write=True, workflow=workflow, service_line=BEDAH,
                        step=LANGKAH)
    except PermissionDenied:
        return False
    return resolve_role(user, visit) in (DPJP, PERAWAT)


def _wajib_pengisi(user, visit, workflow):
    if not pengisi(user, visit, workflow):
        raise PermissionDenied('Draf bantuan AI hanya untuk DPJP atau perawat yang mengisi '
                               'Langkah 9 kunjungan ini.')


# ── data pasien terkode ─────────────────────────────────────────────────────
def _diagnosis_medis(visit):
    """``[(kode, nama)]`` diagnosis medis aktif; nama dari master, bukan teks yang diketik."""
    kode = list(DiagnosisKunjungan.objects.filter(kunjungan=visit, active=True, ranah='MEDIS')
                .exclude(kode='').order_by('-is_primary', 'pk').values_list('kode', flat=True))
    nama = dict(MasterIcd10.objects.filter(kode__in=kode).values_list('kode', 'nama'))
    return [(k, nama[k]) for k in kode if k in nama]


def _kode(draf, nama):
    nilai = draf.get(nama)
    return {v for v in (nilai if isinstance(nilai, list) else [nilai]) if isinstance(v, str)}


def tanda(visit, workflow):
    """Penanda data pasien yang menentukan butir baku mana yang boleh dipakai."""
    from pasien.schemas_bedah import ANTIKOAGULAN_ANTIPLATELET, KODE_ALERGI_WAJIB_ZAT

    s2, s3, s6 = (ai_poli._draf(workflow, n) for n in (2, 3, 6))
    # Usia pada hari kunjungan, supaya ulang tahun sesudahnya tidak mengubah butir yang berlaku.
    umur = ai_poli._kelompok_umur(visit.pasien, timezone.localtime(visit.tanggal_masuk).date())
    hasil = {{'child': 'ANAK', 'older_adult': 'LANSIA'}.get(umur)}
    hasil |= {_PENYERTA[k] for k in _kode(s3, 'riwayat_operasi') if k in _PENYERTA}
    if any(kode[:3] in ('E10', 'E11', 'E12', 'E13', 'E14') for kode, _ in _diagnosis_medis(visit)):
        hasil.add('DM')
    obat = _kode(s3, 'obat_pengencer')
    if obat & set(ANTIKOAGULAN_ANTIPLATELET):
        hasil.add('PENGENCER')
    if 'KORTIKOSTEROID' in obat:
        hasil.add('KORTIKOSTEROID')
    if 'AKTIF' in _kode(s3, 'status_merokok_bedah'):
        hasil.add('ROKOK')
    kehamilan = _kode(s3, 'kehamilan_bedah') & {'HAMIL', 'MENYUSUI'}
    if kehamilan:
        hasil |= kehamilan | {'HAMIL_MENYUSUI'}
    if _kode(s3, 'alergi_status_bedah') & set(KODE_ALERGI_WAJIB_ZAT):
        hasil.add('ALERGI')
    if 'KOTOR_INFEKSI' in _kode(s6, 'klasifikasi_luka'):
        hasil.add('LUKA_KOTOR')
    if 'LUKA_BAKAR' in _kode(s6, 'klasifikasi_luka') | _kode(s2, 'mekanisme_keluhan'):
        hasil.add('LUKA_BAKAR')
    hasil.add(_OPERATIF.get(klasifikasi_urgensi(workflow)))
    return hasil - {None}


def _rujukan(visit, workflow, *, penyerta=True):
    """``ai_poli.sumber_data`` ditambah diagnosis tercatat dan data penyerta yang belum ada."""
    sumber = ai_poli.sumber_data(visit, workflow)
    sumber['dipakai'] += [{'langkah': 8, 'butir': f'Diagnosis tercatat: {kode} {nama}'}
                          for kode, nama in _diagnosis_medis(visit)]
    if penyerta:
        label = ai_poli._label_isian()
        sumber['kurang'] += [{'langkah': langkah, 'butir': label[nama]}
                             for langkah, nama in _PENYERTA_DIPERIKSA
                             if not ai_poli._draf(workflow, langkah).get(nama)]
    return sumber


# ── panggilan AI ────────────────────────────────────────────────────────────
def _pilihan(konteks, kandidat, kunci, tugas):
    """Kode kandidat yang dipilih AI, atau ``None`` bila jawabannya tidak sah."""
    data = ai_poli._panggil(
        f'{tugas} untuk DITINJAU petugas, bukan keputusan final. Hanya {kunci} dari kandidat; '
        'jangan menulis teks sendiri. Return JSON {"butir":["..."]}. Konteks: '
        + json.dumps({**konteks, 'kandidat': kandidat}, ensure_ascii=False))
    pilih = data.get('butir') if data else None
    sah = {baris[kunci] for baris in kandidat}
    if (not isinstance(pilih, list) or not pilih
            or not all(isinstance(p, str) and p in sah for p in pilih)):
        return None
    return set(pilih)


def _calon(jenis, visit, workflow, lokasi):
    """Butir baku yang berlaku bagi data pasien saat ini."""
    ada = tanda(visit, workflow)
    if lokasi:
        ada.add(lokasi)
    if lokasi in ('LENGAN_TANGAN', 'TUNGKAI_KAKI'):
        # Anjuran meninggikan anggota gerak tidak ikut bila perfusinya buruk.
        buruk = 'BURUK' in _kode(ai_poli._draf(workflow, 6), 'perfusi_bedah')
        ada.add(lokasi + ('_TANPA_TINGGI' if buruk else '_TINGGI'))
    return [b for b in BROSUR[jenis][1] if not b.syarat or b.syarat in ada]


def _wajib(calon):
    """Kode butir wajib; perubahannya membuat draf yang sudah disetujui tidak berlaku lagi."""
    return [b.kode for b in calon if b.wajib]


def _draf_brosur(jenis, visit, workflow, user, lokasi):
    judul = BROSUR[jenis][0]
    klasifikasi = klasifikasi_urgensi(workflow)
    if jenis == 'praop' and klasifikasi not in _OPERATIF:
        return ai_poli._gagal('Persiapan operasi hanya untuk klasifikasi Rencana Operasi Elektif '
                              'atau Cito. Tetapkan klasifikasi di Langkah 8 lebih dulu.')
    if jenis != 'luka':
        lokasi = ''
    elif lokasi and lokasi not in baku.LOKASI_LUKA:
        return ai_poli._gagal('Lokasi luka tidak dikenal.')
    calon = _calon(jenis, visit, workflow, lokasi)
    konteks = ai_poli.konteks_bedah(visit, workflow)
    if lokasi:
        konteks['lokasi_luka'] = baku.LOKASI_LUKA[lokasi]
    pilih = _pilihan(konteks, [{'kode': b.kode, 'teks': b.teks} for b in calon], 'kode',
                     f'Pilih butir {judul.lower()} yang relevan bagi pasien ini')
    if pilih is None:
        return ai_poli._gagal(ai_poli.PESAN_GAGAL)
    butir = [{'kode': b.kode, 'teks': b.teks, 'wajib': b.wajib}
             for b in calon if b.wajib or b.kode in pilih]

    sumber = _rujukan(visit, workflow)
    if jenis == 'praop':
        from pasien.schemas_bedah import LABELS

        sumber['dipakai'].append({'langkah': 8, 'butir': 'Klasifikasi kasus: '
                                  + LABELS['klasifikasi_urgensi_bedah'][klasifikasi]})
    elif lokasi:
        sumber['dipakai'].append({'langkah': LANGKAH, 'butir': 'Lokasi luka yang dipilih: '
                                  + baku.LOKASI_LUKA[lokasi]})
    else:
        sumber['kurang'].append({'langkah': LANGKAH, 'butir': 'Lokasi luka belum dipilih'})
    ai_poli._catat(user, f'Draf {judul.lower()} poli bedah')
    tiket = signing.dumps({
        'visit': visit.pk, 'user': user.pk, 'jenis': jenis, 'lokasi': lokasi,
        'wajib': _wajib(calon), 'butir': [b['kode'] for b in butir],
    }, salt=SALT_TIKET, compress=True)
    return {'success': True, 'butir': butir, 'ticket': tiket, 'sumber_data': sumber,
            'perlu_tinjau': not baku.TERTINJAU}


# ── ringkasan SOAP ──────────────────────────────────────────────────────────
def _butir_soap(visit, workflow):
    """``[(bagian, wajib, teks)]`` dari pilihan terkode, angka, dan nama dari master."""
    from pasien.schemas_bedah import LABELS

    label = ai_poli._label_isian()
    baris = {}
    for _, nama, _, judul, nilai in ai_poli._butir_bedah(workflow):
        baris.setdefault(nama, (judul, []))[1].append(str(nilai))
    butir = [('subjektif' if nama in _SUBJEKTIF else 'objektif', nama in _SOAP_WAJIB,
              f'{judul}: {", ".join(nilai)}') for nama, (judul, nilai) in baris.items()]

    def terkode(draf, nama):
        pilihan = LABELS.get(nama, {})
        nilai = draf.get(nama)
        return ', '.join(pilihan[v] for v in (nilai if isinstance(nilai, list) else [nilai])
                         if isinstance(v, str) and v in pilihan)

    langkah8 = ai_poli._draf(workflow, 8)
    for nama in ('diagnosis_utama_bedah', 'lateralitas_diagnosis', 'status_kepastian_diagnosis',
                 'klasifikasi_urgensi_bedah'):
        nilai = terkode(langkah8, nama)
        if nilai:
            butir.append(('asesmen', True, f'{label[nama]}: {nilai}'))
    butir += [('asesmen', True, f'Diagnosis medis: {kode} {nama}')
              for kode, nama in _diagnosis_medis(visit)]
    sdki = list(AsuhanPpa.objects.filter(kunjungan=visit, profesi='PERAWAT', active=True)
                .exclude(status='TERATASI').order_by('pk').values_list('kode', flat=True))
    butir += [('asesmen', False, f'Diagnosis keperawatan: {kode} {nama}') for kode, nama in
              SdkiDiagnosis.objects.filter(kode__in=sdki).order_by('kode')
              .values_list('kode', 'nama')]
    rencana = nilai_rencana(getattr(workflow, 'draft_payload', None))
    for nama in _ISIAN_PLAN:
        nilai = terkode(rencana, nama)
        if nilai:
            butir.append(('plan', nama == 'rencana_tindak_lanjut_bedah', f'{label[nama]}: {nilai}'))
    return butir


def _draf_soap(visit, workflow, user):
    butir = {f'{bagian[0].upper()}{n}': (bagian, wajib, teks)
             for n, (bagian, wajib, teks) in enumerate(_butir_soap(visit, workflow), 1)}
    if not butir:
        return ai_poli._gagal('Belum ada data pengkajian yang bisa diringkas.')
    konteks = ai_poli.konteks_bedah(visit, workflow)
    pilih = _pilihan(
        {'age_band': konteks['age_band'], 'sex': konteks['sex']},
        [{'id': kode, 'teks': teks} for kode, (_, _, teks) in butir.items()], 'id',
        'Pilih data terpenting untuk ringkasan SOAP')
    if pilih is None:
        return ai_poli._gagal(ai_poli.PESAN_GAGAL)
    soap = {nama: '\n'.join(teks for kode, (bagian, wajib, teks) in butir.items()
                            if bagian == nama and (wajib or kode in pilih))
            for nama in _BAGIAN_SOAP}
    sumber = _rujukan(visit, workflow, penyerta=False)
    # Langkah 8 dan 9 di luar ``sumber_data``: sebut yang dipakai dan yang belum ada.
    sumber['dipakai'] += [
        {'langkah': 8 if bagian == 'asesmen' else LANGKAH, 'butir': teks}
        for bagian, _, teks in butir.values()
        if bagian in ('asesmen', 'plan') and not teks.startswith('Diagnosis medis: ')
        and teks in soap[bagian].split('\n')]
    if not (ai_poli._draf(workflow, 8).get('diagnosis_utama_bedah') or _diagnosis_medis(visit)):
        sumber['kurang'].append({'langkah': 8, 'butir': 'Diagnosis medis'})
    if not soap['plan']:
        sumber['kurang'].append({'langkah': LANGKAH, 'butir': 'Rencana tindak lanjut'})
    ai_poli._catat(user, 'Draf ringkasan SOAP poli bedah')
    return {'success': True, 'soap': soap, 'sumber_data': sumber}


def susun(jenis, visit, workflow, user, *, lokasi=''):
    """Draf satu jenis untuk ditinjau; tidak ada yang tersimpan ke rekam klinis."""
    _wajib_pengisi(user, visit, workflow)
    if not ai_poli.ai_poli_aktif():
        return ai_poli._gagal(PESAN_NONAKTIF)
    if workflow is None or not workflow.draft_payload:
        return ai_poli._gagal('Belum ada data pengkajian tersimpan untuk kunjungan ini.')
    if jenis == 'soap':
        return _draf_soap(visit, workflow, user)
    return _draf_brosur(jenis, visit, workflow, user, lokasi)


# ── persetujuan dan tampilan ────────────────────────────────────────────────
def _buka_tulis(visit_pk, actor):
    """Kunci baris kunjungan lalu tegakkan unit, status, workflow, peran, dan DPJP."""
    visit, workflow = get_visit(visit_pk, actor, write=True, lock=True, service_line=BEDAH,
                                step=LANGKAH)
    if workflow is not None and workflow.status == 'FINAL':
        raise WorkflowConflict('Asesmen sudah final; gunakan addendum.')
    _wajib_pengisi(actor, visit, workflow)
    return visit, workflow


def _simpan(workflow, draf):
    """Tulis draf tanpa menaikkan versi, supaya formulir langkah yang terbuka tetap berlaku.

    Isi asesmen berubah, jadi tanda tangan diulang seperti pada simpan langkah.
    """
    workflow.draft_payload = {**workflow.draft_payload, KUNCI: draf}
    workflow.signatures = {}
    workflow.save(update_fields=['draft_payload', 'signatures', 'updated_at'])


def _tolak(pesan):
    return WorkflowValidation({'__all__': [pesan]})


@transaction.atomic
def setujui(visit_pk, actor, jenis, tiket, butir):
    """Simpan butir draf yang sudah ditinjau; hanya butir yang ada pada tiket akun ini."""
    visit, workflow = _buka_tulis(visit_pk, actor)
    if jenis not in BROSUR:
        raise _tolak('Jenis draf tidak dikenal.')
    if not ai_poli.ai_poli_aktif():
        raise _tolak(PESAN_NONAKTIF)
    try:
        klaim = signing.loads(tiket, salt=SALT_TIKET, max_age=ai_poli.UMUR_TIKET)
        sah = (klaim['visit'], klaim['user'], klaim['jenis']) == (visit.pk, actor.pk, jenis)
    except (signing.BadSignature, KeyError, TypeError, ValueError):
        sah = False
    if not sah or workflow is None:
        raise _tolak('Draf sudah kedaluwarsa atau bukan milik Anda. Minta draf baru.')
    wajib = _wajib(_calon(jenis, visit, workflow, klaim['lokasi']))
    if klaim.get('wajib') != wajib:
        raise _tolak('Data pasien atau klasifikasi operasi sudah berubah. Minta draf baru.')
    if (not isinstance(butir, list) or not butir
            or not all(isinstance(k, str) and k in klaim['butir'] for k in butir)):
        raise _tolak('Pilih minimal satu butir dari draf yang ditampilkan.')
    if not set(wajib) <= set(butir):
        raise _tolak('Butir wajib tidak dapat dihapus.')
    judul, daftar = BROSUR[jenis]
    teks = {b.kode: b.teks for b in daftar}
    terpilih = [k for k in klaim['butir'] if k in butir]
    baris = {
        'butir': terpilih, 'teks': [teks[k] for k in terpilih], 'lokasi': klaim['lokasi'],
        'wajib': wajib,
        'sumber': 'AI', 'disetujui_oleh': actor.pk,
        'disetujui_nama': actor.get_full_name() or actor.username,
        'disetujui_pada': timezone.now().isoformat(),
    }
    _simpan(workflow, {**workflow.draft_payload.get(KUNCI, {}), jenis: baris})
    AuditLog.objects.create(
        user=actor, aksi='UPDATE', model_name='POLI_AI',
        object_repr=f'Draf {judul.lower()} disetujui, kunjungan {visit.pk}',
        detail=f'butir={",".join(terpilih)}')
    return tampil(jenis, baris, visit, workflow)


@transaction.atomic
def hapus(visit_pk, actor, jenis):
    """Keluarkan draf yang pernah disetujui dari brosur; jejaknya tetap di ``AuditLog``."""
    visit, workflow = _buka_tulis(visit_pk, actor)
    if jenis not in BROSUR:
        raise _tolak('Jenis draf tidak dikenal.')
    draf = dict((getattr(workflow, 'draft_payload', None) or {}).get(KUNCI, {}))
    lama = draf.pop(jenis, None)
    if lama is None:
        return
    _simpan(workflow, draf)
    AuditLog.objects.create(
        user=actor, aksi='DELETE', model_name='POLI_AI',
        object_repr=f'Draf {BROSUR[jenis][0].lower()} dihapus dari brosur, kunjungan {visit.pk}',
        detail=f'butir={",".join(lama["butir"])}')


def tampil(jenis, baris, visit, workflow):
    """Satu draf tersimpan untuk layar dan cetak; ``None`` bila belum ada.

    ``tercetak`` salah bila butir wajib bagi data pasien sekarang berbeda dari saat disetujui
    (misalnya klasifikasi operasi berubah, atau diabetes atau obat pengencer baru dicatat).
    Pada kunjungan final draf yang sudah disetujui tercetak apa adanya.
    """
    if not baris:
        return None
    final = bool(workflow and workflow.status == 'FINAL')
    return {
        'jenis': jenis, 'judul': BROSUR[jenis][0], 'teks': baris['teks'],
        'lokasi_label': baku.LOKASI_LUKA.get(baris['lokasi'], ''),
        'disetujui_nama': baris['disetujui_nama'],
        'disetujui_pada': timezone.localtime(parse_datetime(baris['disetujui_pada'])).strftime(
            '%d/%m/%Y %H:%M'),
        'perlu_tinjau': not baku.TERTINJAU,
        'tercetak': final or baris.get('wajib') == _wajib(
            _calon(jenis, visit, workflow, baris['lokasi'])),
    }


def tersimpan(visit, workflow):
    """``{jenis: draf tersimpan atau None}``."""
    draf = (getattr(workflow, 'draft_payload', None) or {}).get(KUNCI, {})
    return {jenis: tampil(jenis, draf.get(jenis), visit, workflow) for jenis in BROSUR}


def untuk_cetak(visit, workflow):
    """Draf yang dicetak pada brosur."""
    return [isi for isi in tersimpan(visit, workflow).values() if isi and isi['tercetak']]


def konteks_layar(user, visit, workflow):
    """Data panel draf Langkah 9."""
    draf = tersimpan(visit, workflow)
    return {
        'bisa': pengisi(user, visit, workflow), 'aktif': ai_poli.ai_poli_aktif(),
        'lokasi': list(baku.LOKASI_LUKA.items()),
        'blok': [
            {'jenis': 'praop', 'judul': BROSUR['praop'][0], 'tersimpan': draf['praop'],
             'tombol': 'Bantuan AI: draf persiapan operasi untuk brosur'},
            {'jenis': 'luka', 'judul': BROSUR['luka'][0], 'tersimpan': draf['luka'],
             'tombol': 'Bantuan AI: draf perawatan luka untuk brosur'},
        ],
    }
