"""Reads the City League winners (優勝) from Pokekameshi's daily roundup pages."""
import html as _html
import re
import time

import requests

UA = {"User-Agent": "tpci-tracker/1.0 (+https://github.com/69sebastianfok-cloud/tpci-tracker)"}


def strip_tags(s):
    s = re.sub(r"<br\s*/?>", "\n", s, flags=re.I)
    return _html.unescape(re.sub(r"<[^>]+>", "", s)).replace("\xa0", " ").strip()


def deck_code(image):
    return re.sub(r"\.[a-z]+$", "", image.rsplit("/", 1)[-1], flags=re.I)[:26]


def parse_winners(page):
    start = page.find('<div class="entry-content')
    body = page[start:] if start >= 0 else page
    heads = [(m.group(1), strip_tags(m.group(2)), m.start(), m.end())
             for m in re.finditer(r"<h([23])[^>]*>(.*?)</h\1>", body, flags=re.S)]
    winners, venue = [], ""
    for i, (level, text, _s, end) in enumerate(heads):
        if level == "2":
            if "：" in text:
                venue = text
            continue
        if not text.startswith("優勝：") or not venue:
            continue
        block = body[end:heads[i + 1][2] if i + 1 < len(heads) else None]
        pm = re.search(r"プレイヤー：(.*?)選手", block, flags=re.S)
        handle = re.search(r"(?:x|twitter)\.com/([A-Za-z0-9_]+)", pm.group(1)) if pm else None
        player = strip_tags(pm.group(1)) if pm else ""
        if (not player or re.search(r"\?{2,}", player)) and handle:
            player = "@" + handle.group(1)
        im = re.search(r'<img[^>]+src="(https://pokekameshi\.com/wp-content/uploads/\d{4}/\d{2}/[^"]+?\.(?:jpg|jpeg|png|webp))"', block)
        if not im or re.search(r"-\d+x\d+\.", im.group(1)):
            continue
        q = re.search(r'<blockquote class="twitter-tweet".*?</blockquote>', block, flags=re.S)
        u = re.search(r"https://(?:x|twitter)\.com/[A-Za-z0-9_]+/status/\d+", q.group(0)) if q else None
        winners.append({"venue": venue, "deck": text[len("優勝："):].strip(), "player": player,
                        "image": im.group(1), "code": deck_code(im.group(1)),
                        "tweet": strip_tags(q.group(0)) if q else "", "tweet_url": u.group(0) if u else ""})
    return winners


def page_numbers(page, base):
    return sorted({int(n) for n in re.findall(re.escape(base) + r"(\d+)/", page)})


def fetch(url):
    """Page text; None when the page is not published (404). Raises on any other failure."""
    err = None
    for attempt in range(3):
        try:
            r = requests.get(url, headers=UA, timeout=60)
            if r.status_code == 404:
                return None
            r.raise_for_status()
            r.encoding = "utf-8"
            return r.text
        except requests.RequestException as e:
            err = e
            time.sleep(5 * (attempt + 1))
    raise RuntimeError(f"could not read {url}: {type(err).__name__} {getattr(err.response, 'status_code', '')}")


def read_day(day, from_page=1):
    """(winners, last page fully read, problems) for a YYYY-MM-DD results date. winners is None if there is no roundup."""
    base = f"https://pokekameshi.com/cityleague{day.replace('-', '')}/"
    first = fetch(base)
    if first is None or "優勝" not in first:
        return None, 0, []
    winners, problems, failed = parse_winners(first), [], []
    pages = page_numbers(first, base)
    for n in pages:
        if n < max(2, from_page):
            continue
        time.sleep(1.5)
        try:
            page = fetch(f"{base}{n}/")
            if page is None:
                failed.append(n)
                continue
            winners += parse_winners(page)
        except RuntimeError as e:
            failed.append(n)
            problems.append(str(e))
    return winners, (min(failed) if failed else max([1] + pages)), problems
