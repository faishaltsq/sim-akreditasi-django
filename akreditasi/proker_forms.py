"""Form modul Program Kerja Unit."""
import re
from decimal import Decimal

from django import forms
from django.contrib.auth.models import User
from django.utils import timezone
from django.utils.functional import cached_property
from django.db.models import Q
from django.utils.text import Truncator

from akreditasi.models import Framework, StandardItem, UnitKerja
from akreditasi.mutu_laporan import BULAN_NAMA
from akreditasi.proker_models import (
    KegiatanProker, MasalahUnit, PelaksanaanKegiatan, PenugasanPMKP, RencanaTindakLanjut,
    SasaranBSC, TorKegiatan,
)
from akreditasi.proker_services.kegiatan import PESAN_MASIH_ADA_ITEM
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


class _IsianKodeEP(forms.Form):
    """Isian ``kode_ep`` (kode EP dipisah koma) menjadi M2M ``ep_terkait``."""

    kode_ep = forms.CharField(
        label='Elemen penilaian terkait (kode EP)', required=False,
        help_text='Pisahkan beberapa kode dengan koma.',
        widget=forms.TextInput(attrs={'list': 'daftar-kode-ep', 'autocomplete': 'off'}))

    def _siapkan_ep(self, katalog):
        self.katalog = katalog or KatalogEP()
        # EP yang sudah tertaut pada objek ini, walau berasal dari katalog lama.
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


class MasalahForm(_IsianKodeEP, forms.ModelForm):
    """Tambah atau ubah masalah Tahap 5; U, S, G, dampak, dan probabilitas bernilai 1 sampai 5."""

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
        self._siapkan_ep(katalog)


class PilihanKegiatan:
    """Daftar pilihan formulir kegiatan; dibaca sekali untuk seluruh formulir satu layar."""

    def __init__(self, program):
        self.program = program

    @cached_property
    def sasaran(self):
        return list(SasaranBSC.objects.all())

    @cached_property
    def indikator(self):
        return list(self.program.indikator.select_related('indikator').order_by('pk'))

    @cached_property
    def masalah(self):
        return list(self.program.masalah.order_by('pk'))


class KegiatanForm(_IsianKodeEP, forms.ModelForm):
    """Tambah atau ubah kegiatan Tahap 7; instance harus sudah berisi ``program``."""

    jadwal_bulan = forms.TypedMultipleChoiceField(
        label='Jadwal (bulan pelaksanaan)', required=False, coerce=int,
        choices=list(enumerate(BULAN_NAMA, 1)), widget=forms.CheckboxSelectMultiple)

    field_order = ['sasaran_bsc', 'perspektif', 'program_indikator', 'masalah', 'rincian',
                   'mitigasi', 'kelompok', 'metode', 'jadwal_bulan', 'pj_teks', 'kode_ep',
                   'tanpa_biaya']

    class Meta:
        model = KegiatanProker
        fields = ['perspektif', 'sasaran_bsc', 'program_indikator', 'masalah', 'rincian',
                  'mitigasi', 'kelompok', 'metode', 'jadwal_bulan', 'pj_teks', 'tanpa_biaya']
        widgets = {
            'rincian': forms.Textarea(attrs={'rows': 2}),
            'mitigasi': forms.Textarea(attrs={'rows': 2}),
        }

    def __init__(self, *args, pilihan, katalog=None, **kwargs):
        super().__init__(*args, **kwargs)
        program, k = pilihan.program, self.instance
        _gaya(self)
        self.fields['jadwal_bulan'].widget.attrs.pop('class', None)
        self.fields['tanpa_biaya'].widget.attrs['class'] = 'form-check-input'
        self.fields['rincian'].required = True
        _pilihan_kosong(self.fields['perspektif'], 'Mengikuti sasaran BSC, atau pilih')
        if not isinstance(self.initial.get('jadwal_bulan', []), list):
            self.initial['jadwal_bulan'] = []

        def batasi(nama, queryset, daftar, kosong, pesan):
            field = self.fields[nama]
            field.queryset = queryset
            field.choices = [('', kosong), *daftar]
            field.error_messages['invalid_choice'] = pesan

        # Master nonaktif dan indikator yang tidak lagi disetujui hanya dipertahankan
        # pada kegiatan yang sudah memakainya.
        batasi('sasaran_bsc',
               SasaranBSC.objects.filter(Q(aktif=True) | Q(pk=k.sasaran_bsc_id)),
               [(s.pk, str(s)) for s in pilihan.sasaran if s.aktif or s.pk == k.sasaran_bsc_id],
               'Tanpa sasaran BSC (isi manual)', 'Sasaran BSC tidak tersedia.')
        batasi('program_indikator',
               program.indikator.filter(
                   Q(status_penetapan='DISETUJUI') | Q(pk=k.program_indikator_id)),
               [(p.pk, f'{p.indikator.kode_indikator} - {p.indikator.nama_indikator}'
                 + ('' if p.status_penetapan == 'DISETUJUI' else ' (tidak lagi disetujui)'))
                for p in pilihan.indikator
                if p.status_penetapan == 'DISETUJUI' or p.pk == k.program_indikator_id],
               'Tanpa indikator', 'Hanya indikator program ini yang sudah disetujui.')
        batasi('masalah', program.masalah.all(), [(m.pk, m.judul) for m in pilihan.masalah],
               'Tanpa masalah', 'Masalah tidak tersedia pada program ini.')
        self._siapkan_ep(katalog)

    def clean(self):
        data = super().clean()
        sasaran = data.get('sasaran_bsc')
        # Sasaran diganti sedangkan perspektifnya dibiarkan: perspektif mengikuti sasaran baru.
        # ``instance`` di sini masih berisi nilai tersimpan.
        if (self.instance.pk and sasaran and 'sasaran_bsc' in self.changed_data
                and data.get('perspektif') == self.instance.perspektif):
            data['perspektif'] = sasaran.perspektif
        if data.get('tanpa_biaya') and self.instance.pk and self.instance.rab.exists():
            self.add_error('tanpa_biaya', PESAN_MASIH_ADA_ITEM)
        return data

    def clean_jadwal_bulan(self):
        return sorted(set(self.cleaned_data['jadwal_bulan']))

    def data_layanan(self):
        """``data`` untuk ``buat_kegiatan`` dan ``ubah_kegiatan``."""
        data = {f: self.cleaned_data[f] for f in self._meta.fields}
        data['ep_terkait'] = self.cleaned_data['kode_ep']
        return data


#: Titik pemisah ribuan, koma desimal. "2.5" dan "1,500,000" sengaja tidak diterima.
_ANGKA_ID = re.compile(r'(?:[1-9][0-9]{0,2}(?:\.[0-9]{3})+|[0-9]+)(?:,[0-9]{1,2})?')


PESAN_ANGKA = ('Angka tidak terbaca. Pakai titik untuk ribuan dan koma untuk desimal (paling '
               'banyak 2 angka), misalnya 1.500.000 atau 2,5.')
PESAN_RUPIAH = 'Angka tidak terbaca. Tulis rupiah dengan titik untuk ribuan, misalnya 1.500.000.'


def _angka_id(teks, digit_bulat, pesan=PESAN_ANGKA):
    if teks.startswith('-'):
        raise forms.ValidationError('Angka tidak boleh negatif.')
    if not _ANGKA_ID.fullmatch(teks):
        raise forms.ValidationError(pesan)
    nilai = Decimal(teks.replace('.', '').replace(',', '.'))
    if nilai >= 10 ** digit_bulat:
        raise forms.ValidationError(
            f'Angka terlalu besar; paling banyak {digit_bulat} angka sebelum koma.')
    return nilai


class ItemRABForm(forms.Form):
    """Satu item RAB; volume dan harga dibaca sebagai angka berformat Indonesia."""

    uraian = forms.CharField(label='Uraian', max_length=250)
    volume = forms.CharField(
        label='Volume', widget=forms.TextInput(attrs={'inputmode': 'decimal'}))
    satuan = forms.CharField(label='Satuan', max_length=50)
    harga_satuan = forms.CharField(
        label='Harga satuan (Rp)', widget=forms.TextInput(attrs={'inputmode': 'decimal'}))
    kode_coa = forms.CharField(label='Kode COA (opsional)', max_length=30, required=False)

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _gaya(self)

    def clean_volume(self):
        return _angka_id(self.cleaned_data['volume'], 8)

    def clean_harga_satuan(self):
        nilai = _angka_id(self.cleaned_data['harga_satuan'], 12, PESAN_RUPIAH)
        if nilai != nilai.to_integral_value():
            raise forms.ValidationError('Harga satuan ditulis dalam rupiah utuh, tanpa sen.')
        return nilai


class TorForm(forms.ModelForm):
    class Meta:
        model = TorKegiatan
        fields = ['latar_belakang', 'tujuan', 'sasaran', 'metode', 'jadwal_teks', 'pj']
        widgets = {nama: forms.Textarea(attrs={'rows': 3}) for nama in fields[:-1]}

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _gaya(self)

    def clean(self):
        data = super().clean()
        return {k: v.replace('\r\n', '\n').replace('\r', '\n') if isinstance(v, str) else v
                for k, v in data.items()}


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


# ------------------------------------------------------- Tahap 8 dan 9: pelaksanaan, rapat, RTL

def _tanggal_field(label, **kwargs):
    return forms.DateField(
        label=label, widget=forms.DateInput(format='%Y-%m-%d', attrs={'type': 'date'}), **kwargs)


def _teks_field(label, **kwargs):
    return forms.CharField(
        label=label, required=False, max_length=4000,
        widget=forms.Textarea(attrs={'rows': 2}), **kwargs)


def _baris_lf(data):
    """Samakan akhir baris ke LF agar kirim ulang tanpa ubahan bukan perubahan."""
    return {k: v.replace('\r\n', '\n').replace('\r', '\n') if isinstance(v, str) else v
            for k, v in data.items()}


def _sidik_field():
    """Sidik isi yang dimuat; formulir yang ditolak mempertahankan sidik lamanya."""
    return forms.CharField(required=False, widget=forms.HiddenInput)


class PelaksanaanForm(forms.Form):
    """Realisasi satu bulan; kewajiban per status diperiksa layanan."""

    status = forms.ChoiceField(label='Status', choices=PelaksanaanKegiatan.STATUS_CHOICES)
    tanggal = _tanggal_field('Tanggal pelaksanaan (bila dilakukan)', required=False)
    realisasi_biaya = forms.CharField(
        label='Realisasi biaya (Rp, opsional)', required=False,
        widget=forms.TextInput(attrs={'inputmode': 'decimal'}))
    alasan = _teks_field('Alasan (wajib bila tidak dilakukan)')
    catatan = _teks_field('Catatan (opsional)')
    sidik = _sidik_field()

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        _gaya(self)

    def clean_realisasi_biaya(self):
        teks = self.cleaned_data['realisasi_biaya']
        return _angka_id(teks, 12, PESAN_RUPIAH) if teks else None

    def clean(self):
        return _baris_lf(super().clean())


class RapatForm(forms.Form):
    """Satu rapat monev; ``periode`` (bulan atau triwulan) dipilih menurut jenisnya."""

    periode = forms.IntegerField(label='Periode', widget=forms.Select)
    tanggal = _tanggal_field('Tanggal rapat')
    ringkasan = _teks_field('Ringkasan')
    keputusan = _teks_field('Keputusan')
    sidik = _sidik_field()

    def __init__(self, *args, pilihan=(), **kwargs):
        super().__init__(*args, **kwargs)
        self.fields['periode'].widget.choices = list(pilihan)
        _gaya(self)

    def clean(self):
        return _baris_lf(super().clean())


JUMLAH_AKAR = 5


class RtlForm(forms.Form):
    """Isian RTL: akar masalah 5-Why (paling banyak lima, yang kosong dibuang) dan CAPA."""

    rtl_capa = _teks_field('Rencana tindak lanjut (CAPA)')
    waktu_selesai = _tanggal_field('Waktu selesai', required=False)
    pj = forms.CharField(label='Penanggung jawab', required=False, max_length=200)
    status = forms.ChoiceField(label='Status', choices=RencanaTindakLanjut.STATUS_CHOICES)
    sidik = _sidik_field()

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for n in range(1, JUMLAH_AKAR + 1):
            self.fields[f'akar{n}'] = forms.CharField(
                label=f'Mengapa ke-{n}', required=False, max_length=500)
        _gaya(self)

    def akar(self):
        return [self[f'akar{n}'] for n in range(1, JUMLAH_AKAR + 1)]

    def clean(self):
        data = _baris_lf(super().clean())
        data['akar_masalah'] = [
            data[f'akar{n}'] for n in range(1, JUMLAH_AKAR + 1) if data.get(f'akar{n}')]
        return data


class RtlManualForm(RtlForm):
    """RTL manual dibuat dan diisi sekaligus; ``indikator`` dan ``bulan`` boleh kosong."""

    indikator = forms.ChoiceField(label='Indikator (opsional)', required=False)
    bulan = forms.ChoiceField(
        label='Bulan (opsional)', required=False,
        choices=[('', 'Tanpa bulan'), *((str(n), nama) for n, nama in enumerate(BULAN_NAMA, 1))])

    def __init__(self, *args, indikator=(), **kwargs):
        super().__init__(*args, **kwargs)
        self.peta_indikator = {str(i.pk): i for i in indikator}
        self.fields['indikator'].choices = [
            ('', 'Tanpa indikator'),
            *((pk, f'{i.kode_indikator} - {i.nama_indikator}')
              for pk, i in self.peta_indikator.items())]
        self.order_fields(['indikator', 'bulan'])

    def clean_indikator(self):
        return self.peta_indikator.get(self.cleaned_data['indikator'])

    def clean_bulan(self):
        nilai = self.cleaned_data['bulan']
        return int(nilai) if nilai else None

    def clean_rtl_capa(self):
        nilai = self.cleaned_data['rtl_capa']
        if not nilai:
            raise forms.ValidationError('Rencana tindak lanjut wajib diisi.')
        return nilai
