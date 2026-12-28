"""Removes private data from text that leaves the server."""

import ipaddress
import re

_SECRET_NAME = r"[\w-]*(?:password|passwd|secret|token|api[_-]?key|authorization|cookie)[\w-]*"

_RULES = [
    (re.compile(r"://[^\s/:@]+:[^\s@]+@"), "://[hidden]@"),
    (re.compile(r"\beyJ[\w-]+\.[\w-]+\.[\w-]*"), "[token]"),
    (re.compile(r"\b(Bearer|Basic)\s+[^\s\"',;]+", re.IGNORECASE), r"\1 [token]"),
    # name=value, and "name":"value" in JSON
    (re.compile(rf"\b({_SECRET_NAME}(?:=|\"\s*:\s*)\"?)[^\s\"'&,;}}]+", re.IGNORECASE), r"\1[hidden]"),
    # "token: 8f14e45f", but not "token: connection refused"
    (re.compile(rf"\b({_SECRET_NAME}:\s+)(?=[^\s\"',;]*\d)[^\s\"',;]{{8,}}", re.IGNORECASE), r"\1[hidden]"),
    (re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+"), "[email]"),
]
_IPV4 = re.compile(r"(?<![\w.])\d{1,3}(?:\.\d{1,3}){3}(?![\w.]*\w)")
_IPV6 = re.compile(r"(?<![\w:.])[0-9a-f]{0,4}(?::[0-9a-f]{0,4}){2,7}(?![\w:])", re.IGNORECASE)


def _address(match: re.Match) -> str:
    """Addresses inside the server help to find a cause. Those of visitors go."""
    try:
        public = ipaddress.ip_address(match[0]).is_global
    except ValueError:
        return match[0]  # a time or a version
    return "[ip]" if public else match[0]


def redact(text: str) -> str:
    for pattern, replacement in _RULES:
        text = pattern.sub(replacement, text)
    return _IPV6.sub(_address, _IPV4.sub(_address, text))
