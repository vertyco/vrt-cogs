# Referrals Changelog

## 0.1.4

- A slow disk could make a referral fail with a `database is locked` error. Reads no longer wait for a save to finish, and a save waits up to 30 seconds for another one instead of 5.
- The database now uses write-ahead logging, which adds a `db.sqlite-wal` and a `db.sqlite-shm` file next to `db.sqlite` while it is in use. If you copy the database of a running bot, copy all three.

## 0.1.3

- Fixed the database never being set up when Piccolo was installed the normal way, through Red's Downloader. The step that creates the tables runs Piccolo as a separate program, and that program couldn't find Piccolo in Red's library folder, so it crashed with nothing logged. The cog then failed on its first database read with a `no such table` error. It now gets the same library folders as the bot, and if that step ever crashes, its error is logged.

