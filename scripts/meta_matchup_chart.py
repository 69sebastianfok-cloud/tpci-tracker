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
a = ap.parse_args()
txt = re.sub(r"^\d{4}-\d\d-\d\dT[\d:.]+Z ", "", Path(a.log).read_text(encoding="utf-8"), flags=re.M)
head = next((l for l in txt.splitlines() if "events read" in l), "")
D, M = {}, {}
for l in txt.splitlines():
    f = l.split("\t")
    if f[0] == "DECK" and len(f) >= 8:
        D[f[1]] = dict(lists=int(f[2]), games=int(f[3]), wr=float(f[7]))
    elif f[0] == "MU" and len(f) >= 9:
        M[(f[1], f[2])] = dict(n=int(f[3]), wr=float(f[7]), z=float(f[8]))
decks = [d for d, v in sorted(D.items(), key=lambda kv: -kv[1]["lists"]) if v["lists"] >= a.min_lists and d not in ("Other", "Unknown")]
K = len(decks)
rnd = lambda x: int(x + 0.5)
SHORT = {"Ogerpon Meganium Hydrapple": "Ogerpon Hydrapple", "Alakazam Dudunsparce": "Alakazam Dudunsparce"}
TXT, TXT2, NAVY, BG, RED, BLUE = "#191919", "#5f6472", "#1d2b4f", "#f6f7fb", "#ec4647", "#257de0"
plt.rcParams.update({"font.family": "DejaVu Sans", "text.color": TXT})
cmap = LinearSegmentedColormap.from_list("d", ["#b8242a", RED, "#f7c6c6", "#efefef", "#b6d5f8", BLUE, "#0f4a96"])

W, H = 16, 16.8
fig = plt.figure(figsize=(W, H), dpi=170, facecolor=BG)
fig.patches.append(FancyBboxPatch((0.012, 0.935), 0.976, 0.055, boxstyle="round,pad=0,rounding_size=0.01", transform=fig.transFigure,
                                  facecolor=NAVY, edgecolor="none", figure=fig, zorder=0))
fig.text(0.03, 0.972, f"ALL MATCHUPS — {K} decks, row deck's win % vs column deck", fontsize=20, fontweight="bold", color="white", va="center")
fig.text(0.03, 0.948, f"TPCi Standard · {a.label} · Limitless TCG online events (32+ players) · {head.split('(')[0].strip()}",
         fontsize=10.5, color="#c9d3ea", va="center")
ax = fig.add_axes([0.16, 0.045, 0.78, 0.76])
grid = np.full((K, K + 1), np.nan)
check = [f"{head}", "row deck | column deck | win% | games | z"]
for i, r in enumerate(decks):
    for j, c in enumerate(decks):
        m = M.get((r, c))
        if i != j and m and m["n"] >= 15:
            grid[i, j] = m["wr"]
            check.append(f"{r} | {c} | {m['wr']} | {m['n']} | {m['z']:+.2f}")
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
ax.set_xticks(range(K + 1)); ax.set_xticklabels([SHORT.get(d, d) for d in decks] + ["OVERALL"], rotation=55, ha="left", fontsize=9.2)
ax.set_yticks(range(K)); ax.set_yticklabels([f"{SHORT.get(d, d)}  ({D[d]['lists']})" for d in decks], fontsize=9.5)
ax.xaxis.tick_top(); ax.tick_params(length=0)
ax.set_xticks(np.arange(-.5, K + 1), minor=True); ax.set_yticks(np.arange(-.5, K), minor=True)
ax.grid(which="minor", color="white", lw=1.6); ax.tick_params(which="minor", length=0)
for s in ax.spines.values():
    s.set_visible(False)
fig.text(0.03, 0.018, "Read across a row: blue = row deck wins, red = it loses. Bold = probably real (|z| ≥ 2). Faded = under 40 games. "
         "Blank = under 15 games. (n) = decklists. Ties count as 1/3 of a win. Mirrors excluded.", fontsize=9.5, color=TXT2)
fig.savefig(a.out, facecolor=BG)
Path(a.out + ".check.txt").write_text("\n".join(check) + "\n", encoding="utf-8")
print(f"{K} decks, {sum(1 for l in check if l.count('|') == 4 and 'OVERALL' not in l)} cells -> {a.out}")
