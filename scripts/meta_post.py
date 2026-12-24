"""Post a weekly meta summary to the TPCi topic (11357) via @TPCiCircuit_Bot.

Reads posts/meta/<FOLDER>/part1.html, part2.html, ... (Telegram HTML, each under 4,000 characters)
and sends them in order. DRY_RUN=1 (default) prints only.
"""
import os
import sys
from pathlib import Path

import requests

FOLDER = os.environ.get("FOLDER", "latest")
DRY = os.environ.get("DRY_RUN", "1") != "0"
TOKEN = os.environ.get("TPCI_BOT_TOKEN", "")
CHAT_ID, THREAD_ID = "-1002721945854", "11357"

parts = sorted(Path("posts/meta", FOLDER).glob("part*.html"), key=lambda p: int(p.stem[4:]))
if not parts:
    sys.exit(f"no parts in posts/meta/{FOLDER}")
for p in parts:
    text = p.read_text(encoding="utf-8").strip()
    if len(text) > 4096:
        sys.exit(f"{p.name} is {len(text)} characters (Telegram limit 4096)")
print(f"{len(parts)} parts, dry_run={DRY}")
for p in parts:
    text = p.read_text(encoding="utf-8").strip()
    if DRY or not TOKEN:
        print(f"----- {p.name} ({len(text)} chars) -----\n{text}\n")
        continue
    r = requests.post(f"https://api.telegram.org/bot{TOKEN}/sendMessage", timeout=60, data={
        "chat_id": CHAT_ID, "message_thread_id": THREAD_ID, "text": text,
        "parse_mode": "HTML", "disable_web_page_preview": "true"})
    print(p.name, r.status_code, r.json().get("ok"), r.json().get("result", {}).get("message_id"), r.json().get("description", ""))
    if not r.ok:
        sys.exit(1)
