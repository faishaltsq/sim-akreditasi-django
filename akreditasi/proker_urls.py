from django.urls import path

from . import proker_views

urlpatterns = [
    path('struktur/', proker_views.struktur, name='proker_struktur'),
    path('struktur/ubah/', proker_views.struktur_ubah, name='proker_struktur_ubah'),
    path('struktur/anak/', proker_views.struktur_anak, name='proker_struktur_anak'),
]
