# GuildLock Help

Tools for managing guild joins and leaves.

# guildlock
 - Usage: `[p]guildlock `
 - Restricted to: `BOT_OWNER`
 - Aliases: `glock`

View GuildLock settings

## guildlock limit
 - Usage: `[p]guildlock limit <limit> `

Set the maximum amount of servers the bot can be in.<br/><br/>Set to **0** to disable the server limit.

## guildlock minmembers
 - Usage: `[p]guildlock minmembers <minimum_members> `

Set the minimum number of members a server should have for the bot to stay in it.<br/><br/>Set to **0** to disable.

## guildlock botratio
 - Usage: `[p]guildlock botratio <bot_ratio> `

Set the the threshold percentage of bots-to-members for the bot to auto-leave.<br/><br/>**Example**<br/>If bot ratio is 60% and it joins a server with 10 members (7 bots and 3 members) it will auto-leave since that ratio is 70%.<br/><br/>Set to **0** to disable.

## guildlock channel
 - Usage: `[p]guildlock channel [channel] `

Set the log channel for the bot

## guildlock message
 - Usage: `[p]guildlock message <reason> [message] `

Set the message the bot sends to a server before leaving it.<br/><br/>Each leave reason has its own message. Leave the message blank to go back to the default.<br/>If the bot can't post in the server, it DMs the message to the server owner instead.<br/><br/>**Reasons**<br/>- `botfarms`: the server has a bot ratio above the set percentage.<br/>- `minmembers`: the server has a member count below the set amount.<br/>- `blacklist`: the server is in the blacklist.<br/>- `whitelist`: the server is not in the whitelist.<br/>- `limit`: the bot is already in the maximum amount of servers.<br/><br/>**Example**<br/>`[p]guildlock message whitelist This bot is invite only, request access at https://discord.gg/example`

## guildlock leave
 - Usage: `[p]guildlock leave <check> `

Make the bot leave certain servers.<br/><br/><br/>**Leave Arguments**<br/>- `botfarms`: leave servers with a bot ratio above the set percentage.<br/>- `minmembers`: leave servers with a member count below the set amount.<br/>- `blacklist`: leave any servers in the blacklist.<br/>- `whitelist`: leave any server not in the whitelist.

