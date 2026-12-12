"""Generate TRENDORA AI app icons (PNG + ICO) with Pillow."""
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont

OUT = Path(__file__).resolve().parent
SIZE = 512


def build() -> None:
    image = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    draw.rounded_rectangle([8, 8, SIZE - 8, SIZE - 8], radius=96, fill=(11, 17, 32, 255))
    draw.rounded_rectangle([8, 8, SIZE - 8, SIZE - 8], radius=96, outline=(81, 225, 193, 255), width=10)
    # trend polyline
    points = [(92, 330), (196, 238), (286, 292), (420, 150)]
    draw.line(points, fill=(94, 234, 212, 255), width=22, joint="curve")
    for x, y in points:
        r = 20
        draw.ellipse([x - r, y - r, x + r, y + r], fill=(81, 225, 193, 255), outline=(255, 255, 255, 255), width=5)
    try:
        font = ImageFont.load_default(size=54)
    except TypeError:
        font = ImageFont.load_default()
    draw.text((44, 366), "TRENDORA", fill=(231, 237, 245, 255), font=font)
    image.save(OUT / "icon.png")
    image.save(OUT / "icon.ico", sizes=[(256, 256), (128, 128), (64, 64), (48, 48), (32, 32), (16, 16)])
    print("icons written:", OUT / "icon.ico")


if __name__ == "__main__":
    build()
