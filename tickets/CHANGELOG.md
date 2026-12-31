# Tickets Changelog

## v3.9.5

- **Fix**: Auto-close for inactive tickets no longer stops for every server when the bot can't read or post in one ticket's channel. It logs the error and moves on to the next ticket. It also no longer stops if another server gets its first ticket settings while it is running.

## v3.9.4

- **Fix**: Tickets works without the server members intent. Opening, closing, escalating and joining a ticket with the buttons used to fail for anyone the bot didn't have cached, which is nearly everyone without the intent. Ticket pings, the ticket overview, auto-close, stats and the Close button after a restart now find those members too. Thanks to eksime for the original pull request (#294).
- **Fix**: When the cog loads, a ticket is only closed for a missing owner once Discord confirms the owner left the server. Since 3.9.2, a bot without the server members intent closed nearly every open ticket each time the cog loaded.
- **Fix**: Auto-close for inactive tickets no longer stops working after it closes a ticket. It used to stay off until the cog was reloaded.
- **Fix**: Escalating a thread ticket now says so when the bot can't see who is in the thread, instead of saying no support staff needed to be removed. Discord hides that list from bots without the server members intent, so support staff have to be removed by hand there.
- **Change**: `[p]tickets autoadd` can't be turned on without the server members intent, because the bot can't see who has the support roles.

## v3.9.3

- **Fix**: Opening a thread ticket for someone else with `[p]openfor` no longer adds the staff member who pressed the button to the thread, so Discord no longer posts their name there. Only the person the ticket is for gets added, plus support roles if auto-add is on. Staff who need to see the thread need the Manage Threads permission, a pinged support role or auto-add.
- **Fix**: The audit log reason for a new thread ticket names the person the ticket is for, not whoever pressed the button.

## v3.9.2

- **Fix**: When the cog loads, a ticket whose owner can't be found in the server is now closed properly, with the reason "Cannot find the member, either they left or the server members intent was turned off". The close posts the usual log and transcript and deletes the channel. Before, these tickets were silently dropped from the cog's records while their channels stayed open, so the cog no longer knew who owned them (this happened to every ticket when the bot ran without the server members intent).
- **Fix**: Cleaning up after a deleted channel no longer forgets tickets whose owner isn't in the bot's member list. Only tickets whose channel is actually gone get cleaned up.
- **Fix**: `[p]tickets cleanup` works again (it errored every time).

## v3.9.1

- **Change**: With no admin log channel set (`[p]tickets escalatedlog`), a closed escalated ticket posts its full log and transcript in the panel's log channel again, like any other ticket. Transcripts are only kept away from support staff once an admin log channel is set.

## v3.9.0

- **Security**: Closing an escalated (admins only) ticket no longer posts its transcript, attachments or close reason in the panel's log channel, where support staff could read them. That channel now only gets a short notice that the ticket was closed.
- **New**: `[p]tickets escalatedlog <channel>` sets an admin log channel. Closed escalated tickets post their full log and transcript there. Run it with no channel to turn it off, and escalated transcripts are then not posted anywhere. The setting shows in `[p]tickets view`.

## v3.8.2

- **Security**: Transcripts only open attached images as PNG, JPEG, WebP or GIF when shrinking them, whatever the file's extension says. A crafted image in a rarer format (such as FlashPix) could run code through a Pillow bug. BMP and TIFF attachments are now kept as they are instead of being converted to WebP.

## v3.8.1

- **Fix**: The stats retention setting (`[p]ticketstats retention`, default 90 days) now actually deletes old stats. Before, nothing ever ran the cleanup, so stats history grew forever. The cleanup now runs once a day.
- **Change**: Ticket data now saves to its own `db.json` file in the cog's data folder instead of Red's settings storage. Saves are much faster (about 20x on a large server), so busy servers stop seeing the bot hitch every time a ticket changes. Existing data moves over automatically the first time the cog loads.

## v3.8.0

- **New**: `[p]ticketpings` lets each staff member turn on (or off) being pinged when a new ticket opens. You are only pinged for tickets you can see, and never for a ticket you opened yourself. Only ticket staff (global or any panel support role) or admins can turn it on; anyone can turn it off.
- **New**: `[p]tickets view` lists who has new-ticket pings turned on.
- **Change**: Red's delete-my-data request now removes the user from the new-ticket ping list.

## v3.7.0

- **New**: `[p]tickets selfescalate` toggles whether ticket owners can escalate their own ticket to admins only (off by default, shown in `[p]tickets view`). It works like `selfrename`/`selfmanage`: a locked ticket can't be escalated by its owner.
- **New**: An **Escalate** button next to the Close button on new tickets. It does the same thing as `[p]escalate` and follows the same permission check.
- **Change**: `[p]escalate` is no longer admin-only. Admins (and anyone with Manage Server) can still always use it, and ticket owners can use it on their own ticket when `selfescalate` is on. Escalating an already escalated ticket now says so instead of running again.

## v3.6.0

- **New**: `[p]tickets overviewhide <panel>` toggles hiding a panel's tickets from the active ticket overview, so long-running tickets (like staff onboarding) don't clutter it. Hidden panels are listed in `[p]tickets view`.
- **Fix**: `[p]tickets overview <channel>` crashed before saving, so the overview channel never got set.

## v3.5.1

- **Change**: Opening a ticket now dispatches a `ticket_opened` bot event (server, member, ticket channel, panel name) so other cogs, such as Assistant jobs, can react to new tickets.

## v3.4.0

- **New**: `[p]lockticket` and `[p]unlockticket`. Staff (support roles or admins) can lock a ticket so the owner can no longer close, rename, or add users to it; staff and admins keep full control. The lock is enforced in the shared `can_close` check, so both the `[p]close` command and the Close button respect it. The bot posts a channel notice when a ticket is locked or unlocked.
