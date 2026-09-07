"""Success-envelope response helper for the complaint operations module."""

from __future__ import annotations

from typing import Any

from fastapi.encoders import jsonable_encoder
from fastapi.responses import JSONResponse


def success(data: Any, *, message: str = "", meta: dict | None = None, status_code: int = 200) -> JSONResponse:
    payload: dict[str, Any] = {"success": True, "message": message, "data": data}
    if meta is not None:
        payload["meta"] = meta
    return JSONResponse(content=jsonable_encoder(payload), status_code=status_code)
