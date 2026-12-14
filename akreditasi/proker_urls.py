from django.urls import path

from . import proker_views

urlpatterns = [
    path('', proker_views.program_daftar, name='proker_program_daftar'),
    path('buat/', proker_views.program_buat, name='proker_program_buat'),
    path('program/<int:pk>/', proker_views.program_layar, name='proker_program_layar'),
    path('program/<int:pk>/isian/', proker_views.program_isian, name='proker_program_isian'),
    path('program/<int:pk>/regulasi/', proker_views.program_regulasi, name='proker_program_regulasi'),
    path('program/<int:pk>/aksi/', proker_views.program_aksi, name='proker_program_aksi'),
    path('struktur/', proker_views.struktur, name='proker_struktur'),
    path('struktur/ubah/', proker_views.struktur_ubah, name='proker_struktur_ubah'),
    path('struktur/anak/', proker_views.struktur_anak, name='proker_struktur_anak'),
    path('program/<int:pk>/data/segarkan/', proker_views.data_segarkan, name='proker_data_segarkan'),
    path('program/<int:pk>/data/manual/', proker_views.data_manual, name='proker_data_manual'),
    path('program/<int:pk>/masalah/', proker_views.masalah_tambah, name='proker_masalah_tambah'),
    path('program/<int:pk>/masalah/kandidat/', proker_views.masalah_jadikan, name='proker_masalah_jadikan'),
    path('program/<int:pk>/masalah/<int:mid>/', proker_views.masalah_ubah, name='proker_masalah_ubah'),
    path('program/<int:pk>/masalah/<int:mid>/hapus/', proker_views.masalah_hapus,
         name='proker_masalah_hapus'),
    path('program/<int:pk>/masalah/<int:mid>/analisis/', proker_views.masalah_analisis,
         name='proker_masalah_analisis'),
    path('program/<int:pk>/bukti/unggah/', proker_views.bukti_unggah, name='proker_bukti_unggah'),
    path('bukti/<int:bid>/unduh/', proker_views.bukti_unduh, name='proker_bukti_unduh'),
]
