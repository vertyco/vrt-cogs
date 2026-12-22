# Vegas

Redjumpman's Casino rebuilt as a Discord Activity for [ActivityHub](../activityhub/README.md). Eleven games on a menu of game cards in a Classic Vegas casino, with everyone in the Activity window sharing the tables. Every game also plays alone.

- **Eleven games.** Texas Hold'em, Slots, All In, Blackjack, Coin, Craps, Cups, Dice, Hi-Lo, War and Double or Nothing. Each has its own painted card on the menu, with the faces of who's playing there. Slots and All In are solo only, each player at their own machine or wheel; the rest are shared tables.
- **Texas Hold'em.** A 6-seat no-limit poker table where players bet against each other, not the casino. Someone alone at the table practices free against 3 CPUs with play chips; once a second person buys in, hands are played for real credits. Players buy in between the game's Min and Max, and the blinds come from the Max. The casino keeps a cut of each pot that reaches the flop (5% by default, at most 3 big blinds), and nobody receives it, so real hands slowly drain currency out of the economy.
- **Slots.** Three reels and a fixed pay table, spun by pulling the machine's lever down. 2% of every bet grows a progressive jackpot that 7-7-7 wins: a max bet wins the whole pot, a smaller bet its share, and the pot never drops below 60 times the max bet. The house keeps about 5 of every 100 credits bet, so Slots slowly takes currency out of the economy.
- **All In.** Bets the player's whole balance on a lit prize wheel. Its gold slice is the true chance of winning, 1 in (multiplier + 2), so it thins as the multiplier grows.
- **A free daily spin.** One free spin of a prize wheel a day for every player, once an admin turns it on. Every slice wins, every 7th spin pays double, and one number sets what a spin pays on average.
- **Red's bank credits.** Bets come out of the bank and winnings go back in.
- **The original's settings.** Per-game minimum and maximum bets, multipliers, cooldowns, access levels, the payout limit and memberships. Admins edit all of it in the Activity's settings, and the original's `[p]casino` and `[p]casinoset` commands are here as `[p]vegas` and `[p]vegasset`.
- **Phones and desktop.** Works on a desktop window and on a phone, upright or sideways.

## Setup

Vegas needs ActivityHub 0.13.0 or later, loaded and set up (see its README). Then:

```
[p]cog install vrt-cogs vegas
[p]load vegas
```

It can stay loaded next to Redjumpman's Casino, since the names don't clash. Data starts fresh: Redjumpman's Casino's settings are not imported. It appears in the hub's menu by itself. `[p]activityhub games` lists it.

Global mode needs Red's bank to be global, and only the bot owner can switch it. Both modes' data is kept, so switching back loses nothing.

## Using it

`[p]vegas` posts a Play button, and `/vegas` opens the casino directly. Players pick a game card to sit at its table. Admins change game settings and membership tiers in the Activity's settings, or with `[p]vegasset`. `[p]vegas version` shows the version and the credit.

## Free daily spin

It is off until an admin turns it on, in the **Free spin** tab of the casino's settings. Every player then gets one free spin a day, on a strip at the top of the casino's menu. A new spin comes at midnight UTC.

**What it pays.** The tab has one number, what a spin pays on average: 100 to start with, and anything from 5 to 1,000,000,000. The wheel has 20 slices of equal size, so each one is equally likely, and the tab shows the prizes your number makes:

| Slices | Share of the average | Average 50 | Average 100 | Average 500 |
|---|---|---|---|---|
| 7 | a fifth | 10 | 20 | 100 |
| 6 | two fifths | 20 | 40 | 200 |
| 4 | four fifths | 40 | 80 | 400 |
| 2 | one and a half | 75 | 150 | 750 |
| 1 | the rest, about ten times | 500 | 1,000 | 5,000 |

**The gold spin.** Every 7th spin is gold and pays double. Missing a day never empties a player's card.

**What it adds to your economy.** Someone who spins every day gets about 1.14 times the average a day, gold spins included. With an average of 100, 50 daily players add about 5,700 credits a day. The Earnings tab has a "Free daily spin" line with the real number.

**Who sets it.** Anyone who can manage the casino. When Red's bank is global, only the bot owner can, and there is one setting, one spin a day and one card per player for the whole bot. Otherwise a player could collect the same credits in every server.

**On payday.** With ExtendedEconomy 0.9.0 or later loaded, the reply to `[p]payday` carries a Free spin button that opens the casino at the wheel, for anyone whose spin is still waiting.

The payout limit applies here too: a prize over it is held until an admin releases it. A player whose bank balance is already at the maximum is told so and keeps their spin.

## What players make a day

The casino's settings have an **Earnings** tab for admins (the bot owner in global mode). Its headline is how many credits all players together make or lose from the casino a day, on average over the last 30 days, and under it what the average player makes on a day they bet. A table then lists every game played in those 30 days, best for the players first, with the last 24 hours, the 7-day average and the 30-day average. Plus means players took more out than they put in, so that game adds currency to the economy; minus means it drains some.

The numbers come from the money log below, counted as credits that really reached or left players' banks. Hold'em counts what each hand won or lost at the table, which adds up to the casino's cut. Winnings on hold, over the payout limit or more than a full bank could take, count on the day an admin releases them, on a line of their own. Free spins have a line of their own too. They count in the headline, but not in what the average player makes. A casino that has been logging for less than 30 days averages over the days it has.

## Fair play

The bot decides every card, roll, flip and wheel spin with a secure random source, and checks and pays every bet. At Slots it draws every reel's stop, and the lever's pull only changes how the reels spin, never where they stop. The page only animates what the bot decided, so a changed page can't change an outcome or a payout. At the Hold'em table each player's cards are sent only to them until the showdown, so no page, a watcher's included, ever holds another player's secret cards.

## Money log

Vegas saves every credit it moves: each bet, win, refund, held win, release, buy-in, top-up and cash-out, with the player's bank balance just before and just after. Each real Hold'em hand adds one row per player with their chips before and after, since chips won and lost at a table never touch the bank. Rows are kept for 90 days.

`[p]vegas history <player>` (admins, or the bot owner in global mode) lists one player's rows, newest first, with page buttons. When one row ends on a balance the next row doesn't start from, the difference moved outside Vegas (another cog, an admin's `[p]bank set`), and a warning line shows how much and between which times. If a log row ever fails to save, its move leaves the same kind of gap; the bot's log then has a `Couldn't log player <id>` error with that move's amount and balances, so check it before calling a gap someone else's doing. BankEvents with ExtendedEconomy's log shows every bank change on the bot; this log says which ones were Vegas and why.

For scripts and agents, the log is the `ledger` table in `<Red data folder>/cogs/Vegas/db.sqlite`:

| Column | What it holds |
|---|---|
| `id` | Row order; follows the order of the player's bank changes |
| `at` | Unix time (`datetime(at, 'unixepoch')` reads it as UTC) |
| `scope` | The casino the row belongs to: a server id, or 0 in global mode |
| `guild_id` | The server it happened in, 0 when unknown |
| `user_id` | The player's Discord id |
| `game` | `allin`, `blackjack`, `coin`, `craps`, `cups`, `dice`, `double`, `hilo`, `holdem`, `slots`, `war`, or `freespin` for the free daily spin; empty for a release |
| `action` | `bet`, `extra bet`, `win`, `returned`, `held`, `released`, `buy-in`, `top-up`, `cash-out`, `hand`, `wiped` (held winnings deleted by an admin resetting everything about the player) |
| `amount` | Credits moved; for a `hand`, the change in chips (negative is a loss) |
| `bank_before`, `bank_after` | Bank balance around the move; empty for a `hand` or `wiped` |
| `stack_before`, `stack_after` | Hold'em chips around a `hand`; empty otherwise |
| `note` | Why, when the action doesn't say: `payout limit`, `bank full`, `stood up`, `disconnected`, `table closed`, `crash refund`, `refund`, `war bet`, `won`, `gold spin`, a result like `push` or `surrender`, or `reset by <admin>` |

```sql
-- One player's last day
SELECT datetime(at, 'unixepoch') AS time, game, action, amount, bank_before, bank_after, stack_before, stack_after, note
FROM ledger WHERE user_id = 123456789012345678 AND at > strftime('%s', 'now', '-1 day') ORDER BY id;

-- Wins held as pending credits
SELECT datetime(at, 'unixepoch') AS time, user_id, game, amount, note FROM ledger WHERE action = 'held' ORDER BY id DESC LIMIT 50;
```

## What changed from the original

- **War.** Surrender now returns half the bet, where it used to return nothing. Going to war now takes the second bet it promised, and a win pays the stake with the multiplier plus the war bet back.
- **Craps.** The help text now matches what the code does: a come-out 7 pays stake x 3 x the multiplier, and the shooter gets exactly one more roll.
- **Payout limit.** The limit now compares the real total, with the multiplier and bonus, instead of the smaller number. A held win pays what was actually won, and several held wins add up instead of replacing each other.
- **Cooldowns.** The time left shown to a member with a cooldown reduction now has the reduction taken off, not added.
- **Memberships.** The 5 minute loop no longer crashes on a days requirement. Memberships given by hand stay put. Role requirements are kept by role id, so renaming a role breaks nothing, and renaming a membership keeps its players. A membership can also raise its players' max bets with a max bet multiplier. In global mode all the admin commands are owner-only.
- **Other.** Each table has its own deck. All In refuses a balance of 0. Switching modes no longer wipes data.

## Credits

Vegas is a rebuild of Redjumpman's Casino from [Jumper-Plugins](https://github.com/Redjumpman/Jumper-Plugins), the original this cog is based on. The background music, "High Roller Lounge", was made with Google's Lyria 3. The table sounds are from Kenney's Casino Audio (CC0). The font is Playfair Display, and the free spin's wheel has its digits from Alfa Slab One (both SIL Open Font License). The art was made with Codex image generation. Drawing uses PixiJS (MIT License).
