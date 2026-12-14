"""Modul pemeriksa kecil untuk menguji pemuat pemeriksa (diimpor lewat MODUL_PEMERIKSA)."""
from akreditasi.proker_services import alur


def pemeriksa_stub(program):
    return ['Pemeriksa stub menghalangi.']


def peringatan_stub(program):
    return ['Peringatan stub.']


alur.daftarkan_pemeriksa(pemeriksa_stub)
alur.daftarkan_peringatan(peringatan_stub)
