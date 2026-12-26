from __future__ import annotations

import boto3
from botocore.config import Config
from botocore.exceptions import ClientError

from app.core.config import settings


def r2_enabled() -> bool:
    return bool(
        settings.r2_endpoint_url
        and settings.r2_access_key_id
        and settings.r2_secret_access_key
        and settings.r2_public_bucket
    )


def get_r2_client():
    return boto3.client(
        "s3",
        endpoint_url=settings.r2_endpoint_url,
        aws_access_key_id=settings.r2_access_key_id,
        aws_secret_access_key=settings.r2_secret_access_key,
        region_name="auto",
        config=Config(signature_version="s3v4"),
    )


def bucket_for_access(access_level: str) -> str:
    if access_level == "private_signed" and settings.r2_private_bucket:
        return settings.r2_private_bucket
    return settings.r2_public_bucket


def generate_presigned_put_url(
    bucket: str, key: str, content_type: str, expires_in: int = 1800
) -> str:
    client = get_r2_client()
    return client.generate_presigned_url(
        "put_object",
        Params={"Bucket": bucket, "Key": key, "ContentType": content_type},
        ExpiresIn=expires_in,
    )


def head_object_metadata(bucket: str, key: str) -> dict | None:
    client = get_r2_client()
    try:
        return client.head_object(Bucket=bucket, Key=key)
    except ClientError as exc:
        code = exc.response.get("Error", {}).get("Code", "")
        if code in ("404", "NoSuchKey", "NotFound"):
            return None
        raise


def generate_presigned_get_url(bucket: str, key: str, expires_in: int = 300) -> str:
    client = get_r2_client()
    return client.generate_presigned_url(
        "get_object",
        Params={"Bucket": bucket, "Key": key},
        ExpiresIn=expires_in,
    )


def delete_object_quietly(bucket: str, key: str) -> None:
    client = get_r2_client()
    try:
        client.delete_object(Bucket=bucket, Key=key)
    except ClientError:
        pass