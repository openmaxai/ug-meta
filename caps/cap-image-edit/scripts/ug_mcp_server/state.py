"""The sealed `state` a tool hands to its caller to pass back on the next call (docs/design.md 4.6).

The text is `<header>:<body>:<mac>`. Local mode: header `ug1:<kind>:<version>:p`; the server: `ug2:<kind>:<version>:e:<org>:<install>`.
`kind` says what the payload is (one kind may be read by more than one tool), `version` which shape it has, `p` / `e` whether the body
is readable (local mode) or encrypted (the server). `org` and `install` bind a server state to the caller authentication established
(docs/hosting.md 6.1): the organization's UUID and the install name of the request's principal, both empty with authentication off;
they never come from the arguments, the URL or _meta. The MAC (HMAC-SHA256) covers all of it, so a text with anything changed, of
another kind or version, made with another key, or given by another organization or install, is refused, all with the same message.
The same payload gives the same text.

Local mode: the body is the payload's JSON, base64url, not encrypted, and the key is a constant of this file: the numbers are on the
caller's machine anyway, so the MAC only stops a text that was edited or damaged, not someone who reads this code.

Server: encrypt-then-MAC built from HMAC-SHA256 (keystream HMAC(kEncrypt, iv || counter), iv = HMAC(kIv, header || payload)), with three
keys derived from one secret only the server holds. Standard library only; there is no mature pure-Python AEAD we may ship
(docs/design.md 4.6).

Only the entry and the server use this; a module sees the payload, never the text (M1).
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import re

from . import money

LOCAL_FORMAT = "ug1"  # unchanged since v0.3.0: a local state stored on a host still opens after an upgrade (docs/hosting.md 6.1, H33)
SERVER_FORMAT = "ug2"  # ug1 + the organization and install (docs/hosting.md 6.1); ug1:...:e was only ever seen on loopback test servers
_BOUND = re.compile(r"[a-z0-9-]*")  # an organization UUID (canonical) or an install name: no ':' so a header reads only one way
MIN_KEY_BYTES = 32
_LOCAL_KEY = hashlib.sha256(b"ug-mcp local state integrity key, format ug1").digest()
_REFUSED = "state is not one this service returned for this version; pass it exactly as the last call gave it, or leave it out"


class StateError(money.InvalidInput):
    """A state text that is refused: an InvalidInput, so both modes answer INVALID_INPUT."""


def _mac(key: bytes, data: bytes) -> bytes:
    return hmac.new(key, data, hashlib.sha256).digest()


def _b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).decode("ascii").rstrip("=")


def _unb64(text: str) -> bytes:
    data = base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))
    if _b64(data) != text:  # one text per value: unused bits and stray characters are not another way to write it
        raise ValueError("not canonical base64url")
    return data


class _Sealer:
    """seal(kind, version, payload) -> text; open(kind, version, text) -> payload, StateError when refused."""

    form: str

    def __init__(self, mac_key: bytes) -> None:
        self._mac_key = mac_key

    def _header(self, kind: str, version: int, org: str, install: str) -> str:
        raise NotImplementedError

    def _close(self, header: str, plain: bytes) -> bytes:
        return plain

    def _reveal(self, header: str, body: bytes) -> bytes:
        return body

    def seal(self, kind: str, version: int, payload: object, *, org: str = "", install: str = "") -> str:
        header = self._header(kind, version, org, install)
        plain = json.dumps(payload, sort_keys=True, separators=(",", ":"), allow_nan=False).encode("utf-8")
        signed = f"{header}:{_b64(self._close(header, plain))}"
        return f"{signed}:{_b64(_mac(self._mac_key, signed.encode('ascii')))}"

    def open(self, kind: str, version: int, text: object, *, org: str = "", install: str = "") -> object:
        header = self._header(kind, version, org, install)  # this call's binding: a text bound to another one is not this header
        try:
            signed, mac = text.rsplit(":", 1)
            head, body = signed.rsplit(":", 1)
            if head != header or not hmac.compare_digest(_b64(_mac(self._mac_key, signed.encode("ascii"))), mac):
                raise ValueError("refused")
            return json.loads(self._reveal(header, _unb64(body)))
        except (AttributeError, TypeError, ValueError, UnicodeError):
            raise StateError(_REFUSED) from None


class LocalSealer(_Sealer):
    """Local mode: readable, integrity-checked."""

    form = "p"

    def __init__(self) -> None:
        super().__init__(_LOCAL_KEY)

    def _header(self, kind: str, version: int, org: str, install: str) -> str:
        if org or install:
            raise ValueError("a local state has no organization or install")
        return f"{LOCAL_FORMAT}:{kind}:{version}:{self.form}"


class ServerSealer(_Sealer):
    """The server: encrypted and integrity-checked, with a secret of at least 32 bytes that only the server holds."""

    form = "e"

    def __init__(self, secret: bytes) -> None:
        if len(secret) < MIN_KEY_BYTES:
            raise ValueError(f"the state key is at least {MIN_KEY_BYTES} bytes")
        super().__init__(_mac(secret, b"ug state mac"))
        self._encrypt_key = _mac(secret, b"ug state encrypt")
        self._iv_key = _mac(secret, b"ug state iv")

    def _header(self, kind: str, version: int, org: str, install: str) -> str:
        for value in (org, install):
            if not isinstance(value, str) or not _BOUND.fullmatch(value):
                raise ValueError("org and install are a canonical organization UUID and an install name, or empty")
        return f"{SERVER_FORMAT}:{kind}:{version}:{self.form}:{org}:{install}"

    def _stream(self, iv: bytes, data: bytes) -> bytes:
        out = bytearray()
        for n in range(0, len(data), 32):
            block = _mac(self._encrypt_key, iv + (n // 32).to_bytes(8, "big"))
            out += bytes(a ^ b for a, b in zip(data[n : n + 32], block))
        return bytes(out)

    def _close(self, header: str, plain: bytes) -> bytes:
        iv = _mac(self._iv_key, header.encode("ascii") + b"\0" + plain)[:16]
        return iv + self._stream(iv, plain)

    def _reveal(self, header: str, body: bytes) -> bytes:
        return self._stream(body[:16], body[16:])


def open_arguments(sealer: _Sealer, spec: dict | None, args: dict, *, org: str = "", install: str = "") -> dict:
    """The arguments a module sees: its tool's `state` (declared by `_meta` ug/state) opened into the payload, for this caller."""
    if spec is None or "state" not in args:
        return args
    return {**args, "state": sealer.open(spec["kind"], spec["version"], args["state"], org=org, install=install)}


def seal_result(sealer: _Sealer, spec: dict | None, result: object, *, org: str = "", install: str = "") -> object:
    """The result a caller sees: the payload a module returned as `state`, sealed for this caller."""
    if spec is None or not isinstance(result, dict) or "state" not in result:
        return result
    return {**result, "state": sealer.seal(spec["kind"], spec["version"], result["state"], org=org, install=install)}
