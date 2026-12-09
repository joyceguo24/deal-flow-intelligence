"""Fetch a public web page for the research agent.

The fetcher is the only code in the system that opens a connection to an address chosen by
content from outside, so every rule here is a security rule:

- `http` and `https` only, on their default ports; no user name or password in the URL; no
  IP address as the host.
- The host name is resolved first. If any of its addresses is not a public one (private,
  loopback, link-local, carrier NAT, reserved, multicast), the fetch is refused. The
  connection is then made to the address that was checked, not to the name, so a second
  DNS answer cannot redirect it.
- Redirects are followed by hand, at most three, and every hop passes the same checks.
- `GET` only. No cookies, no credentials, nothing of ours in the headers.
- At most 2 MB and 15 seconds in total. HTML, plain text and PDF only.
- An optional allow-list of domains.
"""

import contextlib
import http.client
import ipaddress
import queue
import socket
import ssl
import threading
import time
import zlib
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any, Protocol
from urllib.parse import urljoin, urlsplit

MAX_BYTES = 2 * 1024 * 1024
TIMEOUT_SECONDS = 15.0
MAX_REDIRECTS = 3
MAX_URL_CHARS = 2000
READ_CHUNK = 64 * 1024
DEFAULT_PORTS = {"http": 80, "https": 443}
REDIRECTS = (301, 302, 303, 307, 308)
CONTENT_KINDS = {
    "text/html": "html",
    "application/xhtml+xml": "html",
    "text/plain": "text",
    "application/pdf": "pdf",
}
REQUEST_HEADERS = {
    "User-Agent": "Mozilla/5.0 (compatible; document-fetcher/1.0)",
    "Accept": "text/html, application/xhtml+xml, text/plain, application/pdf",
    "Accept-Encoding": "identity",
    "Connection": "close",
}


class FetchRefused(Exception):
    """The page was not fetched. The message is shown to the model, so it names no address."""


@dataclass(frozen=True)
class Target:
    scheme: str
    host: str
    port: int
    path: str  # path and query, as sent on the request line

    @property
    def url(self) -> str:
        return f"{self.scheme}://{self.host}{self.path}"


@dataclass(frozen=True)
class RawResponse:
    status: int
    headers: dict[str, str]  # lower-cased names
    body: bytes


@dataclass(frozen=True)
class Page:
    url: str  # after redirects
    kind: str  # html | text | pdf
    charset: str | None
    body: bytes


class Transport(Protocol):
    def get(self, target: Target, address: str, deadline: float) -> RawResponse: ...


Resolver = Callable[[str], Sequence[str]]


def parse_domains(value: str) -> tuple[str, ...]:
    """`WEB_ALLOWED_DOMAINS`: names separated by commas or spaces. Empty means any domain."""
    names = (
        part.strip().lower().lstrip("*").strip(".") for part in value.replace(",", " ").split()
    )
    return tuple(sorted({name for name in names if name}))


def _is_ip_literal(host: str) -> bool:
    try:
        ipaddress.ip_address(host.strip("[]"))
    except ValueError:
        return False
    return True


def domain_allowed(host: str, allowed: Sequence[str]) -> bool:
    host = host.lower().rstrip(".")
    return not allowed or any(host == name or host.endswith("." + name) for name in allowed)


def parse_target(url: str, allowed: Sequence[str] = ()) -> Target:
    """Check a URL against the rules that need no network. Raises FetchRefused."""
    if len(url) > MAX_URL_CHARS or any(not 0x21 <= ord(ch) <= 0x7E for ch in url):
        raise FetchRefused("The address is not a valid web address.")
    try:
        parts = urlsplit(url)
        port = parts.port
    except ValueError as exc:
        raise FetchRefused("The address is not a valid web address.") from exc
    scheme = parts.scheme.lower()
    host = (parts.hostname or "").lower().rstrip(".")
    if scheme not in DEFAULT_PORTS or not host:
        raise FetchRefused("Only http and https addresses can be fetched.")
    if parts.username is not None or parts.password is not None:
        raise FetchRefused("Addresses with a user name or password are not fetched.")
    if port not in (None, DEFAULT_PORTS[scheme]):
        raise FetchRefused("Only the standard web ports are fetched.")
    if _is_ip_literal(host) or "." not in host:
        raise FetchRefused("Only public host names are fetched.")
    if not domain_allowed(host, allowed):
        raise FetchRefused("That site is not on the list of allowed domains.")
    path = (parts.path or "/") + (f"?{parts.query}" if parts.query else "")
    return Target(scheme, host, DEFAULT_PORTS[scheme], path)


# Public IPv6 addresses all come from this block. Everything else (loopback, link-local,
# site-local, IPv4-compatible and translated forms) is refused without a case-by-case list.
_GLOBAL_UNICAST_V6 = ipaddress.ip_network("2000::/3")
# Inside that block: ranges that stand for an IPv4 address reached through a tunnel. What
# is behind them is decided by a gateway, not by the address.
_TUNNELLED = (ipaddress.ip_network("2002::/16"), ipaddress.ip_network("2001::/32"))


def is_public_address(address: str) -> bool:
    try:
        ip = ipaddress.ip_address(address)
    except ValueError:
        return False
    if isinstance(ip, ipaddress.IPv6Address):
        if ip.ipv4_mapped is not None:
            ip = ip.ipv4_mapped
        elif (
            ip.scope_id is not None
            or ip not in _GLOBAL_UNICAST_V6
            or any(ip in network for network in _TUNNELLED)
        ):
            return False
    return ip.is_global and not ip.is_multicast


def system_resolver(host: str) -> Sequence[str]:
    try:
        infos = socket.getaddrinfo(host, None, type=socket.SOCK_STREAM)
    except (OSError, UnicodeError) as exc:
        raise FetchRefused("The site's name could not be resolved.") from exc
    return [str(info[4][0]) for info in infos]


def _remaining(deadline: float) -> float:
    left = deadline - time.monotonic()
    if left <= 0:
        raise FetchRefused("The site took too long to answer.")
    return left


def _resolve_within(host: str, resolve: Resolver, deadline: float | None) -> Sequence[str]:
    """The resolver has no time limit of its own, so it runs in a thread we stop waiting
    for. A daemon thread: one that is still stuck in a lookup never delays a shutdown."""
    if deadline is None:
        return resolve(host)
    answer: queue.Queue[tuple[bool, Any]] = queue.Queue(maxsize=1)

    def work() -> None:
        try:
            answer.put((True, resolve(host)))
        except Exception as exc:  # handed to the caller below
            answer.put((False, exc))

    threading.Thread(target=work, name="web-resolve", daemon=True).start()
    try:
        ok, value = answer.get(timeout=_remaining(deadline))
    except queue.Empty as exc:
        raise FetchRefused("The site's name took too long to resolve.") from exc
    if not ok:
        raise value
    resolved: Sequence[str] = value
    return resolved


def checked_address(host: str, resolve: Resolver, deadline: float | None = None) -> str:
    """One address to connect to, after checking every address the name resolves to."""
    addresses = list(dict.fromkeys(_resolve_within(host, resolve, deadline)))
    if not addresses:
        raise FetchRefused("The site's name could not be resolved.")
    if not all(is_public_address(address) for address in addresses):
        raise FetchRefused("That site is not on the public internet.")
    # An IPv4 address first when there is one: many container networks have no IPv6 route.
    return next((address for address in addresses if ":" not in address), addresses[0])


def _shut(raw: socket.socket) -> None:
    with contextlib.suppress(OSError):  # already closed
        # The plain shutdown, also for a TLS socket: it wakes a blocked read without
        # starting a TLS closing exchange that the other side could stall.
        socket.socket.shutdown(raw, socket.SHUT_RDWR)


class _PinnedHTTPSConnection(http.client.HTTPSConnection):
    """Connects to a fixed address while checking the certificate against the host name."""

    def __init__(self, host: str, address: str, timeout: float) -> None:
        self._tls = ssl.create_default_context()
        super().__init__(host, timeout=timeout, context=self._tls)
        self._address = address
        self.raw: socket.socket | None = None
        self.cut = False  # set by the deadline timer

    def connect(self) -> None:
        plain = socket.create_connection((self._address, self.port), self.timeout)
        # Wrapping takes the descriptor away from `plain`, so the deadline timer must hold
        # the wrapped socket. The handshake is done afterwards, where the timer can cut it.
        wrapped = self._tls.wrap_socket(
            plain, server_hostname=self.host, do_handshake_on_connect=False
        )
        self.raw = self.sock = wrapped
        if self.cut:  # the deadline passed while the connection was being made
            _shut(wrapped)
        wrapped.do_handshake()


class _PinnedHTTPConnection(http.client.HTTPConnection):
    def __init__(self, host: str, address: str, timeout: float) -> None:
        super().__init__(host, timeout=timeout)
        self._address = address
        self.raw: socket.socket | None = None
        self.cut = False  # set by the deadline timer

    def connect(self) -> None:
        self.raw = socket.create_connection((self._address, self.port), self.timeout)
        self.sock = self.raw
        if self.cut:
            _shut(self.raw)


_Connection = _PinnedHTTPConnection | _PinnedHTTPSConnection


def _read_limited(response: http.client.HTTPResponse, deadline: float) -> bytes:
    declared = response.getheader("Content-Length")
    if declared and declared.isdigit() and int(declared) > MAX_BYTES:
        raise FetchRefused("The page is too large.")
    chunks: list[bytes] = []
    size = 0
    while True:
        _remaining(deadline)
        # read1 returns what one read of the socket gives, so the deadline is checked
        # between reads however slowly the bytes arrive.
        chunk = response.read1(READ_CHUNK)
        if not chunk:
            # An end of stream at the deadline is the timer's cut, not a complete page.
            _remaining(deadline)
            return b"".join(chunks)
        size += len(chunk)
        if size > MAX_BYTES:
            raise FetchRefused("The page is too large.")
        chunks.append(chunk)


def _cut(connection: _Connection) -> None:
    """Called by the deadline timer: wake whatever read is blocked on this connection. If
    the socket does not exist yet, `connect` sees the mark and shuts it as soon as it does."""
    connection.cut = True
    raw = connection.raw
    if raw is not None:
        _shut(raw)


class SocketTransport:
    """The real transport: one request on one connection to the checked address.

    A socket timeout bounds one read, not the whole exchange: a server that sends a byte
    every few seconds would never trip it. So a timer cuts the connection at the deadline,
    whatever the connection is doing (connecting, the TLS handshake, headers or body).
    """

    def __init__(self, port_override: int | None = None) -> None:
        self._port_override = port_override  # tests only: a local server on another port

    def get(self, target: Target, address: str, deadline: float) -> RawResponse:
        timeout = _remaining(deadline)
        connection: _Connection = (
            _PinnedHTTPSConnection(target.host, address, timeout)
            if target.scheme == "https"
            else _PinnedHTTPConnection(target.host, address, timeout)
        )
        if self._port_override is not None:
            connection.port = self._port_override
        timer = threading.Timer(timeout, _cut, args=(connection,))
        timer.daemon = True
        timer.start()
        try:
            return self._exchange(connection, target, deadline)
        except FetchRefused:
            raise
        except ssl.SSLCertVerificationError as exc:
            raise FetchRefused("The site's certificate could not be verified.") from exc
        except (OSError, http.client.HTTPException, UnicodeError) as exc:
            if time.monotonic() >= deadline:
                raise FetchRefused("The site took too long to answer.") from exc
            raise FetchRefused("The site could not be reached.") from exc
        finally:
            timer.cancel()
            connection.close()

    @staticmethod
    def _exchange(connection: _Connection, target: Target, deadline: float) -> RawResponse:
        connection.request("GET", target.path, headers=REQUEST_HEADERS)
        response = connection.getresponse()
        headers = {name.lower(): value for name, value in response.getheaders()}
        body = b"" if response.status in REDIRECTS else _read_limited(response, deadline)
        return RawResponse(response.status, headers, body)


def _decoded(response: RawResponse) -> bytes:
    """We ask for no compression. A server that compresses anyway is unpacked, bounded."""
    encoding = response.headers.get("content-encoding", "identity").strip().lower()
    if encoding in ("", "identity"):
        return response.body
    if encoding not in ("gzip", "x-gzip", "deflate"):
        raise FetchRefused("The page uses a compression that is not supported.")
    try:
        unpacker = zlib.decompressobj(zlib.MAX_WBITS | 32)
        data = unpacker.decompress(response.body, MAX_BYTES + 1)
    except zlib.error as exc:
        raise FetchRefused("The page could not be read.") from exc
    if len(data) > MAX_BYTES:
        raise FetchRefused("The page is too large.")
    return data


def _content(response: RawResponse) -> tuple[str, str | None]:
    declared = response.headers.get("content-type", "")
    media, _, parameters = declared.partition(";")
    kind = CONTENT_KINDS.get(media.strip().lower())
    if kind is None:
        raise FetchRefused("Only web pages, plain text and PDF files are fetched.")
    charset = None
    for parameter in parameters.split(";"):
        name, _, value = parameter.partition("=")
        if name.strip().lower() == "charset" and value.strip():
            charset = value.strip().strip("\"'")
    return kind, charset


def fetch(
    url: str,
    *,
    allowed_domains: Sequence[str] = (),
    resolve: Resolver = system_resolver,
    transport: Transport | None = None,
    timeout: float = TIMEOUT_SECONDS,
) -> Page:
    """Fetch one page under the rules at the top of this module. Raises FetchRefused."""
    transport = transport or SocketTransport()
    deadline = time.monotonic() + timeout
    target = parse_target(url, allowed_domains)
    for _ in range(MAX_REDIRECTS + 1):
        address = checked_address(target.host, resolve, deadline)
        response = transport.get(target, address, deadline)
        if response.status in REDIRECTS:
            location = response.headers.get("location")
            if not location:
                raise FetchRefused("The site sent a redirect with no address.")
            target = parse_target(urljoin(target.url, location), allowed_domains)
            continue
        if response.status != 200:
            raise FetchRefused(f"The site answered with status {response.status}.")
        kind, charset = _content(response)
        return Page(url=target.url, kind=kind, charset=charset, body=_decoded(response))
    raise FetchRefused("The site redirected too many times.")
