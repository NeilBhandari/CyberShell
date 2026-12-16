"""Get the signed-in Codex picker and effort choices without starting a turn."""

import json
import re
import subprocess
import threading

from . import __version__
from .models import EFFORT_ID, MODEL_ID


def normalize(entries):
    models, defaults, names = {}, {}, {}
    for entry in entries:
        if entry.get("hidden") or entry.get("visibility", "list") != "list":
            continue
        name = entry.get("model") or entry.get("id") or entry.get("slug")
        if not isinstance(name, str) or not re.fullmatch(MODEL_ID, name):
            continue
        values = (
            entry.get("supportedReasoningEfforts")
            or entry.get("supported_reasoning_levels")
            or []
        )
        levels = [
            v.get("reasoningEffort") or v.get("effort")
            for v in values
            if isinstance(v, dict)
        ]
        models[name] = list(
            dict.fromkeys(
                v for v in levels if isinstance(v, str) and re.fullmatch(EFFORT_ID, v)
            )
        )
        default = entry.get("defaultReasoningEffort") or entry.get(
            "default_reasoning_level"
        )
        defaults[name] = (
            default if default in models[name] else next(iter(models[name]), "default")
        )
        names[name] = entry.get("displayName") or entry.get("display_name") or name
    return dict(models=models, defaults=defaults, names=names)


def discover(cwd, env, executable="codex"):
    cmd = [
        executable,
        "--no-daemon",
        "-c",
        'model_provider="openai"',
        "-c",
        'forced_login_method="chatgpt"',
        "app-server",
        "--stdio",
    ]
    with subprocess.Popen(
        cmd,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        cwd=cwd,
        env=env,
    ) as proc:
        timer = threading.Timer(12, proc.kill)
        timer.start()
        try:

            def call(method, params, seq=None):
                msg = dict(method=method, params=params)
                if seq is not None:
                    msg["id"] = seq
                proc.stdin.write(json.dumps(msg).encode() + b"\n")
                proc.stdin.flush()
                if seq is None:
                    return
                while line := proc.stdout.readline(8_000_000):
                    response = json.loads(line)
                    if response.get("id") == seq:
                        return response["result"]
                raise ValueError("Codex catalog unavailable.")

            call(
                "initialize",
                {
                    "clientInfo": {
                        "name": "cybershell",
                        "title": "CyberShell",
                        "version": __version__,
                    }
                },
                1,
            )
            call("initialized", {})
            params = dict(limit=100, includeHidden=False)
            entries = []
            for seq in range(2, 52):
                page = call("model/list", params, seq)
                entries.extend(page["data"])
                if not page.get("nextCursor"):
                    return normalize(entries)
                params["cursor"] = page["nextCursor"]
            raise ValueError("Too many model pages.")
        finally:
            timer.cancel()
            proc.kill()
