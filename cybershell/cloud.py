"""Opt-in API connections. Credentials stay in server memory."""

import json
import os
import re
import threading
import time

import httpx

from .models import MODEL_ID

SERVICES = {
    "anthropic": ("https://api.anthropic.com/v1", "ANTHROPIC_API_KEY"),
    "openrouter": ("https://openrouter.ai/api/v1", "OPENROUTER_API_KEY"),
    "xai": ("https://api.x.ai/v1", "XAI_API_KEY"),
}
_session = {}
_lock = threading.Lock()


class ConnectionFailure(Exception):
    pass


def credential(provider):
    with _lock:
        return _session.get(provider, os.getenv(SERVICES[provider][1]))


def key_source(provider):
    with _lock:
        return (
            "Session"
            if _session.get(provider)
            else "Environment"
            if provider not in _session and os.getenv(SERVICES[provider][1])
            else ""
        )


def set_key(provider, key):
    with _lock:
        if key is None:
            _session[provider] = None
        elif not isinstance(key, str) or not re.fullmatch(r"[!-~]{8,512}", key):
            raise ValueError("Use a valid API key without spaces.")
        else:
            _session[provider] = key


def request(provider, endpoint, timeout, body=None, stop=lambda: False):
    base, _ = SERVICES[provider]
    key = credential(provider)
    if not key:
        raise ConnectionFailure("Add an API key in Settings.")
    headers = (
        {"x-api-key": key, "anthropic-version": "2023-06-01"}
        if provider == "anthropic"
        else {"Authorization": "Bearer " + key}
    )
    deadline = time.monotonic() + timeout
    try:
        if stop() or timeout <= 0:
            raise ConnectionFailure("Request cancelled.")
        with httpx.stream(
            "GET" if body is None else "POST",
            base + endpoint,
            headers=headers,
            json=body,
            trust_env=False,
            follow_redirects=False,
            timeout=timeout,
        ) as response:
            if response.status_code != 200:
                raise ConnectionFailure(
                    f"{provider} returned HTTP {response.status_code}. Check your key, model access and usage limits."
                )
            raw = bytearray()
            for chunk in response.iter_bytes():
                if (
                    stop()
                    or time.monotonic() > deadline
                    or len(raw) + len(chunk) > 6_000_000
                ):
                    raise ConnectionFailure(
                        "Provider request interrupted or response too large."
                    )
                raw.extend(chunk)
            if key.encode() in raw:
                raise ConnectionFailure("Unexpected credential in provider response.")
            return json.loads(raw)
    except (httpx.HTTPError, ValueError, UnicodeError) as exc:
        raise ConnectionFailure(
            "Cannot read the provider reply. Check connectivity and model access."
        ) from exc


def catalog(provider):
    data = request(provider, "/models", 10)
    return {
        m["id"]: []
        for m in data["data"]
        if isinstance(m, dict)
        and isinstance(m.get("id"), str)
        and re.fullmatch(MODEL_ID, m["id"])
    }


def invoke(provider, model, prompt, schema, timeout, stop):
    claude = provider == "anthropic"
    body = {
        "model": model,
        "max_tokens": 4096,
        "messages": [
            {
                "role": "user",
                "content": "Return a single JSON object with no Markdown. Required JSON schema:\n"
                + json.dumps(schema.model_json_schema())
                + "\n"
                + prompt,
            }
        ],
    }
    if provider == "openrouter":
        body["provider"] = {"allow_fallbacks": False}
    data = request(
        provider, "/messages" if claude else "/chat/completions", timeout, body, stop
    )
    try:
        message = (
            "".join(
                block["text"] for block in data["content"] if block["type"] == "text"
            )
            if claude
            else data["choices"][0]["message"]["content"]
        )
        result = schema.model_validate_json(message.strip())
        usage = data.get("usage", {})
        tokens = {
            name: v
            for name, alias in [
                ("input_tokens", "prompt_tokens"),
                ("output_tokens", "completion_tokens"),
            ]
            if isinstance((v := usage.get(name, usage.get(alias))), int)
        }
        return result.model_dump(), tokens
    except (KeyError, ValueError, TypeError, IndexError, AttributeError) as exc:
        raise ConnectionFailure(
            "Invalid structured reply. Check model compatibility and try again."
        ) from exc
