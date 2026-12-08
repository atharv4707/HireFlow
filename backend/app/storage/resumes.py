from typing import IO, Protocol


class StorageError(Exception):
    pass


class StorageNotFound(StorageError):
    pass


class ResumeStorage(Protocol):
    def put(self, key: str, source: IO[bytes], content_type: str) -> None: ...

    def get(self, key: str) -> tuple[IO[bytes], int]: ...

    def delete(self, key: str) -> None: ...
