"""Rute tampilan kelola audit kepatuhan clinical pathway."""
from django.urls import path

from akreditasi import cp_audit_views

urlpatterns = [
    path('', cp_audit_views.cp_audit_daftar, name='cp_audit_daftar'),
    path('baru/', cp_audit_views.cp_audit_baru, name='cp_audit_baru'),
    path('tarik/', cp_audit_views.cp_audit_tarik, name='cp_audit_tarik'),
    path('<int:pk>/', cp_audit_views.cp_audit_lembar, name='cp_audit_lembar'),
    path('<int:pk>/final/', cp_audit_views.cp_audit_final, name='cp_audit_final'),
    path('<int:pk>/buka/', cp_audit_views.cp_audit_buka, name='cp_audit_buka'),
]
