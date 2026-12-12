"""Pemuat seed master asuhan (IDNT, DRP) dari fixture JSON bersumber dokumen resmi (ruling S5).

Idempoten: ``update_or_create`` per kunci; ``aktif`` tidak ditimpa dan ``perlu_verifikasi``
hanya diisi True saat baris dibuat. Baris yang sudah diverifikasi manusia (``perlu_verifikasi=False``)
tidak diubah sama sekali. Fixture kosong tidak galat: perintah mencetak peringatan.
"""
import json


def muat_fixture(path):
    return json.loads(path.read_text(encoding='utf-8'))


def seed(model, entri, kunci, bidang, stdout, style):
    """Salin ``entri`` ke ``model``; kembalikan jumlah baris yang diproses."""
    if not entri:
        stdout.write(style.WARNING('master kosong: fixture tidak memuat baris (isi manual lewat admin).'))
        return 0
    for e in entri:
        pencarian = {k: e[k] for k in kunci}
        if model.objects.filter(**pencarian, perlu_verifikasi=False).exists():
            continue  # sudah diverifikasi manusia: jangan sentuh bidang apa pun
        model.objects.update_or_create(
            **pencarian,
            defaults={k: e[k] for k in bidang},
            create_defaults={**pencarian, **{k: e[k] for k in bidang}, 'perlu_verifikasi': True},
        )
    return len(entri)
