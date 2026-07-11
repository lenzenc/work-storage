"""Domain exceptions and their mapping onto HTTP responses.

Every error returns a consistent problem-JSON-ish shape:
``{"error": "<ExceptionClassName>", "detail": "<message>"}``.
"""

from __future__ import annotations

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse

from app.storage.worm import BucketNotLockEnabledError, WormObjectNotFoundError


class AppError(Exception):
    status_code = 500

    def __init__(self, detail: str):
        self.detail = detail
        super().__init__(detail)


class BadRequestError(AppError):
    status_code = 400


class NotFoundError(AppError):
    status_code = 404


class ConflictError(AppError):
    status_code = 409


class PayloadTooLargeError(AppError):
    status_code = 413


def _error_response(status_code: int, error: str, detail: str) -> JSONResponse:
    return JSONResponse(status_code=status_code, content={"error": error, "detail": detail})


def register_exception_handlers(app: FastAPI) -> None:
    @app.exception_handler(AppError)
    async def handle_app_error(request: Request, exc: AppError) -> JSONResponse:
        return _error_response(exc.status_code, type(exc).__name__, exc.detail)

    @app.exception_handler(WormObjectNotFoundError)
    async def handle_worm_not_found(request: Request, exc: WormObjectNotFoundError) -> JSONResponse:
        return _error_response(404, "NotFoundError", str(exc))

    @app.exception_handler(BucketNotLockEnabledError)
    async def handle_bucket_not_locked(request: Request, exc: BucketNotLockEnabledError) -> JSONResponse:
        return _error_response(500, "StorageConfigurationError", str(exc))
