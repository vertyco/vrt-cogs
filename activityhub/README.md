# ActivityHub

ActivityHub gives your bot one Discord Activity (a game window that opens inside Discord) with a menu of games in it. Each game is its own cog. Install a game cog, load it, and it shows up in the menu. Nothing else to set up per game.

Discord only lets a bot have one Activity. ActivityHub is how one bot offers many games.

## Games included

Three small games come with the hub, so the menu works the moment it is set up:

- **Snake**: eat apples to grow longer and faster, and don't run into a wall or yourself.
- **Brick Breaker**: bounce the ball off your paddle, catch power-ups, and break every brick to clear the level.
- **2048**: slide matching tiles together to build bigger numbers.

Each one shows its controls before you start, pauses with Esc or P, and works with a keyboard, a mouse or a touch screen. Snake and Brick Breaker also pause by themselves when you click away from them.

Each one keeps every player's best score in each server. When a round ends, it shows that server's top 10 and where you stand. Scores are only saved when the game is played in a server, not in a DM.

Players can't fake a score by changing the game page. For Snake and 2048 the bot plays the whole round again from the player's moves and works out the score itself. For Brick Breaker it checks the bricks and levels against the level layouts and how long the round took.

Server admins and the bot owner can turn these games off like any other game.

## Payouts

The included games can pay players in your bot's currency for their scores, the way Neopets pays for its games. Game cogs that pay out (like Marble Munch) keep their own payout settings.

After a round, the player sees what their score is worth and a **Cash in** button. Each point pays a set rate, up to a most-per-cash-in, and each player gets a few cash-ins per game per day. Playing another round first gives that score up, so players save their cash-ins for their best rounds. Because every cash-in is capped, a player who fakes a score can't earn more than a strong honest player.

Server admins set this up from the gear button in each included game's top bar, which only they see. The gear shows between rounds: before a round's first move and on the results screen. It opens that game's payout settings: whether it pays out, the credits one point pays, the most one cash-in pays, and the cash-ins a day. Payouts start off, so no game pays until an admin turns it on. Cash-ins come back at midnight UTC. With a global bank every server shares one balance, so only the bot owner sees the gear, the owner's settings apply in every server, and the daily cash-ins count across servers.

## For players

- `/activities` opens the menu. `[p]activities` posts an **Open Activity Hub** button that does the same thing, and works even if slash commands aren't synced.
- Pick a game to play it. The game opens inside the menu, and its menu button brings you back.
- See who's playing what: a number bubble on each game people in your voice channel are playing, a people panel in every game, and **Join** to hop into a friend's game.
- **Settings** is the last item in the Orb theme's list, or the gear button in the Standard theme. **My look** picks the theme, the Orb theme's glow color, whether descriptions show, and whether the frame rate counter shows in the corner (on by default). Every change there saves by itself, and **Reset** goes back to the server's look until you undo it. It follows you to every server and every device.
- **My look** also has settings that are only ever yours, with no server default: **Games volume** turns every game down at once, on top of the game's own volume. **Less motion** calms the menu, and every game that has a calm version, even when your device doesn't ask for less motion. **Menu text size** makes the menu's text larger. In the Orb theme, **Menu music** turns off the background tracks and keeps the other menu sounds.
- **Arrange your games** the way you want them, like the home screen of a phone: press **Arrange** at the top of the menu (the button with the small squares), right-click a game, or rest a finger on one until it lifts. Drag a game by its dots to move it, and hold it over another one to make a folder. **New folder** lists every game with a switch, to fill a folder in one go, and **Edit folder** does the same for a folder you have. Folders can have a name of their own, and one that loses its last game is gone. The bar for the chosen game (on the robot arm's panel in the Orb theme) does the same with buttons, for anyone who doesn't drag: it moves the game earlier or later, puts it in a folder, and hides it from your menu. On a keyboard, Space picks a game up, the arrow keys move it, and Space puts it down again. Every change saves by itself. **Undo** takes it back, and **Reset** goes back to the menu everyone starts with, every game from A to Z. Both themes show the same arrangement, and it follows you to every server and every device. Games that are added later come last. A hidden game still opens from a launch button or a friend's **Join**, and shows dimmed while you arrange, so you can bring it back.
- There are two themes. **Orb**, the default, looks and moves like a 2001 console's dashboard: a glass orb with a glowing yellow core, gripped by claws, inside a wall of cells. Each game's icon sits in a glass pod on a ring around the orb, wired to a tab with its name, and shows in its own colors once it is selected. A see-through robot arm holds a panel with the selected game's picture and description beside the ring (above it on a phone held upright). Every move turns the panel on the arm, swings the claws and pans the wall behind, and opening or closing a folder flies from one menu to the other. A device without a working graphics chip gets a plainer orb that holds still. It has menu sounds for moves, buttons and opening things, over three background tracks that fade into each other (on by default, with a switch to turn them off and a volume slider under it that follows you to every device) and a glow color that colors the whole theme, green by default. In the Orb theme the arrow keys, the mouse wheel, or sliding a finger up and down the ring or across the screen move between games. On a phone or tablet the ring works like a picker wheel: the selected game sits in the middle, the games follow your finger, a flick keeps them spinning, and they come to rest on a whole game, while the panel fades from game to game instead of turning. A long list scrolls along the ring, and Settings is the last item instead of the gear button. When Discord says a phone is running hot, the Orb's moving background pauses until it cools, and a small thermometer in the header says why. **Standard** looks like Discord, and you pick its layout, color and background.
- If the bot's owner allows it, you can also play in a normal web browser: see [Playing in a normal web browser](#playing-in-a-normal-web-browser).

## For server admins

The server owner, and members with the Manage Server permission (or Red's admin role), see a **This server** tab in the settings, and a gear button in each included game's top bar for that game's payouts (see [Payouts](#payouts)). The tab sets the server's default look, theme included, which every member sees until they pick their own in **My look**, and turns games on or off. A game that is off can't be played in this server at all, and anyone playing it is stopped. Games the bot owner turned off for every server don't show up here.

They can also put the **Open Activity Hub** button on any message the bot sent in their server, like a welcome or rules message: `[p]activityhub pin <message link>` adds it, and `[p]activityhub unpin <message link>` takes it off. The message keeps its text, embeds and other buttons, and the button keeps working after the bot restarts. To give the button its own label, emoji or color, type them after the link: `[p]activityhub pin <message link> Play games emoji: 🎮 color: blurple` (colors: blurple, grey, green, red). Pin again with new ones to change a button that's already there; only the parts you type change. Add `game:` to pin a button that opens one game instead of the menu, like `[p]activityhub pin <message link> game: Snake`. It works for the bundled games and for games from other cogs, and `[p]activityhub unpin <message link> Snake` takes just that button off. If the cog that posted the message redraws its own buttons later, the pinned button goes away and needs pinning again.

The bot owner also sees a **Defaults** tab. It sets the look every server starts from, and turns games on or off in every server at once. A game the owner turns off leaves every menu, can't be played anywhere, and server admins can't turn it back on.

## Playing in a normal web browser

This is off until the bot owner turns it on (step 9 of the [setup](#setup-bot-owner)). While it is off, the hub's address only shows a preview outside Discord: the games open, but nothing is saved or paid out.

Once it is on, open the hub's address (like `https://games.example.com/`), press **Log in with Discord**, and play with your own Discord account. A game's own address (like `https://games.example.com/games/snake/`) works too: log in, and that game opens.

- **You play in one server.** Scores, payouts and which games are on belong to a server, so they do in a browser too. If you share one server with the bot, it's that one. If you share more, you pick one, and **Switch server** at the top changes it.
- **The same rules as inside Discord.** You need to be a member of the server who accepted its rules screen and may use Activities in at least one channel, and you can't be timed out or blocked from the bot. The bot looks again every 15 seconds, so a ban or a timeout also ends a game that is already open in a browser.
- **The same payouts.** Cash-ins from the browser and from Discord count together, so playing in both doesn't pay more.
- **No voice channel.** Seeing who's here, **Join** and inviting friends only work inside Discord. In a browser you are alone in your window, so a live game that friends play together in one window starts with only you.
- **Logging out.** **Log out** at the top does it. A login also ends after 12 hours, when the bot restarts, and when the bot owner turns this off. You can be logged in with ten browsers at once; one more ends the oldest login.

## Play log

The hub notes each time someone opens a game: the server, the game, whether they were on a phone or a computer, when they started and how long they played. Time with the Activity hidden or in the background doesn't count, and time in the menu isn't logged.

Server admins read the totals for their own server in the **Stats** tab of the menu's settings: plays, players, typical play length and the share on phones for each game, plus plays per day and the busiest hours. The bot owner can also pick any server, every server together, or plays outside servers.

The log stays on your bot, in `db.sqlite` in the hub's data folder. Nothing is sent anywhere else. Red's data deletion removes a user's plays.

## Setup (bot owner)

The cog hosts the menu and every game on a small web server. Discord loads it over HTTPS, so it needs a public address.

`[p]activityhub setup` walks through these same steps inside Discord, filled in with your bot's own address. `[p]activityhub view` shows the current settings at any time.

1. **Turn on Activities.** In the [Discord Developer Portal](https://discord.com/developers/applications), open your bot's application, go to **Activities > Settings** and enable Activities. Under **OAuth2**, add any redirect URL (for example `https://127.0.0.1`), since Discord requires one to exist.
2. **Give the bot its client secret.** Copy the client secret from the **OAuth2** page, run `[p]activityhub secret`, press **Set secret** and paste it in. The bot checks it with Discord before saving it. (`[p]set api activityhub client_secret,YOUR_SECRET` does the same without the check.)
3. **Expose the web server.** The cog listens on `127.0.0.1:8742` by default. Change it with `[p]activityhub webserver <host> <port>`. Put a tunnel (Cloudflare Tunnel) or an HTTPS reverse proxy (Caddy, nginx) in front of it, for example `https://games.example.com` pointing at `127.0.0.1:8742`. WebSockets must be allowed through it. [Getting a public HTTPS address](#getting-a-public-https-address) below walks through each way.
4. **Point Discord at it.** In **Activities > URL Mappings**, set the root mapping `/` to your public host without `https://` (for example `games.example.com`).
5. **Add the menu command.** `[p]slash enable activities`, then `[p]slash sync`.
6. **Open it in DMs and other servers (optional).** In the Developer Portal, go to **Installation**, tick **User Install**, save, then run `[p]slash sync`. Add the app to your own account with its install link (pick **Add to My Apps**), and Discord's app launcher offers the hub in DMs, group DMs and servers the bot isn't in. The sync makes the launcher's button and `/activities` work there; run it again whenever you change User Install. Until Discord verifies your app, only you and your app's developer team can open it outside the bot's servers. Out there, games that need a server (like Vegas) show a "Servers only" note instead of opening, and the included games play without saving scores or paying out.
7. **Check it.** `[p]activityhub check` goes through every step above and says which one is missing. It tests the URL mapping through Discord's own proxy, the same way players load the menu. Add your public host (`[p]activityhub check games.example.com`) to also test that address directly: it then says whether the name doesn't resolve, the connection is refused, or something else answers.
8. **Add more games (optional).** The included games are ready to play. To add more, install and load any cog made for ActivityHub (`[p]cog install <repo> <cog>`, then `[p]load <cog>`). `[p]activityhub games` lists what is installed with the Discord permissions (scopes) each game asks for, and why a game cog was refused if one was. Every game's scopes go into one Discord login, so a game asking for a scope Discord doesn't accept makes every player log in without the extra permissions. The games still open, the bot log names the game, and this list shows which game asks for what.
9. **Let players use a normal web browser (optional).** In the Developer Portal, go to **OAuth2 > Redirects**, add `https://games.example.com/hub/login/callback` with your own public host in it, and save. Then run `[p]activityhub browserplay on`. The bot finds your public host through the URL mapping, and says whether Discord accepts the address you added. If it can't find it, your proxy keeps the public host to itself: pass it on, like the `Host` line in the [nginx example](#d-nginx) does, or name it yourself (`[p]activityhub browserplay on games.example.com`). Discord compares it letter for letter, so copy it from the bot's reply if in doubt. When your public host changes, add its address in the portal and run the command again. [Playing in a normal web browser](#playing-in-a-normal-web-browser) says what players get. `[p]activityhub browserplay off` turns it off again and logs out everyone who plays in a browser.

The bot running this cog must be the same Discord application that has Activities turned on, because Discord only lets an app open its own Activity.

### Getting a public HTTPS address

Discord only opens the menu from a public `https://` address. Something has to take visits to that address and pass them to the bot's web server. Pick one of these four ways. The examples use `games.example.com` as the public host and the default `127.0.0.1:8742` as the bot's address: swap in your own.

Whatever you pick must let WebSockets through, since games use them for live play. All four ways below do.

**Bot in Docker?** Inside a container, `127.0.0.1` can't be reached from outside it. If the tunnel or proxy runs outside the container, run `[p]activityhub webserver 0.0.0.0 8742` and publish port 8742.

#### A. Cloudflare Tunnel (easiest to keep running)

A tunnel is a small program on the bot's machine that connects out to Cloudflare. Players reach Cloudflare, and Cloudflare passes them down the tunnel to the bot. Nothing on your network has to be opened, and Cloudflare handles HTTPS. You need a free Cloudflare account and a domain you own.

1. Make a free account at [Cloudflare](https://dash.cloudflare.com) and add your domain to it, so Cloudflare runs the domain's DNS.
2. In the Cloudflare dashboard, go to **Networking > Tunnels** and press **Create a tunnel**. Name it, like `activityhub`.
3. Pick your operating system. Cloudflare shows an install command: run it on the machine the bot runs on. It installs the tunnel and starts it with the machine.
4. Once the tunnel shows as connected, open its **Routes** tab, press **Add route** and pick **Published application**.
5. Subdomain: `games`. Domain: yours. Service URL: `http://127.0.0.1:8742`. Press **Add route**.

Your public host is now your subdomain plus domain, like `games.example.com`.

#### B. Quick test tunnel (no account, no domain)

Good for a first test only.

1. Install `cloudflared` from [Cloudflare's download page](https://developers.cloudflare.com/cloudflare-one/networks/connectors/cloudflare-tunnel/downloads/).
2. Run this on the machine the bot runs on:

   ```
   cloudflared tunnel --url http://127.0.0.1:8742
   ```

3. It prints an address like `https://some-random-words.trycloudflare.com`. The part after `https://` is your public host.

The address only works while that command runs. You get a new one every time it starts, and then the URL mapping (setup step 4) has to change too. For something that stays up, use A, C or D.

#### C. Caddy

Caddy is a web server that gets and renews its HTTPS certificate by itself.

1. Where your domain's DNS is managed, add an `A` record for `games.example.com` pointing at the bot machine's public IP address.
2. Open ports 80 and 443 to that machine (port forwarding on the router, and the firewall).
3. [Install Caddy](https://caddyserver.com/docs/install).
4. Put this in your Caddyfile:

   ```
   games.example.com {
       reverse_proxy 127.0.0.1:8742
   }
   ```

5. Start or reload Caddy. It passes WebSockets through on its own.

#### D. nginx

1. Point your domain's DNS at the bot's machine and open ports 80 and 443, like for Caddy.
2. Add a site like this:

   ```nginx
   server {
       listen 80;
       server_name games.example.com;

       location / {
           proxy_pass http://127.0.0.1:8742;
           proxy_http_version 1.1;
           proxy_set_header Upgrade $http_upgrade;
           proxy_set_header Connection "upgrade";
           proxy_set_header Host $host;
       }
   }
   ```

   The `Upgrade` and `Connection` lines are what let WebSockets through. Without them, live games can't connect.
3. Get a certificate with `sudo certbot --nginx -d games.example.com`. Certbot adds the HTTPS part to the site.

## Commands

`[p]activityhub pin` and `unpin` are for server admins (see [For server admins](#for-server-admins)). The rest are for the bot owner.

| Command | Does |
|---|---|
| `[p]activityhub pin <message link> [label] [game:] [emoji:] [color:]` | Adds an activities button to a message the bot sent, or changes how it looks. |
| `[p]activityhub unpin <message link> [game]` | Takes an activities button off a message the bot sent. |
| `[p]activityhub view` | Shows where the web server listens (and the default), whether it is running, whether a client secret is saved, whether players can log in from a normal web browser, and how many games are installed. |
| `[p]activityhub setup` | Walks through the whole setup page by page, including Cloudflare Tunnel, Caddy and nginx, filled in with your bot's own address. |
| `[p]activityhub webserver <host> <port>` | Saves where the web server listens and restarts it. The default is `127.0.0.1 8742`. |
| `[p]activityhub secret` | Opens a form for the client secret, checks it with Discord, saves it. |
| `[p]activityhub browserplay <on or off> [public host]` | Lets players log in [from a normal web browser](#playing-in-a-normal-web-browser), or stops that and logs them all out. Off by default. |
| `[p]activityhub check [public host]` | Checks every setup step, including the URL mapping through Discord, and says what to fix. |
| `[p]activityhub games` | Lists installed games (marking any you turned off) with the Discord scopes each asks for, and refused game cogs with the reason. |

## Making games

Any cog can add a game to the menu. [DEVELOPERS.md](DEVELOPERS.md) walks through it with a complete example, and covers testing a game's Python without Discord, multiplayer, showing who's playing what, uploads and sharing your game. [REFERENCE.md](REFERENCE.md) lists every field and call for looking things up.
