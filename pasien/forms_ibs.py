"""Form HTML jadwal operasi IBS; hanya mengurai isian, aturan bisnis ada di ``services.ibs``."""
from django import forms
from django.core.validators import MaxValueValidator, MinValueValidator

from pasien.ibs_models import KOMORBID_CHOICES, AsesmenPraBedah


class JadwalOperasiForm(forms.Form):
    tanggal_operasi = forms.DateField(required=False, label='Tanggal operasi')
    jam_mulai = forms.TimeField(required=False, label='Jam mulai')
    # Batas digit hanya pengaman teknis supaya perkalian ke menit tidak meluap.
    durasi_menit = forms.DecimalField(required=False, label='Perkiraan durasi', max_digits=6, decimal_places=2)
    durasi_satuan = forms.ChoiceField(required=False, label='Satuan durasi',
                                      choices=[('menit', 'menit'), ('jam', 'jam')])
    jenis_ok = forms.CharField(required=False, max_length=10, label='Jenis kamar operasi')
    ruang_ok = forms.CharField(required=False, max_length=30, label='Ruang OK')
    kode_icd9 = forms.CharField(required=False, max_length=10, label='Kode ICD-9-CM')
    tindakan_nama = forms.CharField(required=False, max_length=300, label='Nama rencana tindakan operasi')
    sisi = forms.CharField(required=False, max_length=10, label='Sisi')
    lokasi_anatomi = forms.CharField(required=False, max_length=300, label='Lokasi anatomi')
    anestesi = forms.CharField(required=False, max_length=10, label='Jenis anestesi')
    kebutuhan_darah = forms.CharField(required=False, max_length=10, label='Kebutuhan darah')
    darah_kolf = forms.IntegerField(required=False, label='Jumlah kolf')
    puasa_padat_jam = forms.CharField(required=False, max_length=40, label='Mulai puasa makan padat')
    puasa_cair_jam = forms.CharField(required=False, max_length=40, label='Mulai puasa cairan jernih')
    profilaksis_antibiotik = forms.CharField(required=False, max_length=300, label='Profilaksis antibiotik')
    kategori_operasi = forms.CharField(required=False, max_length=6, label='Kategori operasi')
    asisten_operator = forms.CharField(required=False, max_length=150, label='Asisten operator')
    dokter_anestesi = forms.CharField(required=False, max_length=150, label='Dokter anestesi')
    obat_dihentikan = forms.CharField(required=False, max_length=2000, label='Obat rutin yang dihentikan')
    obat_dilanjutkan = forms.CharField(required=False, max_length=2000, label='Obat rutin yang dilanjutkan')

    def clean(self):
        """Durasi boleh diisi dalam jam; yang disimpan selalu menit bulat."""
        data = super().clean()
        durasi = data.get('durasi_menit')
        if durasi is not None:
            menit = durasi * 60 if data.get('durasi_satuan') == 'jam' else durasi
            if menit != int(menit):
                self.add_error('durasi_menit', 'Harus menghasilkan menit bulat.')
            else:
                data['durasi_menit'] = int(menit)
        return data


class _TigaKeadaan(forms.NullBooleanSelect):
    """Pilihan Ya / Tidak / Belum dinilai (kosong disimpan sebagai None)."""

    def __init__(self, attrs=None):
        super().__init__(attrs)
        self.choices = [('unknown', 'Belum dinilai'), ('true', 'Ya'), ('false', 'Tidak')]


_WAKTU_LOKAL = '%Y-%m-%dT%H:%M'


def _waktu_puasa(label):
    # Input diurai di zona waktu aktif sehingga hasilnya datetime aware.
    return forms.DateTimeField(
        required=False, label=label, input_formats=[_WAKTU_LOKAL],
        widget=forms.DateTimeInput(attrs={'type': 'datetime-local'}, format=_WAKTU_LOKAL))


class AsesmenPraBedahForm(forms.ModelForm):
    """Isian DOC-BED-01 bagian B sampai D; aturan bisnis dan penguncian ada di ``services.asesmen_pra_bedah``."""
    komorbid = forms.MultipleChoiceField(
        required=False, label='Komorbid', choices=KOMORBID_CHOICES, widget=forms.CheckboxSelectMultiple)
    puasa_padat_terakhir = _waktu_puasa('Waktu makan padat terakhir')
    puasa_cair_terakhir = _waktu_puasa('Waktu cairan bening terakhir')

    class Meta:
        model = AsesmenPraBedah
        exclude = ('jadwal', 'pengkaji', 'pengkaji_at', 'dpjp', 'dpjp_at', 'created_at', 'updated_at')
        widgets = {
            'riwayat_operasi_ada': _TigaKeadaan, 'jalan_napas_paten': _TigaKeadaan,
            'riwayat_perdarahan': _TigaKeadaan, 'puasa_memenuhi': _TigaKeadaan,
            'rencana_persiapan': forms.Textarea(attrs={'rows': 3}),
        }
        labels = {
            'riwayat_operasi_jenis': 'Jenis operasi/anestesi sebelumnya',
            'riwayat_operasi_tahun': 'Tahun',
            'riwayat_komplikasi': 'Komplikasi anestesi sebelumnya',
            'riwayat_komplikasi_lain': 'Komplikasi lainnya (sebutkan)',
            'komorbid_lain': 'Komorbid lainnya (sebutkan)',
            'jalan_napas_paten': 'Jalan napas paten',
            'gigi_palsu_perhiasan': 'Gigi palsu/perhiasan',
            'lab_hb': 'Hb', 'lab_leukosit': 'Leukosit', 'lab_trombosit': 'Trombosit',
            'lab_gds': 'GDS', 'lab_pt_aptt_inr': 'PT/aPTT/INR', 'lab_ur_cr': 'Ur/Cr',
            'lab_penunjang_teks': 'EKG/Ro/USG dan penunjang lain',
            'asa': 'Status ASA', 'caprini': 'Kategori risiko Caprini (VTE)',
            'rencana_persiapan': 'Rencana persiapan',
            'puasa_memenuhi': 'Memenuhi syarat puasa (penilaian manual)',
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # Batas HTML mengikuti validator model; validasi server tetap berlaku.
        for nama in ('gcs_e', 'gcs_v', 'gcs_m'):
            validators = self._meta.model._meta.get_field(nama).validators
            self.fields[nama].widget.attrs.update(
                min=max(v.limit_value for v in validators if isinstance(v, MinValueValidator)),
                max=min(v.limit_value for v in validators if isinstance(v, MaxValueValidator)))
