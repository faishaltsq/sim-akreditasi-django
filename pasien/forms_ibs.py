"""Form HTML jadwal operasi IBS; hanya mengurai isian, aturan bisnis ada di ``services.ibs``."""
from django import forms


class JadwalOperasiForm(forms.Form):
    tanggal_operasi = forms.DateField(required=False)
    jam_mulai = forms.TimeField(required=False)
    durasi_menit = forms.IntegerField(required=False)
    jenis_ok = forms.CharField(required=False, max_length=10)
    ruang_ok = forms.CharField(required=False, max_length=30)
    kode_icd9 = forms.CharField(required=False, max_length=10)
    tindakan_nama = forms.CharField(required=False, max_length=300)
    sisi = forms.CharField(required=False, max_length=10)
    lokasi_anatomi = forms.CharField(required=False, max_length=300)
    anestesi = forms.CharField(required=False, max_length=10)
    kebutuhan_darah = forms.CharField(required=False, max_length=10)
    darah_kolf = forms.IntegerField(required=False)
    puasa_padat_jam = forms.CharField(required=False, max_length=40)
    puasa_cair_jam = forms.CharField(required=False, max_length=40)
    profilaksis_antibiotik = forms.CharField(required=False, max_length=300)
    obat_dihentikan = forms.CharField(required=False, max_length=2000)
    obat_dilanjutkan = forms.CharField(required=False, max_length=2000)
