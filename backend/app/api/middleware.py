from starlette.requests import Headers
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send

_RESUME_UPLOAD_OVERHEAD_BYTES = 64 * 1024


class _UploadRequestTooLarge(Exception):
    pass


class ResumeUploadSizeLimitMiddleware:
    def __init__(self, app: ASGIApp, max_file_size: int) -> None:
        self.app = app
        self.max_request_size = max_file_size + _RESUME_UPLOAD_OVERHEAD_BYTES
        self.max_bulk_request_size = max_file_size * 10 + _RESUME_UPLOAD_OVERHEAD_BYTES

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if not self._is_resume_upload(scope):
            await self.app(scope, receive, send)
            return

        max_request_size = (
            self.max_bulk_request_size
            if scope.get("path", "").endswith("/resumes/bulk")
            else self.max_request_size
        )
        headers = Headers(scope=scope)
        content_length = headers.get("content-length")
        if content_length is not None:
            try:
                declared_size = int(content_length)
            except ValueError:
                declared_size = 0
            if declared_size > max_request_size:
                await self._too_large(scope, receive, send)
                return

        received_size = 0

        async def receive_limited() -> Message:
            nonlocal received_size
            message = await receive()
            if message["type"] == "http.request":
                received_size += len(message.get("body", b""))
                if received_size > max_request_size:
                    raise _UploadRequestTooLarge
            return message

        try:
            await self.app(scope, receive_limited, send)
        except _UploadRequestTooLarge:
            await self._too_large(scope, receive, send)

    @staticmethod
    def _is_resume_upload(scope: Scope) -> bool:
        return (
            scope.get("type") == "http"
            and scope.get("method") == "POST"
            and scope.get("path", "").startswith("/api/v1/candidates/")
            and scope.get("path", "").endswith(("/resumes", "/resumes/bulk"))
        )

    async def _too_large(self, scope: Scope, receive: Receive, send: Send) -> None:
        response = JSONResponse(
            status_code=413,
            content={"detail": "Resume upload request exceeds the configured size limit"},
        )
        await response(scope, receive, send)
