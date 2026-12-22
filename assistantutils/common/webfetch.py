import asyncio
import codecs
import ipaddress
import socket
import zlib
from collections.abc import Callable
from dataclasses import dataclass

import aiohttp
from aiohttp.abc import AbstractResolver
from multidict import CIMultiDict
from yarl import URL

MAX_REDIRECTS = 5
MAX_BYTES = 2 * 1024 * 1024
MAX_ASSET_BYTES = 10 * 1024 * 1024  # Images and sounds
TOTAL_TIMEOUT = 30  # Seconds for the whole request, redirects included
REDIRECT_STATUSES = (301, 302, 303, 307, 308)
WEB_PORTS = (80, 443)
ORIGIN_BOUND_HEADERS = ("Authorization", "Cookie", "Proxy-Authorization")

GLOBAL_IPV6 = ipaddress.ip_network("2000::/3")
# Parts of 2000::/3 that are documentation, protocol use, or carry an IPv4 address inside
SPECIAL_IPV6 = tuple(ipaddress.ip_network(i) for i in ("2001::/23", "2001:db8::/32", "2002::/16", "3fff::/20"))


class FetchRefused(Exception):
    """The address or the response is outside what may be fetched. The text can be shown to the user."""


@dataclass
class FetchResult:
    url: str
    status: int
    content_type: str
    text: str
    data: bytes = b""


def is_public_address(value: str) -> bool:
    """Whether an IP address is an ordinary public internet address."""
    address = ipaddress.ip_address(value)
    if address.version == 6:
        return address in GLOBAL_IPV6 and not any(address in network for network in SPECIAL_IPV6)
    return address.is_global and not address.is_multicast and not address.is_reserved


def check_url(url: URL) -> None:
    """Refuse other schemes and ports, and IP addresses that aren't public. PublicResolver checks host names."""
    if url.scheme not in ("http", "https"):
        raise FetchRefused("Only http and https addresses can be fetched.")
    host = url.raw_host
    if not host:
        raise FetchRefused("That is not a valid web address.")
    if url.port not in WEB_PORTS:
        raise FetchRefused("Only web addresses on the standard ports (80 and 443) can be fetched.")
    try:
        public = is_public_address(host)
    except ValueError:
        # Shorthand such as 127.1 is not an IP address here, but the system would still connect to one
        if ":" in host or host.replace(".", "").isdigit():
            raise FetchRefused("That is not a valid web address.")
        return
    if not public:
        raise FetchRefused("Only public web addresses can be fetched.")


class PublicResolver(AbstractResolver):
    """Resolves a host name once and hands aiohttp the checked addresses, so it connects to exactly those."""

    async def resolve(self, host: str, port: int = 0, family: int = socket.AF_UNSPEC) -> list[dict]:
        loop = asyncio.get_running_loop()
        infos = await loop.getaddrinfo(host, port, type=socket.SOCK_STREAM, family=family)
        if not infos or not all(is_public_address(sockaddr[0]) for *__, sockaddr in infos):
            raise FetchRefused("Only public web addresses can be fetched.")
        return [
            {
                "hostname": host,
                "host": sockaddr[0],
                "port": sockaddr[1],
                "family": info_family,
                "proto": proto,
                "flags": socket.AI_NUMERICHOST | socket.AI_NUMERICSERV,
            }
            for info_family, __, proto, __, sockaddr in infos
        ]

    async def close(self) -> None:
        pass


def is_text(content_type: str) -> bool:
    return "text/" in content_type or "application/json" in content_type


async def read_body(response: aiohttp.ClientResponse, max_bytes: int) -> bytes:
    """Read the body up to max_bytes, counted both as sent and unpacked."""
    too_large = FetchRefused(f"The page is too large (over {max_bytes // (1024 * 1024)} MB).")
    data = bytearray()
    async for chunk in response.content.iter_chunked(64 * 1024):
        data += chunk
        if len(data) > max_bytes:
            raise too_large
    body = bytes(data)
    encoding = response.headers.get("Content-Encoding", "").strip().lower()
    if body and encoding in ("gzip", "deflate"):
        try:
            body = zlib.decompressobj(zlib.MAX_WBITS | 32).decompress(body, max_bytes + 1)
        except zlib.error:
            raise FetchRefused("The page could not be unpacked.")
        if len(body) > max_bytes:
            raise too_large
    elif body and encoding not in ("", "identity"):
        raise FetchRefused("The page could not be unpacked.")
    return body


def decode(body: bytes, charset: str | None) -> str:
    """Decode with the charset the page names. Unknown ones fall back to UTF-8, and so does punycode, which is for
    host names and slow on whole pages."""
    charset = charset or "utf-8"
    try:
        if codecs.lookup(charset).name == "punycode":
            charset = "utf-8"
        return body.decode(charset, errors="replace")
    except LookupError:
        return body.decode("utf-8", errors="replace")


async def follow(
    url: str,
    method: str,
    headers: dict[str, str],
    body: str,
    wanted: Callable[[str], bool],
    max_bytes: int,
) -> FetchResult:
    try:
        current = URL(str(url).strip())
    except ValueError:
        raise FetchRefused("That is not a valid web address.")
    check_url(current)
    request_headers = CIMultiDict({str(k): str(v) for k, v in headers.items()})
    request_headers["Accept-Encoding"] = "gzip, deflate"
    async with aiohttp.ClientSession(
        connector=aiohttp.TCPConnector(resolver=PublicResolver()),
        auto_decompress=False,
        trust_env=False,
    ) as session:
        for __ in range(MAX_REDIRECTS + 1):
            async with session.request(
                method, current, headers=request_headers, data=body or None, allow_redirects=False
            ) as response:
                location = response.headers.get("Location")
                if response.status not in REDIRECT_STATUSES or not location:
                    content_type = response.headers.get("Content-Type", "")
                    result = FetchResult(str(response.url), response.status, content_type, "")
                    if response.status in (200, 201) and wanted(content_type):
                        result.data = await read_body(response, max_bytes)
                        if is_text(content_type):
                            result.text = decode(result.data, response.charset)
                    return result
                try:
                    target = response.url.join(URL(location))
                except ValueError:
                    raise FetchRefused("The page redirects to an invalid address.")
                if (response.status == 303 and method != "HEAD") or (
                    response.status in (301, 302) and method == "POST"
                ):
                    method, body = "GET", ""
            check_url(target)
            if target.origin() != current.origin():
                for name in ORIGIN_BOUND_HEADERS:
                    request_headers.popall(name, None)
            current = target
    raise FetchRefused(f"Too many redirects (more than {MAX_REDIRECTS}).")


async def fetch_public_url(
    url: str,
    method: str,
    headers: dict[str, str],
    body: str = "",
    wanted: Callable[[str], bool] = is_text,
    max_bytes: int | None = None,
) -> FetchResult:
    """Fetch a public http(s) address.

    Every host, redirect targets included, must resolve to public addresses only, and the connection goes to the
    address that was checked. The body is read only for content types that `wanted` accepts, up to max_bytes
    (MAX_BYTES by default). Raises FetchRefused with a text for the user, or asyncio.TimeoutError.
    """
    request = follow(url, method, headers, body, wanted, max_bytes or MAX_BYTES)
    return await asyncio.wait_for(request, timeout=TOTAL_TIMEOUT)
