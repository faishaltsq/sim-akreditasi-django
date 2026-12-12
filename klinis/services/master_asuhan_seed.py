"""Pemuat seed master asuhan (IDNT, DRP) dari fixture JSON bersumber dokumen resmi (ruling S5).

Idempoten: ``update_or_create`` per kunci; ``aktif`` tidak ditimpa dan ``perlu_verifikasi``
hanya diisi True saat baris dibuat. Fixture kosong tidak galat: perintah mencetak peringatan.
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
        model.objects.update_or_create(
            **{k: e[k] for k in kunci},
            defaults={k: e[k] for k in bidang},
            create_defaults={**{k: e[k] for k in kunci}, **{k: e[k] for k in bidang}, 'perlu_verifikasi': True},
        )
    return len(entri)
