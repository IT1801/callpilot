from urllib.parse import urlparse

from fastapi import WebSocket


def is_foreign_origin(websocket: WebSocket, allowed_origins: tuple[str, ...]) -> bool:
    origin = websocket.headers.get("origin")
    if origin is None:
        return False
    parsed = urlparse(origin)
    return f"{parsed.scheme}://{parsed.netloc}" not in allowed_origins
