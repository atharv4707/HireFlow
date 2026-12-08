from typing import IO, Any

import boto3
from botocore.exceptions import BotoCoreError, ClientError

from app.storage.resumes import StorageError, StorageNotFound


class S3ResumeStorage:
    def __init__(
        self,
        bucket: str,
        region: str,
        endpoint_url: str | None,
        prefix: str,
        client: Any | None = None,
    ) -> None:
        self.bucket = bucket
        self.prefix = prefix.strip("/")
        if any(part in ("", ".", "..") for part in self.prefix.split("/")) and self.prefix:
            raise ValueError("Invalid S3 resume prefix")
        self.client = (
            client
            if client is not None
            else boto3.client(
                "s3",
                region_name=region,
                endpoint_url=endpoint_url,
            )
        )

    def _object_key(self, key: str) -> str:
        parts = key.split("/")
        if not key or "\\" in key or any(part in ("", ".", "..") for part in parts):
            raise StorageError("Invalid internal storage key")
        return f"{self.prefix}/{key}" if self.prefix else key

    def put(self, key: str, source: IO[bytes], content_type: str) -> None:
        try:
            self.client.upload_fileobj(
                source,
                self.bucket,
                self._object_key(key),
                ExtraArgs={"ContentType": content_type},
            )
        except (BotoCoreError, ClientError) as exc:
            raise StorageError("S3-compatible resume storage write failed") from exc

    def get(self, key: str) -> tuple[IO[bytes], int]:
        try:
            response = self.client.get_object(Bucket=self.bucket, Key=self._object_key(key))
            return response["Body"], response["ContentLength"]
        except ClientError as exc:
            error_code = exc.response.get("Error", {}).get("Code")
            if error_code in ("NoSuchKey", "NotFound", "404"):
                raise StorageNotFound("Resume object was not found") from exc
            raise StorageError("S3-compatible resume storage read failed") from exc
        except BotoCoreError as exc:
            raise StorageError("S3-compatible resume storage read failed") from exc

    def delete(self, key: str) -> None:
        try:
            self.client.delete_object(Bucket=self.bucket, Key=self._object_key(key))
        except (BotoCoreError, ClientError) as exc:
            raise StorageError("S3-compatible resume storage delete failed") from exc
