import logging
import os
import tempfile
from pathlib import Path
from typing import IO

from app.storage.resumes import StorageError, StorageNotFound

_CHUNK_SIZE = 64 * 1024
logger = logging.getLogger(__name__)


class LocalResumeStorage:
    def __init__(self, root: Path) -> None:
        self.root = root.expanduser().resolve()

    def _resolve(self, key: str) -> Path:
        parts = key.split("/")
        if not key or any(part in ("", ".", "..") for part in parts) or "\\" in key:
            raise StorageError("Invalid internal storage key")
        target = self.root.joinpath(*parts).resolve()
        if self.root not in target.parents:
            raise StorageError("Invalid internal storage key")
        return target

    def put(self, key: str, source: IO[bytes], _content_type: str) -> None:
        target = self._resolve(key)
        temporary_path: str | None = None
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            descriptor, temporary_path = tempfile.mkstemp(
                prefix=".resume-upload-",
                dir=target.parent,
            )
            with os.fdopen(descriptor, "wb") as destination:
                while chunk := source.read(_CHUNK_SIZE):
                    destination.write(chunk)
                destination.flush()
                os.fsync(destination.fileno())
            os.replace(temporary_path, target)
        except OSError as exc:
            if temporary_path is not None:
                try:
                    os.unlink(temporary_path)
                except FileNotFoundError:
                    pass
                except OSError:
                    logger.warning("Failed to remove a temporary resume upload file")
            raise StorageError("Local resume storage write failed") from exc

    def get(self, key: str) -> tuple[IO[bytes], int]:
        target = self._resolve(key)
        try:
            size = target.stat().st_size
            return target.open("rb"), size
        except FileNotFoundError as exc:
            raise StorageNotFound("Resume object was not found") from exc
        except OSError as exc:
            raise StorageError("Local resume storage read failed") from exc

    def delete(self, key: str) -> None:
        target = self._resolve(key)
        try:
            target.unlink(missing_ok=True)
        except OSError as exc:
            raise StorageError("Local resume storage delete failed") from exc
