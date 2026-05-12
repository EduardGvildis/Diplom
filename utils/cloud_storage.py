"""
Cloudinary integration — upload, delete, list photos.

All functions are no-ops (return None/[]) when Cloudinary is not configured,
so the rest of the app works without credentials.
"""
from __future__ import annotations
import os
import threading

_lock = threading.Lock()
_configured = False


def _cfg() -> dict:
    """Return cloudinary credentials from config.yaml."""
    try:
        import yaml
        cfg_path = os.path.join(os.path.dirname(os.path.dirname(__file__)), 'config.yaml')
        with open(cfg_path, encoding='utf-8') as f:
            data = yaml.safe_load(f) or {}
        return data.get('cloudinary', {})
    except Exception:
        return {}


def _ensure_configured() -> bool:
    global _configured
    with _lock:
        creds = _cfg()
        cloud_name = creds.get('cloud_name', '').strip()
        api_key    = creds.get('api_key', '').strip()
        api_secret = creds.get('api_secret', '').strip()
        if not (cloud_name and api_key and api_secret):
            _configured = False
            return False
        try:
            import cloudinary
            cloudinary.config(
                cloud_name=cloud_name,
                api_key=api_key,
                api_secret=api_secret,
                secure=True,
            )
            _configured = True
            return True
        except Exception:
            _configured = False
            return False


def is_configured() -> bool:
    return _ensure_configured()


def upload_photo(local_path: str, person_name: str) -> str | None:
    """
    Upload a local image file to Cloudinary.
    Returns the secure URL on success, None on failure.
    """
    if not _ensure_configured():
        return None
    try:
        import cloudinary.uploader
        folder = f"faces/{person_name}"
        result = cloudinary.uploader.upload(
            local_path,
            folder=folder,
            use_filename=True,
            unique_filename=True,
            overwrite=False,
            resource_type='image',
        )
        return result.get('secure_url')
    except Exception as e:
        print(f'[cloud_storage] upload failed: {e}')
        return None


def upload_photo_bytes(data: bytes, filename: str, person_name: str) -> str | None:
    """Upload raw bytes (from memory) to Cloudinary."""
    if not _ensure_configured():
        return None
    try:
        import cloudinary.uploader
        import io
        folder = f"faces/{person_name}"
        result = cloudinary.uploader.upload(
            io.BytesIO(data),
            folder=folder,
            public_id=os.path.splitext(filename)[0],
            unique_filename=True,
            overwrite=False,
            resource_type='image',
        )
        return result.get('secure_url')
    except Exception as e:
        print(f'[cloud_storage] upload_bytes failed: {e}')
        return None


def list_photos(person_name: str) -> list[dict]:
    """
    Return list of {url, public_id, filename} for all photos of a person.
    Returns [] when Cloudinary is not configured or on error.
    """
    if not _ensure_configured():
        return []
    try:
        import cloudinary.api
        folder = f"faces/{person_name}"
        result = cloudinary.api.resources(
            type='upload',
            prefix=folder + '/',
            max_results=500,
            resource_type='image',
        )
        out = []
        for r in result.get('resources', []):
            pid = r['public_id']
            out.append({
                'url': r['secure_url'],
                'public_id': pid,
                'fn': pid.split('/')[-1],
            })
        return out
    except Exception as e:
        print(f'[cloud_storage] list_photos failed: {e}')
        return []


def delete_photo(public_id: str) -> bool:
    """Delete a single photo from Cloudinary by public_id."""
    if not _ensure_configured():
        return False
    try:
        import cloudinary.uploader
        cloudinary.uploader.destroy(public_id, resource_type='image')
        return True
    except Exception as e:
        print(f'[cloud_storage] delete failed: {e}')
        return False


def delete_person_folder(person_name: str) -> bool:
    """Delete all photos for a person from Cloudinary."""
    if not _ensure_configured():
        return False
    try:
        import cloudinary.api
        folder = f"faces/{person_name}"
        cloudinary.api.delete_resources_by_prefix(folder + '/', resource_type='image')
        try:
            cloudinary.api.delete_folder(folder)
        except Exception:
            pass
        return True
    except Exception as e:
        print(f'[cloud_storage] delete_folder failed: {e}')
        return False
