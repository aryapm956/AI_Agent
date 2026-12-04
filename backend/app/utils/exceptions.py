"""Domain exceptions and HTTP exception handlers for AgentPass."""

from __future__ import annotations

from fastapi import FastAPI, Request, status
from fastapi.responses import JSONResponse


class AgentPassError(Exception):
    """Base application error carrying HTTP status code and structured error code."""

    def __init__(
        self,
        message: str,
        status_code: int = status.HTTP_400_BAD_REQUEST,
        error_code: str = "bad_request",
    ) -> None:
        super().__init__(message)
        self.message = message
        self.status_code = status_code
        self.error_code = error_code


class AuthenticationError(AgentPassError):
    """Raised when JWT or admin authentication fails."""

    def __init__(self, message: str, error_code: str = "authentication_failed") -> None:
        super().__init__(message, status_code=status.HTTP_401_UNAUTHORIZED, error_code=error_code)


class AuthorizationError(AgentPassError):
    """Raised when an authenticated agent is revoked or lacks a required scope."""

    def __init__(self, message: str, error_code: str = "forbidden") -> None:
        super().__init__(message, status_code=status.HTTP_403_FORBIDDEN, error_code=error_code)


class NotFoundError(AgentPassError):
    """Raised when a requested resource does not exist."""

    def __init__(self, message: str, error_code: str = "not_found") -> None:
        super().__init__(message, status_code=status.HTTP_404_NOT_FOUND, error_code=error_code)


class ConflictError(AgentPassError):
    """Raised when an operation conflicts with current resource state."""

    def __init__(self, message: str, error_code: str = "conflict") -> None:
        super().__init__(message, status_code=status.HTTP_409_CONFLICT, error_code=error_code)


class ValidationError(AgentPassError):
    """Raised when input violates domain validation rules."""

    def __init__(self, message: str, error_code: str = "validation_error") -> None:
        super().__init__(
            message, status_code=status.HTTP_422_UNPROCESSABLE_CONTENT, error_code=error_code
        )


def register_exception_handlers(app: FastAPI) -> None:
    """Attach consistent JSON exception handlers to the FastAPI app."""

    @app.exception_handler(AgentPassError)
    async def handle_agentpass_error(_request: Request, exc: AgentPassError) -> JSONResponse:
        headers = {"WWW-Authenticate": "Bearer"} if exc.status_code == 401 else None
        return JSONResponse(
            status_code=exc.status_code,
            content={"detail": exc.message, "error": exc.message, "error_code": exc.error_code},
            headers=headers,
        )
