"""Temporary public links for Instagram (it downloads the video from a URL).

Uses Cloudflare R2 (S3-compatible). Files are deleted right after Instagram has fetched them.
"""
from __future__ import annotations

import uuid
from pathlib import Path

from .config import load_config, secret
from .log import get_logger

log = get_logger(__name__)


def _client():
    import boto3

    account = secret("R2_ACCOUNT_ID")
    return boto3.client(
        "s3",
        endpoint_url=f"https://{account}.r2.cloudflarestorage.com",
        aws_access_key_id=secret("R2_ACCESS_KEY_ID"),
        aws_secret_access_key=secret("R2_SECRET_ACCESS_KEY"),
        region_name="auto",
    )


def put_temporary(path: Path, content_type: str) -> tuple[str, str]:
    """Upload a file and return (key, presigned_url)."""
    cfg = load_config().storage
    key = f"tmp/{uuid.uuid4().hex}{path.suffix}"
    s3 = _client()
    s3.upload_file(str(path), cfg.bucket, key, ExtraArgs={"ContentType": content_type})
    url = s3.generate_presigned_url("get_object", Params={"Bucket": cfg.bucket, "Key": key},
                                    ExpiresIn=int(cfg.link_minutes) * 60)
    return key, url


def delete(key: str) -> None:
    try:
        _client().delete_object(Bucket=load_config().storage.bucket, Key=key)
    except Exception as e:  # noqa: BLE001 - leftover files expire anyway
        log.warning("Could not delete temporary file %s: %s", key, e)
