from __future__ import annotations

import shutil
import sys
from collections import deque
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
ASSETS = ROOT / "assets"
BACKUP = ASSETS / "_backup_robot_sources"
WORKSPACE = ROOT.parents[2]
if str(WORKSPACE) not in sys.path:
    sys.path.insert(0, str(WORKSPACE))

try:
    from outputs.rescue_robot_mvc.config import ROBOTS
    from outputs.rescue_robot_mvc.models import robot_slug
except Exception:
    ROBOTS = []
    robot_slug = lambda text: text.lower().replace(" ", "_")


def color_distance(a: tuple[int, int, int], b: tuple[int, int, int]) -> int:
    return abs(a[0] - b[0]) + abs(a[1] - b[1]) + abs(a[2] - b[2])


def boxes_gap(a: tuple[int, int, int, int], b: tuple[int, int, int, int]) -> tuple[int, int]:
    ax1, ay1, ax2, ay2 = a
    bx1, by1, bx2, by2 = b
    gap_x = max(0, max(bx1 - ax2, ax1 - bx2))
    gap_y = max(0, max(by1 - ay2, ay1 - by2))
    return gap_x, gap_y


def sample_background(image: Image.Image) -> tuple[int, int, int]:
    width, height = image.size
    points = [
        (1, 1),
        (width - 2, 1),
        (1, height - 2),
        (width - 2, height - 2),
        (width // 2, 1),
        (1, height // 2),
    ]
    rs, gs, bs = [], [], []
    for x, y in points:
        r, g, b, _a = image.getpixel((max(0, x), max(0, y)))
        rs.append(r)
        gs.append(g)
        bs.append(b)
    return (sum(rs) // len(rs), sum(gs) // len(gs), sum(bs) // len(bs))


def flood_background_mask(image: Image.Image, bg: tuple[int, int, int], threshold: int = 42) -> list[list[bool]]:
    width, height = image.size
    visited = [[False] * width for _ in range(height)]
    queue: deque[tuple[int, int]] = deque()
    starts = []
    for x in range(width):
        starts.append((x, 0))
        starts.append((x, height - 1))
    for y in range(height):
        starts.append((0, y))
        starts.append((width - 1, y))
    for sx, sy in starts:
        if visited[sy][sx]:
            continue
        pixel = image.getpixel((sx, sy))
        if color_distance(pixel[:3], bg) <= threshold:
            visited[sy][sx] = True
            queue.append((sx, sy))
    while queue:
        x, y = queue.popleft()
        for nx, ny in ((x + 1, y), (x - 1, y), (x, y + 1), (x, y - 1)):
            if not (0 <= nx < width and 0 <= ny < height):
                continue
            if visited[ny][nx]:
                continue
            pixel = image.getpixel((nx, ny))
            if color_distance(pixel[:3], bg) <= threshold:
                visited[ny][nx] = True
                queue.append((nx, ny))
    return visited


def extract_components(
    image: Image.Image,
    bg_mask: list[list[bool]],
) -> list[dict[str, int | tuple[int, int, int, int] | list[tuple[int, int]]]]:
    width, height = image.size
    visited = [[False] * width for _ in range(height)]
    scan_width = max(1, int(width * 0.48))
    components: list[dict[str, int | tuple[int, int, int, int] | list[tuple[int, int]]]] = []
    for y in range(height):
        for x in range(scan_width):
            if visited[y][x] or bg_mask[y][x]:
                continue
            queue = deque([(x, y)])
            visited[y][x] = True
            count = 0
            min_x = max_x = x
            min_y = max_y = y
            cells: list[tuple[int, int]] = []
            while queue:
                cx, cy = queue.popleft()
                count += 1
                cells.append((cx, cy))
                min_x = min(min_x, cx)
                max_x = max(max_x, cx)
                min_y = min(min_y, cy)
                max_y = max(max_y, cy)
                for nx, ny in ((cx + 1, cy), (cx - 1, cy), (cx, cy + 1), (cx, cy - 1)):
                    if not (0 <= nx < width and 0 <= ny < height):
                        continue
                    if visited[ny][nx] or bg_mask[ny][nx]:
                        continue
                    pixel = image.getpixel((nx, ny))
                    if pixel[3] == 0:
                        continue
                    visited[ny][nx] = True
                    queue.append((nx, ny))
            bbox = (min_x, min_y, max_x + 1, max_y + 1)
            bbox_area = (max_x - min_x + 1) * (max_y - min_y + 1)
            components.append({"bbox": bbox, "count": count, "area": bbox_area, "cells": cells})
    return components


def pick_robot_components(
    components: list[dict[str, int | tuple[int, int, int, int] | list[tuple[int, int]]]],
    image_size: tuple[int, int],
) -> list[dict[str, int | tuple[int, int, int, int] | list[tuple[int, int]]]]:
    width, _height = image_size
    if not components:
        return []

    anchor: dict[str, int | tuple[int, int, int, int] | list[tuple[int, int]]] | None = None
    best_score = -1
    for component in components:
        bbox = component["bbox"]
        count = int(component["count"])
        area = int(component["area"])
        min_x, min_y, max_x, _max_y = bbox
        score = count * 4 + area
        if max_x >= width - 2:
            score -= 800
        if min_y <= 2:
            score -= 250
        if min_x <= 1:
            score += 120
        if score > best_score and area > 80:
            best_score = score
            anchor = component

    if anchor is None:
        return []

    anchor_bbox = anchor["bbox"]
    anchor_count = int(anchor["count"])
    kept = [anchor]
    for component in components:
        bbox = component["bbox"]
        if bbox == anchor_bbox:
            continue
        count = int(component["count"])
        gap_x, gap_y = boxes_gap(anchor_bbox, bbox)
        if count >= max(18, anchor_count // 4) and gap_x <= 6 and gap_y <= 10:
            kept.append(component)
    return kept


def clean_robot(path: Path) -> bool:
    image = Image.open(path).convert("RGBA")
    width, height = image.size
    crop_left = int(width * 0.06)
    crop_top = int(height * 0.10)
    crop_right = max(crop_left + 1, int(width * 0.32))
    crop_bottom = max(crop_top + 1, int(height * 0.96))
    image = image.crop((crop_left, crop_top, crop_right, crop_bottom))
    bg = sample_background(image)
    bg_mask = flood_background_mask(image, bg, threshold=110)
    pixels = image.load()
    width, height = image.size
    for y in range(height):
        for x in range(width):
            if bg_mask[y][x]:
                pixels[x, y] = (0, 0, 0, 0)

    components = extract_components(image, bg_mask)
    if not components:
        return False
    largest_count = max(int(component["count"]) for component in components)
    noise_limit = max(14, largest_count // 12)
    edge_noise_limit = max(22, largest_count // 8)
    upper_band = int(height * 0.38)
    for component in components:
        min_x, min_y, max_x, max_y = component["bbox"]
        count = int(component["count"])
        touches_edge = min_y <= 1 or max_x >= width - 1 or min_x <= 1
        if count <= 8:
            for x, y in component["cells"]:
                pixels[x, y] = (0, 0, 0, 0)
        elif count <= noise_limit and max_y <= upper_band:
            for x, y in component["cells"]:
                pixels[x, y] = (0, 0, 0, 0)
        elif count <= edge_noise_limit and touches_edge:
            for x, y in component["cells"]:
                pixels[x, y] = (0, 0, 0, 0)

    alpha_box = image.getbbox()
    if alpha_box is None:
        return False
    min_x, min_y, max_x, max_y = alpha_box
    margin = 4
    min_x = max(0, min_x - margin)
    min_y = max(0, min_y - margin)
    max_x = min(width, max_x + margin)
    max_y = min(height, max_y + margin)
    cropped = image.crop((min_x, min_y, max_x, max_y))
    cropped.save(path)
    return True


def collect_robot_sources() -> list[Path]:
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
    return [path for path in ASSETS.glob("*.png") if path.name not in ignore]


def backup_sources(paths: list[Path]) -> None:
    BACKUP.mkdir(exist_ok=True)
    for path in paths:
        shutil.copy2(path, BACKUP / path.name)


def main() -> None:
    paths = collect_robot_sources()
    backup_sources(paths)
    cleaned = 0
    for path in paths:
        if clean_robot(path):
            cleaned += 1
    print(f"Cleaned {cleaned}/{len(paths)} robot source images")


if __name__ == "__main__":
    main()
