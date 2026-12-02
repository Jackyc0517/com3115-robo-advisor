"""Configuration and direct transport for public and loopback AI providers."""

import ipaddress
import os
import re
import socket
from dataclasses import dataclass, field, replace
from urllib.parse import urlsplit, urlunsplit

import requests


class InsightError(RuntimeError):
    """An error message suitable for the dashboard."""


DEFAULT_BASES = {
    "deepseek": "https://api.deepseek.com",
    "openai": "https://api.openai.com/v1",
    "anthropic": "https://api.anthropic.com/v1",
}


@dataclass(frozen=True)
class ProviderConfig:
    provider: str
    base_url: str
    protocol: str
    model: str
    api_key: str = field(repr=False)
    allow_loopback: bool = False

    @property
    def supports_keyless(self) -> bool:
        return self.allow_loopback and _loopback_target(urlsplit(self.base_url).hostname) is not None

    def with_model(self, model_id: str):
        return replace(self, model=model_id.strip())


def _loopback_target(host):
    if host == "localhost":
        return "127.0.0.1"
    if not host or "%" in host:
        return None
    try:
        ip = ipaddress.ip_address(host)
    except ValueError:
        return None
    if (ip.version == 4 and ip.is_loopback) or ip == ipaddress.IPv6Address("::1"):
        return str(ip)
    return None


def _public_address(address):
    ip = ipaddress.ip_address(address)
    if not ip.is_global or ip.is_multicast or ip.is_reserved:
        return False
    if ip.version == 6:
        # Transition mechanisms can tunnel to an IPv4 address that is not public.
        if ip.ipv4_mapped or ip.sixtofour or ip.teredo or ip in ipaddress.ip_network("64:ff9b::/96"):
            return False
    return True


def _canonical_base(raw: str, allow_loopback: bool) -> str:
    bad_url = "Enter a public HTTPS API base URL without credentials, a query or a fragment."
    if not raw or len(raw) > 2048 or re.search(r"[\s\\\x00-\x1f\x7f]", raw):
        raise InsightError(bad_url)
    try:
        parts = urlsplit(raw)
        host = (parts.hostname or "").encode("idna").decode("ascii").lower()
        port = parts.port
    except (UnicodeError, ValueError):
        raise InsightError(bad_url) from None
    local = allow_loopback and (parts.hostname or "").isascii() and _loopback_target(host) is not None
    if (parts.scheme != "https" and not (parts.scheme == "http" and local)
            or not host or parts.username is not None or parts.query or parts.fragment):
        raise InsightError(bad_url)
    try:
        literal = ipaddress.ip_address(host)
    except ValueError:
        literal = None
    if literal:
        if not (local or _public_address(host)) or "%" in host:
            raise InsightError(bad_url)
        authority = f"[{host}]" if literal.version == 6 else host
    elif local:  # the literal hostname localhost
        authority = host
    else:
        if ("." not in host or host.endswith((".local", ".localhost", ".internal", ".home.arpa", "."))
                or not all(re.fullmatch(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?", part) for part in host.split("."))):
            raise InsightError(bad_url)
        authority = host
    if port == 0:
        raise InsightError(bad_url)
    if port not in (None, 443 if parts.scheme == "https" else 80):
        authority += f":{port}"
    path = parts.path.rstrip("/")
    if authority == "api.deepseek.com" and path in ("", "/v1"):
        path = ""
    elif not path:
        path = "/v1"
    return urlunsplit((parts.scheme, authority, path, "", ""))


def provider_config(provider="deepseek", *, base_url="", api_key="", protocol="", model="",
                    allow_loopback=False) -> ProviderConfig:
    """Prepare session settings without contacting a provider or resolving its hostname."""
    if provider not in (*DEFAULT_BASES, "custom"):
        raise InsightError("Select a supported provider.")
    mode = protocol.strip() or ("anthropic" if provider == "anthropic" else "openai")
    if mode not in ("openai", "anthropic"):
        raise InsightError("Select OpenAI chat completions or Anthropic messages.")
    allow_loopback = allow_loopback is True
    base = _canonical_base(base_url.strip() or DEFAULT_BASES.get(provider, ""), allow_loopback)
    secret = api_key.strip()
    chosen_model = model.strip()
    if provider == "deepseek" and base == DEFAULT_BASES["deepseek"] and mode == "openai":
        secret = secret or os.environ.get("DEEPSEEK_API_KEY", "").strip()
        chosen_model = chosen_model or os.environ.get("DEEPSEEK_MODEL", "").strip() or "deepseek-flash"
    if secret and (not secret.isascii() or not secret.isprintable() or any(ch.isspace() for ch in secret)):
        raise InsightError("The API key contains invalid characters. Check the provider settings.")
    return ProviderConfig(provider, base, mode, chosen_model, secret, allow_loopback)


class _HostTLSAdapter(requests.adapters.HTTPAdapter):
    """Use the original HTTPS hostname for both SNI and certificate verification."""

    def __init__(self, hostname):
        self.hostname = hostname
        super().__init__()

    def init_poolmanager(self, connections, maxsize, block=False, **kwargs):
        super().init_poolmanager(connections, maxsize, block=block, server_hostname=self.hostname,
                                 assert_hostname=self.hostname, **kwargs)


def _resolve_public(host, port):
    try:
        entries = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
    except OSError:
        raise InsightError("The provider hostname could not be resolved.") from None
    addresses = [entry[4][0] for entry in entries]
    if not addresses or not all(_public_address(address) for address in addresses):
        raise InsightError("The provider hostname must resolve only to public Internet addresses.")
    # Prefer IPv4 on dual-stack hosts so IPv6 availability is not required.
    return next((item for item in addresses if ":" not in item), addresses[0])


def custom_request(method, url, *, allow_loopback=False, **options):
    """Connect only to an explicitly enabled loopback target or a pinned public IP."""
    parts = urlsplit(url)
    address = _loopback_target(parts.hostname) if allow_loopback else None
    if address is None:
        if parts.scheme != "https":
            raise InsightError("Public providers require HTTPS.")
        address = _resolve_public(parts.hostname, parts.port or 443)
    authority = f"[{address}]" if ":" in address else address
    if parts.port:
        authority += f":{parts.port}"
    pinned = urlunsplit((parts.scheme, authority, parts.path, "", ""))
    with requests.Session() as session:
        # A host-resolving proxy or netrc entry would bypass the routing/authentication above.
        session.trust_env = False
        if parts.scheme == "https":
            session.mount("https://", _HostTLSAdapter(parts.hostname))
        options["allow_redirects"] = False
        headers = dict(options.pop("headers"), Host=parts.netloc)
        return session.request(method, pinned, headers=headers, **options)
