import asyncio
import logging
import typing as t

import aiohttp
import discord
from redbot.core.i18n import Translator

from .browser import callback_url, clean_origin
from .discord_api import (
    DISCORD_TIMEOUT,
    DNS,
    DROPPED,
    ENTRY_POINT,
    NO_MAPPING,
    NOT_HUB,
    REFUSED,
    STATUS,
    TIMEOUT,
    TLS,
    USER_INSTALL,
    PingFailed,
    activities_enabled,
    install_types,
    ping_hub,
    proxy_url,
    secret_works,
)

log = logging.getLogger("red.vrt.activityhub.setup_check")
_ = Translator("ActivityHub", __file__)

PASS, WARN, FAIL = "pass", "warn", "fail"
ICONS = {
    PASS: "\N{WHITE HEAVY CHECK MARK}",
    WARN: "\N{WARNING SIGN}\N{VARIATION SELECTOR-16}",
    FAIL: "\N{CROSS MARK}",
}


def normalize_host(value: str) -> str:
    """games.example.com from whatever the owner typed, with or without https:// and slashes"""
    host = value.strip()
    for prefix in ("https://", "http://"):
        host = host.removeprefix(prefix)
    return host.strip("/")


async def check_server(hub: t.Any, prefix: str) -> tuple[str, str]:
    host, port = await hub.config.host(), await hub.config.port()
    if hub.server.running:
        return PASS, _("The web server is running on {}:{}.").format(host, port)
    return FAIL, _(
        "The web server isn't running on {}:{}. Check the bot's logs, or pick another address with "
        "`{}activityhub webserver`."
    ).format(host, port, prefix)


async def check_secret(hub: t.Any, http: aiohttp.ClientSession, prefix: str) -> tuple[str, str]:
    secret = (await hub.bot.get_shared_api_tokens("activityhub")).get("client_secret")
    if not secret:
        return FAIL, _("No client secret is set. Run `{}activityhub secret`.").format(prefix)
    try:
        works = await secret_works(http, str(hub.bot.application_id), secret)
    except (aiohttp.ClientError, asyncio.TimeoutError) as e:
        log.warning("Couldn't reach Discord to check the client secret", exc_info=e)
        return FAIL, _("Couldn't reach Discord to check the client secret. Try again in a moment.")
    if not works:
        return FAIL, _("Discord rejected the saved client secret. Set it again with `{}activityhub secret`.").format(
            prefix
        )
    return PASS, _("The client secret is set and Discord accepts it.")


async def check_activities(hub: t.Any) -> tuple[str, str]:
    if await activities_enabled(hub.bot):
        return PASS, _("Activities are turned on for this bot.")
    return FAIL, _("Activities are off for this bot. Turn them on in the Developer Portal under Activities > Settings.")


async def check_everywhere(hub: t.Any, prefix: str) -> tuple[str, str]:
    """Whether the hub opens outside this bot's servers: User Install on, and the Entry Point synced with it"""
    types = await install_types(hub.bot)
    try:
        commands = await hub.bot.http.get_global_commands(hub.bot.application_id)
    except discord.HTTPException as e:
        log.warning("Couldn't fetch the global commands", exc_info=e)
        commands = None
    if types is None or commands is None:
        return WARN, _("Couldn't ask Discord where the hub can open. Try again in a moment.")
    if USER_INSTALL not in types:
        return WARN, _(
            "The hub only opens in servers this bot is in. To open it in DMs and other servers too, turn on "
            "User Install in the Developer Portal under Installation, then run `{}slash sync`."
        ).format(prefix)
    entry = next((command for command in commands if command.get("type") == ENTRY_POINT), None)
    if entry is None or USER_INSTALL not in (entry.get("integration_types") or []):
        return WARN, _(
            "User Install is on, but Discord's Launch button still only opens in servers. Run `{}slash sync`."
        ).format(prefix)
    return PASS, _(
        "The hub opens in DMs and other servers too. Until Discord verifies this app, only you and your "
        "developer team can open it outside this bot's servers."
    )


async def check_browser(hub: t.Any, origin: str) -> tuple[str, str]:
    """Whether Discord will send a browser's login back to this hub: the Developer Portal has to list the address"""
    try:
        info = await hub.bot.application_info()
    except discord.HTTPException as e:
        log.warning("Couldn't fetch application info to check browser play's redirect address", exc_info=e)
        return WARN, _(
            "Browser play is on at <{}>. Couldn't ask Discord if its logins work, try again in a moment."
        ).format(origin)
    if callback_url(origin) in info.redirect_uris:
        return PASS, _("Browser play is on at <{}>, and Discord accepts its logins.").format(origin)
    return FAIL, _(
        "Browser play is on at <{}>, but its logins only work once this address is in the Developer Portal, under "
        "OAuth2 > Redirects: `{}`"
    ).format(origin, callback_url(origin))


async def try_ping(http: aiohttp.ClientSession, base_url: str, application_id: int) -> str | PingFailed:
    """The host the hub saw the ping arrive on, or how the ping failed"""
    try:
        return await ping_hub(http, base_url, application_id)
    except PingFailed as e:
        return e


async def public_origin(hub: t.Any, typed: str | None) -> str | None:
    """
    The hub's own https address for browser play: the typed one, or the one Discord's URL mapping reaches it through.
    None unless this very hub answers there, since a wrong address would send players somewhere else to log in
    """
    app_id = hub.bot.application_id
    async with aiohttp.ClientSession(timeout=DISCORD_TIMEOUT) as http:
        seen = await try_ping(http, proxy_url(app_id), app_id)
        mapped = None if isinstance(seen, PingFailed) else clean_origin(seen)
        origin = clean_origin(typed) if typed else mapped
        # Discord just got through on the mapped one. The bot itself often can't, from behind the same router
        if origin is None or origin == mapped:
            return origin
        return None if isinstance(await try_ping(http, origin, app_id), PingFailed) else origin


def same_host(seen: str, host: str) -> bool:
    return seen.lower().removesuffix(":443") == host.lower().removesuffix(":443")


def public_problem(failure: PingFailed, host: str) -> str:
    url = f"https://{host}"
    problems = {
        DNS: _(
            "`{host}` doesn't resolve from the bot's machine: it has no DNS record, or the bot's DNS server hasn't "
            "caught up."
        ),
        REFUSED: _("Nothing accepted the connection to `{url}`."),
        TLS: _("`{url}` doesn't have a valid HTTPS certificate."),
        TIMEOUT: _("`{url}` didn't answer within 10 seconds."),
        DROPPED: _("The connection to `{url}` broke before it answered."),
        STATUS: _("`{url}` answered with status {status}."),
    }
    text = problems.get(failure.reason, _("Something other than this bot's ActivityHub answers at `{url}`."))
    return text.format(host=host, url=url, status=failure.status)


def public_result(failure: PingFailed, host: str, port: int, seen: str | None) -> tuple[str, str]:
    """seen is the host Discord's proxy reached the hub through, None when it didn't reach it"""
    problem = public_problem(failure, host)
    if seen is None:
        if failure.reason == DNS:
            fix = _("Add a DNS record for it (a Cloudflare Tunnel public hostname makes one), then check again.")
        else:
            fix = _("Point your tunnel or reverse proxy for `{}` at this bot's web server (port {}).").format(
                host, port
            )
        return FAIL, f"{problem} {fix}"
    # Discord's proxy reaches the hub, so players can play and only the bot's own view is off
    if seen and not same_host(seen, host):
        note = _("Players can play anyway: Discord's URL mapping points at `{}`, not `{}`.").format(seen, host)
    elif failure.reason == DNS:
        note = _(
            "Discord reaches this hub through it, so players can play. The bot's DNS server probably remembered a "
            '"no such name" answer from before the record existed. That clears by itself, usually within 30 minutes, '
            "or flush that DNS server's cache."
        )
    else:
        note = _("Discord reaches this hub through it, so players can play. Only the bot's own machine can't.")
    return WARN, f"{problem} {note}"


async def check_public(hub: t.Any, outcome: str | PingFailed, host: str, seen: str | None) -> tuple[str, str]:
    """Proves the tunnel or proxy reaches this hub: the public address must answer with this bot's id"""
    if not isinstance(outcome, PingFailed):
        return PASS, _("`https://{}` reaches this hub.").format(host)
    return public_result(outcome, host, await hub.config.port(), seen)


def check_mapping(outcome: str | PingFailed, host: str | None, public_works: bool) -> tuple[str, str]:
    """Proves Discord's URL mapping reaches this hub, the same way a player's Activity loads it"""
    if not isinstance(outcome, PingFailed):
        if outcome:
            return PASS, _("Discord's URL mapping reaches this hub through `{}`.").format(outcome)
        return PASS, _("Discord's URL mapping reaches this hub.")
    problems = {
        NO_MAPPING: _(
            "Discord says this bot's Activity isn't available: Activities are off, or the URL mapping is missing."
        ),
        STATUS: _("Through Discord's URL mapping, your public host answered with status {status}."),
        NOT_HUB: _("Through Discord's URL mapping, something other than this bot's ActivityHub answers."),
        TIMEOUT: _("Through Discord's URL mapping, nothing answered within 10 seconds."),
    }
    if outcome.reason not in problems:
        return FAIL, _("Couldn't reach Discord's proxy to test the URL mapping. Try again in a moment.")
    problem = problems[outcome.reason].format(status=outcome.status)
    if host and public_works:
        fix = _(
            "`{0}` works, so set the root mapping `/` to `{0}` in the Developer Portal under Activities > URL Mappings."
        ).format(host)
    else:
        fix = _(
            "In the Developer Portal under Activities > URL Mappings, the root mapping `/` must point to your "
            "public host."
        )
    return FAIL, f"{problem} {fix}"


def check_games(hub: t.Any) -> tuple[str, str]:
    names = sorted(game.name for game in hub.registry.games.values())
    if not names:
        return WARN, _("No activities are installed yet. Install and load a game cog made for ActivityHub.")
    return PASS, _("Activities installed ({}): {}").format(len(names), ", ".join(names))


async def run_checks(hub: t.Any, public_host: str | None, prefix: str) -> list[tuple[str, str]]:
    """Every setup step in order, each as (status, line). The public host is only tested when given"""
    host = normalize_host(public_host) if public_host else None
    app_id = hub.bot.application_id
    async with aiohttp.ClientSession(timeout=DISCORD_TIMEOUT) as http:
        pings = [try_ping(http, proxy_url(app_id), app_id)]
        if host:
            pings.append(try_ping(http, f"https://{host}", app_id))
        secret, activities, everywhere, mapped, *public = await asyncio.gather(
            check_secret(hub, http, prefix), check_activities(hub), check_everywhere(hub, prefix), *pings
        )
    results = [await check_server(hub, prefix), secret, activities, everywhere]
    seen = None if isinstance(mapped, PingFailed) else mapped
    if host:
        results.append(await check_public(hub, public[0], host, seen))
    results.append(check_mapping(mapped, host, bool(public) and not isinstance(public[0], PingFailed)))
    origin = await hub.config.browser_url()
    if origin:
        results.append(await check_browser(hub, origin))
    results.append(check_games(hub))
    return results
