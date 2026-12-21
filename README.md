# tpci-tracker

Posts Limitless (TPCi) tournament results to the MP Pokemon / Team Nakayoshi group through its own bot.

- Regional, International and Champions League events: one message with the event link.
- Limitless Online events with more than 64 players: the winner's decklist and matchups.

## Setup

1. Repository secret `TPCI_BOT_TOKEN` holds the BotFather token (Settings > Secrets and variables > Actions).
2. The bot is an admin in the group with permission to post.
3. Scheduled run: daily at 11:30pm Singapore time. Manual runs default to dry run.

## Status

First draft. The dry run still needs to confirm the Limitless page structure before any real posting.
