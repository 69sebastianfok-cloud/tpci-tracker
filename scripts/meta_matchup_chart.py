"""Draw the full matchup chart from the meta_matchups log.

  python scripts/meta_matchup_chart.py --log mu_log.txt --out posts/meta/<date>/4_all_matchups.png --label "7–27 Dec 2026" [--min-lists 140]

Rows/columns = every archetype with at least --min-lists lists (except "Other"), ordered by lists.
Cell = row deck's win % vs the column deck (ties = 1/3 win). Blank = under 15 games.
Faded = under 40 games. Bold = |z| >= 2 (unlikely to be luck). Right column = overall win rate.
Also writes <out>.check.txt listing every plotted cell with its games and z, for the accuracy review.
"""
import argparse
import re
from pathlib import Path

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.colors import LinearSegmentedColormap
from matplotlib.patches import FancyBboxPatch

ap = argparse.ArgumentParser()
ap.add_argument("--log", required=True)
ap.add_argument("--out", required=True)
ap.add_argument("--label", required=True)
ap.add_argument("--min-lists", type=int, default=140)
ap.add_argument("--sort", choices=["lists", "blue"], default="blue", help="blue = most winning matchups (shown as 51% or more) first")
ap.add_argument("--majors", help="meta_majors log to pool in (optional)")
a = ap.parse_args()
txt = re.sub(r"^\d{4}-\d\d-\d\dT[\d:.]+Z ", "", Path(a.log).read_text(encoding="utf-8"), flags=re.M)
head = next((l for l in txt.splitlines() if "events read" in l), "")
D, M = {}, {}
for l in txt.splitlines():
    f = l.split("\t")
    if f[0] == "DECK" and len(f) >= 8:
        D[f[1]] = dict(lists=int(f[2]), games=int(f[3]), wr=float(f[7]))
    elif f[0] == "MU" and len(f) >= 9:
        M[(f[1], f[2])] = dict(n=int(f[3]), wr=(int(f[4]) + int(f[6]) / 3) / int(f[3]) * 100, z=float(f[8]))  # exact, not the rounded log value
ON = {k: dict(v) for k, v in M.items()}
EV, MJ = [], {}
if a.majors:
    mt = re.sub(r"^\d{4}-\d\d-\d\dT[\d:.]+Z ", "", Path(a.majors).read_text(encoding="utf-8"), flags=re.M)
    for l in mt.splitlines():
        f = l.split("\t")
        if f[0] == "EVENT":
            EV.append((f[1], f[2], f[4]))
        elif f[0] == "MAJ" and len(f) >= 9:
            k = (f[2], f[3]); n, w, lo, t = map(int, f[4:8])
            o = MJ.setdefault(k, [0, 0, 0, 0]); o[0] += n; o[1] += w; o[2] += lo; o[3] += t
    # pool: online games + major matches (ties = 1/3 win in both)
    online_wlt = {}
    for l in txt.splitlines():
        f = l.split("\t")
        if f[0] == "MU" and len(f) >= 9:
            online_wlt[(f[1], f[2])] = tuple(map(int, f[3:7]))
    for k in set(online_wlt) | set(MJ):
        n1, w1, l1, t1 = online_wlt.get(k, (0, 0, 0, 0)); n2, w2, l2, t2 = MJ.get(k, [0, 0, 0, 0])
        n, w, t = n1 + n2, w1 + w2, t1 + t2
        if n:
            p_ = (w + t / 3) / n * 100
            M[k] = dict(n=n, wr=p_, z=(p_ - 50) / (50 / n ** 0.5))
    for d in D:
        mw = [v for (x, _), v in MJ.items() if x == d]
        n2 = sum(v[0] for v in mw); w2 = sum(v[1] for v in mw); t2 = sum(v[3] for v in mw)
        n1 = D[d]["games"]; w1t = D[d]["wr"] / 100 * n1
        D[d]["games"] = n1 + n2
        D[d]["wr"] = (w1t + w2 + t2 / 3) / (n1 + n2) * 100 if n1 + n2 else 0
decks = [d for d, v in sorted(D.items(), key=lambda kv: -kv[1]["lists"]) if v["lists"] >= a.min_lists and d not in ("Other", "Unknown")]
K = len(decks)
rnd = lambda x: int(x + 0.5)
def blue(d):  # (winning, shown) matchups among the decks on the chart
    c = [rnd(M[(d, o)]["wr"]) for o in decks if o != d and (d, o) in M and M[(d, o)]["n"] >= 15]
    return sum(v >= 51 for v in c), len(c)


BL = {d: blue(d) for d in decks}
if a.sort == "blue":  # ties: higher overall win rate first
    decks.sort(key=lambda d: (-BL[d][0], -D[d]["wr"]))
SHORT = {"Ogerpon Meganium Hydrapple": "Ogerpon Hydrapple", "Alakazam Dudunsparce": "Alakazam Dudunsparce"}
TXT, TXT2, NAVY, BG, RED, BLUE = "#191919", "#5f6472", "#1d2b4f", "#f6f7fb", "#ec4647", "#257de0"
plt.rcParams.update({"font.family": "DejaVu Sans", "text.color": TXT})
cmap = LinearSegmentedColormap.from_list("d", ["#b8242a", RED, "#f7c6c6", "#efefef", "#b6d5f8", BLUE, "#0f4a96"])

W, H = 16, 16.8
fig = plt.figure(figsize=(W, H), dpi=170, facecolor=BG)
fig.patches.append(FancyBboxPatch((0.012, 0.935), 0.976, 0.055, boxstyle="round,pad=0,rounding_size=0.01", transform=fig.transFigure,
                                  facecolor=NAVY, edgecolor="none", figure=fig, zorder=0))
fig.text(0.03, 0.972, f"ALL MATCHUPS — {K} decks, row deck's win % vs column deck", fontsize=20, fontweight="bold", color="white", va="center")
def short_ev(name):
    name = re.split(r" (?:January|February|March|April|May|June|July|August|September|October|November|December) ", name)[0]
    for long_, sh in (("Regional Championship ", "Regional"), ("International Championship ", "IC"), ("Special Event ", "Special Event")):
        if name.startswith(long_):
            return f"{name[len(long_):]} {sh}"
    return name
src = f"Limitless online ({head.split(' of ')[0]} events, 32+ players)" + "".join(f" + {short_ev(e[1])} ({int(e[2]):,} players)" for e in EV)
fig.text(0.03, 0.948, f"TPCi Standard · {a.label} · {src}",
         fontsize=10.5, color="#c9d3ea", va="center")
ax = fig.add_axes([0.19, 0.045, 0.75, 0.76] if a.sort == "blue" else [0.16, 0.045, 0.78, 0.76])
if a.sort == "blue":  # left-hand guide: better spread at the top, worse at the bottom
    from matplotlib.patches import FancyArrowPatch
    x, top, bot, mid = 0.026, 0.803, 0.047, 0.425
    for y0, y1, c in ((mid + .012, top, "#1757ac"), (mid - .012, bot, "#b8242a")):
        fig.patches.append(FancyArrowPatch((x, y0), (x, y1), transform=fig.transFigure, figure=fig, arrowstyle="-|>", mutation_scale=30, lw=5, color=c, shrinkA=0, shrinkB=0))
    for y, t, c in ((0.62, "BETTER MATCHUP SPREAD", "#1757ac"), (0.23, "WORSE MATCHUP SPREAD", "#b8242a")):
        fig.text(x, y, t, rotation=90, ha="center", va="center", fontsize=13, fontweight="bold", color=c,
                 bbox=dict(facecolor=BG, edgecolor="none", pad=6))
grid = np.full((K, K + 1), np.nan)
check = [f"{head}", "majors: " + "; ".join(f"{e[0]} {e[1]} ({e[2]} players)" for e in EV), "row deck | column deck | win% | games | z | online win% (games) | majors win% (matches) | flag"]
for i, r in enumerate(decks):
    for j, c in enumerate(decks):
        m = M.get((r, c))
        if i != j and m and m["n"] >= 15:
            grid[i, j] = m["wr"]
            on = ON.get((r, c)); mj = MJ.get((r, c))
            mjw = (mj[1] + mj[3] / 3) / mj[0] * 100 if mj and mj[0] else None
            flag = "DISAGREE" if on and mjw is not None and on["n"] >= 30 and mj[0] >= 30 and abs(on["wr"] - mjw) >= 15 else ""
            check.append(f"{r} | {c} | {m['wr']:.1f} | {m['n']} | {m['z']:+.2f} | "
                         f"{(f'{on[chr(119)+chr(114)]:.1f} ({on[chr(110)]})') if on else '-'} | {(f'{mjw:.1f} ({mj[0]})') if mjw is not None else '-'} | {flag}")
    grid[i, K] = D[r]["wr"]
    check.append(f"{r} | OVERALL | {D[r]['wr']} | {D[r]['games']} |")
ax.imshow(np.ma.masked_invalid(grid), cmap=cmap, vmin=20, vmax=80, aspect="auto")
for i, r in enumerate(decks):
    for j in range(K + 1):
        if j < K and i == j:
            ax.add_patch(plt.Rectangle((j - .5, i - .5), 1, 1, color="#dfe2ea")); continue
        v = grid[i, j]
        if np.isnan(v):
            continue
        if j == K:
            ax.text(j, i, f"{rnd(v)}", ha="center", va="center", fontsize=9, fontweight="bold", color=TXT); continue
        m = M[(r, decks[j])]
        ax.text(j, i, f"{rnd(v)}", ha="center", va="center", fontsize=8.2,
                fontweight="bold" if abs(m["z"]) >= 2 else "normal",
                color="white" if abs(v - 50) >= 17 else TXT, alpha=1 if m["n"] >= 40 else .5)
ax.axvline(K - .5, color=BG, lw=6)
if a.sort == "blue":
    ax.text(K + 1.05, -.75, "BLUE", ha="center", va="bottom", fontsize=9.2, rotation=55)
    for i, r in enumerate(decks):
        ax.text(K + 1.05, i, f"{BL[r][0]}/{BL[r][1]}", ha="center", va="center", fontsize=9.5, fontweight="bold", color="#1757ac", clip_on=False)
ax.set_xticks(range(K + 1)); ax.set_xticklabels([SHORT.get(d, d) for d in decks] + ["OVERALL"], rotation=55, ha="left", fontsize=9.2)
ax.set_yticks(range(K)); ax.set_yticklabels([f"{SHORT.get(d, d)}  ({D[d]['lists']})" for d in decks], fontsize=9.5)
ax.xaxis.tick_top(); ax.tick_params(length=0)
ax.set_xticks(np.arange(-.5, K + 1), minor=True); ax.set_yticks(np.arange(-.5, K), minor=True)
ax.grid(which="minor", color="white", lw=1.6); ax.tick_params(which="minor", length=0)
for s in ax.spines.values():
    s.set_visible(False)
fig.text(0.03, 0.012, "Read across a row: blue = row deck wins, red = it loses. Bold = probably real (|z| ≥ 2). Faded = under 40 games.\n"
         + ("Ranked by blue boxes (matchups won, 51%+); BLUE = won / matchups with data. " if a.sort == "blue" else "") + "Blank = under 15 games. (n) = online decklists. Ties = 1/3 win. Mirrors excluded."
         + (" Online games and major (best-of-3) matches are pooled." if EV else ""), va="bottom", fontsize=9.5, color=TXT2)
fig.savefig(a.out, facecolor=BG)
Path(a.out + ".check.txt").write_text("\n".join(check) + "\n", encoding="utf-8")
print(f"{K} decks, {sum(1 for l in check if l.count('|') >= 4 and 'OVERALL' not in l and not l.startswith('row deck'))} cells -> {a.out}")
if a.sort == "blue":  # weekly runs: put this in images_caption.html and the TL;DR, with the "in theory" caveat
    f = lambda ds: ", ".join(f"{SHORT.get(d, d)} ({BL[d][0]} of {BL[d][1]})" for d in ds)
    print("FOR THE CAPTION AND TL;DR - better matchup spreads: " + f(decks[:3]) + " | worse: " + f(decks[::-1][:4])
          + " | say 'in theory': every blue box counts the same, whether 51% or 90%, popular deck or rare")
