import os
import requests
from django.conf import settings
from django.core.files.storage import default_storage

from akreditasi.supabase_auth import kunci_tulis_storage


def upload_to_supabase_storage(file_obj, filename, folder="bukti"):
    supabase_url = getattr(settings, 'SUPABASE_URL', '')
    supabase_key = getattr(settings, 'SUPABASE_KEY', '')
    bucket = getattr(settings, 'SUPABASE_BUCKET', 'bukti-akreditasi')

    clean_name = os.path.basename(filename).replace(' ', '_')
    storage_path = f"{folder}/{clean_name}"

    auth_token = kunci_tulis_storage(supabase_key) if (supabase_url and supabase_key) else ''
    if supabase_url and supabase_key and not auth_token:
        print('[Supabase Upload Error]: kunci penulisan Storage tidak diatur')
    if supabase_url and supabase_key and auth_token:
        try:
            endpoint = f"{supabase_url.rstrip('/')}/storage/v1/object/{bucket}/{storage_path}"
            headers = {
                "Authorization": f"Bearer {auth_token}",
                "apiKey": auth_token,
                "Content-Type": getattr(file_obj, 'content_type', 'application/octet-stream'),
                "x-upsert": "true",
            }
            file_obj.seek(0)
            file_data = file_obj.read()

            response = requests.post(endpoint, headers=headers, data=file_data, timeout=15)
            if response.status_code in (200, 201):
                public_url = f"{supabase_url.rstrip('/')}/storage/v1/object/public/{bucket}/{storage_path}"
                return {
                    'success': True,
                    'url': public_url,
                    'is_cloud': True,
                    'path': storage_path
                }
        except Exception as e:
            print(f"[Supabase Upload Error]: {e}")

    try:
        file_obj.seek(0)
        saved_path = default_storage.save(f"bukti/{clean_name}", file_obj)
        local_url = default_storage.url(saved_path)
        return {
            'success': True,
            'url': local_url,
            'is_cloud': False,
            'path': saved_path
        }
    except Exception as e:
        print(f"[Local Storage Error]: {e}")
        return {'success': False, 'url': '', 'is_cloud': False, 'error': str(e)}
