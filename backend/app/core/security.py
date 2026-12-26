import hmac

from fastapi import Header, Request

from app.core.errors import AppError


def verify_api_token(
    request: Request,
    x_kiln_token: str | None = Header(default=None, alias="X-Kiln-Token"),
) -> None:
    expected: str = request.app.state.config.api_token
    if not x_kiln_token or not hmac.compare_digest(x_kiln_token, expected):
        raise AppError(
            code="PERMISSION_DENIED",
            message="Missing or invalid X-Kiln-Token header.",
            status_code=401,
        )
