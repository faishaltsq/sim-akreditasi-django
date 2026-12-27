"""Isian awal CPPT (Task 15): header profesi dan teks S/O/A/P yang dapat disunting.

Kedua fungsi publik di modul ini hanya membaca. Tidak ada nilai klinis yang
dikarang: yang belum ada di draf atau di data penunjang ditulis apa adanya
sebagai "belum tercatat" supaya kekosongan terlihat oleh dokter.
"""
from __future__ import annotations

from decimal import Decimal

from django.core.exceptions import ObjectDoesNotExist
from django.utils import timezone

from pasien.workflow_schemas import (
    EDEMA_LABELS, EDUKASI_KARDIO_LABELS, HEPATOMEGALI_LABELS, JADWAL_KONTROL_LABELS,
    JVP_LABELS, STEP_LABELS,
)

from .poli_rencana import nilai_rencana
from .poli_weight import weight_delta

#: Nama hari dan bulan tetap berbahasa Indonesia untuk header CPPT.
HARI_INDONESIA = ('Senin', 'Selasa', 'Rabu', 'Kamis', 'Jumat', 'Sabtu', 'Minggu')
BULAN_INDONESIA = (
    'Januari', 'Februari', 'Maret', 'April', 'Mei', 'Juni',
    'Juli', 'Agustus', 'September', 'Oktober', 'November', 'Desember',
)

BELUM = 'Belum tercatat'
BELUM_KECIL = 'belum tercatat'

#: Status OrderPenunjang yang dibaca modul ini; salinan pilihan pada model.
STATUS_SELESAI = 'SELESAI'
STATUS_BATAL = 'BATAL'

#: Parameter penunjang yang selalu tampil di O.
PARAMETER_PENUNJANG = ('TROPONIN', 'EGFR', 'KALIUM', 'INR')
#: Hanya dua parameter ini yang punya ambang di pasien.services.nilai_kritis.
PARAMETER_KRITIS = ('KALIUM', 'INR')
LABEL_PARAMETER = {
    'LVEF': 'LVEF', 'TROPONIN': 'Troponin', 'EGFR': 'eGFR',
    'KALIUM': 'Kalium', 'INR': 'INR',
}


def _teks(nilai):
    if nilai in (None, ''):
        return BELUM_KECIL
    teks = str(nilai).strip()
    return teks or BELUM_KECIL


def _sebut(kode, peta):
    """Label dari kamus; kode yang tidak dikenal ditampilkan apa adanya."""
    if kode in (None, ''):
        return BELUM_KECIL
    return peta.get(kode, kode)


def _peta(nama):
    peta = STEP_LABELS.get(nama)
    return peta if isinstance(peta, dict) else {}


def _langkah(draf, kode):
    nilai = draf.get(kode) if isinstance(draf, dict) else None
    return nilai if isinstance(nilai, dict) else {}


def _nilai_fisik(fisik, kunci):
    """Bentuk draf Langkah 6 bisa bersarang di 'fisik_kardio' atau datar."""
    bersarang = fisik.get('fisik_kardio') if isinstance(fisik, dict) else None
    if isinstance(bersarang, dict) and bersarang.get(kunci) not in (None, ''):
        return bersarang.get(kunci)
    return fisik.get(kunci) if isinstance(fisik, dict) else None


def _tanggal_pendek(nilai):
    if nilai is None:
        return 'tanggal tidak tercatat'
    return nilai.strftime('%d/%m/%Y')


def _tanggal_indonesia(saat):
    return (
        f"{HARI_INDONESIA[saat.weekday()]}, {saat.day:02d} "
        f"{BULAN_INDONESIA[saat.month - 1]} {saat.year}"
    )


def _hari_berlaku(izin, hari):
    mode = (getattr(izin, 'validity_mode', '') or '').upper()
    berakhir = getattr(izin, 'tanggal_berakhir', None)
    if mode == 'LIFETIME' or berakhir is None:
        return True
    return berakhir >= hari


def _urut_terbit(izin):
    terbit = getattr(izin, 'tanggal_terbit', None)
    return terbit.toordinal() if terbit is not None else 0


def _pilih_izin(izin_list, hari):
    """Izin yang masih berlaku; utamakan lokal RS lalu terbit paling baru."""
    layak = [izin for izin in izin_list if _hari_berlaku(izin, hari)]
    if not layak:
        return None
    layak.sort(key=lambda izin: (
        0 if getattr(izin, 'is_local_rs', False) else 1,
        -_urut_terbit(izin),
    ))
    return layak[0]


def _izin_teks(kode, izin_list, hari):
    sejenis = [
        izin for izin in izin_list
        if (getattr(izin, 'subtype', '') or '').upper() == kode
    ]
    pilihan = _pilih_izin(sejenis, hari)
    if pilihan is None:
        return BELUM
    nomor = (getattr(pilihan, 'nomor_izin', '') or '').strip()
    if not nomor:
        return BELUM
    return f'{kode} {nomor}'


def header_cppt(actor, visit, sekarang=None):
    """Header CPPT: hari dan tanggal, jam WIB, nama dan gelar, profesi, SIP/STR."""
    from sdm.models import Pegawai

    saat = sekarang or timezone.now()
    if timezone.is_naive(saat):
        saat = timezone.make_aware(saat, timezone.get_default_timezone())
    saat = timezone.localtime(saat)

    pegawai = None
    if actor is not None:
        pegawai = Pegawai.objects.filter(akun=actor).first()

    profil_pribadi = None
    if pegawai is not None:
        try:
            profil_pribadi = pegawai.profil_pribadi
        except ObjectDoesNotExist:
            profil_pribadi = None

    gelar_depan = (getattr(profil_pribadi, 'gelar_depan', '') or '').strip()
    gelar_belakang = (getattr(profil_pribadi, 'gelar_belakang', '') or '').strip()
    nama_lengkap = (getattr(pegawai, 'nama_lengkap', '') or '').strip()
    if not nama_lengkap and actor is not None:
        nama_lengkap = (actor.get_full_name() or '').strip() or actor.get_username()
    nama = ' '.join(part for part in (gelar_depan, nama_lengkap, gelar_belakang) if part)

    profesi = ''
    profil_akun = getattr(actor, 'profile', None)
    if profil_akun is not None and hasattr(profil_akun, 'get_profesi_display'):
        profesi = profil_akun.get_profesi_display() or ''

    izin = list(pegawai.izin_profesi.all()) if pegawai is not None else []
    hari = saat.date()
    return {
        'id_pegawai': (getattr(pegawai, 'nomor_pegawai', '') or '').strip(),
        'hari_tanggal': _tanggal_indonesia(saat),
        'jam': f'{saat:%H:%M} WIB',
        'nama': nama,
        'profesi': profesi,
        'sip': _izin_teks('SIP', izin, hari),
        'str': _izin_teks('STR', izin, hari),
        'terkunci_pada': saat.isoformat(),
    }


def _order_selesai(visit):
    from pasien.models import OrderPenunjang

    return (
        OrderPenunjang.objects
        .filter(kunjungan=visit, status=STATUS_SELESAI)
        .order_by('-pk')
    )


def _nilai_kritis(nama, nilai, order):
    """KALIUM dan INR ditentukan ambangnya; parameter lain (troponin, eGFR)
    ditandai petugas lewat penanda kritis pada order."""
    if nama not in PARAMETER_KRITIS:
        return bool(getattr(order, 'is_critical_value', False))
    from .nilai_kritis import deteksi_nilai_kritis

    try:
        return deteksi_nilai_kritis(nama, nilai) is not None
    except (ArithmeticError, TypeError, ValueError):
        return False


def _penunjang(visit):
    """LVEF terbaru dan nilai parameter terbaru per nama dari order SELESAI."""
    lvef = None
    nilai = {}
    for order in _order_selesai(visit):
        if lvef is None:
            lvef_order = getattr(order, 'lvef', None)
            if lvef_order is not None:
                lvef = lvef_order
        for item in order.parameter_list or ():
            if not isinstance(item, dict):
                continue
            nama = str(item.get('parameter') or '').strip().upper()
            if not nama or nama in nilai:
                continue
            nilai[nama] = {
                'nilai': item.get('nilai'),
                'satuan': item.get('satuan') or '',
                'kritis': _nilai_kritis(nama, item.get('nilai'), order),
            }
    return lvef, nilai


def _map(sistole, diastole):
    from pasien.models import hitung_map

    try:
        return hitung_map(sistole, diastole)
    except (ArithmeticError, TypeError, ValueError):
        return None


def _angka(nilai):
    teks = str(nilai)
    return teks[:-2] if teks.endswith('.0') else teks


def _baris_ttv(draf):
    sistole = draf.get('ttv_sistole')
    diastole = draf.get('ttv_diastole')
    if sistole in (None, '') and diastole in (None, ''):
        bagian = ['TD belum tercatat']
    else:
        bagian = [f'TD {_teks(sistole)}/{_teks(diastole)} mmHg']
    tekanan = _map(sistole, diastole)
    if tekanan is not None:
        bagian.append(f'MAP {_angka(tekanan)} mmHg')
    bagian.append(f'Nadi {_teks(draf.get("ttv_nadi"))} x/menit')
    irama = draf.get('irama_nadi') or draf.get('ttv_irama_nadi')
    bagian.append(f'Irama nadi: {_sebut(irama, _peta("irama_nadi"))}')
    bagian.append(f'RR {_teks(draf.get("ttv_rr"))} x/menit')
    bagian.append(f'Suhu {_teks(draf.get("ttv_suhu"))} derajat Celsius')
    bagian.append(f'SpO2 {_teks(draf.get("ttv_spo2"))} persen')
    return ', '.join(bagian)


def _baris_berat(visit, bb):
    bagian = [f'Berat badan {_teks(bb)} kg']
    delta = weight_delta(visit, bb)
    if delta is not None:
        selisih = (
            f"selisih {delta['value']:+.1f} kg dari "
            f"{_tanggal_pendek(delta.get('previous_visit_at'))}"
        )
        if delta['value'] >= Decimal('2'):
            selisih += ' [PERINGATAN naik >= 2 kg]'
        bagian.append(selisih)
    return ', '.join(bagian)


def _baris_fisik(draf6):
    return '; '.join((
        f'JVP: {_sebut(_nilai_fisik(draf6, "jvp"), JVP_LABELS)}',
        f'Bunyi jantung: {_sebut(_nilai_fisik(draf6, "bunyi_jantung"), _peta("bunyi_jantung"))}',
        f'Bunyi napas/ronki: {_sebut(_nilai_fisik(draf6, "bunyi_napas"), _peta("bunyi_napas"))}',
        f'Hepatomegali: {_sebut(_nilai_fisik(draf6, "hepatomegali"), HEPATOMEGALI_LABELS)}',
        f'Edema: {_sebut(_nilai_fisik(draf6, "edema_ekstremitas"), EDEMA_LABELS)}',
    ))


def _baris_penunjang(visit):
    lvef, nilai = _penunjang(visit)
    potongan = []
    penanda = []
    if lvef is not None:
        potongan.append(f'LVEF {_teks(lvef)} persen')
        penanda.append({
            'parameter': 'LVEF', 'nilai': str(lvef), 'satuan': 'persen', 'kritis': False,
        })
    for nama in PARAMETER_PENUNJANG:
        data = nilai.get(nama)
        label = LABEL_PARAMETER.get(nama, nama)
        if data is None:
            potongan.append(f'{label} belum tercatat')
            continue
        baris = f'{label} {_teks(data["nilai"])}'.strip()
        if data['satuan']:
            baris = f'{baris} {data["satuan"]}'
        if data['kritis']:
            baris += ' [KRITIS]'
        potongan.append(baris)
        penanda.append({
            'parameter': nama, 'nilai': str(data['nilai']),
            'satuan': data['satuan'], 'kritis': data['kritis'],
        })
    return 'Penunjang terakhir: ' + ', '.join(potongan), penanda


def _label_daftar(nilai, peta):
    if not nilai:
        return BELUM_KECIL
    if isinstance(nilai, (list, tuple)):
        label = [peta.get(kode, kode) for kode in nilai if kode]
        return ', '.join(label) if label else BELUM_KECIL
    return peta.get(nilai, nilai)


def _labels_bedah():
    from pasien import schemas_bedah as sb

    return sb.LABELS


def _ukuran_lesi(draf6):
    ukuran = [draf6.get(nama) for nama in ('lesi_panjang_cm', 'lesi_lebar_cm', 'lesi_kedalaman_cm')]
    if all(nilai in (None, '') for nilai in ukuran):
        return BELUM_KECIL
    return ' x '.join(_teks(_angka(n)) for n in ukuran) + ' cm'


def _isian_awal_bedah(visit, workflow):
    """Isian S/O/A/P awal CPPT Poli Bedah dari draf Langkah 3 sampai 9; hanya membaca.

    Memakai field dan label Bedah (keluhan bedah, status lokalis, penunjang radiologi dan PA,
    klasifikasi urgensi, rencana tindak lanjut). Yang belum ada ditulis "belum tercatat".
    """
    from pasien.models import OrderPenunjang

    from .professional_presentation import active_drugs

    label = _labels_bedah()
    draf = getattr(workflow, 'draft_payload', None) or {}

    draf3 = _langkah(draf, '3')
    keluhan = _sebut(draf3.get('keluhan_utama_bedah'), label['keluhan_utama_bedah'])
    if draf3.get('keluhan_utama'):
        keluhan = f'{keluhan}; {draf3["keluhan_utama"]}' if keluhan != BELUM_KECIL else draf3['keluhan_utama']
    antikoagulan = _sebut(draf3.get('antikoagulan_status'), label['antikoagulan_status'])
    subjektif = '\n'.join((
        f'Keluhan utama: {keluhan}',
        f'Anamnesis: {_teks(draf3.get("anamnesis_rps"))}',
        f'Karakteristik benjolan / luka: '
        f'{_sebut(draf3.get("karakteristik_lesi"), label["karakteristik_lesi"])}',
        f'Gejala penyerta: {_label_daftar(draf3.get("gejala_penyerta_bedah"), label["gejala_penyerta_bedah"])}',
        f'Obat pengencer darah / antikoagulan: {antikoagulan}',
        f'Alergi: {_sebut(draf3.get("alergi_status_bedah"), label["alergi_status_bedah"])}',
    ))

    draf4 = _langkah(draf, '4')
    bb = draf4.get('berat_badan')
    draf6 = _langkah(draf, '6')
    draf7 = _langkah(draf, '7')
    baris_penunjang, penanda = _penunjang_bedah(visit)
    objektif = '\n'.join((
        _baris_ttv(draf4),
        _baris_berat(visit, bb),
        _baris_antropometri(draf4),
        f'Risiko jatuh: '
        f'{_sebut(_langkah(draf, "5").get("risiko_jatuh_bedah"), label["risiko_jatuh_bedah"])}',
        f'Keadaan umum: {_sebut(draf6.get("keadaan_umum_bedah"), label["keadaan_umum_bedah"])}',
        f'Status lokalis (inspeksi): {_sebut(draf6.get("lokalis_look"), label["lokalis_look"])}; '
        f'ukuran lesi {_ukuran_lesi(draf6)}',
        f'Palpasi dan gerak: {_sebut(draf6.get("lokalis_feel_move"), label["lokalis_feel_move"])}',
        f'Perfusi perifer: {_sebut(draf6.get("perfusi_bedah"), label["perfusi_bedah"])}',
        f'Radiologi: {_sebut(draf7.get("status_radiologi_bedah"), label["status_radiologi_bedah"])}; '
        f'interpretasi {_sebut(draf7.get("interpretasi_radiologi_bedah"), label["interpretasi_radiologi_bedah"])}',
        f'Patologi anatomi: {_sebut(draf7.get("status_pa_bedah"), label["status_pa_bedah"])}; '
        f'interpretasi {_sebut(draf7.get("interpretasi_pa_bedah"), label["interpretasi_pa_bedah"])}',
        f'Klasifikasi luka: {_sebut(draf6.get("klasifikasi_luka"), label["klasifikasi_luka"])}',
        baris_penunjang,
    ))

    draf8 = _langkah(draf, '8')
    utama = visit.diagnoses.filter(active=True, is_primary=True).first()
    if utama is not None:
        nama_diagnosis = ' '.join(b for b in ((utama.kode or '').strip(), (utama.nama or '').strip()) if b)
    else:
        nama_diagnosis = (draf8.get('diagnosa_utama') or '').strip()
    asesmen = [f'Diagnosis utama: {nama_diagnosis or "belum ditetapkan"}']
    asesmen.extend(
        f'Diagnosis sekunder: {" ".join(b for b in ((d.kode or "").strip(), d.nama.strip()) if b)}'
        for d in visit.diagnoses.filter(active=True, is_primary=False, ranah='MEDIS'))
    if draf8.get('lateralitas_diagnosis'):
        asesmen.append(f'Sisi anatomi: {_sebut(draf8["lateralitas_diagnosis"], label["lateralitas_diagnosis"])}')
    if draf8.get('status_kepastian_diagnosis'):
        asesmen.append(
            f'Status kepastian: {_sebut(draf8["status_kepastian_diagnosis"], label["status_kepastian_diagnosis"])}')
    asesmen.append(
        f'Klasifikasi kasus: {_sebut(draf8.get("klasifikasi_urgensi_bedah"), label["klasifikasi_urgensi_bedah"])}')

    plan = []
    for item in active_drugs(visit).get('items') or ():
        isi = ' '.join(
            str(item.get(kunci)).strip() for kunci in ('nama', 'dosis', 'aturan_pakai') if item.get(kunci))
        plan.append(f'Terapi: {isi or BELUM_KECIL}')
    if not plan:
        plan.append(f'Terapi: {BELUM_KECIL}')
    order = [
        (item.nama_pemeriksaan or '').strip()
        for item in OrderPenunjang.objects.filter(kunjungan=visit).exclude(status=STATUS_BATAL)
    ]
    plan.append('Order penunjang: ' + (', '.join(n for n in order if n) or 'tidak ada order'))
    rencana = _langkah(draf, '9')
    plan.append(f'Rencana tindak lanjut: '
                f'{_sebut(rencana.get("rencana_tindak_lanjut_bedah"), label["rencana_tindak_lanjut_bedah"])}')
    plan.append(f'Edukasi: {_label_daftar(rencana.get("edukasi_topik_bedah"), label["edukasi_topik_bedah"])}')
    plan.append(f'Jadwal kontrol: {_sebut(rencana.get("jadwal_kontrol_bedah"), label["jadwal_kontrol_bedah"])}')
    plan.extend(_baris_tindakan(visit))
    return {
        'subjektif': subjektif, 'objektif': objektif,
        'asesmen': '\n'.join(asesmen), 'plan': '\n'.join(plan), 'penanda': penanda,
    }


# ── Poli Bedah: isian menurut profesi penulis ────────────────────────────────

_JENIS_SIKI = (('OBSERVASI', 'Observasi'), ('TERAPEUTIK', 'Terapeutik'), ('EDUKASI', 'Edukasi'),
               ('KOLABORASI', 'Kolaborasi'), ('', 'Intervensi'))
#: Profesi CPPT di luar perawat, gizi, dan apoteker yang membaca asuhan Langkah 8.
_ASUHAN_LAIN = {'FISIOTERAPIS': ('FISIOTERAPI',), 'NAKES_LAIN': ('PSIKOLOGI', 'ROHANI')}


def _baris_antropometri(draf4):
    from pasien.models import hitung_imt

    imt = hitung_imt(draf4.get('berat_badan'), draf4.get('tinggi_badan'))
    nyeri = draf4.get('ttv_skala_nyeri')
    return (f'Tinggi badan {_teks(draf4.get("tinggi_badan"))} cm, IMT {_teks(imt)}, '
            f'skala nyeri (NRS 0-10) {_teks(nyeri)}')


def _penunjang_bedah(visit):
    """Hasil penunjang selesai terbaru; yang ditandai kritis diberi penanda."""
    from .professional_presentation import recent_investigations

    potongan, penanda = [], []
    semua = recent_investigations(visit, limit=None)
    # Tiga hasil terbaru, ditambah hasil bernilai kritis yang lebih lama.
    for hasil in semua[:3] + [h for h in semua[3:] if h.get('is_critical_value')]:
        teks = (hasil.get('interpretasi') or hasil.get('hasil_pemeriksaan') or '').strip()[:200]
        nama = (hasil.get('nama_pemeriksaan') or '').strip()
        baris = f'{nama}: {teks}' if teks else nama
        if hasil.get('is_critical_value'):
            baris += ' [KRITIS]'
            penanda.append({'parameter': nama, 'nilai': teks, 'satuan': '', 'kritis': True})
        potongan.append(baris)
    return 'Penunjang terbaru: ' + ('; '.join(potongan) or 'belum ada hasil'), penanda


def _baris_tindakan(visit):
    """Tindakan poli yang tercatat pada kunjungan, satu baris per tindakan."""
    baris = []
    for t in visit.tindakan_bedah_poli.select_related('master', 'icd9'):
        rinci = [t.get_pelaksana_display()]
        if t.sisi:
            rinci.append(t.get_sisi_display())
        if t.regio:
            rinci.append(f'regio {t.regio}')
        if t.jumlah_lesi > 1:
            rinci.append(f'{t.jumlah_lesi} lesi')
        kode = f' ({t.icd9.kode})' if t.icd9 else ''
        teks = f'Tindakan poli: {t.master.nama}{kode}; {", ".join(rinci)}'
        if t.siki_kode:
            teks += f'; SIKI {t.siki_kode} {t.siki_nama}'
        baris.append(teks)
    return baris


def _asuhan(visit, workflow, *profesi):
    """Asuhan Langkah 8 (sumber tunggal) untuk profesi yang diminta."""
    from .asuhan_ppa import untuk_layar

    semua = untuk_layar(visit, workflow)
    return [butir for kode in profesi for butir in semua.get(kode, [])]


def _judul_asuhan(butir):
    from pasien.asuhan_models import STATUS_ASUHAN

    teks = ' '.join(b for b in (butir['kode'], butir['nama']) if b)
    status = dict(STATUS_ASUHAN).get(butir['status'])
    return f'{teks} [{status}]' if status else teks


def _sambung(baris, kosong):
    return '\n'.join(baris) or f'{kosong}: belum dicatat di Langkah 8'


def _isian_perawat(visit, workflow, dasar):
    asesmen, plan = [], []
    for butir in _asuhan(visit, workflow, 'PERAWAT'):
        isi = butir['isi'] or {}
        asesmen.append(f'Diagnosa keperawatan (SDKI): {_judul_asuhan(butir)}')
        luaran = ' '.join(b for b in (isi.get('slki_kode'), isi.get('slki_nama')) if b)
        if luaran:
            rinci = [f'Luaran (SLKI): {luaran}']
            if isi.get('ekspektasi'):
                rinci.append(f'ekspektasi {isi["ekspektasi"].capitalize()}')
            if isi.get('kriteria'):
                rinci.append(f'kriteria {isi["kriteria"]}')
            if isi.get('target_waktu'):
                rinci.append(f'target {isi["target_waktu"]}')
            asesmen.append('; '.join(rinci))
        for kode_jenis, label in _JENIS_SIKI:
            plan.extend(f'{label}: {s.get("kode", "")} {s.get("nama", "")}'.strip()
                        for s in isi.get('siki') or [] if (s.get('jenis') or '') == kode_jenis)
    plan = ['Intervensi keperawatan (SIKI):', *plan] if plan else [
        'Intervensi keperawatan (SIKI): belum dicatat di Langkah 8']
    return {**dasar, 'asesmen': _sambung(asesmen, 'Diagnosa keperawatan'),
            'plan': '\n'.join(plan + _baris_tindakan(visit))}


def _isian_gizi(visit, workflow):
    """ADIME dari asuhan gizi Langkah 8 serta antropometri dan skrining yang sudah tercatat."""
    label = _labels_bedah()
    draf = getattr(workflow, 'draft_payload', None) or {}
    draf4 = _langkah(draf, '4')
    catatan = _asuhan(visit, workflow, 'GIZI')
    penunjang, penanda = _penunjang_bedah(visit)
    asesmen = [
        f'Antropometri: berat badan {_teks(draf4.get("berat_badan"))} kg; {_baris_antropometri(draf4)}',
        f'Skrining gizi (MST): '
        f'{_sebut(_langkah(draf, "5").get("skrining_gizi_bedah"), label["skrining_gizi_bedah"])}',
        penunjang,
    ]
    diagnosis, intervensi, monitoring, evaluasi = [], [], [], []
    for butir in catatan:
        isi = butir['isi'] or {}
        if isi.get('tanda_gejala'):
            asesmen.append(f'Riwayat asupan dan tanda: {isi["tanda_gejala"]}')
        pes = isi.get('pes') or '; '.join(
            f'{nama} {isi[kunci]}' for kunci, nama in (('etiologi', 'berkaitan dengan'),
                                                       ('tanda_gejala', 'ditandai dengan'))
            if isi.get(kunci))
        diagnosis.append(' · '.join(b for b in (_judul_asuhan(butir), pes) if b))
        if isi.get('preskripsi'):
            intervensi.append(f'Preskripsi diet: {isi["preskripsi"]}')
        if isi.get('monitoring'):
            monitoring.append(isi['monitoring'])
        evaluasi.append(f'Target evaluasi masalah: {_judul_asuhan(butir)}')
    return {
        'asesmen_gizi': '\n'.join(asesmen),
        'diagnosis_gizi': _sambung(diagnosis, 'Diagnosis gizi (PES)'),
        'intervensi': _sambung(intervensi, 'Preskripsi diet'),
        'monitoring': _sambung(monitoring, 'Monitoring'),
        'evaluasi': _sambung(evaluasi, 'Evaluasi'),
        'penanda': penanda,
    }


def _isian_apoteker(visit, workflow, dasar):
    from .asuhan_ppa import drp_belum_ditinjau
    from .professional_presentation import active_drugs

    asesmen, plan = [], []
    belum = drp_belum_ditinjau()
    for butir in _asuhan(visit, workflow, 'FARMASI'):
        isi = butir['isi'] or {}
        status = _judul_asuhan({**butir, 'kode': '', 'nama': isi.get('masalah') or butir['nama']})
        tanda = ' (perlu verifikasi)' if ('MASALAH', butir['kode']) in belum else ''
        asesmen.append(f'Masalah terkait obat (DRP): {status}{tanda}')
        penyebab = isi.get('penyebab_nama') or isi.get('penyebab')
        if penyebab:
            tanda = ' (perlu verifikasi)' if ('PENYEBAB', isi.get('penyebab')) in belum else ''
            asesmen.append(f'Penyebab: {penyebab}{tanda}')
        plan.extend(f'{nama}: {isi[kunci]}' for kunci, nama in (('rencana', 'Rencana'),
                                                              ('catatan', 'Catatan'))
                    if isi.get(kunci))
    for item in active_drugs(visit).get('items') or ():
        obat = ' '.join(str(item.get(k)).strip() for k in ('nama', 'dosis', 'aturan_pakai') if item.get(k))
        plan.append(f'Obat aktif: {obat or BELUM_KECIL}')
    return {**dasar, 'asesmen': _sambung(asesmen, 'Masalah terkait obat'),
            'plan': _sambung(plan, 'Rencana farmasi')}


def _isian_lain(visit, workflow, dasar, profesi):
    asesmen, plan = [], []
    for butir in _asuhan(visit, workflow, *_ASUHAN_LAIN[profesi]):
        isi = butir['isi'] or {}
        asesmen.append(_judul_asuhan(butir))
        asesmen.extend(f'{nama}: {isi[kunci]}' for kunci, nama in (('temuan', 'Temuan'),
                                                                 ('tujuan', 'Tujuan'))
                       if isi.get(kunci))
        plan.extend(f'{nama}: {isi[kunci]}' for kunci, nama in (('intervensi', 'Intervensi'),
                                                              ('evaluasi', 'Evaluasi'))
                    if isi.get(kunci))
    return {**dasar, 'asesmen': _sambung(asesmen, 'Asesmen'), 'plan': _sambung(plan, 'Intervensi')}


def _isian_bedah_profesi(visit, workflow, profesi):
    if profesi == 'NUTRISIONIS':
        return _isian_gizi(visit, workflow)
    dasar = _isian_awal_bedah(visit, workflow)
    if profesi == 'PERAWAT':
        return _isian_perawat(visit, workflow, dasar)
    if profesi == 'APOTEKER':
        return _isian_apoteker(visit, workflow, dasar)
    if profesi in _ASUHAN_LAIN:
        return _isian_lain(visit, workflow, dasar, profesi)
    return dasar


def isian_formulir(visit, workflow, profesi=None):
    """Isian untuk formulir CPPT: gizi juga mendapat bagian SOAP bila layanannya berformat SOAP."""
    isian = isian_awal(visit, workflow, profesi)
    if 'asesmen_gizi' in isian:
        isian = {**isian, 'subjektif': '', 'objektif': isian['asesmen_gizi'],
                 'asesmen': isian['diagnosis_gizi'],
                 'plan': '\n'.join(isian[kunci] for kunci in ('intervensi', 'monitoring', 'evaluasi'))}
    return isian


def isian_awal(visit, workflow, profesi=None):
    """Isian CPPT awal yang dapat disunting; hanya membaca.

    Poli Bedah mengisi menurut profesi penulis (kode ``PROFESI_CPPT``); tanpa profesi memberi
    isian dokter. Jalur lain selalu isian dokter.
    """
    from pasien.models import OrderPenunjang

    from .igd_assessment_workflow import resolve_service_line
    from .professional_presentation import active_drugs

    # Sebelum ada pengkajian (tanpa workflow), jalur layanan dibaca dari unit kunjungan.
    jalur = getattr(workflow, 'service_line', None) or resolve_service_line(visit, None)
    if jalur == 'RAJAL_BEDAH':
        return _isian_bedah_profesi(visit, workflow, profesi)
    draf = getattr(workflow, 'draft_payload', None) or {}

    draf3 = _langkah(draf, '3')
    subjektif = '\n'.join((
        f'Keluhan utama: {_sebut(draf3.get("keluhan_utama_kardio"), _peta("keluhan_utama_kardio"))}',
        f'Anamnesis: {_teks(draf3.get("anamnesis_rps"))}',
        'Kepatuhan obat: ' + _sebut(draf3.get('kepatuhan_obat'), _peta('kepatuhan_obat')),
        'Diet dan efek samping obat: belum tercatat di Langkah 3, isi bila ada.',
    ))

    draf4 = _langkah(draf, '4')
    bb = draf4.get('berat_badan')
    if bb in (None, ''):
        bb = getattr(visit, 'berat_badan', None)
    baris_penunjang, penanda = _baris_penunjang(visit)
    objektif = '\n'.join((
        _baris_ttv(draf4),
        _baris_berat(visit, bb),
        _baris_fisik(_langkah(draf, '6')),
        baris_penunjang,
    ))

    utama = visit.diagnoses.filter(active=True, is_primary=True).first()
    if utama is None:
        diagnosis = 'Diagnosis utama: belum ditetapkan'
    else:
        label = ' '.join(
            bagian for bagian in ((utama.kode or '').strip(), (utama.nama or '').strip())
            if bagian
        )
        diagnosis = f'Diagnosis utama: {label or "belum ditetapkan"}'
    asesmen = [diagnosis]
    klasifikasi = _langkah(draf, '8').get('klasifikasi_fungsional')
    if klasifikasi:
        asesmen.append(
            f'Klasifikasi fungsional: {_sebut(klasifikasi, _peta("klasifikasi_fungsional"))}'
        )
    asesmen.append('Respons terapi: isi (Baik / Cukup Baik / Kurang Optimal)')

    plan = []
    for item in active_drugs(visit).get('items') or ():
        isi = ' '.join(
            str(item.get(kunci)).strip()
            for kunci in ('nama', 'dosis', 'aturan_pakai')
            if item.get(kunci)
        )
        plan.append(f'Terapi: {isi or BELUM_KECIL}')
    if not plan:
        plan.append(f'Terapi: {BELUM_KECIL}')

    order = [
        (item.nama_pemeriksaan or '').strip()
        for item in OrderPenunjang.objects.filter(kunjungan=visit).exclude(status=STATUS_BATAL)
    ]
    plan.append('Order penunjang: ' + (', '.join(n for n in order if n) or 'tidak ada order'))

    rencana = nilai_rencana(draf) or {}
    plan.append(f'Edukasi: {_label_daftar(rencana.get("edukasi"), EDUKASI_KARDIO_LABELS)}')
    plan.append(
        f'Jadwal kontrol: {_label_daftar(rencana.get("jadwal_kontrol"), JADWAL_KONTROL_LABELS)}'
    )

    return {
        'subjektif': subjektif,
        'objektif': objektif,
        'asesmen': '\n'.join(asesmen),
        'plan': '\n'.join(plan),
        'penanda': penanda,
    }
