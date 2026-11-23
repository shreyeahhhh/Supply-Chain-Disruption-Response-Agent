"""Consistent error responses: ``{"error_code", "message", "details"?, "run_id"?}`` for every failure.

No stack traces, exception class names, SQL, file paths or secrets ever reach a response; unexpected errors
are logged server-side and returned as a generic 500.
"""

from __future__ import annotations

import logging

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException as StarletteHTTPException

from graph.errors import RequestRejected
from models.api_models import ErrorResponse

logger = logging.getLogger("supply_chain_agent.api")

STATUS_CODES = {400: "bad_request", 401: "unauthenticated", 403: "forbidden", 404: "not_found",
                405: "method_not_allowed", 409: "conflict", 413: "payload_too_large", 415: "unsupported_media_type",
                422: "validation_error", 429: "rate_limited", 500: "internal_error", 502: "bad_gateway",
                503: "service_unavailable"}


class ApiError(Exception):
    def __init__(self, status: int, code: str, message: str, *, details: list | None = None,
                 run_id: str | None = None, headers: dict | None = None):
        self.status = status
        self.body = ErrorResponse(error_code=code, message=message, details=details, run_id=run_id)
        self.headers = headers
        super().__init__(message)


def _response(status: int, body: ErrorResponse, headers: dict | None = None) -> JSONResponse:
    return JSONResponse(status_code=status, content=body.model_dump(exclude_none=True), headers=headers)


def install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(ApiError)
    async def _api_error(_: Request, exc: ApiError):
        return _response(exc.status, exc.body, exc.headers)

    @app.exception_handler(RequestRejected)
    async def _rejected(_: Request, exc: RequestRejected):
        return _response(exc.status, ErrorResponse(error_code=STATUS_CODES.get(exc.status, "error"), message=str(exc)))

    @app.exception_handler(RequestValidationError)
    async def _validation(_: Request, exc: RequestValidationError):
        details = [{"location": ".".join(str(p) for p in e.get("loc", ())), "message": e.get("msg", "invalid")}
                   for e in exc.errors()]  # input values are never echoed back
        return _response(422, ErrorResponse(error_code="validation_error", message="the request is invalid",
                                            details=details))

    @app.exception_handler(StarletteHTTPException)
    async def _http(_: Request, exc: StarletteHTTPException):
        message = exc.detail if isinstance(exc.detail, str) else "request failed"
        return _response(exc.status_code, ErrorResponse(error_code=STATUS_CODES.get(exc.status_code, "error"),
                                                        message=message))

    @app.exception_handler(Exception)
    async def _unexpected(request: Request, exc: Exception):
        logger.exception("unhandled error on %s %s", request.method, request.url.path)
        return _response(500, ErrorResponse(error_code="internal_error", message="an internal error occurred"))
