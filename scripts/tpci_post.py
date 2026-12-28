"""TPCi tracker: posts Limitless results to the MP Pokemon / Team Nakayoshi group.

MODE=online  Limitless Online Standard-format events with more than 64 players (once daily, 6am SGT).
MODE=big     Big tournaments (Regionals, NAIC, EUIC, LAIC, World Championships, Special Events),
             checked hourly. Champions League is Japan and is not tracked here.
MODE=seed    Marks every current big-tournament result as seen without posting.

Each post: winner's decklist photo, caption with Deck / Results / link, and for online events
a snip of the winner's matchup page.

DRY_RUN=1 (default) writes the images to out/ and prints the messages. Nothing is sent.
"""

import datetime as dt
import json
import os
import re
from pathlib import Path

import requests

API = "https://play.limitlesstcg.com/api"
PLAY = "https://play.limitlesstcg.com"
SITE = "https://limitlesstcg.com"
GAME = "PTCG"
MIN_PLAYERS = int(os.environ.get("MIN_PLAYERS", "65"))  # "above 64 pax" (TPCi); the Expanded bot sets its own
LOOKBACK_HOURS = int(os.environ.get("LOOKBACK_HOURS", "72"))
BIG_KEYWORDS = tuple(k for k in os.environ.get(
    "BIG_KEYWORDS", "Regional|NAIC|EUIC|LAIC|World Championships|Special Event").split("|") if k)  # empty = every row
BIG_URL = os.environ.get("BIG_URL", "/tournaments?game=POKEMON")
FORMATS = {f.strip().upper() for f in os.environ.get("FORMATS", "STANDARD").split(",") if f.strip()}
LABEL = os.environ.get("FORMAT_LABEL", "")  # e.g. "Expanded" shown in captions

STATE = Path(os.environ.get("STATE_FILE", "state/posted.json"))
OUT = Path("out")
OUT.mkdir(exist_ok=True)

TOKEN = os.environ.get("TPCI_BOT_TOKEN", "") or os.environ.get("BOT_TOKEN", "")
CHAT_ID = os.environ.get("TPCI_CHAT_ID", "-1002721945854")
THREAD_ID = os.environ.get("TPCI_THREAD_ID", "23449")
MODE = os.environ.get("MODE", "online")
DRY = os.environ.get("DRY_RUN", "1") != "0" or not TOKEN


def api(path, **params):
    r = requests.get(f"{API}{path}", params=params or None, timeout=60)
    r.raise_for_status()
    return r.json()


def load_state():
    if STATE.exists():
        return json.loads(STATE.read_text())
    return {"posted": []}


def save_state(state):
    STATE.parent.mkdir(exist_ok=True)
    STATE.write_text(json.dumps(state, indent=2))


def tg_send_photo(path, caption):
    if DRY:
        print(f"[dry-run] sendPhoto {path}\n{caption}\n")
        return
    data = {"chat_id": CHAT_ID, "caption": caption[:1024]}
    if THREAD_ID:
        data["message_thread_id"] = THREAD_ID
    with open(path, "rb") as f:
        r = requests.post(f"https://api.telegram.org/bot{TOKEN}/sendPhoto",
                          data=data, files={"photo": f}, timeout=60)
    r.raise_for_status()


def decklist_snap(url, path):
    """Open the decklist's "Open as Image" view and screenshot just the card grid.

    The grid is the smallest element that contains all of the card images. It is tagged
    and screenshotted on its own, so the black border around the cards is kept and the
    page chrome is dropped. Falls back to the full page if the grid is not found.
    """
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 900, "height": 1200})
        page.goto(url, wait_until="networkidle")
        opener = page.get_by_text("Open as Image", exact=True)
        if opener.count():
            try:
                with page.context.expect_page(timeout=8000) as newp:
                    opener.first.click()
                page = newp.value
                print(f"open-as-image opened new tab: {page.url[:120]}")
            except Exception:
                print("open-as-image stayed on the same page")
            page.wait_for_load_state("networkidle")
            page.wait_for_timeout(2500)
        else:
            print("open-as-image control not found")
        found = page.evaluate("""() => {
            const main = document.querySelector('main') || document.body;
            const imgs = [...main.querySelectorAll('img')]
                .filter(i => i.naturalWidth > 40 && !/flag|logo|icon|avatar|svg/i.test(i.src))
                .filter(i => { const r = i.getBoundingClientRect(); return r.width > 30 && r.height > 40; });
            const big = imgs.filter(i => i.getBoundingClientRect().width > 300);
            const use = imgs.length >= 5 ? imgs : big;
            if (!use.length) return {ok: false, n: imgs.length, url: location.href.slice(0, 120)};
            let x0 = 1e9, y0 = 1e9, x1 = 0, y1 = 0;
            for (const i of use) {
                const r = i.getBoundingClientRect();
                x0 = Math.min(x0, r.left + scrollX); y0 = Math.min(y0, r.top + scrollY);
                x1 = Math.max(x1, r.right + scrollX); y1 = Math.max(y1, r.bottom + scrollY);
            }
            const pad = 12;
            return {ok: true, n: imgs.length, x: Math.max(0, x0 - pad), y: Math.max(0, y0 - pad),
                    w: (x1 - x0) + 2 * pad, h: (y1 - y0) + 2 * pad};
        }""")
        ok = bool(found and found.get("ok"))
        print(f"grid capture {'ok' if ok else 'FALLBACK to full page'} {found}: {url}")
        if ok:
            clip = {k: found[k] for k in ("x", "y", "w", "h")}
            page.screenshot(path=path, full_page=True,
                            clip={"x": clip["x"], "y": clip["y"], "width": clip["w"], "height": clip["h"]})
        else:
            page.screenshot(path=path, full_page=True)
        browser.close()


def crop_to_dark_panel(path):
    """Crop a screenshot to the dark panel behind the cards.

    Finds the longest run of mostly-dark rows (the panel), then the longest run of
    mostly-dark columns inside it, and keeps only that rectangle. This drops the page
    header and footer and keeps the black border around the cards.
    """
    import numpy as np
    from PIL import Image
    img = Image.open(path).convert("RGB")
    dark = np.asarray(img).max(axis=2) < 60

    def longest_run(mask):
        best, start, cur = (0, 0), None, 0
        for i, v in enumerate(mask):
            if v and start is None:
                start = i
            if not v and start is not None:
                if i - start > best[1] - best[0]:
                    best = (start, i)
                start = None
        if start is not None and len(mask) - start > best[1] - best[0]:
            best = (start, len(mask))
        return best

    r0, r1 = longest_run(dark.mean(axis=1) > 0.5)
    c0, c1 = longest_run(dark[r0:r1].mean(axis=0) > 0.5)
    if r1 - r0 < 50 or c1 - c0 < 50:
        return False
    img.crop((c0, r0, c1, r1)).save(path)
    return True


def deck_name(entry):
    d = entry.get("deck")
    if isinstance(d, dict):
        return d.get("name") or "Unknown"
    return str(d or "Unknown")


def snap(url, path, selector=None, full_page=False):
    """Screenshot a page (or one element of it) with a headless browser."""
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 900, "height": 1200})
        page.goto(url, wait_until="networkidle")
        if selector:
            page.locator(selector).first.screenshot(path=path)
        else:
            page.screenshot(path=path, full_page=full_page)
        browser.close()


def post_online(t, state):
    tid = str(t["id"])
    details = api(f"/tournaments/{tid}/details")
    if not details.get("isOnline"):
        return
    standings = api(f"/tournaments/{tid}/standings")
    winner = next((s for s in standings if s.get("placing") == 1), None)
    if not winner:
        return
    handle = winner["player"]
    deck_img = OUT / f"{tid}-deck.png"
    match_img = OUT / f"{tid}-matchups.png"
    decklist_snap(f"{PLAY}/tournament/{tid}/player/{handle}/decklist", str(deck_img))
    snap(f"{PLAY}/tournament/{tid}/player/{handle}", str(match_img), selector="table")

    caption = (
        f"🏆 {t['name']}\n"
        + (f"Format: {'GLC' if str(t.get('format','')).upper() == 'GLC' else 'Expanded'}\n" if LABEL else "")
        + f"Deck: {deck_name(winner)}\n"
        f"Results: Champion of {t['players']} players\n"
        f"{PLAY}/tournament/{tid}/standings"
    )
    tg_send_photo(str(deck_img), caption)
    tg_send_photo(str(match_img), f"Matchups: {winner.get('name', handle)}")
    if tid not in state["posted"]:
        if tid not in state["posted"]:
            state["posted"].append(tid)


def run_online(state, limit=0):
    # Look back 3 days, not 24 hours: US/EU evening events (11pm-5am SGT) are still running at 6am,
    # so they only have a winner by the next morning. "posted" stops anything going out twice.
    cutoff = dt.datetime.now(dt.timezone.utc) - dt.timedelta(hours=LOOKBACK_HOURS)
    posted = set(state["posted"])
    events, page = [], 1
    while page <= 10:
        batch = api("/tournaments", game=GAME, limit=100, page=page)
        if not batch:
            break
        events += batch
        try:
            oldest = dt.datetime.fromisoformat(str(batch[-1]["date"]).replace("Z", "+00:00"))
            if oldest.tzinfo is None:
                oldest = oldest.replace(tzinfo=dt.timezone.utc)
            if oldest < cutoff:
                break
        except (KeyError, ValueError):
            break
        page += 1
    candidates = []
    for t in events:
        if t.get("players", 0) < MIN_PLAYERS or str(t["id"]) in posted:
            continue
        if str(t.get("format", "")).upper() not in FORMATS:
            continue  # TPCi bot: Standard only. Expanded bot: EXPANDED and GLC.
        try:
            when = dt.datetime.fromisoformat(str(t["date"]).replace("Z", "+00:00"))
            if when.tzinfo is None:
                when = when.replace(tzinfo=dt.timezone.utc)
        except (KeyError, ValueError):
            continue
        if when >= cutoff:
            candidates.append(t)
    candidates.sort(key=lambda t: str(t["date"]))
    only = os.environ.get("ONLY", "").strip()
    if only:
        candidates = [t for t in events if str(t["id"]) == only]
    print(f"online: {len(candidates)} candidate events above {MIN_PLAYERS - 1} players")
    for n, t in enumerate(candidates):
        if limit and n >= limit:
            break
        post_online(t, state)


def big_rows():
    """Yield (tournament_id, row_text) for big tournaments on the Limitless results list."""
    html = requests.get(f"{SITE}{BIG_URL}", timeout=60).text
    for row in re.findall(r"<tr[^>]*>(.*?)</tr>", html, re.S):
        link = re.search(r'href="/tournaments/(\d+)', row)
        label = re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", row)).strip()
        if link and (not BIG_KEYWORDS or any(k in label for k in BIG_KEYWORDS)):
            yield link.group(1), label


def big_winner(tid):
    """Read the winner's row on the event's standings page.

    Returns (event name, winner name, deck name, decklist page URL or None).
    The deck name is in the row's data-deck attribute; the decklist page is linked from
    the row's List icon.
    """
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page()
        page.goto(f"{SITE}/tournaments/{tid}", wait_until="networkidle")
        event = page.title().replace(" – Limitless", "").strip()
        info = page.evaluate("""() => {
            const row = document.querySelector('tr[data-rank="1"]');
            if (!row) return null;
            const list = row.querySelector('a[href^="/decks/list/"]');
            return {
                name: row.dataset.name || '',
                deck: row.dataset.deck || 'Unknown',
                list: list ? list.getAttribute('href') : null,
            };
        }""")
        browser.close()
    if not info:
        return event, "?", "Unknown", None
    list_url = f"{SITE}{info['list']}" if info["list"] else None
    return event, info["name"], info["deck"], list_url


def players_in(label, winner_name):
    """The player count is the number printed just before the winner's name in the results row."""
    m = re.search(r"(\d+)\s+" + re.escape(winner_name), label)
    return m.group(1) if m else "?"


def labs_matchups(tid, winner, path):
    """Screenshot the winner's matches table from Limitless Labs.

    Route: tournament page -> Statistics tab -> the "phase 2 ... Limitless Labs" link ->
    Labs standings -> click the winner's name -> screenshot the matches table.
    Returns True when the screenshot was taken.
    """
    from playwright.sync_api import sync_playwright
    with sync_playwright() as p:
        browser = p.chromium.launch()
        page = browser.new_page(viewport={"width": 1100, "height": 1200})
        try:
            page.goto(f"{SITE}/tournaments/{tid}", wait_until="networkidle")
            stats = page.get_by_role("link", name="Statistics")
            if stats.count():
                stats.first.click()
                page.wait_for_load_state("networkidle")
            labs = page.locator('a[href*="labs.limitlesstcg.com"]')
            if not labs.count():
                print(f"labs link not found on {page.url}")
                return False
            hrefs = [h for h in labs.evaluate_all("els => els.map(e => e.href)") if h]
            print(f"labs links: {hrefs}")
            std = [h for h in hrefs if h.rstrip("/").endswith("/standings")]
            href = std[0] if std else max(hrefs, key=len)
            if href.rstrip("/").count("/") < 3:
                print("no event-specific labs link")
                return False
            print(f"labs link: {href}")
            page.goto(href, wait_until="networkidle")
            print(f"labs page: {page.url} title={page.title()!r}")
            if "standings" not in page.url:
                st = page.get_by_role("link", name="Standings")
                if st.count():
                    st.first.click()
                    page.wait_for_load_state("networkidle")
                    print(f"labs standings: {page.url}")
            link = page.get_by_role("link", name=winner, exact=True)
            if not link.count():
                link = page.locator("table tbody tr").first.locator("a").first
            link.first.click(timeout=15000)
            page.wait_for_load_state("networkidle")
            page.wait_for_timeout(1500)
            print(f"labs player page: {page.url}")
            page.locator("table").first.screenshot(path=path)
            return True
        except Exception as e:
            print(f"labs matchups failed: {e}")
            return False
        finally:
            browser.close()


def run_big(state, limit=0):
    posted = set(state["posted"])
    done = 0
    only = os.environ.get("ONLY", "").strip()
    for tid, label in big_rows():
        if only:
            if tid != only:
                continue
        elif tid in posted:
            continue
        if limit and done >= limit:
            break
        event, winner, deck, list_url = big_winner(tid)
        players = players_in(label, winner)
        img = OUT / f"{tid}-big.png"
        decklist_snap(list_url or f"{SITE}/tournaments/{tid}", str(img))
        caption = (
            f"🏆 {event}\n"
            + (f"Format: {LABEL}\n" if LABEL else "")
            + f"Deck: {deck}\n"
            f"Results: Champion of {players} players\n"
            f"{SITE}/tournaments/{tid}"
        )
        tg_send_photo(str(img), caption)
        mimg = OUT / f"{tid}-matchups.png"
        if labs_matchups(tid, winner, str(mimg)):
            tg_send_photo(str(mimg), f"Matchups: {winner}")
        if tid not in state["posted"]:
            state["posted"].append(tid)
        done += 1


def seed_big(state):
    """Mark every current big-tournament result as seen, without posting anything."""
    seen = set(state["posted"])
    for tid, _ in big_rows():
        seen.add(tid)
    state["posted"] = sorted(seen)
    print(f"seeded {len(state['posted'])} existing results without posting")


def main():
    state = load_state()
    print(f"mode={MODE} dry_run={DRY}")
    if MODE == "seed":
        seed_big(state)
        save_state(state)
        return 0
    if MODE == "big":
        run_big(state, limit=int(os.environ.get("LIMIT", "0")))
    else:
        run_online(state, limit=int(os.environ.get("LIMIT", "0")))
    if not DRY:
        save_state(state)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
