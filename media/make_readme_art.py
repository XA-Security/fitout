"""Builds the README storyboard (media/storyboard.png) and the GitHub social card (media/social-preview.png)
from the worked example. Run from the repo root:  python3 media/make_readme_art.py"""
import os
from PIL import Image, ImageDraw, ImageFont

EX = "examples/office-floor/"
INK, PAPER, ACCENT = "#0E1114", "#FAFAF8", "#FF3D8B"  # logo palette: ink + tolerance-bar magenta


def font(size, bold=False):
    for path, idx in (("/System/Library/Fonts/Helvetica.ttc", 1 if bold else 0),
                      ("/usr/share/fonts/truetype/dejavu/DejaVuSans%s.ttf" % ("-Bold" if bold else ""), 0)):
        try:
            return ImageFont.truetype(path, size, index=idx)
        except OSError:
            continue
    return ImageFont.load_default(size)


def crop(path, box):
    im = Image.open(EX + path).convert("RGB")
    w, h = im.size
    return im.crop((int(box[0] * w), int(box[1] * h), int(box[2] * w), int(box[3] * h)))


def fit(im, w, h, bg=PAPER):
    im = im.copy()
    im.thumbnail((w, h), Image.LANCZOS)
    cell = Image.new("RGB", (w, h), bg)
    cell.paste(im, ((w - im.width) // 2, (h - im.height) // 2))
    return cell


def cover(im, w, h):
    s = max(w / im.width, h / im.height)
    im = im.resize((round(im.width * s), round(im.height * s)), Image.LANCZOS)
    x, y = (im.width - w) // 2, (im.height - h) // 2
    return im.crop((x, y, x + w, y + h))


PANELS = [
    ("process/03-napkin-sketch.png", (0.0, 0.0, 1.0, 1.0), "fit", "Scribble on the measured plan"),
    ("process/05-test-fit-b-cheap.png", (0.0, 0.0, 1.0, 1.0), "fit", "Back to scale, every built room kept"),
    ("process/06-markup-pen.png", (0.0, 0.0, 1.0, 1.0), "fit", "Messy pen is fine"),
    ("process/07-markup-red-blue.png", (0.0, 0.0, 1.0, 1.0), "fit", "Red deletes a wall, blue is a door"),
    ("stills/overview.png", (0.0, 0.07, 1.0, 1.0), "cover", "Then 3D: one HTML file"),
    ("process/12-janitor-closet-fit.png", (0.0, 0.0, 1.0, 0.93), "fit", '"Will a washer, dryer and shower fit?"'),
]


def storyboard(out="media/storyboard.png"):
    CW, CH, CAP, GAP, M, COLS = 600, 430, 60, 22, 26, 3
    W, H = M * 2 + CW * COLS + GAP * (COLS - 1), M * 2 + (CH + CAP) * 2 + GAP
    img = Image.new("RGB", (W, H), "white")
    d = ImageDraw.Draw(img)
    f_cap, f_num = font(26), font(22, True)
    for i, (path, box, mode, cap) in enumerate(PANELS):
        x, y = M + (i % COLS) * (CW + GAP), M + (i // COLS) * (CH + CAP + GAP)
        src = crop(path, box)
        img.paste(cover(src, CW, CH) if mode == "cover" else fit(src, CW, CH), (x, y))
        d.rectangle((x, y, x + CW - 1, y + CH - 1), outline="#DDDDD8", width=2)
        cy = y + CH + 14
        d.ellipse((x, cy, x + 32, cy + 32), fill=ACCENT)
        d.text((x + 16, cy + 16), str(i + 1), font=f_num, fill="white", anchor="mm")
        d.text((x + 44, cy + 16), cap, font=f_cap, fill=INK, anchor="lm")
    img.save(out, optimize=True)
    print("wrote", out, img.size, f"{os.path.getsize(out) // 1024} KB")


def social(out="media/social-preview.png"):
    W, H, L = 1280, 640, 560
    img = Image.new("RGB", (W, H), INK)
    img.paste(cover(Image.open(EX + "stills/overview.png").convert("RGB"), W - L, H), (L, 0))
    d = ImageDraw.Draw(img)
    d.rectangle((L, 0, L + 6, H), fill=ACCENT)
    logo = Image.open("media/logo/wordmark.png").convert("RGBA")
    logo = logo.crop(logo.getbbox())
    logo = logo.resize((380, round(logo.height * 380 / logo.width)), Image.LANCZOS)
    img.paste(logo, (68, 280 - logo.height), logo)
    d.text((68, 312), "Measured, not imagined.", font=font(38, True), fill="white")
    for k, line in enumerate(("Phone LiDAR scan to measured plan,", "test-fits, 3D walkthrough, CAD,",
                              "takeoff and “will it fit?”, each", "with its ± printed on it.")):
        d.text((68, 378 + k * 40), line, font=font(29), fill="#C9CED6")
    d.text((68, 560), "A Claude Code plugin · MIT", font=font(24), fill="#8A93A0")
    mark = Image.open(EX + "brand/xa-mark-white.png").convert("RGBA")
    mark.thumbnail((96, 40), Image.LANCZOS)
    img.paste(mark, (L - 64 - mark.width, 560 + 12 - mark.height // 2), mark)
    img.save(out, optimize=True)
    print("wrote", out, img.size, f"{os.path.getsize(out) // 1024} KB")


if __name__ == "__main__":
    storyboard()
    social()
