"""Pokemon physical merch alerts (plush, toys, TCG products, other goods) to topic 12590.

The trawl (a Claude scheduled task) writes state/merch_queue.json: {id: entry}
  entry = {"kind": "NEW"|"RESTOCK"|"LOTTERY"|"LOTTERY RESTOCK"|"PREORDER"|"SINGAPORE"|"UPDATE", "title": str, "shop": str,
           "items": [{"name": str, "price": number|null, "cur": "JPY"|"SGD"|"USD"|...}],
           "times": [{"label": str, "at": "YYYY-MM-DDTHH:MM" or "YYYY-MM-DD", "to": same or "", "tz": "JST"|"SGT"}],
           "closes": ISO like "at" or "", "needs": [str], "links": [{"label": str, "url": str}], "source": url}
Times are converted to Singapore time and prices to S$ here, never by hand. Items whose "closes" has passed are skipped.
Env: BOT_TOKEN, DRY_RUN=1 prints only. Writes only state/merch_posted.json, saved before each send.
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
        r = requests.post(f"https://api.telegram.org/bot{TOKEN}/sendMessage", timeout=60, json={
            "chat_id": CHAT_ID, "message_thread_id": int(THREAD_ID), "text": text[:4096], "parse_mode": "HTML",
            "link_preview_options": {"url": first, "prefer_large_media": True}}).json()
        print("sent", id_, r.get("ok"), (r.get("result") or {}).get("message_id"), r.get("description", ""))
        time.sleep(4)


if __name__ == "__main__":
    main()
