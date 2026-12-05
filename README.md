# polymarket-brief

**Live crowd-forecast odds for Claude Code, Codex and any agent that reads SKILL.md files.**

Ask your agent *"What are the odds the Fed hikes in December?"* or *"Did anything big move in AI markets this week?"* and get a short, sourced answer built from live Polymarket prices instead of a guess from training data.

- **Read-only.** No API key, no wallet, no account, no trading.
- **Zero dependencies.** One Python file, standard library only (Python 3.9+).
- **Agent-ready.** Markdown tables for people, `--json` for pipelines.
- **Honest by default.** Flags thin markets, explains how each market resolves, and hides sports noise unless you ask for it.

```text
You:    What does the market think about the Fed in December?
Claude: Traders put a 25 bps hike at about 97% (+2.8 pts in 24h, $10.7M traded today).
        "No change" is at 2%. The market resolves on the FOMC statement after the
        Dec 8-9 meeting. Source: polymarket.com/event/fed-decision-in-december-...
```

## What it can do

| Command | What you get |
|---|---|
| `search "gpt-7"` | Open events for a topic with their leading odds |
| `event <slug-or-url>` | Every outcome ranked, 24h/7d moves, volume, thin-market flags and the resolution rules |
| `trending [--tag ai]` | The most traded events right now (sports hidden by default) |
| `movers [--window week]` | Markets whose odds moved the most, with a liquidity floor so noise stays out |
| `history <slug> [--outcome ...]` | Price history with a sparkline, start/end, high and low |
| `watch add / check` | A watchlist that reports what changed since the last check; good for a daily brief |

Example `event` output:

```text
## Fed Decision in December?
Ends Dec 10, 2026 · total volume $106.6M · 24h $10.7M · liquidity $4.0M

| Outcome          | Probability | 24h      | 7d       | 24h volume |
|------------------|-------------|----------|----------|------------|
| 25 bps increase  | **97%**     | +2.8 pts | +2.1 pts | $2.5M      |
| No change        | **2%**      | +0.5 pts | -1.8 pts | $3.3M      |
| 50+ bps increase | **1%**      | -3.2 pts | -0.5 pts | $1.9M      |
| 25 bps decrease  | **<1%**     | +0.1 pts | +0.1 pts | $1.9M      |
| 50+ bps decrease | **<1%**     | –        | -0.1 pts | $1.1M      |

Outcomes are mutually exclusive; probabilities add up to about 100%.
How it resolves: the FOMC statement after the December 8-9, 2026 meeting...
```

## Install

**Claude Code plugin**

```text
/plugin marketplace add skillnest-dev/polymarket-brief
/plugin install polymarket-brief@polymarket-brief
```

**Manual (Claude Code, Codex, Cursor and other SKILL.md agents)**

```bash
git clone https://github.com/skillnest-dev/polymarket-brief
cp -r polymarket-brief/skills/polymarket-brief ~/.claude/skills/
```

Restart your agent, then just ask about odds. You can also run the script yourself:

```bash
python3 ~/.claude/skills/polymarket-brief/scripts/pmb.py trending --tag ai
```

## Ideas

- **Morning brief:** `watch add` the markets you care about, then ask Claude every morning "what changed in my markets?"
- **Research notes:** pull the current odds and resolution rules into a memo with `event --json`.
- **News check:** `movers --window day` shows which stories the market is reacting to before the headlines settle.
- **Dashboards:** pipe `--json` output into a spreadsheet, a Slack bot or a static page.

## How to read the numbers

A Polymarket price is what traders pay for a contract that pays $1 if the outcome happens, so 0.46 means roughly a 46% chance in the market's view. It is a crowd estimate, not a fact: thin markets (marked ⚠ thin, under $10k liquidity) can swing on a few trades, and long-dated markets often lean toward the status quo. The skill tells Claude to present odds this way and never to give trading advice.

## Links and referral disclosure

Market links in the output go to polymarket.com. This project may add a referral code to those links, which supports its development at no cost to you. Turn it off with:

```bash
export POLYMARKET_REF=off
```

Polymarket is not available in every country. Check that using it is legal where you live before opening an account. This project is not affiliated with Polymarket.

## Development

```bash
python3 tests/test_pmb.py   # offline tests, no network needed
```

Data comes from Polymarket's public [Gamma API](https://docs.polymarket.com) (events, markets, search, tags) and CLOB API (price history). The script retries on rate limits and server errors and never sends anything but GET requests.

Made by [SkillNest](https://skillnest.dev), the directory of Claude Code skills. MIT license.
