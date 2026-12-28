"""Japanese -> English names for decks, stores and matchup lists. Free: word lists only, no AI.

Anything not in the lists is never guessed silently: it is returned with sure=False and reported.
"""
import datetime as dt
import json
import re
import unicodedata
from pathlib import Path

DIR = Path(__file__).resolve().parent.parent / "decklists"
NAMES = json.loads((DIR / "names.json").read_text(encoding="utf-8"))
SPECIES = json.loads((DIR / "species.json").read_text(encoding="utf-8"))
VENUES = json.loads((DIR / "venues.json").read_text(encoding="utf-8"))
JA = re.compile(r"[\u3040-\u30ff\u3400-\u9fff]")


def norm(s):
    s = unicodedata.normalize("NFKC", s or "").replace("\ufe0f", "").replace("\ufe0e", "")
    return re.sub(r"\s+", "", s).replace("・", "/").upper()


DECKS = {norm(k): v for k, v in NAMES["decks"].items()}
WORDS = {**{norm(k): v for k, v in SPECIES.items()}, **{norm(k): v for k, v in NAMES["words"].items()}}
WORD_KEYS = sorted(WORDS, key=len, reverse=True)
SLOP = ("Kangaskhan Bullet", "Kangaskhan Box", "Clefairy Bullet", "Raging Bolt")


def piece(s):
    """(English, sure) for one deck name without a slash."""
    if s in DECKS:
        return DECKS[s]["en"], not DECKS[s].get("unsure")
    m = re.fullmatch(r"溶岩洞(.+)|(.+)\(?溶岩洞\)?", s)
    if m:
        en, sure = piece((m.group(1) or m.group(2)).strip("()"))
        return f"{en} (Legendary Pyroduct)", sure
    s = re.sub(r"EX$", "", s)
    if s in DECKS:
        return DECKS[s]["en"], not DECKS[s].get("unsure")
    out, i = [], 0
    while i < len(s):
        key = next((k for k in WORD_KEYS if s.startswith(k, i)), None)
        if not key:
            return s, False
        out.append(WORDS[key])
        i += len(key)
    return " ".join(out), bool(out)


def deck(jp):
    """{'en', 'group', 'sure'}: group is the archetype the list is posted under."""
    key = norm(jp)
    if key in DECKS:
        d = DECKS[key]
        return {"en": d["en"], "group": d["group"], "sure": not d.get("unsure")}
    parts = [piece(p) for p in key.split("/") if p]
    if not parts:
        return {"en": jp, "group": jp, "sure": False}
    sure = all(p[1] for p in parts)
    if not sure:
        return {"en": jp.strip(), "group": jp.strip(), "sure": False}  # never half-translated
    en, group = "/".join(p[0] for p in parts), parts[0][0]
    if "Alakazam" in en:
        group = "Alakazam"
    elif any(x in en for x in SLOP):
        group = "Slop Box"
    return {"en": en, "group": group, "sure": True}


def venue(jp):
    """(English, sure). An unknown store keeps its Japanese name with the prefecture in English."""
    if jp in VENUES["stores"]:
        return VENUES["stores"][jp], True
    pref, _, store = jp.partition("：")
    return f"{store.strip()}, {VENUES['prefectures'].get(pref, pref)}", False


WIN, LOSS, TIE = "⭕◯〇○⚪✅🙆", "❌✖☓×✕✗", "🔺△"
RESULT = re.compile(f"([{WIN}{LOSS}{TIE}])")
SEED = re.compile(r"予選[^\d\n]{0,6}(\d{1,2})位|(\d{1,2})位(?:通過|抜け)")


def won(tweet, day=None):
    """The embedded post, cleaned, if it is clearly about winning (and from the event day or the two days after)."""
    t = unicodedata.normalize("NFKC", tweet or "").replace("\ufe0f", "").replace("\ufe0e", "").replace("\u2060", "")
    if day:
        m = re.search(r"([A-Z][a-z]+ \d{1,2}, 20\d\d)\s*$", t)
        if not m or not 0 <= (dt.datetime.strptime(m.group(1), "%B %d, %Y").date() - dt.date.fromisoformat(day)).days <= 2:
            return ""
    t = re.sub(r"(?:pic\.twitter\.com/\S*?)?— [^\n]*$", "", t)
    if not re.search(r"優勝|全勝", t) or re.search(r"準優勝|ベスト\s*\d|BEST\s*\d|TOP\s*\d|予選落ち", t, flags=re.I):
        return ""
    return t


def own_deck(tweet, day=None):
    """The deck the winner says they used (使用デッキ), or None."""
    m = re.search(r"使用(?:デッキ)?\s*[:.。]?\s*([^\n]+)", won(tweet, day))
    d = deck(m.group(1)) if m else None
    return d if d and d["sure"] else None


def winner_deck(jp, tweet, day):
    """The results site's deck name, made more exact only for Crushing Hammer and Bomb versions of the same deck."""
    d, o = deck(jp), own_deck(tweet, day)
    if o and o["en"] != d["en"] and re.match(r"Crushing Hammer |Bomb ", o["en"]) and o["en"].split(" ", 1 if o["en"].startswith("Bomb") else 2)[-1] == d["en"]:
        return o
    return d


def read_matchups(tweet, deck_jp, day=None):
    """Strict reading of the winner's own results list in the embedded post.

    Returns the matchup lines only if the post says they won and every line is understood with
    certainty; otherwise None and the nightly trawl handles it. Never returns a partial list.
    """
    t = won(tweet, day)
    mine, own = deck(deck_jp), own_deck(tweet, day)
    if not t or not mine["sure"]:
        return None
    if own and not set(re.findall(r"[A-Z][a-z]{3,}", own["en"])) & set(re.findall(r"[A-Z][a-z]{3,}", mine["en"] + " " + mine["group"])):
        return None  # the post is about another deck, so probably another event or person
    section, rounds, split = "swiss", {"swiss": [], "top": []}, False
    for line in t.split("\n"):
        line = line.strip()
        marks = RESULT.findall(line)
        if re.match(r"^\W*(トナメ|本戦|本選|決勝トーナメント|決勝T|トーナメント)", line) or (
                not marks and rounds["swiss"] and SEED.search(line)):
            section = "top"
        if not marks:
            if section and re.match(r"^\s*(?:\d+\s*[.)回戦]|VS)", line, flags=re.I) or (rounds["swiss"] and piece(norm(line))[1]):
                return None  # a round without a readable result
            continue
        if len(marks) > 1:
            return None
        name = RESULT.sub(" ", line)
        name = re.sub(r"\((?:再戦|初戦)\)", "", name).strip()
        name = re.sub(r"^(?:予選|トナメ)?\s*(?:\d+\s*(?:回戦|戦目)|\d+\s*[.):、]|\d+\s+|準々決勝|準決勝|準々|決勝|準\s|決\s)\s*", "", name)
        name = re.sub(r"^(?:先攻|後攻|先行|後行|先|後|VS\.?|[:.\s])+", "", name, flags=re.I)
        name = re.sub(r"(?:\s|再戦|先攻|後攻|先行|後行|先|後)+$", "", name)
        key = norm(name)
        if key in ("ミラー", "同型"):
            d = mine
        elif key in ("不戦勝", "BYE"):
            d = {"en": "Bye", "group": "Bye", "sure": True}
        else:
            d = deck(name)
        if not d["sure"] or JA.search(d["en"]):
            return None
        shown = "Slop Box" if d["group"] == "Slop Box" else "Alakazam" if d["en"] == "Clefairy/Alakazam" else d["en"]
        rounds[section].append((shown, "✅" if marks[0] in WIN else "❌" if marks[0] in LOSS else "(tie)"))
    sw, top = rounds["swiss"], rounds["top"]
    if not 4 <= len(sw) <= 8 or not 2 <= len(top) <= 4 or any(r != "✅" for _, r in top):
        return None
    if sum(r == "❌" for _, r in sw) > 2:
        return None
    s = SEED.search(t)
    seed = int(s.group(1) or s.group(2)) if s else 0
    suf = {1: "st", 2: "nd", 3: "rd"}.get(seed, "th")
    text = "Swiss: " + ", ".join(f"{o} {r}" for o, r in sw) + (f" ({seed}{suf} seed)" if 1 <= seed <= 16 else "")
    return text + "\nTop cut: " + ", ".join(f"{o} {r}" for o, r in top)


def record(matchups):
    """Overall record counted from complete matchup lines, or ''."""
    lines = [x for x in (matchups or "").split("\n") if re.match(r"(Swiss|Top cut|All rounds):", x)]
    if not lines or "not stated" in matchups:
        return ""
    items = [i for x in lines for i in re.split(r",\s*", x.split(":", 1)[1])]
    if any(not re.search(r"✅|❌|\(tie\)", i) for i in items):
        return ""
    if lines[0].startswith("Swiss") and len(lines) < 2:
        return ""
    w, l, t = (sum(k in i for i in items) for k in ("✅", "❌", "(tie)"))
    return f"{w}-{l}" + (f"-{t}" if t else "")
