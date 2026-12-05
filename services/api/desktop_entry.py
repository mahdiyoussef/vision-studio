"""Entry point for the packaged desktop sidecar. The Electron parent owns its lifetime."""

import argparse
import hmac
import os
import socket
import sqlite3
import sys
from pathlib import Path
from threading import Thread
from uuid import uuid4

import uvicorn
from services.api.desktop_catalog import prepare_catalog
from services.api.errors import error_response
from starlette.staticfiles import StaticFiles

READY_PREFIX = "VISIONSTUDIO_READY "


class DesktopAccess:
    def __init__(self, app, token: str):
        self.app = app
        self.expected = token.encode("ascii")

    async def __call__(self, scope, receive, send):
        if scope["type"] in {"http", "websocket"}:
            values = [value for key, value in scope["headers"] if key == b"x-visionstudio-session"]
            if len(values) != 1 or not hmac.compare_digest(values[0], self.expected):
                if scope["type"] == "websocket":
                    await send({"type": "websocket.close", "code": 1008})
                else:
                    await error_response(403, uuid4().hex, detail="Desktop session required.")(
                        scope, receive, send
                    )
                return
        await self.app(scope, receive, send)


class DesktopServer(uvicorn.Server):
    async def startup(self, sockets=None):
        await super().startup(sockets)
        if self.started:
            print(f"{READY_PREFIX}{sockets[0].getsockname()[1]}", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--renderer", required=True, type=Path)
    args = parser.parse_args()
    renderer = args.renderer.resolve()
    if not (renderer / "index.html").is_file():
        raise RuntimeError("The packaged renderer is missing its index.html file.")
    token = os.environ.pop("VISIONSTUDIO_DESKTOP_SESSION", "")
    if len(token) != 64 or any(char not in "0123456789abcdef" for char in token):
        raise RuntimeError("Start the desktop backend from the Vision Studio launcher.")

    os.environ["DATABASE_URL"] = "sqlite+aiosqlite:///./vision_studio.db"
    os.environ["CORS_ORIGINS"] = ""
    os.environ["NO_ALBUMENTATIONS_UPDATE"] = "1"
    try:
        prepare_catalog(Path("vision_studio.db"))
    except RuntimeError as error:
        print(f"VISIONSTUDIO_STARTUP_ERROR {error}", flush=True)
        raise
    except (OSError, sqlite3.Error):
        print(
            "VISIONSTUDIO_STARTUP_ERROR The local catalog could not be opened or upgraded.",
            flush=True,
        )
        raise

    # Set data paths before importing modules that resolve their storage directories.
    from services.api.main import app

    app.mount("/", StaticFiles(directory=renderer, html=True), name="desktop-renderer")
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as listener:
        listener.bind(("127.0.0.1", 0))
        listener.listen()
        server = DesktopServer(
            uvicorn.Config(
                DesktopAccess(app, token),
                host="127.0.0.1",
                log_level="warning",
                loop="asyncio",
                http="h11",
                ws="websockets",
                proxy_headers=False,
                lifespan="on",
                timeout_graceful_shutdown=4,
            )
        )

        def stop_with_parent():
            # The parent closes stdin on shutdown or disappears when it crashes.
            sys.stdin.buffer.read()
            server.should_exit = True

        Thread(target=stop_with_parent, daemon=True).start()
        server.run(sockets=[listener])


if __name__ == "__main__":
    main()
