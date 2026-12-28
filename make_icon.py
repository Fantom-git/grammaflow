"""Generate a crisp multi-resolution grammaflow.ico for Windows shortcuts and .exe builds."""

from __future__ import annotations

from pathlib import Path
from PIL import Image, ImageDraw


def generate_app_icon(out_path: Path) -> Path:
    size = 256
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    # Rounded emerald badge with subtle ring
    draw.ellipse((14, 14, size - 14, size - 14), fill=(16, 185, 129, 255), outline=(52, 211, 153, 255), width=10)
    # Stylized crisp 'G'
    draw.arc((58, 58, 198, 198), start=38, end=330, fill=(255, 255, 255, 255), width=24)
    draw.line((132, 128, 192, 128), fill=(255, 255, 255, 255), width=24)
    draw.line((182, 128, 182, 178), fill=(255, 255, 255, 255), width=20)

    img.save(out_path, format="ICO", sizes=[(256, 256), (128, 128), (64, 64), (32, 32), (16, 16)])
    return out_path


if __name__ == "__main__":
    target = Path(__file__).resolve().parent / "grammaflow.ico"
    generate_app_icon(target)
    print(f"Generated {target}")
