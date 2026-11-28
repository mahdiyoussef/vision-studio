"""Stable error responses and request diagnostics for HTTP clients."""

import logging
from traceback import walk_tb
from uuid import uuid4

from fastapi import HTTPException, Request
from fastapi.exceptions import RequestValidationError
from starlette.exceptions import HTTPException as StarletteHTTPException
from starlette.responses import JSONResponse

logger = logging.getLogger(__name__)
JSON_LIMIT = 4 * 1024**2
MULTIPART_LIMIT = 1024**3 + 8 * 1024**2
REQUEST_ID_HEADER = "X-Request-ID"

ERRORS = {
    400: ("invalid_request", "The request could not be processed."),
    401: ("authentication_required", "Authentication is required."),
    403: ("access_denied", "Access was denied."),
    404: ("not_found", "The requested item was not found."),
    405: ("method_not_allowed", "This request method is unavailable."),
    409: ("conflict", "The request conflicts with the current state."),
    412: ("stale_revision", "The saved data changed. Reload it before trying again."),
    413: ("payload_too_large", "The request exceeds the upload size limit."),
    415: ("unsupported_media_type", "The submitted format is unsupported."),
    422: ("validation_failed", "Check the highlighted inputs and try again."),
    429: ("rate_limited", "Too many requests. Try again shortly."),
    500: ("internal_error", "The backend encountered an unexpected error."),
    501: ("unavailable_feature", "This operation is unavailable."),
    502: ("upstream_error", "The connected service returned an error."),
    503: ("unavailable", "The required service or runtime is unavailable."),
    504: ("timeout", "The operation timed out."),
}

VALIDATION_MESSAGES = {
    "missing": "This field is required.",
    "extra_forbidden": "This field is not supported.",
    "string_type": "Enter text.",
    "int_type": "Enter a whole number.",
    "int_parsing": "Enter a whole number.",
    "float_type": "Enter a number.",
    "float_parsing": "Enter a number.",
    "bool_type": "Use true or false.",
    "bool_parsing": "Use true or false.",
    "finite_number": "Enter a finite number.",
    "literal_error": "Choose one of the supported values.",
    "list_type": "Provide a list.",
    "dict_type": "Provide an object.",
    "string_pattern_mismatch": "Use the required format.",
    "json_invalid": "Send valid JSON.",
}
SAFE_BOUNDS = {"greater_than", "greater_than_equal", "less_than", "less_than_equal",
               "string_too_long", "string_too_short", "too_long", "too_short"}


def diagnostic_frames(error):
    return "".join(
        f"  {frame.f_code.co_filename}:{line} in {frame.f_code.co_name}\n"
        for frame, line in walk_tb(error.__traceback__)
    )


def error_response(status, request_id, *, detail=None, issues=None, headers=None):
    code, fallback = ERRORS.get(status, ("request_failed", "The request could not be completed."))
    # 502/503 routes can provide an actionable dependency message. Unexpected server failures stay generic.
    message = detail if isinstance(detail, str) and (status < 500 or status in {502, 503}) else fallback
    error = {"code": code, "message": message, "request_id": request_id}
    if issues:
        error["issues"] = issues
    return JSONResponse(
        status_code=status, headers={**(headers or {}), REQUEST_ID_HEADER: request_id},
        content={"detail": issues if issues else message, "error": error},
    )


async def http_exception(request: Request, exc: StarletteHTTPException):
    if exc.status_code == 500:
        logger.error("HTTP 500 from %s request_id=%s", request.method, request.state.request_id)
    return error_response(exc.status_code, request.state.request_id, detail=exc.detail, headers=exc.headers)


async def validation_exception(request: Request, exc: RequestValidationError):
    issues = []
    for item in exc.errors()[:100]:
        issue_type = item["type"]
        message = VALIDATION_MESSAGES.get(issue_type, "Check the value of this field.")
        if issue_type in SAFE_BOUNDS:
            message = item["msg"]
        # Dynamic mapping keys can be supplied by the client. Keep validation locations short.
        location = [part if isinstance(part, int) else str(part)[:80] for part in item["loc"][:12]]
        issues.append({"loc": location, "msg": message, "type": issue_type})
    return error_response(422, request.state.request_id, issues=issues)


class RequestErrors:
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        request_id = uuid4().hex
        scope.setdefault("state", {})["request_id"] = request_id
        headers = dict(scope["headers"])
        limit = MULTIPART_LIMIT if headers.get(b"content-type", b"").lower().startswith(b"multipart/form-data") else JSON_LIMIT
        content_length = headers.get(b"content-length", b"")
        if content_length:
            if len(content_length) > 20 or not content_length.isdigit():
                await error_response(400, request_id, detail="Invalid Content-Length header.")(scope, receive, send)
                return
            if int(content_length) > limit:
                await error_response(413, request_id)(scope, receive, send)
                return

        received = 0
        started = False

        async def limited_receive():
            nonlocal received
            message = await receive()
            received += len(message.get("body", b""))
            if received > limit:
                raise HTTPException(413, "The request exceeds the upload size limit.")
            return message

        async def send_with_id(message):
            nonlocal started
            if message["type"] == "http.response.start":
                started = True
                response_headers = [(name, value) for name, value in message["headers"] if name.lower() != b"x-request-id"]
                message["headers"] = [*response_headers, (b"x-request-id", request_id.encode("ascii"))]
            await send(message)

        try:
            await self.app(scope, limited_receive, send_with_id)
        except Exception as exc:
            route = getattr(scope.get("route"), "path", "<unmatched>")
            logger.error(
                "Backend request failed method=%s route=%s request_id=%s exception=%s\n%s",
                scope["method"], route, request_id, type(exc).__name__, diagnostic_frames(exc),
            )
            if started:
                raise
            await error_response(500, request_id)(scope, receive, send)
