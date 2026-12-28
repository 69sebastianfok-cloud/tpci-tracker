"""Probe labs.limitlesstcg.com (prints only): can we read it from GitHub Actions, and where is the data?

Fetches the home page and a known event page, prints status codes, page sizes, event links found,
and any embedded JSON / data endpoints (e.g. __NEXT_DATA__, __data.json, /api/), so we can decide how to read
round-by-round results for majors.
"""
import re

import requests

UA = {"User-Agent": "Mozilla/5.0 (tpci-tracker labs probe)"}
BASE = "https://labs.limitlesstcg.com"


def get(url):
    try:
        r = requests.get(url, headers=UA, timeout=60)
        print(f"GET {url} -> {r.status_code} {r.headers.get('content-type', '')} {len(r.text)} chars")
        return r
    except Exception as e:  # noqa: BLE001
        print(f"GET {url} -> ERROR {e}")
        return None


def scan(r, label):
    if r is None or not r.ok:
        return
    t = r.text
    links = sorted(set(re.findall(r'href="(/\d{4}[^"]*)"', t)))
    print(f"  [{label}] event-style links: {len(links)}; first 40:")
    for l in links[:40]:
        print("   ", l)
    for pat in ["__NEXT_DATA__", "__data.json", "__sveltekit", "/api/", "application/json", "window.__", "data-sveltekit", "_app/"]:
        if pat in t:
            i = t.index(pat)
            print(f"  [{label}] contains {pat!r}: ...{t[max(0, i - 80):i + 160]!r}")
    titles = re.findall(r"<title>(.*?)</title>", t, re.S)
    print(f"  [{label}] title: {titles[:1]}")
    rows = re.findall(r"<tr[^>]*>", t)
    print(f"  [{label}] table rows: {len(rows)}")
    txt = re.sub(r"<[^>]+>", " ", t)
    txt = re.sub(r"\s+", " ", txt)
    print(f"  [{label}] text sample: {txt[:600]!r}")


home = get(BASE + "/")
scan(home, "home")
decks = get(BASE + "/0083/decks")
scan(decks, "0083 decks")
slugs = sorted(set(re.findall(r'href="/0083/decks/([a-z0-9-]+)"', decks.text))) if decks is not None and decks.ok else []
print("0083 deck slugs:", len(slugs), slugs[:60])
for sl in slugs[:2]:
    scan(get(f"{BASE}/0083/decks/{sl}/matchups"), f"0083 {sl} matchups")
for path in ["/0083/standings", "/0083/decks/dragapult-ex/matchups/__data.json", "/0083/__data.json", "/api/tournaments"]:
    r = get(BASE + path)
    if r is not None and r.ok and "json" in r.headers.get("content-type", ""):
        print("  json sample:", r.text[:800])
    elif r is not None and r.ok:
        scan(r, path)
