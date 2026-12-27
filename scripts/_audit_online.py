"""Temporary audit: Limitless Online PTCG events with 65+ players in the last 7 days vs what was posted."""
import datetime as dt, json, time, requests
API = "https://play.limitlesstcg.com/api"
UA = {"User-Agent": "Mozilla/5.0 (tpci-tracker audit)"}
SGT = dt.timezone(dt.timedelta(hours=8))
posted = set(json.load(open("state/posted.json"))["posted"])
now = dt.datetime.now(dt.timezone.utc)
def api(p, **q):
    for i in range(5):
        r = requests.get(API + p, params=q or None, headers=UA, timeout=60)
        if r.status_code == 429: time.sleep(8 * (i + 1)); continue
        r.raise_for_status(); return r.json()
rows, page = [], 1
while page <= 6:
    b = api("/tournaments", game="PTCG", limit=100, page=page)
    if not b: break
    for t in b:
        w = dt.datetime.fromisoformat(str(t["date"]).replace("Z", "+00:00"))
        if now - w <= dt.timedelta(days=7) and t.get("players", 0) >= 65:
            rows.append((w, t))
    if now - dt.datetime.fromisoformat(str(b[-1]["date"]).replace("Z", "+00:00")) > dt.timedelta(days=7): break
    page += 1
print(f"{len(rows)} events with 65+ players in the last 7 days; first API page (what the daily run reads) has {len(api('/tournaments', game='PTCG', limit=200))} rows")
missed = 0
for w, t in sorted(rows, key=lambda x: x[0]):
    tid = str(t["id"])
    d = api(f"/tournaments/{tid}/details"); time.sleep(0.6)
    online = d.get("isOnline")
    st = api(f"/tournaments/{tid}/standings"); time.sleep(0.6)
    win = next((s for s in st if s.get("placing") == 1), None)
    ok = tid in posted
    if not ok and online and win: missed += 1
    print(f"{w.astimezone(SGT):%a %d %b %H:%M} SGT | {t['players']:>4} | {'POSTED' if ok else ('MISSED' if (online and win) else ('not online' if not online else 'no winner yet'))} | {t.get('format')} | {t['name'][:60]} | {tid}")
print(f"\nmissed (finished, online, not posted): {missed}")
