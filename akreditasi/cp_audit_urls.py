"""Rute tampilan kelola audit kepatuhan clinical pathway."""
from django.urls import path

from akreditasi import cp_audit_views

urlpatterns = [
    path('', cp_audit_views.cp_audit_daftar, name='cp_audit_daftar'),
    path('baru/', cp_audit_views.cp_audit_baru, name='cp_audit_baru'),
    path('jalur/', cp_audit_views.cp_audit_jalur, name='cp_audit_jalur'),
    path('<int:pk>/cetak/', cp_audit_views.cp_audit_cetak,
         name='cp_audit_cetak'),
    path('formulir-kosong/', cp_audit_views.cp_audit_cetak_kosong,
         name='cp_audit_cetak_kosong'),
    path('jalur/<int:pk>/', cp_audit_views.cp_audit_jalur_ubah,
         name='cp_audit_jalur_ubah'),
    path('tarik/', cp_audit_views.cp_audit_tarik, name='cp_audit_tarik'),
    path('rekap/', cp_audit_views.cp_audit_rekap, name='cp_audit_rekap'),
    path('rekap/sinkron/', cp_audit_views.cp_audit_sinkron, name='cp_audit_sinkron'),
    path('rekap/csv/', cp_audit_views.cp_audit_csv, name='cp_audit_csv'),
    path('<int:pk>/', cp_audit_views.cp_audit_lembar, name='cp_audit_lembar'),
    path('<int:pk>/final/', cp_audit_views.cp_audit_final, name='cp_audit_final'),
    path('<int:pk>/buka/', cp_audit_views.cp_audit_buka, name='cp_audit_buka'),
]
