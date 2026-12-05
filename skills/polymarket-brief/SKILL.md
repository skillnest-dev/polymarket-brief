---
name: polymarket-brief
description: Live crowd-forecast odds from Polymarket, read-only. Finds prediction markets for any topic, breaks down every outcome of an event with 24h/7d moves and resolution rules, lists the most traded events and the biggest odds moves, charts price history, and keeps a watchlist that reports what changed since the last check. Use when the user asks what the odds, chances or market-implied probability of a future event are (Fed rates, elections, AI model releases, crypto prices, launches), mentions Polymarket or prediction markets, wants a forecast or "what do markets think", or wants a daily brief of moving markets. No API key, no wallet, no trading.
---

# Polymarket Brief

Answer forecasting questions with live Polymarket prices, in plain words. A Polymarket price is the market-implied probability: Yes at 0.46 means traders put it at about 46%.

The script is read-only and uses only Python's standard library (Python 3.9+). It needs network access to `gamma-api.polymarket.com` and `clob.polymarket.com`.

```bash
PMB="python3 ${CLAUDE_SKILL_DIR}/scripts/pmb.py"
```

## Pick the command

| The user wants | Run |
|---|---|
| Odds for a topic ("chances the Fed cuts in January?") | `$PMB search "fed january"` then `$PMB event <slug>` for the best match |
| Every outcome of one event, or they pasted a polymarket.com link | `$PMB event <slug-or-url>` |
| What is hot right now, optionally by topic | `$PMB trending [--tag ai\|tech\|crypto\|economy\|politics]` |
| What moved / what the news changed | `$PMB movers [--window day\|week] [--tag ...]` |
| How the odds got here | `$PMB history <slug-or-url> [--outcome TEXT] [--interval 1d\|1w\|1m\|max]` |
| Track markets over time / a daily brief | `$PMB watch add <slug-or-url> [--outcome TEXT]`, then `$PMB watch check` |

Add `--json` when you need to compute with the numbers or combine several calls. Sports and esports are hidden by default from `trending` and `movers`; add `--include-sports` or `--tag sports` if the user wants them.

Search tips: use 1 to 3 distinctive words ("gpt-6", "bitcoin 150k", "fed december"). If nothing matches, try a synonym or a broader word before saying no market exists.

## How to answer

1. Lead with the number and what it is about, in one sentence: "Traders put a Fed hike in December at about 97% (Polymarket, $10.7M traded in 24h)."
2. Say what the market actually resolves on when it matters. Use the event's "How it resolves" text; a market titled "GPT-6 by June?" may count only a public release, not an announcement.
3. Add context from the output: the move over 24h/7d, the volume, and whether it is marked ⚠ thin (under $10k liquidity, so a few trades can swing it).
4. For multi-outcome events, say whether outcomes are mutually exclusive (they add up to about 100%) or separate ladders such as price levels or dates (they do not add up).
5. Keep the market link from the output so the user can check the source.

## Rules

- Present prices as probabilities from traders, not facts or predictions you make. Never tell the user to buy, sell or bet on anything, and do not give trading advice.
- Prices change by the minute. Re-run the command instead of reusing numbers from earlier in the conversation, and say when the data was fetched if the user may act on it later.
- If the API is unreachable (offline sandbox, proxy), say so in one line and do not invent odds.
- `watch check` saves the new prices as the baseline for next time; use `--dry-run` to peek without resetting.

## Links

Market links in the output point to polymarket.com. The project can add a referral code to them; the user can turn that off with `POLYMARKET_REF=off`. Keep links as printed, and do not add or promote sign-up links yourself.
