# Miner

Pickaxe in hand, fortune awaits

## [p]miner (Hybrid Command)

User commands<br/>

 - Usage: `[p]miner`
 - Slash Usage: `/miner`

## [p]rock (Hybrid Command)

Attempt to spawn a rock in this mining channel.<br/>

Bigger rocks sometimes show a weak spot or gem vein for 5 seconds. The first miner to click it gets a big hit or bonus gems.<br/>

 - Usage: `[p]rock`
 - Slash Usage: `/rock`
 - Checks: `ensure_db_connection`

### [p]miner notify (Hybrid Command)

Pick which rock types ping you when they spawn.<br/>

 - Usage: `[p]miner notify`
 - Slash Usage: `/miner notify`
 - Checks: `ensure_db_connection`

### [p]miner perks (Hybrid Command)

Spend stone, iron and gems on permanent pickaxe perks.<br/>

Iron and Steel pickaxes hold one perk, Carbide two, Diamond three.<br/>
A pickaxe that shatters or wears out loses its perks.<br/>

 - Usage: `[p]miner perks`
 - Slash Usage: `/miner perks`
 - Checks: `ensure_db_connection`

### [p]miner transfer (Hybrid Command)

Transfer resources to another miner.<br/>

 - Usage: `[p]miner transfer <user> <resource> <amount>`
 - Slash Usage: `/miner transfer <user> <resource> <amount>`
 - Checks: `ensure_db_connection`

### [p]miner inventory (Hybrid Command)

View your stats.<br/>

 - Usage: `[p]miner inventory [user=None]`
 - Slash Usage: `/miner inventory [user=None]`
 - Aliases: `inv`
 - Checks: `ensure_db_connection`

### [p]miner guide (Hybrid Command)

Send an in-game guide covering the core loop, spawns, overswing, and repairs.<br/>

 - Usage: `[p]miner guide`
 - Slash Usage: `/miner guide`
 - Checks: `ensure_db_connection`

### [p]miner trade (Hybrid Command)

Trade resources with another miner.<br/>

 - Usage: `[p]miner trade <user>`
 - Slash Usage: `/miner trade <user>`
 - Checks: `ensure_db_connection`

### [p]miner leaderboard (Hybrid Command)

View the leaderboard.<br/>

 - Usage: `[p]miner leaderboard [local=True]`
 - Slash Usage: `/miner leaderboard [local=True]`
 - Aliases: `lb`
 - Checks: `ensure_db_connection`

### [p]miner upgrade (Hybrid Command)

Upgrade your mining tool if you have enough resources (with confirmation).<br/>

 - Usage: `[p]miner upgrade`
 - Slash Usage: `/miner upgrade`
 - Checks: `ensure_db_connection`

### [p]miner convert (Hybrid Command)

Convert resources to economy credits (if enabled).<br/>

**Arguments:**<br/>
`resource`: The type of resource to convert (stone, iron, gems).<br/>
`amount`: The amount of the resource to convert.<br/>

 - Usage: `[p]miner convert <resource> <amount>`
 - Slash Usage: `/miner convert <resource> <amount>`
 - Checks: `ensure_db_connection`

### [p]miner repair (Hybrid Command)

Repair your pickaxe.<br/>

 - Usage: `[p]miner repair [confirm=False]`
 - Slash Usage: `/miner repair [confirm=False]`
 - Checks: `ensure_db_connection`

## [p]minerlb (Hybrid Command)

View the leaderboard.<br/>

 - Usage: `[p]minerlb [local=True]`
 - Slash Usage: `/minerlb [local=True]`
 - Checks: `ensure_db_connection`

## [p]minerdb

Database Commands<br/>

 - Usage: `[p]minerdb`
 - Restricted to: `BOT_OWNER`

### [p]minerdb postgres

Set the Postgres connection info<br/>

 - Usage: `[p]minerdb postgres`

### [p]minerdb nukedb

Delete the database for this cog and reinitialize it<br/>

THIS CANNOT BE UNDONE!<br/>

 - Usage: `[p]minerdb nukedb <confirm>`
 - Checks: `ensure_db_connection`

### [p]minerdb diagnose

Check the database connection<br/>

 - Usage: `[p]minerdb diagnose`

## [p]minerset

Admin commands<br/>

 - Usage: `[p]minerset`
 - Restricted to: `ADMIN`

### [p]minerset toggle

Toggle active mining channels (threads can't be used)<br/>

 - Usage: `[p]minerset toggle <channel>`
 - Checks: `ensure_db_connection`

### [p]minerset channelcooldown

Toggle a separate `/rock` cooldown for each mining channel<br/>

When off, all mining channels in the server share one cooldown.<br/>
The bot owner has to allow this first with `[p]minerdb allowchannelcooldown`.<br/>

 - Usage: `[p]minerset channelcooldown`
 - Checks: `ensure_db_connection`

### [p]minerset spawn

Spawn a new mining rock in the specified channel.<br/>

 - Usage: `[p]minerset spawn <channel> <rock_type>`
 - Restricted to: `BOT_OWNER`
 - Checks: `ensure_db_connection`

### [p]minerdb cooldown

Set global `/rock` cooldown in seconds.<br/>

Each server and each player has their own timer of this length. Servers using<br/>
`[p]minerset channelcooldown` have a timer for each mining channel instead of one for the server.<br/>

 - Usage: `[p]minerdb cooldown <seconds>`
 - Restricted to: `BOT_OWNER`
 - Checks: `ensure_db_connection`

### [p]minerdb allowchannelcooldown

Toggle whether servers can give each mining channel its own `/rock` cooldown.<br/>

While this is off, every server uses one shared cooldown, even if it turned on<br/>
`[p]minerset channelcooldown` earlier.<br/>

 - Usage: `[p]minerdb allowchannelcooldown`
 - Restricted to: `BOT_OWNER`
 - Checks: `ensure_db_connection`

### [p]minerset convertratio

Set the conversion ratio for a resource.<br/>

**Examples:**<br/>
- `[p]minerset convertratio stone 20` (20 stone = 1 credit)<br/>
- `[p]minerset convertratio iron 5` (5 iron = 1 credit)<br/>
- `[p]minerset convertratio gems 0.1` (1 gem = 10 credits)<br/>

 - Usage: `[p]minerset convertratio <resource> <ratio>`
 - Checks: `ensure_db_connection`

### [p]minerset view

View active mining channels<br/>

 - Usage: `[p]minerset view`
 - Checks: `ensure_db_connection`

### [p]minerset toggleconvert

Toggle resource conversion on/off.<br/>

 - Usage: `[p]minerset toggleconvert`
 - Checks: `ensure_db_connection`

