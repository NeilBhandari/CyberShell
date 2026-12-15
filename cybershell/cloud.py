"""Opt-in API connections. Only explicitly saved keys persist."""

import json
import os
import re
import threading
import time
from urllib.parse import urlencode

import httpx

from . import vault
from .models import EFFORT_ID, MODEL_ID

SERVICES = {
    "anthropic": ("https://api.anthropic.com/v1", "ANTHROPIC_API_KEY"),
    "openrouter": ("https://openrouter.ai/api/v1", "OPENROUTER_API_KEY"),
    "xai": ("https://api.x.ai/v1", "XAI_API_KEY"),
}
_session = {}
_lock = threading.Lock()


class ConnectionFailure(Exception):
    pass


def resolve(provider, *, inspect_storage=True):
    with _lock:
        if not inspect_storage and provider in _session:
            return _session[provider], {"source": "Session"}
        problem = ""
        try:
            storage, saved = vault.read(provider)
        except vault.Unavailable as exc:
            storage, saved, problem = "", None, str(exc)
        if provider in _session:
            key = _session[provider]
            source = "Session" if key else ""
        elif problem:
            key, source = None, ""
        elif saved:
            key, source = saved, "Saved"
        else:
            key = os.getenv(SERVICES[provider][1])
            source = "Environment" if key else ""
        return key, dict(
            storage=storage, saved=bool(saved), source=source, storageError=problem
        )


def set_key(provider, key, *, persist=False, forget=False):
    with _lock:
        if (
            not isinstance(persist, bool)
            or not isinstance(forget, bool)
            or persist
            and forget
        ):
            raise ValueError()
        if key is None:
            if persist:
                raise ValueError()
            if forget:
                vault.write(provider, None)
            _session[provider] = None
        elif (
            forget or not isinstance(key, str) or not re.fullmatch(r"[!-~]{8,512}", key)
        ):
            raise ValueError("Use a valid API key without spaces.")
        elif persist:
            vault.write(provider, key)
            _session.pop(provider, None)
        else:
            _session[provider] = key


def request(provider, endpoint, timeout, body=None, stop=lambda: False, *, key):
    base, _ = SERVICES[provider]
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


def levels(provider, item):
    options = item.get("supported_reasoning_efforts") or []
    if provider == "anthropic":
        capability = (item.get("capabilities") or {}).get("effort") or {}
        options = [
            name
            for name, attr in capability.items()
            if isinstance(attr, dict) and attr.get("supported")
        ]
    elif (
        provider == "openrouter"
        and not options
        and "reasoning" in (item.get("supported_parameters") or [])
    ):
        options = ["none", "minimal", "low", "medium", "high", "xhigh", "max"]
    order = ["none", "minimal", "low", "medium", "high", "xhigh", "max", "ultra"]
    if not isinstance(options, list):
        return []
    return sorted(
        dict.fromkeys(
            v for v in options if isinstance(v, str) and re.fullmatch(EFFORT_ID, v)
        ),
        key=lambda v: order.index(v) if v in order else len(order),
    )


def catalog(provider, key, stop=lambda: False, *, aliases=None):
    deadline = time.monotonic() + 10
    models = {}
    page = "/models"
    seen = set()
    while page:
        if page in seen or len(seen) >= 50:
            raise ConnectionFailure("Invalid model catalog pagination.")
        seen.add(page)
        data = request(provider, page, deadline - time.monotonic(), stop=stop, key=key)
        for item in data["data"]:
            if not isinstance(item, dict):
                continue
            name = item.get("id")
            outputs = (item.get("architecture") or {}).get("output_modalities")
            if (
                isinstance(name, str)
                and re.fullmatch(MODEL_ID, name)
                and (not outputs or "text" in outputs)
            ):
                models[name] = levels(provider, item)
                slug = item.get("canonical_slug")
                if (
                    provider == "openrouter"
                    and aliases is not None
                    and isinstance(slug, str)
                    and re.fullmatch(MODEL_ID, slug)
                ):
                    aliases[name] = slug
        page = ""
        if provider == "anthropic" and data.get("has_more"):
            page = "/models?" + urlencode({"after_id": data["last_id"]})
    return models


def check_model(requested, reported, canonical=None):
    if reported is None:
        return {}
    if canonical and reported == canonical and reported != requested:
        return {"reportedModel": reported, "identity": "catalog alias"}
    if not isinstance(reported, str) or reported != requested:
        raise ConnectionFailure(
            "The provider reported a different model. Select the exact returned model ID and test again."
        )
    return {"reportedModel": requested}


def invoke(
    provider,
    model,
    prompt,
    schema,
    timeout,
    stop,
    *,
    key,
    effort="default",
    canonical=None,
):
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
    if effort != "default":
        if claude:
            body["output_config"] = {"effort": effort}
        elif provider == "openrouter":
            body["reasoning"] = {"effort": effort}
        else:
            body["reasoning_effort"] = effort
    if provider == "openrouter":
        body["provider"] = {"allow_fallbacks": False}
    data = request(
        provider,
        "/messages" if claude else "/chat/completions",
        timeout,
        body,
        stop,
        key=key,
    )
    try:
        identity = check_model(
            model, data.get("model"), canonical if provider == "openrouter" else None
        )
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
        return result.model_dump(), {**tokens, **identity}
    except (KeyError, ValueError, TypeError, IndexError, AttributeError) as exc:
        raise ConnectionFailure(
            "Invalid structured reply. Check model compatibility and try again."
        ) from exc
