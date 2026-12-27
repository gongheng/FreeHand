"""OAuth for MCP servers reached over HTTP: the first call that gets a 401 signs in, and the token is renewed by itself.

A server that wants OAuth answers 401 with `WWW-Authenticate: Bearer resource_metadata="..."`. The call that got it
opens the person's browser (`freehand mcp login NAME` does the same on request; FREEHAND_MCP_AUTOLOGIN=0 leaves it to
that command), and later calls use and renew the tokens without anyone being asked. The sign-in follows the
MCP authorization spec: find the server's authorization server (RFC 9728, then RFC 8414), register a public client
there (RFC 7591) unless config.json gives a client_id, send the person's browser through the authorization code flow
with PKCE (RFC 7636) and a loopback redirect, and keep the tokens in ~/.freehand/mcp-oauth.json (mode 0600).

    "docs": {"url": "https://example.com/mcp",
             "oauth": {"client_id": "...", "client_secret": "${SECRET}", "scope": "mcp"}}

"oauth" is optional: it is only for a server that does not allow registering a client. A server with an
`Authorization` header of its own in config.json never uses this. Standard library only.
"""
from __future__ import annotations

import contextlib
import hashlib
import http.server
import json
import os
import re
import secrets
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
from email.message import Message
from pathlib import Path
from typing import Any, Callable, Iterator

from freehand import __version__
from freehand.runtime import auth, osutil

STORE = "mcp-oauth.json"
SKEW_S = 60.0                                      # renew a token this long before it expires
CLIENT_NAME = "freehand"


class OAuthError(Exception):
    """What went wrong signing in or renewing a token, in words for whoever ran the command."""


# ---- the token file ----------------------------------------------------------------------------------------------- #
def store_path() -> Path:
    return auth.home() / STORE


def _load() -> dict[str, Any]:
    try:
        data = json.loads(store_path().read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}
    return data if isinstance(data, dict) else {}


def _save(data: dict[str, Any]) -> None:
    path = store_path()
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    fd = os.open(tmp, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(json.dumps(data, indent=1) + "\n")
        f.flush()
        os.fsync(f.fileno())
    os.replace(tmp, path)
    os.chmod(path, 0o600)


_held = threading.local()


@contextlib.contextmanager
def _locked() -> Iterator[None]:
    """One process at a time renews or signs in: a rotating refresh token can be used once, and two calls that both
    find no sign-in should open the browser once. The second finds what the first saved."""
    if getattr(_held, "depth", 0):                         # this thread has it: flock on a second descriptor would wait
        yield                                              # for itself
        return
    path = store_path().with_name("mcp-oauth.lock")
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    fd = os.open(path, os.O_RDWR | os.O_CREAT, 0o600)
    try:
        osutil.lock(fd)
        _held.depth = 1
        yield
    finally:
        _held.depth = 0
        os.close(fd)


def _valid_for(saved: dict[str, Any], seconds: float = 0) -> bool:
    """A missing expiry is treated as valid until the server says otherwise."""
    expires = saved.get("expires_at")
    return not isinstance(expires, (int, float)) or expires > time.time() + seconds


def entry(name: str, url: str) -> dict[str, Any] | None:
    """The saved sign-in for this server; none if it was made for another URL (the server was changed)."""
    found = _load().get(name)
    return found if isinstance(found, dict) and found.get("url") == url and found.get("access_token") else None


def forget(name: str) -> bool:
    with _locked():
        data = _load()
        if name not in data:
            return False
        del data[name]
        _save(data)
        return True


# ---- http --------------------------------------------------------------------------------------------------------- #
class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args: Any, **kwargs: Any) -> None:
        return None


_OPENER = urllib.request.build_opener(_NoRedirect)


def _validate_url(url: str) -> None:
    if not isinstance(url, str) or re.search(r"[\x00-\x20\x7f\\#]", url):
        raise OAuthError("invalid OAuth URL")
    try:
        parts = urllib.parse.urlsplit(url)
        port = parts.port
    except ValueError:
        raise OAuthError("invalid OAuth host or port") from None
    if not parts.hostname or parts.username is not None or port == 0:
        raise OAuthError("OAuth URLs require a host without user information and a valid port")
    if parts.scheme == "http" and re.fullmatch(r"(?:127\.0\.0\.1|\[::1\])(?::[0-9]+)?", parts.netloc):
        return
    if parts.scheme != "https":
        raise OAuthError("OAuth requires HTTPS except on 127.0.0.1 or [::1]")


def _fetch(url: str, form: dict[str, str] | None = None, js: dict[str, Any] | None = None,
           headers: dict[str, str] | None = None, timeout: float = 30.0) -> tuple[int, Any, Any]:
    """(status, response headers, parsed JSON or None). An HTTP error status is returned, not raised."""
    _validate_url(url)  # Also covers token endpoints saved by older versions.
    head = {"Accept": "application/json", "User-Agent": f"freehand/{__version__}", **(headers or {})}
    body = None
    if form is not None:
        body, head["Content-Type"] = urllib.parse.urlencode(form).encode(), "application/x-www-form-urlencoded"
    elif js is not None:
        body, head["Content-Type"] = json.dumps(js).encode(), "application/json"
    req = urllib.request.Request(url, data=body, headers=head, method="POST" if body is not None else "GET")
    try:
        with _OPENER.open(req, timeout=timeout) as resp:
            status, hdrs, raw = resp.status, resp.headers, resp.read()
    except urllib.error.HTTPError as exc:
        status, hdrs, raw = exc.code, exc.headers, exc.read()
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise OAuthError(f"could not reach {url} ({getattr(exc, 'reason', exc)})") from None
    try:
        parsed = json.loads(raw.decode("utf-8", "replace"))
    except ValueError:
        parsed = None
    return status, hdrs, parsed


def _problem(what: str, status: int, body: Any) -> OAuthError:
    detail = ""
    if isinstance(body, dict):
        detail = ": " + " - ".join(str(body[k]) for k in ("error", "error_description") if body.get(k))
    return OAuthError(f"{what} answered HTTP {status}{detail}")


# ---- discovery ---------------------------------------------------------------------------------------------------- #
def bearer_challenge(headers: Message) -> str:
    for value in headers.get_all("WWW-Authenticate", []):
        parts: list[str] = []
        for item in urllib.request.parse_http_list(value):
            if parts and not re.match(r"^[\w.-]+\s*=", item):
                break
            if parts or re.match(r"(?i)^bearer(?:\s|$)", item):
                parts.append(item)
        if parts:
            return ", ".join(parts)
    return ""


def challenge(url: str) -> str:
    """The server's `WWW-Authenticate` header, from a request that carries no credentials."""
    ping = {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {
        "protocolVersion": "2025-06-18", "capabilities": {},
        "clientInfo": {"name": "freehand", "version": __version__}}}
    status, hdrs, _ = _fetch(url, js=ping, headers={"Accept": "application/json, text/event-stream"})
    if status != 401:
        raise OAuthError(f"the server answered HTTP {status} without credentials, so it does not ask for a sign-in")
    return bearer_challenge(hdrs)


def _param(header: str, key: str) -> str | None:
    params = header[len("Bearer"):].lstrip()
    for item in urllib.request.parse_http_list(params):
        name, sep, value = item.partition("=")
        if sep and name.strip().lower() == key:
            return value.strip().strip('"')
    return None


def discover(url: str, header: str = "") -> dict[str, Any]:
    """Where to sign in: {"issuer", "authorization_endpoint", "token_endpoint", "registration_endpoint", "scope"}."""
    _validate_url(url)
    parts = urllib.parse.urlparse(url)
    root, path = f"{parts.scheme}://{parts.netloc}", parts.path.rstrip("/")
    resource = [u for u in (_param(header, "resource_metadata"),
                            f"{root}/.well-known/oauth-protected-resource{path}" if path else None,
                            f"{root}/.well-known/oauth-protected-resource") if u]
    issuer, scopes = root, []                                # a server without resource metadata is its own issuer
    for candidate in resource:
        status, _, meta = _fetch(candidate)
        if status == 200 and isinstance(meta, dict) and meta.get("authorization_servers"):
            servers = meta["authorization_servers"]
            if not isinstance(servers, list):
                raise OAuthError("expected a list of OAuth authorization servers")
            issuer = servers[0]
            _validate_url(issuer)
            if "?" in issuer:
                raise OAuthError("the OAuth issuer cannot contain a query")
            scopes = [str(s) for s in meta.get("scopes_supported") or []]
            break
    ip = urllib.parse.urlsplit(issuer)
    iroot, ipath = f"{ip.scheme}://{ip.netloc}", ip.path.rstrip("/")
    urls = [f"{iroot}/.well-known/{kind}{ipath}" for kind in ("oauth-authorization-server", "openid-configuration")]
    urls += [f"{iroot}/.well-known/oauth-authorization-server", f"{iroot}{ipath}/.well-known/openid-configuration"]
    for candidate in dict.fromkeys(urls):
        status, _, meta = _fetch(candidate)
        if status == 200 and isinstance(meta, dict) and meta.get("authorization_endpoint") \
                and meta.get("token_endpoint"):
            if meta.get("issuer") != issuer:
                raise OAuthError("the authorization server metadata does not match the discovered issuer")
            for key in ("authorization_endpoint", "token_endpoint", "registration_endpoint"):
                if key in meta:
                    _validate_url(meta[key])
            methods = meta.get("code_challenge_methods_supported")
            if methods is not None and "S256" not in methods:
                raise OAuthError(f"{issuer} does not support PKCE with S256, which the sign-in needs")
            return {"issuer": issuer, "authorization_endpoint": meta["authorization_endpoint"],
                    "token_endpoint": meta["token_endpoint"],
                    "registration_endpoint": meta.get("registration_endpoint"),
                    "scope": _param(header, "scope") or " ".join(scopes)}
    raise OAuthError(f"found no OAuth server for {url}; looked at {issuer}")


# ---- sign in ------------------------------------------------------------------------------------------------------ #
class _Callback(http.server.BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        query = {k: v[0] for k, v in urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query).items()}
        if urllib.parse.urlparse(self.path).path == "/callback" and ("code" in query or "error" in query):
            self.server.result = query                     # type: ignore[attr-defined]
        self.send_response(200)
        self.send_header("Content-Type", "text/plain; charset=utf-8")
        self.end_headers()
        self.wfile.write(b"Freehand: sign-in finished. You can close this tab.")

    def log_message(self, *args: Any) -> None:
        pass


def login(name: str, spec: dict[str, Any], *, open_browser: bool = True, port: int = 0, timeout: float = 300.0,
          say: Callable[[str], None] = print, header: str | None = None) -> dict[str, Any]:
    """Sign in to the server called *name* and save the tokens. Returns what was saved, without the tokens.
    *header* is the `WWW-Authenticate` the server already sent; without it one is asked for."""
    url = str(spec["url"])
    conf = spec.get("oauth") if isinstance(spec.get("oauth"), dict) else {}
    found = discover(url, challenge(url) if header is None else header)
    scope = str(conf.get("scope") or found["scope"] or "")
    try:
        httpd = http.server.HTTPServer(("127.0.0.1", port), _Callback)
    except OSError as exc:
        raise OAuthError(f"could not listen on 127.0.0.1:{port} for the sign-in ({exc.strerror or exc})") from None
    httpd.result = None                                    # type: ignore[attr-defined]
    redirect = f"http://127.0.0.1:{httpd.server_address[1]}/callback"
    try:
        client_id, secret = str(conf.get("client_id") or ""), expand(conf.get("client_secret") or "")
        if not client_id:
            if not found["registration_endpoint"]:
                raise OAuthError("the server does not allow registering a client; put a client_id under "
                                 f'"oauth" for {name} in config.json')
            status, _, reg = _fetch(found["registration_endpoint"], js={
                "client_name": CLIENT_NAME, "redirect_uris": [redirect], "grant_types": ["authorization_code",
                "refresh_token"], "response_types": ["code"], "token_endpoint_auth_method": "none",
                **({"scope": scope} if scope else {})})
            if status >= 300 or not isinstance(reg, dict) or not reg.get("client_id"):
                raise _problem("the client registration", status, reg)
            client_id, secret = str(reg["client_id"]), str(reg.get("client_secret") or "")
        verifier, state = secrets.token_urlsafe(64), secrets.token_urlsafe(16)
        query = {"response_type": "code", "client_id": client_id, "redirect_uri": redirect, "state": state,
                 "code_challenge": auth.b64url(hashlib.sha256(verifier.encode("ascii")).digest()),
                 "code_challenge_method": "S256", "resource": url, **({"scope": scope} if scope else {})}
        link = found["authorization_endpoint"] + ("&" if "?" in found["authorization_endpoint"] else "?") \
            + urllib.parse.urlencode(query)
        say(f"Sign in to {name} in your browser. If it does not open, visit:\n{link}")
        if open_browser:
            webbrowser.open(link)
        httpd.timeout, deadline = 0.5, time.time() + timeout
        while httpd.result is None and time.time() < deadline:     # type: ignore[attr-defined]
            httpd.handle_request()
        result = httpd.result                              # type: ignore[attr-defined]
    finally:
        httpd.server_close()
    if result is None:
        raise OAuthError(f"no sign-in came back within {timeout:g} seconds")
    if result.get("state") != state:
        raise OAuthError("the sign-in came back with the wrong state; try again")
    if "error" in result:
        why = f"{result['error']} {result.get('error_description', '')}".strip()
        raise OAuthError(f"the server refused the sign-in: {why}")
    form = {"grant_type": "authorization_code", "code": result["code"], "redirect_uri": redirect,
            "client_id": client_id, "code_verifier": verifier, "resource": url}
    if secret:
        form["client_secret"] = secret
    status, _, token = _fetch(found["token_endpoint"], form=form)
    if status >= 300 or not isinstance(token, dict) or not token.get("access_token"):
        raise _problem("the token endpoint", status, token)
    saved = {"url": url, "client_id": client_id, "token_endpoint": found["token_endpoint"], "scope": scope,
             **({"client_secret": secret} if secret and not conf.get("client_secret") else {}), **_tokens(token, {})}
    with _locked():
        data = _load()
        data[name] = saved
        _save(data)
    return {k: saved.get(k) for k in ("url", "scope", "expires_at")} | {"refreshable": bool(saved.get("refresh_token"))}


def _tokens(token: dict[str, Any], old: dict[str, Any]) -> dict[str, Any]:
    """The token fields to keep from a token response; a refresh that returns no new refresh token keeps the old."""
    expires = token.get("expires_in")
    return {"access_token": str(token["access_token"]),
            "refresh_token": str(token.get("refresh_token") or old.get("refresh_token") or "") or None,
            "expires_at": time.time() + float(expires) if isinstance(expires, (int, float)) else None}


def expand(value: Any) -> str:
    return re.sub(r"\$\{([A-Za-z_][A-Za-z0-9_]*)\}", lambda m: os.environ.get(m.group(1), ""), str(value))


# ---- using the token ---------------------------------------------------------------------------------------------- #
def refresh(name: str, url: str, spec: dict[str, Any] | None = None) -> str | None:
    """Trade the refresh token for a new access token and save it. None if there is nothing to refresh with or the
    server refuses (the person must sign in again)."""
    data = _load()
    saved = data.get(name)
    if not isinstance(saved, dict) or saved.get("url") != url or not saved.get("refresh_token"):
        return None
    conf = (spec or {}).get("oauth") if isinstance((spec or {}).get("oauth"), dict) else {}
    secret = expand(conf.get("client_secret") or "") or str(saved.get("client_secret") or "")
    form = {"grant_type": "refresh_token", "refresh_token": saved["refresh_token"], "client_id": saved["client_id"],
            "resource": url, **({"client_secret": secret} if secret else {})}
    try:
        status, _, token = _fetch(saved["token_endpoint"], form=form)
    except OAuthError:
        return None
    if status >= 300 or not isinstance(token, dict) or not token.get("access_token"):
        return None
    data[name] = {**saved, **_tokens(token, saved)}
    _save(data)
    return str(data[name]["access_token"])


def access_token(name: str, url: str, spec: dict[str, Any] | None = None) -> str | None:
    """A bearer token for this server that should still work, renewed first if it is about to expire."""
    saved = entry(name, url)
    if saved is None:
        return None
    if _valid_for(saved, SKEW_S):
        return str(saved["access_token"])
    with _locked():
        saved = entry(name, url)                           # another call may have renewed it while this one waited
        if saved is None:
            return None
        if not _valid_for(saved, SKEW_S):
            token = refresh(name, url, spec)
            if token:
                return token
            # A failed refresh may have taken the rest of the token's lifetime.
            if not _valid_for(saved):
                return None
        return str(saved["access_token"])


def renew(name: str, url: str, spec: dict[str, Any], stale: str | None, header: str,
          say: Callable[[str], None], signin: bool = True) -> str | None:
    """A token to try again with after the server answered 401 to *stale* (None: no token was sent). Another call's
    new token if there is one, else a renewed one, else, when allowed, a new sign-in. None if nothing works."""
    with _locked():
        saved = entry(name, url)
        if saved is not None and saved["access_token"] != stale and _valid_for(saved):
            return str(saved["access_token"])
        token = refresh(name, url, spec)
        if token or not signin:
            return token
        login(name, spec, say=say, header=header)
        saved = entry(name, url)
        return str(saved["access_token"]) if saved else None
