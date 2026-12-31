# [5.2.18] (2026-12-31)

## New Features

- Ignored prefixes, by AAA3A: messages starting with one of them earn no XP, which is handy for the commands of other bots. Add or remove one with `[p]levelset ignore prefix <prefix>`, or list them one per line on the dashboard settings page. The list is empty by default, matching is case-sensitive, and ignored messages still count in message statistics

# [5.2.17] (2026-12-31)

## Security

- The dashboard settings page no longer runs text from member names, role names or saved settings as template code on the web dashboard. A nickname like `{{config}}` could show the web dashboard's private settings to whoever opened the page, and one with `{%` stopped the page from loading
- Role names, channel names, command names, app names and prestige emojis in the settings page's tables are now shown as plain text. A role renamed to a script tag would have run in the browser of any admin who opened the page

# [5.2.16] (2026-12-22)

## Bug Fixes

- Turning LevelUp off and back on no longer hands out voice time and XP for the time in between. A member who left voice while it was off kept their old join time, so their next visit was counted from back then

# [5.2.15] (2026-12-22)

## Bug Fixes

- The voice stream bonus (`[p]levelset voice streambonus`) now gives XP. It could be set and showed up in the settings, but voice XP never used it. The bonus is paid per minute for the time a member was streaming and earning voice XP, not for their whole time in the channel
- Removing the stream bonus, the level-up DM text or the level-up role DM text no longer stops LevelUp from loading its data after the next restart. Data files already saved that way load again
- The allowed roles list now applies to voice XP too. Members without an allowed role kept earning XP in voice channels
- Application bonuses now check everything a member is running, not only the first activity Discord lists. A custom status or a second app could hide the game. Someone running two apps that both have a bonus gets both
- Application bonuses set on the dashboard page now pay out. Names were saved as typed, but only names in capitals ever matched
- Servers on the bot owner's ignore list (`[p]levelowner ignore`) no longer earn message or voice XP. The message check never matched, and voice had no check

# [5.2.14] (2026-10-23)

## Security

- Profile backgrounds, avatars, level-up backgrounds, prestige emojis and role icons are now only opened as PNG, JPEG, WebP or GIF. A crafted image in a rarer format (such as FlashPix) could run code through a Pillow bug, and LevelUp opens images any member supplies. Images in other formats now fall back like any broken image

# [5.2.13] (2026-10-21)

## Bug Fixes

- Leaving voice without LevelUp having seen the join (for example after the bot reconnects to Discord, or when leveling is turned on while people are in voice) is now logged as a warning instead of an error

# [5.2.12] (2026-10-19)

## Bug Fixes

- Profiles and level-up images no longer fail with "No module named 'colorgram'" (or any other missing module) when the cog's requirements were installed with `[p]pipinstall` or by Downloader. The image generator and the managed API run as separate processes and could not see Red's library folder where those packages live

# [5.2.11] (2026-10-09)

## Improvements

- Profile backgrounds that members upload are now saved as image files in the cog's `user_backgrounds` data folder instead of inside the LevelUp data file. A few uploaded pictures could make that file 10 times bigger, and the whole file is rewritten on every save. Existing uploads move over automatically the first time the cog loads
- Uploaded still images much larger than a profile card are shrunk once when saved (to at least twice the biggest card size, same file format), so profiles with uploaded backgrounds also render faster. Animated backgrounds are kept as they are

## Bug Fixes

- Joining, leaving, muting or deafening in voice no longer forces a full save of the LevelUp data file every time. Voice changes now save on the same 30-second throttle as message XP, so busy voice channels stop making the bot hitch
- The size check when setting a profile background now measures the finished profile image. Before, it measured a tiny Python object instead, so it could never fail
- Backgrounds set from a Discord attachment link are now checked against the server's upload size limit, the same as attached files

# [5.2.10] (2026-10-07)

## Bug Fixes

- Animated profiles and level-up images with both an animated avatar and an animated background now play each one at its own speed and loop seamlessly. Before, one of them ran at the other's speed (up to several times too fast or slow) and the loop jumped partway through
- Animated profiles keep each frame's own timing instead of averaging it, so GIFs that pause on some frames play correctly
- GIF frames with a delay of 10ms or less now play at 100ms like they do in Discord, instead of breaking the timing
- The minimal and gaming styles no longer cut an animated background short when the avatar is also animated
- Animated level-up images no longer error out for some combinations of avatar and background speeds
- Avatars keep their own transparency inside the profile circle
- Shrinking an oversized image to fit the upload limit no longer freezes the bot while it works
- Profiles rendered through the managed or external API now use the right style (minimal and gaming were always drawn as default), custom font, prestige emoji and role icon
- Level-up images rendered through the API work again, they were always rejected and fell back to the local renderer
- The API no longer turns numeric looking usernames (like `12345`) into numbers and crashes
- Viewing a profile with XP exactly on a level boundary no longer crashes with a recursion error, levels now always agree with the XP needed for them
- The algorithm base can no longer be set to 0, which broke every level calculation
- Role icons and prestige emojis in any image format show on the default style, and a broken one no longer fails the whole profile
- The balance line on the default style no longer comes out tiny when the voice line had to shrink
- Fixed a rare error drawing the progress bar when two levels need the same XP
- Fixed images occasionally breaking when several profiles render at the same time
- Image downloads and render subprocesses now time out instead of hanging a profile command
- Temporary custom font files are cleaned up after rendering
- Level-up images now use the server's default background like profiles do

## Improvements

- Animated profiles are smaller: frames where only the avatar moves store just the avatar, and very long or detailed animations get fewer frames instead of producing files of 20MB+
- Animated avatars are resized smoothly instead of with jagged nearest neighbor scaling

# [5.2.9] (2026-09-25)

## Removed

- `[p]levelset starmention` and `[p]levelset starmentiondelete`, which duplicated `[p]starset mention` and `[p]starset mentiondelete`

# [5.2.8] (2026-09-25)

## Bug Fixes

- Colors made of only digits (like `990000`) are now read as hex instead of a decimal number, so they no longer show up as the wrong color
- Integer colors (like `16711680`) no longer have red and blue swapped

# [5.0.0] (2026-01-24)

## Release Highlights

- **Major Architecture Change**: Image generation is now completely isolated from the bot's Python process
- Three-tier image generation system: subprocess isolation, managed local API, or external API
- Significantly improved stability and resource management for image generation
- Custom fonts now work across all generation methods via base64 encoding

## Breaking Changes

- Removed `internal_api_port` setting (replaced by managed API system)
- Image generation now runs in isolated subprocesses by default

## New Features

- **Subprocess Isolation**: Profile/levelup images are now generated in separate Python processes, preventing memory leaks and GIL contention from affecting the bot
- **Managed Local API**: New `[p]lvlowner managedapi [port]` command to run a local uvicorn API server managed by the cog
  - Automatically starts/stops with the cog
  - Orphan process detection and cleanup on cog load
  - Health checks ensure API is ready before use
  - Configurable worker count with `[p]lvlowner apiworkers`
- **External API Support**: Continue using `[p]lvlowner api` for external/remote API deployments
- **Automatic Fallback**: If API is unavailable, gracefully falls back to subprocess generation
- **Semaphore-Limited Concurrency**: Subprocess generation limited to CPU core count to prevent resource exhaustion
- **Custom Font Support**: `font_b64` field in API requests allows custom fonts to work with external APIs

## Technical Improvements

- Process tree killing using `psutil` for reliable cleanup on all platforms
- PID file tracking for orphan detection across bot restarts/crashes
- Configurable uvicorn worker count (defaults to CPU cores / 2)
- API logs written to Red's logs directory (`levelup_api.log`)
- Health endpoint (`/health`) for readiness checks

## Settings Changes

- Added `managed_api` (bool) - Enable managed local API
- Added `managed_api_port` (int) - Port for managed API (default: 6789)
- Added `managed_api_workers` (int) - Worker count (0 = auto)
- Removed `internal_api_port` - Replaced by managed API system

---

# [4.1.1](https://github.com/vertyco/vrt-cogs/commit/7b66eb14a2a885ca391c0ee783b738d11b270717) (2024-07-24)

## Release Highlights

- Allow listening to other bots
- Allow list commands
- Improved ignored channels
- Various bugfixes and docstring improvements

## New Features

- Added `[p]lvlset allowlist` commands
- Added `[p]lvlowner ignorebots` to let bots have profiles too

# [4.0.0](https://github.com/vertyco/vrt-cogs/commit/60c7eedb14c770304f1e29449456596eb5949426) (2024-06-18)

## Release Highlights

- Complete rewrite of the cog to be more performant, user friendly, and easier to maintain
- Moved away from Red's `Config` driver to a custom Pydantic based configuration system
- Total rework of how voice time is tracked (way more efficient)
- [Documented functions](https://github.com/vertyco/vrt-cogs/tree/main/levelup/shared) for other 3rd party cogs to use (WIP)
- Optional external [API framework](https://github.com/vertyco/vrt-cogs/blob/main/levelup/generator/README.md) for image generation offloading
- Removed `[p]lvlset admin` group and split into two separate groups: `[p]lvldata` for backups and data related commands and `[p]lvlowner` for owner only commands

## New Features

- Image profiles can now render gifs both for the background and the profile picture
- Added a new Runescape stylized profile image style
- Added framework for an external API to offload image generation
- Added "Exp Role Groups" so many users can contribute to a grouped leaderboard
- This is mostly for fun and doesn't do any role assignment or bonuses
- User level roles are now synced more intelligently, admins should rarely if ever need to sync them manually
- LevelUp images can now be rendered as gifs
- Profile configuration commands are now hybrids
- Setting colors now support a ton of names instead of just hex codes
- Backing up the cog now prettyfies the JSON output with indentation
- The new config system keeps 3 backups of itself at all times
- Setting profile backgrounds now supports Discord [Tenor](https://developers.google.com/tenor/guides/quickstart) links directly (Must set api key with `[p]set api tenor api_key <key>`)
- Added command to set server-wide profile style override
