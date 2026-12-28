"""Build the weekly meta infographics (PNG) from the meta_deep and meta_tech logs.

Every number is read from the logs; the config only chooses what to show:

  python scripts/meta_infographics.py --deep deep.txt --tech tech.txt --config cfg.json --out posts/meta/2026-12-28

cfg.json:
{
  "week_label": "21–27 Dec 2026",        # past week (wk0)
  "prev_label": "7–13 Dec",              # wk2
  "h2h_label": "14–27 Dec 2026",         # last 14 days
  "status": {"Dragapult Blaziken": "rising", "Dragapult": "falling", ...},   # must match the text post
  "decks": [...optional list of section-A names; default top 13 by this week's share],
  "h2h_decks": [...optional; default the decks in section B],
  "tech": [["Moltres", "Mega Excadrill"],                  # pooled effect (all matchups)
           ["Moltres", "Mega Excadrill", "Dragapult"]],    # controlled: target vs that opponent
  "types": {"New Deck": ["Fire", "ND"]}                    # optional badge overrides
}
Writes 1_meta_snapshot.png, 2_head_to_head.png, 3_tech_impact.png and data_check.txt
(every plotted value with the log line it came from, for the accuracy review).
"""
import argparse
import json
import re
import sys
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.colors import LinearSegmentedColormap
from matplotlib.patches import Ellipse, FancyBboxPatch

ap = argparse.ArgumentParser()
ap.add_argument("--deep", required=True)
ap.add_argument("--tech", required=True)
ap.add_argument("--config", required=True)
ap.add_argument("--out", required=True)
a = ap.parse_args()
cfg = json.loads(Path(a.config).read_text(encoding="utf-8"))
OUT = Path(a.out); OUT.mkdir(parents=True, exist_ok=True)
rnd = lambda x: int(x + 0.5)  # round half up, like the text post
strip_ts = lambda t: re.sub(r"^\d{4}-\d\d-\d\dT[\d:.]+Z ", "", t, flags=re.M)
deep = strip_ts(Path(a.deep).read_text(encoding="utf-8"))
tech = strip_ts(Path(a.tech).read_text(encoding="utf-8"))
check = []

# ---------------- style
TXT, TXT2, GRID = "#191919", "#5f6472", "#e3e6ee"
BLUE, RED, GRAY, NAVY, BG = "#257de0", "#ec4647", "#9c9c9c", "#1d2b4f", "#f6f7fb"
plt.rcParams.update({"font.family": "DejaVu Sans", "text.color": TXT, "axes.labelcolor": TXT2,
                     "xtick.color": TXT2, "ytick.color": TXT})
TYPE = {"Fire": "#e8572a", "Grass": "#3a9e45", "Water": "#2f80d8", "Psychic": "#9b4fd1", "Darkness": "#3d3f5a",
        "Metal": "#7d8b99", "Fighting": "#b5622d", "Dragon": "#c79a1e", "Lightning": "#d9b400", "Colorless": "#a3a3a3"}
TYPES = {"Dragapult": ("Dragon", "DP"), "Dragapult Blaziken": ("Fire", "DB"), "Dragapult Dudunsparce": ("Dragon", "DD"),
         "Dragapult Dusknoir": ("Dragon", "DK"), "Basic Box": ("Colorless", "BB"), "N's Zoroark": ("Darkness", "NZ"),
         "Mega Excadrill": ("Metal", "EX"), "Mega Rayquaza": ("Dragon", "RQ"), "Slowking": ("Psychic", "SK"),
         "Mega Venusaur": ("Grass", "VN"), "Ogerpon Meganium Hydrapple": ("Grass", "HY"), "Lucario Hariyama": ("Fighting", "LU"),
         "Mega Lucario": ("Fighting", "ML"), "Alakazam Dudunsparce": ("Psychic", "AZ"), "Rocket's Honchkrow": ("Darkness", "HK"),
         "Mega Greninja": ("Water", "GR"), "Greninja": ("Water", "GN"), "Dhelmise": ("Grass", "DH"),
         "Talonflame Dusknoir": ("Fire", "TD"), "Festival Lead": ("Grass", "FL"), "Crustle": ("Grass", "CR"),
         "Ethan's Typhlosion": ("Fire", "TY"), "Toucannon": ("Colorless", "TC"), "Cynthia's Garchomp": ("Fighting", "CG")}
for k, v in cfg.get("types", {}).items():
    TYPES[k] = tuple(v)
SHORT = {"Ogerpon Meganium Hydrapple": "Ogerpon Hydrapple"}
H2H_SHORT = {"Dragapult Blaziken": "Blaziken", "Mega Excadrill": "Excadrill", "Mega Rayquaza": "Rayquaza",
             "Mega Venusaur": "Venusaur", "Ogerpon Meganium Hydrapple": "Hydrapple", "Lucario Hariyama": "Lucario",
             "Alakazam Dudunsparce": "Alakazam", "Rocket's Honchkrow": "Honchkrow", "Mega Greninja": "Greninja"}
unknown = set()


def tinfo(deck):
    if deck in TYPES:
        return TYPES[deck]
    unknown.add(deck)
    return ("Colorless", "".join(w[0] for w in re.sub(r"[^A-Za-z ]", "", deck).split()[:2]).upper() or "?")


def badge(fig, x, y, deck, r=0.017):
    t, ini = tinfo(deck)
    w, h = fig.get_size_inches()
    fig.patches.append(Ellipse((x, y), 2 * r, 2 * r * w / h, transform=fig.transFigure, facecolor=TYPE[t],
                               edgecolor="white", lw=1.8, figure=fig, zorder=5))
    fig.text(x, y, ini, ha="center", va="center", fontsize=r * 480, fontweight="bold", color="white", zorder=6)


def card(fig, x, y, w, h):
    fig.patches.append(FancyBboxPatch((x, y), w, h, boxstyle="round,pad=0,rounding_size=0.015", transform=fig.transFigure,
                                      facecolor="white", edgecolor="#e1e4ec", lw=1, figure=fig, zorder=0))


def header(fig, title, sub, h=0.1):
    fig.patches.append(FancyBboxPatch((0.015, 1 - h - 0.012), 0.97, h, boxstyle="round,pad=0,rounding_size=0.015",
                                      transform=fig.transFigure, facecolor=NAVY, edgecolor="none", figure=fig, zorder=0))
    fig.text(0.04, 1 - 0.012 - h * 0.38, title, fontsize=19, fontweight="bold", color="white", va="center")
    fig.text(0.04, 1 - 0.012 - h * 0.76, sub, fontsize=9.5, color="#c9d3ea", va="center")


def typelegend(fig, y, decks, x=0.04):
    used = []
    for d in decks:
        t = tinfo(d)[0]
        if t not in used:
            used.append(t)
    w, h = fig.get_size_inches()
    for t in [t for t in TYPE if t in used]:
        fig.patches.append(Ellipse((x, y), 0.013, 0.013 * w / h, transform=fig.transFigure, facecolor=TYPE[t],
                                   edgecolor="none", figure=fig))
        fig.text(x + 0.012, y, t, fontsize=8.5, color=TXT2, va="center")
        x += 0.03 + 0.0088 * len(t)


def foot(fig, text, y):
    fig.text(0.04, y, text, fontsize=8.3, color=TXT2, va="bottom")


def clean(ax):
    for s in ax.spines.values():
        s.set_visible(False)
    ax.tick_params(which="both", length=0)
    ax.set_facecolor("none")
    ax.set_zorder(3)


# ---------------- 1. snapshot (section A)
A = {}
for m in re.finditer(r"^\s+(.+?)\s+wk2:\s+([\d.]+)% WR ([\d.]+) \(n=(\d+)\) \| wk1:\s+([\d.]+)% WR ([\d.]+) \(n=(\d+)\) \| "
                     r"wk0:\s+([\d.]+)% WR ([\d.]+) \(n=(\d+)\)", deep, re.M):
    A[m.group(1).strip()] = dict(wk2=float(m.group(2)), wk1=float(m.group(5)), wk0=float(m.group(8)),
                                 wr=float(m.group(9)), n=int(m.group(10)), line=m.group(0).strip())
if not A:
    sys.exit("section A not found in deep log")
decks = cfg.get("decks") or sorted([d for d in A if d != "Other"], key=lambda d: -A[d]["wk0"])[:13]
missing = [d for d in decks if d not in A]
if missing:
    sys.exit(f"decks not in section A: {missing}")
status = cfg.get("status", {})


def stat(d):
    s = status.get(d)
    if s is None:
        diff = round(A[d]["wk0"] - A[d]["wk2"], 1)
        s = "rising" if diff >= 0.4 else "falling" if diff <= -0.4 else "steady"
        if status:
            check.append(f"WARN status for {d} not in config, computed '{s}' from {A[d]['wk2']}->{A[d]['wk0']}")
    return {"rising": "r", "falling": "f", "steady": "s"}[s]


rows = sorted(decks, key=lambda d: A[d]["wk0"])
check.append("== 1_meta_snapshot: deck | wk2 -> wk0 share | win rate | status | source")
for d in reversed(rows):
    check.append(f"{d} | {A[d]['wk2']} -> {A[d]['wk0']} | {A[d]['wr']} | {status.get(d, '?')} | {A[d]['line']}")
fig = plt.figure(figsize=(10, 8.4), dpi=200, facecolor=BG)
header(fig, "META SNAPSHOT — who's up, who's down",
       f"TPCi Standard · {cfg['prev_label']} → {cfg['week_label']} · Limitless TCG online events (32+ players)")
card(fig, 0.015, 0.075, 0.97, 0.79)
ax = fig.add_axes([0.30, 0.185, 0.68, 0.645]); clean(ax)
N = len(rows)
xmax = max(max(A[d]["wk2"], A[d]["wk0"]) for d in rows)
step = 2 if xmax <= 10 else 4
xend = (int(xmax / step) + 1) * step
sc = 9.0 / xend  # plot region 0..9 data units
for i, d in enumerate(rows):
    s = stat(d); col = {"r": BLUE, "f": RED, "s": GRAY}[s]
    w2, w0, wr = A[d]["wk2"] * sc, A[d]["wk0"] * sc, A[d]["wr"]
    if i % 2 == 0:
        ax.axhspan(i - .5, i + .5, color="#f3f5fa", zorder=0)
    ax.plot([w2, w0], [i, i], color=col, lw=3, alpha=.45, solid_capstyle="round", zorder=1)
    ax.scatter([w2], [i], s=55, color="white", edgecolor=GRAY, lw=2, zorder=2)
    ax.scatter([w0], [i], s=100, color=col, edgecolor="white", lw=2, zorder=3)
    ax.text(9.45, i, f"{A[d]['wk0']:.1f}%", va="center", ha="right", fontsize=10.5, fontweight="bold")
    good = wr >= 50
    ax.add_patch(FancyBboxPatch((9.75, i - .3), 1.45, .6, boxstyle="round,pad=0,rounding_size=.25",
                                facecolor="#e4f0fd" if good else "#fde6e6", edgecolor="none", zorder=2, mutation_aspect=.3))
    ax.text(10.475, i, f"{wr:.1f}%", va="center", ha="center", fontsize=10, fontweight="bold",
            color="#1757ac" if good else "#b23a3a", zorder=3)
    ax.text(11.5, i, {"r": "▲", "f": "▼", "s": "●"}[s], va="center", ha="center", fontsize=11, color=col)
ax.set_yticks([]); ax.set_xlim(0, 11.9); ax.set_ylim(-.6, N - .4)
ticks = list(range(0, xend + 1, step))
ax.set_xticks([t * sc for t in ticks]); ax.set_xticklabels([f"{t}%" for t in ticks])
for t in ticks[1:]:
    ax.axvline(t * sc, color=GRID, lw=1, zorder=0)
ax.text(9.45, N - .05, "share", ha="right", fontsize=9, color=TXT2)
ax.text(10.475, N - .05, "win rate", ha="center", fontsize=9, color=TXT2)
ax.set_xlabel(f"Share of the online field  (○ {cfg['prev_label']}  →  ● {cfg['week_label'].rsplit(' ', 1)[0]})", fontsize=9.5)
fig.canvas.draw()
inv = fig.transFigure.inverted()
for i, d in enumerate(rows):
    _, yf = inv.transform(ax.transData.transform((0, i)))
    badge(fig, 0.055, yf, d); fig.text(0.082, yf, SHORT.get(d, d), fontsize=11, va="center")
typelegend(fig, 0.095, rows)
foot(fig, "Rising / falling = share changed by 0.4 points or more between the two weeks shown; otherwise steady. "
          "Win rate this week; ties = 1/3 win.", 0.035)
fig.savefig(OUT / "1_meta_snapshot.png", facecolor=BG); plt.close(fig)

# ---------------- 2. head to head (section B)
blk = deep.split("== B.")[1].split("== C.")[0]
full = list(A.keys())


def resolve(trunc):
    t = trunc.strip()
    c = [f for f in full if f == t] or [f for f in full if f.startswith(t)]
    if len(c) != 1:
        sys.exit(f"cannot resolve deck name '{t}' -> {c}")
    return c[0]


B = {}
for line in blk.splitlines():
    if "->" not in line:
        continue
    r, rest = line.split("->", 1)
    r = resolve(r)
    B[r] = {}
    for m in re.finditer(r"\s*([^,]+?) (\d+)%\((\d+)\)", rest):
        B[r][resolve(m.group(1))] = (int(m.group(2)), int(m.group(3)))
order = cfg.get("h2h_decks") or list(B.keys())
order = [d for d in order if d in B]
K = len(order)
M = np.full((K, K), np.nan)
check.append("\n== 2_head_to_head: row deck vs column deck = win % (games)")
for i, r in enumerate(order):
    cells = []
    for j, c in enumerate(order):
        if c in B[r]:
            M[i, j] = B[r][c][0]; cells.append(f"{H2H_SHORT.get(c, c)} {B[r][c][0]}({B[r][c][1]})")
    check.append(f"{r}: " + ", ".join(cells))
for i, r in enumerate(order):   # symmetry sanity check: A vs B + B vs A should be ~100
    for j, c in enumerate(order):
        if j > i and not np.isnan(M[i, j]) and not np.isnan(M[j, i]) and abs(M[i, j] + M[j, i] - 100) > 4:
            check.append(f"WARN asymmetric: {r} vs {c} {M[i, j]:.0f} + {M[j, i]:.0f} != 100")
cmap = LinearSegmentedColormap.from_list("d", ["#b8242a", RED, "#f7c6c6", "#efefef", "#b6d5f8", BLUE, "#0f4a96"])
fig = plt.figure(figsize=(10, 11), dpi=200, facecolor=BG)
header(fig, "HEAD TO HEAD — row deck's win % vs column deck",
       f"TPCi Standard · last 14 days ({cfg['h2h_label']}) · Limitless TCG online events", h=0.09)
card(fig, 0.015, 0.06, 0.97, 0.83)
ax = fig.add_axes([0.2, 0.1, 0.76, 0.67]); clean(ax)
ax.imshow(np.ma.masked_invalid(M), cmap=cmap, vmin=20, vmax=80, aspect="auto")
for i in range(K):
    for j in range(K):
        if i == j:
            ax.add_patch(plt.Rectangle((j - .5, i - .5), 1, 1, color="#eceef4")); continue
        if np.isnan(M[i, j]):
            continue
        v, n = M[i, j], B[order[i]][order[j]][1]
        ax.text(j, i, f"{int(v)}", ha="center", va="center", fontsize=10, fontweight="bold" if abs(v - 50) >= 15 else "normal",
                color="white" if abs(v - 50) >= 17 else TXT, alpha=1 if n >= 40 else .55)
ax.set_xticks(np.arange(-.5, K), minor=True); ax.set_yticks(np.arange(-.5, K), minor=True)
ax.grid(which="minor", color="white", lw=2.5); ax.set_xticks([]); ax.set_yticks([]); ax.tick_params(which="both", length=0)
fig.canvas.draw()
inv = fig.transFigure.inverted()
for i, d in enumerate(order):
    _, yf = inv.transform(ax.transData.transform((0, i)))
    badge(fig, 0.035, yf, d, r=0.012); fig.text(0.053, yf, H2H_SHORT.get(d, d), fontsize=10.5, va="center")
    xf, _ = inv.transform(ax.transData.transform((i, 0)))
    badge(fig, xf, 0.795, d, r=0.014)
    fig.text(xf - 0.008, 0.817, H2H_SHORT.get(d, d), fontsize=9.5, rotation=50, ha="left", va="bottom", rotation_mode="anchor")
typelegend(fig, 0.078, order)
foot(fig, "Read across a row: blue = row deck wins, red = it loses, grey ≈ even. Bold = 15+ points from even. "
          "Faded = under 40 games. Ties count as 1/3 of a win.", 0.03)
fig.savefig(OUT / "2_head_to_head.png", facecolor=BG); plt.close(fig)

# ---------------- 3. tech impact
# Reads the full scan (meta_tech_full: TSV lines CTRL/POOL with z) or, for old logs, meta_tech's CONTROLLED/POOLED.
# Guardrails (data/tech_cards.json): only listed tech cards, never a deck the card's text can't affect, and
# only solid effects: pooled |z| >= 2 over 2+ matchups or 80+ games; a single matchup only as ["early"] with |z| >= 2.
ctrl, pooled = [], []
TSV = "\nPOOL\t" in "\n" + tech
if TSV:
    for line in tech.splitlines():
        f = line.split("\t")
        if f[0] == "CTRL" and len(f) >= 10:
            ctrl.append(dict(target=f[1], opp=f[2], card=f[3], w=float(f[4]), nw=int(f[5]), wo=float(f[6]), nwo=int(f[7]),
                             d=float(f[8]), z=float(f[9]), line=line.strip()))
        elif f[0] == "POOL" and len(f) >= 8:
            pooled.append(dict(target=f[1], card=f[2], d=float(f[3]), wgt=int(f[4]), z=float(f[6]), k=int(f[7]), line=line.strip()))
else:
    ctl_blk = tech.split("== CONTROLLED")[1].split("== POOLED")[0]
    for m in re.finditer(r"^\s+(.+?)\s+vs (.+?)\s+with (.+?)\s+([\d.]+)% \(n=(\d+)\) \| without ([\d.]+)% \(n=(\d+)\) \| ([+-][\d.]+)\s*$",
                         ctl_blk, re.M):
        ctrl.append(dict(target=m.group(1).strip(), opp=m.group(2).strip(), card=m.group(3).strip(), w=float(m.group(4)),
                         nw=int(m.group(5)), wo=float(m.group(6)), nwo=int(m.group(7)), d=float(m.group(8)), z=None, line=m.group(0).strip()))
    pool_blk = tech.split("== POOLED")[1].split("== SPECIFIC")[0]
    for m in re.finditer(r"^\s+(.+?)\s+(?:hurt by opp|vs opp) (.+?)\s+([+-][\d.]+) pts \(weight (\d+)\)", pool_blk, re.M):
        pooled.append(dict(target=m.group(1).strip(), card=m.group(2).strip(), d=float(m.group(3)), wgt=int(m.group(4)), z=None, k=None,
                           line=m.group(0).strip()))
TC = json.loads((Path(__file__).resolve().parent.parent / "data" / "tech_cards.json").read_text(encoding="utf-8"))
pre = lambda full_, trunc: full_.startswith(trunc) or trunc.startswith(full_)
items = []
check.append("\n== 3_tech_impact: card -> deck | effect | z | source line")
for spec in cfg.get("tech", []):
    early = spec[-1] == "early"
    spec = [x for x in spec if x != "early"]
    cardn, target = spec[0], spec[1]
    if cardn in TC["not_tech"] or cardn not in TC["tech"]:
        sys.exit(f"{cardn} is not on the tech list (data/tech_cards.json): {TC['not_tech'].get(cardn, 'not listed')}")
    if target in TC["no_effect_on"].get(cardn, []):
        sys.exit(f"{cardn}'s text can't affect {target} (data/tech_cards.json no_effect_on); a measured effect there is confounded")
    if len(spec) == 2:
        hit = [p for p in pooled if p["target"] == target and pre(cardn, p["card"])]
        if len(hit) != 1:
            sys.exit(f"pooled effect not found (or ambiguous) for {spec}: {len(hit)} matches")
        p = hit[0]
        if p["z"] is not None and not (abs(p["z"]) >= 2 and (p["k"] >= 2 or p["wgt"] >= 80)):
            sys.exit(f"{spec}: pooled z={p['z']:+.2f} over {p['k']} matchups / {p['wgt']} games is too weak to post")
        tag = "strong" if p["z"] is not None and abs(p["z"]) >= 3 else "likely"
        parts = [c for c in ctrl if c["target"] == target and pre(cardn, c["card"]) and min(c["nw"], c["nwo"]) >= 25]
        note = f"pooled · {tag}"
        if 0 < len(parts) <= 2:
            note += " · " + ", ".join(f"vs {SHORT.get(c['opp'], c['opp'])} {rnd(c['wo'])}→{rnd(c['w'])}%" for c in sorted(parts, key=lambda c: c["d"]))
        elif parts:
            note += f" · {len(parts)} matchups"
        items.append((cardn, target, p["d"], note))
        check.append(f"{cardn} -> {target} | {p['d']:+.1f} pooled | z={p['z']} k={p['k']} w={p['wgt']} | {p['line']}")
    else:
        opp = spec[2]
        hit = [c for c in ctrl if pre(target, c["target"]) and pre(opp, c["opp"]) and pre(cardn, c["card"])]
        if len(hit) != 1:
            sys.exit(f"controlled effect not found (or ambiguous) for {spec}: {len(hit)} matches")
        c = hit[0]
        if min(c["nw"], c["nwo"]) < 25:
            sys.exit(f"{spec}: under 25 games a side")
        if c["z"] is not None and (not early or abs(c["z"]) < 2):
            sys.exit(f"{spec}: a single matchup (z={c['z']:+.2f}) may only be shown flagged as ['early'] and with |z| >= 2")
        note = f"single matchup · vs {SHORT.get(opp, opp)} lists {rnd(c['wo'])}% → {rnd(c['w'])}%" + (" · early sign" if early else "")
        items.append((cardn, target, c["d"], note))
        check.append(f"{cardn} -> {target} vs {opp} | {c['d']:+.1f} ({c['wo']}% n={c['nwo']} -> {c['w']}% n={c['nw']}) | z={c['z']} | {c['line']}")
bad = [i for i in items if i[2] >= 0]
if bad:
    sys.exit(f"tech chart shows only harmful effects; these are not negative: {bad}")
items = sorted(items, key=lambda i: i[2])[::-1]  # biggest effect on top
fig = plt.figure(figsize=(10, 2.6 + 0.62 * len(items)), dpi=200, facecolor=BG)
H = fig.get_size_inches()[1]
hh = 0.82 / H
header(fig, cfg.get("tech_title", "TECH CARDS — who they hurt"), cfg.get("tech_subtitle", "TPCi Standard · last 14 days · same matchup, opponent list with the card vs without it"), h=hh)
card(fig, 0.015, 0.5 / H, 0.97, 1 - hh - 0.012 - 0.62 / H)
ax = fig.add_axes([0.47, 1.05 / H, 0.5, 1 - hh - 0.012 - 0.75 / H - 1.05 / H]); clean(ax)
xmax = max(-v for _, _, v, _ in items)
xl = max(30, xmax) * 1.75
for i, (c, t, v, note) in enumerate(items):
    if i % 2 == 1:
        ax.axhspan(i - .5, i + .5, color="#f3f5fa", zorder=0)
    ax.add_patch(FancyBboxPatch((0, i - .22), -v, .44, boxstyle="round,pad=0,rounding_size=.27", facecolor=RED,
                                edgecolor="none", mutation_aspect=.06, zorder=2))
    ax.text(-v + xl * .012, i + .14, f"−{rnd(abs(v))}", va="center", fontsize=11, fontweight="bold", zorder=3)
    first, _, rest = note.partition(" · vs ")
    ax.text(-v + xl * .012, i - .14, first, va="center", fontsize=7.6, color=TXT2, zorder=3)
    if rest:
        ax.text(-v + xl * .012, i - .36, "vs " + rest, va="center", fontsize=7.6, color=TXT2, zorder=3)
ax.set_xlim(0, xl); ax.set_ylim(-.6, len(items) - .4); ax.set_yticks([])
tk = list(range(0, int(xmax) + 11, 10))
ax.set_xticks(tk); ax.set_xticklabels(["0"] + [f"−{t}" for t in tk[1:]])
for x in tk[1:]:
    ax.axvline(x, color=GRID, lw=1, zorder=1)
ax.set_xlabel("Win-rate points the deck loses when the opponent runs the card", fontsize=9.5)
fig.canvas.draw(); inv = fig.transFigure.inverted()
ytop = 1 - hh - 0.012 - 0.45 / H
fig.text(0.04, ytop, "TECH CARD", fontsize=8.5, color=TXT2, fontweight="bold")
fig.text(0.255, ytop, "HURTS", fontsize=8.5, color=TXT2, fontweight="bold")
for i, (c, t, v, note) in enumerate(items):
    _, yf = inv.transform(ax.transData.transform((0, i)))
    fig.text(0.04, yf, c, fontsize=10.5, va="center", fontweight="bold", color=NAVY)
    fig.text(0.225, yf, "→", fontsize=11, va="center", color=TXT2)
    badge(fig, 0.267, yf, t, r=0.014); fig.text(0.288, yf, SHORT.get(t, t), fontsize=10.5, va="center")
foot(fig, "Only effects that are statistically solid and explained by the card's text. Early sign = one matchup only.\n"
          "Pooled = weighted average over matchups with 25+ games a side; strong = z ≥ 3, likely = z ≥ 2.", 0.12 / H)
fig.savefig(OUT / "3_tech_impact.png", facecolor=BG); plt.close(fig)

if unknown:
    check.append(f"\nWARN no type badge mapping for: {sorted(unknown)} (shown grey; add to config 'types')")
(OUT / "data_check.txt").write_text("\n".join(check) + "\n", encoding="utf-8")
print("\n".join(l for l in check if l.startswith("WARN")) or "no warnings")
print(f"wrote 3 images + data_check.txt to {OUT}")
