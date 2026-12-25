"""Formulir isian survei kepuasan (mode publik dan petugas)."""
import datetime as dt
import re

from django import forms
from django.utils import timezone

from akreditasi.proker_models import MAKS_LAMA_DIRAWAT_HARI, SKEMA_IDENTITAS
from akreditasi.proker_services.survei import NO_RM_MAKS, SARAN_MAKS

HARI_MUNDUR = 60
SKALA = ('1', '2', '3', '4', '5')


def _label(kunci):
    return SKEMA_IDENTITAS[kunci][0]


def _pilihan(kunci):
    return [(p, p) for p in SKEMA_IDENTITAS[kunci][1]]


class SurveiForm(forms.Form):
    """Satu isian ``butir_<kode>`` per butir instrumen; identitas responden boleh kosong."""

    hubungan = forms.ChoiceField(
        label=_label('hubungan'), choices=_pilihan('hubungan'), required=False)
    kelas = forms.ChoiceField(label=_label('kelas'), choices=_pilihan('kelas'), required=False)
    lama_dirawat_hari = forms.CharField(label=_label('lama_dirawat_hari'), required=False)
    pembiayaan = forms.ChoiceField(
        label=_label('pembiayaan'), choices=_pilihan('pembiayaan'), required=False)
    saran_1 = forms.CharField(required=False, strip=False)
    saran_2 = forms.CharField(required=False, strip=False)

    def __init__(self, data=None, *, butir, petugas=False, **kwargs):
        if data is not None:  # NUL dibuang sebelum validasi; PostgreSQL menolaknya
            data = {k: v.replace('\x00', '') for k, v in data.items()}
        super().__init__(data, **kwargs)
        self.butir = list(butir)
        self.petugas = petugas
        for b in self.butir:
            self.fields[f'butir_{b.kode}'] = forms.ChoiceField(
                choices=[(n, n) for n in SKALA], required=True)
        if petugas:
            hari_ini = timezone.localdate()
            self.tanggal_min = hari_ini - dt.timedelta(days=HARI_MUNDUR)
            self.tanggal_maks = hari_ini
            self.fields['tanggal_pengisian'] = forms.CharField(required=False)
            self.fields['no_rm'] = forms.CharField(required=False, max_length=NO_RM_MAKS)
            self.initial.setdefault('tanggal_pengisian', hari_ini.isoformat())

    def clean_lama_dirawat_hari(self):
        teks = self.cleaned_data['lama_dirawat_hari']
        if not teks:
            return None
        if not re.fullmatch(r'[0-9]{1,4}', teks) or int(teks) > MAKS_LAMA_DIRAWAT_HARI:
            raise forms.ValidationError(
                f'{_label("lama_dirawat_hari")} ditulis dengan angka bulat 0 sampai '
                f'{MAKS_LAMA_DIRAWAT_HARI} (hari).')
        return int(teks)

    def clean_tanggal_pengisian(self):
        teks = self.cleaned_data['tanggal_pengisian']
        if not teks:
            return self.tanggal_maks
        try:
            tanggal = dt.date.fromisoformat(teks)
        except ValueError:
            tanggal = None
        if tanggal is None or not self.tanggal_min <= tanggal <= self.tanggal_maks:
            raise forms.ValidationError(
                f'{_label("tanggal_pengisian")} paling lama {HARI_MUNDUR} hari ke belakang dan '
                'tidak di masa depan.')
        return tanggal

    def _saran(self, nama):
        # Baris baru dihitung satu karakter, sama dengan maxlength di peramban.
        teks = self.cleaned_data[nama].replace('\r\n', '\n').strip()
        return teks[:SARAN_MAKS]

    def clean_saran_1(self):
        return self._saran('saran_1')

    def clean_saran_2(self):
        return self._saran('saran_2')

    # ── Untuk tampilan ───────────────────────────────────────────────────

    def pertanyaan(self):
        """[(judul variabel, [baris butir])] menurut urutan instrumen, bernomor 1 dst."""
        kelompok = []
        for nomor, b in enumerate(self.butir, start=1):
            nama = f'butir_{b.kode}'
            judul = b.get_variabel_display()
            if not kelompok or kelompok[-1][0] != judul:
                kelompok.append((judul, []))
            label = b.label_skala or list(SKALA)
            kelompok[-1][1].append({
                'nomor': nomor, 'kode': b.kode, 'nama': nama, 'teks': b.teks,
                'dipilih': self[nama].value() if self.is_bound else None,
                'salah': self.is_bound and nama in self.errors,
                # "1 - Sangat Tidak Puas" -> ("1", "Sangat Tidak Puas")
                'opsi': [(n, teks.partition(' - ')[2] or teks) for n, teks in zip(SKALA, label)],
            })
        return kelompok

    def daftar_galat(self):
        """[(jangkar, pesan)] berurutan seperti di halaman."""
        if not self.is_bound:
            return []
        galat = [(f'isian-{n}', ' '.join(self.errors[n]))
                 for n in ('tanggal_pengisian', 'lama_dirawat_hari', 'no_rm') if n in self.errors]
        galat += [
            (f'tanya-{b.kode}', f'Pertanyaan {nomor} belum dijawab.')
            for nomor, b in enumerate(self.butir, start=1) if f'butir_{b.kode}' in self.errors]
        # Pilihan yang diubah di luar formulir: tetap disebut, bukan ditolak diam-diam.
        galat += [
            (f'isian-{n}', f'{self.fields[n].label or n}: pilihan tidak dikenal.')
            for n in ('hubungan', 'kelas', 'pembiayaan') if n in self.errors]
        return galat

    def jawaban(self):
        return {b.kode: int(self.cleaned_data[f'butir_{b.kode}']) for b in self.butir}

    def identitas(self):
        data = self.cleaned_data
        isi = {k: data[k] for k in ('hubungan', 'kelas', 'pembiayaan') if data[k]}
        if data['lama_dirawat_hari'] is not None:
            isi['lama_dirawat_hari'] = data['lama_dirawat_hari']
        isi['tanggal_pengisian'] = (
            data['tanggal_pengisian'] if self.petugas else timezone.localdate())
        return isi
