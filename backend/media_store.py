"""Private training files. Only fixed asset kinds and server-issued IDs become keys."""

import logging
import os
import re
import secrets
from contextlib import closing
from functools import lru_cache

import boto3
from botocore.config import Config
from botocore.exceptions import BotoCoreError, ClientError

from .core import ROOT
from . import course_library

PLAY_TTL = 20 * 60
UPLOAD_TTL = 15 * 60
MEDIA = ROOT.parent / "training-delivery"
ASSETS = {
    "url": ("videos/full/training.mp4", "training/videos/{}/training.mp4", "video/mp4"),
    "poster": (
        "screenshots/media-gloves.jpg",
        "training/posters/{}/cover.jpg",
        "image/jpeg",
    ),
    "subtitles": (
        "subtitles/training.vtt",
        "training/subtitles/{}/training.vtt",
        "text/vtt",
    ),
}
STORAGE_ERRORS = (BotoCoreError, ClientError, OSError, ValueError, RuntimeError)


class InvalidVideo(Exception):
    """An uploaded object does not match the declared MP4."""


def local():
    # A missing or mistyped cloud configuration must never turn on a file server.
    return os.getenv("TRAINING_STORAGE_DRIVER") == "local" and not any(
        os.getenv(key)
        for key in (
            "RAILWAY_ENVIRONMENT_ID",
            "RAILWAY_SERVICE_ID",
            "RAILWAY_PUBLIC_DOMAIN",
        )
    )


def local_path(kind, clip=None):
    if not local() or kind not in ASSETS:
        return None
    if clip is None:
        path = MEDIA / ASSETS[kind][0]
    elif clip in course_library.CLIP_SEQUENCE and course_library.active():
        suffix = {"url": ".mp4", "poster": ".jpg", "subtitles": ".vtt"}[kind]
        path = MEDIA / "edition2" / "new" / (clip[1:] + suffix)
    else:
        return None
    try:
        if path.resolve(strict=True) == path and path.is_file() and path.stat().st_size:
            return path
    except (OSError, RuntimeError):
        pass
    return None


def _config():
    endpoint, region, bucket, access, secret = (
        os.getenv("TRAINING_S3_" + field, "").strip()
        for field in (
            "ENDPOINT",
            "REGION",
            "BUCKET",
            "ACCESS_KEY_ID",
            "SECRET_ACCESS_KEY",
        )
    )
    style = os.getenv("TRAINING_S3_ADDRESSING_STYLE", "virtual")
    if (
        os.getenv("TRAINING_STORAGE_DRIVER") != "railway_bucket"
        or not re.fullmatch(r"https://[a-zA-Z0-9.-]+(?::[0-9]{1,5})?/?", endpoint)
        or not re.fullmatch(r"[a-zA-Z0-9_-]{1,64}", region)
        or not re.fullmatch(r"[a-z0-9][a-z0-9-]{1,61}[a-z0-9]", bucket)
        or style not in ("virtual", "path")
        or not access
        or not secret
    ):
        raise ValueError("培训存储未配置")
    return endpoint.rstrip("/").lower(), region, bucket, style, access, secret


def bucket_origin():
    """Only the upload origin is allowed in the application's connect-src directive."""
    try:
        endpoint, _, bucket, style, *_ = _config()
    except ValueError:
        return ""
    if style == "path":
        return endpoint
    return "https://" + bucket + "." + endpoint.removeprefix("https://")


def bucket_name():
    return _config()[2]


def bucket_client():
    return _client(*_config())


@lru_cache(maxsize=1)
def _client(endpoint, region, bucket, style, access, secret):
    # Botocore debug records can contain authentication headers or signed URLs.
    for name in ("boto3", "botocore", "urllib3.connectionpool"):
        logger = logging.getLogger(name)
        if logger.getEffectiveLevel() < logging.WARNING:
            logger.setLevel(logging.WARNING)
    return boto3.session.Session().client(
        "s3",
        endpoint_url=endpoint,
        region_name=region,
        aws_access_key_id=access,
        aws_secret_access_key=secret,
        config=Config(
            signature_version="s3v4",
            s3={"addressing_style": style},
            request_checksum_calculation="when_required",
            response_checksum_validation="when_required",
            connect_timeout=3,
            read_timeout=8,
            retries={"total_max_attempts": 2, "mode": "standard"},
        ),
    )


def upload_enabled():
    return bool(bucket_origin())


def ready(resource_id="v1"):
    """Fast configuration check, with no remote I/O on progress writes."""
    if resource_id == course_library.ID:
        return course_library.active() and (local() or upload_enabled())
    if local():
        return resource_id == "v1" and local_path("url") is not None
    return upload_enabled() and bool(re.fullmatch(r"v1|[a-f0-9]{32}", resource_id))


def _key(resource_id, kind="url"):
    if not re.fullmatch(r"v1|[a-f0-9]{32}", resource_id) or (
        kind != "url" and resource_id != "v1"
    ):
        raise ValueError("无效的视频版本")
    return ASSETS[kind][1].format(resource_id)


def _head(client, key, size):
    obj = client.head_object(Bucket=bucket_name(), Key=key)
    if (
        obj.get("ContentType", "").split(";")[0].strip().lower() != "video/mp4"
        or obj.get("ContentLength") != size
        or obj.get("ContentEncoding")
        or not obj.get("ETag")
    ):
        raise InvalidVideo
    return obj["ETag"]


def exists(resource):
    """An explicit object check for a requested rollback, never a list operation."""
    if not ready(resource["resource_id"]):
        return False
    try:
        if local():
            return local_path("url").stat().st_size == resource["size"]
        _head(bucket_client(), _key(resource["resource_id"]), resource["size"])
        return True
    except (*STORAGE_ERRORS, InvalidVideo):
        return False


def clip_playback(clip):
    if not course_library.active() or clip not in course_library.CLIP_SEQUENCE:
        raise ValueError("未知的课程")
    client = bucket_client()
    return {
        kind: client.generate_presigned_url(
            "get_object",
            Params={
                "Bucket": bucket_name(),
                "Key": f"training/library2/{clip}/{filename}",
            },
            ExpiresIn=PLAY_TTL,
        )
        for kind, filename in (
            ("url", "training.mp4"),
            ("poster", "cover.jpg"),
            ("subtitles", "training.vtt"),
        )
    }


def playback(resource_id):
    client = bucket_client()
    return {
        kind: client.generate_presigned_url(
            "get_object",
            Params={"Bucket": bucket_name(), "Key": _key(resource_id, kind)},
            ExpiresIn=PLAY_TTL,
        )
        if kind == "url" or resource_id == "v1"
        else ""
        for kind in ASSETS
    }


def _staging_key(upload_id):
    if not re.fullmatch(r"[a-f0-9]{32}", upload_id):
        raise ValueError("上传编号无效")
    return f"training/uploads/{upload_id}/training.mp4"


def prepare_upload(upload_id, size):
    # The browser computes Content-Length for a File body. Include it in the
    # signature so the capability cannot be reused for a larger object.
    url = bucket_client().generate_presigned_url(
        "put_object",
        Params={
            "Bucket": bucket_name(),
            "Key": _staging_key(upload_id),
            "ContentType": "video/mp4",
            "ContentLength": size,
        },
        ExpiresIn=UPLOAD_TTL,
    )
    return {
        "url": url,
        "headers": {"Content-Type": "video/mp4"},
        "upload_id": upload_id,
    }


def _duration(client, key, size, etag):
    """Read MP4 box headers only. Skip large mdat payloads, including before moov."""
    start, block, remaining = 0, b"", 8

    def read(offset, count):
        nonlocal start, block, remaining
        if offset < 0 or offset + count > size:
            raise InvalidVideo
        if not start <= offset <= start + len(block) - count:
            if not remaining:
                raise InvalidVideo
            remaining -= 1
            start = offset
            end = min(start + 16384, size)
            response = client.get_object(
                Bucket=bucket_name(),
                Key=key,
                IfMatch=etag,
                Range=f"bytes={start}-{end - 1}",
            )
            with closing(response["Body"]) as stream:
                if response.get("ContentRange") != f"bytes {start}-{end - 1}/{size}":
                    raise InvalidVideo
                block = stream.read(end - start)
            if len(block) != end - start:
                raise InvalidVideo
        return block[offset - start : offset - start + count]

    def boxes(offset, end):
        # Only walk container levels needed for mvhd and a video track.
        while offset < end:
            header = read(offset, 8)
            length, kind = int.from_bytes(header[:4], "big"), header[4:]
            prefix = 8
            if length == 1:
                length = int.from_bytes(read(offset + 8, 8), "big")
                prefix = 16
            elif length == 0:
                length = end - offset
            if length < prefix or offset + length > end:
                raise InvalidVideo
            yield kind, offset + prefix, offset + length
            offset += length

    header = read(0, 16)
    if (
        header[4:8] != b"ftyp"
        or int.from_bytes(header[:4], "big") < 16
        or not re.fullmatch(
            rb"isom|iso[2-9]|mp4[12]|avc1|hvc1|M4V |MSNV|dash", header[8:12]
        )
    ):
        raise InvalidVideo
    duration, video, payload = 0, False, False
    for kind, a, b in boxes(0, size):
        if kind == b"mdat" and b > a:
            payload = True
        if kind != b"moov":
            continue
        for child, p, q in boxes(a, b):
            if child == b"mvhd":
                version = read(p, 1)[0]
                if version not in (0, 1) or q - p < (32 if version else 20):
                    raise InvalidVideo
                scale_at = p + (20 if version else 12)
                scale = int.from_bytes(read(scale_at, 4), "big")
                ticks = int.from_bytes(read(scale_at + 4, 8 if version else 4), "big")
                duration = ticks / scale if scale else 0
            if child == b"trak" and not video:
                for typ, x, y in boxes(p, q):
                    if typ == b"mdia":
                        video |= any(
                            t == b"hdlr" and j - i >= 12 and read(i + 8, 4) == b"vide"
                            for t, i, j in boxes(x, y)
                        )
    if not (video and payload and 1 <= duration <= 3600):
        raise InvalidVideo
    return round(duration, 3)


def finish_upload(upload_id, resource):
    client, bucket = bucket_client(), bucket_name()
    source, size = _staging_key(upload_id), resource["size"]
    etag = _head(client, source, size)
    duration = _duration(client, source, size, etag)
    if abs(duration - resource["duration"]) > 1:
        raise InvalidVideo
    # Keep the signed PUT away from both active and archived objects. Copying
    # inside the bucket does not stream the original video through this service.
    resource_id = secrets.token_hex(16)
    target = _key(resource_id)
    client.copy_object(
        Bucket=bucket,
        Key=target,
        CopySource={"Bucket": bucket, "Key": source},
        CopySourceIfMatch=etag,
        MetadataDirective="REPLACE",
        ContentType="video/mp4",
        CacheControl="private, no-store",
    )
    if _head(client, target, size) != etag:
        raise InvalidVideo
    return dict(resource, resource_id=resource_id, duration=duration)
