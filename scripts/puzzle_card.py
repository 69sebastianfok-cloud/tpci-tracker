"""Our own matchup graphic for a puzzle post (never a copy of the puzzle's board).
python scripts/puzzle_card.py --title T --difficulty Hard --goal "Win this turn" --you "N's Zoroark" --them "Mega Excadrill" --cards you.png them.png --out state/puzzle_img/x.jpg
"""
import argparse
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

a = argparse.ArgumentParser()
for k in ("title", "difficulty", "goal", "you", "them", "out"):
    a.add_argument("--" + k, required=True)
a.add_argument("--cards", nargs=2, required=True)
a = a.parse_args()
FONTS = ["/usr/share/fonts/opentype/inter/Inter-Bold.otf", "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"]
FONT = next(f for f in FONTS if Path(f).exists())
W, H = 1200, 900
im = Image.new("RGB", (W, H), "#17324d")
d = ImageDraw.Draw(im)


def text(cx, y, s, size, fill, width):
    while (f := ImageFont.truetype(FONT, size)).getlength(s) > width and size > 20:
        size -= 2
    d.text((cx, y), s, font=f, fill=fill, anchor="mm")


text(W / 2, 62, "NEW PUZZLE", 34, "#ffd166", 1000)
text(W / 2, 122, a.title, 62, "white", 1100)
for path, cx, who, deck in ((a.cards[0], 290, "YOU", a.you), (a.cards[1], 910, "OPPONENT", a.them)):
    c = Image.open(path).convert("RGB").resize((383, 534), Image.LANCZOS)
    mask = Image.new("L", c.size, 0)
    ImageDraw.Draw(mask).rounded_rectangle((0, 0, 382, 533), 20, fill=255)
    im.paste(c, (int(cx - 191), 190), mask)
    text(cx, 756, who, 26, "#9fc1dd", 420)
    text(cx, 796, deck, 38, "white", 460)
text(W / 2, 420, "VS", 80, "#ffd166", 200)
text(W / 2, 510, a.difficulty.upper(), 32, "white", 220)
d.rectangle((0, 838, W, H), fill="#ffd166")
text(W / 2, 869, a.goal, 34, "#17324d", 1100)
im.save(a.out, quality=93)
