# Referrals Changelog

## 0.1.3

- Fixed the database never being set up when Piccolo was installed the normal way, through Red's Downloader. The step that creates the tables runs Piccolo as a separate program, and that program couldn't find Piccolo in Red's library folder, so it crashed with nothing logged. The cog then failed on its first database read with a `no such table` error. It now gets the same library folders as the bot, and if that step ever crashes, its error is logged.

