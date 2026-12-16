"""Local-only server. Reserve the port before opening the workspace."""

import argparse
import asyncio
import socket
import webbrowser

import uvicorn

from .models import ROOT

HOST = "127.0.0.1"


class LocalServer(uvicorn.Server):
    open_browser = False

    async def startup(self, sockets=None):
        await super().startup(sockets=sockets)
        if self.started:
            url = f"http://{HOST}:{self.config.port}"
            print(f"CyberShell   {url}   Press Ctrl+C to stop.", flush=True)
            if self.open_browser:
                self.browser_task = asyncio.create_task(
                    asyncio.to_thread(webbrowser.open, url)
                )

    async def shutdown(self, sockets=None):
        # Stop workers before Uvicorn waits for live event streams to drain.
        await asyncio.to_thread(self.config.app.state.stop_workers)
        await super().shutdown(sockets=sockets)


def main(argv=None):
    parser = argparse.ArgumentParser(description="Start the local CyberShell server.")
    parser.add_argument("--port", type=int, default=8717)
    parser.add_argument(
        "--open", action="store_true", help="Open the dashboard once ready"
    )
    args = parser.parse_args(argv)
    if not 1 <= args.port <= 65535:
        parser.error("Choose a port from 1 to 65535.")
    if not (ROOT / "web/dist/index.html").is_file():
        parser.error(
            "Missing web build. Run python start.py from the CyberShell folder."
        )
    url = f"http://{HOST}:{args.port}"

    try:
        listener = socket.create_server((HOST, args.port))
    except OSError as exc:
        parser.error(
            f"Cannot listen on {url} ({exc}). If CyberShell is already open, "
            "use its tab or stop that server first. For a port conflict use --port."
        )

    with listener:
        from .api import app

        config = uvicorn.Config(
            app,
            host=HOST,
            port=args.port,
            access_log=False,
            proxy_headers=False,
        )
        server = LocalServer(config)
        server.open_browser = args.open
        server.run(sockets=[listener])
        if not server.started:
            raise SystemExit(1)


if __name__ == "__main__":
    main()
