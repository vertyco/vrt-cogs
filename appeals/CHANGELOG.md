# Changelog

## 0.5.4

- A slow disk could make an appeal fail with a `database is locked` error. Reads no longer wait for a save to finish, and a save waits up to 30 seconds for another one instead of 5.
- The database now uses write-ahead logging, which adds a `db.sqlite-wal` and a `db.sqlite-shm` file next to `db.sqlite` while it is in use. If you copy the database of a running bot, copy all three.

## 0.5.3

- Fixed the database never being set up when Piccolo was installed the normal way, through Red's Downloader. The step that creates the tables runs Piccolo as a separate program, and that program couldn't find Piccolo in Red's library folder, so it crashed with nothing logged. The cog then failed on its first database read with a `no such table` error. It now gets the same library folders as the bot, and if that step ever crashes, its error is logged.

## 0.5.2

- Approved and denied submissions now show the staff vote tally as a "Votes" field (for example `✅ 3 / ❌ 1`) when vote emojis are enabled. The votes are read off the pending message before it is deleted, leaving out the bot's own reactions; the field is skipped when voting is off or the pending message is gone.

## 0.5.1

- When the bot's data folder is on a Windows network share (a path like `\\server\share`), the cog now refuses to load and says why. The check for this never matched, so the cog loaded and its database could fail later with a confusing error.

## 0.5.0

- `[p]appeal deny` can now set how long this user must wait before appealing again, by starting the reason with a duration: `[p]appeal deny 12 6mo Ban evasion`. It replaces the server's re-appeal cooldown for that denial, whether longer or shorter; `0` lets them appeal again right away. Durations are written without spaces and accept years and months (`2y`, `6mo`, `2w`, `30d`, `12h`, `30m`; `m` is minutes, `mo` is months). Denials without a duration keep using the server default.
- The denial DM now tells the user when they can submit another appeal, shown as a full date and a relative time. It is left out when they have no appeals left or there is no wait.
- The re-appeal check now also runs on servers with no default re-appeal cooldown, so per-denial waits are enforced there too.

## 0.4.1

- Fixed `[p]appeal appealmessage` always replying "Invalid message ID provided": it fetched the message using the channel ID instead of the message ID.

## 0.4.0

- When the ArkTools cog is loaded, the appeal button now refuses users whose linked Ark player is currently temp banned, showing when the ban expires. Permanent bans are still appealable, and bots without ArkTools are unaffected.
- Fixed the approve command's ArkTools unban: it looked up the player with the appeal server's ID instead of the target server's, and called the unban with arguments that no longer exist, so the Ark unban never fired.

## 0.3.0

- Added a ban appeal cooldown: admins can require users to wait a set time after being banned before they can open an appeal (`[p]appeal bancooldown <duration>`). Ban time is read from the target server's audit log; if it can't be determined, the cooldown does not block.
- Added a re-appeal cooldown: when the appeal limit is greater than 1, admins can require users to wait a set time after a denial before appealing again (`[p]appeal reappealcooldown <duration>`).
- Appeal submissions now record when they were approved or denied (`decided_at`), used to enforce the re-appeal cooldown.
- Both cooldowns default to disabled, accept human durations (`7d`, `12h`, `1w`), take `0`/`off`/`disable` to turn off, are bypassed by admins, and show in `[p]appeal view`.
