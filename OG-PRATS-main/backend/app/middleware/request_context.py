"""Request correlation middleware for safe operational observability."""

import logging
from uuid import UUID, uuid4

from fastapi import Request
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint
from starlette.responses import Response

logger = logging.getLogger(__name__)


class RequestContextMiddleware(BaseHTTPMiddleware):
    """Attach a validated correlation ID to every response and request log event."""

    async def dispatch(self, request: Request, call_next: RequestResponseEndpoint) -> Response:
        """Process a request while avoiding raw request-body logging."""

        request_id = self._request_id(request.headers.get("X-Request-ID"))
        request.state.request_id = request_id
        response = await call_next(request)
        response.headers["X-Request-ID"] = request_id
        logger.info(
            "request_completed",
            extra={"request_id": request_id, "method": request.method, "path": request.url.path},
        )
        return response

    @staticmethod
    def _request_id(candidate: str | None) -> str:
        """Use a client correlation ID only when it is a valid UUID."""

        if candidate is not None:
            try:
                return str(UUID(candidate))
            except ValueError:
                pass
        return str(uuid4())
