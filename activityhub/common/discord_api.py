import asyncio
import json
import logging
import socket
import typing as t

import aiohttp
import discord
from discord.http import Route
from redbot.core.bot import Red

log = logging.getLogger("red.vrt.activityhub.discord")

# Every call to Discord gives up after this long, so a stuck request can't hang a login
DISCORD_TIMEOUT = aiohttp.ClientTimeout(total=15)
API_BASE = "https://discord.com/api/v10"
TOKEN_URL = f"{API_BASE}/oauth2/token"
# The page a normal browser logs in on. Inside Discord the Activity asks Discord itself
AUTHORIZE_URL = "https://discord.com/oauth2/authorize"
ME_URL = f"{API_BASE}/users/@me"
# Interaction response type 12 opens the app's Activity for whoever ran the command or pressed the button
LAUNCH_ACTIVITY = 12
# Discord's error code for "Activities cannot be launched on user's current client platform"
CANT_OPEN_HERE = 50230
# And for "Cannot execute action on this channel type", which a press in a private thread gets. Discord's docs don't
# list the channel types an Activity opens in
WRONG_CHANNEL = 50024
# Command type 4 is the app's Entry Point: what Discord runs when someone starts the Activity from the app launcher,
# in a voice channel, text channel or DM.
# Handler 2 means Discord launches the Activity itself, without asking the bot
ENTRY_POINT = 4
DISCORD_LAUNCHES = 2
DEFAULT_ENTRY_POINT = {
    "name": "launch",
    "description": "Open the games menu",
    "type": ENTRY_POINT,
    "handler": DISCORD_LAUNCHES,
}
# Where an app can be installed: to a server, or to a person's own account (Discord's "User Install")
GUILD_INSTALL, USER_INSTALL = 0, 1
# Where a command can be used: servers, the DM with the bot, and every other DM and group DM
EVERY_CONTEXT = [0, 1, 2]
# The hub's slash command that opens the Activity
LAUNCH_COMMAND = "activities"
# Fields Discord adds to a fetched command that a bulk sync must not send back
READ_ONLY_FIELDS = {"id", "application_id", "version", "guild_id"}
# How long to wait after a 429 that doesn't say how long
DEFAULT_RETRY_AFTER = 5.0
PING_TIMEOUT = aiohttp.ClientTimeout(total=10)
# Discord's proxy serves this page, with status 200, when the app has no URL mapping or Activities are off
NO_ACTIVITY_PAGE = "Discord Activity not available"
# Ways a ping to the hub can fail
DNS, REFUSED, TLS, TIMEOUT, DROPPED, STATUS, NOT_HUB, NO_MAPPING = (
    "dns",
    "refused",
    "tls",
    "timeout",
    "dropped",
    "status",
    "not_hub",
    "no_mapping",
)


class RateLimited(Exception):
    """
    Discord answered 429. Each 429 counts toward Discord's limit on refused requests, and reaching it bans the
    bot's IP address from the whole API for a while, so the caller must wait retry_after seconds before asking again
    """

    def __init__(self, retry_after: float):
        super().__init__(f"Rate limited, retry after {retry_after:.1f} seconds")
        self.retry_after = retry_after


class PingFailed(Exception):
    """A ping didn't reach this bot's hub. reason is one of DNS, REFUSED, TLS, TIMEOUT, DROPPED, STATUS, NOT_HUB or
    NO_MAPPING, and status is the HTTP status for STATUS"""

    def __init__(self, reason: str, status: int = 0):
        super().__init__(reason if not status else f"{reason} {status}")
        self.reason = reason
        self.status = status


def retry_after(resp: aiohttp.ClientResponse) -> float:
    try:
        return max(float(resp.headers.get("Retry-After", DEFAULT_RETRY_AFTER)), 0.0)
    except ValueError as e:
        log.debug("Discord's Retry-After isn't a number, so logins wait the usual time: %s", e)
        return DEFAULT_RETRY_AFTER


async def exchange_code(
    http: aiohttp.ClientSession, client_id: str, secret: str, code: str, redirect_uri: str | None = None
) -> tuple[str, int] | None:
    """
    Trade the one-time login code for an access token and the id of the Discord user it belongs to. A code from a
    normal browser's login only works with the redirect address that login used, and one from an Activity has none
    """
    payload = {"client_id": client_id, "client_secret": secret, "grant_type": "authorization_code", "code": code}
    if redirect_uri is not None:
        payload["redirect_uri"] = redirect_uri
    async with http.post(TOKEN_URL, data=payload) as resp:
        if resp.status == 429:
            raise RateLimited(retry_after(resp))
        if resp.status != 200:
            log.warning("Code exchange failed (%s): %s", resp.status, await resp.text())
            return None
        access_token = (await resp.json())["access_token"]
    async with http.get(ME_URL, headers={"Authorization": f"Bearer {access_token}"}) as resp:
        if resp.status != 200:
            log.warning("User lookup failed (%s): %s", resp.status, await resp.text())
            return None
        return access_token, int((await resp.json())["id"])


async def instance_location(bot: Red, instance_id: str) -> dict | None:
    """Where Discord says an activity instance runs and who is in it, so a page can't claim a different server.
    None when Discord can't find the instance"""
    route = Route(
        "GET",
        "/applications/{application_id}/activity-instances/{instance_id}",
        application_id=bot.application_id,
        instance_id=instance_id,
    )
    try:
        data = await bot.http.request(route)
    except (discord.HTTPException, aiohttp.ClientError) as e:
        log.warning("Activity instance lookup failed for %s: %s", instance_id, e)
        return None
    location = data.get("location") or {}
    guild_id, channel_id = location.get("guild_id"), location.get("channel_id")
    return {
        "guild_id": int(guild_id) if guild_id else None,
        "channel_id": int(channel_id) if channel_id else None,
        "users": [str(user) for user in data.get("users") or []],
    }


async def secret_works(http: aiohttp.ClientSession, client_id: str, secret: str) -> bool:
    """Ask Discord for an app-only token with this secret: it only succeeds when the secret is right"""
    payload = {"client_id": client_id, "client_secret": secret, "grant_type": "client_credentials", "scope": "identify"}
    async with http.post(TOKEN_URL, data=payload) as resp:
        if resp.status != 200:
            log.info("Client secret check failed (%s): %s", resp.status, await resp.text())
        return resp.status == 200


async def activities_enabled(bot: Red) -> bool:
    if bot.application_flags.embedded:
        return True
    # The cached flags are from login, so ask again in case Activities were turned on since
    try:
        info = await bot.application_info()
    except discord.HTTPException as e:
        log.warning("Couldn't fetch application info, trying the launch anyway", exc_info=e)
        return True
    return info.flags.embedded


async def with_entry_point(bot: Red, application_id: int, payload: list[dict]) -> list[dict]:
    """The global command list plus the app's Entry Point. Discord refuses a global sync that leaves the Entry
    Point out, and discord.py doesn't know that command type, so without this every slash sync fails"""
    if any(command.get("type") == ENTRY_POINT for command in payload):
        return payload
    current = await bot.http.get_global_commands(application_id)
    kept = [
        {key: value for key, value in command.items() if key not in READ_ONLY_FIELDS}
        for command in current
        if command.get("type") == ENTRY_POINT
    ]
    if kept:
        return payload + kept
    # Discord makes one when Activities are turned on, but it can go missing. Handler 2 only works with Activities on
    if await activities_enabled(bot):
        return payload + [DEFAULT_ENTRY_POINT]
    return payload


async def install_types(bot: Red) -> list[int] | None:
    """Where the app can be installed, as Discord's settings say right now. None when Discord couldn't say"""
    try:
        info = await bot.application_info()
    except discord.HTTPException as e:
        log.warning("Couldn't fetch application info to see where the app can be installed", exc_info=e)
        return None
    configs = ((GUILD_INSTALL, info.guild_integration_config), (USER_INSTALL, info.user_integration_config))
    return [kind for kind, config in configs if config is not None]


def opens_activity(command: dict) -> bool:
    """The Entry Point, or the hub's own slash command"""
    return command.get("type") == ENTRY_POINT or (command.get("type", 1) == 1 and command.get("name") == LAUNCH_COMMAND)


def open_everywhere(command: dict, types: list[int]) -> dict:
    """The command, usable wherever the app is installed: DMs and group DMs too. dm_permission is the older way of
    saying where, which contexts replaces"""
    kept = {key: value for key, value in command.items() if key != "dm_permission"}
    return {**kept, "integration_types": types, "contexts": EVERY_CONTEXT}


async def prepare_sync(bot: Red, application_id: int, payload: list[dict]) -> list[dict]:
    """
    The global command list with the Entry Point. When the app has User Install on, the commands that open the
    Activity work in DMs, group DMs and servers the bot isn't in too. Discord keeps a command's old places when an
    install type is turned on later, so each sync sets them again
    """
    payload = await with_entry_point(bot, application_id, payload)
    types = await install_types(bot)
    if types is None or USER_INSTALL not in types:
        return payload
    return [open_everywhere(command, types) if opens_activity(command) else command for command in payload]


def keep_entry_point(bot: Red) -> t.Callable:
    """Make the bot's global slash sync carry the Entry Point along. Returns the wrapper so unloading can remove it"""
    original = bot.http.bulk_upsert_global_commands

    async def bulk_upsert(application_id: int, payload: list[dict]) -> t.Any:
        return await original(application_id, await prepare_sync(bot, application_id, payload))

    bot.http.bulk_upsert_global_commands = bulk_upsert  # type: ignore[assignment]
    return bulk_upsert


def drop_entry_point_hook(bot: Red, hook: t.Callable) -> None:
    # Only remove our own wrapper, never one another cog put on top of it
    if bot.http.__dict__.get("bulk_upsert_global_commands") is hook:
        del bot.http.bulk_upsert_global_commands


async def launch_activity(bot: Red, interaction: discord.Interaction) -> str | None:
    """
    Open the Activity for whoever caused the interaction. Returns the id of the window it opened in, the page's own
    instance_id, or None when Discord doesn't say. Raises discord.HTTPException when Discord refuses
    """
    route = Route(
        "POST",
        "/interactions/{interaction_id}/{interaction_token}/callback",
        interaction_id=interaction.id,
        interaction_token=interaction.token,
    )
    # Without with_response Discord answers with nothing
    reply = await bot.http.request(route, json={"type": LAUNCH_ACTIVITY}, params={"with_response": "1"})
    return reply.get("interaction", {}).get("activity_instance_id") if isinstance(reply, dict) else None


def proxy_url(application_id: int) -> str:
    """Discord's own address for this bot's Activity. Requests to it go through the URL mapping, like a player's do"""
    return f"https://{application_id}.discordsays.com"


async def resolves(host: str) -> bool:
    try:
        await asyncio.wait_for(asyncio.get_running_loop().getaddrinfo(host, None), timeout=5)
    except (socket.gaierror, asyncio.TimeoutError) as e:
        log.debug("%s doesn't resolve: %r", host, e)
        return False
    return True


async def connect_failure(e: aiohttp.ClientConnectorError) -> str:
    if isinstance(e.os_error, ConnectionRefusedError):
        return REFUSED
    # aiodns hides its lookup errors behind a plain OSError, so a fresh lookup tells a missing name from the rest
    if isinstance(e.os_error, socket.gaierror) or not await resolves(e.host):
        return DNS
    return DROPPED


async def ping_hub(http: aiohttp.ClientSession, base_url: str, application_id: int) -> str:
    """
    The host this bot's hub saw the ping arrive on, from <base_url>/hub/api/ping.
    Raises PingFailed when nothing answers, or something other than this bot's hub does
    """
    url = f"{base_url.rstrip('/')}/hub/api/ping"
    try:
        async with http.get(url, timeout=PING_TIMEOUT) as resp:
            status, text = resp.status, await resp.text(errors="replace")
    except aiohttp.ClientSSLError as e:
        log.info("Ping to %s failed: %r", url, e)
        raise PingFailed(TLS) from e
    except aiohttp.ClientConnectorError as e:
        log.info("Ping to %s failed: %r", url, e)
        raise PingFailed(await connect_failure(e)) from e
    except asyncio.TimeoutError as e:
        raise PingFailed(TIMEOUT) from e
    except aiohttp.ClientError as e:
        log.info("Ping to %s failed: %r", url, e)
        raise PingFailed(DROPPED) from e
    if status != 200:
        raise PingFailed(STATUS, status)
    if NO_ACTIVITY_PAGE in text:
        raise PingFailed(NO_MAPPING)
    try:
        data = json.loads(text)
    except ValueError as e:
        raise PingFailed(NOT_HUB) from e
    if not isinstance(data, dict) or data.get("application_id") != str(application_id):
        raise PingFailed(NOT_HUB)
    return str(data.get("host") or "")
