"""Start and stop a private application instance for the Playwright suite."""

import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

import uvicorn

WEB = Path(__file__).resolve().parent
sys.path.insert(0, str(WEB.parent))
from cybershell.api import application  # noqa: E402

if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as directory:
        app = application(Path(directory) / "state.sqlite")
        server = uvicorn.Server(
            uvicorn.Config(
                app, host="127.0.0.1", port=8718, proxy_headers=False, access_log=False
            )
        )
        thread = threading.Thread(target=server.run, daemon=True)
        thread.start()
        try:
            for _ in range(100):
                if server.started:
                    break
                time.sleep(0.1)
            if not server.started:
                raise SystemExit("Cannot start test server on 127.0.0.1:8718")
            raise SystemExit(
                subprocess.call(
                    [
                        "node",
                        "node_modules/@playwright/test/cli.js",
                        "test",
                        *sys.argv[1:],
                    ],
                    cwd=WEB,
                )
            )
        finally:
            server.should_exit = True
            thread.join(10)
