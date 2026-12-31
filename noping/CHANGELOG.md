# NoPing Changelog

## 1.1.0

- **New**: Block pings to a role with `[p]nopingset add <role>`, and allow them again with `[p]nopingset remove <role>`. Only pings to the role itself are blocked, so its members can still be pinged one by one. Blocked roles show in `[p]nopingset view` and `[p]nopingset settings` (#277).
- **Fix**: When NoPing takes over an older "No Ping" AutoMod rule, it now keeps the roles in that rule. Before, it dropped them, and it deleted the rule if it held only roles.
- **Fix**: NoPing no longer takes over an AutoMod rule just because its name contains "no ping". The rule must also block a user or role ping, so a rule like "No Ping Spam" is no longer overwritten or deleted.
- **Fix**: `[p]nopingset add` and `[p]nopingset remove` now say so when the AutoMod rules can't be updated, instead of reporting success.
