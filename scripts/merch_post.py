"""Pokemon physical merch alerts (plush, toys, TCG products, other goods) to topic 12590.

The trawl (a Claude scheduled task) writes state/merch_queue.json: {id: entry}
  entry = {"kind": "NEW"|"RESTOCK"|"LOTTERY"|"LOTTERY RESTOCK"|"PREORDER"|"SINGAPORE"|"UPDATE", "title": str, "shop": str,
           "items": [{"name": str, "price": number|null, "cur": "JPY"|"SGD"|"USD"|...}],
           "times": [{"label": str, "at": "YYYY-MM-DDTHH:MM" or "YYYY-MM-DD", "to": same or "", "tz": "JST"|"SGT"}],
           "closes": ISO like "at" or "", "needs": [str], "links": [{"label": str, "url": str}], "source": url}
Times are converted to Singapore time and prices to S$ here, never by hand. Items whose "closes" has passed are skipped.
MODE=alerts posts each new entry once; MODE=weekly posts Monday's list of what is dated in that week.
Env: BOT_TOKEN, DRY_RUN=1 prints only, WEEK_OF=YYYY-MM-DD (weekly preview for the week holding that date). Writes only state/merch_posted.json, saved before each send.
"""
import datetime as dt
import html
import json
import os
import subprocess
import sys
import time
from pathlib import Path

import requests

TOKEN = os.environ.get("BOT_TOKEN", "")
CHAT_ID, THREAD_ID = "-1002721945854", os.environ.get("THREAD_ID", "12590")
DRY = os.environ.get("DRY_RUN", "1") != "0"
QUEUE, POSTED = Path("state/merch_queue.json"), Path("state/merch_posted.json")
OFFSET = {"JST": 9, "SGT": 8}
SGT = dt.timezone(dt.timedelta(hours=8))
ICON = {"NEW": "🆕 NEW RELEASE", "RESTOCK": "🔁 RESTOCK", "LOTTERY": "🎟 LOTTERY", "LOTTERY RESTOCK": "🎟 LOTTERY (RESTOCK)",
        "PREORDER": "📝 PRE-ORDER", "SINGAPORE": "🇸🇬 SINGAPORE", "UPDATE": "📢 UPDATE"}
MAX_PER_RUN = 10
esc = lambda s: html.escape(str(s), quote=False)


def load(p):
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else {}


def rates(curs):
    out = {}
    for c in curs - {"SGD"}:
        try:
            j = requests.get(f"https://open.er-api.com/v6/latest/{c}", timeout=30).json()
            out[c] = float(j["rates"]["SGD"])
        except Exception as e:  # noqa: BLE001
            print("rate failed", c, e)
    return out


def parse(s, tz):
    """(Singapore datetime or plain date, has_time)."""
    if "T" in s:
        d = dt.datetime.strptime(s, "%Y-%m-%dT%H:%M").replace(tzinfo=dt.timezone(dt.timedelta(hours=OFFSET[tz])))
        return d.astimezone(SGT), True
    return dt.datetime.strptime(s, "%Y-%m-%d").replace(tzinfo=SGT), False


def clock(d):
    return d.strftime("%I:%M%p").lstrip("0").lower().replace(":00", "")


def show(s, tz):
    d, timed = parse(s, tz)
    day = f"{d:%a} {d.day} {d:%b}" + (f" {d.year}" if d.year != dt.datetime.now(SGT).year else "")
    return f"{day}, {clock(d)} SGT" if timed else day


def price(it, fx):
    p, c = it.get("price"), it.get("cur", "JPY")
    if not p:
        return "price not announced"
    if c == "SGD":
        return f"S${p:,.2f}"
    raw = f"¥{p:,.0f}" if c == "JPY" else f"{c} {p:,.2f}"
    return raw + (f" (~S${p * fx[c]:,.0f})" if c in fx else "")


def render(e, fx):
    out = [f"<b>{ICON.get(e['kind'], '🆕 NEW')}</b>", f"<b>{esc(e['title'])}</b>", f"🏬 {esc(e['shop'])}", ""]
    items = e.get("items") or []
    prices = {(i.get("price"), i.get("cur", "JPY")) for i in items}
    if len(items) > 1 and len(prices) == 1:
        out.append(f"💰 <b>{price(items[0], fx)}</b> each: " + ", ".join(esc(i["name"]) for i in items))
    else:
        out += [f"💰 {esc(i['name'])}: <b>{price(i, fx)}</b>" for i in items]
    for t in e.get("times") or []:
        txt = show(t["at"], t.get("tz", "JST")) + (f" to {show(t['to'], t.get('tz', 'JST'))}" if t.get("to") else "")
        out.append(f"🗓 {esc(t['label'])}: <b>{txt}</b>")
    if e.get("closes"):
        out.append(f"⏰ Cut-off: <b>{show(e['closes'], e.get('closes_tz', 'JST'))}</b>")
    if e.get("needs"):
        out += ["", "<b>What you need</b>"] + [f"• {esc(n)}" for n in e["needs"]]
    links = [l for l in e.get("links") or [] if l["url"].startswith("https://")]
    out += [""] + [f'🔗 <a href="{html.escape(l["url"])}">{esc(l["label"])}</a>' for l in links]
    if any(i.get("price") and i.get("cur", "JPY") in fx for i in items):
        out += ["", "<i>S$ is approximate at today's rate, before shipping, GST or proxy fees.</i>"]
    return "\n".join(out).strip()


def problems(id_, e):
    bad = [k for k in ("kind", "title", "shop") if not e.get(k)]
    if not [l for l in e.get("links") or [] if str(l.get("url", "")).startswith("https://")]:
        bad.append("link")
    if e.get("kind") not in ICON:
        bad.append("kind value")
    return bad


def save(posted, msg):
    POSTED.write_text(json.dumps(posted, indent=1, sort_keys=True) + "\n")
    for c in (["git", "config", "user.name", "tpci-tracker"], ["git", "config", "user.email", "tpci-tracker@users.noreply.github.com"],
              ["git", "add", str(POSTED)], ["git", "commit", "-qm", msg]):
        subprocess.run(c, check=True)
    for _ in range(4):
        if subprocess.run("git pull -q --rebase origin main && git push -q origin main", shell=True).returncode == 0:
            return
        time.sleep(4)
    sys.exit("could not save posted state; stopping so nothing posts twice")


def weekly(queue, fx, monday):
    """Everything dated Mon-Sun, by day, then what is dated in the three weeks after."""
    sunday, later_end = monday + dt.timedelta(days=6), monday + dt.timedelta(days=27)
    days, running, later = {}, [], []
    for e in queue.values():
        tz_items = e.get("items") or []
        ps = {price(i, fx) for i in tz_items if i.get("price")}
        cost = f" · {ps.pop()}" + (" each" if len(tz_items) > 1 else "") if len(ps) == 1 else (" · various prices" if ps else "")
        url = next(l["url"] for l in e["links"] if l["url"].startswith("https://"))
        name = f'<a href="{html.escape(url)}">{esc(e["title"])}</a>'
        future = []
        for t in e.get("times") or []:
            tz = t.get("tz", "JST")
            d, timed = parse(t["at"], tz)
            when = f", {clock(d)} SGT" if timed else ""
            until = f" (until {show(t['to'], tz)})" if t.get("to") else ""
            if monday <= d.date() <= sunday:
                days.setdefault(d.date(), []).append((not timed, d, f"• {name}\n   {esc(t['label'])}{when}{until}{cost}\n   {esc(e['shop'])}"))
            elif d.date() < monday and t.get("to") and parse(t["to"], tz)[0].date() >= monday:
                running.append(f"• {name}\n   {esc(t['label'])}, still on until {show(t['to'], tz)}{cost}")
            elif sunday < d.date() <= later_end:
                future.append(d)
        dated = any(parse(t["at"], t.get("tz", "JST"))[0].date() <= sunday for t in e.get("times") or [])
        if future and not dated:
            later.append((min(future), f"• {min(future):%a} {min(future).day} {min(future):%b}: {name}{cost}"))
        if e.get("closes") and not any(t.get("to") == e["closes"] for t in e.get("times") or []):
            d, timed = parse(e["closes"], e.get("closes_tz", "JST"))
            if monday <= d.date() <= sunday:
                days.setdefault(d.date(), []).append((not timed, d, f"• ⏰ {name}: closes{', ' + clock(d) + ' SGT' if timed else ' today'}"))
    head = f"🗓 <b>Pokémon merch this week: {monday.day} {monday:%b} to {sunday.day} {sunday:%b}</b>"
    blocks = [head]
    if not days and not running:
        blocks.append("Nothing dated for this week so far. New drops and restocks will be posted here as they are announced.")
    for d in sorted(days):
        blocks.append(f"<b>{d:%A} {d.day} {d:%b}</b>\n" + "\n".join(x[2] for x in sorted(days[d], key=lambda x: x[:2])))
    if running:
        blocks.append("<b>Still open</b>\n" + "\n".join(running))
    if later:
        blocks.append("<b>Coming up</b>\n" + "\n".join(x[1] for x in sorted(later)))
    blocks.append("<i>S$ is approximate at today's rate, before shipping, GST or proxy fees. Tap a name for its page.</i>")
    msgs = [""]
    for b in blocks:
        if msgs[-1] and len(msgs[-1]) + len(b) > 3900:
            msgs.append("")
        msgs[-1] = (msgs[-1] + "\n\n" + b).strip()
    return msgs


def send(text, preview=None):
    r = requests.post(f"https://api.telegram.org/bot{TOKEN}/sendMessage", timeout=60, json={
        "chat_id": CHAT_ID, "message_thread_id": int(THREAD_ID), "text": text[:4096], "parse_mode": "HTML",
        "link_preview_options": {"url": preview, "prefer_large_media": True} if preview else {"is_disabled": True}}).json()
    print("sent", r.get("ok"), (r.get("result") or {}).get("message_id"), r.get("description", ""))
    time.sleep(4)


def main_weekly():
    queue = {k: e for k, e in load(QUEUE).items() if not problems(k, e)}
    day = dt.date.fromisoformat(os.environ["WEEK_OF"]) if os.environ.get("WEEK_OF") else dt.datetime.now(SGT).date()
    monday = day - dt.timedelta(days=day.weekday())
    fx = rates({i.get("cur", "JPY") for e in queue.values() for i in e.get("items") or []})
    msgs, posted, key = weekly(queue, fx, monday), load(POSTED), f"weekly-{monday}"
    if DRY:
        return print("\n=====\n".join(["--- DRY weekly to post;"] + msgs))
    if key in posted or not TOKEN:
        return print("weekly already sent" if key in posted else "MERCH_BOT_TOKEN is not set yet; nothing sent")
    posted[key] = dt.datetime.now(SGT).date().isoformat()
    save(posted, "Merch weekly list sent")
    for m in msgs:
        send(m)


def main():
    queue, posted, now = load(QUEUE), load(POSTED), dt.datetime.now(SGT)
    todo = []
    for id_, e in queue.items():
        if id_ in posted:
            continue
        bad = problems(id_, e)
        if bad:
            print(f"rejected {id_}: {bad}")
            continue
        if e.get("closes"):
            d, timed = parse(e["closes"], e.get("closes_tz", "JST"))
            if (d if timed else d + dt.timedelta(days=1)) < now:
                print(f"closed already, skipped: {id_}")
                continue
        todo.append((id_, e))
    fx = rates({i.get("cur", "JPY") for _, e in todo for i in e.get("items") or []})
    print(f"{len(todo)} to post; rates {fx}")
    if not DRY and not TOKEN:
        print("MERCH_BOT_TOKEN is not set yet; nothing sent")
        return
    for id_, e in todo[:MAX_PER_RUN]:
        text = render(e, fx)
        if DRY:
            print(f"--- DRY {id_} ({len(text)} chars)\n{text}\n")
            continue
        posted[id_] = now.date().isoformat()
        save(posted, "Merch alert sent")
        first = next(l["url"] for l in e["links"] if l["url"].startswith("https://"))
        print(id_, end=" ")
        send(text, first)


if __name__ == "__main__":
    main_weekly() if os.environ.get("MODE") == "weekly" else main()
