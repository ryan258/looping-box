"""Per-role model access via OpenRouter (OpenAI-compatible chat endpoint).

Each role reads its model from `MODEL_<ROLE>` (e.g. MODEL_EXECUTION_ENGINE).
The whole layer is gated: with no model for a role, or no `OPENROUTER_API_KEY`
for a non-loopback endpoint,
`generate_if_enabled` returns None and the caller keeps its deterministic path,
so the offline test suite and demos still work.

ponytail: stdlib urllib, no streaming/retries/backoff. Swap to the `openai`
SDK (base_url=OPENROUTER_BASE_URL) if you need those.
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import math
import os
import re
import sys
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable
from urllib.parse import SplitResult, urlsplit

from .paths import file_path, source_files

DEFAULT_BASE_URL = "https://openrouter.ai/api/v1"
DEFAULT_MAX_TOKENS = 16384  # room for a full batch: max_files_per_cycle notes share one reply
_MAX_REQUEST_BYTES = 1024 * 1024
_MAX_RESPONSE_BYTES = 4 * 1024 * 1024

_env_loaded_for: dict[str, dict[str, str]] = {}
# Only the model layer's own settings are read from `.env`: it must not be able to set
# unrelated variables (e.g. LOOPING_BOX_REVIEW_KEY, LOOPING_BOX_ALLOW_NONINTERACTIVE).
_ENV_PREFIXES = ("OPENROUTER_", "MODEL_")
# Provider-reported numbers kept per call; `cost` is whatever the provider says (OpenRouter: USD).
_USAGE_FIELDS = ("prompt_tokens", "completion_tokens", "total_tokens", "cost")


class ModelError(RuntimeError):
    """A configured model call failed (network, provider, or response shape).

    Callers catch this to turn an outage into a structured failure instead of
    an unhandled crash.
    """


class OutputLimitError(ModelError):
    """A paid reply stopped at MODEL_MAX_TOKENS with nothing usable. The same request would end the same way."""

    def __init__(self, message: str, request_sha256: str) -> None:
        super().__init__(message)
        self.request_sha256 = request_sha256


@dataclass(frozen=True)
class RoleSettings:
    model_id: str | None
    api_key: str | None = field(repr=False)
    base_url: str = field(repr=False)
    numbered_source: bool = False
    max_tokens: int = DEFAULT_MAX_TOKENS


def _read_workspace_settings(path: Path) -> dict[str, str]:
    settings: dict[str, str] = {}
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except FileNotFoundError:
        return settings
    for line in lines:
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or "=" not in stripped:
            continue
        name, _, value = stripped.partition("=")
        name = name.strip().removeprefix("export ").strip()
        if name.startswith(_ENV_PREFIXES):
            settings.setdefault(name, value.strip().strip('"').strip("'"))
    return settings


def _with_process_settings(settings: dict[str, str]) -> dict[str, str]:
    process = {name: value for name, value in os.environ.items() if name.startswith(_ENV_PREFIXES)}
    return {**settings, **process}


# A note with one of these is about a help-desk owner. Same list as HELP_WORDS in ../deals.py; a test compares them.
HELP_WORDS = ("help desk", "helpdesk", "help-desk", "one-hour fix", "one hour fix", "clinic", "office hour")
_NOTE_LINE = re.compile(r"^- [0-9]{4}-[0-9]{2}-[0-9]{2} [0-9:]+: ", re.M)


# Said only about an owner, though deals.py doesn't count them as a visit: what they answered about AI, and other names for a session.
_ABOUT_AN_OWNER = re.compile(r"\bconsent\W{0,3}(?:is )?(?:yes|no)\b(?! later| longer|/)|\b(?:ai|no) consent|\bconsent\w* (?:\w+ )?(?:to|for) (?:us\w+ )?ai\b"
                             r"|\b(?:yes|no) (?:to )?ai\b|\bai\W{0,3}(?:yes|no|ok|okay|fine)\b(?! later| longer)|\b(?:ok|okay|fine) with (?:us\w+ )?ai\b"
                             r"|\b(?:doesn't|don't|didn't|does not|do not|did not) want (?:us\w+ |any )?ai\b"
                             r"|\b(?:1 ?(?:hour|hr)|60 ?min(?:ute)?) fix\b|\bfounder'?s?'? session")


def _plain(text: str) -> str:
    """Lowercase words with single spaces: a phrase can wrap, be hyphenated or quoted, or have a web page's spaces in it."""
    return " ".join(re.sub("[-_*>\u2010-\u2015]", " ", text.lower().replace("\u2019", "'")).split())


def owner_notes(root: Path | str) -> str:
    """Which note keeps the model off, as a sentence, or ''. Help-desk notes in the inbox, or in a folder phase1 was pointed
    at, are filed under owners' names, and owners were promised those never reach a model, so the model is off while they're
    there, however Looping was started. Files are read as phase1 reads them, so a note it can draft from can't look different here."""
    from . import phase1  # phase1 never imports this module

    root = Path(root).resolve()
    kinds, limit = {".md", ".txt", ".json"}, 16 * 1024 * 1024
    with contextlib.suppress(OSError, ValueError):  # no settings yet, or damaged ones that phase1 will report
        sop = phase1._validated_sop(root, root / phase1.DEFAULT_SOP_PATH)
        kinds |= {kind.lower() for kind in sop["allowed_extensions"]}
        limit = max(limit, sop["max_file_bytes"])
    try:
        paths = set(source_files(root / "inbox", kinds))
        with contextlib.suppress(FileNotFoundError):
            seen = json.loads((root / phase1.DEFAULT_STATE_PATH).read_text(encoding="utf-8")).get("present_paths", [])
            paths |= {path for name in seen if (path := root / name).is_file()}
    except (OSError, ValueError, AttributeError, TypeError):  # can't be read, so owners' notes can't be ruled out
        return "the inbox, or Looping's record of it, couldn't be checked for owners' names. Run looping-box doctor to see why."
    for path in sorted(paths):
        name = path.relative_to(root) if path.is_relative_to(root) else path
        try:
            text = phase1._snapshot_input(path, limit)[2] or ""  # None is over the limit: phase1 holds that one, so only its name counts
            first, _, rest = phase1._gate_text(path, text).partition("\n")
        except (OSError, ValueError):
            return f"{name} couldn't be checked for owners' names. Move it out of the inbox, or fix it so it opens."
        where = name
        if first.startswith("# ") and _NOTE_LINE.search(rest):  # from `boxes note`: the heading and the file name are a person or a client
            title = _plain(first[2:])
            if not title.startswith("clinic") and "clinic" in title:  # a client called "Dana's Clinic" isn't a help-desk note
                title = ""
            # "help" over "desk Walt Jones wants texts" is how `boxes note help desk Walt Jones ...` was saved: read them together
            first, rest, where = title, _NOTE_LINE.sub(lambda _, title=title: title + " ", rest), name.parent
        said = _plain(f"{where.as_posix()} {first} {rest}")
        if any(word in said for word in HELP_WORDS) or _ABOUT_AN_OWNER.search(said):
            return f"{name} reads like a help-desk note, and owners' names never go to a model. If it isn't about an owner, reword it or move it out of the inbox."
    return ""


def off_line(root: Path | str) -> str:
    """What to print when owners' notes turned off a model that would have run, or ''."""
    try:
        settings = inspect_settings(root)
        local = is_local(settings.get("OPENROUTER_BASE_URL", DEFAULT_BASE_URL))
    except (ValueError, OSError):
        return ""  # a bad .env is reported by the run itself
    ready = settings.get("OPENROUTER_API_KEY") or local
    roles = any(settings.get("MODEL_" + role.upper()) for role in ("context_builder", "execution_engine", "verifier"))
    why = owner_notes(root) if ready and roles else ""
    return f"Model off, so drafts come from templates: {why}" if why else ""


def _names_kept_home(root: Path | str, settings: dict[str, str]) -> dict[str, str]:
    if any(name.startswith("MODEL_") and value for name, value in settings.items()) and owner_notes(root):
        return {name: value for name, value in settings.items() if not name.startswith("MODEL_")}
    return settings


def load_env(root: Path | str = ".") -> dict[str, str]:
    """Read model settings once per resolved workspace and apply process overrides."""
    return _names_kept_home(root, _with_process_settings(_workspace_settings(Path(root).resolve())))


def _workspace_settings(root_path: Path) -> dict[str, str]:
    path = file_path(root_path / ".env")
    key = str(root_path)
    if key not in _env_loaded_for:
        _env_loaded_for[key] = _read_workspace_settings(path)
    return _env_loaded_for[key]


def inspect_settings(root: Path | str) -> dict[str, str]:
    """Fresh model settings for diagnostics, without changing the process environment/cache."""
    path = file_path(Path(root).resolve() / ".env")
    return _with_process_settings(_read_workspace_settings(path))


def model_for(role: str, *, root: Path | str = ".") -> str | None:
    return role_settings(role, root=root).model_id


def role_settings(role: str, *, root: Path | str = ".") -> RoleSettings:
    """Capture one request's effective settings without exposing its credential."""
    workspace = _workspace_settings(Path(root).resolve())
    settings = _names_kept_home(root, _with_process_settings(workspace))
    model_id = settings.get(f"MODEL_{role.upper()}") or None
    api_key = settings.get("OPENROUTER_API_KEY")
    workspace_key = workspace.get("OPENROUTER_API_KEY")
    if model_id is not None:
        if any(_redact(model_id, key) != model_id for key in (api_key, workspace_key)):
            raise ModelError("configured model ID contains an API key")
        try:
            model_id.encode("utf-8")
        except UnicodeError:
            raise ModelError("configured model ID is not valid UTF-8") from None
    base_url = settings.get("OPENROUTER_BASE_URL", DEFAULT_BASE_URL)
    default_input = "numbered" if is_local(base_url) else "excerpt"
    input_mode = settings.get("MODEL_EXECUTION_INPUT") or default_input
    try:
        max_tokens = output_limit(settings) if model_id is not None else DEFAULT_MAX_TOKENS
    except ValueError as exc:
        raise ModelError(str(exc)) from None
    return RoleSettings(model_id, api_key, base_url, input_mode == "numbered", max_tokens)


def output_limit(settings: dict[str, str]) -> int:
    """MODEL_MAX_TOKENS: the most output tokens one call may ask for."""
    value = settings.get("MODEL_MAX_TOKENS") or str(DEFAULT_MAX_TOKENS)
    if not re.fullmatch(r"[1-9][0-9]{0,9}", value):
        raise ValueError(f"MODEL_MAX_TOKENS must be a whole number above 0, such as {DEFAULT_MAX_TOKENS}")
    return int(value)


def is_enabled(role: str, *, root: Path | str = ".") -> bool:
    settings = load_env(root)
    return bool(settings.get(f"MODEL_{role.upper()}") and (
        settings.get("OPENROUTER_API_KEY") or is_local(settings.get("OPENROUTER_BASE_URL", DEFAULT_BASE_URL))))


def is_local(base_url: str) -> bool:
    """Loopback endpoint (Ollama, LM Studio): needs no API key and leaves no machine."""
    try:
        return parse_base_url(base_url).hostname in {"localhost", "127.0.0.1", "::1"}
    except ValueError:
        return False


def settings_enabled(settings: RoleSettings) -> bool:
    return bool(settings.model_id and (settings.api_key or is_local(settings.base_url)))


def parse_base_url(value: str) -> SplitResult:
    """Validate the endpoint format used by both diagnostics and transport."""
    message = "configured endpoint must be an HTTP(S) URL without credentials, a query, or a fragment"
    try:
        if any(ch.isspace() or ord(ch) < 32 for ch in value) or "?" in value or "#" in value:
            raise ValueError
        endpoint = urlsplit(value)
        _ = endpoint.port  # Access validates the port.
        if (endpoint.scheme not in {"http", "https"} or not endpoint.hostname
                or endpoint.username is not None or endpoint.password is not None):
            raise ValueError
    except ValueError:
        raise ValueError(message) from None
    return endpoint


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        # The configured endpoint is the only destination for this request.
        return None


# Injectable so tests never hit the network: (url, headers, body, timeout) -> raw text.
def _http_post(url: str, headers: dict[str, str], body: bytes, timeout: float) -> str:
    request = urllib.request.Request(url, data=body, headers=headers, method="POST")
    opener = (urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect()) if is_local(url)
              else urllib.request.build_opener(_NoRedirect()))
    with opener.open(request, timeout=timeout) as response:
        data = response.read(_MAX_RESPONSE_BYTES + 1)
        if len(data) > _MAX_RESPONSE_BYTES:
            raise ValueError("provider response exceeds 4 MiB")
        return data.decode("utf-8")


_transport: Callable[[str, dict[str, str], bytes, float], str] = _http_post


def _redact(value: object, secret: str | None) -> str:
    text = str(value)
    if secret:
        forms = {secret, json.dumps(secret)[1:-1], repr(secret)[1:-1]}
        for form in sorted(forms, key=len, reverse=True):
            text = text.replace(form, "[REDACTED]")
    return text


def redact_error(value: object, *, root: Path | str = ".") -> str:
    """Sanitize this workspace's configured credential before persisting errors."""
    return _redact(value, load_env(root).get("OPENROUTER_API_KEY"))


def complete(
    role: str,
    prompt: str,
    *,
    root: Path | str = ".",
    timeout: float = 60.0,
) -> dict[str, Any]:
    """Call the role's model. Raises if the role/key is not configured."""
    return _complete(role, prompt, role_settings(role, root=root), timeout)


def _complete(
    role: str, prompt: str, settings: RoleSettings, timeout: float, refused: str | None = None,
) -> dict[str, Any]:
    model = settings.model_id
    if not model:
        raise RuntimeError(f"no model configured for role {role!r} (set MODEL_{role.upper()})")
    api_key = settings.api_key
    if not api_key and not is_local(settings.base_url):
        raise RuntimeError("OPENROUTER_API_KEY is not set")

    try:
        base_url = parse_base_url(settings.base_url).geturl().rstrip("/")
    except ValueError as exc:
        raise ModelError(str(exc)) from None
    messages = [{"role": "user", "content": prompt}]
    body = json.dumps(
        {"model": model, "messages": messages, "temperature": 0.0, "max_tokens": settings.max_tokens},
        ensure_ascii=False,
    ).encode("utf-8")
    if len(body) > _MAX_REQUEST_BYTES:
        raise ModelError(f"{role} request exceeds 1 MiB")
    request_sha256 = hashlib.sha256(base_url.encode("utf-8") + b"\n" + body).hexdigest()
    if request_sha256 == refused:
        raise OutputLimitError(f"{role} request not sent again: {cut_off_note(settings.max_tokens)}", request_sha256)
    headers = {"Content-Type": "application/json"}
    if api_key and not is_local(base_url):
        headers["Authorization"] = f"Bearer {api_key}"

    usage: dict[str, float] = {}
    cut_off = False
    try:
        raw = _transport(f"{base_url}/chat/completions", headers, body, timeout)
        data = json.loads(raw)
        if isinstance(data, dict) and data.get("error"):
            raise ValueError(f"provider error: {_redact(data['error'], api_key)[:200]}")
        reported = data.get("usage")
        usage = {name: value for name in _USAGE_FIELDS
                 if isinstance(reported, dict) and (value := reported.get(name)) is not None
                 and type(value) in {int, float} and 0 <= value <= sys.float_info.max
                 and math.isfinite(value)}
        cut_off = data["choices"][0].get("finish_reason") == "length"
        text = data["choices"][0]["message"]["content"]
        if not isinstance(text, str) or (cut_off and not text.strip()):  # refusals / tool calls come back as null content
            raise ValueError("response had no text content" + (f"; {cut_off_note(settings.max_tokens)}" if cut_off else ""))
        returned_model = data.get("model", model)
        if not isinstance(returned_model, str) or not returned_model:
            raise ValueError("response had no valid model ID")
        if _redact(text, api_key) != text or _redact(returned_model, api_key) != returned_model:
            raise ValueError("provider response contained the configured API key")
        returned_model.encode("utf-8")
        response_sha256 = hashlib.sha256(text.encode("utf-8")).hexdigest()
    except Exception as exc:  # network, JSON, or unexpected provider shape
        print(f"model call: {role}, {model}, failed{_usage_text(usage)}")
        message = f"{role} model call failed: {_redact(exc, api_key)}"
        if "timed out" in message:
            message += ". That call may still be charged"
        raise (OutputLimitError(message, request_sha256) if cut_off else ModelError(message)) from None
    print(f"model call: {role}, {model}{_usage_text(usage) or ', tokens not reported'}")
    # temperature=0 is requested, but providers don't guarantee determinism, so
    # callers key idempotency on (input hash + model id) and store this hash.
    return {
        "text": text,
        "model": returned_model,
        "response_sha256": response_sha256,
        "usage": usage,
        **({"cut_off_at": settings.max_tokens, "request_sha256": request_sha256} if cut_off else {}),
    }


def cut_off_note(max_tokens: int) -> str:
    return f"Cut off at {max_tokens} tokens. Raise MODEL_MAX_TOKENS in .env for a longer reply"


def _usage_text(usage: dict[str, float]) -> str:
    """What one call used, as the provider reported it; empty when it reported nothing."""
    parts = [f"{int(usage[name])} {label}"
             for name, label in (("prompt_tokens", "tokens in"), ("completion_tokens", "out")) if name in usage]
    if not parts and "total_tokens" in usage:
        parts.append(f"{int(usage['total_tokens'])} tokens")
    if "cost" in usage:
        parts.append("$" + (f"{usage['cost']:.6f}".rstrip("0").rstrip(".")))
    return "".join(f", {part}" for part in parts)


def generate_if_enabled(
    role: str,
    prompt: str,
    *,
    root: Path | str = ".",
    timeout: float = 60.0,
    refused: str | None = None,
    _settings: RoleSettings | None = None,
) -> dict[str, Any] | None:
    """Return a completion for the role, or None when the role isn't configured.

    `refused` is the hash of a request that already hit the output limit; it is not sent again.
    """
    settings = _settings if _settings is not None else role_settings(role, root=root)
    if not settings_enabled(settings):
        return None
    return _complete(role, prompt, settings, timeout, refused)
