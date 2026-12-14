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
]
