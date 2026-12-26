"""Render three synthetic receipt images for SnapSplit examples."""

import random
from pathlib import Path

from PIL import Image, ImageDraw, ImageFilter, ImageFont

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "examples"
FONT_DIR = Path("C:/Windows/Fonts")


def font(name, size, fallback="cour.ttf"):
    for candidate in (name, fallback, "DejaVuSansMono.ttf"):
        path = FONT_DIR / candidate
        if path.exists():
            return ImageFont.truetype(str(path), size)
    return ImageFont.load_default()


def new_receipt(width=560, height=820):
    rng = random.Random(7)
    img = Image.new("RGB", (width, height), (250, 248, 241))
    draw = ImageDraw.Draw(img)
    # Faint paper grain so the page is not a flat digital rectangle.
    for _ in range(900):
        x, y = rng.randrange(width), rng.randrange(height)
        shade = rng.randint(228, 248)
        draw.point((x, y), fill=(shade, shade - 2, shade - 8))
    return img, draw


def receipt(merchant, item_lines, footer_lines, hand_lines=None):
    width, height = 560, 820
    img, draw = new_receipt(width, height)
    body = font("cour.ttf", 26)
    small = font("cour.ttf", 22)
    bold = font("courbd.ttf", 34, "cour.ttf")
    y = 54
    draw.text((width // 2, y), merchant, font=bold, fill=(25, 25, 25), anchor="ma")
    y += 62
    draw.text((width // 2, y), "12 Market Road", font=small, fill=(60, 60, 60), anchor="ma")
    y += 34
    draw.text((40, y), "-" * 36, font=body, fill=(70, 70, 70))
    y += 44
    for line in item_lines:
        draw.text((40, y), line, font=body, fill=(20, 20, 20))
        y += 42
    y += 8
    draw.text((40, y), "-" * 36, font=body, fill=(70, 70, 70))
    y += 44
    for line in footer_lines:
        big = line.startswith("TOTAL")
        draw.text((width - 40, y), line, font=bold if big else body, fill=(15, 15, 15), anchor="ra")
        y += 48 if big else 40
    draw.text((width // 2, height - 64), "Thank you!", font=small, fill=(70, 70, 70), anchor="ma")

    if hand_lines:
        overlay = Image.new("RGBA", (width, height), (0, 0, 0, 0))
        hdraw = ImageDraw.Draw(overlay)
        hand = font("segoesc.ttf", 34, "cour.ttf")
        hy = 560
        for text, angle in hand_lines:
            layer = Image.new("RGBA", (420, 70), (0, 0, 0, 0))
            ImageDraw.Draw(layer).text((10, 10), text, font=hand, fill=(24, 52, 140, 235))
            layer = layer.rotate(angle, expand=True, resample=Image.BICUBIC)
            overlay.alpha_composite(layer, (70, hy))
            hy += 64
        img = Image.alpha_composite(img.convert("RGBA"), overlay).convert("RGB")
    return img


def main():
    OUT.mkdir(parents=True, exist_ok=True)

    clean = receipt(
        "CORNER SHOP",
        ["Milk              1 x 3.00   3.00", "Bread             2 x 2.00   4.00", "Eggs              1 x 4.50   4.50"],
        ["SUBTOTAL                     11.50", "TAX                           0.92", "TOTAL                        12.42"],
    )
    clean.save(OUT / "receipt_clean.png")

    blurry = receipt(
        "MAMA'S KITCHEN",
        [
            "Jollof Rice       2 x 6.50  13.00",
            "Grilled Chicken   1 x 8.00   8.00",
            "Fried Plantain    1 x 3.50   3.50",
            "Soft Drink        2 x 1.50   3.00",
        ],
        ["SUBTOTAL                     27.50", "TAX                           2.06", "TIP                           3.00", "TOTAL                        32.56"],
    )
    blurry = blurry.filter(ImageFilter.GaussianBlur(radius=1.5))
    blurry = Image.blend(blurry, Image.new("RGB", blurry.size, (245, 240, 228)), 0.18)
    blurry = blurry.rotate(-2.2, expand=True, fillcolor=(238, 232, 218), resample=Image.BICUBIC)
    blurry.save(OUT / "receipt_blurry.png")

    confusing = receipt(
        "TASTY BITES",
        [
            "Rice              1 x 5.00   5.00",
            "Beans             1 x 4.00   4.00",
            "Grilled Fish      1 x 7.00   7.00",
            "Water             1 x 1.00   1.00",
        ],
        ["SUBTOTAL                     16.00", "TAX                           1.20", "TOTAL                        18.80"],
        hand_lines=[("service 10% = 1.60", -4), ("(water was cancelled)", -2)],
    )
    # Cross out the Water line so the printed subtotal no longer matches the visible items.
    cdraw = ImageDraw.Draw(confusing)
    cdraw.line([(36, 324), (320, 318)], fill=(30, 30, 30), width=4)
    cdraw.line([(36, 332), (320, 326)], fill=(30, 30, 30), width=4)
    try:
        confusing = confusing.rotate(2.5, expand=True, fillcolor=(236, 230, 216), resample=Image.BICUBIC)
        confusing = confusing.crop((14, 26, confusing.width - 14, confusing.height - 20))
    except ValueError:
        pass
    confusing.save(OUT / "receipt_confusing.png")
    print("wrote", [p.name for p in sorted(OUT.glob("*.png"))])


if __name__ == "__main__":
    main()
