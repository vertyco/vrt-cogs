# ExtendedEconomy Changelog

## 0.9.1

- In a private thread, the `payday` reply no longer carries the **Free spin** button, because Discord never opens games there and every press failed. Someone whose spin is still waiting gets a line saying so instead, and that Vegas opens in a normal text channel. Everywhere else the button is unchanged.

## 0.9.0

- When the Vegas cog has its free daily spin turned on, the `payday` reply carries a green **Free spin** button for anyone whose spin is still waiting. It opens the casino at the wheel. Nothing changes without Vegas, or with a version of it from before the free spin.

Fixed:

- Reloading Red's Economy cog took the `payday` command away from this cog until it was reloaded too, so role bonuses stopped counting. It now takes the command back by itself.
