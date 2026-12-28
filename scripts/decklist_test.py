"""Safety tests for decklist_post.py against a pretend Telegram. Sends nothing."""
import datetime as dt
import json
import os
import sys
import tempfile
from pathlib import Path

tmp = Path(tempfile.mkdtemp())
os.environ.update(DECKLIST_DIR=str(tmp), DRY_RUN="0", NO_GIT="1", DECKLIST_BOT_TOKEN="x", DAYS="")
os.environ.pop("GITHUB_STEP_SUMMARY", None)
sys.path.insert(0, str(Path(__file__).resolve().parent))
import decklist_post as P

P.PAUSE = 0
P.time.sleep = lambda s: None
P.picture = lambda urls: b"img"
today = dt.datetime.now(P.JST).date()
D = lambda n: (today - dt.timedelta(days=n)).isoformat()
K = lambda n: D(n).replace("-", "")
C = ["AAAAAA-AAAAAA-AAAAA%d" % i for i in range(9)]
SRC = "https://x.com/a/status/1"
winner = lambda c, deck, p: {"venue": "東京都：秋葉原チェルモ", "deck": deck, "player": p, "image": f"https://e/{c}.jpg", "code": c, "tweet": "", "tweet_url": ""}
roundup, calls, behave = {}, [], {}


def fake(method, data, files=None):
    n = len(files or {}) or 1
    mode = behave.get(method)
    calls.append((method, data, n))
    if mode == "refuse":
        raise P.Refused("test")
    if mode == "unknown":
        raise P.Unknown("test")
    fake.id += n
    return list(range(fake.id - n + 1, fake.id + 1))


fake.id = 100
P.telegram = fake
P.read_day = lambda day, page=1: (roundup.get(day), 1, [])


def run(**files):
    for k, v in files.items():
        (tmp / f"{k}.json").write_text(json.dumps(v))
    calls.clear(); P.notes.clear()
    code = 0
    try:
        P.main()
    except SystemExit as e:
        code = e.code
    p = tmp / "posted.json"
    return (json.loads(p.read_text()) if p.exists() else {}), list(calls), list(P.notes), code


def event(place, code, **k):
    return {"event": "Test Cup", "place": place, "team": False, "pax": 64, "player": "p", "deck": "Slowking", "code": code, "img": "", "matchups": "", "source": SRC, **k}


# 0. Without the LIVE file nothing can be sent
s, c, n, code = run(matchups={}, events_queue={})
assert not c and code
(tmp / "LIVE").write_text("")

# 1. Telegram refuses: not marked as posted, reported, and tried again
roundup[D(1)] = [winner(C[0], "ドラパルト/バシャーモ", "a"), winner(C[1], "ドラパルト/バシャーモ", "b"), winner(C[2], "ひらめきチャレンジ", "c")]
behave["sendMediaGroup"] = "refuse"
s, c, n, code = run()
assert list(s["cityleague"][D(1)]["decks"]) == [C[2]] and not s["unconfirmed"] and code == 1, s
behave.clear()
s, c, n, code = run()
decks = s["cityleague"][D(1)]["decks"]
assert len(c) == 1 and len(decks) == 3 and decks[C[1]]["msg"] == decks[C[0]]["msg"] + 1 and not code
assert decks[C[2]]["name"].startswith("Slowking\n")

# 2. Nothing repeats
s, c, n, code = run()
assert not c

# 3. No answer from Telegram: neither marked nor sent again, and reported every run
roundup[D(2)] = [winner(C[3], "レックウザ", "d")]
behave["sendPhoto"] = "unknown"
s, c, n, code = run()
assert C[3] not in s["cityleague"][D(2)]["decks"] and s["unconfirmed"] and any("NOT marked" in x for x in n)
behave.clear()
s, c, n, code = run()
assert not c and any("Still unconfirmed" in x for x in n)
s["unconfirmed"] = []

# 4. Later matchups are replies to the deck's own photo; City League
s, c, n, code = run(posted=s, matchups={C[1]: {"date": D(1), "text": "Swiss: X ✅\nSource: " + SRC}})
r = [x for x in c if x[0] == "sendMessage"]
assert len(r) == 1 and json.loads(r[0][1]["reply_parameters"]) == {"message_id": decks[C[1]]["msg"], "allow_sending_without_reply": False}
s, c, n, code = run()
assert not c

# 5. CS / cups / box battles: post, then reply, never twice
q = {f"{K(4)}-{C[5]}": event("1st", C[5]), f"{K(4)}-{C[6]}": event("Top 4", C[6], pax=None), f"{K(4)}-{C[7]}": event("Top 8", C[7]), f"{K(11)}-{C[8]}": event("1st", C[8])}
s, c, n, code = run(events_queue=q)
assert len(c) == 1 and c[0][2] == 2 and len(s["events"]) == 2 and any("place" in x for x in n)
q[f"{K(4)}-{C[6]}"]["matchups"] = "All rounds: X ✅"
s, c, n, code = run(events_queue=q)
assert len(c) == 1 and json.loads(c[0][1]["reply_parameters"])["message_id"] == s["events"][f"{K(4)}-{C[6]}"]["msg"]
assert SRC in c[0][1]["text"]
s, c, n, code = run()
assert not c

# 6. Ten-day window, and an unknown original is reported, never sent loose
old = lambda day, msg: {day: {"page": 1, "decks": {C[0]: {"name": "X\nY", "msg": msg, "matchups": False}}}}
base = {"events": {}, "messages": [], "unconfirmed": [], "owed_text": []}
roundup.clear()
m = {C[0]: {"date": "", "text": "Swiss: X ✅"}}
assert len(run(posted={**base, "cityleague": old(D(10), 5)}, matchups=m, events_queue={})[1]) == 1
assert not run(posted={**base, "cityleague": old(D(11), 5)})[1]
s, c, n, code = run(posted={**base, "cityleague": old(D(2), None)})
assert not c and any("ID is unknown" in x for x in n)

# 7. A refused reply is not marked and is tried again
behave["sendMessage"] = "refuse"
s, c, n, code = run(posted={**base, "cityleague": old(D(2), 5)})
assert code == 1 and not s["cityleague"][D(2)]["decks"][C[0]]["matchups"]
behave.clear()
assert len(run()[1]) == 1

# 8. Long details go in a text message after the photo; if that text is refused it is still owed next run
long = {f"{K(3)}-{c}": event("1st", c, deck="Deck " + "x" * 300) for c in C[:6]}
behave["sendMessage"] = "refuse"
s, c, n, code = run(posted={**base, "cityleague": {}}, matchups={}, events_queue=long)
assert s["owed_text"] and len(s["events"]) == 6
behave.clear()
s, c, n, code = run()
assert [x[0] for x in c] == ["sendMessage"] * len(c) and c and not s["owed_text"]

# 9. Scramble Battles: only 7-0 and 6-1, no placing, later matchups as a reply; 7-0 is not accepted for other events
sb = {f"{K(2)}-{C[0]}": event("7-0", C[0], event="Scramble Battle Kagawa (Solo)", pax=None),
      f"{K(1)}-{C[1]}": event("7-0", C[1], event="Scramble Battle Kagawa (Trio)", team=True, team_record="5-2", pax=None),
      f"{K(1)}-{C[4]}": event("6-1", C[4], event="Scramble Battle Kagawa (Trio)", team=True, team_record="", pax=None),
      f"{K(1)}-{C[5]}": event("5-2", C[5], event="Scramble Battle Kagawa (Trio)", team=True),
      f"{K(1)}-{C[2]}": event("1st", C[2], event="Scramble Battle Kagawa (Trio)"), f"{K(1)}-{C[3]}": event("7-0", C[3])}
s, c, n, code = run(posted={**base, "cityleague": {}}, matchups={}, events_queue=sb)
assert not c and not s["events"] and any("Ask Sebastian first" in x for x in n), n  # nothing goes out unapproved
s, c, n, code = run(posted={**base, "cityleague": {}}, matchups={}, events_queue=sb, scramble_choice={"post": [f"{K(2)}-{C[0]}"], "skip": [k for k in sb if k != f"{K(2)}-{C[0]}"]})
assert len(s["events"]) == 1 and not any("Ask" in x for x in n)  # only the approved one
s, c, n, code = run(posted={**base, "cityleague": {}}, matchups={}, events_queue=sb, scramble_choice={"post": list(sb), "skip": []})
n = [x for x in n if "Ask" not in x]
assert len(s["events"]) == 3 and len(n) == 3 and all("place" in x for x in n), n
caps = " ".join(x[1].get("caption") or json.loads(x[1]["media"])[0]["caption"] for x in c)  # an album carries its caption in "media"
assert "Result: 7-0, undefeated, player p" in caps and "Result: 7-0 individual record (team 5-2), player p" in caps and "2. Deck: Slowking\nResult: 6-1 individual record, player p" in caps and "pax" not in caps
sb[f"{K(2)}-{C[0]}"]["matchups"] = "All rounds: X ✅"
s, c, n, code = run(events_queue=sb)
assert len(c) == 1 and "reply_parameters" in c[0][1]
print("all decklist safety tests passed")
