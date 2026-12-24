"""
Decorator untuk kontrol akses modul Manajemen Pasien berdasarkan unit kerja & profesi user.
"""
from functools import wraps
from django.core.exceptions import PermissionDenied

from pasien.unit_scope import get_unit_scope, scope_kunjungan_qs, scope_pasien_qs


def has_patient_module(user, module_name):
    """True bila ``require_patient_module(module_name)`` meloloskan akun ini.

    Satu aturan untuk dekorator dan template: tombol/menu menuju view modul
    hanya ditampilkan bila view itu tidak akan menjawab 403.
    """
    if getattr(user, 'is_superuser', False):
        return True
    profile = getattr(user, 'profile', None)
    if profile is None:
        return True
    return module_name in profile.get_allowed_patient_modules()


def require_patient_module(module_name):
    """
    Decorator untuk view pasien. Cek apakah user memiliki akses ke modul tertentu
    ('igd', 'rajal', 'pendaftaran', 'ranap', 'farmasi', 'laboratorium', 'master_pasien', 'riwayat').
    Jika tidak, raise PermissionDenied (HTTP 403).
    SUPER_ADMIN / ADMIN_RS / DIREKTUR selalu diizinkan.
    """
    def decorator(view_func):
        @wraps(view_func)
        def _wrapped_view(request, *args, **kwargs):
            if not request.user.is_authenticated:
                from django.conf import settings
                from django.shortcuts import redirect
                return redirect(f"{settings.LOGIN_URL}?next={request.path}")

            if not has_patient_module(request.user, module_name):
                raise PermissionDenied(
                    f"Akses ditolak: Unit kerja Anda tidak memiliki wewenang untuk modul '{module_name}'."
                )
            return view_func(request, *args, **kwargs)
        return _wrapped_view
    return decorator
