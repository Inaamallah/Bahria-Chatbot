"""Raw files in MinIO (bucket MINIO_BUCKET), under the readable paths of `readable_paths.py`.

Raw HTML, PDFs, images, OCR'd PDFs, browser-rendered HTML and data-URL responses all go here.
A location is written as s3://<bucket>/<path>.
"""
from __future__ import annotations

import io
from typing import Optional

from minio import Minio
from minio.error import S3Error

from database.storage.connection_settings import StoreSettings, store_settings


class MinioFileStore:
    def __init__(self, settings: Optional[StoreSettings] = None):
        s = settings or store_settings()
        self.bucket = s.minio_bucket
        self.client = Minio(s.minio_endpoint, access_key=s.minio_user, secret_key=s.minio_password, secure=False)
        if not self.client.bucket_exists(self.bucket):
            self.client.make_bucket(self.bucket)

    def location(self, path: str) -> str:
        return f"s3://{self.bucket}/{path}"

    def path_of(self, location: str) -> str:
        prefix = f"s3://{self.bucket}/"
        assert location.startswith(prefix), location
        return location[len(prefix):]

    def put(self, path: str, data: bytes, content_type: str = "application/octet-stream") -> str:
        self.client.put_object(self.bucket, path, io.BytesIO(data), len(data), content_type=content_type)
        return self.location(path)

    def get(self, location: str) -> bytes:
        resp = self.client.get_object(self.bucket, self.path_of(location))
        try:
            return resp.read()
        finally:
            resp.close()
            resp.release_conn()

    def delete(self, location: str) -> None:
        self.client.remove_object(self.bucket, self.path_of(location))

    def exists(self, location: str) -> bool:
        try:
            self.client.stat_object(self.bucket, self.path_of(location))
            return True
        except S3Error:
            return False

    def usage(self) -> dict:
        """Files and bytes in the bucket, in total and per website/section."""
        total_files, total_bytes, by_section = 0, 0, {}
        for obj in self.client.list_objects(self.bucket, recursive=True):
            total_files += 1
            total_bytes += obj.size or 0
            parts = obj.object_name.split("/")
            section = "/".join(parts[:2]) if len(parts) > 2 else parts[0]
            files, size = by_section.get(section, (0, 0))
            by_section[section] = (files + 1, size + (obj.size or 0))
        return {"files": total_files, "bytes": total_bytes, "by_section": by_section}
