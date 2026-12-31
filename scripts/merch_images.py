"""Find product photos on the pages an alert links to. Run directly to list candidates for everything in the queue."""
import json
import math
import os
import re
import sys
from pathlib import Path
from urllib.parse import urljoin

import requests

UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/126 Safari/537.36"}
SKIP = re.compile(r"logo|icon|sprite|banner|btn|arrow|sns|header|footer|avatar|blank|loading|pixel|\.svg|\.gif", re.I)


def x_token(id_):
    """The token X's own post embed sends: base 36 of id / 1e15 * pi, without zeros and the dot."""
    v, d = int(id_) / 1e15 * math.pi, "0123456789abcdefghijklmnopqrstuvwxyz"
    n, f, out, frac = int(v), v % 1, "", ""
    while n:
        n, r = divmod(n, 36)
        out = d[r] + out
    for _ in range(8):
        f *= 36
        frac += d[int(f)]
        f %= 1
    return (out + frac).replace("0", "")


def candidates(url):
    m = re.search(r"(?:x|twitter)\.com/\w+/status/(\d+)", url)
    if m:
        r = requests.get("https://cdn.syndication.twimg.com/tweet-result", params={"id": m.group(1), "token": x_token(m.group(1)), "lang": "ja"}, headers=UA, timeout=30)
        j = r.json() if r.ok and r.text.strip() else {}
        if not j.get("mediaDetails"):
            print("x post", r.status_code, r.text[:120])
        shots = [d.get("media_url_https") for d in j.get("mediaDetails") or []]
        return [s + "?name=large" for s in shots if s]
    m = re.search(r"youtube\.com/watch\?v=([\w-]+)", url)
    if m:
        return [f"https://i.ytimg.com/vi/{m.group(1)}/hqdefault.jpg"]
    r = requests.get(url, headers=UA, timeout=30)
    if not r.ok:
        print("page", r.status_code, url)
        return []
    h = r.text
    og = re.findall(r'<meta[^>]+(?:property|name)=["\'](?:og:image|twitter:image)["\'][^>]+content=["\']([^"\']+)', h)
    og += re.findall(r'<meta[^>]+content=["\']([^"\']+)["\'][^>]+(?:property|name)=["\']og:image["\']', h)
    img = [i for i in re.findall(r'<img[^>]+(?:data-src|src)=["\']([^"\']+)', h) if not SKIP.search(i) and not i.startswith("data:")]
    out = []
    for i in img + og:
        u = urljoin(r.url, i.replace("&amp;", "&"))
        if u.startswith("https://") and u not in out:
            out.append(u)
    return out


if __name__ == "__main__":
    for u in os.environ.get("URLS", "").split():
        try:
            got = candidates(u)
        except Exception as ex:  # noqa: BLE001
            got = [f"failed {type(ex).__name__} {ex}"[:200]]
        print("##", u, len(got), *got[:60], sep="\n   ")
    if os.environ.get("URLS"):
        raise SystemExit
    for id_, e in json.loads(Path("state/merch_queue.json").read_text(encoding="utf-8")).items():
        print("##", id_)
        for l in e["links"]:
            try:
                got = candidates(l["url"])
            except Exception as ex:  # noqa: BLE001
                got = [f"failed {type(ex).__name__} {ex}"[:200]]
            print("  ", l["url"], len(got))
            for g in got[:90]:
                print("      ", g)
