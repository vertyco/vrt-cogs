# ExtendedEconomy Changelog

## 0.9.0

- When the Vegas cog has its free daily spin turned on, the `payday` reply carries a green **Free spin** button for anyone whose spin is still waiting. It opens the casino at the wheel. Nothing changes without Vegas, or with a version of it from before the free spin.

Fixed:

- Reloading Red's Economy cog took the `payday` command away from this cog until it was reloaded too, so role bonuses stopped counting. It now takes the command back by itself.
