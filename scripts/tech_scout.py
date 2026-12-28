"""Find candidate tech cards (prints only): optional cards, with the exact print played and its real text.

Last 14 days of online Standard events (32+ players). A card is "optional" in a deck (30+ lists) when 4-85% of that deck's
lists run it. For each optional card: share of all lists, the decks where it is optional / core, average copies, the most-played
print, and the card text from limitlesstcg.com. A person (or Claude) then decides which are techs.
  CARD  name  share%  lists  avg_copies  SET-NUM  print_share%  optional(deck:pct;...)  core(deck:pct;...)
  TEXT  name  SET-NUM  text
"""
import collections, datetime as dt, html, re, time
import requests

API = "https://play.limitlesstcg.com/api"
UA = {"User-Agent": "Mozilla/5.0 (tpci-tracker tech scout)"}
DAYS, MIN_PLAYERS = 14, 32
BASIC = {f"{t} Energy" for t in ("Grass", "Fire", "Water", "Lightning", "Psychic", "Fighting", "Darkness", "Metal")}
now = dt.datetime.now(dt.timezone.utc)


def get(url, **p):
    for i in range(6):
        r = requests.get(url, params=p or None, headers=UA, timeout=60)
        if r.status_code == 429:
            time.sleep(10 * (i + 1))
            continue
        r.raise_for_status()
        return r
    r.raise_for_status()


events, page = [], 1
while page <= 8:
    b = get(f"{API}/tournaments", game="PTCG", format="STANDARD", limit=100, page=page).json()
    if not b:
        break
    when = lambda t: dt.datetime.fromisoformat(str(t["date"]).replace("Z", "+00:00"))
    events += [t for t in b if now - when(t) <= dt.timedelta(days=DAYS) and t.get("players", 0) >= MIN_PLAYERS]
    if now - when(b[-1]) > dt.timedelta(days=DAYS):
        break
    page += 1

lists, read = 0, 0
dl_n, share, copies = collections.Counter(), collections.Counter(), collections.Counter()
by, prints = collections.defaultdict(collections.Counter), collections.defaultdict(collections.Counter)
for t in events:
    try:
        st = get(f"{API}/tournaments/{t['id']}/standings").json()
    except Exception as e:  # noqa: BLE001
        print("skip", t["id"], e)
        continue
    read += 1
    for e in st:
        if not e.get("decklist"):
            continue
        d = e.get("deck")
        d = (d.get("name") if isinstance(d, dict) else d) or "Unknown"
        lists += 1
        dl_n[d] += 1
        seen = collections.Counter()
        for sec in ("pokemon", "trainer", "energy"):
            for c in e["decklist"].get(sec) or []:
                seen[c["name"]] += int(c.get("count", 1))
                prints[c["name"]][(c.get("set"), c.get("number"))] += 1
        for n, k in seen.items():
            share[n] += 1
            copies[n] += k
            by[n][d] += 1
    time.sleep(1.0)

big = [d for d, n in dl_n.items() if n >= 30 and d not in ("Other", "Unknown")]
print(f"{read} of {len(events)} events, {lists} decklists, {len(share)} different cards")
out = []
for n, k in share.most_common():
    if n in BASIC or k < 15:
        continue
    pct = {d: by[n][d] / dl_n[d] * 100 for d in big if by[n][d]}
    opt = sorted(((p, d) for d, p in pct.items() if 4 <= p <= 85), reverse=True)
    core = sorted(((p, d) for d, p in pct.items() if p > 85), reverse=True)
    if opt:
        (s, num), pk = prints[n].most_common(1)[0]
        out.append((n, s, num))
        f = lambda x: ";".join(f"{d}:{p:.0f}" for p, d in x[:7])
        print(f"CARD\t{n}\t{k / lists * 100:.1f}\t{k}\t{copies[n] / k:.1f}\t{s}-{num}\t{pk / sum(prints[n].values()) * 100:.0f}\t{f(opt)}\t{f(core)}")
for n, s, num in out:
    try:
        h = get(f"https://limitlesstcg.com/cards/{s}/{num}").text
        m = re.search(r'<div class="card-text">(.*?)<div class="card-(?:prints|legal|text-artist)', h, re.S) or re.search(r'<div class="card-text">(.*)', h, re.S)
        tx = re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", m.group(1)))).strip()[:650] if m else "NOT FOUND"
    except Exception as e:  # noqa: BLE001
        tx = f"ERROR {e}"
    print(f"TEXT\t{n}\t{s}-{num}\t{tx}")
    time.sleep(0.4)
