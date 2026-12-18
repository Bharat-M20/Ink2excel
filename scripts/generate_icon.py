"""Generate a clean professional application icon for Ink2Excel."""

import os
from pathlib import Path
from PIL import Image, ImageDraw

def generate_app_icon():
    res_dir = Path(__file__).resolve().parent.parent / "ink2excel" / "resources"
    res_dir.mkdir(parents=True, exist_ok=True)

    size = (256, 256)
    img = Image.new("RGBA", size, (0, 0, 0, 0))
    draw = ImageDraw.Draw(img)

    # 1. Background Rounded Rectangle (Deep Slate Navy #0F172A)
    bg_color = (15, 23, 42, 255)
    border_color = (30, 41, 59, 255)
    draw.rounded_rectangle([8, 8, 248, 248], radius=48, fill=bg_color, outline=border_color, width=4)

    # 2. Excel Emerald Badge in bottom right / main grid (#107C41)
    grid_bg = (16, 124, 65, 255)
    draw.rounded_rectangle([44, 96, 212, 212], radius=16, fill=grid_bg)

    # 3. Grid Lines (White lines depicting spreadsheet cells)
    grid_line = (255, 255, 255, 220)
    # Horizontal line
    draw.line([44, 154, 212, 154], fill=grid_line, width=4)
    # Vertical line
    draw.line([128, 96, 128, 212], fill=grid_line, width=4)

    # Spreadsheet Header Bar (Darker emerald)
    draw.rounded_rectangle([44, 96, 212, 126], radius=8, fill=(12, 94, 49, 255))
    draw.line([44, 126, 212, 126], fill=grid_line, width=4)

    # Cell content indicators (subtle white bars)
    draw.rounded_rectangle([58, 107, 114, 115], radius=2, fill=(255, 255, 255, 240))
    draw.rounded_rectangle([142, 107, 198, 115], radius=2, fill=(255, 255, 255, 240))
    draw.rounded_rectangle([58, 134, 114, 144], radius=2, fill=(255, 255, 255, 180))
    draw.rounded_rectangle([142, 134, 180, 144], radius=2, fill=(255, 255, 255, 180))
    draw.rounded_rectangle([58, 172, 100, 182], radius=2, fill=(255, 255, 255, 180))
    draw.rounded_rectangle([142, 172, 190, 182], radius=2, fill=(255, 255, 255, 180))

    # 4. Stylized Ink Pen Nib / Feather (Electric Indigo / Cyan Gradient)
    # Angled pen nib pointing down towards the table
    nib_poly = [
        (90, 36),   # Pen top left
        (130, 24),  # Pen top right
        (110, 84),  # Nib shoulder right
        (96, 102),  # Nib point touching grid
        (76, 76),   # Nib shoulder left
    ]
    draw.polygon(nib_poly, fill=(59, 130, 246, 255))  # Royal blue

    # Nib tip metallic accent
    tip_poly = [
        (96, 70),
        (104, 74),
        (96, 102),
        (88, 80),
    ]
    draw.polygon(tip_poly, fill=(245, 158, 11, 255))  # Amber/Gold tip

    # Ink slit line
    draw.line([96, 74, 96, 96], fill=(15, 23, 42, 255), width=2)
    draw.ellipse([94, 70, 98, 74], fill=(15, 23, 42, 255))

    # Save PNG
    png_path = res_dir / "icon.png"
    img.save(png_path, "PNG")
    print(f"Saved PNG icon to: {png_path}")

    # Save ICO with multiple resolutions
    ico_path = res_dir / "icon.ico"
    img.save(
        ico_path,
        format="ICO",
        sizes=[(256, 256), (128, 128), (64, 64), (48, 48), (32, 32), (16, 16)]
    )
    print(f"Saved multi-resolution ICO to: {ico_path}")

if __name__ == "__main__":
    generate_app_icon()
