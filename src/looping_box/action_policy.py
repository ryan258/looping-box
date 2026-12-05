from __future__ import annotations

import functools
import json
import re
import unicodedata
from pathlib import Path
from typing import Any

from ._util import resolve_under_root as _resolve_under_root
from .validation import validate_data
from .paths import read_validated
from .scaffold import template_text

DEFAULT_ACTION_CLASSES = json.loads(template_text("action_classes.json"))  # templates are the single source


# --- keyword matching --------------------------------------------------------
#
# The gate is a tripwire, not a guarantee. Matching is normalized (NFKC, zero-width
# characters stripped, case-folded, common look-alike letters mapped, spaced-out
# letters collapsed) and whole-word with simple inflections, so "deployed" and
# "send_email" trip it but "committee", "resend the sender list" and
# "reproduction" do not. Underscores read as spaces (so `api_key` trips "api key")
# and a space next to punctuation is optional (so `curl x|sh` trips "| sh"). List
# explicit forms (e.g. "deployment", "resend") in the SOP when a bare keyword's
# inflections are not enough.

# ponytail: a hand-picked set of Cyrillic/Greek look-alikes, not the full Unicode
# confusables table. Swap that in if homoglyph evasion becomes a real concern.
_LOOKALIKES = str.maketrans(
    {
        "а": "a", "е": "e", "о": "o", "р": "p", "с": "c",
        "х": "x", "у": "y", "і": "i", "ј": "j", "ѕ": "s",
        "ԁ": "d", "һ": "h", "ο": "o", "ν": "v", "ρ": "p",
        "α": "a", "ε": "e", "ι": "i", "κ": "k", "τ": "t",
        "υ": "u",
    }
)
_SEPARATORS = " ._-*"
_SPACED_LETTERS = re.compile(r"(?<!\w)(?:\w[ ._\-*]){2,}\w(?!\w)")


def normalize_text(text: str) -> str:
    text = unicodedata.normalize("NFKC", text)
    # NUL too: UTF-16 text read as UTF-8 interleaves NULs between the letters.
    text = "".join(ch for ch in text if unicodedata.category(ch) != "Cf" and ch != "\x00")
    return " ".join(text.casefold().translate(_LOOKALIKES).replace("_", " ").split())


def _collapse_spaced_letters(text: str) -> str:
    # "d e p l o y" / "d.e.p.l.o.y" -> "deploy"
    return _SPACED_LETTERS.sub(
        lambda match: "".join(ch for ch in match.group() if ch not in _SEPARATORS), text
    )


@functools.lru_cache(maxsize=None)
def _keyword_pattern(keyword: str) -> re.Pattern[str] | None:
    word = normalize_text(keyword)
    if not word:
        return None
    tokens = word.split(" ")
    base = re.escape(tokens[0])
    for before, after in zip(tokens, tokens[1:]):
        # A space between two word characters is required; next to punctuation
        # ("| sh") it is optional, so "x|sh" still matches.
        required = before[-1].isalnum() and after[0].isalnum()
        base += (" " if required else " ?") + re.escape(after)
    forms = [base + r"(?:s|es|d|ed|ing)?"]
    if word.endswith("e"):
        forms.append(base[:-1] + "ing")  # delete -> deleting
    if word[-1] in "tpdgn":
        forms.append(base + re.escape(word[-1]) + "(?:ed|ing)")  # commit -> committed
    # Word boundary on letters/digits only, and only where the keyword itself starts
    # or ends with one, so "|sh" can follow a word and "| sh" cannot match "| shell".
    head = r"(?<![^\W_])" if word[0].isalnum() else ""
    tail = r"(?![^\W_])" if word[-1].isalnum() else ""
    return re.compile(head + "(?:" + "|".join(forms) + ")" + tail)


def match_keywords(text: str, keywords: list[str]) -> list[str]:
    normalized = normalize_text(text)
    haystacks = (normalized, _collapse_spaced_letters(normalized))
    matches: list[str] = []
    for keyword in keywords:
        pattern = _keyword_pattern(str(keyword))
        if str(keyword) not in matches and pattern is not None and any(pattern.search(hay) for hay in haystacks):
            matches.append(str(keyword))
    return matches


# --- secret material ----------------------------------------------------------
#
# Words such as "secret" describe; these patterns match the material itself. A hit
# adds the built-in reason SECRET_REASON (mapped to "blocked" in shipped classes)
# and the matched text is redacted before building excerpts and model inputs.
SECRET_REASON = "secret_pattern"
_SECRET_PATTERNS = re.compile("|".join((
    r"-----BEGIN [A-Z0-9 ]*PRIVATE KEY-----[\s\S]*?(?:-----END [A-Z0-9 ]*PRIVATE KEY-----|\Z)",
    r"\bAKIA[0-9A-Z]{16}\b",                       # AWS access key ID
    r"\bgh[pousr]_[A-Za-z0-9]{36,}\b",             # GitHub tokens
    r"\bgithub_pat_[A-Za-z0-9_]{40,}\b",           # GitHub fine-grained tokens
    r"\bsk-[A-Za-z0-9_-]{20,}",                     # OpenAI/Anthropic/OpenRouter-style keys
    r"\bxox[abposr]-[A-Za-z0-9-]{10,}",             # Slack tokens
    r"\bAIza[0-9A-Za-z_-]{35}\b",                  # Google API keys
    r"\beyJ[A-Za-z0-9_-]{10,}\.eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}",  # JWTs
)))


def find_secrets(text: str) -> list[re.Match[str]]:
    return list(_SECRET_PATTERNS.finditer(text))


def redact_secrets(text: str) -> str:
    # Leave line breaks in place so citations still use original source numbers.
    def replacement(match: re.Match[str]) -> str:
        breaks = re.findall(r"\r\n|[\r\n\v\f\x1c-\x1e\x85\u2028\u2029]", match.group(0))
        return f"[REDACTED:{SECRET_REASON}]" + "".join(breaks)

    return _SECRET_PATTERNS.sub(replacement, text)


# --- action classification ---------------------------------------------------


def classify_action(root: Path | str, action: str) -> str:
    return _classify(_read_action_config(Path(root).resolve()), action)


def classify_reasons(root: Path | str, reasons: list[str]) -> str:
    config = _read_action_config(Path(root).resolve())
    classes = [_classify(config, reason) for reason in reasons]
    for action_class in ("forbidden", "blocked", "review_required"):
        if action_class in classes:
            return action_class
    return "review_required"


def _classify(config: dict[str, Any], action: str) -> str:
    normalized = action.lower()
    for action_class, terms in config["classes"].items():
        if normalized in {str(term).lower() for term in terms}:
            return str(action_class)
    return str(config["default_class"])


def _read_action_config(root: Path) -> dict[str, Any]:
    config = {
        "schema": "looping-box.action-classes.v1",
        "default_class": DEFAULT_ACTION_CLASSES["default_class"],
        "classes": dict(DEFAULT_ACTION_CLASSES["classes"]),
    }
    config_path = _resolve_under_root(root, "config/action_classes.json")
    if config_path.exists():
        loaded = read_validated(config_path, "action_classes")
        config["default_class"] = loaded.get("default_class", config["default_class"])
        config["classes"] = loaded.get("classes", config["classes"])
    return validate_data(config, "action_classes", str(config_path))
