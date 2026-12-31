# GuildLock Changelog

## 0.3.0

- **New**: `[p]guildlock message <reason> <text>` sets the message the bot sends before it leaves a server, with a separate message for each leave reason. Leave the text blank to go back to the default. Custom messages show in `[p]guildlock` (#276).
- **New**: When the bot can't post in the server it is leaving, it DMs the message to the server owner instead.
- **Fix**: The bot no longer stays in a server it should leave when it doesn't have the server owner cached, which is common without the server members intent. `[p]guildlock leave` works in that case too.
- **Fix**: The bot still leaves when its leave message fails to send, and `[p]guildlock leave` carries on with the remaining servers.
- **Fix**: Leaves are logged when the bot's access to the log channel comes from a role. The permission check used the bot's roles from the wrong server.
- **Fix**: The log shows the server owner's avatar, and `[p]guildlock leave whitelist` says "not in the whitelist" when there is nothing to leave.
