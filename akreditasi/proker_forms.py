"""Form modul Program Kerja Unit."""
from django import forms

from akreditasi.proker_models import MasalahUnit


class MasalahForm(forms.ModelForm):
    """Tambah atau ubah masalah Tahap 5; U, S, G, dampak, dan probabilitas bernilai 1 sampai 5."""

    class Meta:
        model = MasalahUnit
        fields = ['judul', 'uraian', 'sumber_data', 'data_pendukung',
                  'u', 's', 'g', 'dampak', 'probabilitas']
        widgets = {
            'uraian': forms.Textarea(attrs={'rows': 2}),
            'data_pendukung': forms.Textarea(attrs={'rows': 2}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            pilihan = isinstance(field.widget, forms.Select)
            field.widget.attrs['class'] = 'form-select form-select-sm' if pilihan else 'form-control form-control-sm'
