"""File storage for the Files page (SCRUM3-36).

Uses S3 when S3_BUCKET is set and boto3 is installed; otherwise a local folder
(LOCAL_STORAGE_DIR, default web_storage/) so the page works without AWS.
"""
import os
from pathlib import Path, PurePosixPath


def _clean_key(key):
    parts = [p for p in PurePosixPath(key.replace("\\", "/")).parts if p not in ("", ".", "..", "/")]
    if not parts:
        raise ValueError("Empty file name")
    return "/".join(parts)


class LocalStorage:
    backend = "local"

    def __init__(self, root):
        self.root = Path(root).resolve()
        self.root.mkdir(parents=True, exist_ok=True)

    def _path(self, key):
        path = (self.root / _clean_key(key)).resolve()
        if self.root not in path.parents:
            raise ValueError("Path outside storage")
        return path

    def list(self, prefix=""):
        out = []
        for p in sorted(self.root.rglob("*")):
            if p.is_file():
                key = p.relative_to(self.root).as_posix()
                if key.startswith(prefix):
                    out.append({"key": key, "size": p.stat().st_size})
        return out

    def upload(self, key, data):
        path = self._path(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)
        return path.relative_to(self.root).as_posix()

    def download(self, key):
        return self._path(key).read_bytes()

    def uri(self, key):
        if not key.strip("/"):
            return self.root.as_uri() + "/"
        return (self.root / _clean_key(key)).as_uri() + ("/" if key.endswith("/") else "")

    def delete(self, key):
        self._path(key).unlink()


class S3Storage:
    backend = "s3"

    def __init__(self, bucket, prefix=""):
        import boto3
        self.s3 = boto3.client("s3", region_name=os.environ.get("AWS_REGION"))
        self.bucket = bucket
        self.prefix = prefix.strip("/") + "/" if prefix.strip("/") else ""

    def list(self, prefix=""):
        out = []
        pages = self.s3.get_paginator("list_objects_v2").paginate(
            Bucket=self.bucket, Prefix=self.prefix + prefix)
        for page in pages:
            for obj in page.get("Contents", []):
                out.append({"key": obj["Key"][len(self.prefix):], "size": obj["Size"]})
        return out

    def upload(self, key, data):
        key = _clean_key(key)
        self.s3.put_object(Bucket=self.bucket, Key=self.prefix + key, Body=data)
        return key

    def uri(self, key):
        if not key.strip("/"):
            return f"s3://{self.bucket}/{self.prefix}"
        return f"s3://{self.bucket}/{self.prefix}{_clean_key(key)}" + ("/" if key.endswith("/") else "")

    def download(self, key):
        return self.s3.get_object(Bucket=self.bucket, Key=self.prefix + _clean_key(key))["Body"].read()

    def delete(self, key):
        self.s3.delete_object(Bucket=self.bucket, Key=self.prefix + _clean_key(key))


def s3_only():
    """On AWS (S3_BUCKET set) results come only from the bucket (SCRUM3-61)."""
    return bool(os.environ.get("S3_BUCKET"))


def results_cache():
    """Where result tables copied from S3 are kept on this machine."""
    return Path(os.environ.get("RESULTS_CACHE", "results_cache")).resolve()


def get_storage():
    bucket = os.environ.get("S3_BUCKET")
    if bucket:
        try:
            return S3Storage(bucket, os.environ.get("S3_PREFIX", ""))
        except ImportError:
            pass
    return LocalStorage(os.environ.get("LOCAL_STORAGE_DIR", "web_storage"))
