"""Form modul Program Kerja Unit."""
from django import forms
from django.contrib.auth.models import User
from django.utils import timezone
from django.utils.functional import cached_property
from django.utils.text import Truncator

from akreditasi.models import Framework, StandardItem, UnitKerja
from akreditasi.proker_models import MasalahUnit, PenugasanPMKP
from akreditasi.proker_services.kesiapan import nama_tampil
from akreditasi.risiko_models import IndikatorMutu


def _kode_baku(kode):
    """Bentuk pembanding kode EP: spasi dirapatkan, huruf besar/kecil diabaikan."""
    return ' '.join(kode.split()).casefold()


class KatalogEP:
    """Katalog EP aktif; satu objek per permintaan agar ``Framework.active()`` dibaca sekali."""

    @cached_property
    def framework(self):
        return Framework.active()

    def pilihan(self):
        """(kode, deskripsi singkat) seluruh EP katalog aktif untuk ``datalist``."""
        if self.framework is None:
            return []
        baris = StandardItem.objects.filter(category__framework=self.framework).order_by(
            'code', 'pk').values_list('code', 'description')
        return [(kode, Truncator(deskripsi).chars(80)) for kode, deskripsi in baris]


class MasalahForm(forms.ModelForm):
    """Tambah atau ubah masalah Tahap 5; U, S, G, dampak, dan probabilitas bernilai 1 sampai 5."""

    kode_ep = forms.CharField(
        label='Elemen penilaian terkait (kode EP)', required=False,
        help_text='Pisahkan beberapa kode dengan koma.',
        widget=forms.TextInput(attrs={'list': 'daftar-kode-ep', 'autocomplete': 'off'}))
    field_order = ['judul', 'uraian', 'sumber_data', 'data_pendukung', 'kode_ep']

    class Meta:
        model = MasalahUnit
        fields = ['judul', 'uraian', 'sumber_data', 'data_pendukung',
                  'u', 's', 'g', 'dampak', 'probabilitas']
        widgets = {
            'uraian': forms.Textarea(attrs={'rows': 2}),
            'data_pendukung': forms.Textarea(attrs={'rows': 2}),
        }

    def __init__(self, *args, katalog=None, **kwargs):
        super().__init__(*args, **kwargs)
        _gaya(self)
        _pilihan_kosong(self.fields['sumber_data'], 'Pilih sumber data')
        self.katalog = katalog or KatalogEP()
        # EP yang sudah tertaut pada masalah ini, walau berasal dari katalog lama.
        self._tertaut = list(self.instance.ep_terkait.all()) if self.instance.pk else []
        self.initial['kode_ep'] = ', '.join(ep.code for ep in self._tertaut)

    def clean_kode_ep(self):
        """Ubah kode dipisah koma menjadi daftar id EP."""
        diketik = {}
        for bagian in self.cleaned_data['kode_ep'].split(','):
            kode = ' '.join(bagian.split())
            if kode:
                diketik.setdefault(kode.casefold(), kode)
        tertaut = {}
        for ep in self._tertaut:
            tertaut.setdefault(_kode_baku(ep.code), []).append(ep.pk)
        ids = [pk for baku in diketik if baku in tertaut for pk in tertaut[baku]]
        baru = {baku: kode for baku, kode in diketik.items() if baku not in tertaut}
        if not baru:
            return ids
        aktif = self.katalog.framework
        aktif_id = aktif.pk if aktif else None
        di_aktif, di_lain = {}, set()
        for pk, kode, framework_id in StandardItem.objects.values_list(
                'pk', 'code', 'category__framework_id'):
            if framework_id == aktif_id:
                di_aktif.setdefault(_kode_baku(kode), []).append(pk)
            else:
                di_lain.add(_kode_baku(kode))
        tidak_dikenal, lama, ganda = [], [], []
        for baku, kode in baru.items():
            cocok = di_aktif.get(baku, [])
            if len(cocok) == 1:
                ids.append(cocok[0])
            elif cocok:
                ganda.append(kode)
            elif baku in di_lain:
                lama.append(kode)
            else:
                tidak_dikenal.append(kode)
        galat = [f'{pesan}: {", ".join(kode)}.' for pesan, kode in (
            ('Kode EP tidak dikenal', tidak_dikenal),
            ('Kode EP hanya ada di katalog lama, tidak di katalog aktif', lama),
            ('Kode EP cocok dengan lebih dari satu elemen di katalog aktif', ganda),
        ) if kode]
        if galat:
            raise forms.ValidationError(galat)
        return ids

    def _save_m2m(self):
        super()._save_m2m()
        self.instance.ep_terkait.set(self.cleaned_data['kode_ep'])


def _pilihan_kosong(field, teks):
    """Ganti teks pilihan kosong bawaan Django (belum diterjemahkan) khusus modul ini."""
    field.choices = [('', teks), *(c for c in field.choices if c[0] != '')]


def _gaya(form):
    for field in form.fields.values():
        pilihan = isinstance(field.widget, forms.Select)
        field.widget.attrs['class'] = 'form-select form-select-sm' if pilihan else 'form-control form-control-sm'


class ProfilIndikatorForm(forms.ModelForm):
    """13 elemen profil indikator (TB-1) yang diisi unit; elemen lain berasal dari kolom indikator."""

    class Meta:
        model = IndikatorMutu
        fields = ['dasar_pemikiran', 'tujuan', 'definisi_operasional', 'kriteria_inklusi',
                  'kriteria_eksklusi', 'metode_pengumpulan', 'sumber_data', 'instrumen',
                  'populasi_sampel', 'periode_pengumpulan', 'periode_analisis',
                  'penyajian_data', 'rujukan_regulasi']
        widgets = {nama: forms.Textarea(attrs={'rows': 2}) for nama in fields}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _gaya(self)

    def clean(self):
        """Samakan akhir baris ke LF: peramban mengirim CRLF, sehingga kirim ulang tanpa ubahan
        bukan perubahan (dan tidak menandai definisi_diubah_at)."""
        data = super().clean()
        for nama, nilai in data.items():
            if isinstance(nilai, str):
                data[nama] = nilai.replace('\r\n', '\n').replace('\r', '\n')
        return data


class IndikatorBaruForm(forms.ModelForm):
    """Indikator mutu unit baru dari masalah; kode, jenis, dan unit ditetapkan oleh sistem."""

    class Meta:
        model = IndikatorMutu
        fields = ['nama_indikator', 'dimensi_mutu', 'numerator', 'denominator', 'target_nilai',
                  'satuan', 'tipe_pengukuran', 'faktor_pengali', 'arah_target', 'pj']

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _gaya(self)
        _pilihan_kosong(self.fields['dimensi_mutu'], 'Pilih dimensi mutu')

    def clean(self):
        data = super().clean()
        nilai = data.get('target_nilai')
        if nilai is not None and nilai < 0:
            self.add_error('target_nilai', 'Target tidak boleh negatif.')
        elif nilai is not None and data.get('tipe_pengukuran') == 'persen' and nilai > 100:
            self.add_error('target_nilai', 'Target persentase harus antara 0 dan 100.')
        return data


class TargetForm(forms.Form):
    """Target tahunan (wajib) dan target triwulan (opsional; kosong menghapus targetnya)."""

    tahunan = forms.DecimalField(label='Target tahunan', max_digits=5, decimal_places=2)
    tw1 = forms.DecimalField(label='Target triwulan 1', required=False, max_digits=5, decimal_places=2)
    tw2 = forms.DecimalField(label='Target triwulan 2', required=False, max_digits=5, decimal_places=2)
    tw3 = forms.DecimalField(label='Target triwulan 3', required=False, max_digits=5, decimal_places=2)
    tw4 = forms.DecimalField(label='Target triwulan 4', required=False, max_digits=5, decimal_places=2)


class CapaianForm(forms.Form):
    """Capaian tahunan manual; angka diurai seperti TargetForm."""

    nilai = forms.DecimalField(label='Nilai capaian', max_digits=6, decimal_places=2)
    sumber = forms.CharField(label='Sumber', max_length=200)


class _PilihanPengguna(forms.ModelChoiceField):
    def label_from_instance(self, user):
        return f'{nama_tampil(user)} ({user.username})'


class _PilihanUnit(forms.ModelChoiceField):
    def label_from_instance(self, unit):
        return f'{unit.code} - {unit.name}'


class PenugasanForm(forms.Form):
    """Penugasan PMKP per unit. Sengaja bukan ModelForm: kombinasi pengguna, unit, dan peran
    yang sudah ada diperbarui oleh view, bukan ditolak sebagai duplikat."""

    user = _PilihanPengguna(label='Pengguna', queryset=User.objects.none(),
                            empty_label='Pilih pengguna')
    unit = _PilihanUnit(label='Unit kerja', queryset=UnitKerja.objects.none(),
                        empty_label='Pilih unit')
    peran = forms.ChoiceField(label='Peran PMKP', choices=PenugasanPMKP.PERAN_CHOICES)
    mulai = forms.DateField(label='Mulai', initial=timezone.localdate,
                            widget=forms.DateInput(format='%Y-%m-%d', attrs={'type': 'date'}))
    selesai = forms.DateField(label='Selesai (opsional)', required=False,
                              widget=forms.DateInput(format='%Y-%m-%d', attrs={'type': 'date'}))

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['user'].queryset = User.objects.filter(is_active=True).select_related(
            'profile').order_by('profile__full_name', 'username')
        self.fields['unit'].queryset = UnitKerja.objects.filter(
            is_active=True, jenjang_proker__isnull=False).order_by('code')
        _gaya(self)

    def clean(self):
        data = super().clean()
        mulai, selesai = data.get('mulai'), data.get('selesai')
        if selesai and selesai < timezone.localdate():
            self.add_error('selesai', 'Tanggal selesai sudah lewat. Gunakan tombol Akhiri untuk '
                                      'menutup penugasan.')
        elif mulai and selesai and selesai < mulai:
            self.add_error('selesai', 'Tanggal selesai tidak boleh sebelum tanggal mulai.')
        return data
