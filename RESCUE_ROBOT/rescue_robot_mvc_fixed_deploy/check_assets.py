import sys
from pathlib import Path

def robot_slug(name: str) -> str:
    slug = name.lower()
    for ch in ["*", "-", " ", "/"]:
        slug = slug.replace(ch, "_")
    cleaned = "".join(ch for ch in slug if ch.isalnum() or ch == "_")
    compact = []
    for ch in cleaned:
        if ch == "_" and compact and compact[-1] == "_":
            continue
        compact.append(ch)
    return "".join(compact).strip("_")

sys.path.insert(0, r'c:\Users\Thinh\Downloads\rescue_robot_mvc')
from config import ROBOTS, TILES

assets_dir = Path(r'c:\Users\Thinh\Downloads\rescue_robot_mvc\assets')
missing = []

for r in ROBOTS:
    slug = robot_slug(r['name'])
    if not (assets_dir / f"{slug}.png").exists() and not (assets_dir / "robots" / slug).exists():
        missing.append(f"Robot image missing: {slug}.png")

for t in TILES.values():
    if "asset" in t:
        if not (assets_dir / "terrain" / f"{t['asset']}.png").exists():
            missing.append(f"Terrain image missing: terrain/{t['asset']}.png")

if not missing:
    print("All required images are present.")
else:
    print("Missing images:")
    for m in missing:
        print("  -", m)
