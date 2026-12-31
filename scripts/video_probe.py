"""Find YouTube channel ids and show what their public feed holds. TARGETS = handles, channel ids, watch links or ?search words, one per line."""
import json
import os
import re
import xml.etree.ElementTree as ET

import requests

UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) Chrome/126 Safari/537.36", "Accept-Language": "en"}
NS = {"a": "http://www.w3.org/2005/Atom", "y": "http://www.youtube.com/xml/schemas/2015", "m": "http://search.yahoo.com/mrss/"}


def get(u, **k):
    return requests.get(u, headers=UA, cookies={"SOCS": "CAI"}, timeout=30, **k)


for t in filter(None, map(str.strip, os.environ["TARGETS"].splitlines())):
    print("##", t)
    try:
        if t.startswith("?"):
            h = get("https://www.youtube.com/results", params={"search_query": t[1:], "sp": "EgIQAg=="}).text
            for cid, name, subs in re.findall(r'"channelRenderer":\{"channelId":"([^"]+)","title":\{"simpleText":"([^"]+)"\}.*?"simpleText":"([^"]*subscribers|@[^"]+)"', h)[:5]:
                print("   found", cid, name, subs)
            continue
        if "watch?v=" in t:
            o = get("https://www.youtube.com/oembed", params={"url": t, "format": "json"}).json()
            print("   video:", o["title"], "|", o["author_name"], o["author_url"])
            t = o["author_url"]
        cid = t if t.startswith("UC") else None
        if not cid:
            r = get(t if t.startswith("http") else "https://www.youtube.com/" + t)
            m = re.search(r'<link rel="canonical" href="https://www.youtube.com/channel/(UC[\w-]{22})"', r.text) or re.search(r'"externalId":"(UC[\w-]{22})"', r.text)
            if not m:
                print("   no channel", r.status_code)
                continue
            cid = m.group(1)
        f = get("https://www.youtube.com/feeds/videos.xml", params={"channel_id": cid})
        x = ET.fromstring(f.content)
        print("  ", cid, x.findtext("a:title", namespaces=NS), f.status_code)
        for e in x.findall("a:entry", NS)[:12]:
            v = e.find("m:group/m:community/m:statistics", NS)
            print("    ", e.findtext("a:published", namespaces=NS)[:16], e.find("a:link", NS).get("href"), e.findtext("a:title", namespaces=NS), "| views", v.get("views") if v is not None else "-")
    except Exception as ex:  # noqa: BLE001
        print("   failed", type(ex).__name__, str(ex)[:120])
