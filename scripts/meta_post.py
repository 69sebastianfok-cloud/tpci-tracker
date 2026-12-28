"""Post a weekly meta summary to the TPCi topic (11357) via @TPCiCircuit_Bot.

Reads posts/meta/<FOLDER>/part1.html, part2.html, ... (Telegram HTML, each under 4,000 characters)
and sends them in order, then any *.png in the folder as one album (caption from images_caption.html).
CONTENT=all|text|images picks what to send. DRY_RUN=1 (default) prints only.
"""
import os
import sys
from pathlib import Path

import requests

FOLDER = os.environ.get("FOLDER", "latest")
DRY = os.environ.get("DRY_RUN", "1") != "0"
TOKEN = os.environ.get("TPCI_BOT_TOKEN", "")
CHAT_ID, THREAD_ID = "-1002721945854", "11357"

CONTENT = os.environ.get("CONTENT", "all")  # all | text | images
folder = Path("posts/meta", FOLDER)
parts = sorted(folder.glob("part*.html"), key=lambda p: int(p.stem[4:])) if CONTENT in ("all", "text") else []
images = sorted(folder.glob("*.png")) if CONTENT in ("all", "images") else []
if not parts and not images:
    sys.exit(f"nothing to send in posts/meta/{FOLDER} (content={CONTENT})")
for p in parts:
    text = p.read_text(encoding="utf-8").strip()
    if len(text) > 4096:
        sys.exit(f"{p.name} is {len(text)} characters (Telegram limit 4096)")
if len(images) > 10:
    sys.exit(f"{len(images)} images (Telegram album limit 10)")
for im in images:
    if im.stat().st_size > 10_000_000:
        sys.exit(f"{im.name} is over 10 MB")
cap_file = folder / "images_caption.html"
caption = cap_file.read_text(encoding="utf-8").strip() if cap_file.exists() else ""
if len(caption) > 1024:
    sys.exit(f"images_caption.html is {len(caption)} characters (limit 1024)")
print(f"{len(parts)} parts, {len(images)} images, content={CONTENT}, dry_run={DRY}")
API = f"https://api.telegram.org/bot{TOKEN}"
for p in parts:
    text = p.read_text(encoding="utf-8").strip()
    if DRY or not TOKEN:
        print(f"----- {p.name} ({len(text)} chars) -----\n{text}\n")
        continue
    r = requests.post(f"{API}/sendMessage", timeout=30, data={
        "chat_id": CHAT_ID, "message_thread_id": THREAD_ID, "text": text,
        "parse_mode": "HTML", "disable_web_page_preview": "true"})
    print(p.name, r.status_code, r.json().get("ok"), r.json().get("result", {}).get("message_id"), r.json().get("description", ""))
    if not r.ok:
        sys.exit(1)
if images:
    if DRY or not TOKEN:
        for im in images:
            print(f"----- image {im.name} ({im.stat().st_size // 1024} KB) -----")
        print(f"----- caption ({len(caption)} chars) -----\n{caption}\n")
    else:
        import json
        if len(images) == 1:  # an album needs 2-10 items, so a single image goes as a photo
            im = images[0]
            r = requests.post(f"{API}/sendPhoto", timeout=120, files={"photo": (im.name, im.read_bytes(), "image/png")}, data={
                "chat_id": CHAT_ID, "message_thread_id": THREAD_ID, "caption": caption, "parse_mode": "HTML"})
            res = r.json()
            print("images", r.status_code, res.get("ok"), [res.get("result", {}).get("message_id")], res.get("description", ""))
            sys.exit(0 if r.ok else 1)
        media, files = [], {}
        for i, im in enumerate(images):
            item = {"type": "photo", "media": f"attach://img{i}"}
            if i == 0 and caption:
                item.update(caption=caption, parse_mode="HTML")
            media.append(item)
            files[f"img{i}"] = (im.name, im.read_bytes(), "image/png")
        r = requests.post(f"{API}/sendMediaGroup", timeout=120, files=files, data={
            "chat_id": CHAT_ID, "message_thread_id": THREAD_ID, "media": json.dumps(media)})
        res = r.json()
        ids = [m.get("message_id") for m in res.get("result", [])] if res.get("ok") else []
        print("images", r.status_code, res.get("ok"), ids, res.get("description", ""))
        if not r.ok:
            sys.exit(1)
