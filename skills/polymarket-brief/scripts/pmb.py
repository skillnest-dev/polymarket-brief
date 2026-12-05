#!/usr/bin/env python3
"""polymarket-brief: read-only Polymarket data for AI agents.

Turns Polymarket's public APIs into short, decision-ready briefs:
search, event breakdowns, trending, biggest movers, price history and a
watchlist that reports what changed since the last check.

Standard library only. No API key, no wallet, no trading.

  pmb.py search "fed rate"            find open markets for a topic
  pmb.py event <slug-or-url>          every outcome of one event + resolution rules
  pmb.py trending [--tag ai]          most traded events right now
  pmb.py movers [--window day|week]   markets whose odds moved the most
  pmb.py history <slug-or-url>        price history with a sparkline
  pmb.py watch add|rm|list|check      track markets between runs

Every command accepts --json for machine-readable output.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

__version__ = "1.0.0"

GAMMA = "https://gamma-api.polymarket.com"
CLOB = "https://clob.polymarket.com"
SITE = "https://polymarket.com"
UA = f"polymarket-brief/{__version__} (+https://github.com/skillnest-dev/polymarket-brief)"

# Referral support for this project. Leave empty to add nothing to links.
# POLYMARKET_REF overrides it: a query string such as "via=name" is added to
# every market link; a full https:// URL is shown once as a footer link;
# "off" disables both.
DEFAULT_REF = ""

NOISE_TAGS = ("sports", "esports")  # hidden unless --include-sports
THIN_LIQUIDITY = 10_000  # USD; below this, odds move on small trades
WATCH_FILE = Path(os.environ.get("PMB_WATCH_FILE") or Path.home() / ".cache" / "polymarket-brief" / "watch.json")


class PMBError(Exception):
    pass


# ---------------------------------------------------------------- HTTP

def http_get(base: str, path: str, params: dict | None = None):
    """GET JSON. Lists in params become repeated keys (slug=a&slug=b)."""
    query = urllib.parse.urlencode({k: v for k, v in (params or {}).items() if v is not None}, doseq=True)
    url = f"{base}{path}" + (f"?{query}" if query else "")
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=20) as resp:
                return json.loads(resp.read().decode("utf-8"))
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            if e.code in (429, 500, 502, 503, 504) and attempt < 2:
                time.sleep(1.5 * (attempt + 1))
                continue
            raise PMBError(f"Polymarket API returned HTTP {e.code} for {path}") from e
        except urllib.error.URLError as e:
            if attempt < 2:
                time.sleep(1.0)
                continue
            raise PMBError(f"Cannot reach {base} ({e.reason}). Check the network or proxy.") from e
    raise PMBError(f"Polymarket API did not answer for {path}")


_tag_ids: dict[str, int | None] = {}


def tag_id(slug: str) -> int | None:
    if slug not in _tag_ids:
        try:
            data = http_get(GAMMA, f"/tags/slug/{urllib.parse.quote(slug)}")
            _tag_ids[slug] = int(data["id"]) if data and data.get("id") is not None else None
        except (PMBError, ValueError, KeyError, TypeError):
            _tag_ids[slug] = None
    return _tag_ids[slug]


# ---------------------------------------------------------------- parsing

def _json_list(v) -> list:
    if isinstance(v, list):
        return v
    if isinstance(v, str) and v.strip().startswith("["):
        try:
            return json.loads(v)
        except ValueError:
            return []
    return []


def _num(v) -> float | None:
    try:
        return None if v is None or v == "" else float(v)
    except (TypeError, ValueError):
        return None


def parse_market(m: dict) -> dict:
    outcomes = [str(o) for o in _json_list(m.get("outcomes"))]
    prices = [_num(p) for p in _json_list(m.get("outcomePrices"))]
    tokens = [str(t) for t in _json_list(m.get("clobTokenIds"))]
    yes_no = [o.lower() for o in outcomes] == ["yes", "no"]
    events = m.get("events") or []
    return {
        "question": m.get("question") or "",
        "label": m.get("groupItemTitle") or m.get("question") or "",
        "slug": m.get("slug") or "",
        "event_slug": events[0].get("slug") if events else None,
        "event_title": events[0].get("title") if events else None,
        "outcomes": outcomes,
        "prices": prices,
        "tokens": tokens,
        "yes_no": yes_no,
        "prob": prices[0] if prices else None,  # Yes, or first outcome
        "change_day": _num(m.get("oneDayPriceChange")),
        "change_week": _num(m.get("oneWeekPriceChange")),
        "volume": _num(m.get("volumeNum")) if m.get("volumeNum") is not None else _num(m.get("volume")),
        "volume_24h": _num(m.get("volume24hr")) or 0.0,
        "liquidity": _num(m.get("liquidityNum")) if m.get("liquidityNum") is not None else _num(m.get("liquidity")),
        "end": m.get("endDate"),
        "closed": bool(m.get("closed")),
        "tags": [t.get("slug") for t in (m.get("tags") or []) if isinstance(t, dict)],
    }


def is_open(p: dict) -> bool:
    return not p["closed"] and p["prob"] is not None


def resolved_outcome(p: dict) -> str | None:
    for o, price in zip(p["outcomes"], p["prices"]):
        if price is not None and price >= 0.99:
            return o
    return None


# ---------------------------------------------------------------- formatting

def pct(p: float | None) -> str:
    if p is None:
        return "n/a"
    if p < 0.01:
        return "<1%"
    if p > 0.99:
        return ">99%"
    return f"{p * 100:.0f}%"


def pts(c: float | None) -> str:
    if c is None:
        return "–"
    v = c * 100
    if abs(v) < 0.05:
        return "0"
    return f"{v:+.1f} pts" if abs(v) < 10 else f"{v:+.0f} pts"


def money(v: float | None) -> str:
    if v is None:
        return "n/a"
    for unit, div in (("B", 1e9), ("M", 1e6), ("k", 1e3)):
        if abs(v) >= div:
            return f"${v / div:.1f}{unit}"
    return f"${v:.0f}"


def day(iso: str | None) -> str:
    if not iso:
        return "n/a"
    try:
        d = datetime.fromisoformat(iso.replace("Z", "+00:00"))
        return d.strftime("%b %d, %Y").replace(" 0", " ")
    except ValueError:
        return iso[:10]


def cell(s: str) -> str:
    return str(s).replace("|", "/").replace("\n", " ").strip()


def ref_value() -> str:
    v = os.environ.get("POLYMARKET_REF")
    v = DEFAULT_REF if v is None else v
    return "" if v.strip().lower() in ("", "off", "0", "false", "none") else v.strip()


def link(event_slug: str | None, market_slug: str | None = None) -> str:
    if event_slug:
        url = f"{SITE}/event/{event_slug}"
    elif market_slug:
        url = f"{SITE}/market/{market_slug}"
    else:
        return SITE
    ref = ref_value()
    if ref and "=" in ref and not ref.startswith("http"):
        url += ("&" if "?" in url else "?") + ref.lstrip("?&")
    return url


def footer() -> str:
    line = "_Polymarket prices are market-implied probabilities (what traders pay), not guarantees. Thin markets move on small trades._"
    ref = ref_value()
    if ref.startswith("http"):
        line += f"\n_Explore more markets: {ref} (referral link that supports this skill)_"
    return line


def thin(p: dict) -> bool:
    return p["liquidity"] is not None and p["liquidity"] < THIN_LIQUIDITY


def summary_line(markets: list[dict], top: int = 3) -> str:
    opened = [p for p in markets if is_open(p)]
    if not opened:
        return "no open markets"
    if len(opened) == 1:
        p = opened[0]
        if p["yes_no"]:
            return f"Yes {pct(p['prob'])}"
        return " · ".join(f"{o} {pct(pr)}" for o, pr in zip(p["outcomes"], p["prices"]))
    best = sorted(opened, key=lambda p: -(p["prob"] or 0))[:top]
    more = len(opened) - len(best)
    return " · ".join(f"{cell(p['label'])} {pct(p['prob'])}" for p in best) + (f" · +{more} more" if more > 0 else "")


# ---------------------------------------------------------------- input helpers

def slug_from(arg: str) -> tuple[str, str | None]:
    """Accepts a slug or a polymarket.com URL. Returns (slug, market_slug_or_None)."""
    arg = arg.strip()
    m = re.search(r"polymarket\.com/(event|market)/([^/?#]+)(?:/([^/?#]+))?", arg)
    if m:
        if m.group(1) == "market":
            return m.group(2), m.group(2)
        return m.group(2), m.group(3)
    return arg.strip("/"), None


def load_event(arg: str) -> tuple[dict, str | None]:
    slug, market_slug = slug_from(arg)
    ev = http_get(GAMMA, f"/events/slug/{urllib.parse.quote(slug)}")
    if ev:
        return ev, market_slug
    mk = http_get(GAMMA, f"/markets/slug/{urllib.parse.quote(slug)}")
    if mk:
        evs = mk.get("events") or []
        if evs and evs[0].get("slug"):
            ev = http_get(GAMMA, f"/events/slug/{urllib.parse.quote(evs[0]['slug'])}")
            if ev:
                return ev, mk.get("slug")
        return {"title": mk.get("question"), "slug": None, "markets": [mk], "description": mk.get("description")}, mk.get("slug")
    hits = http_get(GAMMA, "/public-search", {"q": slug.replace("-", " "), "limit_per_type": 1, "events_status": "active"}) or {}
    if hits.get("events"):
        return hits["events"][0], None
    raise PMBError(f'No Polymarket event or market found for "{arg}". Try: pmb.py search "<words>"')


def pick_market(markets: list[dict], market_slug: str | None, outcome: str | None) -> dict:
    opened = [p for p in markets if is_open(p)] or markets
    if market_slug:
        for p in markets:
            if p["slug"] == market_slug:
                return p
    if outcome:
        q = outcome.lower()
        hits = [p for p in opened if q in p["label"].lower() or q in p["question"].lower()]
        if not hits:
            labels = ", ".join(p["label"] for p in opened[:12])
            raise PMBError(f'No outcome matching "{outcome}". Options: {labels}')
        return hits[0]
    return max(opened, key=lambda p: (p["volume_24h"], p["prob"] or 0))


def resolution_note(text: str | None, limit: int = 420) -> str:
    if not text:
        return ""
    t = re.sub(r"\s+", " ", text).strip()
    if len(t) <= limit:
        return t
    cut = t[:limit]
    end = max(cut.rfind(". "), cut.rfind("? "))
    return (cut[: end + 1] if end > limit * 0.5 else cut.rsplit(" ", 1)[0] + "…")


def exclude_ids(include_sports: bool) -> list[int]:
    if include_sports:
        return []
    return [i for i in (tag_id(s) for s in NOISE_TAGS) if i is not None]


# ---------------------------------------------------------------- commands

def cmd_search(a) -> dict:
    data = http_get(GAMMA, "/public-search", {
        "q": a.query,
        "limit_per_type": a.limit,
        "events_status": None if a.closed else "active",
    }) or {}
    rows = []
    for ev in data.get("events") or []:
        ms = [parse_market(m) for m in ev.get("markets") or []]
        rows.append({
            "title": ev.get("title"), "slug": ev.get("slug"), "end": ev.get("endDate"),
            "volume_24h": _num(ev.get("volume24hr")) or 0.0, "liquidity": _num(ev.get("liquidity")),
            "closed": bool(ev.get("closed")), "summary": summary_line(ms), "url": link(ev.get("slug")),
            "markets": [{k: p[k] for k in ("label", "slug", "prob", "change_day", "closed")} for p in ms],
        })
    total = (data.get("pagination") or {}).get("totalResults")
    out = {"query": a.query, "total": total, "events": rows}
    if not a.json:
        if not rows:
            print(f'No open Polymarket events match "{a.query}". Try fewer or broader words, or --closed.')
            return out
        print(f'## Polymarket: "{a.query}"' + (f" ({total} event{'s' if total != 1 else ''}, showing {len(rows)})" if total else "") + "\n")
        print("| Event | Current odds | 24h volume | Ends |")
        print("|---|---|---|---|")
        for r in rows:
            flag = " (closed)" if r["closed"] else ""
            print(f"| [{cell(r['title'])}]({r['url']}){flag} | {cell(r['summary'])} | {money(r['volume_24h'])} | {day(r['end'])} |")
        print("\nFor every outcome of one event: `pmb.py event <slug>`\n")
        print(footer())
    return out


def cmd_event(a) -> dict:
    ev, _ = load_event(a.event)
    ms = [parse_market(m) for m in ev.get("markets") or []]
    opened = sorted([p for p in ms if is_open(p)], key=lambda p: -(p["prob"] or 0))
    settled = [p for p in ms if p["closed"]]
    neg_risk = bool(ev.get("negRisk") or ev.get("enableNegRisk"))
    total = sum(p["prob"] or 0 for p in opened)
    out = {
        "title": ev.get("title"), "slug": ev.get("slug"), "url": link(ev.get("slug")),
        "end": ev.get("endDate"), "volume": _num(ev.get("volume")), "volume_24h": _num(ev.get("volume24hr")),
        "liquidity": _num(ev.get("liquidity")), "mutually_exclusive": neg_risk,
        "resolution": resolution_note(ev.get("description"), 1200 if a.json else 420),
        "outcomes": [{k: p[k] for k in ("label", "question", "slug", "outcomes", "prices", "prob", "change_day", "change_week", "volume_24h", "liquidity")} | {"thin": thin(p)} for p in opened],
        "resolved": [{"label": p["label"], "result": resolved_outcome(p)} for p in settled],
    }
    if a.json:
        return out
    print(f"## [{cell(ev.get('title') or 'Polymarket event')}]({out['url']})\n")
    print(f"Ends {day(out['end'])} · total volume {money(out['volume'])} · 24h {money(out['volume_24h'])} · liquidity {money(out['liquidity'])}\n")
    if not opened:
        print("No open markets in this event.")
    elif len(opened) == 1 and not opened[0]["yes_no"]:
        p = opened[0]
        print("| Outcome | Probability |\n|---|---|")
        for o, pr in zip(p["outcomes"], p["prices"]):
            print(f"| {cell(o)} | {pct(pr)} |")
    else:
        print("| Outcome | Probability | 24h | 7d | 24h volume |")
        print("|---|---|---|---|---|")
        for p in opened[: a.limit]:
            label = cell(p["label"]) + (" ⚠ thin" if thin(p) else "")
            print(f"| {label} | **{pct(p['prob'])}** | {pts(p['change_day'])} | {pts(p['change_week'])} | {money(p['volume_24h'])} |")
        if len(opened) > a.limit:
            print(f"\n…and {len(opened) - a.limit} smaller outcomes (use --limit).")
        if len(opened) > 1:
            if neg_risk:
                print(f"\nOutcomes are mutually exclusive; probabilities add up to about {total * 100:.0f}%.")
            else:
                print("\nEach row is its own yes/no market (for example price levels or deadlines), so they do not add up to 100%.")
    if settled:
        done = [f"{cell(r['label'])}: {r['result'] or 'settled'}" for r in out["resolved"]][:8]
        print("\nAlready resolved: " + "; ".join(done) + ("…" if len(settled) > 8 else ""))
    if out["resolution"]:
        print(f"\n**How it resolves:** {out['resolution']}")
    print("\n" + footer())
    return out


def cmd_trending(a) -> dict:
    params = {"active": "true", "closed": "false", "archived": "false", "order": "volume24hr",
              "ascending": "false", "limit": a.limit}
    if a.tag:
        params["tag_slug"] = a.tag
        if a.tag.lower() in NOISE_TAGS:
            a.include_sports = True
    ex = exclude_ids(a.include_sports)
    if ex:
        params["exclude_tag_id"] = ex
    events = http_get(GAMMA, "/events", params) or []
    rows = []
    for ev in events:
        ms = [parse_market(m) for m in ev.get("markets") or []]
        rows.append({"title": ev.get("title"), "slug": ev.get("slug"), "url": link(ev.get("slug")),
                     "volume_24h": _num(ev.get("volume24hr")) or 0.0, "end": ev.get("endDate"),
                     "summary": summary_line(ms, 2)})
    out = {"tag": a.tag, "events": rows}
    if not a.json:
        scope = f" in #{a.tag}" if a.tag else (" (sports hidden)" if ex else "")
        print(f"## Most traded on Polymarket right now{scope}\n")
        if not rows:
            print(f'Nothing found. Check the tag (examples: {", ".join(COMMON_TAGS)}).')
            return out
        print("| # | Event | Leading odds | 24h volume | Ends |\n|---|---|---|---|---|")
        for i, r in enumerate(rows, 1):
            print(f"| {i} | [{cell(r['title'])}]({r['url']}) | {cell(r['summary'])} | {money(r['volume_24h'])} | {day(r['end'])} |")
        print("\n" + footer())
    return out


def cmd_movers(a) -> dict:
    params = {"closed": "false", "order": "volume24hr", "ascending": "false", "limit": 300, "include_tag": "true"}
    if a.tag:
        tid = tag_id(a.tag)
        if tid is None:
            raise PMBError(f'Unknown tag "{a.tag}". Examples: {", ".join(COMMON_TAGS)}')
        params["tag_id"] = tid
        params["related_tags"] = "true"
    raw = http_get(GAMMA, "/markets", params) or []
    key = "change_week" if a.window == "week" else "change_day"
    hide = set() if (a.include_sports or (a.tag and a.tag.lower() in NOISE_TAGS)) else set(NOISE_TAGS)
    rows = []
    for m in raw:
        p = parse_market(m)
        if not is_open(p) or p[key] is None:
            continue
        if hide and hide.intersection(p["tags"]):
            continue
        if (p["liquidity"] or 0) < a.min_liquidity:
            continue
        if p["prob"] is not None and (p["prob"] <= 0.002 or p["prob"] >= 0.998):
            continue  # effectively decided
        if abs(p[key]) * 100 < a.min_move:
            continue
        rows.append(p)
    rows.sort(key=lambda p: -abs(p[key]))
    rows = rows[: a.limit]
    out = {"window": a.window, "markets": [
        {k: p[k] for k in ("question", "label", "slug", "event_slug", "prob", "change_day", "change_week", "volume_24h", "liquidity")}
        | {"url": link(p["event_slug"], p["slug"])} for p in rows]}
    if not a.json:
        span = "7 days" if a.window == "week" else "24 hours"
        print(f"## Biggest odds moves in the last {span}" + (f" (#{a.tag})" if a.tag else "") + "\n")
        if not rows:
            print("No market moved enough with the current filters. Try --window week or a lower --min-liquidity.")
            return out
        print("| Market | Now | Move | 24h volume |\n|---|---|---|---|")
        for p in rows:
            name = p["question"] if p["yes_no"] else f"{p['question']} ({p['outcomes'][0]})"
            print(f"| [{cell(name)}]({link(p['event_slug'], p['slug'])}) | **{pct(p['prob'])}** | {pts(p[key])} | {money(p['volume_24h'])} |")
        print(f"\nShowing moves of {a.min_move:g}+ pts in markets with at least {money(a.min_liquidity)} liquidity.\n")
        print(footer())
    return out


BARS = "▁▂▃▄▅▆▇█"


def sparkline(values: list[float], width: int = 40) -> str:
    if not values:
        return ""
    if len(values) > width:
        step = len(values) / width
        values = [values[int(i * step)] for i in range(width)] + [values[-1]]
    lo, hi = min(values), max(values)
    span = hi - lo or 1.0
    return "".join(BARS[min(7, int((v - lo) / span * 7.999))] for v in values)


def cmd_history(a) -> dict:
    ev, market_slug = load_event(a.market)
    ms = [parse_market(m) for m in ev.get("markets") or []]
    if not ms:
        raise PMBError("This event has no markets.")
    p = pick_market(ms, market_slug, a.outcome)
    if not p["tokens"]:
        raise PMBError("This market has no price history (no order book).")
    fidelity = {"1d": 15, "1w": 120, "1m": 720, "max": 1440}[a.interval]
    data = http_get(CLOB, "/prices-history", {"market": p["tokens"][0], "interval": a.interval, "fidelity": fidelity}) or {}
    hist = [(int(h["t"]), float(h["p"])) for h in data.get("history") or [] if "t" in h and "p" in h]
    if not hist:
        raise PMBError("Polymarket returned no price history for this market and range.")
    vals = [v for _, v in hist]
    lo_i = min(range(len(vals)), key=vals.__getitem__)
    hi_i = max(range(len(vals)), key=vals.__getitem__)

    def when(t: int) -> str:
        return datetime.fromtimestamp(t, tz=timezone.utc).strftime("%b %d %H:%M UTC").replace(" 0", " ")

    out = {"event": ev.get("title"), "market": p["question"], "label": p["label"], "outcome": (p["outcomes"] or ["Yes"])[0],
           "interval": a.interval, "start": vals[0], "end": vals[-1], "change": vals[-1] - vals[0],
           "low": {"p": vals[lo_i], "t": hist[lo_i][0]}, "high": {"p": vals[hi_i], "t": hist[hi_i][0]},
           "points": len(hist), "url": link(p["event_slug"] or ev.get("slug"), p["slug"]),
           "history": [{"t": t, "p": v} for t, v in hist] if a.json else None}
    if not a.json:
        who = p["question"] if p["yes_no"] else f"{p['question']} — {out['outcome']}"
        print(f"## {cell(who)}\n")
        rng = {"1d": "24 hours", "1w": "7 days", "1m": "30 days", "max": "all time"}[a.interval]
        print(f"`{sparkline(vals)}`  ({rng})\n")
        print(f"- Now **{pct(vals[-1])}**, {pts(out['change'])} vs {pct(vals[0])} at the start")
        print(f"- Low {pct(vals[lo_i])} ({when(hist[lo_i][0])}), high {pct(vals[hi_i])} ({when(hist[hi_i][0])})")
        others = [q for q in ms if is_open(q) and q is not p]
        if others:
            print(f"- Other outcomes in this event: {', '.join(cell(q['label']) for q in others[:6])}" + (" …" if len(others) > 6 else "") + " (pick with --outcome)")
        print(f"- [Open on Polymarket]({out['url']})\n")
        print(footer())
    return out


# ---------------------------------------------------------------- watchlist

def _load_watch() -> dict:
    try:
        data = json.loads(WATCH_FILE.read_text())
        if isinstance(data, dict) and isinstance(data.get("items"), list):
            return data
    except (OSError, ValueError):
        pass
    return {"items": []}


def _save_watch(data: dict) -> None:
    WATCH_FILE.parent.mkdir(parents=True, exist_ok=True)
    tmp = WATCH_FILE.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2))
    tmp.replace(WATCH_FILE)


def cmd_watch(a) -> dict:
    data = _load_watch()
    items = data["items"]
    if a.action == "add":
        if not a.target:
            raise PMBError("Usage: pmb.py watch add <slug-or-url> [--outcome TEXT]")
        ev, market_slug = load_event(a.target)
        ms = [parse_market(m) for m in ev.get("markets") or []]
        p = pick_market(ms, market_slug, a.outcome)
        if any(i["slug"] == p["slug"] for i in items):
            msg = f"Already watching: {p['question']}"
        else:
            items.append({"slug": p["slug"], "question": p["question"], "event_slug": p["event_slug"] or ev.get("slug"),
                          "last": p["prob"], "last_at": int(time.time())})
            _save_watch(data)
            msg = f"Watching: {p['question']} (now {pct(p['prob'])})"
        if not a.json:
            print(msg)
        return {"ok": True, "message": msg, "count": len(items)}
    if a.action == "rm":
        before = len(items)
        q = (a.target or "").lower()
        data["items"] = [i for i in items if not (q and (q == i["slug"].lower() or q in i["question"].lower()))]
        _save_watch(data)
        removed = before - len(data["items"])
        if not a.json:
            print(f"Removed {removed} market(s). {len(data['items'])} left.")
        return {"removed": removed, "count": len(data["items"])}
    if a.action == "list":
        if not a.json:
            if not items:
                print("Watchlist is empty. Add one: pmb.py watch add <slug-or-url>")
            for i in items:
                print(f"- {i['question']} — last seen {pct(i.get('last'))} ({i['slug']})")
        return {"items": items}
    # check
    if not items:
        if not a.json:
            print("Watchlist is empty. Add one: pmb.py watch add <slug-or-url>")
        return {"changes": [], "items": []}
    fresh: dict[str, dict] = {}
    slugs = [i["slug"] for i in items]
    for start in range(0, len(slugs), 40):
        for m in http_get(GAMMA, "/markets", {"slug": slugs[start:start + 40], "closed": "any", "limit": 40}) or []:
            fresh[m.get("slug")] = parse_market(m)
    rows, now = [], int(time.time())
    for i in items:
        p = fresh.get(i["slug"])
        if not p:
            rows.append({"question": i["question"], "slug": i["slug"], "status": "missing"})
            continue
        prev = i.get("last")
        move = None if prev is None or p["prob"] is None else p["prob"] - prev
        status = "resolved" if p["closed"] else ("moved" if move is not None and abs(move) * 100 >= a.threshold else "steady")
        rows.append({"question": i["question"], "slug": i["slug"], "prev": prev, "now": p["prob"], "move": move,
                     "status": status, "result": resolved_outcome(p) if p["closed"] else None,
                     "since": i.get("last_at"), "url": link(i.get("event_slug"), i["slug"])})
        if not a.dry_run:
            i["last"], i["last_at"] = p["prob"], now
    if not a.dry_run:
        _save_watch(data)
    out = {"threshold_pts": a.threshold, "changes": [r for r in rows if r["status"] != "steady"], "items": rows}
    if not a.json:
        moved = [r for r in rows if r["status"] in ("moved", "resolved", "missing")]
        print(f"## Watchlist: {len(moved)} of {len(rows)} changed by {a.threshold:g}+ pts since last check\n")
        print("| Market | Before | Now | Change |\n|---|---|---|---|")
        for r in sorted(rows, key=lambda r: -abs(r.get("move") or 0)):
            if r["status"] == "missing":
                print(f"| {cell(r['question'])} | – | – | not found |")
                continue
            change = f"resolved: {r['result']}" if r["status"] == "resolved" else pts(r["move"])
            mark = " ◀" if r["status"] != "steady" else ""
            print(f"| [{cell(r['question'])}]({r['url']}) | {pct(r['prev'])} | **{pct(r['now'])}** | {change}{mark} |")
        print("\n" + footer())
    return out


# ---------------------------------------------------------------- CLI

COMMON_TAGS = ["ai", "tech", "crypto", "economy", "finance", "politics", "fed", "bitcoin", "elections", "science"]


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="pmb.py", description="Read-only Polymarket briefs for AI agents.")
    ap.add_argument("--version", action="version", version=__version__)
    sub = ap.add_subparsers(dest="cmd", required=True)

    def common(p):
        p.add_argument("--json", action="store_true", help="machine-readable output")
        return p

    s = common(sub.add_parser("search", help="find events for a topic"))
    s.add_argument("query")
    s.add_argument("--limit", type=int, default=8)
    s.add_argument("--closed", action="store_true", help="include closed events")

    e = common(sub.add_parser("event", help="all outcomes of one event"))
    e.add_argument("event", help="event slug, market slug or polymarket.com URL")
    e.add_argument("--limit", type=int, default=15)

    t = common(sub.add_parser("trending", help="most traded events now"))
    t.add_argument("--tag", help=f"topic, e.g. {', '.join(COMMON_TAGS[:6])}")
    t.add_argument("--limit", type=int, default=10)
    t.add_argument("--include-sports", action="store_true")

    m = common(sub.add_parser("movers", help="markets whose odds moved most"))
    m.add_argument("--window", choices=["day", "week"], default="day")
    m.add_argument("--tag")
    m.add_argument("--limit", type=int, default=10)
    m.add_argument("--min-liquidity", type=float, default=5000)
    m.add_argument("--min-move", type=float, default=1.0, help="smallest move to show, in points (default 1)")
    m.add_argument("--include-sports", action="store_true")

    h = common(sub.add_parser("history", help="price history of one market"))
    h.add_argument("market", help="market/event slug or polymarket.com URL")
    h.add_argument("--outcome", help="which outcome of a multi-outcome event (text match)")
    h.add_argument("--interval", choices=["1d", "1w", "1m", "max"], default="1w")

    w = common(sub.add_parser("watch", help="track markets between runs"))
    w.add_argument("action", choices=["add", "rm", "list", "check"])
    w.add_argument("target", nargs="?")
    w.add_argument("--outcome")
    w.add_argument("--threshold", type=float, default=5.0, help="points of change to flag (default 5)")
    w.add_argument("--dry-run", action="store_true", help="check without saving new baselines")
    return ap


COMMANDS = {"search": cmd_search, "event": cmd_event, "trending": cmd_trending, "movers": cmd_movers,
            "history": cmd_history, "watch": cmd_watch}


def main(argv: list[str] | None = None) -> int:
    a = build_parser().parse_args(argv)
    try:
        out = COMMANDS[a.cmd](a)
    except PMBError as e:
        if getattr(a, "json", False):
            print(json.dumps({"error": str(e)}))
        else:
            print(f"Error: {e}", file=sys.stderr)
        return 1
    if a.json:
        print(json.dumps(out, indent=2, ensure_ascii=False, default=str))
    return 0


if __name__ == "__main__":
    sys.exit(main())
