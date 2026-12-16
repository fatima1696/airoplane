import json
import math
import os
from PIL import Image, ImageDraw, ImageFont

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
TEX_DIR = os.path.join(ROOT, "assets", "generated")
os.makedirs(TEX_DIR, exist_ok=True)


def load_font(size: int, bold: bool = True):
    candidates = [
        "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf" if bold else "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
        "/System/Library/Fonts/Helvetica.ttc",
    ]
    for path in candidates:
        if os.path.exists(path):
            return ImageFont.truetype(path, size)
    return ImageFont.load_default()


def generate_pressure_dial(out_path: str):
    size = 1024
    cx = cy = size // 2
    img = Image.new("RGBA", (size, size), (12, 20, 32, 255))
    draw = ImageDraw.Draw(img)

    # Outer dark slate bezel & subtle inner ring
    draw.ellipse((24, 24, size - 24, size - 24), fill=(15, 23, 38, 255), outline=(56, 189, 248, 220), width=12)
    draw.ellipse((56, 56, size - 56, size - 56), outline=(51, 65, 85, 255), width=4)

    # Low-pressure highlight arc (0.60 to 0.85 BAR) in cyan, normal in slate
    # Dial spans 225 deg (0.4 BAR) clockwise to -45 deg (1.2 BAR) -> 270 deg sweep
    def val_to_deg(val):
        frac = (val - 0.4) / 0.8
        return 135.0 + frac * 270.0  # PIL angles: 0=east, 90=south, 135=bottom-left

    draw.arc((95, 95, size - 95, size - 95), start=val_to_deg(0.60), end=val_to_deg(0.82), fill=(56, 189, 248, 255), width=26)
    draw.arc((95, 95, size - 95, size - 95), start=val_to_deg(0.82), end=val_to_deg(1.15), fill=(249, 115, 22, 220), width=16)

    font_num = load_font(54, bold=True)
    font_lbl = load_font(42, bold=True)
    font_sub = load_font(34, bold=False)

    # Ticks & numbers from 0.4 to 1.2 BAR
    for step in range(41):
        val = 0.4 + step * 0.02
        ang = math.radians(val_to_deg(val))
        is_major = (step % 5 == 0)
        r_outer = 415
        r_inner = 365 if is_major else 390
        width = 8 if is_major else 3
        color = (226, 232, 240, 255) if is_major else (148, 163, 184, 200)
        x0, y0 = cx + r_inner * math.cos(ang), cy + r_inner * math.sin(ang)
        x1, y1 = cx + r_outer * math.cos(ang), cy + r_outer * math.sin(ang)
        draw.line((x0, y0, x1, y1), fill=color, width=width)

        if step % 10 == 0:
            r_txt = 305
            tx = cx + r_txt * math.cos(ang)
            ty = cy + r_txt * math.sin(ang)
            label = f"{val:.1f}"
            bbox = draw.textbbox((0, 0), label, font=font_num)
            tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
            draw.text((tx - tw / 2, ty - th / 2), label, fill=(241, 245, 249, 255), font=font_num)

    # Center labels
    for txt, y_off, fnt, col in [
        ("STATIC PRESSURE", -120, font_sub, (148, 163, 184, 255)),
        ("BAR", 185, font_lbl, (56, 189, 248, 255)),
        ("-25% DROP", 245, font_sub, (249, 115, 22, 255)),
    ]:
        bbox = draw.textbbox((0, 0), txt, font=fnt)
        tw = bbox[2] - bbox[0]
        draw.text((cx - tw / 2, cy + y_off), txt, fill=col, font=fnt)

    img.save(out_path)
    print(f"[textures] Generated {out_path}")


def generate_thermo_scale(out_path: str):
    w, h = 512, 1024
    img = Image.new("RGBA", (w, h), (15, 23, 38, 255))
    draw = ImageDraw.Draw(img)
    draw.rectangle((10, 10, w - 10, h - 10), outline=(56, 189, 248, 180), width=6)

    font_num = load_font(44, bold=True)
    font_lbl = load_font(34, bold=True)

    # Scale from +25°C (top) to -15°C (bottom)
    temps = [20, 10, 0, -10]
    for temp in temps:
        frac = (25 - temp) / 40.0
        y = int(120 + frac * 780)
        draw.line((40, y, 160, y), fill=(226, 232, 240, 255), width=8)
        draw.text((185, y - 24), f"{temp:+d}°C", fill=(241, 245, 249, 255), font=font_num)

    # Dew point line around +4°C
    dew_y = int(120 + ((25 - 4) / 40.0) * 780)
    draw.line((30, dew_y, w - 30, dew_y), fill=(249, 115, 22, 255), width=8)
    draw.text((185, dew_y - 44), "DEW POINT", fill=(251, 146, 60, 255), font=font_lbl)

    draw.text((95, 36), "AIR TEMP", fill=(103, 232, 249, 255), font=font_lbl)
    img.save(out_path)
    print(f"[textures] Generated {out_path}")


def generate_hud_badges(timeline_path: str, width: int = 1080):
    if not os.path.exists(timeline_path):
        return
    with open(timeline_path, "r", encoding="utf-8") as f:
        tl = json.load(f)

    hud_dir = os.path.join(TEX_DIR, "hud")
    os.makedirs(hud_dir, exist_ok=True)
    font = load_font(36, bold=True)

    palettes = {
        "cyan": ((11, 31, 48, 225), (56, 189, 248, 255), (103, 232, 249, 255)),
        "amber": ((45, 22, 10, 228), (249, 115, 22, 255), (253, 186, 116, 255)),
        "frost": ((226, 241, 255, 235), (255, 255, 255, 255), (15, 23, 42, 255)),
        "slate": ((15, 23, 42, 228), (148, 163, 184, 210), (226, 232, 240, 255)),
    }

    idx = 0
    manifest = []
    for shot in tl["shots"]:
        for cue in shot.get("hud", []):
            bg, border, fg = palettes.get(cue["accent"], palettes["cyan"])
            label = cue["label"]
            dummy = Image.new("RGBA", (width, 140), (0, 0, 0, 0))
            d = ImageDraw.Draw(dummy)
            bbox = d.textbbox((0, 0), label, font=font)
            tw, th = bbox[2] - bbox[0], bbox[3] - bbox[1]
            pad_x, pad_y = 44, 24
            box_w = min(width - 80, tw + pad_x * 2)
            box_h = th + pad_y * 2
            x0 = (width - box_w) // 2
            y0 = (140 - box_h) // 2
            d.rounded_rectangle((x0, y0, x0 + box_w, y0 + box_h), radius=16, fill=bg, outline=border, width=4)
            d.text(((width - tw) // 2, y0 + pad_y - 4), label, fill=fg, font=font)

            fname = f"hud_{idx:02d}.png"
            fpath = os.path.join(hud_dir, fname)
            dummy.save(fpath)
            manifest.append({"file": fpath, "t": cue["t"], "end": cue["end"]})
            idx += 1

    with open(os.path.join(hud_dir, "manifest.json"), "w", encoding="utf-8") as f:
        json.dump(manifest, f, indent=2)
    print(f"[textures] Generated {idx} HUD badge PNGs")


if __name__ == "__main__":
    generate_pressure_dial(os.path.join(TEX_DIR, "pressure_dial.png"))
    generate_thermo_scale(os.path.join(TEX_DIR, "thermo_scale.png"))
    generate_hud_badges(os.path.join(ROOT, "output", "timeline.json"))
