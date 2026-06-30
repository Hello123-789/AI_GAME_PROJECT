from __future__ import annotations

import math
import sys
from pathlib import Path

from PIL import Image, ImageDraw, ImageEnhance

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / "assets"
SIZE = 64
WORKSPACE = ROOT.parents[2]
if str(WORKSPACE) not in sys.path:
    sys.path.insert(0, str(WORKSPACE))


def ensure(path: Path) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    return path


def save(path: Path, image: Image.Image) -> None:
    ensure(path.parent)
    image.save(path)


def tile_base(fill: tuple[int, int, int], detail: tuple[int, int, int]) -> Image.Image:
    image = Image.new("RGBA", (SIZE, SIZE), fill + (255,))
    draw = ImageDraw.Draw(image)
    for step in range(0, SIZE, 8):
        draw.line((0, step, SIZE, step), fill=detail + (70,), width=1)
        draw.line((step, 0, step, SIZE), fill=detail + (55,), width=1)
    return image


def build_terrain() -> None:
    variants = {
        "terrain/floor": [((24, 34, 44), (56, 74, 92)), ((28, 38, 46), (68, 86, 102)), ((22, 30, 40), (42, 60, 74))],
        "terrain/wall": [((12, 18, 24), (52, 68, 82))],
        "terrain/rubble": [((60, 53, 46), (132, 118, 98)), ((74, 63, 54), (152, 132, 102)), ((52, 48, 44), (118, 106, 90))],
        "terrain/heavy_rubble": [((42, 38, 36), (132, 112, 86)), ((50, 44, 40), (150, 124, 88))],
        "terrain/narrow": [((32, 40, 46), (128, 142, 156))],
        "terrain/weak_floor": [((52, 34, 70), (178, 110, 230)), ((66, 40, 88), (190, 132, 244))],
        "terrain/base": [((18, 60, 36), (98, 220, 132))],
        "terrain/unknown": [((14, 20, 32), (74, 92, 118))],
    }
    for folder, colors in variants.items():
        slug = folder.split("/")[-1]
        for index, (fill, detail) in enumerate(colors, 1):
            image = tile_base(fill, detail)
            draw = ImageDraw.Draw(image)
            if slug in {"rubble", "heavy_rubble"}:
                for n in range(5):
                    x = 6 + n * 10
                    draw.rectangle((x, 10 + (n % 2) * 8, x + 12, 20 + (n % 2) * 8), outline=detail + (220,), width=2)
            elif slug == "wall":
                draw.rectangle((4, 4, SIZE - 4, SIZE - 4), outline=detail + (255,), width=3)
            elif slug == "base":
                draw.rounded_rectangle((10, 12, SIZE - 10, SIZE - 10), radius=10, outline=(120, 255, 160, 255), width=3)
                draw.text((25, 20), "H", fill=(220, 255, 230, 255))
            elif slug == "unknown":
                draw.text((26, 18), "?", fill=(180, 198, 220, 255))
            elif slug == "weak_floor":
                draw.line((10, 18, 48, 44), fill=(244, 180, 255, 180), width=2)
                draw.line((16, 14, 54, 50), fill=(244, 180, 255, 130), width=2)
            save(ASSETS / folder / f"{slug}_{index:02d}.png", image)


def build_hazards() -> None:
    for index in range(8):
        image = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
        draw = ImageDraw.Draw(image)
        radius = 12 + (index % 4) * 2
        draw.ellipse((18, 34 - radius // 3, 46, 54), fill=(255, 140 + index * 10, 40, 170))
        draw.polygon([(32, 10 + index % 3), (20, 38), (32, 30 - index % 2), (44, 38)], fill=(255, 190, 70, 220))
        save(ASSETS / "hazards/fire" / f"fire_{index:02d}.png", image)

    for index in range(6):
        image = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
        draw = ImageDraw.Draw(image)
        offset = int(math.sin(index * 0.6) * 3)
        draw.ellipse((14, 18 + offset, 44, 40 + offset), fill=(180, 170, 210, 80))
        draw.ellipse((22, 10 - offset, 54, 36 - offset), fill=(210, 190, 255, 70))
        save(ASSETS / "hazards/smoke" / f"smoke_{index:02d}.png", image)

    for index in range(4):
        image = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
        draw = ImageDraw.Draw(image)
        for band in range(4):
            y = 14 + band * 10 + (index + band) % 3
            draw.rounded_rectangle((6, y, 58, y + 6), radius=3, fill=(50, 180, 255, 110 + band * 20))
        save(ASSETS / "hazards/water" / f"water_{index:02d}.png", image)

    for index in range(5):
        image = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
        draw = ImageDraw.Draw(image)
        draw.line((26, 8, 36, 24, 30, 24, 42, 48), fill=(255, 240, 180, 255), width=4)
        if index % 2 == 0:
            draw.line((18, 20, 28, 30), fill=(255, 255, 220, 220), width=2)
        save(ASSETS / "hazards/electric" / f"electric_{index:02d}.png", image)


def build_characters() -> None:
    for index in range(2):
        image = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
        draw = ImageDraw.Draw(image)
        draw.ellipse((18, 12, 46, 52), fill=(220, 255, 180, 230), outline=(120, 220, 120, 255), width=2)
        draw.text((18, 23 + index), "SOS", fill=(40, 120, 40, 255))
        save(ASSETS / "characters/victim" / f"victim_idle_{index:02d}.png", image)

    rescued = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
    draw = ImageDraw.Draw(rescued)
    draw.ellipse((20, 18, 44, 44), fill=(255, 240, 170, 220), outline=(220, 140, 20, 255), width=2)
    draw.text((25, 24), "OK", fill=(120, 80, 10, 255))
    save(ASSETS / "characters/rescued/rescued_00.png", rescued)


def build_effects() -> None:
    for index in range(4):
        image = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
        draw = ImageDraw.Draw(image)
        radius = 10 + index * 8
        draw.ellipse((32 - radius, 32 - radius, 32 + radius, 32 + radius), outline=(40, 220, 255, max(40, 180 - index * 30)), width=3)
        save(ASSETS / "effects/scan_ring" / f"scan_{index:02d}.png", image)

    for index in range(3):
        image = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
        draw = ImageDraw.Draw(image)
        radius = 10 + index * 8
        draw.ellipse((32 - radius, 32 - radius, 32 + radius, 32 + radius), outline=(255, 230, 90, max(60, 220 - index * 50)), width=4)
        save(ASSETS / "effects/rescue_flash" / f"rescue_{index:02d}.png", image)

    for index in range(3):
        image = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
        draw = ImageDraw.Draw(image)
        spread = 10 + index * 4
        draw.line((32 - spread, 20, 32, 32, 32 - 3, 33, 32 + spread, 44), fill=(255, 130, 60, 255), width=3)
        draw.line((20, 32 - spread // 2, 32, 32, 44, 32 + spread // 2), fill=(255, 210, 120, 220), width=2)
        save(ASSETS / "effects/damage_spark" / f"spark_{index:02d}.png", image)


def generated_robot(color: tuple[int, int, int]) -> Image.Image:
    image = Image.new("RGBA", (SIZE, SIZE), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    draw.ellipse((12, 44, 52, 58), fill=(6, 10, 18, 220))
    draw.rounded_rectangle((18, 22, 46, 50), radius=6, fill=color + (255,), outline=(12, 18, 28, 255), width=2)
    draw.rounded_rectangle((20, 8, 44, 26), radius=5, fill=(238, 240, 246, 255), outline=(12, 18, 28, 255), width=2)
    draw.ellipse((24, 13, 30, 19), fill=(70, 190, 255, 255))
    draw.ellipse((34, 13, 40, 19), fill=(70, 190, 255, 255))
    draw.line((18, 32, 10, 42), fill=(200, 212, 230, 255), width=2)
    draw.line((46, 32, 54, 42), fill=(200, 212, 230, 255), width=2)
    return image


def robot_variant(image: Image.Image, mode: str) -> Image.Image:
    frame = image.copy()
    draw = ImageDraw.Draw(frame)
    if mode == "walk_00":
        frame = ImageEnhance.Brightness(frame).enhance(1.04)
    elif mode == "walk_01":
        frame = ImageEnhance.Brightness(frame).enhance(0.96)
    elif mode == "carry_00":
        draw.ellipse((42, 8, 56, 22), fill=(255, 238, 160, 220), outline=(220, 140, 20, 255), width=2)
    elif mode == "low_battery_00":
        draw.rectangle((8, 8, 18, 22), fill=(60, 20, 20, 220), outline=(255, 120, 120, 255), width=2)
        draw.text((10, 9), "!", fill=(255, 220, 220, 255))
    return frame


def build_robots() -> None:
    ignore = {
        "floor.png",
        "wall.png",
        "rubble.png",
        "heavy_rubble.png",
        "fire.png",
        "toxic.png",
        "water.png",
        "electric.png",
        "narrow.png",
        "weak_floor.png",
        "base.png",
        "victim.png",
        "rescued.png",
        "unknown.png",
        "path.png",
        "expanded.png",
        "robot_default.png",
    }
    root_robot_paths = [path for path in ASSETS.glob("*.png") if path.name not in ignore]
    default_source = ASSETS / "bfs_medic_bot.png"
    default_image = Image.open(default_source).convert("RGBA") if default_source.exists() else generated_robot((40, 160, 230))
    default_folder = ensure(ASSETS / "robots/default")
    for state in ("idle_00", "walk_00", "walk_01", "carry_00", "low_battery_00"):
        save(default_folder / f"{state}.png", robot_variant(default_image, state))

    for flat_path in root_robot_paths:
        slug = flat_path.stem
        source = Image.open(flat_path).convert("RGBA")
        folder = ensure(ASSETS / "robots" / slug)
        for state in ("idle_00", "walk_00", "walk_01", "carry_00", "low_battery_00"):
            save(folder / f"{state}.png", robot_variant(source, state))


def build_ui() -> None:
    panel = Image.new("RGBA", (256, 128), (11, 26, 39, 240))
    ImageDraw.Draw(panel).rectangle((2, 2, 254, 126), outline=(56, 189, 248, 255), width=2)
    save(ASSETS / "ui/panel_dark.png", panel)

    for name, fill in (("button_blue", (20, 82, 132, 255)), ("button_orange", (184, 117, 5, 255))):
        image = Image.new("RGBA", (192, 64), fill)
        ImageDraw.Draw(image).rectangle((2, 2, 190, 62), outline=(245, 185, 66, 255), width=2)
        save(ASSETS / f"ui/{name}.png", image)


def main() -> None:
    build_terrain()
    build_hazards()
    build_characters()
    build_effects()
    build_robots()
    build_ui()
    print(f"Generated placeholder assets in {ASSETS}")


if __name__ == "__main__":
    main()
