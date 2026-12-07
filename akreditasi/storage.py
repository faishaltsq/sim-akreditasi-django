"""
Supabase Storage backend untuk Django Storage API.
Memungkinkan FileField / ImageField mengunggah langsung ke bucket Supabase,
kompatibel penuh dengan Vercel serverless di mana local filesystem bersifat efemeral.
"""
import os
import requests
from urllib.parse import urljoin
from django.core.files.storage import Storage
from django.core.files.base import ContentFile
from django.conf import settings
from django.utils.deconstruct import deconstructible

from akreditasi.supabase_auth import kunci_tulis_storage

_KUNCI_KOSONG_DICATAT = False

#: Penanda nama berkas yang disimpan lokal karena kunci tulis Storage tidak
#: tersedia. Prefix ikut tersimpan di kolom ``FileField``, jadi proses lain
#: (cold start Vercel, worker berbeda) tetap tahu berkas ini bukan objek
#: Supabase dan tidak menyusun URL cloud untuknya.
PREFIX_LOKAL = 'lokal/'


@deconstructible
class SupabaseMediaStorage(Storage):
    """Django Storage engine yang menyimpan berkas ke Supabase Storage."""

    def __init__(self, bucket=None):
        self.bucket = bucket or getattr(settings, 'SUPABASE_BUCKET', 'bukti-akreditasi')
        self.supabase_url = getattr(settings, 'SUPABASE_URL', '').rstrip('/')
        self.supabase_key = getattr(settings, 'SUPABASE_KEY', '')

    def _log_kunci_kosong(self):
        """Catat sekali bahwa kunci tulis Storage tidak tersedia."""
        global _KUNCI_KOSONG_DICATAT
        if _KUNCI_KOSONG_DICATAT:
            return
        _KUNCI_KOSONG_DICATAT = True
        import logging
        logging.getLogger(__name__).error(
            'Kunci penulisan Supabase Storage tidak diatur; berkas disimpan lokal. '
            'Atur SUPABASE_STORAGE_SERVICE_KEY atau HC_PRIVATE_STORAGE_SERVICE_KEY.'
        )

    def _storage_lokal(self):
        """Storage berkas lokal untuk nama ber-prefix ``lokal/``."""
        from django.core.files.storage import FileSystemStorage
        return FileSystemStorage(location=getattr(settings, 'MEDIA_ROOT', None))

    @staticmethod
    def _nama_lokal(name):
        return str(name).replace('\\', '/').lstrip('/').startswith(PREFIX_LOKAL)

    def _simpan_lokal(self, name, content):
        """Simpan ke MEDIA_ROOT di bawah prefix ``lokal/`` dan kembalikan namanya."""
        clean_name = str(name).replace('\\', '/').lstrip('/')
        lokal_name = (clean_name if clean_name.startswith(PREFIX_LOKAL)
                      else PREFIX_LOKAL + clean_name)
        content.seek(0)
        return self._storage_lokal().save(lokal_name, content)

    def _get_headers(self, content_type='application/octet-stream'):
        # Storage meminta JWT pada Authorization; tidak ada kunci bawaan di kode.
        auth_token = kunci_tulis_storage(self.supabase_key)
        if not auth_token:
            import logging
            logging.getLogger(__name__).error(
                'Kunci penulisan Supabase Storage tidak diatur '
                '(SUPABASE_STORAGE_SERVICE_KEY atau HC_PRIVATE_STORAGE_SERVICE_KEY).'
            )
        return {
            "Authorization": f"Bearer {auth_token}",
            "apiKey": auth_token,
            "Content-Type": content_type,
            "x-upsert": "true",
        }

    def _save(self, name, content):
        clean_name = name.replace('\\', '/').lstrip('/')
        if not (self.supabase_url and self.supabase_key):
            # Fallback jika kredensial tidak tersedia
            return clean_name

        auth_token = kunci_tulis_storage(self.supabase_key)
        if not auth_token:
            # Temuan audit #9: tanpa kunci tulis, POST dengan ``Bearer`` kosong
            # hanya menghasilkan galat HTTP yang nama berkasnya tetap dikembalikan
            # seolah tersimpan. Berkas disimpan lokal di bawah prefix
            # ``lokal/``, sehingga ``url()`` memakai MEDIA_URL dan tidak
            # menunjuk objek cloud yang tidak pernah dibuat.
            self._log_kunci_kosong()
            return self._simpan_lokal(clean_name, content)

        endpoint = f"{self.supabase_url}/storage/v1/object/{self.bucket}/{clean_name}"
        content_type = getattr(content, 'content_type', 'application/octet-stream')
        headers = self._get_headers(content_type)

        content.seek(0)
        data = content.read()

        try:
            resp = requests.post(endpoint, headers=headers, data=data, timeout=30)
            if resp.status_code not in (200, 201):
                import logging
                logging.getLogger(__name__).error(
                    "Gagal unggah ke Supabase Storage (%s) HTTP %s: %s",
                    clean_name, resp.status_code, resp.text
                )
        except Exception as e:
            # Jika upload gagal, log dan biarkan nama file tersimpan
            import logging
            logging.getLogger(__name__).error("Gagal koneksi ke Supabase Storage (%s): %s", clean_name, e)

        return clean_name

    def url(self, name):
        clean_name = name.replace('\\', '/').lstrip('/')
        if self._nama_lokal(clean_name):
            # Nama ber-prefix ``lokal/`` tidak pernah ada di Supabase; URL
            # publik cloud akan menunjuk objek yang tidak pernah dibuat.
            return self._storage_lokal().url(clean_name)
        if self.supabase_url:
            return f"{self.supabase_url}/storage/v1/object/public/{self.bucket}/{clean_name}"
        return f"/media/{clean_name}"

    def exists(self, name):
        clean_name = name.replace('\\', '/').lstrip('/')
        if self._nama_lokal(clean_name):
            return self._storage_lokal().exists(clean_name)
        if not (self.supabase_url and self.supabase_key):
            return False
        endpoint = f"{self.supabase_url}/storage/v1/object/public/{self.bucket}/{clean_name}"
        try:
            resp = requests.head(endpoint, timeout=5)
            return resp.status_code == 200
        except Exception:
            return False

    def delete(self, name):
        clean_name = name.replace('\\', '/').lstrip('/')
        if self._nama_lokal(clean_name):
            self._storage_lokal().delete(clean_name)
            return
        if not (self.supabase_url and self.supabase_key):
            return
        endpoint = f"{self.supabase_url}/storage/v1/object/{self.bucket}"
        headers = self._get_headers()
        try:
            requests.delete(endpoint, headers=headers, json={"prefixes": [clean_name]}, timeout=10)
        except Exception:
            pass

    def size(self, name):
        clean_name = name.replace('\\', '/').lstrip('/')
        if self._nama_lokal(clean_name):
            return self._storage_lokal().size(clean_name)
        return 0
