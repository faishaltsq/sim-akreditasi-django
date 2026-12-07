"""Seed Master Tindakan Poliklinik Bedah dari tabel dokumen v2.3 (Langkah 9).

Yang dimuat hanya yang disebut tabel: nama tindakan, kode ICD-9-CM acuan, pelaksana berwenang,
dan komponen BMHP. Kode ICD-9-CM tidak dibuat: kode yang tidak ada di ``klinis.MasterIcd9`` dilewati
dan dilaporkan supaya koder dapat memperbaikinya (G5), sama seperti pintasan ICD-10. Tidak ada tarif,
harga BMHP, atau jumlah standar di sini.
"""
from django.db import transaction

SUMBER = 'SPEC-2026-12-06-POLI-BEDAH-V2.3'
KELAS_KODE = 'BMHP-BEDAH-POLI'

#: Komponen BMHP yang disebut tabel dokumen (kunci -> nama).
BMHP = {
    'kassa': 'Kassa steril',
    'nacl': 'NaCl 0,9% (larutan pencuci luka)',
    'antiseptik': 'Antiseptik',
    'underpad': 'Underpad',
    'sarung-bersih': 'Sarung tangan bersih',
    'sarung-steril': 'Sarung tangan steril',
    'plester': 'Plester / fiksasi',
    'set-debridement': 'Set debridement / nekrotomi steril',
    'pisau-kuret': 'Pisau bedah / kuret steril',
    'cairan-irigasi': 'Cairan irigasi',
    'dressing-khusus': 'Wound dressing khusus / kassa absorbent',
    'anestesi-topikal': 'Anestesi topikal / lokal',
    'set-aff-hecting': 'Set aff hecting steril (gunting angkat jahitan dan pinset)',
    'set-bedah-minor': 'Set bedah minor steril',
    'anestesi-lokal': 'Anestesi lokal (lidokain) dan spuit',
    'bisturi': 'Bisturi / surgical blade',
    'packing-drain': 'Gauze packing / penrose drain',
    'benang-absorbable': 'Benang jahit absorbable dengan jarum',
    'benang-non-absorbable': 'Benang jahit non-absorbable dengan jarum',
    'pot-pa': 'Pot / formalin spesimen PA',
    'set-ekstraksi-kuku': 'Set ekstraksi kuku steril',
    'tulle': 'Tulle / dressing non-adheren',
    'perban': 'Perban / fiksasi',
    'set-sirkumsisi-biopsi': 'Set sirkumsisi / biopsi / FNAB steril',
    'spuit-jarum-aspirasi': 'Spuit dan jarum aspirasi / biopsi',
    'slide-wadah-pa': 'Slide kaca / wadah spesimen PA / sitologi',
    'kateter-stoma': 'Kateter / kantong stoma / kantong urin baru',
    'jelly': 'Jelly lubrikan',
    'aquades-balon': 'Aquades balon kateter',
    'spuit': 'Spuit',
}

#: Delapan baris tabel master. ``perawat``: MANDIRI (pelaksana utama sesuai RKK) atau ASISTENSI.
TINDAKAN = [
    {'kode': 'perawatan-luka-sederhana', 'nama': 'Perawatan Luka Sederhana',
     'perawat': 'MANDIRI', 'invasif': False, 'pa': False,
     'icd9': ['96.59', '93.57'],
     'bmhp': ['kassa', 'nacl', 'antiseptik', 'underpad', 'sarung-bersih', 'sarung-steril', 'plester']},
    {'kode': 'debridement', 'nama': 'Perawatan Luka Sedang / Kompleks [Necrotomy / Debridement]',
     'perawat': 'ASISTENSI', 'invasif': True, 'pa': False,
     'icd9': ['86.22', '86.28'],
     'bmhp': ['set-debridement', 'pisau-kuret', 'kassa', 'cairan-irigasi', 'antiseptik',
              'dressing-khusus', 'sarung-steril', 'anestesi-topikal', 'underpad']},
    {'kode': 'angkat-jahitan', 'nama': 'Angkat Jahitan [Aff Hecting]',
     'perawat': 'MANDIRI', 'invasif': False, 'pa': False,
     'icd9': ['97.83', '97.84', '97.38', '97.43'],
     'bmhp': ['set-aff-hecting', 'kassa', 'antiseptik', 'nacl', 'plester', 'sarung-steril']},
    {'kode': 'insisi-drainase-abses', 'nama': 'Insisi & Drainase Abses',
     'perawat': 'ASISTENSI', 'invasif': True, 'pa': False,
     'icd9': ['86.04', '49.01'],
     'bmhp': ['set-bedah-minor', 'bisturi', 'anestesi-lokal', 'kassa', 'packing-drain',
              'antiseptik', 'sarung-steril', 'underpad']},
    {'kode': 'eksisi-tumor-jinak', 'nama': 'Ekstirpasi / Eksisi Tumor Jinak [Lipoma / Ateroma / Klavus / Kista]',
     'perawat': 'ASISTENSI', 'invasif': True, 'pa': True,
     'icd9': ['83.39', '83.49', '86.21'],
     'bmhp': ['set-bedah-minor', 'anestesi-lokal', 'benang-absorbable', 'benang-non-absorbable',
              'bisturi', 'kassa', 'antiseptik', 'sarung-steril', 'pot-pa']},
    {'kode': 'ekstraksi-kuku', 'nama': 'Ekstraksi Kuku [Rosser Plasty / Partial-Total Nail Avulsion]',
     'perawat': 'ASISTENSI', 'invasif': True, 'pa': False,
     'icd9': ['86.23', '86.27'],
     'bmhp': ['set-ekstraksi-kuku', 'anestesi-lokal', 'kassa', 'antiseptik', 'nacl', 'tulle',
              'perban', 'sarung-steril']},
    {'kode': 'sirkumsisi-biopsi-fnab', 'nama': 'Sirkumsisi / Biopsi Insisi-Eksisi / FNAB',
     'perawat': 'ASISTENSI', 'invasif': True, 'pa': True,
     'icd9': ['64.0', '86.11', '85.12'],
     'bmhp': ['set-sirkumsisi-biopsi', 'anestesi-lokal', 'spuit-jarum-aspirasi', 'benang-absorbable',
              'kassa', 'antiseptik', 'slide-wadah-pa']},
    {'kode': 'stoma-kateter-drain', 'nama': 'Perawatan & Ganti Stoma / Kateter / Drain',
     'perawat': 'MANDIRI', 'invasif': False, 'pa': False,
     'icd9': ['57.95', '97.16', '97.82'],
     'bmhp': ['kateter-stoma', 'jelly', 'aquades-balon', 'spuit', 'kassa', 'antiseptik', 'nacl',
              'plester', 'sarung-bersih']},
]
TANPA_TINDAKAN = {'kode': 'tidak-ada-tindakan', 'nama': 'Tidak Ada Tindakan Tambahan',
                  'perawat': 'MANDIRI', 'invasif': False, 'pa': False, 'icd9': [], 'bmhp': []}


def _kunci_kode(kode):
    return (kode or '').replace('.', '').strip()


def _master_icd9():
    from klinis.models import MasterIcd9
    return {_kunci_kode(baris.kode): baris for baris in MasterIcd9.objects.all()}


def kode_icd9_tidak_cocok():
    """``[{'kode': tindakan, 'nama': ..., 'icd9': [...]}]`` untuk kode acuan yang tidak ada di master."""
    master = _master_icd9()
    hasil = []
    for baris in TINDAKAN:
        hilang = [kode for kode in baris['icd9'] if _kunci_kode(kode) not in master]
        if hilang:
            hasil.append({'kode': baris['kode'], 'nama': baris['nama'], 'icd9': hilang})
    return hasil


@transaction.atomic
def seed():
    """Muat master; aman diulang. Mengembalikan ringkasan dan daftar kode ICD-9-CM yang dilewati."""
    from klinis.models import GenerikObat, KelasTerapiObat, ProdukFarmasi
    from pasien.tindakan_models import TindakanPoliBmhp, TindakanPoliIcd9, TindakanPoliMaster

    kelas, _ = KelasTerapiObat.objects.update_or_create(
        kode=KELAS_KODE, defaults={'nama': 'BMHP Poliklinik Bedah', 'kind': 'BMHP'})
    produk = {}
    for kunci, nama in BMHP.items():
        kode = f'bmhp-bedah-{kunci}'
        generik, _ = GenerikObat.objects.update_or_create(
            kode=kode, defaults={'nama': nama, 'kelas': kelas, 'bentuk': 'BMHP',
                                 'dispense_unit': 'unit'})
        # Harga dan aktivasi sengaja tidak diisi: aktivasi memerlukan reviewer dan sumber (clean()).
        produk[kunci], _ = ProdukFarmasi.objects.get_or_create(
            kode=kode, defaults={'nama': nama, 'generik': generik, 'kind': 'BMHP', 'active': False,
                                 'source_version': SUMBER})
    master_icd9 = _master_icd9()
    dilewati = []
    for urutan, baris in enumerate(TINDAKAN + [TANPA_TINDAKAN], start=1):
        tanpa = baris is TANPA_TINDAKAN
        master, _ = TindakanPoliMaster.objects.update_or_create(
            kode=baris['kode'],
            defaults={'nama': baris['nama'], 'urutan': urutan, 'dokter_boleh': True,
                      'perawat_peran': baris['perawat'], 'invasif': baris['invasif'],
                      'picu_pa': baris['pa'], 'tanpa_tindakan': tanpa, 'aktif': True,
                      'sumber': SUMBER})
        hilang = []
        for kode in baris['icd9']:
            icd9 = master_icd9.get(_kunci_kode(kode))
            if icd9 is None:
                hilang.append(kode)
                continue
            TindakanPoliIcd9.objects.get_or_create(master=master, icd9=icd9)
        if hilang:
            dilewati.append({'kode': baris['kode'], 'nama': baris['nama'], 'icd9': hilang})
        for kunci in baris['bmhp']:
            TindakanPoliBmhp.objects.get_or_create(master=master, produk=produk[kunci])
    return {'master': len(TINDAKAN) + 1, 'bmhp': len(BMHP), 'dilewati': dilewati}
