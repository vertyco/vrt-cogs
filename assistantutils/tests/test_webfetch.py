"""fetch_url: only public web addresses. No test looks up a real name or leaves this machine."""

import asyncio
import gzip
import json
import socket
import threading
from asyncio import selector_events
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock

import discord
import pytest
from aiohttp import web

from assistantutils.common import webfetch
from assistantutils.common.functions import Functions
from assistantutils.common.webfetch import FetchRefused, fetch_public_url, is_public_address

PUBLIC_V4 = "93.184.215.14"
PUBLIC_V6 = "2606:4700:3030::6815:542f"

NOT_PUBLIC = [
    "10.0.0.1",
    "172.16.0.1",
    "192.168.0.1",
    "127.0.0.1",
    "169.254.169.254",
    "100.64.0.1",
    "0.0.0.0",
    "192.0.2.1",
    "198.18.0.1",
    "224.0.0.1",
    "240.0.0.1",
    "255.255.255.255",
    "::",
    "::1",
    "fe80::1",
    "fe80::1%eth0",
    "fc00::1",
    "fd12:3456::1",
    "ff02::1",
    "2001:db8::1",
    "::ffff:10.0.0.1",
    f"::ffff:{PUBLIC_V4}",
    "::10.0.0.1",
    "64:ff9b::a00:1",
    "2002:a00:1::1",
    "2001:0:a00:1::1",
]


@pytest.fixture(autouse=True)
def only_this_machine(monkeypatch: pytest.MonkeyPatch) -> None:
    """Fails a test that tries to connect anywhere but its own server, also when the code under test is broken."""
    real = selector_events.BaseSelectorEventLoop.sock_connect

    async def sock_connect(loop, sock, address):
        assert address[0] == "127.0.0.1" and address[1] == handler_state.get("port"), f"connects to {address}"
        return await real(loop, sock, address)

    handler_state.clear()
    monkeypatch.setattr(selector_events.BaseSelectorEventLoop, "sock_connect", sock_connect)


class Names:
    """Stands in for DNS. Each name has a list of answers; the last one repeats."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch, **names: list[list[str]]):
        self.names = {name.replace("_", "."): answers for name, answers in names.items()}
        self.lookups: list[str] = []
        monkeypatch.setattr(asyncio.BaseEventLoop, "getaddrinfo", self.getaddrinfo_method())

    def getaddrinfo_method(self):
        names = self

        async def getaddrinfo(loop, host, port, *, family=0, type=0, proto=0, flags=0):
            if host == "127.0.0.1":  # The test server's own numeric address
                return [(socket.AF_INET, type, 6, "", (host, port))]
            names.lookups.append(host)
            answers = names.names[host]
            answer = answers.pop(0) if len(answers) > 1 else answers[0]
            return [
                (socket.AF_INET6, type, 6, "", (ip, port, 0, 0))
                if ":" in ip
                else (socket.AF_INET, type, 6, "", (ip, port))
                for ip in answer
            ]

        return getaddrinfo


class ServerPorts:
    """The real ports plus the test server's own."""

    def __contains__(self, port: int) -> bool:
        return port in (80, 443, handler_state.get("port"))


@pytest.fixture
def local_is_public(monkeypatch: pytest.MonkeyPatch) -> None:
    """Lets the test server on 127.0.0.1 count as public. Every other address and port keeps the real rule."""
    real = webfetch.is_public_address
    monkeypatch.setattr(webfetch, "WEB_PORTS", ServerPorts())
    monkeypatch.setattr(webfetch, "is_public_address", lambda value: value == "127.0.0.1" or real(value))


def serve(handler, url: str, method: str = "GET", headers: dict | None = None, body: str = "", fetch=fetch_public_url):
    """Run one fetch against a local server. {port} in the url is the server's port."""

    async def run():
        app = web.Application()
        app.router.add_route("*", "/{tail:.*}", handler)
        runner = web.AppRunner(app)
        await runner.setup()
        site = web.TCPSite(runner, "127.0.0.1", 0)
        await site.start()
        port = runner.addresses[0][1]
        handler_state["port"] = port
        try:
            return await fetch(url.format(port=port), method, headers or {}, body)
        finally:
            await runner.cleanup()

    return asyncio.run(run())


handler_state: dict = {}


async def hello(request: web.Request) -> web.Response:
    return web.Response(text="hello")


# ---------------------------------------------------------------- addresses


@pytest.mark.parametrize("address", NOT_PUBLIC)
def test_address_is_not_public(address: str) -> None:
    assert not is_public_address(address)


@pytest.mark.parametrize("address", [PUBLIC_V4, "1.1.1.1", "104.21.84.47", PUBLIC_V6])
def test_address_is_public(address: str) -> None:
    assert is_public_address(address)


@pytest.mark.parametrize("url", ["file:///etc/hostname", "ftp://site.test/a", "gopher://site.test", "site.test/a", ""])
def test_other_schemes_are_refused(url: str) -> None:
    with pytest.raises(FetchRefused, match="http and https"):
        asyncio.run(fetch_public_url(url, "GET", {}))


@pytest.mark.parametrize("address", [i for i in NOT_PUBLIC if "%" not in i])
def test_literal_address_is_refused(monkeypatch: pytest.MonkeyPatch, address: str) -> None:
    names = Names(monkeypatch)
    host = f"[{address}]" if ":" in address else address
    with pytest.raises(FetchRefused):
        asyncio.run(fetch_public_url(f"http://{host}/", "GET", {}))
    assert names.lookups == []


@pytest.mark.parametrize("host", ["127.1", "2130706433", "010.0.0.1"])
def test_shorthand_address_is_refused(monkeypatch: pytest.MonkeyPatch, host: str) -> None:
    names = Names(monkeypatch)
    with pytest.raises(FetchRefused):
        asyncio.run(fetch_public_url(f"http://{host}/", "GET", {}))
    assert names.lookups == []


@pytest.mark.parametrize("host", ["site.test", PUBLIC_V4, f"[{PUBLIC_V6}]"])
@pytest.mark.parametrize("port", [22, 8080, 8443])
def test_other_ports_are_refused(monkeypatch: pytest.MonkeyPatch, host: str, port: int) -> None:
    names = Names(monkeypatch, site_test=[[PUBLIC_V4]])
    for scheme in ("http", "https"):
        with pytest.raises(FetchRefused, match="standard ports"):
            asyncio.run(fetch_public_url(f"{scheme}://{host}:{port}/", "GET", {}))
    assert names.lookups == []


@pytest.mark.parametrize("url", ["http://site.test/", "https://site.test/", "http://site.test:80/", "http://site.test:443"])
def test_standard_ports_pass(url: str) -> None:
    webfetch.check_url(webfetch.URL(url))


# ---------------------------------------------------------------- names


@pytest.mark.parametrize(
    "answer",
    [["10.0.0.1"], [PUBLIC_V4, "10.0.0.1"], [PUBLIC_V4, "::1"], ["::ffff:10.0.0.1"], [PUBLIC_V6, "fd00::1"], []],
)
def test_name_is_refused_when_any_address_is_not_public(monkeypatch: pytest.MonkeyPatch, answer: list[str]) -> None:
    names = Names(monkeypatch, site_test=[answer])
    with pytest.raises(FetchRefused, match="Only public web addresses"):
        asyncio.run(fetch_public_url("http://site.test/", "GET", {}))
    assert names.lookups == ["site.test"]


def test_resolver_returns_the_checked_addresses(monkeypatch: pytest.MonkeyPatch) -> None:
    Names(monkeypatch, site_test=[[PUBLIC_V4, PUBLIC_V6]])
    hosts = asyncio.run(webfetch.PublicResolver().resolve("site.test", 443))
    assert [(i["host"], i["port"]) for i in hosts] == [(PUBLIC_V4, 443), (PUBLIC_V6, 443)]
    assert all(i["flags"] & socket.AI_NUMERICHOST for i in hosts)


def test_name_is_looked_up_once(monkeypatch: pytest.MonkeyPatch, local_is_public: None) -> None:
    names = Names(monkeypatch, site_test=[["127.0.0.1"], ["10.0.0.1"]])
    result = serve(hello, "http://site.test:{port}/")
    assert result.text == "hello"
    assert names.lookups == ["site.test"]


# ---------------------------------------------------------------- redirects


def redirect_to(location: str, status: int = 302):
    seen: list[web.Request] = []

    async def handler(request: web.Request) -> web.Response:
        seen.append(request)
        if request.path == "/start":
            return web.Response(status=status, headers={"Location": location.format(port=handler_state["port"])})
        return web.Response(text=f"{request.method} {request.host.split(':')[0]}")

    handler.seen = seen
    return handler


def test_redirect_to_a_public_name_is_followed(monkeypatch: pytest.MonkeyPatch, local_is_public: None) -> None:
    names = Names(monkeypatch, old_test=[["127.0.0.1"]], new_test=[["127.0.0.1"]])
    result = serve(redirect_to("http://new.test:{port}/page"), "http://old.test:{port}/start")
    assert result.text == "GET new.test"
    assert result.url.startswith("http://new.test:")
    assert names.lookups == ["old.test", "new.test"]


@pytest.mark.parametrize(
    "location",
    [
        "http://10.0.0.1/",
        "http://[::1]/",
        "http://inside.test/",
        "//inside.test/",
        "file:///etc/hostname",
        "http://127.1/",
        "http://old.test:22/",
        "https://old.test:8443/",
    ],
)
def test_redirect_hop_is_checked(monkeypatch: pytest.MonkeyPatch, local_is_public: None, location: str) -> None:
    Names(monkeypatch, old_test=[["127.0.0.1"]], inside_test=[["192.168.0.1"]])
    handler = redirect_to(location)
    with pytest.raises(FetchRefused):
        serve(handler, "http://old.test:{port}/start")
    assert [i.path for i in handler.seen] == ["/start"]


def test_redirects_have_a_limit(monkeypatch: pytest.MonkeyPatch, local_is_public: None) -> None:
    Names(monkeypatch, loop_test=[["127.0.0.1"]])
    handler = redirect_to("/start")
    with pytest.raises(FetchRefused, match="Too many redirects"):
        serve(handler, "http://loop.test:{port}/start")
    assert len(handler.seen) == webfetch.MAX_REDIRECTS + 1


def test_login_headers_stay_with_their_site(monkeypatch: pytest.MonkeyPatch, local_is_public: None) -> None:
    Names(monkeypatch, old_test=[["127.0.0.1"]], new_test=[["127.0.0.1"]])
    handler = redirect_to("http://new.test:{port}/page")
    serve(handler, "http://old.test:{port}/start", headers={"authorization": "x", "X-Other": "y"})
    first, second = handler.seen
    assert first.headers["Authorization"] == "x"
    assert "Authorization" not in second.headers
    assert second.headers["X-Other"] == "y"


# ---------------------------------------------------------------- size and time


@pytest.mark.parametrize("packed", [False, True])
def test_large_page_is_refused(monkeypatch: pytest.MonkeyPatch, local_is_public: None, packed: bool) -> None:
    Names(monkeypatch, site_test=[["127.0.0.1"]])
    monkeypatch.setattr(webfetch, "MAX_BYTES", 1024 * 1024)
    data = b"a" * (1024 * 1024 + 1)

    async def handler(request: web.Request) -> web.Response:
        headers = {"Content-Type": "text/plain"}
        if packed:
            headers["Content-Encoding"] = "gzip"
        return web.Response(body=gzip.compress(data) if packed else data, headers=headers)

    with pytest.raises(FetchRefused, match="too large"):
        serve(handler, "http://site.test:{port}/")


def test_packed_page_is_read(monkeypatch: pytest.MonkeyPatch, local_is_public: None) -> None:
    Names(monkeypatch, site_test=[["127.0.0.1"]])

    async def handler(request: web.Request) -> web.Response:
        response = web.Response(text="grüße " * 500)
        response.enable_compression()
        return response

    assert serve(handler, "http://site.test:{port}/").text == "grüße " * 500


def test_slow_page_is_given_up(monkeypatch: pytest.MonkeyPatch, local_is_public: None) -> None:
    Names(monkeypatch, site_test=[["127.0.0.1"]])
    monkeypatch.setattr(webfetch, "TOTAL_TIMEOUT", 0.3)

    async def handler(request: web.Request) -> web.Response:
        await asyncio.sleep(2)
        return web.Response(text="late")

    with pytest.raises(asyncio.TimeoutError):
        serve(handler, "http://site.test:{port}/")


@pytest.mark.parametrize("charset", ["punycode", "PUNYCODE", "no-such-charset", "zlib"])
def test_odd_charset_is_read_as_utf8(charset: str) -> None:
    assert webfetch.decode("grüße-abc".encode(), charset) == "grüße-abc"


def test_named_charset_is_used() -> None:
    assert webfetch.decode("grüße".encode("latin-1"), "iso-8859-1") == "grüße"


# ---------------------------------------------------------------- the tool


class Tools(Functions):
    def __init__(self, mod_role: bool = False):
        self.bot = SimpleNamespace(is_mod=AsyncMock(return_value=mod_role))


def member(manage_messages: bool = False) -> MagicMock:
    user = MagicMock(spec=discord.Member)
    user.guild_permissions = discord.Permissions(manage_messages=manage_messages)
    return user


def call(monkeypatch: pytest.MonkeyPatch, tools: Tools, **kwargs) -> tuple[dict, AsyncMock]:
    page = webfetch.FetchResult("https://site.test/", 200, "text/html; charset=utf-8", "<h1>Rules</h1>")
    fetch = AsyncMock(return_value=page)
    monkeypatch.setattr("assistantutils.common.functions.fetch_public_url", fetch)
    return json.loads(asyncio.run(tools.fetch_url(url="https://site.test/", **kwargs))), fetch


@pytest.mark.parametrize("method", ["POST", "PUT", "PATCH", "DELETE", "HEAD", "post"])
def test_other_methods_need_a_moderator(monkeypatch: pytest.MonkeyPatch, method: str) -> None:
    for user in (member(), None):
        reply, fetch = call(monkeypatch, Tools(), method=method, user=user)
        assert reply["status"] == 0
        assert "moderators" in reply["content"]
        fetch.assert_not_called()


@pytest.mark.parametrize("by_role", [False, True])
def test_moderator_can_use_other_methods(monkeypatch: pytest.MonkeyPatch, by_role: bool) -> None:
    reply, fetch = call(monkeypatch, Tools(mod_role=by_role), method="POST", user=member(not by_role))
    assert reply["status"] == 200
    fetch.assert_awaited_once()


def test_player_can_get_a_page(monkeypatch: pytest.MonkeyPatch) -> None:
    reply, fetch = call(monkeypatch, Tools(), user=member())
    assert reply["status"] == 200
    assert reply["content"].strip() == "# Rules"
    fetch.assert_awaited_once()


def test_refusal_reaches_the_chat_as_a_sentence(monkeypatch: pytest.MonkeyPatch) -> None:
    Names(monkeypatch, inside_test=[["10.0.0.1"]])
    reply = json.loads(asyncio.run(Tools().fetch_url(url="http://inside.test/", user=member())))
    assert reply == {
        "url": "http://inside.test/",
        "status": 0,
        "content": "Only public web addresses can be fetched.",
    }


def test_page_is_converted_off_the_event_loop(monkeypatch: pytest.MonkeyPatch) -> None:
    threads: list[threading.Thread] = []

    def convert(html: str, **options: object) -> str:
        threads.append(threading.current_thread())
        return "text"

    monkeypatch.setattr("assistantutils.common.functions.markdownify.markdownify", convert)
    reply, __ = call(monkeypatch, Tools(), user=member())
    assert reply["content"] == "text"
    assert threads and threads[0] is not threading.main_thread()


def test_page_that_cannot_be_converted_is_a_sentence(monkeypatch: pytest.MonkeyPatch) -> None:
    page = webfetch.FetchResult("https://site.test/", 200, "text/html", "<div>" * 3000 + "x" + "</div>" * 3000)
    monkeypatch.setattr("assistantutils.common.functions.fetch_public_url", AsyncMock(return_value=page))
    reply = json.loads(asyncio.run(Tools().fetch_url(url="https://site.test/", user=member())))
    assert reply["status"] == 0
    assert reply["content"].startswith("Failed to fetch URL")


# ---------------------------------------------------------------- images and sounds


def fetch_image(url: str, *args: object):
    return Tools().fetch_remote_resource(url, "image_url", ("image/",))


async def picture(request: web.Request) -> web.Response:
    return web.Response(body=b"\x89PNG", content_type="image/png")


def test_asset_from_a_public_name(monkeypatch: pytest.MonkeyPatch, local_is_public: None) -> None:
    Names(monkeypatch, site_test=[["127.0.0.1"]])
    assert serve(picture, "http://site.test:{port}/a.png", fetch=fetch_image) == (b"\x89PNG", "image/png", None)


@pytest.mark.parametrize("url", ["http://inside.test/a.png", "http://10.0.0.1/a.png", "file:///etc/hostname"])
def test_asset_address_is_checked(monkeypatch: pytest.MonkeyPatch, url: str) -> None:
    Names(monkeypatch, inside_test=[["10.0.0.1"]])
    for error in (
        asyncio.run(fetch_image(url))[2],
        asyncio.run(Tools().fetch_remote_asset(url, "image_url"))[1],
        asyncio.run(Tools().resolve_optional_image_input(url, "image_url"))[1],
    ):
        assert "Only public web addresses" in error or "Only http and https" in error


def test_asset_redirect_is_checked(monkeypatch: pytest.MonkeyPatch, local_is_public: None) -> None:
    Names(monkeypatch, old_test=[["127.0.0.1"]], inside_test=[["10.0.0.1"]])
    data, __, error = serve(redirect_to("http://inside.test/"), "http://old.test:{port}/start", fetch=fetch_image)
    assert data is None
    assert "Only public web addresses" in error


def test_asset_type_and_size(monkeypatch: pytest.MonkeyPatch, local_is_public: None) -> None:
    Names(monkeypatch, site_test=[["127.0.0.1"]])
    assert "content types: image/" in serve(hello, "http://site.test:{port}/", fetch=fetch_image)[2]
    monkeypatch.setattr("assistantutils.common.functions.MAX_ASSET_BYTES", 3)
    assert "too large" in serve(picture, "http://site.test:{port}/", fetch=fetch_image)[2]
