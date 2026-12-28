"""Japanese decklists -> Telegram "Decklist Sharing" topic. Replaces the two Zapier workflows.

Posts (1) City League winners from Pokekameshi, (2) 1st to top 4 lists from CS, cups and box battles
and 7-0 and 6-1 lists from official Scramble Battles, queued by the 5am trawl, and (3) matchups found later, always as a reply to the deck's own post.

Files in decklists/:
  matchups.json      written by the trawl: {deck code: {"date": "YYYY-MM-DD", "text": "Swiss: ...\nSource: ..."}}
  events_queue.json  written by the trawl: {"YYYYMMDD-<code>": {event, place, team, team_record, pax, player, deck, code, img, matchups, source}}
  names.json, venues.json, species.json   name lists (the trawl adds new ones)
  posted.json        written only here. A deck is listed as posted ONLY after Telegram returned its message ID.
  LIVE               must exist before anything can be posted

A send whose outcome is unknown (connection lost) stays in "unconfirmed": it is neither marked as posted
nor sent again, and is reported so a person can look. A send that Telegram refuses is retried next run.
"""
import datetime as dt
import io
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).resolve().parent))
import decklist_names as names
from pokekameshi import UA, read_day

ROOT = Path(__file__).resolve().parent.parent
DIR = Path(os.environ.get("DECKLIST_DIR") or ROOT / "decklists")
CHAT_ID, THREAD_ID = "-1002721945854", "51634"
TOKEN = os.environ.get("DECKLIST_BOT_TOKEN", "")
DRY = os.environ.get("DRY_RUN", "1") != "0"
JST, SGT = dt.timezone(dt.timedelta(hours=9)), dt.timezone(dt.timedelta(hours=8))
LOOKBACK_DAYS = 3     # new City League lists: this many Japan days back
REPLY_DAYS = 10       # matchup replies, and CS/cup/box battle lists: up to this many days after the event
MAX_EVENT_DECKS = 40
ALBUM_MAX, CAPTION_MAX, TEXT_MAX = 10, 1024, 4096
PAUSE = 4
PLACES = ["1st", "2nd", "3rd", "4th", "Top 4", "7-0", "6-1"]
RECORDS = ("7-0", "6-1")  # official Scramble Battles have no placings: the player's own record is used instead
CODE = re.compile(r"[A-Za-z0-9]{6}-[A-Za-z0-9]{6}-[A-Za-z0-9]{6}")
notes = []            # things a person should know


def note(s):
    if s not in notes:
        notes.append(s)


def load(name, default):
    p = DIR / name
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else default  # a damaged file must stop the run


def u16(s):
    return len(s.encode("utf-16-le")) // 2  # Telegram counts UTF-16 units


def label(day):
    d = dt.date.fromisoformat(day)
    return f"{d:%b} {d.day}"


# ---------------------------------------------------------------- state

def save(state, message):
    if DRY:
        return
    p = DIR / "posted.json"
    p.write_text(json.dumps(state, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    if os.environ.get("NO_GIT"):
        return

    def git(*a):
        return subprocess.run(["git", *a], cwd=ROOT, capture_output=True, text=True)
    git("add", str(p))
    if git("diff", "--cached", "--quiet").returncode:
        r = git("commit", "-q", "-m", message)
        if r.returncode:
            raise RuntimeError("git commit failed: " + r.stderr[-300:])
    for wait in (0, 3, 6, 12, 20):
        time.sleep(wait)
        if git("pull", "--rebase", "-q", "origin", "main").returncode:
            git("rebase", "--abort")
            continue
        if git("push", "-q", "origin", "HEAD:main").returncode == 0:
            return
    raise RuntimeError("could not save posted.json to GitHub")


# ---------------------------------------------------------------- Telegram

class Refused(Exception):
    """Telegram answered and did not post."""


class Unknown(Exception):
    """No answer: it may or may not have been posted."""


def telegram(method, data, files=None):
    for attempt in range(4):
        try:
            r = requests.post(f"https://api.telegram.org/bot{TOKEN}/{method}", timeout=120, files=files,
                              data={"chat_id": CHAT_ID, "message_thread_id": THREAD_ID, **data})
        except requests.ConnectTimeout:
            time.sleep(5)
            continue
        except requests.RequestException as e:
            raise Unknown(type(e).__name__) from None  # never show the address: it contains the token
        try:
            body = r.json()
        except ValueError:
            raise Unknown(f"HTTP {r.status_code}") from None
        if body.get("ok"):
            res = body["result"]
            return [m["message_id"] for m in (res if isinstance(res, list) else [res])]
        if r.status_code == 429:
            time.sleep(min(60, body.get("parameters", {}).get("retry_after", 10)) + 1)
            continue
        if r.status_code >= 500:
            raise Unknown(f"HTTP {r.status_code}")
        raise Refused(str(body.get("description", r.status_code)))
    raise Refused("no connection or rate limited, will try again next run")


def picture(urls):
    """Downloads the first address that returns a real picture."""
    from PIL import Image
    for u in urls:
        for _ in range(2):
            try:
                r = requests.get(u, headers=UA, timeout=60)
                if r.ok:
                    im = Image.open(io.BytesIO(r.content))
                    im.load()
                    if im.width >= 300 and im.height >= 200:
                        if len(r.content) > 9_000_000 or im.width + im.height > 9500:
                            im = im.convert("RGB")
                            im.thumbnail((2400, 2400))
                            b = io.BytesIO()
                            im.save(b, "JPEG", quality=92)
                            return b.getvalue()
                        return r.content
            except Exception:
                pass
            time.sleep(2)
    return None


def send(m):
    """Sends one planned message and returns its message IDs."""
    if m["kind"] == "text":
        return telegram("sendMessage", {"text": m["text"]})
    if m["kind"] == "reply":
        return telegram("sendMessage", {"text": m["text"], "reply_parameters": json.dumps(
            {"message_id": m["reply_to"], "allow_sending_without_reply": False})})
    pics = m["pics"]
    if len(pics) == 1:
        ids = telegram("sendPhoto", {"caption": m["caption"]}, {"photo": ("deck.png", pics[0])})
    else:
        media = [{"type": "photo", "media": f"attach://p{i}", **({"caption": m["caption"]} if i == 0 else {})} for i in range(len(pics))]
        ids = telegram("sendMediaGroup", {"media": json.dumps(media)}, {f"p{i}": (f"p{i}.png", b) for i, b in enumerate(pics)})
    if len(ids) != len(pics):
        raise Unknown(f"Telegram returned {len(ids)} IDs for {len(pics)} photos")
    return ids


# ---------------------------------------------------------------- building posts (same layout as the Zaps)

def pack(header, blocks, limit):
    out, cur = [], header
    for b in blocks:
        add = f"\n\n{b}"
        if u16(cur + add) > limit and cur != header:
            out.append(cur)
            cur = f"{header} (cont.){add}"
        else:
            cur += add
    return out + [cur[:limit]]


def photo_post(items, header, blocks):
    full = header + "\n\n" + "\n\n".join(blocks)
    msg = {"kind": "photo", "photos": [i["photos"] for i in items], "items": items, "caption": full, "after": []}
    if u16(full) > CAPTION_MAX:
        msg["caption"] = header + ("\nDetails below, in album order." if len(items) > 1 else "\nDetails below.")
        msg["after"] = pack(header, blocks, TEXT_MAX)
    return msg


def city_posts(entries, day):
    date, groups = label(day), {}
    for e in entries:
        groups.setdefault(e["group"].lower(), []).append(e)
    multi = sorted((g for g in groups.values() if len(g) > 1), key=lambda g: (-len(g), g[0]["group"]))
    singles = sorted((g[0] for g in groups.values() if len(g) == 1), key=lambda e: e["group"])
    bundles = [(g[0]["group"], g, False) for g in multi] + ([("Other winning decks", singles, True)] if singles else [])
    out = []
    for title, g, other in bundles:
        for i in range(0, len(g), ALBUM_MAX):
            items = g[i:i + ALBUM_MAX]
            part = f" (part {i // ALBUM_MAX + 1})" if len(g) > ALBUM_MAX else ""
            header = f"{title}{part} · {len(items)} winning list{'' if len(items) == 1 else 's'} · City League {date}"
            blocks = []
            for n, e in enumerate(items, 1):
                tag = f"[{e['group']}] " if other else ""
                b = f"{n}. {tag}Deck: {e['deck']}\nResults: 1st place, City League {e['venue']}, {date}, player {e['player']}"
                b += f", {e['record']}" if e["record"] else ""
                b += f"\nMatchups:\n{e['matchups']}" if e["matchups"] else ""
                blocks.append(b)
            out.append(photo_post(items, header, blocks))
    return out


def event_result(d):
    if d["place"] in RECORDS:
        if d["team"]:
            return f"{d['place']} individual record" + (f" (team {d['team_record']})" if d["team_record"] else "")
        return "7-0, undefeated" if d["place"] == "7-0" else d["place"]
    unit = "teams" if d["team"] else "players"
    return ("Team placing: " if d["team"] else "") + (f"{d['place']} of {d['pax']} {unit}" if d["pax"] else f"{d['place']} (pax not stated)")


def event_posts(decks):
    groups, out = {}, []
    for d in decks:
        groups.setdefault((d["day"], d["event"].lower()), []).append(d)
    for g in groups.values():
        g.sort(key=lambda d: (PLACES.index(d["place"]), d["deck"] if d["place"] in RECORDS else ""))  # Scramble: same decks side by side
        for i in range(0, len(g), ALBUM_MAX):
            items = g[i:i + ALBUM_MAX]
            pax = next((d for d in items if d["pax"]), None)
            header = f"Japan tournament · {items[0]['event']} · {label(items[0]['day'])}"
            header += f" · {pax['pax']} {'teams' if pax['team'] else 'players'}" if pax else ""
            blocks = []
            for n, d in enumerate(items, 1):
                b = f"{n}. Deck: {d['deck']}\nResult: {event_result(d)}"
                b += f", player {d['player']}" if d["player"] else ""
                b += f"\nMatchups:\n{d['matchups']}" if d["matchups"] else ""
                blocks.append(f"{b}\nSource: {d['source']}")
            out.append(photo_post(items, header, blocks))
    return out


# ---------------------------------------------------------------- planning

def held(state):
    return {c for u in state["unconfirmed"] for c in u["for"]}


def plan_city(state, matchups, days, table):
    skip = held(state)
    for day in days:
        known = state["cityleague"].setdefault(day, {"page": 0, "decks": {}})
        try:
            winners, page, problems = read_day(day, known["page"])
        except RuntimeError as e:
            note(f"City League {day}: {e}. Will be tried again on the next run.")
            continue
        for p in problems:
            note(f"City League {day}: {p}. Will be tried again on the next run.")
        if winners is None:
            print(f"{day}: no City League roundup published")
            continue
        entries, seen = [], set()
        for w in winners:
            if w["code"] in seen or w["code"] in known["decks"] or w["code"] in skip:
                continue
            seen.add(w["code"])
            d, (venue, vsure) = names.winner_deck(w["deck"], w["tweet"], day), names.venue(w["venue"])
            mu = (matchups.get(w["code"]) or {}).get("text", "").strip()
            if not mu:
                mu = names.read_matchups(w["tweet"], w["deck"], day) or ""
                mu += f"\nSource: {w['tweet_url']}" if mu else ""
            if not d["sure"]:
                note(f"Deck name to check: {w['deck']} shown as \"{d['en']}\" ({day}, player {w['player']})")
            if not vsure:
                note(f"Store name not in the list yet: {w['venue']} shown as \"{venue}\"")
            table.append((day, w["deck"], d["en"], d["group"], "" if d["sure"] else "CHECK", w["player"]))
            photos = [w["image"]]
            if CODE.fullmatch(w["code"]):
                photos.insert(0, f"https://www.pokemon-card.com/deck/deckView.php/deckID/{w['code']}.png")
            full = d["en"] if d["en"].lower() == d["group"].lower() else f"{d['group']} ({d['en']})"
            entries.append({"id": w["code"], "where": "cityleague", "day": day, "deck": d["en"], "group": d["group"], "venue": venue,
                            "player": w["player"], "record": names.record(mu), "matchups": mu, "photos": photos,
                            "name": f"{full}\n1st place, City League {venue}, {label(day)}, player {w['player']}"})
        print(f"{day}: {len(winners)} winners read, {len(entries)} not posted yet")
        known["next_page"] = page
        yield from city_posts(entries, day)


def plan_events(state, queue, today):
    oldest, skip, decks = today - dt.timedelta(days=REPLY_DAYS), held(state), []
    taken = {(e["day"], i[9:]) for i, e in state["events"].items()}
    choice, waiting = {"post": [], "skip": [], **load("scramble_choice.json", {})}, {}
    for key in sorted(queue):
        if key in state["events"] or key in skip:
            continue
        e = queue[key]
        s = lambda k: e.get(k).strip() if isinstance(e.get(k), str) else ""
        if s("event").startswith("Scramble Battle") and key not in choice["post"]:  # Sebastian is asked first, every time
            if key not in choice["skip"] and key[:8] >= oldest.strftime("%Y%m%d"):
                waiting.setdefault((s("event"), s("place")), []).append(s("deck"))
            continue
        try:
            day = dt.datetime.strptime(key[:8], "%Y%m%d").date()
        except ValueError:
            note(f"CS/cup list {key}: bad id, not posted")
            continue
        if day < oldest:
            continue
        pax = e.get("pax")
        d = {"id": key, "where": "events", "day": day.isoformat(), "event": s("event"), "place": s("place"), "team": e.get("team") is True,
             "pax": pax if isinstance(pax, int) and not isinstance(pax, bool) and pax > 0 else None, "player": s("player"), "team_record": s("team_record"),
             "deck": s("deck"), "matchups": s("matchups"), "source": s("source"), "photos": []}
        if CODE.fullmatch(s("code")):
            d["photos"] = [f"https://www.pokemon-card.com/deck/deckView.php/deckID/{s('code')}.png"]
        elif s("img").startswith("https://pbs.twimg.com/media/"):
            d["photos"] = [s("img")]
        bad = [n for n, ok in (("future date", day <= today), ("event", d["event"]), ("place", d["place"] in PLACES and (d["place"] in RECORDS) == d["event"].startswith("Scramble Battle")),
                               ("team_record", not d["team_record"] or re.fullmatch(r"[0-7]-[0-7]", d["team_record"])), ("deck", d["deck"]),
                               ("decklist", d["photos"]), ("source", re.fullmatch(r"https://(x|twitter)\.com/\w+/status/\d+", d["source"]))) if not ok]
        if bad:
            note(f"CS/cup list {key} not posted, missing or wrong: {', '.join(bad)}")
            continue
        if (d["day"], key[9:]) in taken:
            continue
        taken.add((d["day"], key[9:]))
        d["name"] = f"{d['deck']}\n{event_result(d)}, {d['event']}, {label(d['day'])}" + (f", player {d['player']}" if d["player"] else "")
        decks.append(d)
    for (event, place), names in sorted(waiting.items()):
        note(f"Ask Sebastian first, not posted: {len(names)} {place} list(s) from {event}: {', '.join(names)}")
    return event_posts(decks[:MAX_EVENT_DECKS])


def plan_replies(state, matchups, queue, today):
    oldest, skip = (today - dt.timedelta(days=REPLY_DAYS)).isoformat(), held(state)
    todo = [("cityleague", day, code, d, (matchups.get(code) or {}).get("text", "").strip())
            for day, v in sorted(state["cityleague"].items()) for code, d in v["decks"].items()]
    for key, d in sorted(state["events"].items()):
        q = queue.get(key) or {}
        text = (q.get("matchups") or "").strip()
        if text and "Matchups from:" not in text:
            text += f"\nSource: {q.get('source', '')}"
        todo.append(("events", d["day"], key, d, text.replace("Matchups from:", "Source:")))
    out = []
    for where, day, key, d, text in todo:
        if day < oldest or d.get("matchups") or not text or f"reply:{key}" in skip:
            continue
        if not d.get("msg"):
            note(f"Matchups found but NOT sent, because the original post's ID is unknown: {d['name'].replace(chr(10), ', ')}. "
                 "Send Claude the link to that post.")
            continue
        out.append({"kind": "reply", "where": where, "day": day, "key": key, "reply_to": d["msg"],
                    "text": f"Matchups update\n{d['name']}\nMatchups:\n{text}"})
    return out


# ---------------------------------------------------------------- running

def show(n, m):
    print(f"\n===== MESSAGE {n}: " + (f"{len(m['photos'])} photo(s)" if m["kind"] == "photo" else f"reply to message {m['reply_to']}" if m["kind"] == "reply" else "text"))
    if m["kind"] == "photo":
        for i, p in enumerate(m["photos"]):
            print(f"[photo {i + 1}] {p[0]}")
        print(m["caption"])
        for t in m["after"]:
            print("----- followed by this text message:\n" + t)
    else:
        print(m["text"])


def attempt(state, key_list, m, what):
    """Sends m. Returns IDs, or None. Nothing is marked as posted here."""
    state["unconfirmed"].append({"for": key_list, "what": what, "at": dt.datetime.now(SGT).isoformat(timespec="seconds")})
    save(state, "Decklists: sending")
    try:
        ids = send(m)
    except Refused as e:
        state["unconfirmed"].pop()
        note(f"Telegram refused {what}: {e}. NOT marked as posted.")
        save(state, "Decklists: not sent")
        return None
    except Unknown as e:
        note(f"No confirmation from Telegram for {what} ({e}). NOT marked as posted and not sent again: please check the topic.")
        return None
    state["unconfirmed"].pop()
    print(f"sent {what}: message IDs {ids}", flush=True)
    state["messages"].append({"ids": ids, "for": key_list, "what": what, "at": dt.datetime.now(SGT).isoformat(timespec="seconds")})
    return ids


def run_photo(state, m):
    first = m["items"][0]
    what = m["caption"].split("\n")[0]
    m["pics"] = [picture(p) for p in m["photos"]]
    missing = [i["id"] for i, p in zip(m["items"], m["pics"]) if p is None]
    if missing:
        note(f"\"{what}\" not sent: decklist picture not available for {', '.join(missing)}. NOT marked as posted; tried again next run.")
        return
    ids = attempt(state, [i["id"] for i in m["items"]], m, what)
    if not ids:
        return
    for item, mid in zip(m["items"], ids):
        entry = {"name": item["name"], "msg": mid, "matchups": bool(item["matchups"])}
        if item["where"] == "cityleague":
            state["cityleague"][item["day"]]["decks"][item["id"]] = entry
        else:
            state["events"][item["id"]] = {"day": item["day"], **entry}
    state["owed_text"] += [{"text": t, "for": [i["id"] for i in m["items"]], "after": first["id"]} for t in m["after"]]
    save(state, "Decklists: posted")
    send_owed(state)


def send_owed(state):
    """Detail texts that belong under an album already posted."""
    while state["owed_text"]:
        o = state["owed_text"][0]
        time.sleep(PAUSE)
        what = "details for " + o["text"].split("\n")[0]
        n = len(state["unconfirmed"])
        ids = attempt(state, ["text:" + o["after"]], {"kind": "text", "text": o["text"]}, what)
        if not ids and len(state["unconfirmed"]) == n:
            return  # refused: still owed, next run tries again
        state["owed_text"].pop(0)
        save(state, "Decklists: posted")


def main():
    state = {"cityleague": {}, "events": {}, "messages": [], "unconfirmed": [], "owed_text": [], **load("posted.json", {})}
    matchups, queue = load("matchups.json", {}), load("events_queue.json", {})
    today = dt.datetime.now(JST).date()
    only = os.environ.get("DAYS", "").split()
    days = only or [(today - dt.timedelta(days=b)).isoformat() for b in range(1, LOOKBACK_DAYS + 1)]
    if not DRY:
        if not (DIR / "LIVE").exists():
            sys.exit("Not live yet: decklists/LIVE does not exist. Nothing was sent.")
        if not TOKEN:
            sys.exit("The bot token secret is empty. Nothing was sent.")
    for u in state["unconfirmed"]:
        note(f"Still unconfirmed since {u['at']}: {u['what']}. Please check the topic and tell Claude whether it is there.")
    table = []
    posts = list(plan_city(state, matchups, days, table)) + plan_events(state, queue, today)
    replies = plan_replies(state, matchups, queue, today)
    if DRY:
        for n, m in enumerate(posts + replies, 1):
            show(n, m)
        print("\n===== DECK NAMES\n" + "\n".join(" | ".join(r) for r in table))
    else:
        send_owed(state)
        for m in posts:
            run_photo(state, m)
            time.sleep(PAUSE)
        for m in replies:
            ids = attempt(state, [f"reply:{m['key']}"], m, "matchup reply for " + m["text"].split("\n")[1])
            if ids:
                d = state["events"][m["key"]] if m["where"] == "events" else state["cityleague"][m["day"]]["decks"][m["key"]]
                d["matchups"], d["reply"] = True, ids[0]
            save(state, "Decklists: matchup reply")
            time.sleep(PAUSE)
        for v in state["cityleague"].values():
            # A page is only skipped later once everything on it is posted.
            if "next_page" in v:
                nxt = v.pop("next_page")
                if not notes:
                    v["page"] = max(v["page"], nxt)
        save(state, "Decklists: run finished")
    print(f"\n===== {'DRY RUN, nothing sent' if DRY else 'DONE'}: {len(posts)} posts, {len(replies)} matchup replies planned")
    for n in notes:
        print("NEEDS ATTENTION: " + n)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"], "a", encoding="utf-8") as f:
            f.write(f"{len(posts)} posts, {len(replies)} replies planned\n\n" + "\n".join(f"- {n}" for n in notes) + "\n")
    # A failed run makes GitHub email the repo owner, so problems with sending are never silent.
    if any("NOT marked as posted" in n for n in notes):
        sys.exit(1)


if __name__ == "__main__":
    main()
