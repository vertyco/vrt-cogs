# Changelog

## 0.8.0

- Added two ArkTools playtime commands for suggestions, matching ArkTools' `[p]pollvotetime` and `[p]pollvotefilter` (mods or Manage Server, Vertyco and Arkon bots only, needs ArkTools loaded):
  - `[p]ideavotetime <number> [cluster] [use_maptime]` shows the total playtime hours of a suggestion's upvoters and of its downvoters. A cluster limits it to players whose last server is in that cluster (or, with `use_maptime`, to map time on that cluster); `use_maptime` counts only this wipe's playtime. Use `none` as the cluster to get this wipe on all clusters. It never changes votes.
  - `[p]ideavotefilter <number> <cluster> [this_wipe] [remove]` recounts the upvotes and downvotes keeping only voters whose last server is in the cluster; `this_wipe` also requires the voter to have played this wipe. With `remove` set to true it also takes the votes that fail the filter off the suggestion, updates the vote stats of those voters and the author, refreshes the vote buttons, and the report says how many were removed.
