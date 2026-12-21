"""TPCi tracker: posts Limitless tournament results to a Telegram group.

Rules:
- Regional / International / Champions League / Special events: post one message with the event link.
- Limitless Online events with more than 64 players: post the winner's decklist and matchups.

Runs in DRY_RUN mode by default (prints messages, posts nothing).
Set DRY_RUN=0 and TPCI_BOT_TOKEN to post for real.
"""

import html
import json
import os
import re
import sys
import urllib.parse
import urllib.request

BASE = "https://play.limitlesstcg.com"
CHAT_ID = os.environ.get("TPCI_CHAT_ID", "-1002721945854")
THREAD_ID = os.environ.get("TPCI_THREAD_ID")  # optional forum topic id
MIN_PLAYERS_ONLINE = 65  # "above 64 pax"
DRY_RUN = os.environ.get("DRY_RUN", "1") != "0"


def fetch(url: str) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": "tpci-tracker/0.1"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        return resp.read().decode("utf-8", errors="replace")


def completed_events(days_back_html: str):
    """Yield (tournament_id, name, players, type_label) from a completed-tournaments page.

    The selectors here are a first draft and must be checked against the live HTML
    during the dry run before any real posting.
    """
    pattern = re.compile(
        r'href="/tournament/([0-9a-f]{24})/standings"[^>]*>\s*([^<]+?)\s*</a>',
        re.S,
    )
    for m in pattern.finditer(days_back_html):
        yield m.group(1), html.unescape(m.group(2).strip())


def send(method: str, params: dict) -> None:
    token = os.environ.get("TPCI_BOT_TOKEN")
    if DRY_RUN or not token:
        print(f"[dry-run] {method}: {json.dumps(params, ensure_ascii=False)[:400]}")
        return
    url = f"https://api.telegram.org/bot{token}/{method}"
    data = urllib.parse.urlencode(params).encode()
    with urllib.request.urlopen(urllib.request.Request(url, data=data), timeout=30) as resp:
        print(resp.read().decode()[:200])


def post_text(text: str) -> None:
    params = {"chat_id": CHAT_ID, "text": text[:4096], "disable_web_page_preview": "true"}
    if THREAD_ID:
        params["message_thread_id"] = THREAD_ID
    send("sendMessage", params)


def main() -> int:
    events_html = fetch(f"{BASE}/tournaments/completed?game=POKEMON")
    found = list(completed_events(events_html))
    print(f"found {len(found)} completed events (dry_run={DRY_RUN})")
    for tid, name in found[:25]:
        print(f"- {name} :: {BASE}/tournament/{tid}/standings")
    # Posting logic (decklist and matchups for online events above 64 players)
    # is added after the dry run confirms the page structure.
    return 0


if __name__ == "__main__":
    sys.exit(main())
