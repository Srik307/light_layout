import json
import os
from urllib.parse import quote

import requests


DEFAULT_BUCKET = "layout-layers"


def storage_config():
    """Return Supabase Storage configuration from environment variables."""
    supabase_url = str(os.getenv("SUPABASE_URL") or "").strip().rstrip("/")
    service_key = str(
        os.getenv("SUPABASE_SERVICE_ROLE_KEY")
        or os.getenv("SUPABASE_KEY")
        or ""
    ).strip()
    bucket = str(os.getenv("SUPABASE_STORAGE_BUCKET") or DEFAULT_BUCKET).strip() or DEFAULT_BUCKET
    return supabase_url, service_key, bucket


def _auth_headers(service_key, extra=None):
    headers = {
        "apikey": service_key,
        "Authorization": f"Bearer {service_key}",
    }
    if extra:
        headers.update(extra)
    return headers


def require_storage_config():
    """Validate that SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY are configured."""
    supabase_url, service_key, bucket = storage_config()
    if not supabase_url or not service_key:
        raise RuntimeError(
            "SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY must be set to manage Supabase Storage layers."
        )
    return supabase_url, service_key, bucket


def object_path(project_phase, layer_name):
    return f"{project_phase}/{layer_name}.geojson"


def public_object_url(supabase_url, bucket, path, version=None):
    encoded_path = "/".join(quote(part, safe="") for part in path.split("/"))
    base = f"{supabase_url}/storage/v1/object/public/{quote(bucket, safe='')}/{encoded_path}"
    if version:
        return f"{base}?v={quote(str(version), safe='')}"
    return base


def ensure_public_bucket(bucket=None):
    """Create the target public bucket if it does not already exist."""
    supabase_url, service_key, default_bucket = require_storage_config()
    target_bucket = bucket or default_bucket
    bucket_url = f"{supabase_url}/storage/v1/bucket/{quote(target_bucket, safe='')}"

    response = requests.get(bucket_url, headers=_auth_headers(service_key), timeout=15)
    if response.status_code == 200:
        payload = response.json()
        if not payload.get("public"):
            update_resp = requests.put(
                bucket_url,
                headers=_auth_headers(service_key, {"Content-Type": "application/json"}),
                json={"public": True},
                timeout=15,
            )
            if update_resp.status_code >= 400:
                raise RuntimeError(f"Failed to make bucket '{target_bucket}' public: {update_resp.text}")
        return target_bucket

    if response.status_code not in (400, 404):
        raise RuntimeError(f"Failed to check bucket '{target_bucket}': {response.status_code} {response.text}")

    create_url = f"{supabase_url}/storage/v1/bucket"
    create_resp = requests.post(
        create_url,
        headers=_auth_headers(service_key, {"Content-Type": "application/json"}),
        json={"id": target_bucket, "name": target_bucket, "public": True},
        timeout=15,
    )
    if create_resp.status_code >= 400:
        raise RuntimeError(f"Failed to create bucket '{target_bucket}': {create_resp.status_code} {create_resp.text}")
    return target_bucket


def upload_geojson(project_phase, layer_name, geojson_payload, bucket=None):
    """Upload or overwrite a compact GeoJSON file in Supabase Storage and return metadata."""
    supabase_url, service_key, default_bucket = require_storage_config()
    target_bucket = bucket or default_bucket
    path = object_path(project_phase, layer_name)
    encoded_path = "/".join(quote(part, safe="") for part in path.split("/"))
    upload_url = f"{supabase_url}/storage/v1/object/{quote(target_bucket, safe='')}/{encoded_path}"

    body = json.dumps(geojson_payload, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    response = requests.post(
        upload_url,
        headers=_auth_headers(
            service_key,
            {
                "Content-Type": "application/json; charset=utf-8",
                "x-upsert": "true",
                "cache-control": "31536000",
            },
        ),
        data=body,
        timeout=30,
    )
    if response.status_code >= 400:
        raise RuntimeError(
            f"Supabase Storage upload failed for '{path}': {response.status_code} {response.text}"
        )

    return {
        "storage_bucket": target_bucket,
        "storage_path": path,
        "public_url": public_object_url(supabase_url, target_bucket, path),
        "feature_count": len((geojson_payload or {}).get("features", [])),
    }


def download_geojson(layer_row):
    """Fetch a GeoJSON FeatureCollection from Supabase Storage using a LayoutLayer metadata row."""
    if not layer_row or not layer_row.public_url:
        return None

    url = public_object_url_for_row(layer_row)
    response = requests.get(
        url,
        headers={"Cache-Control": "no-cache", "Pragma": "no-cache"},
        timeout=20,
    )
    if response.status_code == 200:
        return response.json()

    supabase_url, service_key, _ = storage_config()
    if supabase_url and service_key and layer_row.storage_bucket and layer_row.storage_path:
        encoded_path = "/".join(quote(part, safe="") for part in layer_row.storage_path.split("/"))
        auth_url = f"{supabase_url}/storage/v1/object/authenticated/{quote(layer_row.storage_bucket, safe='')}/{encoded_path}"
        auth_resp = requests.get(auth_url, headers=_auth_headers(service_key), timeout=20)
        if auth_resp.status_code == 200:
            return auth_resp.json()

    raise RuntimeError(f"Failed to download GeoJSON from Supabase Storage ({response.status_code})")


def public_object_url_for_row(layer_row):
    """Return the public CDN URL with the current cache-busting version parameter."""
    base = str(layer_row.public_url or "").strip()
    if not base:
        return ""
    if layer_row.version:
        separator = "&" if "?" in base else "?"
        return f"{base}{separator}v={quote(str(layer_row.version), safe='')}"
    return base
