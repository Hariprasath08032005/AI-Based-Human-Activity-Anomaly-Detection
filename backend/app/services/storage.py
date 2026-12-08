from __future__ import annotations

from abc import ABC, abstractmethod
from functools import lru_cache
from pathlib import Path
import shutil
from typing import BinaryIO, Optional

import boto3
from botocore.exceptions import ClientError

from backend.app.core.config import get_settings


class StorageBackend(ABC):
    """Abstract storage interface supporting local development and S3-compatible backends."""

    @abstractmethod
    def save_file(self, key: str, source_path: Path, content_type: str = "application/octet-stream") -> str:
        raise NotImplementedError

    @abstractmethod
    def save_stream(self, key: str, stream: BinaryIO, content_type: str = "application/octet-stream") -> str:
        raise NotImplementedError

    @abstractmethod
    def save_bytes(self, key: str, data: bytes, content_type: str = "application/octet-stream") -> str:
        raise NotImplementedError

    @abstractmethod
    def resolve_local_path(self, key: str, scratch_dir: Optional[Path] = None) -> Path:
        """Returns a readable local file path (downloading from S3 to scratch_dir if needed)."""
        raise NotImplementedError

    @abstractmethod
    def read_bytes(self, key: str) -> bytes:
        raise NotImplementedError

    @abstractmethod
    def exists(self, key: str) -> bool:
        raise NotImplementedError

    @abstractmethod
    def delete(self, key: str) -> None:
        raise NotImplementedError

    @abstractmethod
    def get_access_url(self, key: str, expires_in_sec: int = 3600) -> Optional[str]:
        raise NotImplementedError


class LocalStorageBackend(StorageBackend):
    def __init__(self, root_dir: str | Path) -> None:
        self.root = Path(root_dir).resolve()
        self.root.mkdir(parents=True, exist_ok=True)

    def _safe_path(self, key: str) -> Path:
        clean_key = key.lstrip("/").replace("..", "")
        target = (self.root / clean_key).resolve()
        if not str(target).startswith(str(self.root)):
            raise ValueError(f"Unsafe storage key: {key}")
        target.parent.mkdir(parents=True, exist_ok=True)
        return target

    def save_file(self, key: str, source_path: Path, content_type: str = "application/octet-stream") -> str:
        dest = self._safe_path(key)
        shutil.copy2(source_path, dest)
        return key

    def save_stream(self, key: str, stream: BinaryIO, content_type: str = "application/octet-stream") -> str:
        dest = self._safe_path(key)
        with open(dest, "wb") as f:
            shutil.copyfileobj(stream, f)
        return key

    def save_bytes(self, key: str, data: bytes, content_type: str = "application/octet-stream") -> str:
        dest = self._safe_path(key)
        dest.write_bytes(data)
        return key

    def resolve_local_path(self, key: str, scratch_dir: Optional[Path] = None) -> Path:
        path = self._safe_path(key)
        if not path.exists():
            raise FileNotFoundError(f"Storage object not found: {key}")
        return path

    def read_bytes(self, key: str) -> bytes:
        return self.resolve_local_path(key).read_bytes()

    def exists(self, key: str) -> bool:
        try:
            return self._safe_path(key).exists()
        except ValueError:
            return False

    def delete(self, key: str) -> None:
        path = self._safe_path(key)
        if path.exists():
            path.unlink()

    def get_access_url(self, key: str, expires_in_sec: int = 3600) -> Optional[str]:
        return None


class S3StorageBackend(StorageBackend):
    def __init__(
        self,
        bucket: str,
        endpoint_url: Optional[str] = None,
        region_name: str = "us-east-1",
        aws_access_key_id: Optional[str] = None,
        aws_secret_access_key: Optional[str] = None,
        cache_dir: str | Path = "/tmp/s3_cache",
    ) -> None:
        self.bucket = bucket
        self.cache_dir = Path(cache_dir)
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self.client = boto3.client(
            "s3",
            endpoint_url=endpoint_url,
            region_name=region_name,
            aws_access_key_id=aws_access_key_id,
            aws_secret_access_key=aws_secret_access_key,
        )

    def save_file(self, key: str, source_path: Path, content_type: str = "application/octet-stream") -> str:
        self.client.upload_file(
            str(source_path),
            self.bucket,
            key,
            ExtraArgs={"ContentType": content_type},
        )
        return key

    def save_stream(self, key: str, stream: BinaryIO, content_type: str = "application/octet-stream") -> str:
        self.client.upload_fileobj(
            stream,
            self.bucket,
            key,
            ExtraArgs={"ContentType": content_type},
        )
        return key

    def save_bytes(self, key: str, data: bytes, content_type: str = "application/octet-stream") -> str:
        self.client.put_object(
            Bucket=self.bucket,
            Key=key,
            Body=data,
            ContentType=content_type,
        )
        return key

    def resolve_local_path(self, key: str, scratch_dir: Optional[Path] = None) -> Path:
        base = scratch_dir or self.cache_dir
        local_target = base / key.lstrip("/")
        local_target.parent.mkdir(parents=True, exist_ok=True)
        self.client.download_file(self.bucket, key, str(local_target))
        return local_target

    def read_bytes(self, key: str) -> bytes:
        resp = self.client.get_object(Bucket=self.bucket, Key=key)
        return resp["Body"].read()

    def exists(self, key: str) -> bool:
        try:
            self.client.head_object(Bucket=self.bucket, Key=key)
            return True
        except ClientError:
            return False

    def delete(self, key: str) -> None:
        self.client.delete_object(Bucket=self.bucket, Key=key)

    def get_access_url(self, key: str, expires_in_sec: int = 3600) -> Optional[str]:
        return self.client.generate_presigned_url(
            "get_object",
            Params={"Bucket": self.bucket, "Key": key},
            ExpiresIn=expires_in_sec,
        )


@lru_cache
def get_storage_backend() -> StorageBackend:
    settings = get_settings()
    if settings.STORAGE_BACKEND.lower() == "s3":
        return S3StorageBackend(
            bucket=settings.S3_BUCKET,
            endpoint_url=settings.S3_ENDPOINT_URL,
            region_name=settings.AWS_REGION,
            aws_access_key_id=settings.AWS_ACCESS_KEY_ID,
            aws_secret_access_key=settings.AWS_SECRET_ACCESS_KEY,
            cache_dir=Path(settings.LOCAL_STORAGE_DIR) / "_s3_cache",
        )
    return LocalStorageBackend(settings.LOCAL_STORAGE_DIR)
