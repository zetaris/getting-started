"""The object store side of the streaming test: list what Zetaris wrote, and remove this run's files.

boto3 is imported only when an S3 output is used. Only keys under this run's own folder, <prefix>/<source>/, are ever
listed or deleted; the folder name carries the run id, so another run's files and other people's files are untouched.
"""

from __future__ import annotations

import re

import lib

SOURCE_RE = re.compile(r"st_[a-z0-9]{3,20}")


def run_prefix(s3: lib.S3Cfg, names: lib.Names) -> str:
    """The folder this run writes to, ending in '/'. Refuses a name that is not a run's."""
    if not SOURCE_RE.fullmatch(names.source):
        raise ValueError(f"{names.source!r} is not a run's stream name")
    return f"{s3.prefix}/{names.source}/"


class S3Store:
    def __init__(self, s3: lib.S3Cfg) -> None:
        self.s3 = s3
        try:
            import boto3
            from botocore.config import Config
        except ImportError as e:
            raise SystemExit(f"{e.name} is not installed in this Python. Use the venv: .venv/bin/python <script>") from None
        self.client = boto3.client(
            "s3", endpoint_url=s3.endpoint, aws_access_key_id=s3.access_key, aws_secret_access_key=s3.secret_key,
            config=Config(region_name=s3.region, s3={"addressing_style": s3.addressing}, signature_version="s3v4",
                          retries={"max_attempts": 1}, connect_timeout=10, read_timeout=20,
                          request_checksum_calculation="when_required", response_checksum_validation="when_required"))

    def list(self, prefix: str) -> list[dict]:
        out: list[dict] = []
        for page in self.client.get_paginator("list_objects_v2").paginate(Bucket=self.s3.bucket, Prefix=prefix):
            out += [{"key": o["Key"], "size": o["Size"]} for o in page.get("Contents", [])]
        return out

    def delete(self, prefix: str) -> int:
        """Delete every object under `prefix`, which must be a run's folder. Returns how many were deleted."""
        if not prefix.endswith("/") or not re.search(r"/st_[a-z0-9]{3,20}/$", prefix):
            raise ValueError("refusing to delete: the prefix is not a run's folder")
        keys = [o["key"] for o in self.list(prefix)]
        for i in range(0, len(keys), 500):
            res = self.client.delete_objects(Bucket=self.s3.bucket, Delete={"Objects": [{"Key": k} for k in keys[i:i + 500]], "Quiet": True})
            if res.get("Errors"):
                raise RuntimeError(f"{len(res['Errors'])} object(s) could not be deleted")
        return len(keys)
