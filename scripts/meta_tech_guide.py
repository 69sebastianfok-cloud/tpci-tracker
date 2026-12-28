"""Tech guide image: every main tech, what it does, what it counters, share, and the measured result.

  python scripts/meta_tech_guide.py --tech tech_log.txt --label "14–27 Dec 2026" --out 3_tech_guide.png
Descriptions: data/tech_cards.json "guide". Results: POOL lines of the meta_tech_full log, only for decks in "targets".
Strong = |z| >= 3, likely = |z| >= 2 (2+ matchups or 80+ games); early sign = |z| >= 2 in one matchup.
"""
import argparse, json, re
from pathlib import Path
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import FancyBboxPatch
ap = argparse.ArgumentParser()
for x in ("tech", "label", "out"):
    ap.add_argument("--" + x, required=True)
a = ap.parse_args()
o = json.loads((Path(__file__).resolve().parent.parent / "data/tech_cards.json").read_text(encoding="utf-8"))
P, U, D = {}, {}, {}
for l in Path(a.tech).read_text(encoding="utf-8").splitlines():
    f = re.sub(r"^\ufeff?\d{4}-\d\d-\d\dT[\d:.]+Z ", "", l).split("\t")
    if f[0] == "POOL": P[(f[2], f[1])] = (float(f[3]), int(f[4]), float(f[6]), int(f[7]))
    if f[0] == "USAGE":
        U[f[1]] = float(f[2])
        D[f[1]] = [(d.rsplit(":", 1)[0], int(d.rsplit(":", 1)[1])) for d in f[4].split(";") if ":" in d]
SH = {"Alakazam Dudunsparce": "Alakazam Dudun", "Mega Excadrill": "Excadrill", "Ogerpon Meganium Hydrapple": "Hydrapple", "Lucario Hariyama": "Lucario Hari", "Mega Venusaur": "Venusaur",
      "Mega Rayquaza": "Rayquaza", "Mega Greninja": "M. Greninja", "Dragapult Dudunsparce": "Pult Dudun", "Dragapult Dusknoir": "Pult Dusknoir", "Dragapult Blaziken": "Pult Blaziken",
      "Lopunny Dudunsparce": "Lopunny Dudun", "Raging Bolt Ogerpon": "Raging Bolt", "N's Zoroark": "Zoroark", "Ethan's Typhlosion": "Typhlosion", "Grimmsnarl Froslass": "Grimmsnarl",
      "Manectric Eelektrik": "Manectric", "Mega Charizard Y": "Charizard Y", "Talonflame Dusknoir": "Talonflame", "Mega Camerupt": "Camerupt", "Kangaskhan Bouffalant": "Bouffalant"}
rnd = lambda x: int(abs(x) + 0.5)
STY = {"STRONG": ("#0b6b2e", "#ffffff"), "LIKELY": ("#cdeed6", "#0b4d22"), "EARLY SIGN": ("#fff0c2", "#6b4a00"),
       "NO CLEAR EFFECT": ("#e9ebf1", "#4a4f5c"), "TOO FEW GAMES": ("#ffffff", "#6d7280")}


def result(c):
    r = [(P[(c, d)], d) for d in o["targets"].get(c, []) if (c, d) in P and d not in o["no_effect_on"].get(c, [])]
    if not r: return "TOO FEW GAMES", ""
    (e, w, z, k), d = min(r, key=lambda x: x[0][2])
    broad = k >= 2 or w >= 80
    t = "NO CLEAR EFFECT" if z > -2 else "EARLY SIGN" if not broad else "STRONG" if z <= -3 else "LIKELY"
    return t, "" if t == "NO CLEAR EFFECT" else f"{SH.get(d, d)} −{rnd(e)}"


n = sum(len(g[1]) for g in o["guide"]); G = len(o["guide"])
Hi = 1.35 + 0.42 * n + 0.42 * G + 1.0
plt.rcParams["font.family"] = "DejaVu Sans"
fig = plt.figure(figsize=(16.6, Hi), dpi=180, facecolor="#f6f7fb")
ax = fig.add_axes([0, 0, 1, 1]); ax.set_xlim(0, 16.6); ax.set_ylim(0, Hi); ax.axis("off")
box = lambda x, y, w, h, c, r=.08, **k: ax.add_patch(FancyBboxPatch((x, y), w, h, boxstyle=f"round,pad=0,rounding_size={r}", facecolor=c, edgecolor=k.get("ec", "none"), lw=1))
box(.15, Hi - 1.05, 16.3, .92, "#1d2b4f", .12)
ax.text(.4, Hi - .45, "TECH CARD GUIDE — what each one counters", fontsize=19, fontweight="bold", color="white", va="center")
ax.text(.4, Hi - .83, f"TPCi Standard · {a.label} · Limitless online events (32+ players)", fontsize=10, color="#c9d3ea", va="center")
X = dict(card=.35, does=2.95, vs=6.7, share=10.15, play=10.4, res=14.35)
y = Hi - 1.32
for k, t in (("card", "Card"), ("does", "What it does"), ("vs", "Meant to counter"), ("play", "Played in (% of that deck's lists)"), ("res", "Measured result")):
    ax.text(X[k], y, t, fontsize=9.5, color="#5f6472", va="center")
ax.text(X["share"], y, "Lists", fontsize=9.5, color="#5f6472", va="center", ha="right")
y -= .33
for g, cards in o["guide"]:
    ax.text(.35, y, g, fontsize=10, fontweight="bold", color="#1d2b4f", va="center"); y -= .4
    for i, (c, does, vs) in enumerate(cards):
        box(.15, y - .19, 16.3, .38, "#ffffff" if i % 2 == 0 else "#eef1f8", .05)
        ax.text(X["card"], y, c, fontsize=10.5, fontweight="bold", va="center", color="#191919")
        ax.text(X["does"], y, does, fontsize=9.3, va="center", color="#191919")
        ax.text(X["vs"], y, vs, fontsize=9.3, va="center", color="#191919")
        ax.text(X["share"], y, f"{U[c]:.1f}%" if c in U else "<1%", fontsize=9.5, va="center", ha="right", color="#191919")
        top = [(d, q) for d, q in D.get(c, []) if q >= 8][:3]  # the decks supplying the most copies
        top.sort(key=lambda t: -t[1])
        ax.text(X["play"], y, ", ".join(f"{SH.get(d, d)} {q}%" for d, q in top) or "scattered", fontsize=9.0, va="center", color="#191919")
        t, d = result(c); bg, fg = STY[t]
        box(X["res"], y - .15, 1.95, .3, bg, .07, ec="#c9cedb" if t == "TOO FEW GAMES" else "none")
        ax.text(X["res"] + .975, y, f"{d} · {t.lower()}" if d else t.lower(), fontsize=7.8, fontweight="bold" if d else "normal", va="center", ha="center", color=fg)
        print(c, U.get(c), t, d, top); y -= .42
    y -= .02
ax.text(.35, .5, "Result = win-rate points the deck loses against lists running the card (same matchup, with vs without). Strong: z ≥ 3. Likely: z ≥ 2. Played in = the decks with the most lists running it.", fontsize=8.8, color="#5f6472", va="center")
ax.text(.35, .25, "Early sign = one matchup only, can still be luck. No clear effect = not proven, not proof that the card is bad.", fontsize=8.8, color="#5f6472", va="center")
fig.savefig(a.out, facecolor="#f6f7fb")
