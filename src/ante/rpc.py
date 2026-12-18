"""The JSON-RPC server behind Ante's app pages."""

import logging
from urllib.parse import urlsplit

from fastapi import WebSocket

from reachy_mini.apps.jsonrpc_server import JsonRpcServer


logger = logging.getLogger(__name__)


class SameOriginRpcServer(JsonRpcServer):  # type: ignore[misc]
    """Refuses other websites: browsers let any page open a WebSocket, and this one can read what people said."""

    async def _serve(self, websocket: WebSocket) -> None:
        origin = websocket.headers.get("origin")  # absent when the client is not a browser
        if origin is not None and urlsplit(origin).netloc != websocket.headers.get("host"):
            logger.warning("Refused a connection from the website %s", origin)
            await websocket.close(code=1008)
            return
        await super()._serve(websocket)
