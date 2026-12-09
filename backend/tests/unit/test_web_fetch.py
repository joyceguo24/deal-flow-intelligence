"""The page fetcher's safety rules. No test here leaves the machine:
name resolution and the transport are stand-ins, except for a server on the loopback
interface that the real transport is pointed at directly."""

import gzip
import threading
import time
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from app.research import web_fetch
from app.research.web_fetch import (
    FetchRefused,
    RawResponse,
    SocketTransport,
    Target,
    checked_address,
    fetch,
    is_public_address,
    parse_domains,
    parse_target,
)

PUBLIC = "8.8.8.8"
HTML = {"content-type": "text/html; charset=utf-8"}


class Web:
    """A scripted transport: one response per URL, and a record of what was asked."""

    def __init__(self, responses):
        self.responses = responses
        self.calls = []

    def get(self, target: Target, address: str, deadline: float) -> RawResponse:
        self.calls.append((target.url, address))
        return self.responses[target.url]


def resolver(table=None):
    table = table or {}
    return lambda host: table.get(host, [PUBLIC])


@pytest.mark.parametrize(
    "url",
    [
        "ftp://files.example.test/a",
        "file:///etc/passwd",
        "javascript:alert(1)",
        "//news.example.test/a",
        "https://user:secret@news.example.test/a",
        "https://news.example.test:8443/a",
        "http://news.example.test:22/",
        "http://127.0.0.1/",
        "http://[::1]/",
        "http://169.254.169.254/latest/meta-data/",
        "http://2130706433/",
        "http://localhost/",
        "http://db/",
        "https://news.example.test/a b",
        "https://news.example.test/\r\nHost: other",
        "https://news.example.test/" + "a" * 2100,
        "https://[bad/",
    ],
)
def test_addresses_that_are_never_fetched(url):
    with pytest.raises(FetchRefused):
        parse_target(url)


def test_a_plain_address_is_accepted_and_normalized():
    target = parse_target("HTTPS://News.Example.TEST./story?id=7#top")

    assert target == Target("https", "news.example.test", 443, "/story?id=7")
    assert parse_target("http://news.example.test").path == "/"


def test_the_allow_list_matches_a_domain_and_its_subdomains_only():
    allowed = parse_domains(" Example.test, *.courts.example.org  ,, ")

    assert allowed == ("courts.example.org", "example.test")
    assert parse_target("https://www.example.test/a", allowed).host == "www.example.test"
    assert parse_target("https://courts.example.org/a", allowed)
    for url in ("https://badexample.test/a", "https://example.test.evil.example/a"):
        with pytest.raises(FetchRefused, match="allowed domains"):
            parse_target(url, allowed)


@pytest.mark.parametrize(
    "address",
    [
        "10.1.2.3",
        "172.16.0.9",
        "192.168.1.1",
        "127.0.0.1",
        "169.254.169.254",
        "100.64.0.1",
        "0.0.0.0",
        "224.0.0.1",
        "::1",
        "fe80::1",
        "fc00::1",
        "::ffff:10.0.0.1",
        "::ffff:127.0.0.1",
        "64:ff9b::a00:1",  # NAT64 for 10.0.0.1
        "64:ff9b:1::7f00:1",
        "2002:a00:1::1",  # 6to4 for 10.0.0.1
        "2001:0:4136:e378:8000:63bf:3fff:fdd2",  # Teredo
        "fe80::1%eth0",
        "2001:db8::1",  # documentation range
        "192.0.2.10",
        "198.18.0.1",
        "240.0.0.1",
        "255.255.255.255",
        "not-an-address",
    ],
)
def test_addresses_that_are_not_public(address):
    assert is_public_address(address) is False


def test_public_addresses():
    assert is_public_address(PUBLIC) and is_public_address("2001:4860:4860::8888")
    assert is_public_address("::ffff:8.8.8.8")


def test_a_name_with_any_private_address_is_refused():
    assert checked_address("a.example.test", lambda host: [PUBLIC, PUBLIC]) == PUBLIC
    with pytest.raises(FetchRefused, match="public internet"):
        checked_address("a.example.test", lambda host: [PUBLIC, "10.0.0.8"])
    with pytest.raises(FetchRefused, match="resolved"):
        checked_address("a.example.test", lambda host: [])


def test_a_page_is_fetched_from_the_address_that_was_checked():
    web = Web({"https://news.example.test/a": RawResponse(200, HTML, b"<p>Hello</p>")})

    page = fetch("https://news.example.test/a", resolve=resolver(), transport=web)

    assert (page.url, page.kind, page.charset, page.body) == (
        "https://news.example.test/a",
        "html",
        "utf-8",
        b"<p>Hello</p>",
    )
    assert web.calls == [("https://news.example.test/a", PUBLIC)]


def test_a_redirect_to_an_inside_address_is_refused():
    web = Web(
        {
            "https://news.example.test/a": RawResponse(
                302, {"location": "http://intranet.example.test/secret"}, b""
            ),
            "http://intranet.example.test/secret": RawResponse(200, HTML, b"secret"),
        }
    )
    resolve = resolver({"intranet.example.test": ["10.0.0.7"]})

    with pytest.raises(FetchRefused, match="public internet"):
        fetch("https://news.example.test/a", resolve=resolve, transport=web)

    assert [url for url, _ in web.calls] == ["https://news.example.test/a"]


@pytest.mark.parametrize(
    "location",
    ["http://169.254.169.254/latest/", "file:///etc/passwd", "https://news.example.test:9000/"],
)
def test_a_redirect_to_an_address_that_breaks_the_rules_is_refused(location):
    web = Web({"https://news.example.test/a": RawResponse(301, {"location": location}, b"")})

    with pytest.raises(FetchRefused):
        fetch("https://news.example.test/a", resolve=resolver(), transport=web)


def test_a_redirect_off_the_allow_list_is_refused():
    web = Web(
        {
            "https://news.example.test/a": RawResponse(
                302, {"location": "https://elsewhere.example.org/a"}, b""
            )
        }
    )

    with pytest.raises(FetchRefused, match="allowed domains"):
        fetch(
            "https://news.example.test/a",
            allowed_domains=("example.test",),
            resolve=resolver(),
            transport=web,
        )


def test_relative_redirects_are_followed_up_to_three_times():
    def hop(n):
        return RawResponse(302, {"location": f"/hop{n}"}, b"")

    base = "https://news.example.test"
    pages = {f"{base}/hop{n}": hop(n + 1) for n in range(1, 5)}
    three = {**pages, f"{base}/a": hop(1), f"{base}/hop3": RawResponse(200, HTML, b"end")}
    four = {**pages, f"{base}/a": hop(1)}

    assert fetch(f"{base}/a", resolve=resolver(), transport=Web(three)).url == f"{base}/hop3"
    with pytest.raises(FetchRefused, match="too many"):
        fetch(f"{base}/a", resolve=resolver(), transport=Web(four))
    with pytest.raises(FetchRefused, match="no address"):
        fetch(
            f"{base}/a", resolve=resolver(), transport=Web({f"{base}/a": RawResponse(302, {}, b"")})
        )


@pytest.mark.parametrize(
    ("response", "message"),
    [
        (RawResponse(404, HTML, b""), "status 404"),
        (RawResponse(200, {"content-type": "image/png"}, b"x"), "Only web pages"),
        (RawResponse(200, {}, b"x"), "Only web pages"),
        (RawResponse(200, {**HTML, "content-encoding": "br"}, b"x"), "compression"),
        (RawResponse(200, {**HTML, "content-encoding": "gzip"}, b"not gzip"), "could not be read"),
    ],
)
def test_responses_that_are_not_used(response, message):
    web = Web({"https://news.example.test/a": response})

    with pytest.raises(FetchRefused, match=message):
        fetch("https://news.example.test/a", resolve=resolver(), transport=web)


def test_a_compressed_page_is_unpacked_within_the_size_limit():
    small = RawResponse(200, {**HTML, "content-encoding": "gzip"}, gzip.compress(b"<p>Hi</p>"))
    bomb = RawResponse(
        200,
        {"content-type": "text/plain", "content-encoding": "gzip"},
        gzip.compress(b"0" * (web_fetch.MAX_BYTES + 10)),
    )
    url = "https://news.example.test/a"

    assert fetch(url, resolve=resolver(), transport=Web({url: small})).body == b"<p>Hi</p>"
    with pytest.raises(FetchRefused, match="too large"):
        fetch(url, resolve=resolver(), transport=Web({url: bomb}))


# --- the real transport, against a server on the loopback interface -------------------------


class _Handler(BaseHTTPRequestHandler):
    seen: list[dict[str, str]] = []

    def do_GET(self):
        type(self).seen.append({k.lower(): v for k, v in self.headers.items()})
        if self.path == "/page":
            self._send(200, b"<p>Served</p>", {"Content-Type": "text/html"})
        elif self.path == "/moved":
            self._send(302, b"ignored", {"Location": "/page"})
        elif self.path == "/huge-declared":
            self.send_response(200)
            self.send_header("Content-Type", "text/plain")
            self.send_header("Content-Length", str(web_fetch.MAX_BYTES + 1))
            self.end_headers()
        elif self.path == "/huge-undeclared":
            self.send_response(200)
            self.send_header("Content-Type", "text/plain")
            self.end_headers()
            try:
                for _ in range(40):
                    self.wfile.write(b"0" * (web_fetch.READ_CHUNK * 2))
            except OSError:
                pass  # the client hung up, as it should
        elif self.path == "/slow":
            time.sleep(1.0)
            self._send(200, b"late", {"Content-Type": "text/plain"})
        elif self.path in ("/drip-body", "/drip-headers"):
            self._drip(headers_first=self.path == "/drip-body")

    def _drip(self, headers_first):
        """A byte every 50 ms, for ever: each read succeeds, so no read ever times out."""
        try:
            if headers_first:
                self.send_response(200)
                self.send_header("Content-Type", "text/plain")
                self.end_headers()
            else:
                self.wfile.write(b"HTTP/1.0 200 OK\r\nX-Slow: ")
            for _ in range(200):
                self.wfile.write(b"0")
                self.wfile.flush()
                time.sleep(0.05)
        except OSError:
            pass  # the client hung up, as it should

    def _send(self, status, body, headers):
        self.send_response(status)
        for name, value in headers.items():
            self.send_header(name, value)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


@pytest.fixture
def local():
    _Handler.seen = []
    server = HTTPServer(("127.0.0.1", 0), _Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield SocketTransport(port_override=server.server_address[1])
    server.shutdown()
    server.server_close()


def _get(transport, path, seconds=5.0):
    target = Target("http", "news.example.test", 80, path)
    return transport.get(target, "127.0.0.1", time.monotonic() + seconds)


def test_the_request_carries_the_host_name_and_nothing_of_ours(local):
    response = _get(local, "/page")

    sent = _Handler.seen[0]
    assert (response.status, response.body) == (200, b"<p>Served</p>")
    assert sent["host"].split(":")[0] == "news.example.test"
    assert sent["accept-encoding"] == "identity"
    assert "cookie" not in sent and "authorization" not in sent and "referer" not in sent
    assert "vc" not in sent["user-agent"].lower()


def test_a_redirect_is_reported_and_not_followed_by_the_transport(local):
    response = _get(local, "/moved")

    assert (response.status, response.headers["location"], response.body) == (302, "/page", b"")
    assert len(_Handler.seen) == 1


@pytest.mark.parametrize("path", ["/huge-declared", "/huge-undeclared"])
def test_a_page_over_the_size_limit_is_dropped(local, path):
    with pytest.raises(FetchRefused, match="too large"):
        _get(local, path)


def test_a_slow_site_is_given_up_on(local):
    started = time.monotonic()

    with pytest.raises(FetchRefused):
        _get(local, "/slow", seconds=0.2)

    assert time.monotonic() - started < 0.9


@pytest.mark.parametrize("path", ["/drip-body", "/drip-headers"])
def test_a_site_that_drips_bytes_is_cut_off_at_the_deadline(local, path):
    started = time.monotonic()

    with pytest.raises(FetchRefused, match="too long"):
        _get(local, path, seconds=0.3)

    assert time.monotonic() - started < 1.5


def test_a_site_that_is_down_is_a_refusal_not_a_crash():
    closed = SocketTransport(port_override=1)

    with pytest.raises(FetchRefused, match="could not be reached"):
        _get(closed, "/page", seconds=2.0)


# --- https: the deadline must hold through the handshake and under TLS ------------------------


def _self_signed(tmp_path):
    """A certificate for news.example.test, made for this test run only."""
    from datetime import UTC, datetime, timedelta

    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import NameOID

    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "news.example.test")])
    now = datetime.now(UTC)
    certificate = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(minutes=5))
        .not_valid_after(now + timedelta(hours=1))
        .add_extension(
            x509.SubjectAlternativeName([x509.DNSName("news.example.test")]), critical=False
        )
        .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
        .sign(key, hashes.SHA256())
    )
    cert_file, key_file = tmp_path / "cert.pem", tmp_path / "key.pem"
    cert_file.write_bytes(certificate.public_bytes(serialization.Encoding.PEM))
    key_file.write_bytes(
        key.private_bytes(
            serialization.Encoding.PEM,
            serialization.PrivateFormat.PKCS8,
            serialization.NoEncryption(),
        )
    )
    return cert_file, key_file


@pytest.fixture
def secure(tmp_path, monkeypatch):
    """The real transport pointed at a TLS server on loopback, trusting only its certificate."""
    import ssl

    cert_file, key_file = _self_signed(tmp_path)
    server_side = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    server_side.load_cert_chain(cert_file, key_file)
    server = HTTPServer(("127.0.0.1", 0), _Handler)
    server.socket = server_side.wrap_socket(server.socket, server_side=True)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    make_context = ssl.create_default_context  # the real one, before it is replaced
    monkeypatch.setattr(
        web_fetch.ssl, "create_default_context", lambda: make_context(cafile=str(cert_file))
    )
    yield SocketTransport(port_override=server.server_address[1])
    server.shutdown()
    server.server_close()


def _get_secure(transport, path, seconds=5.0, host="news.example.test"):
    return transport.get(Target("https", host, 443, path), "127.0.0.1", time.monotonic() + seconds)


def test_a_page_is_read_over_tls_with_the_certificate_checked_against_the_name(secure):
    assert _get_secure(secure, "/page").status == 200

    with pytest.raises(FetchRefused, match="certificate"):
        _get_secure(secure, "/page", host="other.example.test")


@pytest.mark.parametrize("path", ["/drip-body", "/drip-headers"])
def test_a_tls_site_that_drips_bytes_is_cut_off_at_the_deadline(secure, path):
    started = time.monotonic()

    with pytest.raises(FetchRefused, match="too long"):
        _get_secure(secure, path, seconds=0.4)

    assert time.monotonic() - started < 1.5


def test_a_tls_handshake_that_never_completes_is_cut_off_at_the_deadline():
    """A server that accepts the connection and then says nothing."""
    import socket

    listener = socket.create_server(("127.0.0.1", 0))
    transport = SocketTransport(port_override=listener.getsockname()[1])
    started = time.monotonic()
    try:
        with pytest.raises(FetchRefused, match="too long"):
            _get_secure(transport, "/page", seconds=0.3)
    finally:
        listener.close()

    assert time.monotonic() - started < 1.5


# --- more address forms, names that resolve slowly, and paths that are not plain ASCII ---------


@pytest.mark.parametrize(
    "address",
    ["::7f00:1", "::a9fe:a9fe", "::ffff:0:a9fe:a9fe", "fec0::1", "fc00::1", "ff02::1", "::"],
)
def test_ipv6_addresses_outside_the_public_block_are_refused(address):
    assert not is_public_address(address)


def test_a_name_that_resolves_too_slowly_is_given_up_on():
    def slow(host):
        time.sleep(2.0)
        return [PUBLIC]

    started = time.monotonic()
    with pytest.raises(FetchRefused, match="too long"):
        fetch("https://news.example.test/a", resolve=slow, transport=Web({}), timeout=0.2)

    assert time.monotonic() - started < 1.0


@pytest.mark.parametrize("url", ["https://news.example.test/café", "https://néws.example.test/"])
def test_an_address_that_is_not_plain_ascii_is_refused(url):
    with pytest.raises(FetchRefused):
        parse_target(url)


def test_an_ipv4_address_is_preferred_when_a_name_has_both():
    v6 = "2001:4860:4860::8888"
    both = resolver({"news.example.test": [v6, PUBLIC]})

    assert checked_address("news.example.test", both) == PUBLIC
    assert checked_address("v6.example.test", resolver({"v6.example.test": [v6]})) == v6
