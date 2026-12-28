import logging
import os
import uuid
import requests

logger = logging.getLogger(__name__)

ALLOWED_IMAGE_CONTENT_TYPES = {
    "image/jpeg": "jpg",
    "image/png": "png",
    "image/webp": "webp",
}

BUCKET_BY_PURPOSE = {
    "kyc": "rider-kyc",
    "pod": "delivery-pod",
    "return": "delivery-pod",
}


def _supabase_config() -> tuple[str, str]:
    url = os.getenv("SUPABASE_URL", "").strip().rstrip("/")
    key = os.getenv("SUPABASE_SERVICE_ROLE_KEY", "").strip()
    if not url or not key:
        raise RuntimeError(
            "SUPABASE_URL and SUPABASE_SERVICE_ROLE_KEY must be configured for file uploads."
        )
    return url, key


def create_signed_upload_url(
    *,
    purpose: str,
    owner_id: str,
    doc_type: str,
    content_type: str,
) -> dict:
    """Request a short-lived Supabase Storage signed upload URL via service role."""
    normalized_purpose = (purpose or "").strip().lower()
    bucket = BUCKET_BY_PURPOSE.get(normalized_purpose)
    if not bucket:
        raise ValueError("Invalid purpose. Allowed values: kyc, pod, return.")

    normalized_type = (content_type or "").strip().lower()
    ext = ALLOWED_IMAGE_CONTENT_TYPES.get(normalized_type)
    if not ext:
        raise ValueError(
            "Invalid contentType. Allowed values: image/jpeg, image/png, image/webp."
        )

    safe_doc = "".join(c for c in (doc_type or "doc").lower() if c.isalnum() or c in "-_")
    if not safe_doc:
        safe_doc = "doc"

    object_path = f"{owner_id}/{safe_doc}-{uuid.uuid4().hex[:10]}.{ext}"
    supabase_url, service_key = _supabase_config()

    endpoint = f"{supabase_url}/storage/v1/object/upload/sign/{bucket}/{object_path}"
    resp = requests.post(
        endpoint,
        headers={
            "apikey": service_key,
            "Authorization": f"Bearer {service_key}",
            "x-upsert": "true",
            "Content-Type": "application/json",
        },
        json={},
        timeout=10,
    )
    if not resp.ok:
        logger.error("Supabase signed upload error (%s): %s", resp.status_code, resp.text)
        raise RuntimeError("Could not generate upload URL from Supabase Storage.")

    payload = resp.json() if resp.content else {}
    signed_path = payload.get("url") or ""
    token = payload.get("token") or ""
    full_upload_url = (
        signed_path
        if signed_path.startswith("http")
        else f"{supabase_url}/storage/v1{signed_path}"
    )

    return {
        "bucket": bucket,
        "path": object_path,
        "uploadUrl": full_upload_url,
        "token": token,
        "contentType": normalized_type,
    }


def create_signed_read_url(
    bucket: str,
    object_path: str | None,
    expires_in: int = 3600,
) -> str | None:
    """Create a temporary signed read URL for private Supabase Storage objects."""
    path = (object_path or "").strip().lstrip("/")
    if not path:
        return None

    supabase_url, service_key = _supabase_config()
    endpoint = f"{supabase_url}/storage/v1/object/sign/{bucket}/{path}"
    resp = requests.post(
        endpoint,
        headers={
            "apikey": service_key,
            "Authorization": f"Bearer {service_key}",
            "Content-Type": "application/json",
        },
        json={"expiresIn": expires_in},
        timeout=10,
    )
    if not resp.ok:
        logger.warning("Supabase signed read error (%s): %s", resp.status_code, resp.text)
        return None

    payload = resp.json() if resp.content else {}
    signed_rel = payload.get("signedURL") or payload.get("signedUrl") or ""
    if not signed_rel:
        return None
    return (
        signed_rel
        if signed_rel.startswith("http")
        else f"{supabase_url}/storage/v1{signed_rel}"
    )

