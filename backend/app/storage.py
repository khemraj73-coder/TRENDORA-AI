"""Storage abstraction for generated media assets.

Local storage is the working backend used by the render/publish pipelines.
An S3-compatible backend is available for byte-oriented assets when
``OBJECT_STORAGE_BUCKET`` and boto3 are configured; processing pipelines
that need a local path still require local storage (documented limitation).
"""

from pathlib import Path

from app.config import get_settings

settings = get_settings()


class StorageError(Exception):
    pass


class LocalStorage:
    def __init__(self, root: Path) -> None:
        self.root = Path(root).resolve()

    def resolve(self, key: str) -> Path:
        candidate = (self.root / key).resolve()
        if not candidate.is_relative_to(self.root):
            raise StorageError("storage_path_escape")
        return candidate

    def write_bytes(self, key: str, data: bytes) -> Path:
        destination = self.resolve(key)
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(data)
        return destination

    def delete(self, key: str) -> None:
        self.resolve(key).unlink(missing_ok=True)


class S3Storage:
    """Minimal S3-compatible byte storage (boto3 optional)."""

    def __init__(self, bucket: str) -> None:
        self.bucket = bucket
        self._client = None

    def _get_client(self):
        if self._client is None:
            try:
                import boto3
            except ImportError as exc:
                raise StorageError("s3_not_configured") from exc
            self._client = boto3.client("s3")
        return self._client

    def write_bytes(self, key: str, data: bytes) -> str:
        client = self._get_client()
        client.put_object(Bucket=self.bucket, Key=key, Body=data)
        return key

    def get_bytes(self, key: str) -> bytes:
        client = self._get_client()
        response = client.get_object(Bucket=self.bucket, Key=key)
        return response["Body"].read()

    def resolve(self, key: str) -> Path:
        raise StorageError("s3_processing_requires_local_download")


def get_storage():
    bucket = getattr(settings, "object_storage_bucket", "")
    if bucket:
        return S3Storage(bucket)
    return LocalStorage(settings.media_storage_path)
