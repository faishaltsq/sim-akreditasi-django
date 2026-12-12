"""Penerima sinyal akun."""
from django.contrib.auth.signals import user_logged_out
from django.dispatch import receiver

#: Sama dengan ``pasien.poli_workflow_views.DRAF_KUNCI_SESI`` (kunci draf lokal Bedah).
DRAF_KUNCI_SESI = 'poli_draf_kunci'


@receiver(user_logged_out)
def buang_kunci_draf_lokal(sender, request=None, **kwargs):
    """Kunci draf lokal terenkripsi tidak boleh hidup lebih lama dari sesi login.

    Django mem-flush sesi saat logout; ``pop`` ini menjaga perilaku tetap benar
    bila alur logout kelak tidak mem-flush seluruh sesi (Task 6.3).
    """
    sesi = getattr(request, 'session', None)
    if sesi is not None:
        sesi.pop(DRAF_KUNCI_SESI, None)
