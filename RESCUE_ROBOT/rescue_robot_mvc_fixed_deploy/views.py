from __future__ import annotations

import math
import textwrap
import tkinter as tk
from pathlib import Path
from tkinter import ttk

try:
    from PIL import Image, ImageTk
except Exception:
    Image = None
    ImageTk = None

from .config import CELL, COLS, ITEMS, ROBOTS, ROWS, SCENARIOS, TILES
from .models import DEFAULT_MEMORY_CAPACITY, clamp, robot_slug, ui_pos


BG = "#06111b"
PANEL = "#0b1a27"
PANEL_2 = "#0f2433"
PANEL_3 = "#07121b"
LINE = "#1f4d66"
LINE_BRIGHT = "#38bdf8"
TEXT = "#e5f4ff"
MUTED = "#91a9ba"
GOLD = "#f5b942"
GREEN = "#7ddf64"
RED = "#ff5d5d"

GROUP_COLORS = {
    "Uninformed": "#38bdf8",
    "Informed": "#7ddf64",
    "Local": "#f59e0b",
    "Complex": "#a78bfa",
    "CSP": "#facc15",
    "Adversarial": "#fb7185",
}


CSP_ROUTE_COLORS = {
    "Scout Main Rescue Bot": "#22d3ee",
    "Medic Main Rescue Bot": "#f472b6",
    "Heavy Main Rescue Bot": "#f59e0b",
}
TILE_ASSET_MAP = {
    ".": "terrain.floor",
    "#": "terrain.wall",
    "r": "terrain.rubble",
    "R": "terrain.heavy_rubble",
    "n": "terrain.narrow",
    "x": "terrain.weak_floor",
    "B": "terrain.base",
    "F": "hazard.fire",
    "S": "hazard.smoke",
    "W": "hazard.water",
    "E": "hazard.electric",
}


def robot_algorithm_label(spec: dict, compact: bool = False) -> str:
    algorithm = str(spec.get("algorithm", ""))
    planner = spec.get("planning_algorithm")
    if str(spec.get("group", "")) == "CSP":
        return "CSP→A*" if compact else "CSP methods → A*"
    if planner:
        return f"{algorithm}→{planner}" if compact else f"{algorithm} → {planner}"
    return algorithm


class AssetManager:

    def __init__(self, root: tk.Tk, assets_dir: Path, tile_size: int) -> None:
        self.root = root
        self.assets_dir = assets_dir
        self.tile_size = tile_size
        self.images: dict[str, tk.PhotoImage] = {}
        self.variants: dict[str, list[tk.PhotoImage]] = {}
        self.animations: dict[str, list[tk.PhotoImage]] = {}
        self.scaled_images: dict[tuple[str, int, int], tk.PhotoImage] = {}
        self.image_paths: dict[str, Path] = {}
        self.variant_paths: dict[str, list[Path]] = {}
        self.animation_paths: dict[str, list[Path]] = {}
        self.load()

    def load(self) -> None:
        self.images.clear()
        self.variants.clear()
        self.animations.clear()
        self.scaled_images.clear()
        self.image_paths.clear()
        self.variant_paths.clear()
        self.animation_paths.clear()
        self.assets_dir.mkdir(exist_ok=True)
        for path in sorted(self.assets_dir.rglob("*.png")):

            rel = path.relative_to(self.assets_dir)
            if rel.parts and rel.parts[0].startswith("_backup"):
                continue
            self._register_path(path)

    def _register_path(self, path: Path) -> None:
        rel_parts = path.relative_to(self.assets_dir).parts
        if len(rel_parts) >= 3 and rel_parts[0] == "terrain":
            self._register_variant(f"terrain.{rel_parts[1]}", path)
            return
        if len(rel_parts) >= 3 and rel_parts[0] == "hazards":
            self._register_animation(f"hazard.{rel_parts[1]}", path)
            return
        if len(rel_parts) >= 3 and rel_parts[0] == "effects":
            self._register_animation(f"effect.{rel_parts[1]}", path)
            return
        if len(rel_parts) >= 3 and rel_parts[0] == "characters":
            folder = rel_parts[1]
            if folder == "victim":
                self._register_animation("character.victim.idle", path)
            elif folder == "rescued":
                self._register_variant("character.rescued", path)
            return
        if len(rel_parts) >= 3 and rel_parts[0] == "robots":
            slug = rel_parts[1]
            state = self._parse_robot_state(path.stem)
            self._register_animation(f"robot.{slug}.{state}", path)
            return
        self._register_flat_file(path)

    def _register_flat_file(self, path: Path) -> None:
        name = path.stem
        if name in {"floor", "wall", "rubble", "heavy_rubble", "narrow", "weak_floor", "base", "unknown"}:
            self._register_variant(f"terrain.{name}", path)
            self._register_image(name, path)
            return
        if name in {"fire", "toxic", "water", "electric"}:
            alias = {"toxic": "smoke"}.get(name, name)
            self._register_animation(f"hazard.{alias}", path)
            self._register_image(name, path)
            return
        if name == "victim":
            self._register_animation("character.victim.idle", path)
            self._register_image("victim", path)
            return
        if name == "rescued":
            self._register_variant("character.rescued", path)
            self._register_image("rescued", path)
            return
        if name.startswith("robot_"):
            state = self._parse_robot_state(name.replace("robot_", "", 1))
            self._register_animation(f"robot.default.{state}", path)
            self._register_image(name, path)
            return
        for spec in ROBOTS:
            slug = robot_slug(spec["name"])
            if name == slug or name.startswith(f"{slug}_"):
                suffix = name[len(slug):].lstrip("_")
                state = self._parse_robot_state(suffix or "idle")
                self._register_animation(f"robot.{slug}.{state}", path)
                if not suffix:
                    self._register_image(slug, path)
                return
        self._register_image(name, path)

    def _parse_robot_state(self, stem: str) -> str:
        if stem.startswith("low_battery"):
            return "low_battery"
        if stem.startswith("walk"):
            return "walk"
        if stem.startswith("carry"):
            return "carry"
        return "idle"

    def _register_image(self, key: str, path: Path) -> None:
        photo = self._load_photo(path, (self.tile_size, self.tile_size))
        if photo:
            self.images[key] = photo
            self.image_paths[key] = path

    def _register_variant(self, key: str, path: Path) -> None:
        photo = self._load_photo(path, (self.tile_size, self.tile_size))
        if photo:
            self.variants.setdefault(key, []).append(photo)
            self.variant_paths.setdefault(key, []).append(path)
            self.images.setdefault(key, photo)
            self.image_paths.setdefault(key, path)

    def _register_animation(self, key: str, path: Path) -> None:
        photo = self._load_photo(path, (self.tile_size, self.tile_size))
        if photo:
            self.animations.setdefault(key, []).append(photo)
            self.animation_paths.setdefault(key, []).append(path)
            self.images.setdefault(key, photo)
            self.image_paths.setdefault(key, path)

    def _load_photo(self, path: Path, size: tuple[int, int] | None = None) -> tk.PhotoImage | None:
        try:
            if Image is not None and ImageTk is not None:
                image = Image.open(path).convert("RGBA")
                if size:
                    image.thumbnail(size, Image.Resampling.LANCZOS)
                return ImageTk.PhotoImage(image)
            photo = tk.PhotoImage(master=self.root, file=str(path))
            if size and (photo.width() != size[0] or photo.height() != size[1]):
                return photo.subsample(max(1, math.ceil(photo.width() / size[0])), max(1, math.ceil(photo.height() / size[1])))
            return photo
        except Exception:
            return None

    def has_robot_assets(self) -> bool:
        return any(key.startswith("robot.") for key in self.animations) or any(key.startswith("robot.") for key in self.images)

    def image(self, name: str) -> tk.PhotoImage | None:
        if name in self.images:
            return self.images[name]
        aliases = {
            "floor": "terrain.floor",
            "wall": "terrain.wall",
            "rubble": "terrain.rubble",
            "heavy_rubble": "terrain.heavy_rubble",
            "narrow": "terrain.narrow",
            "weak_floor": "terrain.weak_floor",
            "base": "terrain.base",
            "unknown": "terrain.unknown",
            "fire": "hazard.fire",
            "toxic": "hazard.smoke",
            "water": "hazard.water",
            "electric": "hazard.electric",
            "victim": "character.victim.idle",
            "rescued": "character.rescued",
            "robot_default": "robot.default.idle",
        }
        alias = aliases.get(name)
        if alias:
            return self.get_frame(alias, 0) or self.images.get(alias)
        return None

    def image_fit(self, name: str, max_width: int, max_height: int) -> tk.PhotoImage | None:
        img = self.image(name)
        if not img:
            return None
        cache_key = (name, max_width, max_height)
        if cache_key in self.scaled_images:
            return self.scaled_images[cache_key]
        source = self.image_paths.get(name)
        if source is None:
            aliases = {
                "robot_default": "robot.default.idle",
            }
            alias = aliases.get(name)
            source = self.image_paths.get(alias) if alias else None
        if source and Image is not None and ImageTk is not None:
            photo = self._load_photo(source, (max_width, max_height))
            if photo:
                self.scaled_images[cache_key] = photo
                return photo
        width = max(1, img.width())
        height = max(1, img.height())
        factor = max(1, math.ceil(max(width / max_width, height / max_height)))
        scaled = img if factor == 1 else img.subsample(factor, factor)
        self.scaled_images[cache_key] = scaled
        return scaled

    def image_variant(self, key: str, seed: int = 0) -> tk.PhotoImage | None:
        variants = self.variants.get(key)
        if variants:
            return variants[seed % len(variants)]
        return self.image(key)

    def get_frame(self, key: str, frame_count: int, speed: int = 6) -> tk.PhotoImage | None:
        frames = self.animations.get(key)
        if frames:
            index = (frame_count // max(1, speed)) % len(frames)
            return frames[index]
        return self.image_variant(key, frame_count)

    def robot_frame(self, slug: str, state: str, frame_count: int, speed: int = 6) -> tk.PhotoImage | None:
        return (
            self.get_frame(f"robot.{slug}.{state}", frame_count, speed)
            or self.get_frame(f"robot.{slug}.idle", frame_count, speed)
            or self.get_frame(f"robot.default.{state}", frame_count, speed)
            or self.get_frame("robot.default.idle", frame_count, speed)
        )

    def robot_image_fit(self, spec: dict, max_width: int, max_height: int) -> tk.PhotoImage | None:
        slug = robot_slug(str(spec["name"]))
        return (
            self.image_fit(f"robot.{slug}.idle", max_width, max_height)
            or self.image_fit(slug, max_width, max_height)
            or self.image_fit("robot_default", max_width, max_height)
        )


class _MapEvent:
    def __init__(self, x: float, y: float) -> None:
        self.x = x
        self.y = y


class GameView:

    def __init__(self, root: tk.Tk, assets_dir: Path) -> None:
        self.root = root
        self.root.title("RESCUE ROBOT - MVC")
        self.root.geometry("1366x768")
        self.root.minsize(1180, 680)
        try:
            self.root.state("zoomed")
        except tk.TclError:
            pass
        self.root.configure(bg=BG)

        self.assets = AssetManager(root, assets_dir, CELL)
        self.use_robot_pngs = self.assets.has_robot_assets()
        self.mode = "select"
        self.scenario_name = tk.StringVar(value=SCENARIOS[0]["name"])
        self.item_name = tk.StringVar(value=next(iter(ITEMS)))
        self.item_help = tk.StringVar()

        self._callbacks: dict[str, object] = {}
        self.shop_robot_indices: list[int] = []
        self.selected_shop_robot_index = 0
        self.shop_filter_group = "Informed"
        self.selected_roster_robot_index: int | None = None
        self.scenario_index = 0

        self.frame_count = 0
        self.robot_draw_positions: dict[int, tuple[float, float]] = {}
        self.robot_last_positions: dict[int, tuple[float, float]] = {}

        self.hitboxes: list[tuple[float, float, float, float, str, object]] = []
        self.shop_card_boxes: list[tuple[float, float, float, float, int]] = []
        self.roster_card_boxes: list[tuple[float, float, float, float, int]] = []
        self.item_card_boxes: list[tuple[float, float, float, float, str]] = []
        self.log_lines: list[str] = []
        self.event_entries: list[dict] = []
        self.floating_texts: list[dict] = []
        self.visual_effects: list[dict] = []
        self.panel_scroll_offsets: dict[str, int] = {"mission": 0, "events": 0}
        self.selected_text = "Chưa chọn robot."
        self.shop_detail = ""
        self.scenario_detail = ""
        self.stats_text = ""
        self.roster_rows: list[str] = []
        self.last_model = None
        self.last_selected_robot = None
        self._briefing_window: tk.Toplevel | None = None
        self._briefing_after_id: str | None = None

        self.virtual_w = 1366
        self.virtual_h = 768
        self.map_grid_x = 0
        self.map_grid_y = 0
        self.map_w = COLS * CELL
        self.map_h = ROWS * CELL
        self.hover_map_cell: tuple[int, int] | None = None

        self._build_widgets()
        self.update_item_help()

    def _robot_route_color(self, robot) -> str:
        name = str(getattr(robot, "spec", {}).get("name", ""))
        return CSP_ROUTE_COLORS.get(name, str(getattr(robot, "spec", {}).get("color", "#facc15")))

    def _rect_overlaps(self, rect: tuple[float, float, float, float], others: list[tuple[float, float, float, float]], pad: float = 4) -> bool:
        x1, y1, x2, y2 = rect
        for ox1, oy1, ox2, oy2 in others:
            if x2 + pad <= ox1 or ox2 + pad <= x1 or y2 + pad <= oy1 or oy2 + pad <= y1:
                continue
            return True
        return False

    def _place_map_overlay_box(self, cell_pos: tuple[int, int], box_w: float, box_h: float, occupied: list[tuple[float, float, float, float]]) -> tuple[float, float]:
        px, py = cell_pos
        cell_x = self.map_grid_x + px * CELL
        cell_y = self.map_grid_y + py * CELL
        map_left = self.map_grid_x
        map_top = self.map_grid_y
        map_right = self.map_grid_x + COLS * CELL
        map_bottom = self.map_grid_y + ROWS * CELL

        def clamp_box(x: float, y: float) -> tuple[float, float, float, float]:
            x = min(max(map_left, x), max(map_left, map_right - box_w))
            y = min(max(map_top, y), max(map_top, map_bottom - box_h))
            return (x, y, x + box_w, y + box_h)

        candidates = [
            clamp_box(cell_x + CELL + 6, cell_y - 4),
            clamp_box(cell_x - box_w - 6, cell_y - 4),
            clamp_box(cell_x + 2, cell_y + CELL + 6),
            clamp_box(cell_x + 2, cell_y - box_h - 6),
            clamp_box(cell_x + CELL + 6, cell_y + CELL + 2),
            clamp_box(cell_x - box_w - 6, cell_y + CELL + 2),
            clamp_box(cell_x + CELL / 2 - box_w / 2, cell_y - box_h - 6),
            clamp_box(cell_x + CELL / 2 - box_w / 2, cell_y + CELL + 6),
        ]
        for rect in candidates:
            if not self._rect_overlaps(rect, occupied, pad=6):
                occupied.append(rect)
                return rect[0], rect[1]

        best_rect = None
        best_score = None
        for rect in candidates:
            overlap_score = 0
            x1, y1, x2, y2 = rect
            for ox1, oy1, ox2, oy2 in occupied:
                if x2 <= ox1 or ox2 <= x1 or y2 <= oy1 or oy2 <= y1:
                    continue
                overlap_score += (min(x2, ox2) - max(x1, ox1)) * (min(y2, oy2) - max(y1, oy1))
            score = (overlap_score, abs(rect[1] - cell_y), abs(rect[0] - cell_x))
            if best_score is None or score < best_score:
                best_score = score
                best_rect = rect
        if best_rect is None:
            best_rect = candidates[0]
        occupied.append(best_rect)
        return best_rect[0], best_rect[1]

    def _scroll_panel(self, panel: str, delta: int, max_offset: int | None = None) -> None:
        offsets = getattr(self, "panel_scroll_offsets", None)
        if offsets is None:
            self.panel_scroll_offsets = {"mission": 0, "events": 0}
            offsets = self.panel_scroll_offsets
        cur = int(offsets.get(panel, 0))
        new_value = cur + int(delta)
        if max_offset is not None:
            new_value = max(0, min(int(max_offset), new_value))
        else:
            new_value = max(0, new_value)
        offsets[panel] = new_value

    def _draw_scrollbar(self, x: float, y: float, h: float, content_h: float, view_h: float, offset: int, panel: str) -> None:
        if content_h <= view_h + 2:
            return
        track_w = 8
        max_offset = max(1, int(content_h - view_h))
        offset = max(0, min(int(offset), max_offset))
        self.canvas.create_rectangle(x, y, x + track_w, y + h, fill="#06111b", outline="#1f4d66")
        thumb_h = max(24, h * view_h / max(content_h, 1))
        travel = max(1, h - thumb_h)
        thumb_y = y + travel * offset / max_offset
        self.canvas.create_rectangle(x + 1, thumb_y, x + track_w - 1, thumb_y + thumb_h, fill="#38bdf8", outline="#bae6fd")
        self._add_hitbox((x - 10, y, x + track_w + 10, y + h / 2), "scroll_panel", (panel, -48, max_offset))
        self._add_hitbox((x - 10, y + h / 2, x + track_w + 10, y + h), "scroll_panel", (panel, 48, max_offset))


    def _build_widgets(self) -> None:
        self.root.columnconfigure(0, weight=1)
        self.root.rowconfigure(0, weight=1)
        style = ttk.Style()
        if "clam" in style.theme_names():
            style.theme_use("clam")
        style.configure(
            "Chapter.TCombobox",
            fieldbackground=PANEL_2,
            background=PANEL_2,
            foreground=TEXT,
            arrowcolor=LINE_BRIGHT,
            bordercolor=LINE,
            lightcolor=LINE,
            darkcolor=LINE,
            insertcolor=TEXT,
            padding=2,
        )
        style.map(
            "Chapter.TCombobox",
            fieldbackground=[("readonly", PANEL_2)],
            foreground=[("readonly", TEXT)],
            selectbackground=[("readonly", PANEL_2)],
            selectforeground=[("readonly", TEXT)],
        )
        self.canvas = tk.Canvas(
            self.root,
            bg=BG,
            highlightthickness=0,
            xscrollincrement=16,
            yscrollincrement=16,
        )
        self.chapter_combo = ttk.Combobox(
            self.root,
            textvariable=self.scenario_name,
            values=[scenario["name"] for scenario in SCENARIOS],
            state="readonly",
            style="Chapter.TCombobox",
            font=("Segoe UI", 8, "bold"),
        )
        self.chapter_combo.bind("<<ComboboxSelected>>", lambda _event: self._call("scenario_select"))
        self.canvas.grid(row=0, column=0, sticky="nsew")
        self.canvas.bind("<Button-1>", self._on_canvas_click)
        self.canvas.bind("<Configure>", self._on_canvas_configure)
        self.canvas.bind("<Motion>", self._on_canvas_motion)

    def _on_canvas_configure(self, _event) -> None:
        self._configure_virtual_size()
        if self.last_model is not None:
            self.render(self.last_model, self.last_selected_robot)

    def _configure_virtual_size(self) -> None:
        width = max(self.canvas.winfo_width(), 1180)
        height = max(self.canvas.winfo_height(), 720)
        self.virtual_w = max(1366, width)
        self.virtual_h = max(768, height)
        self.canvas.configure(scrollregion=(0, 0, self.virtual_w, self.virtual_h))

    def _on_canvas_motion(self, event) -> None:
        x = self.canvas.canvasx(event.x)
        y = self.canvas.canvasy(event.y)
        if self.map_grid_x <= x <= self.map_grid_x + self.map_w and self.map_grid_y <= y <= self.map_grid_y + self.map_h:
            cell_x = int((x - self.map_grid_x) // CELL)
            cell_y = int((y - self.map_grid_y) // CELL)
            hover = (cell_x, cell_y) if 0 <= cell_x < COLS and 0 <= cell_y < ROWS else None
        else:
            hover = None
        if hover != self.hover_map_cell:
            self.hover_map_cell = hover
            if self.last_model is not None:
                self.render(self.last_model, self.last_selected_robot)

    def bind(self, **callbacks: object) -> None:
        self._callbacks.update(callbacks)

    def _call(self, name: str, *args: object) -> None:
        callback = self._callbacks.get(name)
        if callback:
            callback(*args)

    def _add_hitbox(self, box: tuple[float, float, float, float], action: str, payload: object = None) -> None:
        self.hitboxes.append((*box, action, payload))

    def _on_canvas_click(self, event) -> None:
        x = self.canvas.canvasx(event.x)
        y = self.canvas.canvasy(event.y)


        modal_open = (
            self.last_model is not None
            and getattr(self.last_model, "andor_pending_decision", None)
        )

        for x1, y1, x2, y2, action, payload in reversed(self.hitboxes):
            if x1 <= x <= x2 and y1 <= y <= y2:
                self._handle_action(action, payload)
                return


        if modal_open:
            return

        if self.map_grid_x <= x <= self.map_grid_x + self.map_w and self.map_grid_y <= y <= self.map_grid_y + self.map_h:
            self._call("canvas_click", _MapEvent(x - self.map_grid_x, y - self.map_grid_y))
            return

    def _handle_action(self, action: str, payload: object = None) -> None:
        if action == "shop":
            self.selected_shop_robot_index = int(payload)
            self.update_shop_detail(self.selected_shop_robot_index)
            self._call("shop_select")
        elif action == "shop_group":
            self.shop_filter_group = str(payload)
            if self.last_model is not None:
                self.render(self.last_model, self.last_selected_robot)
        elif action == "roster":
            self.selected_roster_robot_index = int(payload)
            self._call("roster_select")
        elif action == "item":
            self.item_name.set(str(payload))
            self.update_item_help()
            if self.last_model is not None:
                self.render(self.last_model, self.last_selected_robot)
        elif action == "scenario_prev":
            self.scenario_index = (self.scenario_index - 1) % len(SCENARIOS)
            self.scenario_name.set(SCENARIOS[self.scenario_index]["name"])
            self._call("scenario_select")
        elif action == "scenario_next":
            self.scenario_index = (self.scenario_index + 1) % len(SCENARIOS)
            self.scenario_name.set(SCENARIOS[self.scenario_index]["name"])
            self._call("scenario_select")
        elif action == "mode":
            self._call("mode", str(payload))
        elif action == "andor_decision":
            self._call("andor_decision", str(payload))
        elif action == "node_speed":
            self._call("node_speed", int(payload or 0))
        elif action == "csp_method":
            self._call("csp_method", int(payload or 1))
        elif action == "csp_apply":
            self._call("csp_apply")
        elif action in {"toggle", "replay", "reset", "reload_assets", "buy_robot", "deploy", "recall", "wave", "retarget", "use_item", "analysis"}:
            self._call(action)

    def show_mission_briefing(self, text: str, title: str = "Bối cảnh & nhiệm vụ") -> None:
        if self._briefing_after_id is not None:
            try:
                self.root.after_cancel(self._briefing_after_id)
            except Exception:
                pass
            self._briefing_after_id = None

        def _open() -> None:
            self._briefing_after_id = None
            if self._briefing_window is not None and self._briefing_window.winfo_exists():
                self._briefing_window.destroy()

            window = tk.Toplevel(self.root)
            self._briefing_window = window
            window.title(title)
            window.configure(bg=PANEL)
            window.resizable(False, False)
            window.transient(self.root)

            frame = tk.Frame(window, bg=PANEL, padx=18, pady=16)
            frame.pack(fill="both", expand=True)
            tk.Label(
                frame,
                text=title.upper(),
                bg=PANEL,
                fg=GOLD,
                font=("Segoe UI", 13, "bold"),
                anchor="w",
            ).pack(fill="x")

            text_box = tk.Text(
                frame,
                width=74,
                height=22,
                wrap="word",
                bg=PANEL_2,
                fg=TEXT,
                insertbackground=TEXT,
                relief="flat",
                borderwidth=0,
                padx=12,
                pady=10,
                font=("Segoe UI", 10),
            )
            text_box.pack(fill="both", expand=True, pady=(10, 12))
            text_box.insert("1.0", text)
            text_box.configure(state="disabled")

            def _close() -> None:
                if self._briefing_window is window:
                    self._briefing_window = None
                if window.winfo_exists():
                    window.destroy()

            tk.Button(
                frame,
                text="Đã hiểu",
                command=_close,
                bg="#123044",
                fg=TEXT,
                activebackground="#17425e",
                activeforeground=TEXT,
                relief="flat",
                padx=18,
                pady=6,
                font=("Segoe UI", 10, "bold"),
            ).pack(anchor="e")
            window.protocol("WM_DELETE_WINDOW", _close)
            window.bind("<Escape>", lambda _event: _close())

            window.update_idletasks()
            try:
                rx = self.root.winfo_rootx()
                ry = self.root.winfo_rooty()
                rw = self.root.winfo_width()
                rh = self.root.winfo_height()
                ww = window.winfo_width()
                wh = window.winfo_height()
                x = rx + max(20, (rw - ww) // 2)
                y = ry + max(20, (rh - wh) // 2)
                window.geometry(f"+{x}+{y}")
            except Exception:
                pass
            window.lift()
            window.focus_force()

        self._briefing_after_id = self.root.after_idle(_open)

    def selected_shop_index(self) -> int:
        return self.selected_shop_robot_index

    def selected_scenario_index(self) -> int:
        name = self.scenario_name.get()
        for index, scenario in enumerate(SCENARIOS):
            if scenario["name"] == name:
                self.scenario_index = index
                return index
        return self.scenario_index

    def selected_roster_index(self) -> int | None:
        if self.selected_roster_robot_index is None:
            return None
        if 0 <= self.selected_roster_robot_index < len(self.roster_rows):
            return self.selected_roster_robot_index
        return None

    def set_mode(self, mode: str) -> None:
        self.mode = mode
        if self.last_model is not None:
            self.render(self.last_model, self.last_selected_robot)

    def update_shop_detail(self, index: int) -> None:
        spec = ROBOTS[index]
        self.selected_shop_robot_index = index
        self.shop_detail = (
            f"{spec['name']} | {robot_algorithm_label(spec)} | HP {spec['hp']} | Pin {spec['battery']} | "
            f"Scần {spec['scan']} | {spec['role']}"
        )
        if self.last_model is not None:
            self.render(self.last_model, self.last_selected_robot)

    def refresh_shop(self, model) -> None:
        indices = model.allowed_robot_indices()
        self.shop_robot_indices = indices
        if indices and getattr(model, "allowed_robot_groups", set()):
            first_group = str(ROBOTS[indices[0]].get("group", self.shop_filter_group))
            if self.shop_filter_group not in model.allowed_robot_groups:
                self.shop_filter_group = first_group
        if indices and not model.robot_spec_allowed(ROBOTS[self.selected_shop_robot_index]):
            self.selected_shop_robot_index = indices[0]
            self.update_shop_detail(self.selected_shop_robot_index)
        elif not indices:
            self.shop_detail = "Không có robot nào được mở khóa trong nhiệm vụ này."

    def update_scenario_detail(self, model) -> None:
        self.scenario_index = int(model.scenario_index)
        self.scenario_name.set(model.scenario_name)
        minutes = model.mission_seconds // 60
        seconds = model.mission_seconds % 60
        mechanic = model.scenario.get("mechanic", "Search")
        rule = model.win_rule_text()
        csp_methods = getattr(model, "csp_methods", lambda: [])() if mechanic == "CSP" else []
        unlock_text = ", ".join(sorted(model.allowed_algorithms))
        if getattr(model, "allowed_robot_groups", set()):
            unlock_text += " | Nhóm robot: " + ", ".join(sorted(model.allowed_robot_groups))
        if csp_methods:
            chosen_method = getattr(model, "selected_csp_assignment_method", lambda: csp_methods[0])()
            unlock_text += " | Phương thức lập kế hoạch: " + chosen_method + " (đổi + áp dụng trong Mục tiêu)"
        self.scenario_detail = (
            f"Biến thể #{model.variant_id}: {model.scenario_focus}\n"
            f"Cơ chế: {mechanic}\n"
            f"Thắng khi: {rule}\n"
            f"Mục tiêu {model.victims_required}/{model.total_victims} nạn nhân | Thời gian {minutes:02d}:{seconds:02d}\n"
            f"Mở khóa: {unlock_text}"
        )

    def update_item_help(self) -> None:
        item = ITEMS[self.item_name.get()]
        self.item_help.set(f"Giá {item['cost']} | {item['help']}")

    def refresh_roster(self, model, selected_robot=None) -> None:
        self.roster_rows = []
        for robot in model.robots:
            state = "active" if robot in model.active else "ready" if robot in model.inventory else "done"
            if not robot.alive:
                state = "broken"
            carry = " +victim" if robot.carrying else ""
            self.roster_rows.append(
                f"{robot.label} | {state}{carry} | HP {robot.hp} | Pin {robot.battery} | "
                f"RAM {robot.memory_current}/{robot.memory_peak}/{robot.memory_capacity} | CPU {robot.search_cycles}"
            )
        if selected_robot:
            self.selected_text = (
                f"Đang chọn: {selected_robot.label}\n"
                f"{robot_algorithm_label(selected_robot.spec)} | {selected_robot.status}\n"
                f"Mở rộng {selected_robot.expanded} ô | RAM đang dùng/peak {selected_robot.memory_current}/{selected_robot.memory_peak}/{selected_robot.memory_capacity} | "
                f"CPU {selected_robot.search_cycles}"
            )
        else:
            self.selected_text = "Chưa chọn robot."

    def append_log(self, lines: list[str]) -> None:
        if not lines:
            return
        self.log_lines.extend(lines)
        self.log_lines = self.log_lines[-8:]

    def append_event_entries(self, entries: list[dict]) -> None:
        if not entries:
            return
        self.event_entries.extend(entries)
        self.event_entries = self.event_entries[-14:]
        for entry in entries:
            pos = entry.get("pos")
            if pos is None:
                continue
            text, color = self._event_style(str(entry.get("type", "INFO")))
            self.floating_texts.append(
                {
                    "pos": pos,
                    "text": text,
                    "color": color,
                    "start": self.frame_count,
                }
            )
            effect_type = {
                "RESCUE": "rescue_flash",
                "DAMAGE": "damage_spark",
                "REPLAN": "scan_ring",
                "DETECT": "scan_ring",
            }.get(str(entry.get("type", "INFO")))
            if effect_type:
                self.visual_effects.append(
                    {
                        "type": effect_type,
                        "pos": pos,
                        "age": 0,
                        "duration": 36 if effect_type == "scan_ring" else 24,
                    }
                )
        self.floating_texts = self.floating_texts[-12:]
        self.visual_effects = self.visual_effects[-16:]

    def clear_log(self) -> None:
        self.log_lines.clear()
        self.event_entries.clear()
        self.floating_texts.clear()
        self.visual_effects.clear()

    def reload_assets(self) -> None:
        self.assets.load()
        self.use_robot_pngs = self.assets.has_robot_assets()

    def reset_animation(self) -> None:
        self.robot_draw_positions.clear()
        self.robot_last_positions.clear()
        self.frame_count = 0

    def render(self, model, selected_robot=None) -> None:
        self.last_model = model
        self.last_selected_robot = selected_robot
        self.frame_count += 1
        self._configure_virtual_size()
        self._sync_animation_state(model)
        self.hitboxes.clear()
        self.shop_card_boxes.clear()
        self.roster_card_boxes.clear()
        self.item_card_boxes.clear()
        self.canvas.delete("all")

        self._draw_background()
        self._draw_header(model)
        self._draw_legend(8, 100, 132, 382)
        self._draw_map_panel(model, 148, 68)
        self._draw_mission_panel(model, 686, 70, 210, 402)
        self._draw_shop_panel(model, 906, 10, 452, 472)
        self._draw_selected_panel(model, selected_robot, 4, 485, 278, 260)
        self._draw_roster_panel(model, 294, 485, 286, 110)
        self._draw_item_panel(model, 294, 601, 286, 144)
        self._draw_simulation_panel(model, 592, 485, 374, 260)
        self._draw_results_panel(model, 978, 485, 380, 260)
        self._draw_andor_decision_overlay(model)

    def _draw_andor_decision_overlay(self, model) -> None:
        pending = getattr(model, "andor_pending_decision", None)
        if not pending:
            return
        robot = pending.get("robot") if isinstance(pending, dict) else None
        pos = pending.get("pos") if isinstance(pending, dict) else None
        label = getattr(robot, "label", "AND-OR Bot")
        pos_text = ui_pos(pos) if isinstance(pos, tuple) else "?"


        x, y, w, h = 362, 178, 640, 190
        self.canvas.create_rectangle(0, 0, self.virtual_w, self.virtual_h, fill="#020617", stipple="gray50", outline="")
        self._draw_panel(x, y, w, h, "AND-OR OUTCOME DECISION", "#f97316")
        self.canvas.create_text(
            x + 24,
            y + 42,
            anchor="nw",
            text=(
                f"{label} đang đứng trước sàn yếu {pos_text}.\n"
                "Bạn chọn outcome cho hành động bất định này:"
            ),
            fill=TEXT,
            font=("Segoe UI", 12, "bold"),
            width=w - 48,
        )
        self.canvas.create_text(
            x + 24,
            y + 92,
            anchor="nw",
            text="SAFE: robot đi tiếp đường chính màu vàng.    COLLAPSE: sàn sập, đường chính bị hủy và backup màu cyan được kích hoạt.",
            fill=MUTED,
            font=("Segoe UI", 8, "bold"),
            width=w - 48,
        )
        by = y + 132
        self._draw_button(x + 32, by, 270, 42, "AN TOÀN / ĐI PRIMARY", "andor_decision", "safe", accent=True)
        self._draw_button(x + w - 302, by, 270, 42, "CHO COLLAPSE / DÙNG BACKUP", "andor_decision", "collapse")

    def _draw_background(self) -> None:
        self.canvas.create_rectangle(0, 0, self.virtual_w, self.virtual_h, fill=BG, outline="")
        for x in range(0, int(self.virtual_w), 48):
            self.canvas.create_line(x, 0, x + 160, self.virtual_h, fill="#071722", width=1)
        self.canvas.create_rectangle(0, 0, self.virtual_w, self.virtual_h, outline="#16354a", width=2)

    def _draw_header(self, model) -> None:
        self.canvas.create_text(18, 10, anchor="nw", text="RESCUE ROBOT", fill="#f8fafc", font=("Segoe UI", 24, "bold"))
        self.canvas.create_text(20, 48, anchor="nw", text="ROBOT CỨU HỘ", fill=GOLD, font=("Segoe UI", 11, "bold"))
        chapter = f"CHƯƠNG {model.scenario_index + 1}\n{model.scenario_name.split(':', 1)[-1].strip().upper()}"
        self._draw_panel(280, 8, 195, 60, None, LINE)
        self.canvas.create_text(290, 17, anchor="nw", text=chapter, fill=TEXT, font=("Segoe UI", 10, "bold"), width=175)
        self._draw_stat_bar(912, 8, model)

    def _draw_stat_bar(self, right: int, y: int, model) -> None:
        remaining = max(0, model.mission_seconds - int(model.elapsed_seconds()))
        values = [
            ("NGÂN SÁCH", str(model.budget)),
            ("ĐÃ CỨU", f"{model.rescued_victims}/{model.victims_required}"),
            ("CÒN LẠI", str(max(0, len(model.victims) + len(model.hidden_victims)))),
            ("THỜI GIAN / LƯỢT", f"{remaining // 60:02d}:{remaining % 60:02d}"),
        ]
        w = 430
        self.canvas.create_rectangle(right - w, y, right, y + 84, fill=PANEL, outline="")
        for index, (label, value) in enumerate(values):
            x = right - w + index * (w / 4)
            self.canvas.create_line(x, y + 10, x, y + 74, fill="#132b3c")
            self.canvas.create_text(x + w / 8, y + 14, text=label, fill=MUTED, font=("Segoe UI", 8, "bold"))
            self.canvas.create_text(x + w / 8, y + 44, text=value, fill="#ffffff", font=("Segoe UI", 15, "bold"))
        self.canvas.create_text(right - w / 2, y + 66, text=f"Tick {model.tick_count}", fill="#6aa2c8", font=("Segoe UI", 7, "bold"))

    def _draw_panel(self, x: float, y: float, w: float, h: float, title: str | None = None, color: str = LINE) -> None:
        self.canvas.create_rectangle(x, y, x + w, y + h, fill=PANEL, outline=color, width=2)
        self.canvas.create_line(x + 12, y, x + w - 12, y, fill=LINE_BRIGHT, width=1)
        self.canvas.create_line(x, y + 12, x, y + h - 12, fill="#12344a", width=1)
        if title:
            font_size = 13
            if len(title) >= 12 or w < 170:
                font_size = 11
            if len(title) >= 16 or w < 150:
                font_size = 10
            self.canvas.create_text(
                x + 16,
                y + 10,
                anchor="nw",
                text=title,
                fill=TEXT,
                font=("Segoe UI", font_size, "bold"),
                width=max(40, int(w - 28)),
            )

    def _draw_button(self, x: float, y: float, w: float, h: float, text: str, action: str, payload: object = None, accent: bool = False) -> None:
        fill = "#b87505" if accent else PANEL_2
        outline = GOLD if accent else "#7dd3fc"
        label = str(text)
        text_w = max(16, int(w - 8))
        font_size = 10
        limit = max(4, int(text_w / 6.1))
        if h <= 26 or len(label) > limit:
            font_size = 8
        if len(label) > max(4, int(text_w / 5.2)):
            font_size = 7
        if len(label) > max(4, int(text_w / 4.6)):
            font_size = 6
        self.canvas.create_rectangle(x, y, x + w, y + h, fill=fill, outline=outline, width=2)
        self.canvas.create_text(
            x + w / 2,
            y + h / 2,
            text=label,
            fill="#fff7cc" if accent else TEXT,
            font=("Segoe UI", font_size, "bold"),
            width=text_w,
            justify="center",
        )
        self._add_hitbox((x, y, x + w, y + h), action, payload)

    def _wrap_lines(self, text: str, w: float, approx_char_px: float = 6.2, max_lines: int | None = None) -> list[str]:
        lines: list[str] = []
        wrap_width = max(12, int(w / max(1.0, approx_char_px)))
        for raw in str(text).splitlines():
            lines.extend(textwrap.wrap(raw, width=wrap_width) or [""])
        if max_lines is not None and len(lines) > max_lines:
            lines = lines[:max_lines]
            if lines:
                keep = max(0, len(lines[-1]) - 3)
                lines[-1] = lines[-1][:keep] + "..."
        return lines

    def _draw_wrapped(self, text: str, x: float, y: float, w: float, fill: str = TEXT, font=("Segoe UI", 9), line_h: int = 18, max_lines: int | None = None) -> int:
        lines = self._wrap_lines(text, w, approx_char_px=7.0, max_lines=max_lines)
        for idx, line in enumerate(lines):
            self.canvas.create_text(x, y + idx * line_h, anchor="nw", text=line, fill=fill, font=font, width=w)
        return len(lines) * line_h

    def _draw_check_row(self, x: float, y: float, w: float, label: str, progress: str, done: bool, max_h: float | None = None) -> int:
        color = GREEN if done else "#7aa2be"
        text_w = max(40, w - 92)
        progress_w = 46
        lines = self._wrap_lines(label, text_w, approx_char_px=6.1, max_lines=2)
        row_h = max(32, 12 + len(lines) * 12)
        if max_h is not None:
            row_h = int(min(row_h, max_h))
        self.canvas.create_rectangle(x, y, x + w, y + row_h, fill=PANEL_2, outline="#17364a")
        self.canvas.create_rectangle(x + 8, y + 7, x + 26, y + 25, fill=PANEL_3, outline=color, width=2)
        if done:
            self.canvas.create_text(x + 17, y + 16, text="V", fill=GREEN, font=("Segoe UI", 9, "bold"))
        for idx, line in enumerate(lines[:2]):
            self.canvas.create_text(x + 34, y + 6 + idx * 12, anchor="nw", text=line, fill=TEXT, font=("Segoe UI", 7, "bold"), width=text_w)
        self.canvas.create_text(x + w - 8, y + row_h / 2, anchor="e", text=progress, fill=color, font=("Segoe UI", 7, "bold"), width=progress_w)
        return row_h

    def _draw_meter(self, x: float, y: float, w: float, h: float, ratio: float, fill: str, text: str | None = None) -> None:
        self.canvas.create_rectangle(x, y, x + w, y + h, fill="#0a1620", outline="#244056")
        self.canvas.create_rectangle(x + 1, y + 1, x + 1 + max(0, (w - 2) * clamp(ratio, 0, 1)), y + h - 1, fill=fill, outline="")
        if text:
            self.canvas.create_text(x + w - 4, y + h / 2, anchor="e", text=text, fill="#f8fafc", font=("Segoe UI", 7, "bold"))

    def _event_style(self, event_type: str) -> tuple[str, str]:
        mapping = {
            "RESCUE": ("RESCUE!", "#7ddf64"),
            "REPLAN": ("REPLAN +1", "#22d3ee"),
            "DAMAGE": ("DAMAGE", "#fb923c"),
            "BROKEN": ("BROKEN", "#ef4444"),
            "BLOCKED": ("BLOCKED", "#f87171"),
            "DEPLOY": ("DEPLOY", "#60a5fa"),
            "ITEM": ("ITEM", "#facc15"),
            "CONSTRAINT": ("CSP", "#c084fc"),
            "DETECT": ("VICTIM!", "#fde047"),
            "AI": ("AI", "#fb7185"),
            "RESULT": ("RESULT", "#f8fafc"),
            "BUY": ("BUY", "#f5b942"),
            "RECALL": ("RECALL", "#93c5fd"),
            "INFO": ("INFO", "#91a9ba"),
        }
        return mapping.get(event_type, ("INFO", "#91a9ba"))

    def _draw_legend(self, x: int, y: int, w: int, h: int) -> None:
        self._draw_panel(x, y, w, h, "CHÚ THÍCH")
        entries = [
            ("R", "ROBOT", "#38bdf8", "Triển khai", None),
            ("SOS", "NẠN NHÂN", GREEN, "Mục tiêu", ("frame", "character.victim.idle")),
            ("H", "TRẠM", "#22c55e", "Căn cứ", ("variant", "terrain.base")),
            ("#", "VẬT CẢN", "#94a3b8", "Chặn đường", ("variant", "terrain.wall")),
            ("r/R", "ĐỔ NÁT", "#b9a88c", "r:C3G1 R:C6G2", ("variant", "terrain.rubble")),
            ("F", "LỬA", "#fb923c", "C6 G9", ("frame", "hazard.fire")),
            ("W", "NƯỚC", "#38bdf8", "C5 G1", ("frame", "hazard.water")),
            ("E", "ĐIỆN", "#facc15", "C4 G7", ("frame", "hazard.electric")),
            ("S", "KHÓI", "#a78bfa", "C4 G4", ("frame", "hazard.smoke")),
            ("x", "SÀN YẾU", "#c084fc", "C3 G2", ("variant", "terrain.weak_floor")),
        ]
        yy = y + 40
        for symbol, label, color, note, asset in entries:
            self.canvas.create_rectangle(x + 10, yy, x + w - 10, yy + 30, fill=PANEL_2, outline="#12344a")

            img = None
            if asset:
                atype, akey = asset
                if atype == "variant":
                    img = self.assets.image_variant(akey, 0)
                elif atype == "frame":
                    img = self.assets.get_frame(akey, self.frame_count, speed=8)

            if img:
                self.canvas.create_image(x + 27, yy + 15, image=img)
                self.canvas.create_rectangle(x + 13, yy + 1, x + 41, yy + 29, outline=color, width=1)
            else:
                self.canvas.create_rectangle(x + 14, yy + 4, x + 40, yy + 26, fill=PANEL_3, outline=color, width=2)
                self.canvas.create_text(x + 27, yy + 15, text=symbol, fill=color, font=("Segoe UI", 7, "bold"))

            self.canvas.create_text(x + 48, yy + 4, anchor="nw", text=label, fill=TEXT, font=("Segoe UI", 8, "bold"), width=58)
            self.canvas.create_text(x + 48, yy + 17, anchor="nw", text=note, fill=MUTED, font=("Segoe UI", 6, "bold"), width=58)
            yy += 34

    def _draw_map_panel(self, model, x: int, y: int) -> None:
        label_w = 24
        label_h = 24
        self.map_grid_x = x + label_w
        self.map_grid_y = y + label_h
        self.map_w = COLS * CELL
        self.map_h = ROWS * CELL
        self._draw_panel(x, y, self.map_w + label_w + 8, self.map_h + label_h + 8, None)
        for col in range(COLS):
            label = str(col + 1)
            self.canvas.create_text(self.map_grid_x + col * CELL + CELL / 2, y + 13, text=label, fill=TEXT, font=("Segoe UI", 9, "bold"))
        for row in range(ROWS):
            self.canvas.create_text(x + 13, self.map_grid_y + row * CELL + CELL / 2, text=str(row + 1), fill=TEXT, font=("Segoe UI", 9, "bold"))
        for yy in range(ROWS):
            for xx in range(COLS):
                self._draw_cell(model, xx, yy)
        self._draw_search_overlay(model)
        self._draw_paths(model)
        self._draw_hover_preview(model)
        self._draw_victims(model)
        self._draw_visual_effects()
        self._draw_adversary_bot(model)
        self._draw_robots(model, self.last_selected_robot)
        self._draw_floating_texts()
        self.canvas.create_rectangle(self.map_grid_x, self.map_grid_y, self.map_grid_x + self.map_w, self.map_grid_y + self.map_h, outline="#335b72", width=2)
        self._draw_level12_flow_banner(model)

    def _draw_level12_flow_banner(self, model) -> None:
        pause = getattr(model, "level12_flow_pause", None)
        if not pause:
            return
        phase = pause.get("phase", "")
        titles = {
            "path_ready": "BƯỚC 1: ROBOT ĐÃ LẬP ĐƯỜNG",
            "boss_locked": "BƯỚC 2: BOSS ĐÃ KHÓA Ô TẤN CÔNG",
            "boss_struck": "BƯỚC 3: BOSS ĐÃ BẮN - ROBOT SẮP REPLAN",
        }
        title = titles.get(phase, "MÀN 12 ĐANG TẠM DỪNG")
        target = pause.get("target")
        robot = pause.get("robot")
        robot_text = getattr(robot, "label", "Robot") if robot else "Robot"
        if phase == "path_ready":
            body = f"{robot_text} đã có đường đi. Bấm TIẾP TỤC để Factory Saboteur đọc route."
        elif phase == "boss_locked":
            probs = pause.get("probabilities") or getattr(model, "adversary_probabilities", {}) or {}
            plan = list(getattr(model, "adversary_plan", []) or [])[:3]
            p_text = ", ".join(f"{ui_pos(pos)}: {int(round(float(probs.get(pos, 0)) * 100))}%" for pos in plan)
            comp = pause.get("comparison") or getattr(model, "level12_last_path_comparison", None) or {}
            if getattr(robot, "spec", {}).get("algorithm") == "Expectimax" and comp:
                body = (
                    f"Boss tạo P% động: {p_text}. Expectimax so cả đường: "
                    f"hiện tại={comp.get('current_total')} (đi={comp.get('current_move')}, kỳ vọng={comp.get('current_expected')}) "
                    f"vs đường né={comp.get('alt_total')}. CAST đang chờ; bấm TIẾP TỤC để boss bắn 1 ô theo P%."
                )
            else:
                worst = pause.get("worst_cell") or getattr(model, "adversary_worst_cell", None)
                body = f"Boss tạo P% động: {p_text}. Minimax nhìn WORST={worst}; CAST đang chờ. Bấm TIẾP TỤC để boss bắn 1 ô theo P%."
        elif phase == "boss_struck":
            body = f"Ô {ui_pos(target)} đã trở thành vùng nguy hiểm. Bấm TIẾP TỤC để robot lập đường khác."
        else:
            body = str(getattr(model, "message", "Bấm TIẾP TỤC."))
        x = self.map_grid_x + 18
        y = self.map_grid_y + self.map_h - 82
        w = self.map_w - 36
        h = 66
        self.canvas.create_rectangle(x, y, x + w, y + h, fill="#06111b", outline="#facc15", width=2)
        self.canvas.create_text(x + 14, y + 10, anchor="nw", text=title, fill="#fde68a", font=("Segoe UI", 10, "bold"), width=w - 28)
        self.canvas.create_text(x + 14, y + 33, anchor="nw", text=body, fill="#e2e8f0", font=("Segoe UI", 8, "bold"), width=w - 28)

    def _draw_mission_panel(self, model, x: int, y: int, w: int, h: int) -> None:

        gap = 6
        third_w = (w - 2 * gap) / 3
        toggle_label = "TIẾP TỤC" if getattr(model, "level12_flow_pause", None) else ("TẠM DỪNG" if getattr(model, "running", False) else "BẮT ĐẦU")
        self._draw_button(x, y, third_w, 36, toggle_label, "toggle", accent=True)
        self._draw_button(x + third_w + gap, y, third_w, 36, "CHƠI LẠI", "replay")
        self._draw_button(x + 2 * (third_w + gap), y, third_w, 36, "RESET MỚI", "reset")

        panel_y = y + 48
        panel_h = h - 48
        self._draw_panel(x, panel_y, w, panel_h, "MỤC TIÊU")
        self.canvas.create_window(x + w / 2, panel_y + 46, window=self.chapter_combo, width=w - 24, height=24)


        content_x = x + 10
        content_y = panel_y + 74
        content_w = w - 30
        content_h = panel_h - 86
        bottom = content_y + content_h

        checklist = model.mission_checklist()
        rows: list[dict] = []
        total_h = 0

        for item in checklist:
            label = str(item["label"])
            progress = str(item["progress"])
            done = bool(item["done"])
            text_w = max(40, content_w - 82)
            lines = self._wrap_lines(label, text_w, approx_char_px=6.1, max_lines=2)
            row_h = max(32, 12 + len(lines) * 12)
            rows.append({"kind": "check", "label": label, "progress": progress, "done": done, "h": row_h})
            total_h += row_h + 6

        if getattr(model, "is_csp", lambda: False)():
            method = getattr(model, "selected_csp_assignment_method", lambda: "CSP")()
            done = bool(getattr(model, "csp_team_assignment_done", False))
            rows.append({"kind": "method_title", "method": method, "h": 18})
            total_h += 18
            rows.append({"kind": "method_buttons", "method": method, "done": done, "h": 26})
            total_h += 32


        max_offset = max(0, int(total_h - content_h))
        offset = int(getattr(self, "panel_scroll_offsets", {}).get("mission", 0))
        offset = max(0, min(offset, max_offset))
        self.panel_scroll_offsets["mission"] = offset


        yy = content_y - offset
        for row in rows:
            row_h = int(row["h"])
            if yy >= content_y and yy + row_h <= bottom:
                if row["kind"] == "check":
                    self._draw_check_row(content_x, yy, content_w, row["label"], row["progress"], row["done"])
                elif row["kind"] == "method_title":
                    method = str(row.get("method", "CSP"))
                    self.canvas.create_text(content_x + 2, yy + 2, anchor="nw", text=f"PHƯƠNG THỨC: {method}", fill=MUTED, font=("Segoe UI", 7, "bold"), width=content_w)
                elif row["kind"] == "method_buttons":
                    done = bool(row["done"])
                    label = "ĐỔI PP" if not done else "ĐÃ ÁP DỤNG"
                    half = (content_w - 6) / 2
                    self._draw_button(content_x, yy, half, 24, label, "csp_method", 1, accent=not done)
                    apply_label = "ÁP DỤNG" if not done else "ĐANG CHẠY"
                    self._draw_button(content_x + half + 6, yy, half, 24, apply_label, "csp_apply", accent=not done)
            yy += row_h + 6


        self.canvas.create_rectangle(x + 4, panel_y + 58, x + w - 4, content_y - 1, fill=PANEL, outline="")
        self.canvas.create_rectangle(x + 4, bottom + 1, x + w - 4, panel_y + panel_h - 4, fill=PANEL, outline="")
        self.canvas.create_window(x + w / 2, panel_y + 46, window=self.chapter_combo, width=w - 24, height=24)
        self.canvas.create_line(x + 12, content_y - 4, x + w - 12, content_y - 4, fill="#17364a")

        self._draw_scrollbar(x + w - 14, content_y, content_h, total_h, content_h, offset, "mission")

    def _draw_shop_panel(self, model, x: int, y: int, w: int, h: int) -> None:
        self._draw_panel(x, y, w, h, "CỬA HÀNG ROBOT")
        self.canvas.create_oval(x + w - 118, y + 12, x + w - 100, y + 30, fill="#7c4a03", outline=GOLD)
        self.canvas.create_text(x + w - 18, y + 12, anchor="ne", text=str(model.budget), fill="#fff7cc", font=("Segoe UI", 13, "bold"))
        grouped: dict[str, list[int]] = {}
        for index, spec in enumerate(ROBOTS):
            grouped.setdefault(str(spec["group"]), []).append(index)
        tabs = [
            ("Uninformed", "UNINF"),
            ("Informed", "Info"),
            ("CSP", "CSP"),
            ("Local", "Local"),
            ("Adversarial", "Enemy"),
            ("Complex", "Complex"),
        ]
        tab_x = x + 14
        tab_y = y + 40
        for group, label in tabs:
            selected = self.shop_filter_group == group
            color = GROUP_COLORS.get(group, LINE_BRIGHT)
            width_map = {"UNINF": 58, "Info": 46, "CSP": 42, "Local": 48, "Enemy": 54, "Complex": 68}
            width = width_map.get(label, 50)
            self.canvas.create_rectangle(tab_x, tab_y, tab_x + width, tab_y + 24, fill="#102536" if selected else PANEL_3, outline=color, width=2 if selected else 1)
            self.canvas.create_text(tab_x + width / 2, tab_y + 12, text=label, fill=TEXT if selected else "#b9d8ee", font=("Segoe UI", 7, "bold"))
            self._add_hitbox((tab_x, tab_y, tab_x + width, tab_y + 24), "shop_group", group)
            tab_x += width + 6
        indices = grouped.get(self.shop_filter_group, [])
        yy = y + 74
        card_h = 78
        for index in indices[:4]:
            spec = ROBOTS[index]
            selected = index == self.selected_shop_robot_index
            unlocked = model.robot_spec_allowed(spec)
            color = GROUP_COLORS.get(str(spec["group"]), LINE_BRIGHT)
            fill = "#102536" if selected else "#0b1b29" if unlocked else "#08121a"
            outline = GOLD if selected else color
            self.canvas.create_rectangle(x + 16, yy, x + w - 16, yy + card_h, fill=fill, outline=outline, width=2 if selected else 1)
            self._add_hitbox((x + 16, yy, x + w - 16, yy + card_h), "shop", index)
            self._draw_robot_card_icon(self.canvas, spec, x + 56, yy + card_h / 2, 18)
            self.canvas.create_text(x + 98, yy + 12, anchor="nw", text=str(spec["name"]).upper(), fill=TEXT if unlocked else "#607285", font=("Segoe UI", 10, "bold"))
            tag = str(spec["group"]).replace(" Search", "")
            self.canvas.create_rectangle(x + 98, yy + 36, x + 156, yy + 54, fill="#173246", outline=color)
            self.canvas.create_text(x + 127, yy + 45, text=tag, fill=color, font=("Segoe UI", 7, "bold"))
            self.canvas.create_text(x + 164, yy + 45, anchor="w", text=robot_algorithm_label(spec, compact=True), fill="#b7d7ef" if unlocked else "#536574", font=("Segoe UI", 8, "bold"))
            self._draw_meter(x + 98, yy + 58, 82, 6, min(1.0, float(spec["speed"]) / 1.8), "#38bdf8")
            self._draw_meter(x + 188, yy + 58, 82, 6, min(1.0, float(spec["battery"]) / 150), "#60a5fa")
            self.canvas.create_rectangle(x + w - 74, yy + 24, x + w - 20, yy + 54, fill="#1d2307", outline=GOLD if unlocked else "#66512c")
            self.canvas.create_text(x + w - 47, yy + 39, text=str(spec["cost"]) if unlocked else "LOCK", fill="#fde68a" if unlocked else "#94a3b8", font=("Segoe UI", 8, "bold"))
            yy += card_h + 10
        self._draw_button(x + 16, y + h - 44, w - 32, 30, "BẢNG PHÂN TÍCH THUẬT TOÁN", "analysis")

    def _draw_selected_panel(self, model, selected_robot, x: int, y: int, w: int, h: int) -> None:
        spec = selected_robot.spec if selected_robot else ROBOTS[self.selected_shop_index()]
        self._draw_panel(x, y, w, h, "ROBOT ĐANG CHỌN", GROUP_COLORS.get(spec["group"], LINE))

        group_color = GROUP_COLORS.get(spec["group"], LINE)
        name = str(spec["name"]).upper()
        algo_text = robot_algorithm_label(spec, compact=True)


        self.canvas.create_text(
            x + 18,
            y + 34,
            anchor="nw",
            text=name,
            fill=TEXT,
            font=("Segoe UI", 8, "bold"),
            width=w - 36,
        )


        tag_y = y + 58
        self.canvas.create_rectangle(x + 18, tag_y, x + 82, tag_y + 18, fill="#173246", outline=group_color)
        self.canvas.create_text(x + 50, tag_y + 9, text=str(spec["group"])[:10], fill=group_color, font=("Segoe UI", 6, "bold"))
        self.canvas.create_rectangle(x + 90, tag_y, x + w - 18, tag_y + 18, fill=PANEL_3, outline="#17364a")
        self.canvas.create_text(x + 96, tag_y + 3, anchor="nw", text=algo_text, fill="#bfe7ff", font=("Segoe UI", 7, "bold"), width=w - 120)


        self._draw_robot_card_icon(self.canvas, spec, x + 44, y + 108, 22)

        hp_value = selected_robot.hp if selected_robot else spec["hp"]
        pin_value = selected_robot.battery if selected_robot else spec["battery"]
        memory_cap = selected_robot.memory_capacity if selected_robot else int(spec.get("memory", DEFAULT_MEMORY_CAPACITY))
        memory_value = selected_robot.memory_current if selected_robot else 0
        memory_peak = selected_robot.memory_peak if selected_robot else 0


        label_x = x + 84
        meter_x = x + 124
        meter_w = max(90, w - 142)
        meter_y = y + 86
        line_gap = 22

        self.canvas.create_text(label_x, meter_y, anchor="nw", text="HP", fill=MUTED, font=("Segoe UI", 7, "bold"))
        self._draw_meter(meter_x, meter_y + 3, meter_w, 9, clamp(hp_value / max(1, int(spec["hp"])), 0, 1), "#0ea5e9", f"{int(hp_value)}/{spec['hp']}")

        self.canvas.create_text(label_x, meter_y + line_gap, anchor="nw", text="PIN", fill=MUTED, font=("Segoe UI", 7, "bold"))
        self._draw_meter(meter_x, meter_y + line_gap + 3, meter_w, 9, clamp(pin_value / max(1, int(spec["battery"])), 0, 1), GOLD, f"{int(pin_value)}/{spec['battery']}")

        self.canvas.create_text(label_x, meter_y + line_gap * 2, anchor="nw", text="RAM", fill=MUTED, font=("Segoe UI", 7, "bold"))
        ram_ratio = clamp(memory_value / max(1, memory_cap), 0, 1)
        ram_fill = "#ef4444" if selected_robot and memory_value > memory_cap else "#a78bfa"
        self._draw_meter(meter_x, meter_y + line_gap * 2 + 3, meter_w, 9, ram_ratio, ram_fill, f"{int(memory_value)}|peak {int(memory_peak)}/{memory_cap}")

        target_text = "-"
        cost_text = "-"
        cycles_text = "-"
        if selected_robot:
            target_text = ui_pos(selected_robot.target) if selected_robot.target else "chờ lệnh"
            cost_text = str(selected_robot.expanded)
            cycles_text = str(selected_robot.search_cycles)


        info_y = y + 150
        col_gap = 6
        col_w = (w - 36 - col_gap * 2) / 3
        info_items = [
            ("Mục tiêu", target_text),
            ("Mở rộng", cost_text),
            ("CPU cycles", cycles_text),
        ]
        for idx, (title, value) in enumerate(info_items):
            xx = x + 18 + idx * (col_w + col_gap)
            self.canvas.create_text(xx, info_y, anchor="nw", text=title, fill="#bfe7ff", font=("Segoe UI", 6, "bold"), width=col_w)
            self.canvas.create_text(xx, info_y + 14, anchor="nw", text=str(value), fill=TEXT, font=("Segoe UI", 6, "bold"), width=col_w)

        detail = str(spec["role"])
        if selected_robot and selected_robot.last_search_note:
            detail = selected_robot.last_search_note

        self._draw_wrapped(detail, x + 18, y + 182, w - 36, MUTED, ("Segoe UI", 6, "bold"), 10, 2)


        buy_y = y + h - 58
        self._draw_button(x + 16, buy_y, w - 32, 20, "MUA ROBOT", "buy_robot", accent=True)

        btn_y = y + h - 32
        btn_gap = 6
        btn_w = (w - 32 - btn_gap * 2) / 3
        self._draw_button(x + 16, btn_y, btn_w, 22, "TRIỂN KHAI", "deploy")
        self._draw_button(x + 16 + btn_w + btn_gap, btn_y, btn_w, 22, "THU HỒI", "recall")
        self._draw_button(x + 16 + (btn_w + btn_gap) * 2, btn_y, btn_w, 22, "ĐỔI MỤC TIÊU", "retarget")


    def _draw_roster_panel(self, model, x: int, y: int, w: int, h: int) -> None:
        self._draw_panel(x, y, w, h, "ĐỘI HÌNH ROBOT")
        self.canvas.create_text(x + w - 18, y + 18, anchor="ne", text=f"{len(model.robots)}/4", fill=TEXT, font=("Segoe UI", 11, "bold"))
        yy = y + 32
        card_w = 84
        gap = 10
        for index, robot in enumerate(model.robots[:3]):
            selected = index == self.selected_roster_robot_index
            fill = "#123044" if selected else PANEL_2
            outline = GOLD if selected else LINE
            xx = x + 18 + index * (card_w + gap)
            self.canvas.create_rectangle(xx, yy, xx + card_w, yy + 44, fill=fill, outline=outline, width=2 if selected else 1)
            self._draw_robot_card_icon(self.canvas, robot.spec, xx + 22, yy + 25, 12)
            self.canvas.create_text(xx + 48, yy + 6, anchor="nw", text=f"#{robot.rid}", fill=TEXT, font=("Segoe UI", 7, "bold"))
            self.canvas.create_text(xx + 48, yy + 18, anchor="nw", text=robot_algorithm_label(robot.spec, compact=True), fill=robot.spec["color"], font=("Segoe UI", 6, "bold"), width=32)
            state = "HOẠT ĐỘNG" if robot in model.active else "SẴN SÀNG" if robot in model.inventory else "XONG"
            self.canvas.create_text(xx + 48, yy + 31, anchor="nw", text=state, fill=MUTED, font=("Segoe UI", 6, "bold"))
            self._add_hitbox((xx, yy, xx + card_w, yy + 44), "roster", index)
            self.roster_card_boxes.append((xx, yy, xx + card_w, yy + 44, index))
        if not self.roster_rows:
            self.canvas.create_text(
                x + w / 2,
                y + 58,
                text="Chưa có robot",
                fill=MUTED,
                font=("Segoe UI", 9, "bold"),
            )
        by = y + h - 24
        self._draw_button(x + 92, by, 102, 18, "BẮT ĐẦU SÓNG", "wave", accent=True)

    def _draw_item_panel(self, model, x: int, y: int, w: int, h: int) -> None:
        self._draw_panel(x, y, w, h, "VẬT PHẨM")
        names = list(ITEMS)
        card_w = 62
        xx = x + 16
        yy = y + 32
        card_h = 36

        icon_map = {
            "Pin dự phòng": "pin",
            "Bộ sửa chữa": "repair",
            "Máy quét khu vực": "scan",
            "Cầu tạm": "beacon",
            "Bình dập lửa": "extinguisher",
            "Bộ lọc khói": "shield",
            "Bộ tăng tốc": "medkit",
        }

        for index, name in enumerate(names):
            if index == 4:
                xx = x + 16
                yy += 42
            selected = name == self.item_name.get()
            item = ITEMS[name]
            fill = "#132f3f" if selected else PANEL_2
            outline = GOLD if selected else LINE
            self.canvas.create_rectangle(xx, yy, xx + card_w, yy + card_h, fill=fill, outline=outline, width=2 if selected else 1)

            icon_key = icon_map.get(name)
            img = self.assets.images.get(icon_key) if icon_key else None
            if not img and name == "Cầu tạm":
                img = self.assets.images.get("repair")
            if not img and name == "Bộ sửa chữa":
                img = self.assets.images.get("medkit")

            if img:
                self.canvas.create_image(xx + 18, yy + 18, image=img)

                self.canvas.create_text(xx + 34, yy + 4, anchor="nw", text=self._short_item_name(name)[:4], fill=MUTED, font=("Segoe UI", 6, "bold"))
            else:
                self.canvas.create_text(xx + 7, yy + 5, anchor="nw", text=self._short_item_name(name), fill=TEXT, font=("Segoe UI", 7, "bold"), width=card_w - 14)

            self.canvas.create_text(xx + card_w - 5, yy + 22, anchor="ne", text=str(item["cost"]), fill="#fde68a", font=("Segoe UI", 7, "bold"))
            self._add_hitbox((xx, yy, xx + card_w, yy + card_h), "item", name)
            self.item_card_boxes.append((xx, yy, xx + card_w, yy + card_h, name))
            xx += card_w + 6

        current_item = ITEMS[self.item_name.get()]
        help_text = f"{self.item_name.get()} (Giá {current_item['cost']})"
        self._draw_wrapped(help_text, x + 16, y + h - 24, w - 148, MUTED, ("Segoe UI", 7, "bold"), 11, 1)
        self._draw_button(x + w - 140, y + h - 28, 124, 20, "DÙNG VẬT PHẨM", "use_item")

    def _short_item_name(self, name: str) -> str:
        mapping = {
            "Pin dự phòng": "PIN",
            "Bộ sửa chữa": "SỬA CHỮA",
            "Máy quét khu vực": "QUÉT",
            "Cầu tạm": "CẦU TẠM",
            "Bình dập lửa": "DẬP LỬA",
            "Bộ lọc khói": "LỌC KHÓI",
            "Bộ tăng tốc": "TĂNG TỐC",
        }
        return mapping.get(name, name.upper())

    def _draw_simulation_panel(self, model, x: int, y: int, w: int, h: int) -> None:
        self._draw_panel(x, y, w, h, "CHẾ ĐỘ CÔNG CỤ")
        button_specs = [
            ("CHỌN", "mode", "select", self.mode == "select"),
            ("NGUY HIỂM", "mode", "danger", self.mode == "danger"),
            ("ƯU TIÊN", "mode", "priority", self.mode == "priority"),
            ("VẬT PHẨM", "use_item", None, self.mode.startswith("item:")),
            ("GIẢI THÍCH", "mode", "explain", self.mode == "explain"),
        ]
        positions = [
            (x + 16, y + 28, 86),
            (x + 108, y + 28, 88),
            (x + 202, y + 28, 82),
            (x + 16, y + 58, 120),
            (x + 142, y + 58, 142),
        ]
        for (label, action, payload, active), (bx, by, bw) in zip(button_specs, positions):
            self._draw_button(bx, by, bw, 24, label, action, payload, accent=active)
        speed_label = "NODE " + (model.search_visual_speed_label() if hasattr(model, "search_visual_speed_label") else "x1")
        self.canvas.create_text(
            x + 16,
            y + 88,
            anchor="nw",
            text="Tốc độ mở rộng node",
            fill=MUTED,
            font=("Segoe UI", 7, "bold"),
        )
        self._draw_button(x + 178, y + 84, 42, 22, "−", "node_speed", -1)
        self._draw_button(x + 224, y + 84, 82, 22, speed_label, "node_speed", 0, accent=True)
        self._draw_button(x + 310, y + 84, 42, 22, "+", "node_speed", 1)

        inner_x = x + 16
        inner_y = y + 114
        inner_w = w - 32
        inner_h = h - 148
        scale = min(inner_w / COLS, inner_h / ROWS)
        map_w = scale * COLS
        map_h = scale * ROWS
        self.canvas.create_rectangle(inner_x, inner_y, inner_x + map_w, inner_y + map_h, fill=PANEL_3, outline=LINE)
        for yy in range(ROWS):
            for xx in range(COLS):
                pos = (xx, yy)
                px = inner_x + xx * scale
                py = inner_y + yy * scale
                if pos not in model.revealed:
                    fill = "#0f172a"
                    outline = "#1e293b"
                else:
                    fill, outline = self._tile_colors(model.map[yy][xx], TILES.get(model.map[yy][xx], TILES["."]))
                self.canvas.create_rectangle(px, py, px + scale, py + scale, fill=fill, outline=outline)
        for robot in model.active:
            events = getattr(robot, "search_events", []) or []
            if events:
                limit = max(0, min(len(events), int(getattr(robot, "search_index", len(events)))))
                trace = [evt.get("pos") for evt in events[:limit] if isinstance(evt.get("pos"), tuple)]
            else:
                trace = getattr(robot, "search_trace", []) or []
                limit = max(0, min(len(trace), int(getattr(robot, "search_index", len(trace)))))
                trace = trace[:limit]
            for px0, py0 in list(dict.fromkeys(trace))[-80:]:
                px = inner_x + px0 * scale
                py = inner_y + py0 * scale
                self.canvas.create_rectangle(px + 1, py + 1, px + scale - 1, py + scale - 1, outline="#38bdf8")
        for vx, vy in model.victims:
            if (vx, vy) in model.revealed:
                cx = inner_x + vx * scale + scale / 2
                cy = inner_y + vy * scale + scale / 2
                self.canvas.create_rectangle(cx - 5, cy - 5, cx + 5, cy + 5, fill=GREEN, outline="#bbf7d0")
        for robot in model.active:
            points = [(inner_x + px * scale + scale / 2, inner_y + py * scale + scale / 2) for px, py in robot.path[:18]]
            if len(points) > 1:
                flat = [coord for point in points for coord in point]
                self.canvas.create_line(*flat, fill=self._robot_route_color(robot), width=3, dash=(7, 4), smooth=True)
            cx = inner_x + robot.x * scale + scale / 2
            cy = inner_y + robot.y * scale + scale / 2
            self.canvas.create_rectangle(cx - 9, cy - 9, cx + 9, cy + 9, fill="#06111b", outline=self._robot_route_color(robot), width=3)
            self.canvas.create_text(cx, cy, text=robot_algorithm_label(robot.spec, compact=True)[:1], fill=TEXT, font=("Segoe UI", 8, "bold"))
        if not model.active:
            self.canvas.create_text(
                inner_x + map_w / 2,
                inner_y + map_h / 2,
                text="Chưa có robot",
                fill=MUTED,
                font=("Segoe UI", 9, "bold"),
            )

        by = y + h - 28
        self._draw_button(x + 18, by, 38, 18, "II", "toggle")
        self._draw_button(x + 64, by, 42, 18, "BẢN ĐỒ", "mode", "select")
        self.canvas.create_rectangle(x + 114, by, x + 176, by + 18, fill=PANEL_3, outline=LINE)
        self.canvas.create_text(x + 145, by + 9, text=speed_label, fill=TEXT, font=("Segoe UI", 8, "bold"))
        legend_x = x + 188
        for robot in model.robots[:3]:
            self.canvas.create_rectangle(legend_x, by + 4, legend_x + 10, by + 14, fill=self._robot_route_color(robot), outline="")
            self.canvas.create_text(legend_x + 14, by + 3, anchor="nw", text=robot_algorithm_label(robot.spec, compact=True)[:4], fill=MUTED, font=("Segoe UI", 7, "bold"))
            legend_x += 48

    def _draw_results_panel(self, model, x: int, y: int, w: int, h: int) -> None:
        csp_rows = list(getattr(model, "csp_plan_table", []) or []) if getattr(model, "is_csp", lambda: False)() else []
        if csp_rows:
            self._draw_panel(x, y, w, h, "BẢNG KẾ HOẠCH CSP")
            method = getattr(model, "selected_csp_assignment_method", lambda: "CSP")()
            self.canvas.create_rectangle(x + w - 150, y + 14, x + w - 18, y + 32, fill=PANEL_3, outline=LINE)
            self.canvas.create_text(x + w - 84, y + 23, text=f"PP: {method}", fill=GOLD, font=("Segoe UI", 7, "bold"))
            yy = y + 40
            headers = [("STT", 18), ("ROBOT", 48), ("NẠN NHÂN", 112), ("A*COST", 246), ("PIN", 296), ("ĐI/VỀ", 338)]
            self.canvas.create_rectangle(x + 12, yy, x + w - 12, yy + 22, fill="#0b2233", outline="#17364a")
            for title, ox in headers:
                self.canvas.create_text(x + ox, yy + 6, anchor="nw", text=title, fill=MUTED, font=("Segoe UI", 7, "bold"))
            yy += 26
            for row in csp_rows[:6]:
                robot = row.get("robot")
                target = row.get("target")
                rid = getattr(robot, "rid", "?")
                task = str(row.get("task_text", target))
                state = "xong" if target not in model.victims and target not in model.hidden_victims else "chờ/chạy"
                self.canvas.create_rectangle(x + 12, yy, x + w - 12, yy + 26, fill=PANEL_2, outline="#17364a")
                self.canvas.create_text(x + 18, yy + 6, anchor="nw", text=str(row.get("global_order", "-")), fill=TEXT, font=("Consolas", 7, "bold"))
                self.canvas.create_text(x + 48, yy + 6, anchor="nw", text=f"#{rid}.{row.get('sequence', '-')}", fill=getattr(robot, "spec", {}).get("color", TEXT) if robot else TEXT, font=("Segoe UI", 7, "bold"))
                self.canvas.create_text(x + 112, yy + 6, anchor="nw", text=task, fill=TEXT, font=("Segoe UI", 7, "bold"), width=136)
                self.canvas.create_text(x + 246, yy + 6, anchor="nw", text=f"{float(row.get('astar_cost', row.get('cost', 0.0))):.1f}", fill="#bfe7ff", font=("Consolas", 7, "bold"))
                pin_need = int(row.get('battery_need', 0) or 0)
                pin_left = int(row.get('battery_left_after', row.get('battery_left', 0)) or 0)
                self.canvas.create_text(x + 296, yy + 6, anchor="nw", text=f"-{pin_need}/{pin_left}", fill="#fef08a" if pin_left >= int(row.get('battery_reserve', 0) or 0) else "#fb7185", font=("Consolas", 7, "bold"))
                self.canvas.create_text(x + 338, yy + 6, anchor="nw", text=f"{row.get('steps_to', 0)}/{row.get('steps_home', 0)} {state}", fill=GOLD if state == "chờ/chạy" else "#86efac", font=("Segoe UI", 7, "bold"), width=60)
                yy += 30
            self.canvas.create_text(x + 14, y + h - 26, anchor="nw", text="Luồng: chọn PP → ÁP DỤNG → A* tính cost+pin cho bảng → A* thực hiện.", fill=MUTED, font=("Segoe UI", 7, "bold"), width=w - 28)
            return

        self._draw_panel(x, y, w, h, "NHẬT KÝ SỰ KIỆN")
        self.canvas.create_rectangle(x + w - 114, y + 14, x + w - 18, y + 32, fill=PANEL_3, outline=LINE)
        self.canvas.create_text(x + w - 66, y + 23, text="TẤT CẢ", fill=MUTED, font=("Segoe UI", 7, "bold"))
        rows = list(reversed(self.event_entries[-10:])) if self.event_entries else []
        yy = y + 40
        bottom = y + h - 12
        if not rows:
            self.canvas.create_text(x + w / 2, y + 96, text="Chưa có sự kiện", fill=MUTED, font=("Segoe UI", 9, "bold"))
            return

        shown = 0
        for entry in rows:
            event_type = str(entry.get("type", "INFO"))
            label, color = self._event_style(event_type)
            body_w = max(80, w - 146)
            body_lines = self._wrap_lines(str(entry.get("text", "")), body_w, approx_char_px=5.8, max_lines=3)
            row_h = max(30, 12 + len(body_lines) * 12)
            if yy + row_h > bottom:
                hidden = len(rows) - shown
                if hidden > 0 and yy + 22 <= bottom:
                    self.canvas.create_rectangle(x + 12, yy, x + w - 12, yy + 22, fill=PANEL_2, outline="#17364a")
                    self.canvas.create_text(x + w / 2, yy + 11, text=f"+ {hidden} sự kiện cũ hơn", fill=MUTED, font=("Segoe UI", 7, "bold"))
                break
            self.canvas.create_rectangle(x + 12, yy, x + w - 12, yy + row_h, fill=PANEL_2, outline="#17364a")
            self.canvas.create_text(x + 18, yy + 7, anchor="nw", text=str(entry.get("time", "00:00")), fill="#8fb8d6", font=("Consolas", 7, "bold"))
            self.canvas.create_text(x + 62, yy + 7, anchor="nw", text=label, fill=color, font=("Segoe UI", 7, "bold"), width=58)
            for idx, line in enumerate(body_lines):
                self.canvas.create_text(x + 126, yy + 6 + idx * 12, anchor="nw", text=line, fill=TEXT, font=("Segoe UI", 7, "bold"), width=body_w)
            yy += row_h + 5
            shown += 1

    def _draw_mini_bars(self, model, x: int, y: int, w: int, h: int) -> None:
        robots = model.robots[:4]
        if not robots:
            return
        max_expanded = max(1, max(robot.expanded for robot in robots))
        max_cycles = max(1, max(getattr(robot, "search_cycles", 0) for robot in robots))
        bar_w = max(10, (w - 22) / max(1, len(robots) * 3))
        xx = x + 8
        for robot in robots:
            rescued_h = h * clamp(robot.rescued / max(1, model.victims_required), 0, 1)
            expanded_h = h * clamp(robot.expanded / max_expanded, 0, 1)
            cycles_h = h * clamp(getattr(robot, "search_cycles", 0) / max_cycles, 0, 1)
            self.canvas.create_rectangle(xx, y + h - rescued_h, xx + bar_w, y + h, fill=robot.spec["color"], outline="")
            self.canvas.create_rectangle(xx + bar_w + 3, y + h - expanded_h, xx + bar_w * 2 + 3, y + h, fill="#60a5fa", outline="")
            self.canvas.create_rectangle(xx + bar_w * 2 + 6, y + h - cycles_h, xx + bar_w * 3 + 6, y + h, fill="#a78bfa", outline="")
            self.canvas.create_text(xx + bar_w * 1.5, y + h + 4, anchor="n", text=robot_algorithm_label(robot.spec, compact=True)[:4], fill=MUTED, font=("Segoe UI", 6, "bold"))
            xx += bar_w * 3 + 16

    def _draw_log_panel(self, model, x: int, y: int, w: int, h: int) -> None:
        self._draw_panel(x, y, w, h, "MO PHONG THUAT TOAN")
        text = self.log_lines[-3:] or [model.message]
        yy = y + 30
        for line in text:
            self.canvas.create_text(x + 14, yy, anchor="nw", text=line, fill="#bfe7ff", font=("Consolas", 8), width=w - 28)
            yy += 14

    def _sync_animation_state(self, model) -> None:
        visible_ids = {robot.rid for robot in model.active + model.finished}
        for rid in list(self.robot_draw_positions):
            if rid not in visible_ids:
                del self.robot_draw_positions[rid]

    def _draw_cell(self, model, x: int, y: int) -> None:
        pos = (x, y)
        x1 = self.map_grid_x + x * CELL
        y1 = self.map_grid_y + y * CELL
        x2, y2 = x1 + CELL, y1 + CELL
        cx = x1 + CELL / 2
        cy = y1 + CELL / 2
        if pos not in model.revealed:
            img = self.assets.image_variant("terrain.unknown", x + y)
            if img:
                self.canvas.create_image(cx, cy, image=img)
            else:
                self._draw_unknown_fallback(x1, y1, x2, y2)
            return
        tile = model.map[y][x]
        info = TILES.get(tile, TILES["."])
        base_key = self._base_asset_for_tile(tile)
        base_img = self.assets.image_variant(base_key, x * 11 + y * 7)
        if base_img:
            self.canvas.create_image(cx, cy, image=base_img)
            self.canvas.create_rectangle(x1, y1, x2, y2, outline="#475569")
        else:
            self._draw_cell_fallback(tile, info, x1, y1, x2, y2)

        hazard_key = self._hazard_asset_for_tile(tile)
        if hazard_key:
            frame = self.assets.get_frame(hazard_key, self.frame_count + x * 3 + y * 5, speed=self._hazard_speed(tile))
            if frame:
                offset_y = math.sin(self.frame_count * 0.08 + x * 0.7 + y) * 2 if tile == "S" else 0
                if tile != "E" or (self.frame_count + x * 3 + y * 7) % 18 < 8:
                    self.canvas.create_image(cx, cy + offset_y, image=frame)
            else:
                self._draw_tile_effect(tile, x1, y1)

        self._draw_cell_overlays(model, pos, x1, y1, x2, y2)

    def _base_asset_for_tile(self, tile: str) -> str:
        if tile in {"F", "S", "W", "E"}:
            return "terrain.floor"
        return TILE_ASSET_MAP.get(tile, "terrain.floor")

    def _hazard_asset_for_tile(self, tile: str) -> str | None:
        return {
            "F": "hazard.fire",
            "S": "hazard.smoke",
            "W": "hazard.water",
            "E": "hazard.electric",
        }.get(tile)

    def _hazard_speed(self, tile: str) -> int:
        return {
            "F": 4,
            "S": 10,
            "W": 8,
            "E": 3,
        }.get(tile, 8)

    def _draw_unknown_fallback(self, x1: float, y1: float, x2: float, y2: float) -> None:
        self.canvas.create_rectangle(x1, y1, x2, y2, fill="#0f172a", outline="#1e293b")
        self.canvas.create_text((x1 + x2) / 2, (y1 + y2) / 2, text="?", fill="#94a3b8")

    def _draw_cell_fallback(self, tile: str, info: dict, x1: float, y1: float, x2: float, y2: float) -> None:
        fill, outline = self._tile_colors(tile, info)
        self.canvas.create_rectangle(x1, y1, x2, y2, fill=fill, outline=outline)
        if tile == "." and (int(x1) + int(y1) + self.frame_count // 30) % 7 == 0:
            self.canvas.create_rectangle(x1 + 8, y1 + 7, x2 - 9, y2 - 10, fill="#0d1820", outline="")
        self._draw_tile_symbol(tile, x1, y1)
        if tile in {"F", "S", "W", "E"}:
            self._draw_tile_effect(tile, x1, y1)

    def _draw_cell_overlays(self, model, pos: tuple[int, int], x1: float, y1: float, x2: float, y2: float) -> None:
        if pos in model.user_dangers:
            self.canvas.create_rectangle(x1 + 4, y1 + 4, x2 - 4, y2 - 4, outline="#fb7185", width=3)
        if pos == model.priority_target:
            self.canvas.create_oval(x1 + 5, y1 + 5, x2 - 5, y2 - 5, outline="#facc15", width=3)


        adversary_plan = list(getattr(model, "adversary_plan", []) or [])
        cast_target = getattr(model, "adversary_cast_target", None)
        probabilities = getattr(model, "adversary_probabilities", {}) or {}
        worst_cell = getattr(model, "adversary_worst_cell", None)
        if pos == cast_target:
            pulse = (math.sin(self.frame_count * 0.55) + 1) / 2
            pad = 4 + pulse * 3

            self.canvas.create_rectangle(x1 + 3, y1 + 3, x2 - 3, y2 - 3, outline="#fb7185", width=2)
            self.canvas.create_rectangle(x1 + pad, y1 + pad, x2 - pad, y2 - pad, outline="#facc15", width=3)
            p = int(round(float(probabilities.get(pos, 0.0)) * 100))
            label = f"P{p}%" if p else "LOCK"
            self.canvas.create_text((x1 + x2) / 2, y1 + 9, text=label, fill="#fef3c7", font=("Segoe UI", 6, "bold"))
        elif pos in adversary_plan[1:]:
            idx = adversary_plan.index(pos) + 1

            p = int(round(float(probabilities.get(pos, 0.0)) * 100))
            text = f"P{p}%" if p else f"T{idx}"
            self.canvas.create_rectangle(x2 - 24, y1 + 3, x2 - 2, y1 + 14, fill="#06111b", outline="#64748b")
            self.canvas.create_text(x2 - 13, y1 + 8, text=text, fill="#e2e8f0", font=("Segoe UI", 6, "bold"))
        if pos == worst_cell:

            self.canvas.create_text((x1 + x2) / 2, y2 - 8, text="WORST", fill="#fecaca", font=("Segoe UI", 5, "bold"))
        if getattr(model, "adversary_blasts", {}).get(pos):
            ttl = model.adversary_blasts[pos]
            radius = 8 + (18 - min(18, ttl)) * 0.6
            self.canvas.create_oval((x1 + x2) / 2 - radius, (y1 + y2) / 2 - radius, (x1 + x2) / 2 + radius, (y1 + y2) / 2 + radius, outline="#f97316", width=3)

    def _tile_colors(self, tile: str, info: dict) -> tuple[str, str]:
        palette = {
            ".": ("#16202a", "#314252"),
            "r": ("#403a32", "#76624e"),
            "R": ("#2f2b28", "#8b7355"),
            "#": ("#080d12", "#1f2937"),
            "F": ("#4a1515", "#fb923c"),
            "S": ("#2d1c49", "#8b5cf6"),
            "W": ("#0b3348", "#38bdf8"),
            "E": ("#40340d", "#facc15"),
            "n": ("#1d2730", "#64748b"),
            "x": ("#342044", "#a855f7"),
            "B": ("#12351f", "#22c55e"),
        }
        return palette.get(tile, (str(info["color"]), str(info["outline"])))

    def _draw_tile_symbol(self, tile: str, x1: float, y1: float) -> None:
        cx = x1 + CELL / 2
        cy = y1 + CELL / 2
        labels = {"B": "H", "F": "F", "S": "S", "W": "W", "E": "E", "r": "r", "R": "R"}
        if tile in labels:
            fill = "white" if tile in {"B", "F", "S"} else "#3f2f24"
            self.canvas.create_text(cx, cy, text=labels[tile], fill=fill, font=("Segoe UI", 12, "bold"))

    def _draw_tile_effect(self, tile: str, x1: float, y1: float) -> None:
        pulse = (math.sin(self.frame_count * 0.35) + 1) / 2
        cx = x1 + CELL / 2
        cy = y1 + CELL / 2
        if tile == "F":
            radius = 6 + pulse * 5
            self.canvas.create_oval(cx - radius, cy - radius, cx + radius, cy + radius, outline="#fed7aa", width=2)
        elif tile == "S":
            radius = 7 + pulse * 4
            self.canvas.create_oval(cx - radius, cy - radius, cx + radius, cy + radius, outline="#c4b5fd", width=1)
        elif tile == "W":
            y = cy + math.sin(self.frame_count * 0.3 + x1) * 2
            self.canvas.create_line(x1 + 7, y, x1 + CELL - 7, y, fill="#bae6fd", width=2, smooth=True)
        elif tile == "E" and self.frame_count % 12 < 6:
            self.canvas.create_line(cx - 5, cy - 8, cx + 1, cy - 1, cx - 2, cy - 1, cx + 5, cy + 8, fill="#fff7ed", width=2)

    def _draw_search_metric_label(self, px: int, py: int, text: str, fill: str = "#e0f2fe") -> None:
        if not text:
            return
        x1 = self.map_grid_x + px * CELL
        y1 = self.map_grid_y + py * CELL
        self.canvas.create_rectangle(x1 + 2, y1 + 2, x1 + CELL - 2, y1 + 13, fill="#06111b", outline="")
        self.canvas.create_text(x1 + CELL / 2, y1 + 7, text=text, fill=fill, font=("Segoe UI", 6, "bold"))

    def _draw_search_overlay(self, model) -> None:
        overlay_boxes: list[tuple[float, float, float, float]] = []
        def draw_cell(pos, outline, width=2, pad=6, fill_text=None, text_color="#e0f2fe", fill=None, stipple=None):
            if not isinstance(pos, tuple):
                return
            px, py = pos
            if not (0 <= px < COLS and 0 <= py < ROWS):
                return
            x1 = self.map_grid_x + px * CELL
            y1 = self.map_grid_y + py * CELL
            kwargs = {"outline": outline, "width": width}
            if fill:
                kwargs["fill"] = fill
            if stipple:
                kwargs["stipple"] = stipple
            self.canvas.create_rectangle(x1 + pad, y1 + pad, x1 + CELL - pad, y1 + CELL - pad, **kwargs)
            if fill_text:
                self.canvas.create_text(x1 + CELL / 2, y1 + CELL / 2, text=fill_text, fill=text_color, font=("Segoe UI", 9, "bold"))

        def draw_path_line(path, color, width=3, dash=None, label=None):
            if not path or len(path) < 2:
                return
            points = []
            for px, py in path:
                if not (0 <= px < COLS and 0 <= py < ROWS):
                    continue
                points.extend([self.map_grid_x + px * CELL + CELL / 2, self.map_grid_y + py * CELL + CELL / 2])
            if len(points) < 4:
                return
            kwargs = {"fill": color, "width": width, "arrow": "last"}
            if dash:
                kwargs["dash"] = dash
            self.canvas.create_line(*points, **kwargs)
            if label:
                lx, ly = points[-2], points[-1]
                self.canvas.create_rectangle(lx - 24, ly - 18, lx + 24, ly - 4, fill="#06111b", outline=color)
                self.canvas.create_text(lx, ly - 11, text=label, fill=color, font=("Segoe UI", 6, "bold"))

        for robot in model.active:
            events = getattr(robot, "search_events", []) or []
            if events:
                limit = max(0, min(len(events), int(getattr(robot, "search_index", len(events)))))
                visible_events = events[:limit]
                if not visible_events:
                    continue
                last = visible_events[-1]
                algo = robot.spec.get("algorithm", "")
                is_csp_vis = str(robot.spec.get("group", "")) == "CSP" or str(last.get("type", "")).startswith("csp_")
                csp_method = str(last.get("method", getattr(robot, "csp_planning_method", "") or "CSP"))
                compact_adversarial = algo in {"Minimax", "Alpha-Beta", "Expectimax"}


                if compact_adversarial:
                    continue


                andor_path_positions: set[tuple[int, int]] = set()

                if algo == "AND-OR Search":
                    plan_evt = next((evt for evt in visible_events if evt.get("type") == "and_or_plan"), None)
                    if plan_evt:
                        start_pos = plan_evt.get("pos")
                        primary = list(plan_evt.get("primary_path", []) or [])
                        if isinstance(start_pos, tuple):
                            andor_path_positions.add(start_pos)
                        andor_path_positions.update(p for p in primary if isinstance(p, tuple))
                        if isinstance(start_pos, tuple) and primary:
                            draw_path_line([start_pos] + primary, "#facc15", width=4, label="PRIMARY")
                        for backup in (plan_evt.get("backup_paths", []) or [])[:2]:
                            bpath = backup.get("path", []) if isinstance(backup, dict) else []
                            andor_path_positions.update(p for p in bpath if isinstance(p, tuple))
                            if isinstance(start_pos, tuple) and bpath:
                                draw_path_line([start_pos] + list(bpath), "#38bdf8", width=2, dash=(5, 4), label=f"B{backup.get('index', '')}")
                        for risk in (plan_evt.get("risk_cells", []) or [])[:8]:
                            draw_cell(risk, "#fb923c", width=3, pad=3, fill_text="!", text_color="#ffedd5")
                    else:

                        andor_path_positions.update(p for p in getattr(robot, "primary_path", []) if isinstance(p, tuple))
                        for backup in (getattr(robot, "backup_paths", []) or []):
                            bpath = backup.get("path", []) if isinstance(backup, dict) else []
                            andor_path_positions.update(p for p in bpath if isinstance(p, tuple))

                expanded_positions = []
                selected_positions = []
                preview_chosen_positions = []
                pruned_positions = []
                path_positions = []
                for evt in visible_events[-260:]:
                    pos = evt.get("pos")
                    etype = evt.get("type")


                    if etype in {"expand", "goal", "local_step", "local_stuck", "beam_step", "anneal_step", "and_or_plan", "and_or_branch", "belief_step", "belief_and_or_step", "csp_step", "adversarial_step"} and isinstance(pos, tuple):
                        expanded_positions.append(pos)
                        if algo in {"Greedy", "A*", "IDA*", "Hill Climbing", "Local Beam Search", "Simulated Annealing", "AND-OR Search", "Conformant Search", "Belief-State AND-OR", "Backtracking", "Forward Checking", "AC-3", "Minimax", "Alpha-Beta", "Expectimax"}:
                            selected_positions.append(pos)
                    elif etype == "prune" and isinstance(pos, tuple):
                        pruned_positions.append(pos)
                    chosen = evt.get("chosen_next")
                    if isinstance(chosen, tuple):
                        preview_chosen_positions.append(chosen)
                    for p in evt.get("path", [])[-20:]:
                        if isinstance(p, tuple):
                            path_positions.append(p)


                if not compact_adversarial:
                    for pos in list(dict.fromkeys(path_positions))[-40:]:
                        draw_cell(pos, "#818cf8", width=1, pad=8)


                selected_set = set(selected_positions)
                if not compact_adversarial:
                    for pos in list(dict.fromkeys(expanded_positions))[-180:]:
                        if algo == "AND-OR Search" and pos in andor_path_positions:
                            continue
                        if pos not in selected_set:
                            draw_cell(pos, "#38bdf8", width=2, pad=6, fill_text="•", text_color="#bae6fd")


                frontier = last.get("frontier", []) or []
                if not compact_adversarial:
                    for pos in list(dict.fromkeys(frontier))[-90:]:
                        if pos not in selected_set:
                            draw_cell(pos, "#22d3ee", width=1, pad=5)

                belief_positions = last.get("belief", []) or []
                for pos in list(dict.fromkeys(belief_positions))[-12:]:
                    if pos not in selected_set:
                        draw_cell(pos, "#60a5fa", width=2, pad=7, fill_text="?", text_color="#dbeafe")

                for outcome in (last.get("outcomes", []) or [])[:6]:
                    pos = outcome.get("pos") if isinstance(outcome, dict) else None
                    if isinstance(pos, tuple):
                        name = str(outcome.get("name", ""))[:1].upper()
                        draw_cell(pos, "#c084fc", width=2, pad=10, fill_text=name, text_color="#f3e8ff")

                backup = last.get("backup")
                if isinstance(backup, tuple):
                    draw_cell(backup, "#0ea5e9", width=2, pad=6, fill_text="B", text_color="#dbeafe")


                if not compact_adversarial:
                    for pos in list(dict.fromkeys(selected_positions))[-180:]:
                        if algo == "AND-OR Search" and pos in andor_path_positions:
                            continue
                        draw_cell(pos, "#f97316", width=3, pad=4, fill_text="✓", text_color="#fed7aa", fill="#431407", stipple="gray50")


                if not compact_adversarial:
                    for pos in list(dict.fromkeys(preview_chosen_positions))[-80:]:
                        if algo == "AND-OR Search" and pos in andor_path_positions:
                            continue
                        if pos not in selected_set:
                            draw_cell(pos, "#fdba74", width=2, pad=4)


                if not compact_adversarial:
                    for pos in list(dict.fromkeys(pruned_positions))[-80:]:
                        draw_cell(pos, "#fb7185", width=2, pad=7, fill_text="×", text_color="#fecdd3")


                generated = last.get("generated", []) or []
                draw_generated = generated[:3] if compact_adversarial else generated[:12]
                for item in draw_generated:
                    pos = item.get("pos")
                    if algo == "AND-OR Search" and pos in andor_path_positions:
                        continue
                    if compact_adversarial:

                        draw_cell(pos, "#a78bfa", width=1, pad=11)
                        continue
                    draw_cell(pos, "#a78bfa", width=2, pad=9)
                    if isinstance(pos, tuple):
                        if is_csp_vis:
                            label = f"f{item.get('f', '')}"
                        elif algo == "Greedy":
                            label = f"h{item.get('h', '')}"
                        elif algo in {"Hill Climbing", "Local Beam Search", "Simulated Annealing", "AND-OR Search", "Conformant Search", "Belief-State AND-OR"}:
                            label = f"s{item.get('score', item.get('f', ''))}"
                        elif algo in {"Backtracking", "Forward Checking", "AC-3"}:
                            label = f"D{item.get('domain', '')}"
                        elif algo in {"Minimax", "Alpha-Beta", "Expectimax"}:
                            label = f"r{item.get('risk', item.get('score', ''))}"
                        else:
                            label = f"f{item.get('f', '')}"
                        self._draw_search_metric_label(pos[0], pos[1], label, "#ddd6fe")


                chosen = last.get("chosen_next")
                if isinstance(chosen, tuple):
                    if not (algo == "AND-OR Search" and chosen in andor_path_positions):
                        draw_cell(chosen, "#fb923c", width=3, pad=3)


                current = last.get("pos")
                if isinstance(current, tuple):
                    pulse = (self.frame_count % 12) / 12
                    x1 = self.map_grid_x + current[0] * CELL
                    y1 = self.map_grid_y + current[1] * CELL
                    pad = 2 + pulse * 3
                    self.canvas.create_rectangle(x1 + pad, y1 + pad, x1 + CELL - pad, y1 + CELL - pad, outline="#facc15", width=3)
                    if is_csp_vis:
                        label = f"g{last.get('g','-')} h{last.get('h','-')} f{last.get('f','-')}"
                    elif algo == "Greedy":
                        label = f"h={last.get('h', '-')}"
                    elif algo == "A*":
                        label = f"g{last.get('g','-')} h{last.get('h','-')} f{last.get('f','-')}"
                    elif algo == "IDA*":
                        etype = last.get("type")
                        if etype == "threshold_start":
                            label = f"T={last.get('threshold', '-')}"
                        elif etype == "threshold_raise":
                            label = f"T↑ {last.get('new_threshold', '-')}"
                        else:
                            label = f"f{last.get('f','-')}/T{last.get('threshold','-')}"
                    elif algo == "Hill Climbing":
                        label = f"s={last.get('score', '-')}"
                    elif algo == "Local Beam Search":
                        label = f"k={last.get('k', 3)} s={last.get('score', '-')}"
                    elif algo == "Simulated Annealing":
                        label = f"T={last.get('temperature', '-')}"
                    elif algo == "AND-OR Search":
                        label = f"OR→{last.get('action', '-') if last.get('action') else '-'}"
                    elif algo == "Conformant Search":
                        label = f"B={last.get('belief_count', '-')}"
                    elif algo == "Belief-State AND-OR":
                        label = f"B={last.get('belief_count', '-')} u={last.get('uncertainty', '-')}"
                    elif algo in {"Backtracking", "Forward Checking", "AC-3"}:
                        label = f"D={last.get('domain_size', '-')}"
                    elif algo == "Expectimax":
                        label = f"P={last.get('probability', 0)}% E={last.get('expected', '-')}"
                    elif algo in {"Minimax", "Alpha-Beta"}:
                        label = f"W={last.get('impact', '-')} R={last.get('risk', '-')}"
                    else:
                        label = ""
                    self._draw_search_metric_label(current[0], current[1], label, "#fef3c7")


                if isinstance(current, tuple):
                    if is_csp_vis:
                        expl = f"CSP {csp_method}: phân công xong\nA*: g={last.get('g','-')} h={last.get('h','-')} f={last.get('f','-')}"
                    elif algo == "Greedy":
                        expl = f"Greedy: chọn h nhỏ nhất\nh={last.get('h', '-')} | đã chọn {len(set(selected_positions))}"
                    elif algo == "A*":
                        expl = f"A*: chọn f=g+h nhỏ nhất\ng={last.get('g','-')} h={last.get('h','-')} f={last.get('f','-')} | đã chọn {len(set(selected_positions))}"
                    elif algo == "IDA*":
                        etype = last.get("type", "")
                        if etype == "prune":
                            expl = f"IDA*: cắt nhánh\nf={last.get('f','-')} > T={last.get('threshold','-')}"
                        elif etype == "threshold_raise":
                            expl = f"IDA*: tăng ngưỡng\nT={last.get('threshold','-')} → {last.get('new_threshold','-')}"
                        else:
                            expl = f"IDA*: giới hạn f<=T\nf={last.get('f','-')} | T={last.get('threshold','-')}"
                    elif algo == "AND-OR Search":
                        if last.get("type") == "and_or_plan":
                            expl = f"AND-OR PLAN: vàng=primary\nxanh=backup | cam!=rủi ro"
                        else:
                            expl = f"AND-OR: OR chọn action\nAND xét {len(last.get('outcomes', []) or [])} outcome"
                    elif algo == "Conformant Search":
                        expl = f"Conformant: không quan sát\nbelief còn {last.get('belief_count', '-')} vị trí"
                    elif algo == "Belief-State AND-OR":
                        expl = f"Belief-State: quan sát một phần\nB={last.get('belief_count', '-')} u={last.get('uncertainty', '-')}"
                    elif algo in {"Backtracking", "Forward Checking", "AC-3"}:
                        expl = f"CSP: miền/ràng buộc\nD={last.get('domain_size', '-')} | {algo}"
                    elif algo in {"Minimax", "Alpha-Beta", "Expectimax"}:
                        expl = f"Adversarial: né AI heat\nH={last.get('heat', '-')} R={last.get('risk', '-')}"
                    else:
                        expl = ""
                    if expl:
                        lines = expl.split("\n")
                        box_w = 170
                        box_h = 36 if len(lines) <= 2 else 50
                        box_x, box_y = self._place_map_overlay_box(current, box_w, box_h, overlay_boxes)
                        self.canvas.create_rectangle(box_x, box_y, box_x + box_w, box_y + box_h, fill="#06111b", outline="#facc15")
                        self.canvas.create_text(box_x + 6, box_y + 6, anchor="nw", text=lines[0], fill="#fef3c7", font=("Segoe UI", 7, "bold"), width=box_w - 12)
                        if len(lines) > 1:
                            self.canvas.create_text(box_x + 6, box_y + 21, anchor="nw", text=lines[1], fill="#bae6fd", font=("Segoe UI", 7, "bold"), width=box_w - 12)
                        if len(lines) > 2:
                            self.canvas.create_text(box_x + 6, box_y + 35, anchor="nw", text=lines[2], fill="#bae6fd", font=("Segoe UI", 7, "bold"), width=box_w - 12)
            else:
                trace = getattr(robot, "search_trace", []) or []
                if not trace:
                    continue
                limit = max(0, min(len(trace), int(getattr(robot, "search_index", len(trace)))))
                visible_trace = trace[:limit]
                seen: set[tuple[int, int]] = set()

                for px, py in visible_trace[-180:]:
                    if (px, py) in seen:
                        continue
                    seen.add((px, py))
                    draw_cell((px, py), "#38bdf8", width=2, pad=6, fill_text="•", text_color="#bae6fd")
                if visible_trace:
                    draw_cell(visible_trace[-1], "#facc15", width=3, pad=3)

            goal = getattr(robot, "search_goal", None)
            if goal:
                gx, gy = goal
                x1 = self.map_grid_x + gx * CELL
                y1 = self.map_grid_y + gy * CELL
                self.canvas.create_oval(x1 + 4, y1 + 4, x1 + CELL - 4, y1 + CELL - 4, outline="#f97316", width=3)

    def _draw_paths(self, model) -> None:
        def center(pos):
            px, py = pos
            return self.map_grid_x + px * CELL + CELL / 2, self.map_grid_y + py * CELL + CELL / 2

        def draw_path_line(path, color, width=3, dash=None, label=None):
            if not path or len(path) < 2:
                return
            points = []
            for pos in path:
                if not isinstance(pos, tuple):
                    continue
                px, py = pos
                if not (0 <= px < COLS and 0 <= py < ROWS):
                    continue
                cx, cy = center(pos)
                points.extend([cx, cy])
            if len(points) < 4:
                return
            kwargs = {"fill": color, "width": width, "arrow": "last"}
            if dash:
                kwargs["dash"] = dash
            self.canvas.create_line(*points, **kwargs)
            if label:
                lx, ly = points[-2], points[-1]
                self.canvas.create_rectangle(lx - 28, ly - 20, lx + 28, ly - 5, fill="#06111b", outline=color)
                self.canvas.create_text(lx, ly - 12, text=label, fill=color, font=("Segoe UI", 6, "bold"))


        for pos, ticks in getattr(model, "collapse_markers", {}).items():
            px, py = pos
            if not (0 <= px < COLS and 0 <= py < ROWS):
                continue
            x1 = self.map_grid_x + px * CELL
            y1 = self.map_grid_y + py * CELL
            pulse = 2 + (self.frame_count % 10) * 0.25
            self.canvas.create_rectangle(x1 + pulse, y1 + pulse, x1 + CELL - pulse, y1 + CELL - pulse, fill="#7f1d1d", outline="#fecaca", width=3)
            self.canvas.create_text(x1 + CELL / 2, y1 + CELL / 2 - 3, text="X", fill="#ffffff", font=("Segoe UI", 13, "bold"))
            if ticks > 35:
                self.canvas.create_rectangle(x1 - 16, y1 - 13, x1 + CELL + 16, y1 + 1, fill="#111827", outline="#ef4444")
                self.canvas.create_text(x1 + CELL / 2, y1 - 6, text="COLLAPSE", fill="#fecaca", font=("Segoe UI", 6, "bold"))

        for robot in model.active:
            if not robot.alive:
                continue

            if robot.spec.get("algorithm") == "AND-OR Search":

                if robot.primary_path and not robot.invalidated_path:
                    draw_path_line([robot.pos] + list(robot.primary_path), "#facc15", width=4, label="PRIMARY")

                if robot.invalidated_path:
                    draw_path_line(list(robot.invalidated_path), "#6b7280", width=3, dash=(6, 4), label="CANCEL")

                for i, backup in enumerate(getattr(robot, "backup_paths", []) or []):
                    bpath = backup.get("path", []) if isinstance(backup, dict) else []
                    if not bpath:
                        continue
                    is_active = robot.active_backup_index == i
                    color = "#22d3ee" if is_active else "#38bdf8"
                    width = 5 if is_active else 2
                    dash = None if is_active else (5, 4)
                    label = f"BACKUP {i + 1}" if is_active else f"B{i + 1}"
                    draw_path_line([robot.pos] + list(bpath), color, width=width, dash=dash, label=label)

                if robot.andor_phase in {"risk", "await_player"} and robot.risk_check_pos:
                    px, py = robot.risk_check_pos
                    x1 = self.map_grid_x + px * CELL
                    y1 = self.map_grid_y + py * CELL
                    self.canvas.create_rectangle(x1 + 3, y1 + 3, x1 + CELL - 3, y1 + CELL - 3, outline="#fb923c", width=4)
                    mark = "?" if robot.andor_phase == "await_player" else "!"
                    self.canvas.create_text(x1 + CELL / 2, y1 + CELL / 2, text=mark, fill="#ffedd5", font=("Segoe UI", 14, "bold"))

            if not robot.path:
                continue
            path_color = self._robot_route_color(robot)
            if getattr(model, "is_adversarial", lambda: False)():

                visible_path = [robot.pos] + [p for p in list(robot.path)[:28] if p in model.revealed]
                width = 5 if robot is self.last_selected_robot else 3
                dash = None if robot is self.last_selected_robot else (6, 5)
                label = "ĐƯỜNG" if robot is self.last_selected_robot else None
                draw_path_line(visible_path, path_color, width=width, dash=dash, label=label)

                for px, py in list(robot.path)[:28:4]:
                    if (px, py) in model.revealed:
                        cx = self.map_grid_x + px * CELL + CELL / 2
                        cy = self.map_grid_y + py * CELL + CELL / 2
                        self.canvas.create_oval(cx - 3, cy - 3, cx + 3, cy + 3, fill=path_color, outline="")
            else:
                for px, py in robot.path[:14]:
                    if (px, py) in model.revealed:
                        phase = (self.frame_count + px + py) % 18
                        radius = 3 + (phase / 18) * 3
                        cx = self.map_grid_x + px * CELL + CELL / 2
                        cy = self.map_grid_y + py * CELL + CELL / 2
                        if robot.carrying:
                            self.canvas.create_oval(cx - radius - 1.5, cy - radius - 1.5, cx + radius + 1.5, cy + radius + 1.5, outline="#fde047", width=1)
                        self.canvas.create_oval(cx - radius, cy - radius, cx + radius, cy + radius, fill=path_color, outline="")

    def _draw_hover_preview(self, model) -> None:
        hover = self.hover_map_cell
        if hover is None:
            return
        hx = self.map_grid_x + hover[0] * CELL
        hy = self.map_grid_y + hover[1] * CELL
        self.canvas.create_rectangle(hx + 2, hy + 2, hx + CELL - 2, hy + CELL - 2, outline="#7dd3fc", width=2)
        if self.mode.startswith("item:"):
            item_name = self.mode.split(":", 1)[1]
            radius = 1 if item_name == "Bình dập lửa" else 2 if item_name == "Máy quét khu vực" else 0
            for yy in range(max(0, hover[1] - radius), min(ROWS, hover[1] + radius + 1)):
                for xx in range(max(0, hover[0] - radius), min(COLS, hover[0] + radius + 1)):
                    x1 = self.map_grid_x + xx * CELL
                    y1 = self.map_grid_y + yy * CELL
                    self.canvas.create_rectangle(x1 + 3, y1 + 3, x1 + CELL - 3, y1 + CELL - 3, outline="#a78bfa", width=2)
        robot = self.last_selected_robot
        if not robot or hover not in model.victims:
            return
        if not robot.alive:
            return
        path = model.plan_temp_path(robot, hover)
        if not path:
            return
        points = []
        for px, py in path:
            cx = self.map_grid_x + px * CELL + CELL / 2
            cy = self.map_grid_y + py * CELL + CELL / 2
            points.extend([cx, cy])
        if len(points) >= 4:
            self.canvas.create_line(*points, fill="#22d3ee", width=3, dash=(6, 4), smooth=True)
        cost = sum(model.tile_cost(robot, pos) for pos in path)
        note = f"{robot_algorithm_label(robot.spec, compact=True)} | giá {cost:.0f} | pin ~{max(0, int(robot.battery - cost))}"
        self.canvas.create_rectangle(hx - 4, hy - 26, hx + 124, hy - 4, fill="#041118", outline="#22d3ee")
        self.canvas.create_text(hx + 4, hy - 15, anchor="w", text=note, fill="#bdf8ff", font=("Segoe UI", 7, "bold"))

    def _draw_floating_texts(self) -> None:
        active_notes = []
        for note in self.floating_texts:
            age = self.frame_count - int(note["start"])
            if age > 60:
                continue
            pos = note["pos"]
            x = self.map_grid_x + pos[0] * CELL + CELL / 2
            y = self.map_grid_y + pos[1] * CELL + 4 - age * 0.35
            active_notes.append(note)
            self.canvas.create_text(x, y, text=str(note["text"]), fill=str(note["color"]), font=("Segoe UI", 8, "bold"))
        self.floating_texts = active_notes

    def _draw_visual_effects(self) -> None:
        active_effects = []
        for effect in self.visual_effects:
            pos = effect["pos"]
            x = self.map_grid_x + pos[0] * CELL + CELL / 2
            y = self.map_grid_y + pos[1] * CELL + CELL / 2
            key = f"effect.{effect['type']}"
            frame = self.assets.get_frame(key, self.frame_count + int(effect["age"]), speed=4)
            if frame:
                self.canvas.create_image(x, y, image=frame)
            elif effect["type"] == "scan_ring":
                radius = 12 + effect["age"] * 0.8
                self.canvas.create_oval(x - radius, y - radius, x + radius, y + radius, outline="#22d3ee", width=2)
            elif effect["type"] == "rescue_flash":
                radius = 10 + effect["age"] * 0.5
                self.canvas.create_oval(x - radius, y - radius, x + radius, y + radius, outline="#fde047", width=2)
            elif effect["type"] == "damage_spark":
                spread = 8 + effect["age"] * 0.2
                self.canvas.create_line(x - spread, y - spread, x + 2, y - 1, x - 1, y, x + spread, y + spread, fill="#fb923c", width=2)
            effect["age"] += 1
            if effect["age"] <= effect["duration"]:
                active_effects.append(effect)
        self.visual_effects = active_effects

    def _draw_victims(self, model) -> None:
        for vx, vy in model.victims:
            if (vx, vy) not in model.revealed:
                continue
            x1 = self.map_grid_x + vx * CELL
            y1 = self.map_grid_y + vy * CELL
            img = self.assets.get_frame("character.victim.idle", self.frame_count + vx + vy, speed=10) or self.assets.image("victim")
            if img:
                self.canvas.create_image(x1 + CELL / 2, y1 + CELL / 2, image=img)
            else:
                self.canvas.create_oval(x1 + 8, y1 + 6, x1 + CELL - 8, y1 + CELL - 6, fill="#fef3c7", outline="#d97706", width=2)
                self.canvas.create_text(x1 + CELL / 2, y1 + CELL / 2, text="SOS", fill="#92400e", font=("Segoe UI", 8, "bold"))
            if getattr(model, "csp_tasks", {}).get((vx, vy)):
                self.canvas.create_rectangle(x1 + 5, y1 + 5, x1 + CELL - 5, y1 + CELL - 5, outline="#a855f7", width=3)

    def _draw_adversary_bot(self, model) -> None:
        if not getattr(model, "is_adversarial", lambda: False)():
            return
        bot_pos = getattr(model, "adversary_bot_pos", None)
        if not bot_pos:
            return
        bx, by = bot_pos
        cx = self.map_grid_x + bx * CELL + CELL / 2
        cy = self.map_grid_y + by * CELL + CELL / 2


        for beam in getattr(model, "adversary_beams", []) or []:
            src = beam.get("from", bot_pos)
            dst = beam.get("to")
            if not dst:
                continue
            sx = self.map_grid_x + src[0] * CELL + CELL / 2
            sy = self.map_grid_y + src[1] * CELL + CELL / 2
            tx = self.map_grid_x + dst[0] * CELL + CELL / 2
            ty = self.map_grid_y + dst[1] * CELL + CELL / 2
            tile = beam.get("tile", "E")
            color = "#facc15" if tile == "E" else "#fb923c"
            alt = "#fef3c7" if tile == "E" else "#fecaca"
            phase = 2 + int(self.frame_count % 4)
            self.canvas.create_line(sx, sy, tx, ty, fill=color, width=4, dash=(phase, 4))
            self.canvas.create_line(sx, sy, tx, ty, fill=alt, width=1)


        target = getattr(model, "adversary_cast_target", None)
        if target:
            tx = self.map_grid_x + target[0] * CELL + CELL / 2
            ty = self.map_grid_y + target[1] * CELL + CELL / 2
            self.canvas.create_line(cx, cy, tx, ty, fill="#fb7185", width=2, dash=(5, 5))
            midx, midy = (cx + tx) / 2, (cy + ty) / 2
            cd = getattr(model, "adversary_cast_countdown", 0)
            self.canvas.create_rectangle(midx - 30, midy - 10, midx + 30, midy + 10, fill="#450a0a", outline="#fb7185")


            if getattr(model, "is_level12_step_flow", lambda: False)():
                label = "CAST"
            else:
                label = f"CAST {cd}" if cd else "CAST"
            self.canvas.create_text(midx, midy, text=label, fill="#fecaca", font=("Segoe UI", 7, "bold"))


        boss_pulse = (math.sin(self.frame_count * 0.35) + 1) / 2
        aura_radius = 22 + boss_pulse * 4
        self.canvas.create_oval(cx - aura_radius, cy - aura_radius, cx + aura_radius, cy + aura_radius, outline="#ef4444", width=2)
        self.canvas.create_oval(cx - aura_radius - 5, cy - aura_radius - 5, cx + aura_radius + 5, cy + aura_radius + 5, outline="#7f1d1d", width=1, dash=(4, 4))


        pulse = boss_pulse
        self.canvas.create_oval(cx - 17, cy + 10, cx + 17, cy + 16, fill="#020617", outline="")
        self.canvas.create_rectangle(cx - 15, cy - 4, cx + 15, cy + 13, fill="#7f1d1d", outline="#fecaca", width=2)
        self.canvas.create_rectangle(cx - 11, cy - 18, cx + 11, cy - 4, fill="#1f1028", outline="#fb7185", width=2)
        self.canvas.create_oval(cx - 6, cy - 14, cx - 1, cy - 9, fill="#fca5a5", outline="")
        self.canvas.create_oval(cx + 1, cy - 14, cx + 6, cy - 9, fill="#fca5a5", outline="")
        self.canvas.create_oval(cx - 5 - pulse * 2, cy + 1 - pulse * 2, cx + 5 + pulse * 2, cy + 11 + pulse * 2, fill="#facc15", outline="#fb923c")
        self.canvas.create_line(cx, cy - 18, cx, cy - 27, fill="#fecaca", width=2)
        self.canvas.create_oval(cx - 3, cy - 31, cx + 3, cy - 25, fill="#fb7185", outline="")
        self.canvas.create_text(cx, cy + 23, text="BOSS", fill="#fecaca", font=("Segoe UI", 7, "bold"))

    def _draw_robots(self, model, selected_robot=None) -> None:
        for robot in model.active + model.finished:
            if not robot.deployed:
                continue
            cx, cy = self._animated_robot_center(robot)
            bob = math.sin(self.frame_count * 0.45 + robot.rid) * 1.5 if robot.alive else 0
            cy += bob
            x1, y1 = cx - CELL / 2, cy - CELL / 2
            x2, y2 = x1 + CELL, y1 + CELL
            img = self._robot_sprite(robot)
            self._draw_robot_aura(robot, cx, cy, selected_robot)
            if img and robot.alive:
                self.canvas.create_image(cx, cy, image=img)
            else:
                self._draw_robot_body(robot, cx, cy)
            if robot == selected_robot:
                self.canvas.create_rectangle(x1 + 2, y1 + 2, x2 - 2, y2 - 2, outline="#facc15", width=3)
            if robot.carrying:
                self.canvas.create_oval(x2 - 12, y1 + 2, x2 - 2, y1 + 12, fill="#fef3c7", outline="#d97706")
            hp_ratio = clamp(robot.hp / max(1, robot.spec["hp"]), 0, 1)
            battery_ratio = clamp(robot.battery / max(1, robot.spec["battery"]), 0, 1)
            self.canvas.create_rectangle(x1 + 4, y2 - 6, x2 - 4, y2 - 4, fill="#7f1d1d", outline="")
            self.canvas.create_rectangle(x1 + 4, y2 - 6, x1 + 4 + (CELL - 8) * hp_ratio, y2 - 4, fill="#22c55e", outline="")
            self.canvas.create_rectangle(x1 + 4, y2 - 3, x2 - 4, y2 - 1, fill="#1e3a8a", outline="")
            self.canvas.create_rectangle(x1 + 4, y2 - 3, x1 + 4 + (CELL - 8) * battery_ratio, y2 - 1, fill="#60a5fa", outline="")

    def _robot_sprite(self, robot):
        self.use_robot_pngs = False
        return None

    def _first_fit(self, names: tuple[str, ...], max_width: int, max_height: int) -> tk.PhotoImage | None:
        for name in names:
            img = self.assets.image_fit(name, max_width, max_height)
            if img:
                return img
        return None

    def _robot_is_moving(self, robot) -> bool:
        current = self.robot_draw_positions.get(robot.rid)
        target = (self.map_grid_x + robot.x * CELL + CELL / 2, self.map_grid_y + robot.y * CELL + CELL / 2)
        if current is None:
            return False
        return abs(current[0] - target[0]) > 0.5 or abs(current[1] - target[1]) > 0.5

    def _draw_robot_body(self, robot, cx: float, cy: float) -> None:
        color = robot.spec["color"] if robot.alive else "#64748b"
        dark = "#0f172a"
        glass = "#dbeafe" if robot.alive else "#94a3b8"
        facing_x, facing_y = self._robot_facing(robot, cx, cy)
        wheel_phase = (self.frame_count + robot.rid * 3) % 12
        wheel_offset = 2 if wheel_phase < 6 else -2
        self.canvas.create_oval(cx - 15, cy + 10, cx + 15, cy + 15, fill="#020617", outline="")
        self.canvas.create_oval(cx - 15, cy + 5, cx - 4, cy + 17, fill="#111827", outline="#334155", width=2)
        self.canvas.create_oval(cx + 4, cy + 5, cx + 15, cy + 17, fill="#111827", outline="#334155", width=2)
        self.canvas.create_line(cx - 12, cy + 11 + wheel_offset, cx - 7, cy + 11 - wheel_offset, fill="#94a3b8", width=2)
        self.canvas.create_line(cx + 7, cy + 11 + wheel_offset, cx + 12, cy + 11 - wheel_offset, fill="#94a3b8", width=2)
        self.canvas.create_rectangle(cx - 12, cy - 4, cx + 12, cy + 12, fill=color, outline=dark, width=2)
        self.canvas.create_rectangle(cx - 9, cy - 16, cx + 9, cy - 3, fill="#e5e7eb", outline=dark, width=2)
        self.canvas.create_line(cx, cy - 16, cx + facing_x * 6, cy - 22, fill=dark, width=2)
        self.canvas.create_oval(cx + facing_x * 6 - 2, cy - 24, cx + facing_x * 6 + 2, cy - 20, fill="#facc15", outline="")
        eye_dx = 3 + facing_x * 1.5
        eye_dy = facing_y * 1.0
        self.canvas.create_oval(cx - eye_dx - 2, cy - 12 + eye_dy, cx - eye_dx + 2, cy - 8 + eye_dy, fill=glass, outline=dark)
        self.canvas.create_oval(cx + eye_dx - 2, cy - 12 + eye_dy, cx + eye_dx + 2, cy - 8 + eye_dy, fill=glass, outline=dark)
        self.canvas.create_rectangle(cx - 4, cy - 6, cx + 4, cy - 4, fill="#38bdf8", outline="")
        arm_swing = math.sin(self.frame_count * 0.45 + robot.rid) * 2 if self._robot_is_moving(robot) else 0
        left_hand = (cx - 17, cy + arm_swing)
        right_hand = (cx + 17, cy - arm_swing)
        self.canvas.create_line(cx - 12, cy + 1, left_hand[0], left_hand[1], fill=dark, width=3)
        self.canvas.create_line(cx + 12, cy + 1, right_hand[0], right_hand[1], fill=dark, width=3)
        self.canvas.create_arc(left_hand[0] - 4, left_hand[1] - 4, left_hand[0] + 4, left_hand[1] + 4, start=90, extent=220, outline="#f8fafc", width=2)
        self.canvas.create_arc(right_hand[0] - 4, right_hand[1] - 4, right_hand[0] + 4, right_hand[1] + 4, start=230, extent=220, outline="#f8fafc", width=2)
        badge = robot_algorithm_label(robot.spec, compact=True).replace("Search", "").strip()[:3]
        self.canvas.create_oval(cx - 8, cy + 1, cx + 8, cy + 13, fill="#f8fafc", outline=dark)
        self.canvas.create_text(cx, cy + 7, text=badge, fill=dark, font=("Segoe UI", 6, "bold"))

    def _robot_facing(self, robot, cx: float, cy: float) -> tuple[int, int]:
        previous = self.robot_last_positions.get(robot.rid, (cx, cy))
        self.robot_last_positions[robot.rid] = (cx, cy)
        dx = cx - previous[0]
        dy = cy - previous[1]
        if abs(dx) >= abs(dy) and abs(dx) > 0.2:
            return (1 if dx > 0 else -1, 0)
        if abs(dy) > 0.2:
            return (0, 1 if dy > 0 else -1)
        target = (self.map_grid_x + robot.x * CELL + CELL / 2, self.map_grid_y + robot.y * CELL + CELL / 2)
        tx = target[0] - cx
        ty = target[1] - cy
        if abs(tx) >= abs(ty) and abs(tx) > 0.2:
            return (1 if tx > 0 else -1, 0)
        if abs(ty) > 0.2:
            return (0, 1 if ty > 0 else -1)
        return (0, -1)

    def _animated_robot_center(self, robot) -> tuple[float, float]:
        target = (self.map_grid_x + robot.x * CELL + CELL / 2, self.map_grid_y + robot.y * CELL + CELL / 2)
        current = self.robot_draw_positions.get(robot.rid)
        if current is None:
            self.robot_draw_positions[robot.rid] = target
            return target
        cx, cy = current
        tx, ty = target
        cx += (tx - cx) * 0.34
        cy += (ty - cy) * 0.34
        if abs(tx - cx) < 0.35:
            cx = tx
        if abs(ty - cy) < 0.35:
            cy = ty
        self.robot_draw_positions[robot.rid] = (cx, cy)
        return cx, cy

    def _draw_robot_aura(self, robot, cx: float, cy: float, selected_robot=None) -> None:
        pulse = (math.sin(self.frame_count * 0.35 + robot.rid) + 1) / 2
        if robot.carrying:
            radius = 17 + pulse * 4
            self.canvas.create_oval(cx - radius, cy - radius, cx + radius, cy + radius, outline="#fbbf24", width=2)
        if robot.battery <= robot.spec["battery"] * 0.25 and robot.alive:
            if self.frame_count % 14 < 7:
                self.canvas.create_oval(cx - 15, cy - 15, cx + 15, cy + 15, outline="#ef4444", width=2)
        if robot == selected_robot:
            radius = 19 + pulse * 3
            self.canvas.create_oval(cx - radius, cy - radius, cx + radius, cy + radius, outline="#fde68a", width=1)

    def _draw_robot_card_icon(self, canvas: tk.Canvas, spec: dict, cx: float, cy: float, scale: float) -> None:
        color = str(spec["color"])
        canvas.create_oval(cx - scale, cy + scale * 0.55, cx + scale, cy + scale * 1.05, fill="#020617", outline="")
        canvas.create_rectangle(cx - scale * 0.75, cy - scale * 0.15, cx + scale * 0.75, cy + scale * 0.75, fill=color, outline="#0f172a", width=2)
        canvas.create_rectangle(cx - scale * 0.55, cy - scale * 0.95, cx + scale * 0.55, cy - scale * 0.10, fill="#e5e7eb", outline="#0f172a", width=2)
        canvas.create_oval(cx - scale * 0.35, cy - scale * 0.65, cx - scale * 0.10, cy - scale * 0.40, fill="#38bdf8", outline="")
        canvas.create_oval(cx + scale * 0.10, cy - scale * 0.65, cx + scale * 0.35, cy - scale * 0.40, fill="#38bdf8", outline="")
        canvas.create_line(cx - scale * 0.75, cy + scale * 0.15, cx - scale * 1.05, cy + scale * 0.55, fill="#cbd5e1", width=2)
        canvas.create_line(cx + scale * 0.75, cy + scale * 0.15, cx + scale * 1.05, cy + scale * 0.55, fill="#cbd5e1", width=2)
