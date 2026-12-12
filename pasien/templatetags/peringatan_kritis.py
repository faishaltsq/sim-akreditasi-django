import logging

from django import template

from pasien.services.eskalasi_kritis import mungkin_penerima

logger = logging.getLogger(__name__)
register = template.Library()


@register.inclusion_tag('pasien/_peringatan_kritis_topbar.html', takes_context=True)
def lencana_peringatan_kritis(context):
    """Lencana topbar; hanya dirender untuk calon penerima eskalasi.

    Lencana tidak boleh menggagalkan halaman: galat apa pun dicatat lalu lencana
    dirender kosong.
    """
    try:
        request = context.get('request')
        user = getattr(request, 'user', None)
        return {'tampil': mungkin_penerima(user, request)}
    except Exception:
        logger.exception('Lencana peringatan kritis gagal dihitung; dirender kosong.')
        return {'tampil': False}
