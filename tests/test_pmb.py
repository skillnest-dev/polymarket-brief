"""Offline tests: fake the HTTP layer with fixtures shaped like real Gamma/CLOB responses (captured Dec 2026)."""
import io, json, os, sys, tempfile, contextlib
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "skills" / "polymarket-brief" / "scripts"))
os.environ["PMB_WATCH_FILE"] = str(Path(tempfile.mkdtemp()) / "watch.json")
os.environ.pop("POLYMARKET_REF", None)
import pmb  # noqa: E402


def M(q, slug, label, prices, d=None, w=None, v24=1000.0, liq=50000.0, closed=False, outcomes='["Yes", "No"]', ev=None):
    m = {"question": q, "slug": slug, "groupItemTitle": label, "outcomes": outcomes,
         "clobTokenIds": '["111", "222"]', "volumeNum": v24 * 10, "volume24hr": v24, "liquidityNum": liq,
         "endDate": "2026-12-09T23:59:00Z", "active": True, "closed": closed}
    if prices is not None:
        m["outcomePrices"] = json.dumps([str(x) for x in prices])
    if d is not None:
        m["oneDayPriceChange"] = d
    if w is not None:
        m["oneWeekPriceChange"] = w
    if ev:
        m["events"] = [{"slug": ev[0], "title": ev[1]}]
    return m


FED = {"title": "Fed Decision in December?", "slug": "fed-dec", "endDate": "2026-12-10T04:59:00Z", "volume": 106637527.9,
       "volume24hr": 10693941.6, "liquidity": 3984927.3, "negRisk": True,
       "description": "The FED interest rates are defined in this market by the upper bound of the target federal funds range. This market will resolve to the amount of basis points the upper bound is changed by.",
       "markets": [M("Will the Fed decrease rates by 50+ bps?", "fed-50-down", "50+ bps decrease", [0.0005, 0.9995], None, -0.001),
                   M("Will there be no change?", "fed-hold", "No change", [0.0185, 0.9815], 0.005, -0.0185),
                   M("Will the Fed increase rates by 25 bps?", "fed-25-up", "25 bps increase", [0.9665, 0.0335], 0.028, 0.0215, v24=2466360),
                   M("Will the Fed decrease rates by 25 bps?", "fed-25-down", "25 bps decrease", [0.0025, 0.9975], 0.001, 0.001)]}
BTC = {"title": "What price will Bitcoin hit in 2026?", "slug": "btc-2026", "endDate": "2027-01-01T05:00:00Z", "volume": 1.1e8,
       "volume24hr": 4163179.4, "liquidity": 4001457.3, "negRisk": False, "description": "",
       "markets": [M("Will Bitcoin dip to $60,000?", "btc-60-a", "↓ 60,000", None, closed=True),
                   M("Will Bitcoin dip to $60,000 (b)?", "btc-60-b", "↓ 60,000", [1, 0], closed=True),
                   M("Will Bitcoin reach $95,000?", "btc-95", "↑ 95,000", [0.014, 0.986], -0.002, -0.004, liq=107822),
                   M("Will Bitcoin reach $100,000?", "btc-100", "↑ 100,000", [0.006, 0.994], -0.001, -0.002, liq=90000),
                   M("Will Bitcoin reach $85,000?", "btc-85", "↑ 85,000", [1, 0], 0.2095, 0.3645, closed=True)]}
GPT = {"title": "GPT-7 released by...?", "slug": "gpt-7", "endDate": "2027-12-31T23:59:00Z", "volume": 32780.0,
       "volume24hr": 108.46, "liquidity": 32526.2, "negRisk": False, "description": "Resolves Yes if OpenAI releases GPT-7.",
       "markets": [M("GPT-7 released by June 30, 2027?", "gpt-7-jun", "June 30, 2027", [0.46, 0.54], -0.01, -0.03, v24=108.46, liq=7000),
                   M("GPT-7 released by December 31, 2027?", "gpt-7-dec", "December 31, 2027", [0.85, 0.15], -0.005, -0.005, v24=0, liq=18012)]}
CS = M("Counter-Strike: NIP vs Vitality", "cs2-nip-vit", "Match Winner", [0.35, 0.65], 0.2, 0.2, v24=1167321, liq=598085,
       outcomes='["NIP", "Vitality"]', ev=("cs2-nip-vit", "CS2 NIP vs Vitality"))
CS["tags"] = [{"slug": "esports"}]

MARKETS = []
for ev in (FED, BTC, GPT):
    for m in ev["markets"]:
        mm = dict(m, events=[{"slug": ev["slug"], "title": ev["title"]}], tags=[{"slug": "economy"}])
        MARKETS.append(mm)
MARKETS.append(CS)
EVENTS = {e["slug"]: e for e in (FED, BTC, GPT)}
TAGS = {"sports": 1, "esports": 64, "ai": 439, "economy": 100328}
CALLS = []


def fake_get(base, path, params=None):
    CALLS.append((base, path, dict(params or {})))
    if path == "/public-search":
        q = params["q"].lower()
        hits = [e for e in EVENTS.values() if any(w in e["title"].lower() for w in q.split())]
        return {"events": hits, "pagination": {"hasMore": False, "totalResults": len(hits)}}
    if path.startswith("/events/slug/"):
        return EVENTS.get(path.rsplit("/", 1)[1])
    if path.startswith("/markets/slug/"):
        slug = path.rsplit("/", 1)[1]
        return next((m for m in MARKETS if m["slug"] == slug), None)
    if path.startswith("/tags/slug/"):
        s = path.rsplit("/", 1)[1]
        return {"id": str(TAGS[s]), "slug": s} if s in TAGS else None
    if path == "/events":
        return list(EVENTS.values())
    if path == "/markets":
        if "slug" in params:
            return [m for m in MARKETS if m["slug"] in params["slug"]]
        return MARKETS
    if path == "/prices-history":
        return {"history": [{"t": 1796000000 + i * 3600, "p": p} for i, p in enumerate([0.49, 0.5, 0.47, 0.44, 0.46])]}
    raise AssertionError(path)


pmb.http_get = fake_get


def run(*argv):
    buf, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(buf), contextlib.redirect_stderr(err):
        code = pmb.main(list(argv))
    return code, buf.getvalue(), err.getvalue()


def test_formatters():
    assert pmb.pct(0.0005) == "<1%" and pmb.pct(0.9995) == ">99%" and pmb.pct(0.46) == "46%"
    assert pmb.pts(0.028) == "+2.8 pts" and pmb.pts(-0.0185) == "-1.8 pts" and pmb.pts(0.0004) == "0" and pmb.pts(0.25) == "+25 pts" and pmb.pts(None) == "–"
    assert pmb.money(10693941) == "$10.7M" and pmb.money(950) == "$950"
    assert pmb.slug_from("https://polymarket.com/event/fed-dec/fed-hold?tid=1") == ("fed-dec", "fed-hold")
    assert pmb.slug_from("fed-dec") == ("fed-dec", None)
    assert pmb.sparkline([0.1, 0.5, 0.9]) == "▁▄█"


def test_search():
    code, out, _ = run("search", "gpt")
    assert code == 0 and "GPT-7 released by" in out and "December 31, 2027 85%" in out
    assert "https://polymarket.com/event/gpt-7" in out and "?" not in out.split("(https://polymarket.com/event/gpt-7")[1][:2]


def test_event_negrisk():
    code, out, _ = run("event", "https://polymarket.com/event/fed-dec")
    assert code == 0
    rows = [l for l in out.splitlines() if l.startswith("| ") and "bps" in l or "No change" in l]
    assert out.index("25 bps increase") < out.index("No change")  # sorted by probability
    assert "**97%**" in out and "+2.8 pts" in out
    assert "add up to about 99%" in out
    assert "How it resolves" in out


def test_event_ladder_with_closed_markets():
    code, out, _ = run("event", "btc-2026")
    assert code == 0 and "do not add up to 100%" in out
    assert "↑ 95,000" in out and "Already resolved" in out and "↑ 85,000: Yes" in out
    assert "nan" not in out.lower().replace("finance", "")


def test_event_by_market_slug_and_json():
    code, out, _ = run("event", "gpt-7-jun", "--json")
    data = json.loads(out)
    assert code == 0 and data["title"].startswith("GPT-7") and data["outcomes"][0]["prob"] == 0.85
    assert data["outcomes"][1]["thin"] is True  # 7k liquidity


def test_trending_hides_sports():
    CALLS.clear()
    code, out, _ = run("trending", "--limit", "3")
    params = [c for c in CALLS if c[1] == "/events"][0][2]
    assert code == 0 and params["exclude_tag_id"] == [1, 64] and "sports hidden" in out
    CALLS.clear()
    run("trending", "--tag", "ai")
    params = [c for c in CALLS if c[1] == "/events"][0][2]
    assert params["tag_slug"] == "ai"


def test_movers():
    code, out, _ = run("movers")
    assert code == 0
    assert "Counter-Strike" not in out  # esports hidden
    assert "Will the Fed increase rates by 25 bps?" in out and "GPT-7 released by June" in out
    assert "↑ 85,000" not in out and "Will Bitcoin reach $85,000" not in out  # closed
    assert "Will the Fed decrease rates by 50+" not in out  # no day change / decided
    code, out, _ = run("movers", "--include-sports", "--json")
    data = json.loads(out)
    assert data["markets"][0]["slug"] == "cs2-nip-vit"


def test_history():
    code, out, _ = run("history", "gpt-7", "--outcome", "june")
    assert code == 0 and "Now **46%**" in out and "-3.0 pts" in out and "Low 44%" in out
    code, out, err = run("history", "gpt-7", "--outcome", "zzz")
    assert code == 1 and "No outcome matching" in err


def test_watch_cycle():
    assert run("watch", "check")[1].startswith("Watchlist is empty")
    code, out, _ = run("watch", "add", "fed-dec", "--outcome", "no change")
    assert code == 0 and "Watching: Will there be no change?" in out
    assert "Already watching" in run("watch", "add", "fed-hold")[1]
    run("watch", "add", "btc-2026", "--outcome", "95")
    # simulate a move and a resolution
    data = json.loads(Path(os.environ["PMB_WATCH_FILE"]).read_text())
    data["items"][0]["last"] = 0.10
    Path(os.environ["PMB_WATCH_FILE"]).write_text(json.dumps(data))
    code, out, _ = run("watch", "check")
    assert code == 0 and "1 of 2 changed" in out and "-8.2 pts ◀" in out
    code, out, _ = run("watch", "check")
    assert "0 of 2 changed" in out  # baseline updated
    assert "Removed 1" in run("watch", "rm", "fed-hold")[1]


def test_ref_links():
    os.environ["POLYMARKET_REF"] = "via=skillnest"
    try:
        assert pmb.link("fed-dec") == "https://polymarket.com/event/fed-dec?via=skillnest"
        assert "Explore more" not in pmb.footer()
        os.environ["POLYMARKET_REF"] = "https://dub.sh/abc"
        assert pmb.link("fed-dec") == "https://polymarket.com/event/fed-dec" and "https://dub.sh/abc" in pmb.footer()
        os.environ["POLYMARKET_REF"] = "off"
        assert pmb.link("fed-dec") == "https://polymarket.com/event/fed-dec"
    finally:
        os.environ.pop("POLYMARKET_REF", None)


def test_not_found():
    code, _, err = run("event", "no-such-thing-xyz")
    assert code == 1 and "No Polymarket event or market found" in err


if __name__ == "__main__":
    fails = 0
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            try:
                fn(); print("ok  ", name)
            except Exception as e:  # noqa: BLE001
                fails += 1; print("FAIL", name, repr(e))
    sys.exit(1 if fails else 0)
