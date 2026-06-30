from __future__ import annotations

import copy
import heapq
import itertools
import math
import random
import time
from dataclasses import dataclass, field

from .config import BASE, ITEMS, ROBOTS, SCENARIOS, TILES


def clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def manhattan(a: tuple[int, int], b: tuple[int, int]) -> int:
    return abs(a[0] - b[0]) + abs(a[1] - b[1])


def ui_pos(pos: tuple[int, int] | None) -> str:
    if pos is None:
        return "-"
    if isinstance(pos, tuple) and len(pos) == 2:
        return f"({int(pos[0]) + 1}, {int(pos[1]) + 1})"
    return str(pos)


def ui_pos_list(points) -> str:
    return " -> ".join(ui_pos(pos) for pos in points)


BLIND_SEARCH_ALGORITHMS = {"BFS", "DFS", "IDS"}
INFORMED_VISUAL_ALGORITHMS = {"Greedy", "A*", "IDA*"}
LOCAL_SEARCH_ALGORITHMS = {"Hill Climbing", "Local Beam Search", "Simulated Annealing"}
COMPLEX_SEARCH_ALGORITHMS = {"AND-OR Search", "Conformant Search", "Belief-State AND-OR"}
CSP_SEARCH_ALGORITHMS = {"Backtracking", "Forward Checking", "AC-3"}
ADVERSARIAL_SEARCH_ALGORITHMS = {"Minimax", "Alpha-Beta", "Expectimax"}
VISUAL_SEARCH_ALGORITHMS = (
    BLIND_SEARCH_ALGORITHMS
    | INFORMED_VISUAL_ALGORITHMS
    | LOCAL_SEARCH_ALGORITHMS
    | COMPLEX_SEARCH_ALGORITHMS
    | CSP_SEARCH_ALGORITHMS
    | ADVERSARIAL_SEARCH_ALGORITHMS
)


DEFAULT_MEMORY_CAPACITY = 100
TRACE_LIMIT = 1200
IDA_STAR_NODE_LIMIT = 12000
BLIND_SEARCH_DIRECTIONS = ((1, 0), (0, 1), (-1, 0), (0, -1))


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


@dataclass
class Robot:
    spec: dict
    rid: int
    x: int = BASE[0]
    y: int = BASE[1]
    hp: int = 0
    battery: int = 0
    path: list[tuple[int, int]] = field(default_factory=list)
    target: tuple[int, int] | None = None
    carrying: bool = False
    deployed: bool = False
    alive: bool = True
    expanded: int = 0


    memory_capacity: int = 0
    memory_current: int = 0
    memory_peak: int = 0
    memory_last: int = 0
    memory_overflows: int = 0
    frontier_peak: int = 0
    search_cycles: int = 0
    ids_iterations: int = 0
    ida_iterations: int = 0
    ida_last_threshold: float = 0.0
    pruned_nodes: int = 0
    branch_cuts: int = 0
    last_search_note: str = ""
    recalcs: int = 0
    rescued: int = 0
    damage_taken: int = 0
    stuck_ticks: int = 0
    speed_boost: int = 0
    smoke_filter: bool = False
    status: str = "chờ lệnh"

    search_trace: list[tuple[int, int]] = field(default_factory=list)


    search_events: list[dict] = field(default_factory=list)
    search_index: int = 0
    search_goal: tuple[int, int] | None = None
    pending_path: list[tuple[int, int]] = field(default_factory=list)
    searching: bool = False


    csp_assignment_round: int = 0
    csp_assignment_note: str = ""
    csp_assignment_cost: float = 0.0

    csp_planning_method: str = ""


    csp_plan_queue: list[tuple[int, int]] = field(default_factory=list)
    csp_plan_done: list[tuple[int, int]] = field(default_factory=list)

    lrta_h: dict[tuple[tuple[int, int], tuple[int, int]], float] = field(default_factory=dict)


    primary_path: list[tuple[int, int]] = field(default_factory=list)
    backup_paths: list[dict] = field(default_factory=list)
    active_path_kind: str = "primary"
    active_backup_index: int | None = None
    invalidated_path: list[tuple[int, int]] = field(default_factory=list)
    last_collapse_pos: tuple[int, int] | None = None
    andor_phase: str = "idle"
    visual_pause_ticks: int = 0
    risk_check_pos: tuple[int, int] | None = None

    andor_confirmed_safe: set[tuple[int, int]] = field(default_factory=set)

    def __post_init__(self) -> None:
        self.hp = int(self.spec["hp"])
        self.battery = int(self.spec["battery"])
        self.memory_capacity = int(self.spec.get("memory", DEFAULT_MEMORY_CAPACITY))

    @property
    def label(self) -> str:
        return f"#{self.rid} {self.spec['name']}"

    @property
    def pos(self) -> tuple[int, int]:
        return (self.x, self.y)

    @property
    def speed(self) -> float:
        return float(self.spec["speed"]) + (0.65 if self.speed_boost > 0 else 0)


class MissionModel:

    def __init__(self) -> None:
        self.scenario_index = 0
        self.reset_counts: dict[int, int] = {}


        self.search_visual_speed_options = [0.5, 1.0, 2.0, 4.0, 8.0]
        self.search_visual_speed_index = 1
        self.reset(0)

    def reset(self, scenario_index: int | None = None, keep_layout: bool = False) -> None:
        previous_index = self.scenario_index
        if scenario_index is not None:
            self.scenario_index = scenario_index
        same_scenario = self.scenario_index == previous_index
        can_reuse_layout = (
            keep_layout
            and same_scenario
            and hasattr(self, "layout_map_snapshot")
            and hasattr(self, "layout_known_victims_snapshot")
            and hasattr(self, "layout_hidden_victims_snapshot")
        )

        self.scenario = SCENARIOS[self.scenario_index]
        self.scenario_name = str(self.scenario["name"])
        self.scenario_focus = str(self.scenario["focus"])
        self.mechanic = str(self.scenario.get("mechanic", "Search"))
        self.mission_seconds = int(self.scenario["time_seconds"])
        self.victims_required = int(self.scenario["victims_required"])
        self.allowed_algorithms = set(self.scenario.get("allowed_algorithms", [spec["algorithm"] for spec in ROBOTS]))
        self.allowed_robot_groups = set(self.scenario.get("allowed_robot_groups", []))
        self.ids_start_depth = int(self.scenario.get("ids_start_depth", 3))
        self.revealed: set[tuple[int, int]] = set()

        if can_reuse_layout:


            self.initial_known_victims = set(self.layout_known_victims_snapshot)
            self.initial_hidden_victims = set(self.layout_hidden_victims_snapshot)
            self.map = [row[:] for row in self.layout_map_snapshot]
            self.csp_tasks = copy.deepcopy(getattr(self, "layout_csp_tasks_snapshot", {}))
            replaying_same_layout = True
        else:

            self.reset_counts[self.scenario_index] = self.reset_counts.get(self.scenario_index, 0) + 1
            self.variant_id = self.reset_counts[self.scenario_index]


            base_map = self.strip_victim_markers([list(row) for row in self.scenario["map"]])
            self.initial_known_victims, self.initial_hidden_victims = self.build_variant_victims(base_map)
            self.map = self.build_variant_map(base_map)
            self.csp_tasks = self.build_variant_csp_tasks()
            self.layout_map_snapshot = [row[:] for row in self.map]
            self.layout_known_victims_snapshot = set(self.initial_known_victims)
            self.layout_hidden_victims_snapshot = set(self.initial_hidden_victims)
            self.layout_csp_tasks_snapshot = copy.deepcopy(self.csp_tasks)
            replaying_same_layout = False

        self.victims: set[tuple[int, int]] = set(self.initial_known_victims)
        self.hidden_victims: set[tuple[int, int]] = set(self.initial_hidden_victims)
        self.total_victims = len(self.initial_known_victims) + len(self.initial_hidden_victims)
        self.user_dangers: set[tuple[int, int]] = set()
        self.priority_target: tuple[int, int] | None = None
        self.csp_failures = 0


        self.csp_team_assignment_done = False
        self.csp_method_applied = False
        self.csp_assignment_round = 0
        self.csp_assignment_results: list[dict] = []
        self.csp_plan_table: list[dict] = []
        self.csp_last_waiting_count = 0


        default_csp_method = str(self.scenario.get("default_csp_method", ""))
        methods_for_scenario = [str(method) for method in self.scenario.get("csp_methods", list(CSP_SEARCH_ALGORITHMS))]
        if default_csp_method not in methods_for_scenario and methods_for_scenario:
            default_csp_method = methods_for_scenario[0]
        self.csp_selected_assignment_method = default_csp_method
        self.adversary = dict(self.scenario.get("adversary", {}))
        self.adversary_heat: dict[tuple[int, int], int] = {}
        self.adversary_plan: list[tuple[int, int]] = []


        self.adversary_probabilities: dict[tuple[int, int], float] = {}
        self.adversary_candidate_scores: dict[tuple[int, int], float] = {}
        self.adversary_worst_cell: tuple[int, int] | None = None
        self.level12_last_path_comparison: dict | None = None
        self.adversary_message = ""
        self.adversary_strikes = 0


        self.adversary_bot_pos: tuple[int, int] | None = self._adversary_config_pos()
        self.adversary_cast_target: tuple[int, int] | None = None
        self.adversary_cast_next_tile: str = "E"
        self.adversary_cast_countdown: int = 0
        self.adversary_beams: list[dict] = []
        self.adversary_blasts: dict[tuple[int, int], int] = {}


        self.level12_flow_pause: dict | None = None
        self.level12_forced_avoid_cells: set[tuple[int, int]] = set()
        self.level12_last_attack_cell: tuple[int, int] | None = None
        self.budget = int(self.scenario["budget"])
        self.inventory: list[Robot] = []
        self.active: list[Robot] = []
        self.finished: list[Robot] = []
        self.robot_counter = 1
        self.rescued_victims = 0
        self.lost_victims = 0
        self.running = False
        self.start_time = time.time()
        self.elapsed_offset = 0.0
        self.tick_count = 0

        self.collapse_markers: dict[tuple[int, int], int] = {}


        self.andor_pending_decision: dict | None = None
        if replaying_same_layout:
            self.message = f"Chơi lại {self.scenario_name} - giữ nguyên biến thể #{self.variant_id}: {self.scenario_focus}"
        else:
            self.message = f"{self.scenario_name} - biến thể #{self.variant_id}: {self.scenario_focus}"
        self.events: list[str] = []
        self.event_entries: list[dict] = []
        self.last_summary = ""
        if self.should_show_full_map():
            self._reveal_entire_map()
        else:
            self._reveal_area(BASE, int(self.scenario.get("reveal_radius", 4)))
            for victim in self.initial_known_victims:
                self._reveal_area(victim, 1)
            if self.adversary_bot_pos:

                self._reveal_area(self.adversary_bot_pos, int(self.adversary.get("reveal_radius", 2)))
        if self.is_adversarial():
            self.update_adversary_prediction()
        if replaying_same_layout:
            self.log(f"Chơi lại: {self.scenario_name} | Giữ nguyên biến thể #{self.variant_id}. {self.scenario_focus}")
            self.log(f"Bản đồ và vị trí nạn nhân được giữ nguyên để so sánh thuật toán.")
        else:
            self.log(f"Nhiệm vụ: {self.scenario_name} | Biến thể #{self.variant_id}. {self.scenario_focus}")
            self.log(f"Vị trí nạn nhân đã được random: {len(self.initial_known_victims)} hiện, {len(self.initial_hidden_victims)} ẩn.")
        status = self.special_status()
        if status:
            self.log(status)

    def replay_same_layout(self) -> None:
        self.reset(keep_layout=True)

    @property
    def robots(self) -> list[Robot]:


        return sorted(self.inventory + self.active + self.finished, key=lambda robot: robot.rid)

    @property
    def search_visual_speed(self) -> float:
        options = getattr(self, "search_visual_speed_options", [1.0])
        index = int(getattr(self, "search_visual_speed_index", 0))
        index = max(0, min(len(options) - 1, index))
        return float(options[index])

    def search_visual_speed_label(self) -> str:
        value = self.search_visual_speed
        return f"x{int(value)}" if float(value).is_integer() else f"x{value:g}"

    def adjust_search_visual_speed(self, direction: int = 1) -> float:
        options = getattr(self, "search_visual_speed_options", [0.5, 1.0, 2.0, 4.0, 8.0])
        if not options:
            options = [1.0]
            self.search_visual_speed_options = options
        index = int(getattr(self, "search_visual_speed_index", 0))
        step = int(direction) if int(direction) != 0 else 1
        index = max(0, min(len(options) - 1, index + step))
        self.search_visual_speed_index = index
        label = self.search_visual_speed_label()
        self.message = f"Tốc độ mở rộng node: {label}."
        self.log(f"Đã chỉnh tốc độ mở rộng node thành {label}.", "SPEED")
        return self.search_visual_speed

    def is_csp(self) -> bool:
        return self.mechanic == "CSP"

    def robot_spec_allowed(self, spec: dict) -> bool:
        if spec.get("algorithm") not in self.allowed_algorithms:
            return False
        if self.allowed_robot_groups and spec.get("group") not in self.allowed_robot_groups:
            return False
        return True

    def is_csp_robot(self, robot: Robot | None) -> bool:
        return bool(self.is_csp() and robot is not None and robot.spec.get("group") == "CSP")

    def csp_methods(self) -> list[str]:
        methods = self.scenario.get("csp_methods", list(CSP_SEARCH_ALGORITHMS))
        return [str(method) for method in methods]

    def selected_csp_assignment_method(self) -> str:
        methods = self.csp_methods()
        if not methods:
            return "CSP"
        chosen = str(getattr(self, "csp_selected_assignment_method", "") or "")
        if chosen not in methods:
            chosen = methods[0]
            self.csp_selected_assignment_method = chosen
        return chosen

    def cycle_csp_assignment_method(self, direction: int = 1) -> str:
        methods = self.csp_methods()
        if not self.is_csp() or not methods:
            self.message = "Màn hiện tại không có phương thức CSP để chọn."
            return ""
        if self.csp_team_assignment_done:
            chosen = self.selected_csp_assignment_method()
            self.message = f"Phương thức lập kế hoạch đã áp dụng là {chosen}; hãy Chơi lại/Reset nếu muốn đổi phương thức."
            self.log(self.message, "PLAN")
            return chosen
        current = self.selected_csp_assignment_method()
        idx = methods.index(current) if current in methods else 0
        idx = (idx + int(direction or 1)) % len(methods)
        self.csp_selected_assignment_method = methods[idx]
        self.message = f"Đã chọn phương thức lập kế hoạch CSP: {self.csp_selected_assignment_method}. Bấm ÁP DỤNG để hiện 3 robot, lập bảng kế hoạch rồi thực hiện."
        self.log(self.message, "PLAN")
        return self.csp_selected_assignment_method

    def robot_csp_method(self, robot: Robot | None) -> str:
        if robot is None:
            return ""

        return str(getattr(robot, "csp_planning_method", "") or self.selected_csp_assignment_method() or robot.spec.get("csp_planning_method", ""))

    def csp_display_label(self, robot: Robot | None = None, method: str | None = None) -> str:
        chosen = method or self.robot_csp_method(robot) or self.selected_csp_assignment_method()
        return f"{chosen} -> A*" if chosen else "CSP -> A*"

    def used_csp_methods(self) -> set[str]:
        used = {str(item.get("method", "")) for item in self.csp_assignment_results if item.get("method")}
        used.update(self.robot_csp_method(robot) for robot in self.robots if robot.rescued > 0 and self.robot_csp_method(robot))
        return {method for method in used if method}

    def is_adversarial(self) -> bool:
        return self.mechanic == "Adversarial"

    def should_show_full_map(self) -> bool:
        if bool(self.scenario.get("full_map_visible", False)):
            return True
        return bool(self.allowed_algorithms) and self.allowed_algorithms <= BLIND_SEARCH_ALGORITHMS

    def special_status(self) -> str:
        if self.is_csp():
            method = self.selected_csp_assignment_method()
            if self.csp_plan_table:
                compact = []
                for item in self.csp_plan_table[:4]:
                    robot = item.get("robot")
                    target = item.get("target")
                    if robot and isinstance(target, tuple):
                        compact.append(f"#{robot.rid}->{self.csp_task_label(target)}")
                if compact:
                    return f"CSP đã áp dụng phương thức {method}; bảng kế hoạch: " + " | ".join(compact) + "; robot thực hiện bằng A*."
            remaining = [self.csp_task_text(pos) for pos in self.victims if pos in self.csp_tasks]
            if not getattr(self, "csp_method_applied", False):
                return f"CSP: chọn Phương thức lập kế hoạch = {method}, rồi bấm ÁP DỤNG để hiện 3 robot và lập bảng kế hoạch."
            if not remaining:
                return "CSP: không còn ca ràng buộc đang hiển thị."
            return "CSP: " + " | ".join(sorted(remaining)[:4])
        if self.is_adversarial():
            pos = self.adversary_bot_pos
            target = self.adversary_cast_target
            cd = self.adversary_cast_countdown
            if pos and target:
                return f"Robot đối thủ tại {ui_pos(pos)}: đang nạp chiêu vào {ui_pos(target)}, còn {cd} tick. {self.adversary_message}"
            return self.adversary_message or "Robot đối thủ: đang quan sát robot và chuẩn bị vùng đe dọa."
        return ""

    def win_rule_text(self) -> str:
        rules = self.scenario.get("win_rules", {})
        return str(rules.get("text", f"Cứu đủ {self.victims_required} nạn nhân."))

    def mission_briefing_text(self) -> str:
        minutes = int(self.mission_seconds) // 60
        seconds = int(self.mission_seconds) % 60
        focus = str(self.scenario.get("focus", "Robot cứu hộ cần chọn chiến thuật phù hợp với địa hình."))
        mechanic_note = str(self.scenario.get("mechanic_note", "")).strip()
        allowed = ", ".join(sorted(self.allowed_algorithms))
        lines = [
            f"{self.scenario_name}",
            "",
            "BỐI CẢNH",
            focus,
            "",
            "NHIỆM VỤ",
            f"Cứu {self.victims_required}/{self.total_victims} nạn nhân trong {minutes:02d}:{seconds:02d}.",
            f"Robot được dùng: {allowed}.",
            "",
            "CÁCH THẮNG",
            self.win_rule_text(),
        ]
        if mechanic_note:
            lines.extend(["", "GỢI Ý CƠ CHẾ", mechanic_note])
        return "\n".join(lines)

    def rescue_algorithms(self) -> set[str]:
        return {robot.spec["algorithm"] for robot in self.robots if robot.rescued > 0}

    def total_robot_damage(self) -> int:
        return sum(robot.damage_taken for robot in self.robots)

    def total_recalcs(self) -> int:
        return sum(robot.recalcs for robot in self.robots)

    def total_search_cycles(self) -> int:
        return sum(robot.search_cycles for robot in self.robots)

    def max_robot_memory_peak(self) -> int:
        return max((robot.memory_peak for robot in self.robots), default=0)

    def robots_for_algorithm_metric(self, algorithm: str) -> list[Robot]:

        rescued = [robot for robot in self.robots if robot.spec["algorithm"] == algorithm and robot.rescued > 0]
        return rescued or [robot for robot in self.robots if robot.spec["algorithm"] == algorithm]

    def algorithm_metric_value(self, algorithm: str, metric: str) -> int:
        robots = self.robots_for_algorithm_metric(algorithm)
        if not robots:
            return 0
        if metric in {"branch_cuts", "pruned_nodes", "search_cycles", "ids_iterations", "ida_iterations", "memory_overflows"}:
            return sum(int(getattr(robot, metric, 0)) for robot in robots)
        if metric in {"memory_peak", "frontier_peak", "expanded", "damage_taken"}:
            return max(int(getattr(robot, metric, 0)) for robot in robots)
        return max(int(getattr(robot, metric, 0)) for robot in robots)

    def broken_count(self) -> int:
        return sum(1 for robot in self.finished if not robot.alive)

    def unmet_win_rules(self) -> list[str]:
        rules = self.scenario.get("win_rules", {})
        missing: list[str] = []
        rescue_algos = self.rescue_algorithms()
        required = set(rules.get("required_rescue_algorithms", set()))
        missing_algos = sorted(required - rescue_algos)
        if missing_algos:
            missing.append("thiếu robot cứu nạn bằng " + ", ".join(missing_algos))
        required_csp_methods = set(rules.get("required_csp_methods", set()))
        missing_csp_methods = sorted(required_csp_methods - self.used_csp_methods())
        if missing_csp_methods:
            missing.append("thiếu phương thức CSP " + ", ".join(missing_csp_methods))
        min_distinct = rules.get("min_distinct_rescue_algorithms")
        if min_distinct is not None and len(rescue_algos) < int(min_distinct):
            missing.append(f"cần it nhat {min_distinct} thuật toán khác nhau cứu nạn")
        max_robots = rules.get("max_robots")
        if max_robots is not None and len(self.robots) > int(max_robots):
            missing.append(f"chỉ được dùng tối đa {max_robots} robot")
        max_broken = rules.get("max_broken")
        if max_broken is not None and self.broken_count() > int(max_broken):
            missing.append(f"robot hỏng vượt giới hạn {max_broken}")
        max_recalcs = rules.get("max_recalcs")
        if max_recalcs is not None and self.total_recalcs() > int(max_recalcs):
            missing.append(f"tong so lần tinh lai duong vuot {max_recalcs}")
        max_memory = rules.get("max_robot_memory_peak")
        if max_memory is not None and self.max_robot_memory_peak() > int(max_memory):
            missing.append(f"RAM lập kế hoạch vượt {max_memory} node")
        max_cycles = rules.get("max_total_search_cycles")
        if max_cycles is not None and self.total_search_cycles() > int(max_cycles):
            missing.append(f"CPU/search cycles vượt {max_cycles}")
        metric_rules = rules.get("required_algorithm_metrics", {})
        for algorithm, conditions in metric_rules.items():
            robots = self.robots_for_algorithm_metric(algorithm)
            if not robots:
                missing.append(f"thiếu dữ liệu/chưa dùng {algorithm} cho mục tiêu thuật toán")
                continue
            for metric_name, expected in conditions.items():
                if metric_name.startswith("min_"):
                    metric = metric_name[4:]
                    value = self.algorithm_metric_value(algorithm, metric)
                    if value < int(expected):
                        missing.append(f"{algorithm} cần {metric}>={expected} để thể hiện lợi ích thuật toán")
                elif metric_name.startswith("max_"):
                    metric = metric_name[4:]
                    value = self.algorithm_metric_value(algorithm, metric)
                    if value > int(expected):
                        missing.append(f"{algorithm} cần {metric}<={expected} để thể hiện lợi ích thuật toán")
        max_ticks = rules.get("max_ticks")
        if max_ticks is not None and self.tick_count > int(max_ticks):
            missing.append(f"quá chậm: vượt {max_ticks} tick chạy")
        max_damage = rules.get("max_total_damage")
        if max_damage is not None and self.total_robot_damage() > int(max_damage):
            missing.append(f"tong sát thương robot vuot {max_damage}")
        min_budget = rules.get("min_budget")
        if min_budget is not None and self.budget < int(min_budget):
            missing.append(f"cần con it nhat {min_budget} tín dụng")
        max_lost = rules.get("max_lost_victims")
        if max_lost is not None and self.lost_victims > int(max_lost):
            missing.append(f"số nạn nhân mất vượt {max_lost}")
        max_csp = rules.get("max_csp_failures")
        if max_csp is not None and self.csp_failures > int(max_csp):
            missing.append(f"lỗi ràng buộc CSP vượt {max_csp}")
        max_ai = rules.get("max_adversary_strikes")
        if max_ai is not None and self.adversary_strikes > int(max_ai):
            missing.append(f"AI đã ra đòn quá {max_ai} lần")
        return missing

    def can_still_satisfy_win_rules(self) -> bool:
        if self.unmet_win_rules():
            remaining_possible = len(self.victims) + len(self.hidden_victims) + sum(1 for robot in self.active if robot.carrying)
            return remaining_possible > 0
        return True

    def irreversible_win_failures(self) -> list[str]:
        rules = self.scenario.get("win_rules", {})
        failures: list[str] = []
        checks = [
            ("max_robots", len(self.robots), "đã dùng quá số robot cho phép"),
            ("max_broken", self.broken_count(), "robot hỏng quá giới hạn"),
            ("max_recalcs", self.total_recalcs(), "tính lại đường quá nhiều"),
            ("max_robot_memory_peak", self.max_robot_memory_peak(), "RAM lập kế hoạch vượt giới hạn"),
            ("max_total_search_cycles", self.total_search_cycles(), "CPU/search cycles vượt giới hạn"),
            ("max_ticks", self.tick_count, "quá thời lượng chiến thuật"),
            ("max_total_damage", self.total_robot_damage(), "tổng sát thương quá cao"),
            ("max_lost_victims", self.lost_victims, "đã mất nạn nhân"),
            ("max_csp_failures", self.csp_failures, "đã vì phạm ràng buộc CSP"),
            ("max_adversary_strikes", self.adversary_strikes, "AI đã ra đòn quá nhiều"),
        ]
        for key, value, label in checks:
            if key in rules and value > int(rules[key]):
                failures.append(label)
        if "min_budget" in rules and self.budget < int(rules["min_budget"]) and self.rescued_victims >= self.victims_required:
            failures.append("không còn đủ ngân sách tối thiểu")
        return failures

    def csp_task_label(self, pos: tuple[int, int]) -> str:
        return str(self.csp_tasks.get(pos, {}).get("label", f"Nạn nhân {ui_pos(pos)}"))

    def csp_task_text(self, pos: tuple[int, int]) -> str:
        task = self.csp_tasks.get(pos, {})
        label = task.get("label", f"Nạn nhân {ui_pos(pos)}")
        methods = task.get("methods", task.get("algorithms", []))
        method_hint = "/".join(sorted(methods))
        extras = []
        if "min_scan" in task:
            extras.append(f"scan>={task['min_scan']}")
        if "min_strength" in task:
            extras.append(f"suc>={task['min_strength']}")
        if "max_damage" in task:
            extras.append(f"sát thương<={task['max_damage']}")
        if "max_route" in task:
            extras.append(f"duong<={task['max_route']}")
        if method_hint:
            extras.append(f"gợi ý PP:{method_hint}")
        suffix = f": {', '.join(extras)}" if extras else ": không có ràng buộc đặc biệt"
        return f"{label} {ui_pos(pos)}{suffix}"

    def allowed_robot_indices(self) -> list[int]:
        return [index for index, spec in enumerate(ROBOTS) if self.robot_spec_allowed(spec)]

    def strip_victim_markers(self, grid: list[list[str]]) -> list[list[str]]:
        cleaned = [row[:] for row in grid]
        for y, row in enumerate(cleaned):
            for x, tile in enumerate(row):
                if tile in {"V", "?"}:
                    cleaned[y][x] = "."
        return cleaned

    def build_variant_victims(self, base_map: list[list[str]]) -> tuple[set[tuple[int, int]], set[tuple[int, int]]]:
        known_count = len(self.scenario["known_victims"])
        hidden_count = len(self.scenario["hidden_victims"])
        total = known_count + hidden_count
        if total == 0:
            return set(), set()
        if bool(self.scenario.get("fixed_victims", False)):
            return set(self.scenario["known_victims"]), set(self.scenario["hidden_victims"])

        rng = random.Random(time.time_ns() ^ (self.scenario_index + 1) * 2683 ^ self.variant_id * 104729)
        candidates = self.victim_spawn_candidates(base_map)
        if len(candidates) < total:


            return set(self.scenario["known_victims"]), set(self.scenario["hidden_victims"])


        for min_gap in (4, 3, 2, 1):
            for _attempt in range(350):
                pool = candidates[:]
                rng.shuffle(pool)
                chosen: list[tuple[int, int]] = []
                for pos in pool:
                    if all(manhattan(pos, other) >= min_gap for other in chosen):
                        chosen.append(pos)
                        if len(chosen) == total:
                            break
                if len(chosen) == total and self.victim_layout_is_solvable(base_map, chosen):
                    known = set(chosen[:known_count])
                    hidden = set(chosen[known_count:])
                    return known, hidden


        for _attempt in range(350):
            chosen = rng.sample(candidates, total)
            if self.victim_layout_is_solvable(base_map, chosen):
                return set(chosen[:known_count]), set(chosen[known_count:])

        return set(self.scenario["known_victims"]), set(self.scenario["hidden_victims"])

    def victim_spawn_candidates(self, grid: list[list[str]]) -> list[tuple[int, int]]:
        candidates: list[tuple[int, int]] = []
        for y, row in enumerate(grid):
            for x, tile in enumerate(row):
                pos = (x, y)
                if pos == BASE or manhattan(pos, BASE) < 4:
                    continue
                if x <= 0 or y <= 0 or x >= len(row) - 1 or y >= len(grid) - 1:
                    continue
                info = TILES.get(tile, TILES["."])
                if info.get("blocked") or tile == "B":
                    continue
                if any(self.path_exists_on_map(grid, ROBOTS[index], pos) for index in self.allowed_robot_indices()):
                    candidates.append(pos)
        return candidates

    def victim_layout_is_solvable(self, grid: list[list[str]], victims: list[tuple[int, int]]) -> bool:
        if len(victims) < self.victims_required:
            return False
        reachable = 0
        for victim in victims:
            if any(self.path_exists_on_map(grid, ROBOTS[index], victim) for index in self.allowed_robot_indices()):
                reachable += 1
        return reachable >= self.victims_required

    def build_variant_csp_tasks(self) -> dict[tuple[int, int], dict]:
        source_tasks = self.scenario.get("csp_tasks", {})
        if not source_tasks:
            return {}
        remapped: dict[tuple[int, int], dict] = {}
        original_known = sorted(self.scenario["known_victims"])
        original_hidden = sorted(self.scenario["hidden_victims"])
        new_known = sorted(self.initial_known_victims)
        new_hidden = sorted(self.initial_hidden_victims)
        for old_pos, new_pos in zip(original_known, new_known):
            if old_pos in source_tasks:
                remapped[new_pos] = dict(source_tasks[old_pos])
        for old_pos, new_pos in zip(original_hidden, new_hidden):
            if old_pos in source_tasks:
                remapped[new_pos] = dict(source_tasks[old_pos])
        return remapped

    def build_variant_map(self, base_map: list[list[str]]) -> list[list[str]]:
        if bool(self.scenario.get("fixed_map", False)):
            return [row[:] for row in base_map]
        rng = random.Random(time.time_ns() ^ (self.scenario_index + 1) * 1009 ^ self.variant_id * 7919)
        locked = {BASE} | set(self.initial_known_victims) | set(self.initial_hidden_victims)
        for x, y in list(locked):
            for nx, ny in self.neighbors_for_map(base_map, (x, y)):
                if manhattan((x, y), (nx, ny)) <= 1:
                    locked.add((nx, ny))

        palette = self.variant_palette()
        candidates = [
            (x, y)
            for y, row in enumerate(base_map)
            for x, tile in enumerate(row)
            if 0 < x < len(row) - 1 and 0 < y < len(base_map) - 1 and (x, y) not in locked and tile != "B"
        ]
        floorish = [pos for pos in candidates if base_map[pos[1]][pos[0]] in {".", "r", "n", "S", "W", "E", "F", "x"}]

        for _attempt in range(80):
            candidate = [row[:] for row in base_map]
            rng.shuffle(floorish)
            changes = min(len(floorish), max(4, 5 + self.scenario_index + self.variant_id % 4))
            for pos in floorish[:changes]:
                x, y = pos
                candidate[y][x] = rng.choice(palette)
            if self.variant_is_solvable(candidate):
                return candidate

        fallback = [row[:] for row in base_map]
        for pos in floorish[: min(5, len(floorish))]:
            x, y = pos
            fallback[y][x] = "r"
        return fallback

    def variant_palette(self) -> list[str]:
        name = self.scenario_name
        if "Sàn Yếu" in name:


            return [".", ".", "x", "x", "x", "r", "n"]
        if "Ngập" in name:
            return [".", ".", "W", "W", "r", "n", "S"]
        if "AI" in name:
            return [".", ".", "E", "F", "n", "x", "r"]
        if "Khói Độc" in name:
            return [".", ".", "S", "S", "S", "r", "n"]
        if "Tín Hiệu" in name or "Mất Tín Hiệu" in name:
            return [".", ".", "S", "S", "r", "n", "#"]
        if "Bệnh Viện Sập" in name:
            return [".", ".", "x", "n", "r", "S", "#"]
        if "Thành Phố" in name or "Trung Tâm" in name:
            return [".", ".", "r", "x", "n", "W", "S"]
        if "Hầm Mỏ" in name or "Tầng Hầm" in name or "Mê Cung" in name or "Đường Hầm" in name:
            return [".", ".", "r", "r", "#", "n", "x"]
        if "Nhà Máy" in name:
            return [".", ".", "F", "S", "W", "r", "x"]
        return [".", ".", "r", "n", "S"]

    def variant_is_solvable(self, candidate: list[list[str]]) -> bool:
        victims = list(self.initial_known_victims) + list(self.initial_hidden_victims)
        if len(victims) < self.victims_required:
            return False
        reachable = 0
        for victim in victims:
            if any(self.path_exists_on_map(candidate, ROBOTS[index], victim) for index in self.allowed_robot_indices()):
                reachable += 1
        return reachable >= self.victims_required

    def path_exists_on_map(self, grid: list[list[str]], spec: dict, goal: tuple[int, int]) -> bool:
        frontier = [BASE]
        seen = {BASE}
        while frontier:
            current = frontier.pop(0)
            if current == goal:
                return True
            for nxt in self.neighbors_for_map(grid, current):
                if nxt not in seen and self.passable_on_map(grid, spec, nxt):
                    seen.add(nxt)
                    frontier.append(nxt)
        return False

    def passable_on_map(self, grid: list[list[str]], spec: dict, pos: tuple[int, int]) -> bool:
        x, y = pos
        if not (0 <= y < len(grid) and 0 <= x < len(grid[0])):
            return False
        info = TILES.get(grid[y][x], TILES["."])
        return not info.get("blocked") and int(spec["strength"]) >= int(info.get("strength_required", 0))

    def neighbors_for_map(self, grid: list[list[str]], pos: tuple[int, int]) -> list[tuple[int, int]]:
        x, y = pos
        return [
            (x + dx, y + dy)
            for dx, dy in ((1, 0), (-1, 0), (0, 1), (0, -1))
            if 0 <= x + dx < len(grid[0]) and 0 <= y + dy < len(grid)
        ]

    def log(
        self,
        text: str,
        event_type: str = "INFO",
        pos: tuple[int, int] | None = None,
        robot: Robot | None = None,
    ) -> None:
        self.events.append(text)
        self.event_entries.append(
            {
                "time": self._event_time_label(),
                "type": event_type,
                "text": text,
                "pos": pos,
                "robot_id": robot.rid if robot else None,
                "algorithm": robot.spec["algorithm"] if robot else "",
            }
        )

    def consume_events(self) -> list[str]:
        events = self.events[:]
        self.events.clear()
        return events

    def consume_event_entries(self) -> list[dict]:
        events = self.event_entries[:]
        self.event_entries.clear()
        return events

    def _event_time_label(self) -> str:
        elapsed = min(int(self.elapsed_seconds()), self.mission_seconds)
        return f"{elapsed // 60:02d}:{elapsed % 60:02d}"

    def elapsed_seconds(self) -> float:
        if self.running:
            return self.elapsed_offset + (time.time() - self.start_time)
        return self.elapsed_offset

    def toggle_running(self) -> None:
        if getattr(self, "andor_pending_decision", None):
            self.message = "AND-OR đang chờ bạn chọn outcome cho sàn yếu: AN TOÀN hoặc COLLAPSE."
            return
        if getattr(self, "level12_flow_pause", None):
            self.resolve_level12_flow_pause()
            return
        if self.running:
            self.elapsed_offset = self.elapsed_seconds()
            self.running = False
            self.message = "Nhiệm vụ tạm dừng."
        else:
            self.start_time = time.time()
            self.running = True
            self.message = "Nhiệm vụ đang chạy."

    def is_level12_step_flow(self) -> bool:
        return bool(self.is_adversarial() and self.adversary.get("step_flow", False))

    def pause_level12_flow(self, phase: str, robot: Robot | None, text: str, **data) -> None:
        if self.running:
            self.elapsed_offset = self.elapsed_seconds()
        self.running = False
        payload = {"phase": phase, "robot": robot, "robot_id": robot.rid if robot else None}
        payload.update(data)
        self.level12_flow_pause = payload
        self.message = text + "  Nhấn BẮT ĐẦU/TIẾP TỤC để sang bước kế tiếp."
        if robot:
            robot.status = f"Màn 12: tạm dừng pha {phase}"
        self.log(self.message, "AI", data.get("target") if isinstance(data.get("target"), tuple) else None, robot)

    def resolve_level12_flow_pause(self) -> None:
        pause = getattr(self, "level12_flow_pause", None)
        if not pause:
            return
        phase = pause.get("phase")
        robot = pause.get("robot")
        if robot is not None and robot not in self.active:
            robot = None
        self.level12_flow_pause = None

        if phase == "path_ready":
            if not robot or not robot.alive or not robot.path:
                self.start_time = time.time()
                self.running = True
                self.message = "Đường cũ không còn hợp lệ; tiếp tục mô phỏng."
                return
            candidates = self.level12_rank_path_targets(robot, list(robot.path))
            if not candidates:
                self.start_time = time.time()
                self.running = True
                self.message = "Boss không tìm được ô hợp lệ trên đường này; robot tiếp tục di chuyển."
                return


            max_targets = int(self.adversary.get("max_targets", 3) or 3)
            max_targets = max(1, min(3, max_targets))
            top_candidates = candidates[:max_targets]
            plan = [item[0] for item in top_candidates]
            probabilities = self.level12_candidate_probabilities(top_candidates)
            self.adversary_plan = plan
            self.adversary_probabilities = probabilities
            self.adversary_candidate_scores = {pos: score for pos, score, _reason in top_candidates}

            self.adversary_heat = {pos: max(1, 5 - i) for i, pos in enumerate(plan)}
            self.adversary_worst_cell = self.level12_worst_candidate(robot, plan)

            self.adversary_cast_target = max(plan, key=lambda pos: probabilities.get(pos, 0.0))


            self.adversary_cast_countdown = 0
            self.adversary_cast_next_tile = self.level12_next_attack_tile()
            self.level12_last_path_comparison = self.level12_compare_current_and_safe_paths(robot, list(robot.path))
            target = self.adversary_cast_target
            reason = dict((pos, reason) for pos, _score, reason in top_candidates).get(target, top_candidates[0][2])
            p_text = ", ".join(f"{ui_pos(pos)}: {int(round(probabilities.get(pos, 0.0) * 100))}%" for pos in plan)
            worst_text = f"; WORST={self.adversary_worst_cell}" if self.adversary_worst_cell else ""
            self.adversary_message = (
                f"{self.adversary.get('name', 'Robot đối thủ')} đọc đường đi của {robot.label}. "
                f"Xác suất đánh động: {p_text}{worst_text}."
            )
            self.pause_level12_flow(
                "boss_locked",
                robot,
                f"BƯỚC 2/4 - Boss tạo các ô có thể đánh theo xác suất động. Ô ngắm chính {ui_pos(target)}: {reason}",
                target=target,
                candidates=top_candidates,
                probabilities=probabilities,
                worst_cell=self.adversary_worst_cell,
                comparison=self.level12_last_path_comparison,
            )
            return

        if phase == "boss_locked":

            target = self.level12_sample_boss_target() or pause.get("target") or self.adversary_cast_target
            if robot and isinstance(target, tuple):
                self.level12_execute_boss_strike(robot, target)
                tile_name = "lửa" if self.map[target[1]][target[0]] == "F" else "điện rò"
                p = int(round(self.adversary_probabilities.get(target, 0.0) * 100))
                self.pause_level12_flow(
                    "boss_struck",
                    robot,
                    f"BƯỚC 3/4 - Boss bắn vào {ui_pos(target)} theo phân phối P={p}% và tạo {tile_name}. Đường cũ bị coi là không an toàn.",
                    target=target,
                    probabilities=dict(self.adversary_probabilities),
                    worst_cell=self.adversary_worst_cell,
                )
                return
            self.start_time = time.time()
            self.running = True
            return

        if phase == "boss_struck":
            target = pause.get("target")
            if robot and robot.alive:
                if isinstance(target, tuple):
                    self.level12_forced_avoid_cells.add(target)
                robot.path = []
                robot.pending_path = []
                robot.searching = False
                robot.recalcs += 1
                robot.status = "Màn 12: đang lập kế hoạch né ô boss vừa đánh"
                self.message = f"BƯỚC 4/4 - {robot.label} sẽ replan để né ô {ui_pos(target)}; lần này boss không tấn công lại cùng mục tiêu ngay."
            self.start_time = time.time()
            self.running = True
            return

        self.start_time = time.time()
        self.running = True

    def level12_begin_path_pause(self, robot: Robot) -> None:
        if not self.is_level12_step_flow():
            return
        if not robot or not robot.alive or robot.spec.get("algorithm") not in ADVERSARIAL_SEARCH_ALGORITHMS:
            return
        if robot.carrying or robot.target in {None, BASE} or not robot.path:
            return


        if getattr(robot, "level12_flow_attacked_target", None) == robot.target:
            return
        candidates = self.level12_rank_path_targets(robot, list(robot.path))
        if not candidates:
            return
        setattr(robot, "level12_flow_attacked_target", robot.target)
        self.level12_last_attack_cell = candidates[0][0]
        self.pause_level12_flow(
            "path_ready",
            robot,
            f"BƯỚC 1/4 - {robot.label} đã lập xong đường tới nạn nhân {ui_pos(robot.target)}. Hãy quan sát đường đi trước khi boss đọc route.",
            target=candidates[0][0],
            candidates=candidates,
        )

    def level12_rank_path_targets(self, robot: Robot, path: list[tuple[int, int]]) -> list[tuple[tuple[int, int], float, str]]:
        ranked: list[tuple[tuple[int, int], float, str]] = []
        if not path:
            return ranked
        total = max(1, len(path))
        for i, pos in enumerate(path):
            if pos in {BASE, robot.target}:
                continue
            if not self.adversary_can_threaten(pos):
                continue
            x, y = pos
            tile = self.map[y][x]
            walls = sum(1 for n in self.neighbors(pos) if self.map[n[1]][n[0]] == "#")
            score = 35.0

            score += (i / total) * 22.0
            if tile in {"n", "x", "W", "S", "r"}:
                score += 10.0
            if walls >= 2:
                score += 14.0

            score += self.level12_boss_impact_risk(robot, pos) * 0.18
            score += self.adversary_heat.get(pos, 0) * 2.0
            if self.adversary_bot_pos:
                score -= manhattan(self.adversary_bot_pos, pos) * 0.25
            reason_bits = ["nằm trên đường robot vừa lập"]
            if walls >= 2:
                reason_bits.append("điểm nghẽn")
            if tile in {"n", "x", "W", "S", "r"}:
                reason_bits.append(f"địa hình {TILES.get(tile, TILES['.'])['name'].lower()}")
            if i >= total * 0.55:
                reason_bits.append("chặn đoạn sau của route")
            ranked.append((pos, round(max(1.0, score), 1), ", ".join(reason_bits)))
        ranked.sort(key=lambda item: item[1], reverse=True)
        return ranked

    def level12_candidate_probabilities(self, candidates: list[tuple[tuple[int, int], float, str]]) -> dict[tuple[int, int], float]:
        if not candidates:
            return {}
        weights: dict[tuple[int, int], float] = {}

        min_score = min(score for _pos, score, _reason in candidates)
        for pos, score, _reason in candidates:
            weights[pos] = max(1.0, (score - min_score) + 8.0)
        total = sum(weights.values()) or 1.0
        return {pos: weights[pos] / total for pos in weights}

    def level12_boss_impact_risk(self, robot: Robot | None, pos: tuple[int, int], new_tile: str | None = None) -> float:
        x, y = pos
        current_tile = self.map[y][x]
        attack_tile = new_tile or self.level12_next_attack_tile()

        if robot is not None:
            damage = self.tile_damage(robot, attack_tile) * 4.0
            base_cost = self.tile_cost(robot, pos)
        else:
            damage = float(TILES.get(attack_tile, TILES["."]).get("damage", 0)) * 4.0
            base_cost = float(TILES.get(current_tile, TILES["."]).get("cost", 1))
        walls = sum(1 for n in self.neighbors(pos) if self.map[n[1]][n[0]] == "#")
        fire_near = sum(1 for n in self.neighbors(pos) if self.map[n[1]][n[0]] == "F")
        choke = 5.0 if walls >= 2 else 0.0
        bad_terrain = 4.0 if current_tile in {"n", "x", "W", "S", "r"} else 0.0
        return max(1.0, damage + base_cost + choke + bad_terrain + fire_near * 2.0)

    def level12_worst_candidate(self, robot: Robot | None, plan: list[tuple[int, int]]) -> tuple[int, int] | None:
        if not plan:
            return None
        return max(plan, key=lambda pos: self.level12_boss_impact_risk(robot, pos))

    def level12_expected_path_risk(self, robot: Robot, path: list[tuple[int, int]]) -> float:
        probs = getattr(self, "adversary_probabilities", {}) or {}
        if not path or not probs:
            return 0.0
        path_set = set(path)
        total = 0.0
        for pos, prob in probs.items():
            if pos in path_set:
                total += float(prob) * self.level12_boss_impact_risk(robot, pos)
        return total

    def level12_path_base_cost(self, robot: Robot, path: list[tuple[int, int]]) -> float:
        return sum(self.tile_cost(robot, pos) + self.tile_damage(robot, self.map[pos[1]][pos[0]]) * 2.0 for pos in path)

    def level12_compare_current_and_safe_paths(self, robot: Robot, path: list[tuple[int, int]]) -> dict:
        if not robot or not path:
            return {}
        current_move = self.level12_path_base_cost(robot, path)
        current_expected = self.level12_expected_path_risk(robot, path)
        current_total = current_move + current_expected
        blocked = set(getattr(self, "level12_forced_avoid_cells", set()))
        worst = self.level12_worst_candidate(robot, list(getattr(self, "adversary_plan", []) or []))
        alt_path: list[tuple[int, int]] = []
        if worst:
            blocked.add(worst)
            old = set(getattr(self, "level12_forced_avoid_cells", set()))
            self.level12_forced_avoid_cells = blocked
            try:
                alt_path = self.plan_path(robot, robot.target, count_expanded=False, mutate_execution_plan=False)
            finally:
                self.level12_forced_avoid_cells = old
        alt_move = self.level12_path_base_cost(robot, alt_path) if alt_path else 9999.0
        alt_expected = self.level12_expected_path_risk(robot, alt_path) if alt_path else 0.0
        alt_total = alt_move + alt_expected if alt_path else 9999.0
        chosen = "current" if current_total <= alt_total else "safe_alt"
        return {
            "current_move": round(current_move, 1),
            "current_expected": round(current_expected, 1),
            "current_total": round(current_total, 1),
            "alt_move": round(alt_move, 1) if alt_path else None,
            "alt_expected": round(alt_expected, 1) if alt_path else None,
            "alt_total": round(alt_total, 1) if alt_path else None,
            "chosen": chosen,
            "worst_cell": worst,
        }

    def level12_sample_boss_target(self) -> tuple[int, int] | None:
        plan = list(getattr(self, "adversary_plan", []) or [])
        probs = getattr(self, "adversary_probabilities", {}) or {}
        valid = [pos for pos in plan if self.adversary_can_threaten(pos)]
        if not valid:
            return None
        total = sum(max(0.0, float(probs.get(pos, 0.0))) for pos in valid)
        if total <= 0:
            return valid[0]
        roll = random.random() * total
        acc = 0.0
        for pos in valid:
            acc += max(0.0, float(probs.get(pos, 0.0)))
            if roll <= acc:
                return pos
        return valid[-1]

    def level12_next_attack_tile(self) -> str:
        return "F" if (self.adversary_strikes + self.tick_count) % 2 == 0 else "E"

    def level12_execute_boss_strike(self, robot: Robot, pos: tuple[int, int]) -> None:
        if not self.adversary_can_threaten(pos):
            return
        x, y = pos
        new_tile = self.level12_next_attack_tile()
        self.map[y][x] = new_tile
        self.adversary_strikes += 1
        self._reveal_area(pos, 1)
        source = self.adversary_bot_pos
        if source:
            self._reveal_area(source, int(self.adversary.get("reveal_radius", 2)))
            self.adversary_beams.append({"from": source, "to": pos, "ttl": int(self.adversary.get("beam_ttl", 14)), "tile": new_tile})
        self.adversary_blasts[pos] = int(self.adversary.get("blast_ttl", 18))
        self.level12_forced_avoid_cells.add(pos)
        if pos in robot.path or manhattan(robot.pos, pos) <= 2:
            robot.path = []
        name = self.adversary.get("name", "Robot đối thủ")
        skill = self.adversary.get("skill", "Phá Hoại Điện Từ")
        tile_name = "lửa" if new_tile == "F" else "điện rò"
        self.log(f"{name}: dùng {skill} vào {ui_pos(pos)}, tạo {tile_name}. {robot.label} phải replan né ô này.", "AI", pos, robot)
        self.adversary_message = f"{name} vừa bắn {ui_pos(pos)}; robot sẽ lập đường khác để né ô xấu nhất này."

    def buy_robot(self, shop_index: int) -> Robot | None:
        spec = ROBOTS[shop_index]
        if not self.robot_spec_allowed(spec):
            self.message = f"{spec['name']} chưa được mở khóa trong nhiệm vụ này."
            return None
        max_robots = self.scenario.get("win_rules", {}).get("max_robots")
        if max_robots is not None and len(self.robots) >= int(max_robots):
            self.message = f"Màn này chỉ cho dùng tối đa {max_robots} robot; không thể mua thêm."
            return None
        if self.budget < spec["cost"]:
            self.message = "Không đủ ngân sách để mua robot này."
            return None
        self.budget -= int(spec["cost"])
        robot = Robot(spec=spec, rid=self.robot_counter)


        robot.memory_capacity = int(self.scenario.get("memory_limit", DEFAULT_MEMORY_CAPACITY))
        self.robot_counter += 1
        self.inventory.append(robot)
        self.message = f"Đã mua {robot.spec['name']}."
        self.log(f"Mua: {robot.label} ({spec['algorithm']}) giá {spec['cost']}.", "BUY", robot=robot)
        return robot

    def deploy(self, robot: Robot | None, avoid_targets: set[tuple[int, int]] | None = None) -> bool:
        if not robot or robot not in self.inventory:
            self.message = "Hãy chọn robot sẵn sàng trong đội hình để xuất phát."
            return False
        max_robots = self.scenario.get("win_rules", {}).get("max_robots")
        if max_robots is not None and len(self.active) + len(self.finished) >= int(max_robots):
            self.message = f"Màn này chỉ cho triển khai tối đa {max_robots} robot."
            return False
        self.inventory.remove(robot)
        robot.deployed = True
        robot.x, robot.y = BASE
        robot.status = "đang tìm mục tiêu"
        self.active.append(robot)
        self._reveal_area(robot.pos, int(robot.spec["scan"]))
        if self.is_csp_robot(robot) and not self.csp_team_assignment_done:
            required = self.csp_assignment_robot_count()
            waiting = len([r for r in self.active if r.alive and not r.carrying and r.target is None and self.is_csp_robot(r)])
            self.message = f"Xuất phát: {robot.label}; đang chờ người chơi bấm ÁP DỤNG phương thức lập kế hoạch CSP ({waiting}/{required})."
            self.log(self.message, "DEPLOY", BASE, robot)
            robot.target = None
            robot.path = []
            robot.pending_path = []
            robot.searching = False
            return True
        self.assign_target(robot, avoid_targets=avoid_targets)
        if self.is_csp() and self.csp_team_assignment_done and self.csp_assignment_results:
            self.message = f"Xuất phát: {robot.label}. CSP đã có bảng kế hoạch; robot bắt đầu lập A*."
        else:
            self.message = f"Xuất phát: {robot.label} từ trạm cứu hộ."
        self.log(self.message, "DEPLOY", BASE, robot)
        return True

    def reserved_targets_for(self, robot: Robot | None = None) -> set[tuple[int, int]]:
        return {
            other.target
            for other in self.active
            if other is not robot and other.alive and not other.carrying and other.target not in (None, BASE)
        }

    def csp_assignment_robot_count(self) -> int:
        return max(1, int(self.scenario.get("csp_assignment_robots", 3)))

    def csp_ready_assignment_team(self) -> list[Robot]:
        if not self.is_csp():
            return []
        return sorted(
            [
                robot for robot in self.active
                if robot.alive
                and robot.deployed
                and not robot.carrying
                and not robot.searching
                and not robot.path
                and robot.target is None
                and self.is_csp_robot(robot)
            ],
            key=lambda robot: robot.rid,
        )

    def csp_assignment_method_bias(self, robot: Robot, target: tuple[int, int], path: list[tuple[int, int]], method: str) -> float:
        task = self.csp_tasks.get(target, {})
        strictness = len(task.get("methods", task.get("algorithms", []))) + len([k for k in ("min_scan", "min_strength", "max_damage", "max_route") if k in task])
        if method == "Backtracking":
            return 0.15 * len(path)
        if method == "Forward Checking":
            return self.csp_future_penalty(robot, target, method=method) * 0.25
        if method == "AC-3":
            return -6.0 * strictness
        return 0.0

    def csp_assignment_method_note(self, method: str, target: tuple[int, int] | None = None) -> str:
        if method == "Backtracking":
            return "Backtracking: thử gán từng robot-ca cho cả đội, quay lui nếu vi phạm ràng buộc; sau đó A* lập đường chạy."
        if method == "Forward Checking":
            return "Forward Checking: sau mỗi gán robot-ca, loại sớm phương án khiến các ca còn lại thiếu robot phù hợp."
        if method == "AC-3":
            return "AC-3: ưu tiên giữ nhất quán giữa robot-ca có ràng buộc chặt trước khi A* lập đường."
        return "CSP: chọn ca hợp lệ rồi dùng A* lập đường."

    def compute_csp_team_assignment(self, team: list[Robot], method: str | None = None) -> list[dict]:
        if not team:
            return []
        method = str(method or self.selected_csp_assignment_method())
        targets = [pos for pos in sorted(self.victims, key=lambda p: (p[1], p[0])) if pos in self.csp_tasks]
        targets += [pos for pos in sorted(self.victims, key=lambda p: (p[1], p[0])) if pos not in targets]
        targets = list(dict.fromkeys(targets))
        if len(targets) < len(team):
            return []

        option_groups: list[list[dict]] = []
        for robot in team:
            options: list[dict] = []
            for target in targets:
                reason = self.csp_violation_reason(robot, target, method=method)
                if reason:
                    continue
                path = self.plan_temp_path(robot, target)
                if robot.pos != target and not path:
                    continue
                base_cost = self.path_strategy_cost(robot, path) + len(path) * 0.25
                score = base_cost + self.csp_assignment_method_bias(robot, target, path, method)
                options.append({
                    "robot": robot,
                    "target": target,
                    "path": path,
                    "score": float(score),
                    "cost": float(base_cost),
                    "steps": len(path),
                    "method": method,
                    "task_text": self.csp_task_text(target),
                    "note": self.csp_assignment_method_note(method, target),
                })
            if not options:
                return []
            option_groups.append(options)

        best: tuple[float, list[dict]] | None = None
        for combo in itertools.product(*option_groups):
            assigned_targets = [item["target"] for item in combo]
            if len(set(assigned_targets)) != len(assigned_targets):
                continue
            total_score = sum(float(item["score"]) for item in combo)
            total_steps = sum(int(item["steps"]) for item in combo)


            key_score = total_score + total_steps * 0.01
            if best is None or key_score < best[0]:
                best = (key_score, [dict(item) for item in combo])
        return best[1] if best else []

    def csp_main_robot_specs(self) -> list[dict]:
        required = self.csp_assignment_robot_count()
        specs = [
            spec for spec in ROBOTS
            if spec.get("group") == "CSP" and spec.get("csp_role") == "main_robot"
        ]
        return specs[:required]

    def ensure_csp_main_robot_team(self) -> list[Robot]:
        team: list[Robot] = []
        used_ids: set[int] = set()
        specs = self.csp_main_robot_specs()
        for spec in specs:
            robot = next(
                (
                    r for r in self.robots
                    if r.rid not in used_ids and self.is_csp_robot(r) and r.spec.get("name") == spec.get("name")
                ),
                None,
            )
            if robot is None:
                robot = Robot(spec=spec, rid=self.robot_counter)
                robot.memory_capacity = int(self.scenario.get("memory_limit", DEFAULT_MEMORY_CAPACITY))
                self.robot_counter += 1
                self.log(f"Thiết lập: thêm {robot.label} vào đội CSP chính.", "BUY", BASE, robot)
            else:
                if robot in self.finished:
                    self.finished.remove(robot)
                if robot in self.inventory:
                    self.inventory.remove(robot)
                if robot in self.active:
                    self.active.remove(robot)
            used_ids.add(robot.rid)
            robot.deployed = True
            robot.alive = True
            robot.carrying = False
            robot.x, robot.y = BASE
            robot.target = None
            robot.path = []
            robot.pending_path = []
            robot.search_trace = []
            robot.search_events = []
            robot.search_index = 0
            robot.search_goal = None
            robot.searching = False
            robot.csp_plan_queue = []
            robot.csp_plan_done = []
            robot.csp_assignment_note = ""
            robot.csp_assignment_cost = 0.0
            robot.csp_planning_method = self.selected_csp_assignment_method()
            robot.status = "CSP: đã hiện trên bản đồ, chờ lập bảng kế hoạch"
            self.active.append(robot)
            team.append(robot)
            self._reveal_area(robot.pos, int(robot.spec["scan"]))
        team_ids = {robot.rid for robot in team}


        self.inventory = [robot for robot in self.inventory if not self.is_csp_robot(robot) or robot.rid in team_ids]
        self.active = [robot for robot in self.active if not self.is_csp_robot(robot) or robot.rid in team_ids]
        self.finished = [robot for robot in self.finished if not self.is_csp_robot(robot) or robot.rid in team_ids]
        return sorted(team, key=lambda r: r.rid)

    def csp_plan_targets(self) -> list[tuple[int, int]]:
        targets = list(self.victims)
        if self.priority_target in targets:
            targets = [self.priority_target] + [pos for pos in targets if pos != self.priority_target]
        else:
            targets = sorted(targets, key=lambda p: (p[1], p[0]))
        targets = list(dict.fromkeys(targets))
        mandatory = [pos for pos in targets if not bool(self.csp_tasks.get(pos, {}).get("optional", False))]
        optional = [pos for pos in targets if pos not in mandatory]
        return mandatory + optional

    def csp_temp_path_from(self, robot: Robot, start: tuple[int, int], goal: tuple[int, int]) -> list[tuple[int, int]]:
        old_x, old_y = robot.x, robot.y
        old_target = robot.target
        old_path = list(robot.path)
        old_pending = list(robot.pending_path)
        old_searching = robot.searching
        old_trace = list(robot.search_trace)
        old_events = list(robot.search_events)
        old_index = robot.search_index
        old_goal = robot.search_goal
        try:
            robot.x, robot.y = start
            robot.target = goal
            robot.path = []
            robot.pending_path = []
            robot.searching = False
            path = self.plan_path(robot, goal, count_expanded=False, mutate_execution_plan=False)
            return list(path)
        finally:
            robot.x, robot.y = old_x, old_y
            robot.target = old_target
            robot.path = old_path
            robot.pending_path = old_pending
            robot.searching = old_searching
            robot.search_trace = old_trace
            robot.search_events = old_events
            robot.search_index = old_index
            robot.search_goal = old_goal

    def csp_astar_step_cost(self, robot: Robot, pos: tuple[int, int]) -> float:
        tile = self.map[pos[1]][pos[0]]
        weak_floor_penalty = 8.0 if tile == "x" else 0.0
        return float(self.tile_cost(robot, pos)) + float(self.tile_damage(robot, tile)) * 1.8 + weak_floor_penalty

    def csp_astar_path_cost(self, robot: Robot, path: list[tuple[int, int]]) -> float:
        return sum(self.csp_astar_step_cost(robot, pos) for pos in path)

    def csp_battery_step_cost(self, robot: Robot, pos: tuple[int, int], carrying: bool = False) -> int:
        cost = int(max(1, math.ceil(self.tile_cost(robot, pos) * 0.8)))
        if carrying:
            cost += 1
        return cost

    def csp_battery_path_cost(self, robot: Robot, path: list[tuple[int, int]], carrying: bool = False) -> int:
        return sum(self.csp_battery_step_cost(robot, pos, carrying=carrying) for pos in path)

    def csp_battery_reserve(self) -> int:
        return int(self.scenario.get("csp_battery_reserve", 8))

    def csp_trip_option(self, robot: Robot, target: tuple[int, int], method: str) -> dict | None:
        reason = self.csp_violation_reason(robot, target, method=method)
        if reason:
            return None


        path_to = self.csp_temp_path_from(robot, BASE, target)
        if BASE != target and not path_to:
            return None
        path_home = self.csp_temp_path_from(robot, target, BASE)
        if target != BASE and not path_home:
            return None

        astar_cost_to = self.csp_astar_path_cost(robot, path_to)
        astar_cost_home = self.csp_astar_path_cost(robot, path_home)
        astar_total = astar_cost_to + astar_cost_home
        battery_to = self.csp_battery_path_cost(robot, path_to, carrying=False)
        battery_home = self.csp_battery_path_cost(robot, path_home, carrying=True)
        battery_need = battery_to + battery_home
        reserve = self.csp_battery_reserve()
        if battery_need + reserve > int(robot.battery):
            return None

        steps = len(path_to) + len(path_home)
        battery_left = int(robot.battery) - battery_need


        score = astar_total + self.csp_assignment_method_bias(robot, target, path_to, method)


        score += max(0, reserve * 3 - battery_left) * 1.25

        task = self.csp_tasks.get(target, {})
        strictness = len(task.get("methods", task.get("algorithms", []))) + len([k for k in ("min_scan", "min_strength", "max_damage", "max_route") if k in task])
        return {
            "robot": robot,
            "target": target,
            "path": path_to,
            "return_path": path_home,
            "score": float(score),
            "cost": float(astar_total),
            "astar_cost": float(astar_total),
            "cost_to": float(astar_cost_to),
            "cost_home": float(astar_cost_home),
            "battery_need": int(battery_need),
            "battery_to": int(battery_to),
            "battery_home": int(battery_home),
            "battery_left": int(battery_left),
            "battery_reserve": int(reserve),
            "steps": int(steps),
            "steps_to": len(path_to),
            "steps_home": len(path_home),
            "method": method,
            "task_text": self.csp_task_text(target),
            "note": self.csp_assignment_method_note(method, target),
            "strictness": strictness,
            "route_text": f"A*: {ui_pos(BASE)} -> {ui_pos(target)} -> {ui_pos(BASE)}",
        }

    def compute_csp_rescue_plan(self, team: list[Robot], method: str | None = None) -> list[dict]:
        method = str(method or self.selected_csp_assignment_method())
        targets = self.csp_plan_targets()
        required_count = min(len(targets), max(1, int(getattr(self, "victims_required", len(targets)) or len(targets))))
        if not team or not targets or required_count <= 0:
            return []

        target_options: list[tuple[tuple[int, int], list[dict]]] = []
        for target in targets:
            options: list[dict] = []
            for robot in team:
                option = self.csp_trip_option(robot, target, method)
                if option is not None:
                    options.append(option)


            if options:
                target_options.append((target, options))
        if len(target_options) < required_count:
            return []


        order_indices = list(range(len(target_options)))
        if method == "Forward Checking":
            order_indices.sort(key=lambda i: (len(target_options[i][1]), target_options[i][0][1], target_options[i][0][0]))
        elif method == "AC-3":
            order_indices.sort(key=lambda i: (-max(int(opt.get("strictness", 0)) for opt in target_options[i][1]), len(target_options[i][1]), target_options[i][0][1], target_options[i][0][0]))
        else:
            order_indices.sort(key=lambda i: (target_options[i][0][1], target_options[i][0][0]))

        candidate_target_orders = []
        for combo_indices in itertools.combinations(order_indices, required_count):
            ordered_combo = list(combo_indices)
            candidate_target_orders.append(ordered_combo)

        best: tuple[float, list[dict]] | None = None
        all_target_set = {target for target, _opts in target_options}
        for chosen_indices in candidate_target_orders:
            ordered_option_groups = [target_options[i][1] for i in chosen_indices]
            chosen_targets = [target_options[i][0] for i in chosen_indices]
            skipped_targets = all_target_set - set(chosen_targets)
            skipped_mandatory = sum(1 for pos in skipped_targets if not bool(self.csp_tasks.get(pos, {}).get("optional", False)))
            skipped_optional = sum(1 for pos in skipped_targets if bool(self.csp_tasks.get(pos, {}).get("optional", False)))
            for combo in itertools.product(*ordered_option_groups):
                load_count: dict[int, int] = {robot.rid: 0 for robot in team}
                load_cost: dict[int, float] = {robot.rid: 0.0 for robot in team}
                load_battery: dict[int, int] = {robot.rid: 0 for robot in team}
                rows: list[dict] = []
                feasible = True
                reserve = self.csp_battery_reserve()
                for item in combo:
                    robot = item["robot"]
                    load_count[robot.rid] += 1
                    load_cost[robot.rid] += float(item["cost"])
                    load_battery[robot.rid] += int(item.get("battery_need", 0))
                    if load_battery[robot.rid] + reserve > int(robot.battery):


                        feasible = False
                        break
                    rows.append(dict(item))
                if not feasible:
                    continue

                total_cost = sum(float(item["cost"]) for item in rows)
                max_cost = max(load_cost.values()) if load_cost else 0.0
                max_battery = max(load_battery.values()) if load_battery else 0
                count_spread = max(load_count.values()) - min(load_count.values()) if load_count else 0
                battery_left = {robot.rid: int(robot.battery) - load_battery[robot.rid] for robot in team}
                battery_spread = max(battery_left.values()) - min(battery_left.values()) if battery_left else 0
                low_battery_penalty = sum(max(0, reserve * 2 - left) * 2.0 for left in battery_left.values())

                skip_penalty = skipped_mandatory * 1000 + skipped_optional * 25

                if method == "Backtracking":
                    score = total_cost + max_cost * 0.12 + count_spread * 10 + max_battery * 0.10 + battery_spread * 0.06 + low_battery_penalty + skip_penalty
                elif method == "Forward Checking":

                    score = total_cost + max_cost * 0.2 + count_spread * 18 + max_battery * 0.18 + battery_spread * 0.10 + low_battery_penalty + skip_penalty
                elif method == "AC-3":

                    strict_bonus = sum(float(item.get("strictness", 0)) * int(item["robot"].spec.get("strength", 1)) for item in rows)
                    score = total_cost + max_cost * 0.16 + count_spread * 12 + max_battery * 0.12 + battery_spread * 0.08 + low_battery_penalty + skip_penalty - strict_bonus * 1.5
                else:
                    score = total_cost + max_cost * 0.15 + max_battery * 0.12 + battery_spread * 0.08 + low_battery_penalty + skip_penalty
                if best is None or score < best[0]:
                    best = (score, rows)
        if best is None:
            return []

        chosen_rows = best[1]


        per_robot_seq: dict[int, int] = {robot.rid: 0 for robot in team}
        per_robot_battery_used: dict[int, int] = {robot.rid: 0 for robot in team}
        plan_rows: list[dict] = []
        for global_order, row in enumerate(chosen_rows, start=1):
            robot = row["robot"]
            per_robot_seq[robot.rid] += 1
            per_robot_battery_used[robot.rid] += int(row.get("battery_need", 0))
            row = dict(row)
            row["global_order"] = global_order
            row["sequence"] = per_robot_seq[robot.rid]
            row["battery_used_total"] = per_robot_battery_used[robot.rid]
            row["battery_left_after"] = int(robot.battery) - per_robot_battery_used[robot.rid]
            plan_rows.append(row)
        plan_rows.sort(key=lambda item: (int(item["global_order"]), item["robot"].rid))
        return plan_rows

    def assign_next_csp_planned_target(self, robot: Robot, initial: bool = False) -> bool:
        if not self.is_csp_robot(robot):
            return False
        queue = list(getattr(robot, "csp_plan_queue", []) or [])
        while queue and queue[0] not in self.victims and queue[0] not in self.hidden_victims:
            done = queue.pop(0)
            if done not in getattr(robot, "csp_plan_done", []):
                robot.csp_plan_done.append(done)
        robot.csp_plan_queue = queue
        if not queue:
            return False
        target = queue[0]
        robot.target = target
        robot.path = []
        robot.pending_path = []
        robot.searching = False
        planned = self.plan_path(robot, target)
        label = self.csp_display_label(robot)
        if robot.searching:
            robot.status = f"{label}: theo bảng kế hoạch, đang lập A* tới {self.csp_task_label(target)}"
        else:
            robot.path = planned
            robot.status = f"{label}: thực hiện kế hoạch tới {self.csp_task_label(target)}" if planned else "CSP: không tìm thấy đường trong bảng kế hoạch"
        if initial:
            self.log(f"{robot.label}: nhận nhiệm vụ đầu tiên trong bảng kế hoạch -> {self.csp_task_label(target)}.", "PLAN", target, robot)
        return True

    def apply_csp_planning_method(self) -> bool:
        if not self.is_csp():
            self.message = "Màn hiện tại không dùng phương thức lập kế hoạch CSP."
            return False
        method = self.selected_csp_assignment_method()
        if self.csp_team_assignment_done:
            self.message = f"Đã áp dụng phương thức {method}; bảng kế hoạch đang được thực hiện. Chơi lại/Reset để lập lại."
            self.log(self.message, "PLAN")
            return False
        team = self.ensure_csp_main_robot_team()
        assignments = self.compute_csp_rescue_plan(team, method=method)
        if not assignments:
            self.message = f"CSP: chưa lập được bảng kế hoạch bằng {method}; thử đổi phương thức hoặc reset bản đồ."
            for robot in team:
                robot.status = "CSP: chưa có bảng kế hoạch hợp lệ"
            self.log(self.message, "CONSTRAINT")
            return False

        self.csp_method_applied = True
        self.csp_team_assignment_done = True
        self.csp_assignment_round += 1
        self.csp_assignment_results = assignments
        self.csp_plan_table = assignments

        for robot in team:
            robot.csp_planning_method = method
            robot.csp_assignment_round = self.csp_assignment_round
            robot.csp_plan_queue = [item["target"] for item in assignments if item["robot"] is robot]
            robot.csp_plan_done = []
            robot.csp_assignment_cost = sum(float(item.get("cost", 0.0)) for item in assignments if item["robot"] is robot)
            robot.csp_assignment_note = self.csp_assignment_method_note(method)
            robot.status = f"CSP: đã có {len(robot.csp_plan_queue)} nhiệm vụ trong bảng kế hoạch"

        header = f"BẢNG KẾ HOẠCH CSP vòng {self.csp_assignment_round}: phương thức lập kế hoạch = {method}; 3 robot chính thực hiện bằng A*."
        self.log(header, "PLAN")
        for row in assignments:
            robot = row["robot"]
            target = row["target"]
            self.log(
                f"  {row['global_order']}. {robot.label} | lượt robot {row['sequence']} | {row['task_text']} tại {ui_pos(target)} | "
                f"route {row['route_text']} | A* cost {row['cost']:.1f} "
                f"(đi {row['cost_to']:.1f} + về {row['cost_home']:.1f}) | "
                f"pin cần {row.get('battery_need', 0)}; còn sau lượt {row.get('battery_left_after', row.get('battery_left', 0))} | "
                f"bước {row['steps_to']} + {row['steps_home']}.",
                "ASSIGN",
                target,
                robot,
            )

        for robot in team:
            self.assign_next_csp_planned_target(robot, initial=True)

        compact = "; ".join(f"#{row['robot'].rid}:{row['sequence']}->{self.csp_task_label(row['target'])}" for row in assignments)
        self.message = f"Đã áp dụng {method}. Bảng kế hoạch đã lập: {compact}. Robot đang lập A* rồi thực hiện theo kế hoạch."
        self.running = True
        self.start_time = time.time() - float(getattr(self, "elapsed_offset", 0.0))
        return True

    def try_csp_team_assignment(self, force: bool = False) -> bool:
        if not self.is_csp():
            return False
        if self.csp_team_assignment_done and not force:
            return False
        required = self.csp_assignment_robot_count()
        ready = self.csp_ready_assignment_team()
        if len(ready) < required:
            for robot in ready:
                robot.status = f"CSP: chờ đủ {required} robot để phân công ({len(ready)}/{required})"
            self.csp_last_waiting_count = len(ready)
            return False

        team = ready[:required]
        method = self.selected_csp_assignment_method()
        assignments = self.compute_csp_team_assignment(team, method=method)
        if not assignments:
            for robot in team:
                robot.status = "CSP: chưa tìm được phân công hợp lệ cho đội"
            self.message = f"CSP: chưa tìm được phân công hợp lệ bằng {method}; hãy đổi phương thức CSP hoặc đánh dấu ưu tiên khác."
            self.log(self.message, "CONSTRAINT")
            return False

        self.csp_assignment_round += 1
        self.csp_team_assignment_done = True
        self.csp_assignment_results = assignments
        header = f"KẾT QUẢ PHÂN CÔNG CSP vòng {self.csp_assignment_round}: dùng MỘT phương thức {method} để phân công {len(assignments)} robot chính; sau đó từng robot mới lập kế hoạch A*."
        self.log(header, "PLAN")
        for index, item in enumerate(assignments, start=1):
            robot = item["robot"]
            target = item["target"]
            robot.target = target
            robot.path = []
            robot.pending_path = []
            robot.searching = False
            robot.csp_assignment_round = self.csp_assignment_round
            robot.csp_planning_method = str(item.get("method", ""))
            robot.csp_assignment_note = str(item.get("note", ""))
            robot.csp_assignment_cost = float(item.get("cost", 0.0))
            line = (
                f"  {index}. {robot.label} [Phân công:{method} -> A*] -> "
                f"{item['task_text']} tại {ui_pos(target)}; chi phí dự kiến {item['cost']:.1f}, "
                f"{item['steps']} bước. {item['note']}"
            )
            self.log(line, "ASSIGN", target, robot)

        for item in assignments:
            robot = item["robot"]
            target = item["target"]
            planned = self.plan_path(robot, target)
            label = self.csp_display_label(robot)
            if robot.searching:
                robot.status = f"{label}: đã nhận ca, đang lập kế hoạch tới {ui_pos(target)}"
            else:
                robot.path = planned
                robot.status = f"{label}: kế hoạch xong, bắt đầu chạy" if planned else "CSP: không tìm thấy đường sau phân công"
        compact = "; ".join(f"#{item['robot'].rid}->{self.csp_task_label(item['target'])}" for item in assignments)
        self.message = f"Đã phân công CSP bằng {method}: {compact}. Bây giờ từng robot lập A* theo chi phí rồi mới di chuyển."
        return True

    def create_wave(self) -> list[Robot]:
        max_robots = self.scenario.get("win_rules", {}).get("max_robots")
        limit = min(4, len(self.inventory))
        if max_robots is not None:
            remaining_slots = max(0, int(max_robots) - len(self.active) - len(self.finished))
            limit = min(limit, remaining_slots)
        if self.is_csp() and not self.csp_team_assignment_done:
            waiting = len(self.csp_ready_assignment_team())
            needed = max(0, self.csp_assignment_robot_count() - waiting)
            if needed > 0:
                limit = min(limit, needed)
        wave = list(self.inventory[:limit])
        reserved = self.reserved_targets_for()
        deployed: list[Robot] = []
        for robot in wave:
            if self.deploy(robot, avoid_targets=reserved):
                deployed.append(robot)
                if robot.target and robot.target != BASE:
                    reserved.add(robot.target)
        if deployed:
            if self.is_csp() and self.csp_assignment_results:
                compact = "; ".join(f"#{item['robot'].rid}->{self.csp_task_label(item['target'])}" for item in self.csp_assignment_results[:3])
                self.message = f"Tạo đợt CSP: đã thả {len(deployed)} robot; bảng kế hoạch đã có: {compact}. Các robot đang lập A*."
            else:
                self.message = f"Tạo đợt: đã thả {len(deployed)} robot theo đợt."
            if len(deployed) < len(self.inventory) + len(deployed) and max_robots is not None:
                self.message += f" Giới hạn màn: tối đa {max_robots} robot."
            self.log(self.message, "DEPLOY")
        else:
            self.message = "Không có robot sẵn sàng để tạo đợt cứu hộ."
        return deployed

    def recall(self, robot: Robot | None) -> bool:
        if not robot or robot not in self.active:
            self.message = "Hãy chọn robot đang hoạt động để thu hồi."
            return False
        robot.carrying = False
        robot.target = BASE
        robot.path = self.plan_path(robot, BASE)
        robot.status = "đang quay về trạm"
        robot.recalcs += 1
        self.log(f"Thu hồi: {robot.label} quay về trạm.", "RECALL", robot.pos, robot)
        return True

    def retarget(self, robot: Robot | None) -> bool:
        if not robot or robot not in self.active:
            self.message = "Hãy chọn robot đang hoạt động để đổi mục tiêu."
            return False
        pending = getattr(self, "andor_pending_decision", None)
        if pending:
            self.message = "AND-OR đang chờ chọn Safe/Collapse; hãy xử lý outcome trước khi đổi mục tiêu."
            return False
        if robot.carrying:
            self.message = f"{robot.label} đang chở nạn nhân; hãy đưa về trạm trước khi đổi mục tiêu."
            self.log(self.message, "REPLAN", robot.pos, robot)
            return False

        old_target = robot.target


        robot.path = []
        robot.search_trace = []
        robot.search_events = []
        robot.search_index = 0
        robot.search_goal = None
        robot.pending_path = []
        robot.searching = False

        occupied_targets = self.reserved_targets_for(robot)
        self.assign_target(robot, force=True, avoid_target=old_target, avoid_targets=occupied_targets)
        if robot.target != old_target:
            self.message = f"Đổi mục tiêu: {robot.label} từ {ui_pos(old_target)} sang {ui_pos(robot.target)}."
            self.log(self.message, "REPLAN", robot.target or robot.pos, robot)
            return True

        self.message = f"{robot.label} đã tính lại đường nhưng không có mục tiêu khác để đổi."
        self.log(self.message, "REPLAN", robot.target or robot.pos, robot)
        return False

    def mark_danger(self, pos: tuple[int, int]) -> None:
        if pos in self.user_dangers:
            self.user_dangers.remove(pos)
            self.message = f"Đã bỏ đánh dấu nguy hiểm tại {ui_pos(pos)}."
        else:
            self.user_dangers.add(pos)
            self.message = f"Đã đánh dấu nguy hiểm tại {ui_pos(pos)}; A*/IDA*/AND-OR/Belief sẽ né hơn."

    def mark_priority(self, pos: tuple[int, int]) -> None:
        if pos in self.victims:
            self.priority_target = pos
            self.message = f"Nạn nhân ưu tiên: {ui_pos(pos)}."
            for robot in self.active:
                if not robot.carrying:
                    self.assign_target(robot, force=True)
        else:
            self.message = "Ô này chưa có nạn nhân đã biết."

    def inspect_cell(self, pos: tuple[int, int]) -> str:
        x, y = pos
        tile = self.map[y][x]
        visible = pos in self.revealed
        victim_text = " | có nạn nhân" if pos in self.victims else ""
        if self.is_csp() and pos in self.csp_tasks:
            victim_text += f" | {self.csp_task_text(pos)}"
        if self.is_adversarial():
            if pos == self.adversary_bot_pos:
                victim_text += f" | robot đối thủ {self.adversary.get('name', 'Factory Saboteur')}"
            if pos == self.adversary_cast_target:
                victim_text += " | ô boss đang CAST"
            if pos in self.adversary_heat:
                victim_text += f" | AI đe dọa mức {self.adversary_heat[pos]}"
        self.message = f"Ô {ui_pos(pos)}: {TILES.get(tile, TILES['.'])['name'] if visible else 'Chưa khám phá'}{victim_text}."
        return self.message

    def mission_checklist(self) -> list[dict]:
        rules = self.scenario.get("win_rules", {})
        items = [
            {
                "label": f"Cứu {self.victims_required}/{self.total_victims} nan nhan",
                "progress": f"{self.rescued_victims}/{self.victims_required}",
                "done": self.rescued_victims >= self.victims_required,
            }
        ]
        required = sorted(set(rules.get("required_rescue_algorithms", set())))
        if required:
            used = self.rescue_algorithms()
            done_count = sum(1 for algo in required if algo in used)
            items.append(
                {
                    "label": "Dùng " + " / ".join(required),
                    "progress": f"{done_count}/{len(required)}",
                    "done": done_count >= len(required),
                }
            )
        required_csp_methods = sorted(set(rules.get("required_csp_methods", set())))
        if required_csp_methods:
            used_methods = self.used_csp_methods()
            done_count = sum(1 for method in required_csp_methods if method in used_methods)
            items.append(
                {
                    "label": "Dùng phương thức " + " / ".join(required_csp_methods),
                    "progress": f"{done_count}/{len(required_csp_methods)}",
                    "done": done_count >= len(required_csp_methods),
                }
            )
        if self.is_csp():
            selected_method = self.selected_csp_assignment_method()
            items.append(
                {
                    "label": f"Chọn PP lập kế hoạch CSP: {selected_method}",
                    "progress": "đã chọn" if not self.csp_team_assignment_done else "đã áp dụng",
                    "done": True,
                }
            )
            plan_total = max(1, len(getattr(self, "csp_plan_table", []) or self.csp_plan_targets()))
            planned = len(getattr(self, "csp_plan_table", []) or [])
            items.append(
                {
                    "label": "Lập bảng kế hoạch theo từng nạn nhân",
                    "progress": f"{planned}/{plan_total}",
                    "done": self.csp_team_assignment_done and planned >= plan_total,
                }
            )
        if "max_recalcs" in rules:
            limit = int(rules["max_recalcs"])
            items.append(
                {
                    "label": f"Không quá {limit} lần tinh lai",
                    "progress": f"{self.total_recalcs()}/{limit}",
                    "done": self.total_recalcs() <= limit,
                }
            )
        if "min_distinct_rescue_algorithms" in rules:
            need = int(rules["min_distinct_rescue_algorithms"])
            used_count = len(self.rescue_algorithms())
            items.append(
                {
                    "label": f"Ít nhất {need} thuật toán cứu nạn",
                    "progress": f"{used_count}/{need}",
                    "done": used_count >= need,
                }
            )
        if "max_total_damage" in rules:
            limit = int(rules["max_total_damage"])
            items.append(
                {
                    "label": f"Sát thương toàn đội <= {limit}",
                    "progress": f"{self.total_robot_damage()}/{limit}",
                    "done": self.total_robot_damage() <= limit,
                }
            )
        if "max_broken" in rules:
            limit = int(rules["max_broken"])
            items.append(
                {
                    "label": "Không robot nào hỏng" if limit == 0 else f"Robot hỏng tối đa {limit}",
                    "progress": f"{self.broken_count()}/{limit}",
                    "done": self.broken_count() <= limit,
                }
            )
        if "min_budget" in rules:
            need = int(rules["min_budget"])
            items.append(
                {
                    "label": f"Còn lại ít nhất {need} tín dụng",
                    "progress": f"{self.budget}/{need}",
                    "done": self.budget >= need,
                }
            )
        if "max_csp_failures" in rules:
            limit = int(rules["max_csp_failures"])
            items.append(
                {
                    "label": f"Không quá {limit} loi CSP",
                    "progress": f"{self.csp_failures}/{limit}",
                    "done": self.csp_failures <= limit,
                }
            )
        if "max_adversary_strikes" in rules:
            limit = int(rules["max_adversary_strikes"])
            items.append(
                {
                    "label": f"AI đánh tối đa {limit} lần",
                    "progress": f"{self.adversary_strikes}/{limit}",
                    "done": self.adversary_strikes <= limit,
                }
            )
        return items[:5]

    def csp_violation_reason(self, robot: Robot, target: tuple[int, int], method: str | None = None) -> str | None:
        task = self.csp_tasks.get(target)
        if not task:
            return None
        chosen_method = method or self.robot_csp_method(robot)
        allowed = set(task.get("methods", task.get("algorithms", [])))


        _method_is_preferred = bool(chosen_method and chosen_method in allowed)
        if int(robot.spec["scan"]) < int(task.get("min_scan", 0)):
            return f"cần scan >= {task['min_scan']}"
        if int(robot.spec["strength"]) < int(task.get("min_strength", 0)):
            return f"cần sức kéo >= {task['min_strength']}"
        route = [] if robot.pos == target else self.plan_path(robot, target, count_expanded=False, mutate_execution_plan=False)
        if robot.pos != target and not route:
            return "không có đường hợp lệ"
        max_route = task.get("max_route")
        if max_route is not None and len(route) > int(max_route):
            return f"đường quá dài ({len(route)} > {max_route})"
        max_damage = task.get("max_damage")
        if max_damage is not None:
            damage = sum(self.tile_damage(robot, self.map[y][x]) for x, y in route)
            if damage > int(max_damage):
                return f"rủi ro sát thương quá cao ({damage} > {max_damage})"
        return None

    def can_rescue_victim(self, robot: Robot, target: tuple[int, int]) -> bool:
        return self.csp_violation_reason(robot, target) is None

    def csp_target_score(self, robot: Robot, target: tuple[int, int]) -> float:
        method = self.robot_csp_method(robot)
        reason = self.csp_violation_reason(robot, target, method=method or None)
        if reason:
            return 99999
        task = self.csp_tasks.get(target, {})
        route_cost = self.estimated_cost(robot, target)
        crowd = sum(1 for other in self.active if other is not robot and other.target == target)
        remaining_options = self.csp_feasible_robot_count(target)
        constraint_bonus = max(0, 6 - remaining_options) * 9
        strictness = len(task.get("methods", task.get("algorithms", []))) + len([k for k in ("min_scan", "min_strength", "max_damage", "max_route") if k in task])
        if method == "Backtracking":
            return route_cost + crowd * 18 - constraint_bonus
        if method == "Forward Checking":
            future_penalty = self.csp_future_penalty(robot, target, method=method)
            return route_cost + crowd * 22 + future_penalty - constraint_bonus
        if method == "AC-3":
            return route_cost + crowd * 14 - strictness * 8
        return route_cost + crowd * 20

    def csp_feasible_robot_count(self, target: tuple[int, int]) -> int:
        count = 0
        method = self.selected_csp_assignment_method() if self.is_csp() else ""
        for index in self.allowed_robot_indices():
            temp = Robot(spec=ROBOTS[index], rid=0)
            if self.csp_violation_reason(temp, target, method=method or None) is None:
                count += 1
        return count

    def csp_future_penalty(self, robot: Robot, chosen: tuple[int, int], method: str | None = None) -> float:
        penalty = 0.0
        remaining = [pos for pos in self.victims if pos != chosen and pos in self.csp_tasks]
        available_specs = [r.spec for r in self.inventory + self.active if r is not robot]
        chosen_method = method or self.selected_csp_assignment_method()
        for pos in remaining:
            feasible = 0
            for spec in available_specs:
                temp = Robot(spec=spec, rid=0)
                if self.csp_violation_reason(temp, pos, method=chosen_method) is None:
                    feasible += 1
            if feasible == 0:
                penalty += 80
        return penalty

    def use_robot_item(self, name: str, robot: Robot | None) -> bool:
        cost = int(ITEMS[name]["cost"])
        if self.budget < cost:
            self.message = "Không đủ ngân sách mua vật phẩm."
            return False
        if not robot:
            self.message = "Hãy chọn robot trước khi dùng vật phẩm này."
            return False
        self.budget -= cost
        if name == "Pin dự phòng":
            robot.battery = int(min(robot.spec["battery"], robot.battery + 45))
        elif name == "Bộ sửa chữa":
            robot.hp = int(min(robot.spec["hp"], robot.hp + 35))
        elif name == "Bộ lọc khói":
            robot.smoke_filter = True
        elif name == "Bộ tăng tốc":
            robot.speed_boost += 20
        self.message = f"Đã dùng {name} cho {robot.label}."
        self.log(self.message, "ITEM", robot.pos if robot else None, robot)
        return True

    def buy_point_item(self, name: str) -> bool:
        cost = int(ITEMS[name]["cost"])
        if self.budget < cost:
            self.message = "Không đủ ngân sách mua vật phẩm."
            return False
        self.budget -= cost
        self.message = f"Đã mua {name}. Bấm vào bản đồ để sử dụng."
        return True

    def apply_point_item(self, name: str, pos: tuple[int, int]) -> None:
        x, y = pos
        if name == "Máy quét khu vực":
            self._reveal_area(pos, 2)
            self.message = f"Máy quét đã mở vùng quanh {ui_pos(pos)}."
        elif name == "Cầu tạm":
            if self.map[y][x] in {"W", "x", "F", "S"}:
                self.map[y][x] = "."
                self._reveal_area(pos, 1)
                self.message = f"Cầu tạm đã tạo đường an toàn tại {ui_pos(pos)}."
            else:
                self.message = "Cầu tạm hieu qua nhat tren nuoc, san yeu, lua hoac khoi."
        elif name == "Bình dập lửa":
            removed = 0
            for yy in range(max(0, y - 1), min(len(self.map), y + 2)):
                for xx in range(max(0, x - 1), min(len(self.map[0]), x + 2)):
                    if self.map[yy][xx] == "F":
                        self.map[yy][xx] = "."
                        removed += 1
            self.message = f"Bình dập lửa da xoa {removed} ô lua."
        self.log(self.message, "ITEM", pos)

    def _reset_search_metrics(self) -> None:
        self._last_search_trace = []
        self._last_search_events = []
        self._last_search_memory_peak = 0
        self._last_search_frontier_peak = 0
        self._last_search_cycles = 0
        self._last_search_ids_iterations = 0
        self._last_search_ida_iterations = 0
        self._last_search_ida_threshold = 0.0
        self._last_search_pruned_nodes = 0
        self._last_search_branch_cuts = 0
        self._last_search_aborted = False
        self._last_search_note = ""

    def _append_search_trace(self, pos: tuple[int, int]) -> None:
        trace = getattr(self, "_last_search_trace", None)
        if trace is not None and len(trace) < TRACE_LIMIT:
            trace.append(pos)

    def _touch_search_memory(self, used: int, frontier_size: int | None = None) -> None:
        used = max(0, int(used))
        self._last_search_memory_current = used
        self._last_search_memory_peak = max(int(getattr(self, "_last_search_memory_peak", 0)), used)
        if frontier_size is not None:
            self._last_search_frontier_peak = max(int(getattr(self, "_last_search_frontier_peak", 0)), max(0, int(frontier_size)))

    def _commit_search_metrics(self, robot: Robot, expanded: int) -> None:
        cycles = int(getattr(self, "_last_search_cycles", 0) or expanded)
        memory_peak = int(getattr(self, "_last_search_memory_peak", 0) or 1)
        robot.search_cycles += max(0, cycles)
        robot.memory_current = 0
        robot.memory_last = memory_peak
        robot.memory_peak = max(robot.memory_peak, memory_peak)
        robot.frontier_peak = max(robot.frontier_peak, int(getattr(self, "_last_search_frontier_peak", 0)))
        robot.ids_iterations += int(getattr(self, "_last_search_ids_iterations", 0))
        robot.ida_iterations += int(getattr(self, "_last_search_ida_iterations", 0))
        robot.ida_last_threshold = float(getattr(self, "_last_search_ida_threshold", robot.ida_last_threshold))
        robot.pruned_nodes += int(getattr(self, "_last_search_pruned_nodes", 0))
        robot.branch_cuts += int(getattr(self, "_last_search_branch_cuts", 0))
        note = str(getattr(self, "_last_search_note", "") or "")
        if note:
            robot.last_search_note = note
        if robot.memory_capacity and memory_peak > robot.memory_capacity:
            robot.memory_overflows += 1


            self.log(
                f"{robot.spec['algorithm']}: {robot.label} vượt RAM lập kế hoạch {memory_peak}/{robot.memory_capacity} node.",
                "SEARCH",
                robot.pos,
                robot,
            )

    def should_visualize_search(self, robot: Robot, count_expanded: bool) -> bool:
        return (
            count_expanded
            and robot.rid > 0
            and robot.deployed
            and robot.alive
            and robot.spec["algorithm"] in VISUAL_SEARCH_ALGORITHMS
        )

    def start_search_visualization(
        self,
        robot: Robot,
        goal: tuple[int, int],
        path: list[tuple[int, int]],
        trace: list[tuple[int, int]],
        expanded: int,
        events: list[dict] | None = None,
    ) -> None:
        events = list(events or [])
        if not trace and events:
            trace = [tuple(evt["pos"]) for evt in events if isinstance(evt.get("pos"), tuple)]
        if not trace and not events:
            return
        robot.search_trace = list(trace)
        robot.search_events = events
        robot.search_index = 0
        robot.search_goal = goal
        robot.pending_path = list(path)
        robot.searching = True
        robot.memory_current = 0
        robot.path = []
        algo = robot.spec["algorithm"]
        total = len(events) if events else len(trace)
        if self.is_csp_robot(robot):
            method = self.robot_csp_method(robot) or "CSP"
            note = f"phương thức lập kế hoạch {method} đã tạo bảng nhiệm vụ cho đội; A* so sánh f(n)=g(n)+h(n) rồi mới cho robot chạy"
        elif algo == "Greedy":
            note = "so sánh h(n) để chọn ô gần mục tiêu nhất"
        elif algo == "A*":
            note = "so sánh f(n)=g(n)+h(n) trong open set"
        elif algo == "IDA*":
            note = "tìm theo ngưỡng f(n)=g(n)+h(n)"
        elif algo == "Hill Climbing":
            note = "chọn bước lân cận có score tốt hơn; có thể kẹt cực trị cục bộ"
        elif algo == "Local Beam Search":
            note = "giữ k ứng viên tốt nhất rồi mở rộng song song"
        elif algo == "Simulated Annealing":
            note = "giảm nhiệt độ và đôi khi chấp nhận bước xấu để thoát bẫy"
        elif algo == "AND-OR Search":
            note = "lập kế hoạch dự phòng cho các kết quả safe/collapse/blocked"
        elif algo == "Conformant Search":
            note = "không quan sát trực tiếp, đi qua các vị trí có thể có nạn nhân"
        elif algo == "Belief-State AND-OR":
            note = "cập nhật niềm tin từ cảm biến và rẽ nhánh khi quan sát mơ hồ"
        elif algo == "Backtracking":
            note = "chọn phương thức Backtracking để lập kế hoạch CSP; đường chạy được cố định bằng A* theo chi phí"
        elif algo == "Forward Checking":
            note = "chọn phương thức Forward Checking để lọc ca sai sớm; đường chạy được cố định bằng A* theo chi phí"
        elif algo == "AC-3":
            note = "chọn phương thức AC-3 để giữ nhất quán miền; đường chạy được cố định bằng A* theo chi phí"
        elif algo == "Minimax":
            note = "đánh giá đường đi theo tình huống AI gây hại xấu nhất"
        elif algo == "Alpha-Beta":
            note = "cắt các nhánh/đường có rủi ro AI cao rõ ràng"
        elif algo == "Expectimax":
            note = "tính kỳ vọng rủi ro theo xác suất các phản ứng"
        else:
            note = "mở rộng ô theo tìm kiếm mù"
        display_algo = self.csp_display_label(robot) if self.is_csp_robot(robot) else (f"{algo} + A*" if algo in CSP_SEARCH_ALGORITHMS else algo)
        robot.status = f"{display_algo}: đang lập kế hoạch 0/{total}"
        self.message = f"{robot.label} đang lập kế hoạch {display_algo}: {note}. Robot chưa di chuyển cho tới khi kế hoạch hoàn tất."
        self.log(f"{display_algo}: {robot.label} bắt đầu lập kế hoạch tới {ui_pos(goal)}; {expanded} ô mở rộng.", "SEARCH", robot.pos, robot)

    def describe_search_event(self, robot: Robot, evt: dict) -> str:
        algo = robot.spec["algorithm"]
        etype = evt.get("type", "expand")
        pos = evt.get("pos")
        if self.is_csp_robot(robot) or str(etype).startswith("csp_"):
            method = evt.get("method", self.robot_csp_method(robot) or "CSP")
            if etype == "csp_plan_method":
                return f"CSP đã lập bảng bằng phương thức {method}; cố định A* để lập đường theo chi phí, chưa cho robot chạy."
            if etype == "goal":
                return f"A* đã lập xong kế hoạch chi phí tới ca CSP {pos}; {evt.get('constraint', '')}. Bắt đầu chạy sau bước này."
            return f"CSP lập kế hoạch bằng {method}, A* xét {pos}: g={evt.get('g', '-')}, h={evt.get('h', '-')}, f={evt.get('f', '-')}, domain={evt.get('domain_size', '-')}."
        if algo in {"BFS", "DFS", "IDS"}:
            if etype == "depth_limit_start":
                return f"IDS bắt đầu vòng depth={evt.get('depth_limit', '-')}; RAM={evt.get('memory', '-')} node."
            if etype == "depth_prune":
                return f"IDS cắt {ui_pos(pos)} vì depth {evt.get('depth', '-')} chạm giới hạn {evt.get('depth_limit', '-')}; RAM={evt.get('memory', '-')} node."
            if etype == "goal":
                return f"{algo}: gặp mục tiêu tại {ui_pos(pos)}; RAM lúc này={evt.get('memory', '-')} node."
            return f"{algo} xét {ui_pos(pos)}: RAM={evt.get('memory', '-')}, frontier={evt.get('frontier_size', '-')} ."
        if algo == "Greedy":
            if etype == "goal":
                return f"Greedy: gặp mục tiêu tại {ui_pos(pos)}."
            return f"Greedy xét {ui_pos(pos)}: h={evt.get('h', '-')}, RAM={evt.get('memory', '-')} node; chọn frontier có h nhỏ nhất."
        if algo == "A*":
            if etype == "goal":
                return f"A*: gặp mục tiêu tại {ui_pos(pos)}."
            return f"A* xét {ui_pos(pos)}: g={evt.get('g', '-')}, h={evt.get('h', '-')}, f={evt.get('f', '-')}."
        if algo == "IDA*":
            if etype == "threshold_start":
                return f"IDA*: bắt đầu vòng threshold={evt.get('threshold', '-')} ."
            if etype == "abort":
                return f"IDA*: dừng an toàn sau {evt.get('expanded', '-')} cycles để tránh treo giao diện."
            if etype == "fallback":
                return "IDA*: quá tải nên dùng A* dự phòng; IDA* tiết kiệm RAM nhưng tốn cycles."
            if etype == "prune":
                return f"IDA*: cắt {ui_pos(pos)} vì f={evt.get('f', '-')} > threshold={evt.get('threshold', '-')}."
            if etype == "backtrack":
                return f"IDA*: quay lui từ {ui_pos(evt.get('from'))} về {ui_pos(pos)}."
            if etype == "threshold_raise":
                return f"IDA*: tăng threshold {evt.get('threshold', '-')} → {evt.get('new_threshold', '-')} ."
            if etype == "goal":
                return f"IDA*: gặp mục tiêu tại {ui_pos(pos)} trong threshold={evt.get('threshold', '-')} ."
            return f"IDA*: xét {ui_pos(pos)}: g={evt.get('g', '-')}, h={evt.get('h', '-')}, f={evt.get('f', '-')}, threshold={evt.get('threshold', '-')} ."
        if algo == "Hill Climbing":
            if etype == "local_stuck":
                return f"Hill Climbing kẹt tại {ui_pos(pos)}: không có hàng xóm cải thiện score={evt.get('score', '-')} ."
            if etype == "goal":
                return f"Hill Climbing gặp mục tiêu tại {ui_pos(pos)}."
            return f"Hill Climbing xét {ui_pos(pos)}: score={evt.get('score', '-')}; chọn hàng xóm score thấp hơn."
        if algo == "Local Beam Search":
            if etype == "goal":
                return f"Local Beam Search gặp mục tiêu tại {ui_pos(pos)}."
            return f"Local Beam Search: sinh {evt.get('generated_count', 0)} ứng viên, giữ {evt.get('kept_count', 0)} beam tốt nhất."
        if algo == "Simulated Annealing":
            if etype == "goal":
                return f"Simulated Annealing gặp mục tiêu tại {ui_pos(pos)}."
            result = "chấp nhận" if evt.get("accepted") else "từ chối"
            return f"Simulated Annealing tại {ui_pos(pos)}: T={evt.get('temperature', '-')}, Δ={evt.get('delta', '-')}, p={evt.get('probability', '-')}; {result}."
        if algo == "AND-OR Search":
            if etype == "goal":
                return f"AND-OR Search gặp mục tiêu tại {ui_pos(pos)}."
            if etype == "and_or_plan":
                return f"AND-OR lập primary path {len(evt.get('primary_path', []) or [])} bước và {len(evt.get('backup_paths', []) or [])} backup path."
            outcomes = evt.get("outcomes", []) or []
            return f"AND-OR tại {ui_pos(pos)}: xét {evt.get('action', '-')}, chuẩn bị {len(outcomes)} kết quả có thể xảy ra."
        if algo == "Conformant Search":
            if etype == "goal":
                return f"Conformant Search đã tới vị trí nghi ngờ {ui_pos(pos)}."
            return f"Conformant tại {ui_pos(pos)}: belief còn {evt.get('belief_count', '-')} vị trí nghi ngờ, đi theo kế hoạch không quan sát."
        if algo == "Belief-State AND-OR":
            if etype == "goal":
                return f"Belief-State AND-OR gặp mục tiêu tại {ui_pos(pos)}."
            return f"Belief-State AND-OR tại {ui_pos(pos)}: belief={evt.get('belief_count', '-')}, uncertainty={evt.get('uncertainty', '-')} ."
        if algo in {"Backtracking", "Forward Checking", "AC-3"}:
            method = evt.get("method", algo)
            if etype == "csp_plan_method":
                return f"CSP đã lập bảng bằng phương thức {method}; cố định A* để lập đường theo chi phí, chưa cho robot chạy."
            if etype == "goal":
                return f"A* đã lập xong kế hoạch chi phí tới ca CSP {ui_pos(pos)}; {evt.get('constraint', '')}. Bắt đầu chạy sau bước này."
            return f"CSP lập kế hoạch bằng {method}, A* xét {ui_pos(pos)}: g={evt.get('g', '-')}, h={evt.get('h', '-')}, f={evt.get('f', '-')}, domain={evt.get('domain_size', '-')}."
        if algo in {"Minimax", "Alpha-Beta", "Expectimax"}:
            if etype == "goal":
                return f"{algo}: tới mục tiêu {ui_pos(pos)}, risk={evt.get('risk', '-')} ."
            if algo == "Alpha-Beta":
                return f"Alpha-Beta xét {ui_pos(pos)}: heat={evt.get('heat', '-')}, risk={evt.get('risk', '-')}; cắt {evt.get('branch_cuts', 0)} nhánh heat cao."
            if algo == "Expectimax":
                return (
                    f"Expectimax xét {ui_pos(pos)}: P={evt.get('probability', 0)}%, "
                    f"impact={evt.get('impact', '-')}, P×impact={evt.get('expected', '-')}, "
                    f"tổng risk={evt.get('risk', '-')} ."
                )
            return f"Minimax xét {ui_pos(pos)}: impact xấu nhất={evt.get('impact', '-')}, risk worst-case={evt.get('risk', '-')} ."
        return f"{algo}: ô đang xét {ui_pos(pos)}."

    def advance_search_visualization(self, robot: Robot) -> None:
        if not robot.searching:
            return
        algo = robot.spec["algorithm"]
        display_algo = self.csp_display_label(robot) if self.is_csp_robot(robot) else (f"{algo} + A*" if algo in CSP_SEARCH_ALGORITHMS else algo)
        events = getattr(robot, "search_events", []) or []
        total = len(events) if events else len(robot.search_trace)
        if total <= 0:
            robot.searching = False
            return
        if algo == "IDA*":
            per_tick = 2
        elif algo in INFORMED_VISUAL_ALGORITHMS:
            per_tick = 2
        elif algo in LOCAL_SEARCH_ALGORITHMS:
            per_tick = 1
        elif algo in COMPLEX_SEARCH_ALGORITHMS:
            per_tick = 1
        elif algo in CSP_SEARCH_ALGORITHMS:
            per_tick = 1
        elif algo in ADVERSARIAL_SEARCH_ALGORITHMS:
            per_tick = 2
        elif algo == "IDS":
            per_tick = 5
        else:
            per_tick = 3


        visual_speed = float(getattr(self, "search_visual_speed", 1.0))
        if visual_speed < 1.0:
            wait_every = max(1, int(round(1.0 / max(0.1, visual_speed))))
            if self.tick_count % wait_every != 0:
                robot.status = f"{display_algo}: trực quan chậm {self.search_visual_speed_label()} {robot.search_index}/{total}"
                return
            per_tick = 1
        else:
            per_tick = max(1, int(round(per_tick * visual_speed)))

        robot.search_index = min(total, robot.search_index + per_tick)
        if events:
            evt = events[robot.search_index - 1]
            mem = int(evt.get("memory", robot.memory_current or min(robot.search_index, robot.memory_capacity)))
            robot.memory_current = max(0, mem)
            robot.memory_peak = max(robot.memory_peak, robot.memory_current)
            robot.status = f"{display_algo}: lập kế hoạch {robot.search_index}/{total}"
            self.message = f"{robot.label}: {self.describe_search_event(robot, evt)}"
        else:
            current = robot.search_trace[robot.search_index - 1] if robot.search_index > 0 else robot.pos
            robot.memory_current = min(max(1, robot.search_index), max(1, robot.memory_peak or robot.memory_capacity))
            robot.status = f"{display_algo}: mở rộng {robot.search_index}/{total} ô"
            self.message = f"{robot.label} đang tìm kiếm mù: ô đang xét {current}, mục tiêu {robot.search_goal}."
        if robot.search_index >= total:
            robot.searching = False
            robot.memory_current = 0
            robot.path = list(robot.pending_path)
            robot.pending_path = []
            if robot.path:
                robot.status = f"{display_algo}: kế hoạch xong, bắt đầu chạy {len(robot.path)} bước"
                self.log(f"{display_algo}: {robot.label} lập xong kế hoạch sau {total} bước trực quan; bắt đầu chạy thuật toán theo đường đã lập.", "SEARCH", robot.pos, robot)
                self.level12_begin_path_pause(robot)
            else:
                robot.status = f"{display_algo}: không tìm thấy đường"
                self.log(f"{display_algo}: {robot.label} không tìm thấy đường tới {ui_pos(robot.search_goal)} sau {total} bước trực quan.", "REPLAN", robot.pos, robot)

    def request_andor_decision(self, robot: Robot, pos: tuple[int, int]) -> None:
        self.andor_pending_decision = {"robot": robot, "robot_id": robot.rid, "pos": pos}
        robot.risk_check_pos = pos
        robot.andor_phase = "await_player"
        robot.visual_pause_ticks = 0
        robot.status = f"AND-OR: chờ người chơi chọn outcome tại {ui_pos(pos)}"
        self.message = (
            f"{robot.label}: sắp bước vào sàn yếu {ui_pos(pos)}. "
            "Chọn AN TOÀN để đi tiếp primary path, hoặc COLLAPSE để hủy primary và bật backup."
        )
        if self.running:
            self.elapsed_offset = self.elapsed_seconds()
        self.running = False
        self.log(
            f"AND-OR: {robot.label} dừng trước sàn yếu {ui_pos(pos)}; chờ người chơi chọn Safe/Collapse.",
            "DECISION",
            pos,
            robot,
        )

    def resolve_andor_decision(self, collapse: bool) -> bool:
        pending = getattr(self, "andor_pending_decision", None)
        if not pending:
            self.message = "Không có quyết định AND-OR nào đang chờ."
            return False
        robot = pending.get("robot")
        pos = pending.get("pos")
        self.andor_pending_decision = None
        if not robot or robot not in self.active or not robot.alive or not isinstance(pos, tuple):
            self.message = "Quyết định AND-OR không còn hợp lệ vì robot đã rời trạng thái chờ."
            return False


        if collapse:
            if robot.path and robot.path[0] == pos:
                robot.path.pop(0)
            robot.andor_confirmed_safe.discard(pos)
            self.handle_andor_collapse(robot, pos)
            self.message = f"{robot.label}: người chơi chọn COLLAPSE tại {ui_pos(pos)}; bật backup path."
        else:

            robot.andor_confirmed_safe.add(pos)
            robot.risk_check_pos = None
            robot.andor_phase = "execute"
            robot.visual_pause_ticks = 0
            robot.status = f"AND-OR: sàn {ui_pos(pos)} an toàn, tiếp tục primary path"
            self.log(
                f"AND-OR: người chơi chọn SAFE tại {ui_pos(pos)}; {robot.label} tiếp tục đi theo primary path.",
                "SAFE",
                pos,
                robot,
            )
            self.message = f"{robot.label}: sàn {ui_pos(pos)} an toàn; tiếp tục primary path."

        self.start_time = time.time()
        self.running = True
        return True

    def tick(self) -> tuple[bool, bool | None, str]:
        if not self.running:
            return False, None, ""
        if getattr(self, "andor_pending_decision", None):
            return False, None, ""
        self.tick_count += 1
        self.update_collapse_markers()
        self.update_adversary_visual_effects()
        if self.is_adversarial() and not self.is_level12_step_flow():
            self.adversary_cast_countdown = self.adversary_next_action_in()
        if self.elapsed_seconds() >= self.mission_seconds:
            return self.finish(False, "Hết thời gian màn chơi.")
        for robot in list(self.active):
            if not robot.alive:
                continue
            steps = max(1, int(robot.speed))
            if random.random() < robot.speed - int(robot.speed):
                steps += 1
            for _ in range(steps):
                self.step_robot(robot)
                if getattr(self, "level12_flow_pause", None):
                    return False, None, ""
                if not robot.alive:
                    break
        if self.is_adversarial() and not self.is_level12_step_flow():
            predict_every = int(self.adversary.get("predict_every", 10))
            act_every = int(self.adversary.get("act_every", 24))
            if self.tick_count % max(1, predict_every) == 1:
                self.update_adversary_prediction()
            if self.tick_count % max(1, act_every) == 0:
                self.adversary_turn()
        if self.tick_count % 30 == 0:
            self.spread_fire()
        return self.check_end_conditions()

    def update_collapse_markers(self) -> None:
        for pos in list(getattr(self, "collapse_markers", {})):
            self.collapse_markers[pos] -= 1
            if self.collapse_markers[pos] <= 0:
                del self.collapse_markers[pos]

    def step_robot(self, robot: Robot) -> None:
        if robot.speed_boost > 0:
            robot.speed_boost -= 1
        if robot.battery <= 0 or robot.hp <= 0:
            self.break_robot(robot, "hết pin hoặc hỏng")
            return
        if robot.searching:
            self.advance_search_visualization(robot)
            return
        if robot.visual_pause_ticks > 0:
            robot.visual_pause_ticks -= 1
            if robot.spec["algorithm"] == "AND-OR Search":
                phase_text = {
                    "risk": "đang kiểm tra sàn yếu",
                    "collapse": "sàn vừa sập, hủy đường chính",
                    "switch": "đang bật sáng đường backup",
                    "replan": "không có backup, chuẩn bị tính lại",
                }.get(robot.andor_phase, "đang tạm dừng trực quan")
                robot.status = f"AND-OR: {phase_text}"
                if robot.last_collapse_pos:
                    self.message = f"{robot.label}: AND-OR {phase_text} tại {ui_pos(robot.last_collapse_pos)}."
            return
        if robot.carrying:
            robot.target = BASE
        elif robot.pos in self.victims:
            skip_rescue_for_unplanned_csp = False
            if self.is_csp_robot(robot):


                queue = list(getattr(robot, "csp_plan_queue", []) or [])
                planned_target = queue[0] if queue else robot.target
                if planned_target is not None and robot.pos != planned_target:
                    skip_rescue_for_unplanned_csp = True
                    robot.status = f"{self.csp_display_label(robot)}: đi ngang qua {self.csp_task_label(robot.pos)}, tiếp tục tới {self.csp_task_label(planned_target)}"
            if not skip_rescue_for_unplanned_csp:
                reason = self.csp_violation_reason(robot, robot.pos)
                if reason:
                    self.csp_failures += 1
                    robot.status = f"sai rang bước: {reason}"
                    robot.target = None
                    robot.path = []
                    robot.recalcs += 1
                    self.log(f"Xung đột CSP: {robot.label} không thể cứu {ui_pos(robot.pos)} vì {reason}.", "CONSTRAINT", robot.pos, robot)
                    self.assign_target(robot, force=True, avoid_targets=self.reserved_targets_for(robot))
                    return
                if self.is_csp_robot(robot):
                    queue = list(getattr(robot, "csp_plan_queue", []) or [])
                    if robot.pos in queue:
                        queue.remove(robot.pos)
                        robot.csp_plan_queue = queue
                    if robot.pos not in getattr(robot, "csp_plan_done", []):
                        robot.csp_plan_done.append(robot.pos)
                self.victims.remove(robot.pos)
                robot.carrying = True
                setattr(robot, "level12_flow_attacked_target", None)
                robot.status = "đang đưa nạn nhân về trạm"
                robot.target = BASE
                robot.path = self.plan_path(robot, BASE)
                robot.recalcs += 1
                self.log(f"Cứu hộ: {robot.label} đã tìm thấy nạn nhân tại {ui_pos(robot.pos)}.", "RESCUE", robot.pos, robot)
        if robot.pos == BASE and robot.carrying:
            robot.carrying = False
            robot.rescued += 1
            self.rescued_victims += 1
            robot.status = "đã đưa nạn nhân về trạm"
            self.log(f"An toàn: {robot.label} đưa nạn nhân về trạm. Tổng {self.rescued_victims}.", "RESCUE", BASE, robot)
            self.assign_target(robot, force=True, avoid_targets=self.reserved_targets_for(robot))
            return
        if not robot.target:
            robot.path = []
            robot.stuck_ticks = 0
            if not robot.status or "kẹt" in robot.status:
                robot.status = "đang chờ nhiệm vụ"
            return
        if not robot.carrying and robot.target == robot.pos:


            self.assign_target(robot, force=True, avoid_target=robot.target, avoid_targets=self.reserved_targets_for(robot))
            if not robot.target or robot.target == robot.pos:
                robot.target = None
                robot.path = []
                robot.stuck_ticks = 0
                robot.status = "đang chờ nhiệm vụ"
                return
        if not robot.path:
            if robot.target and robot.target != robot.pos:
                robot.path = self.plan_path(robot, robot.target)
                robot.recalcs += 1
            else:
                robot.stuck_ticks = 0
                robot.status = "đang chờ nhiệm vụ"
                return
            if not robot.path:
                robot.stuck_ticks += 1
                robot.battery -= 1
                robot.status = "đang kẹt đường, tính lại"
                if robot.stuck_ticks in {1, 6, 12}:
                    self.log(f"Lập kế hoạch lại: {robot.label} chưa tìm ra đường tới {ui_pos(robot.target)}.", "REPLAN", robot.pos, robot)
                if robot.stuck_ticks > 18:
                    self.break_robot(robot, "kẹt đường quá lâu")
                return
        next_pos = robot.path[0]
        if not self.passable(robot, next_pos):
            robot.path = []
            robot.recalcs += 1
            robot.status = "đường bị chặn, tính lại"
            self.log(f"Bị chặn: {robot.label} gặp đường chặn tại {ui_pos(next_pos)}.", "BLOCKED", next_pos, robot)
            return


        if robot.spec["algorithm"] == "AND-OR Search" and self.map[next_pos[1]][next_pos[0]] == "x":
            if next_pos not in robot.andor_confirmed_safe:
                if self.scenario.get("andor_player_choice", False):
                    self.request_andor_decision(robot, next_pos)
                    return
                if robot.risk_check_pos != next_pos:
                    robot.risk_check_pos = next_pos
                    robot.andor_phase = "risk"
                    robot.visual_pause_ticks = 12
                    robot.status = f"AND-OR: risk check tại {ui_pos(next_pos)}"
                    self.message = f"{robot.label}: AND-OR đang kiểm tra outcome safe/collapse tại {ui_pos(next_pos)}."
                    return
                collapse_chance = float(self.scenario.get("andor_collapse_chance", 0.18))
                if random.random() < collapse_chance:
                    robot.path.pop(0)
                    self.handle_andor_collapse(robot, next_pos)
                    return
            robot.andor_phase = "execute"
            robot.risk_check_pos = None

        next_pos = robot.path.pop(0)
        if robot.spec["algorithm"] == "AND-OR Search":

            robot.andor_confirmed_safe.discard(next_pos)
        robot.x, robot.y = next_pos
        robot.stuck_ticks = 0
        self._reveal_area(robot.pos, int(robot.spec["scan"]))
        tile = self.map[robot.y][robot.x]
        robot.battery -= int(max(1, math.ceil(self.tile_cost(robot, robot.pos) * 0.8)))
        if robot.carrying:
            robot.battery -= 1
        damage = self.tile_damage(robot, tile)
        robot.hp -= damage
        robot.damage_taken += damage
        if damage > 0:
            self.log(f"Sát thương: {robot.label} mất {damage} HP do {TILES.get(tile, TILES['.'])['name'].lower()}.", "DAMAGE", robot.pos, robot)
        if robot.spec["algorithm"] != "AND-OR Search" and not self.is_csp_robot(robot) and tile == "x" and random.random() < 0.18:
            self.map[robot.y][robot.x] = "#"
            robot.path = []
            self.collapse_markers[robot.pos] = 70
            self.log(f"Sàn sập tại {ui_pos(robot.pos)}; {robot.label} phải tính lại đường.", "BLOCKED", robot.pos, robot)
        if robot.hp <= 0 or robot.battery <= 0:
            self.break_robot(robot, "bị môi trường đánh hỏng")

    def handle_andor_collapse(self, robot: Robot, collapsed_pos: tuple[int, int]) -> None:
        self.map[collapsed_pos[1]][collapsed_pos[0]] = "#"
        self._reveal_area(collapsed_pos, 1)
        self.collapse_markers[collapsed_pos] = 85
        robot.last_collapse_pos = collapsed_pos
        robot.invalidated_path = [robot.pos, collapsed_pos] + list(robot.path)
        robot.active_path_kind = "backup"
        robot.andor_phase = "collapse"
        robot.visual_pause_ticks = 22
        robot.risk_check_pos = None
        robot.recalcs += 1

        backups = self.build_andor_backup_paths(robot, robot.pos, robot.target or BASE, blocked={collapsed_pos}, limit=2)
        robot.backup_paths = backups
        if backups:
            best = backups[0]
            robot.path = list(best.get("path", []))
            robot.active_backup_index = int(best.get("index", 1)) - 1
            robot.andor_phase = "switch"
            robot.visual_pause_ticks = 32
            score = best.get("score", "-")
            self.log(
                f"AND-OR: sàn {ui_pos(collapsed_pos)} bị sập. Hủy primary path, chọn Backup #{best.get('index', 1)} score={score} (collapse chance={float(self.scenario.get('andor_collapse_chance', 0.18)):.0%}).",
                "BACKUP",
                collapsed_pos,
                robot,
            )
            self.message = f"{robot.label}: sàn {ui_pos(collapsed_pos)} sập; đang chuyển sang Backup #{best.get('index', 1)}."
        else:
            robot.path = []
            robot.active_backup_index = None
            robot.andor_phase = "replan"
            robot.visual_pause_ticks = 28
            self.log(
                f"AND-OR: sàn {ui_pos(collapsed_pos)} bị sập nhưng không còn backup hợp lệ; robot sẽ tính lại.",
                "REPLAN",
                collapsed_pos,
                robot,
            )
            self.message = f"{robot.label}: sàn {ui_pos(collapsed_pos)} sập; không có backup hợp lệ."

    def break_robot(self, robot: Robot, reason: str) -> None:
        robot.alive = False
        robot.status = reason
        if robot.carrying:
            robot.carrying = False
            self.victims.add(robot.pos)
            self._reveal_area(robot.pos, 1)
            self.log(f"Cảnh báo: {robot.label} hỏng khi đang cứu, nạn nhân rơi lại {ui_pos(robot.pos)}.", "BROKEN", robot.pos, robot)
        else:
            self.log(f"Đã hỏng: {robot.label} {reason}.", "BROKEN", robot.pos, robot)
        if robot in self.active:
            self.active.remove(robot)
            self.finished.append(robot)

    def _adversary_config_pos(self) -> tuple[int, int] | None:
        raw = self.scenario.get("adversary", {}).get("position") if isinstance(self.scenario.get("adversary", {}), dict) else None
        if raw is None:
            return None
        try:
            x, y = raw
            return (int(x), int(y))
        except Exception:
            return None

    def update_adversary_visual_effects(self) -> None:
        if getattr(self, "adversary_beams", None):
            kept = []
            for beam in self.adversary_beams:
                beam["ttl"] = int(beam.get("ttl", 0)) - 1
                if beam["ttl"] > 0:
                    kept.append(beam)
            self.adversary_beams = kept
        for pos in list(getattr(self, "adversary_blasts", {})):
            self.adversary_blasts[pos] -= 1
            if self.adversary_blasts[pos] <= 0:
                del self.adversary_blasts[pos]

    def adversary_next_action_in(self) -> int:
        act_every = max(1, int(self.adversary.get("act_every", 24)))
        remainder = self.tick_count % act_every
        return act_every if remainder == 0 else act_every - remainder

    def update_adversary_prediction(self) -> None:
        if not self.is_adversarial():
            return
        heat: dict[tuple[int, int], int] = {}
        focus_points = []
        focus_points.extend(robot.target for robot in self.active if robot.target)
        focus_points.extend(robot.pos for robot in self.active)
        if not focus_points:
            focus_points.extend(sorted(self.victims, key=lambda p: manhattan(BASE, p))[:2])
        for point in focus_points:
            if not point:
                continue
            for pos in [point] + self.neighbors(point):
                if self.adversary_can_threaten(pos):
                    heat[pos] = heat.get(pos, 0) + 3
            temp = Robot(spec=ROBOTS[self.allowed_robot_indices()[0]], rid=0)
            path = self.plan_temp_path(temp, point)
            for pos in path[-5:]:
                if self.adversary_can_threaten(pos):
                    heat[pos] = heat.get(pos, 0) + 1
        ranked = sorted(heat, key=lambda p: (heat[p], -manhattan(BASE, p)), reverse=True)
        self.adversary_plan = ranked[:6]
        self.adversary_heat = {pos: heat[pos] for pos in self.adversary_plan}
        self.adversary_cast_target = self.adversary_plan[0] if self.adversary_plan else None
        self.adversary_cast_countdown = self.adversary_next_action_in()
        next_action_tick = self.tick_count + self.adversary_cast_countdown
        self.adversary_cast_next_tile = "F" if next_action_tick % 48 == 0 else "E"
        if self.adversary_plan:
            first = self.adversary_plan[0]
            name = self.adversary.get("name", "Robot đối thủ")
            pos_text = f" tại {ui_pos(self.adversary_bot_pos)}" if self.adversary_bot_pos else ""
            tile_text = "lửa" if self.adversary_cast_next_tile == "F" else "điện rò"
            self.adversary_message = (
                f"{name}{pos_text}: đang khóa mục tiêu {ui_pos(first)}, sẽ phóng {tile_text} sau "
                f"{self.adversary_cast_countdown} tick; {len(self.adversary_plan)} ô có P% mục tiêu."
            )
        else:
            self.adversary_message = "Robot đối thủ: chưa khóa được mục tiêu, tranh thủ cứu nạn nhân."

    def adversary_can_threaten(self, pos: tuple[int, int]) -> bool:
        x, y = pos
        if not (0 <= y < len(self.map) and 0 <= x < len(self.map[0])):
            return False
        if pos == BASE or pos in self.victims or pos in self.hidden_victims:
            return False
        if self.adversary_bot_pos and pos == self.adversary_bot_pos:
            return False
        bot_pos = self.adversary_bot_pos
        if bot_pos:
            attack_range = int(self.adversary.get("range", 99))
            if manhattan(bot_pos, pos) > attack_range:
                return False
        return self.map[y][x] in {".", "r", "n", "x", "S", "W"}

    def adversary_turn(self) -> None:
        if not self.adversary_plan:
            self.update_adversary_prediction()
        source = self.adversary_bot_pos
        for pos in list(self.adversary_plan):
            if not self.adversary_can_threaten(pos):
                continue
            x, y = pos
            new_tile = "F" if self.tick_count % 48 == 0 else "E"
            self.map[y][x] = new_tile
            self.adversary_strikes += 1
            self._reveal_area(pos, 1)
            if source:
                self._reveal_area(source, int(self.adversary.get("reveal_radius", 2)))
                self.adversary_beams.append({"from": source, "to": pos, "ttl": int(self.adversary.get("beam_ttl", 14)), "tile": new_tile})
            self.adversary_blasts[pos] = int(self.adversary.get("blast_ttl", 18))
            for robot in self.active:
                if robot.target and (pos in robot.path or manhattan(robot.pos, pos) <= 2):
                    robot.path = []
                    robot.recalcs += 1
            name = self.adversary.get("name", "Robot đối thủ")
            skill = self.adversary.get("skill", "Phá Hoại Điện Từ")
            tile_name = "lửa" if new_tile == "F" else "điện rò"
            self.log(f"{name}: dùng {skill} từ {ui_pos(source)} vào {ui_pos(pos)}, tạo {tile_name}; robot cứu hộ phải đánh giá lại.", "AI", pos)
            self.update_adversary_prediction()
            return
        self.update_adversary_prediction()

    def spread_fire(self) -> None:
        candidates = []
        for y, row in enumerate(self.map):
            for x, tile in enumerate(row):
                if tile == "F":
                    for nx, ny in self.neighbors((x, y)):
                        if self.map[ny][nx] in {".", "r", "S", "x"} and random.random() < 0.22:
                            candidates.append((nx, ny))
        for x, y in candidates[:4]:
            self.map[y][x] = "F"
            if (x, y) in self.victims and random.random() < 0.25:
                self.victims.remove((x, y))
                self.lost_victims += 1
                self.log(f"Mất nạn nhân tại {(x, y)} do lua lần.", "DAMAGE", (x, y))
        if candidates:
            for robot in self.active:
                robot.path = []
                robot.recalcs += 1
            self.log("Lua lần: cac robot cần tinh lai duong.", "REPLAN")

    def check_end_conditions(self) -> tuple[bool, bool | None, str]:
        hard_failures = self.irreversible_win_failures()
        if hard_failures:
            return self.finish(False, "Không đạt điều kiện thắng: " + "; ".join(hard_failures[:3]) + ".")
        if self.rescued_victims >= self.victims_required:
            missing = self.unmet_win_rules()
            if not missing:
                return self.finish(True, "Đã cứu đủ nạn nhân và đạt đúng chiến thuật của màn.")
            if not self.can_still_satisfy_win_rules():
                return self.finish(False, "Cứu đủ nan nhan nhung sai chien thuat: " + "; ".join(missing[:3]) + ".")
            self.message = "Đã cứu đủ nền tảng, nhưng chưa đạt chiến thuật: " + "; ".join(missing[:2]) + "."
        allowed_indices = self.allowed_robot_indices()
        cheapest = min(ROBOTS[index]["cost"] for index in allowed_indices)
        if not self.active and not self.inventory and self.budget < cheapest:
            return self.finish(False, "Hết robot hoạt động và không đủ ngân sách mua thêm.")
        return False, None, ""

    def finish(self, won: bool, reason: str) -> tuple[bool, bool, str]:
        self.running = False
        score = self.score()
        self.last_summary = self.build_analysis(won, reason, score)
        self.message = f"{'THANG' if won else 'THUA'}: {reason} Điểm {score}."
        self.log(self.message, "RESULT")
        return True, won, self.last_summary

    def score(self) -> int:
        robots = self.robots
        alive = sum(1 for r in robots if r.alive)
        broken = sum(1 for r in self.finished if not r.alive)
        fast_bonus = max(0, 300 - int(self.elapsed_seconds() // 3))
        score = self.rescued_victims * 100 + alive * 50 + self.budget // 10 + fast_bonus
        if self.rescued_victims >= self.total_victims:
            score += 500
        if broken == 0:
            score += 200
        score -= broken * 100
        score -= (len(self.victims) + len(self.hidden_victims)) * 200
        score -= sum(r.stuck_ticks for r in robots) * 2
        score -= sum(r.recalcs for r in robots) * 20
        score -= self.csp_failures * 80
        return int(score)

    def build_analysis(self, won: bool, reason: str, score: int) -> str:
        robots = self.robots
        if not robots:
            summary = f"Kết quả: {'Thang' if won else 'Thua'}\nLý do: {reason}\nDiem: {score}\nChưa có robot nào được sử dụng."
            return summary if won else f"{summary}\n\n{self.build_optimal_solution()}"
        by_rescue = max(robots, key=lambda r: r.rescued)
        by_expand = max(robots, key=lambda r: r.expanded)
        by_battery = max(robots, key=lambda r: r.battery)
        by_damage = max(robots, key=lambda r: r.damage_taken)
        by_memory = max(robots, key=lambda r: r.memory_peak)
        by_cycles = max(robots, key=lambda r: r.search_cycles)
        stuck = max(robots, key=lambda r: r.stuck_ticks + r.recalcs)
        lines = [
            f"Kết quả: {'Thang' if won else 'Thua'}",
            f"Lý do: {reason}",
            f"Diem: {score}",
            "",
            "Phân tích thuật toán:",
            f"- Cứu nhiều nhất: {by_rescue.label} ({by_rescue.spec['algorithm']}) = {by_rescue.rescued}",
            f"- Mở rộng nhieu ô nhat: {by_expand.label} = {by_expand.expanded} ô",
            f"- Còn pin tốt nhất: {by_battery.label} = {by_battery.battery} pin",
            f"- Chịu sát thương nhiều nhất: {by_damage.label} = {by_damage.damage_taken} sát thương",
            f"- Phải tính lại/kẹt nhiều nhất: {stuck.label} = {stuck.recalcs} lần tinh lai",
            f"- RAM lập kế hoạch cao nhất: {by_memory.label} = {by_memory.memory_peak}/{by_memory.memory_capacity} node",
            f"- CPU/search cycles cao nhất: {by_cycles.label} = {by_cycles.search_cycles}",
            f"- Điều kiện thắng: {self.win_rule_text()}",
        ]
        unmet = self.unmet_win_rules()
        lines.append("- Trạng thái điều kiện: đạt" if not unmet else "- Còn thiếu: " + "; ".join(unmet[:4]))
        special = self.special_status()
        if self.is_csp():
            lines.extend([
                f"- Loi rang bước CSP: {self.csp_failures}",
                f"- Phương thức lập kế hoạch CSP: {self.selected_csp_assignment_method()}",
                f"- Trạng thái nhiệm vụ: {special}",
            ])
        elif self.is_adversarial():
            lines.extend([
                f"- Thông tin đối thủ: {special}",
                f"- Ô AI đang đe dọa: {len(self.adversary_heat)}",
            ])
        lines.extend([
            "",
            "Gợi ý học thuật toán:",
            "BFS/A* dùng nhiều RAM để giữ frontier/closed set; DFS/IDS/IDA* tiết kiệm RAM hơn nhưng có thể tốn thêm CPU do đi sâu hoặc duyệt lại. Greedy nhanh nhưng dễ bị heuristic lừa; A* cân bằng g+h; IDA* là A* tiết kiệm bộ nhớ bằng threshold. Local Search minh họa cực trị cục bộ, beam width và nhiệt độ. CSP minh họa thử-sai, forward checking và lan truyền ràng buộc. Minimax/Alpha-Beta/Expectimax minh họa worst-case, cắt nhánh và expected risk.",
        ])
        if not won:
            lines.extend(["", self.build_optimal_solution()])
        return "\n".join(lines)

    def build_optimal_solution(self) -> str:
        if self.is_csp():
            return self.build_csp_solution()
        rules = self.scenario.get("win_rules", {})
        if rules.get("required_rescue_algorithms") or int(rules.get("min_distinct_rescue_algorithms", 1)) > 1:
            return self.build_rule_based_solution()
        all_victims = list(self.initial_known_victims) + list(self.initial_hidden_victims)
        best: tuple[float, dict, tuple[tuple[int, int], ...], int] | None = None
        for index in self.allowed_robot_indices():
            spec = ROBOTS[index]
            if spec["cost"] > int(self.scenario["budget"]):
                continue
            route_cache: dict[tuple[tuple[int, int], tuple[int, int]], tuple[float, int]] = {}
            points = [BASE] + all_victims
            for start in points:
                for goal in points:
                    if start != goal:
                        metrics = self.route_metrics(spec, start, goal)
                        if metrics is not None:
                            route_cache[(start, goal)] = metrics
            for order in itertools.permutations(all_victims, min(self.victims_required, len(all_victims))):
                estimate = self.estimate_solution_route_from_cache(route_cache, order)
                if estimate is None:
                    continue
                cost, steps = estimate
                if best is None or cost < best[0]:
                    best = (cost, spec, order, steps)

        if best is None:
            return "Lời giải tối ưu: bản đồ này không tìm thấy phương án hợp lệ với robot đã mở khóa."

        cost, spec, order, steps = best
        affordable_count = max(1, int(self.scenario["budget"]) // int(spec["cost"]))
        team = min(self.victims_required, affordable_count)
        order_text = ui_pos_list(order)
        return "\n".join([
            "Lời giải tối ưu cho bản đồ hiện tại:",
            f"- Robot nên mua: {team} x {spec['name']} ({spec['algorithm']})",
            f"- Thứ tự ưu tiên nạn nhân: {order_text}",
            f"- Ước tính đường đi: {steps} bước, chi phí chiến thuật {cost:.1f}",
            f"- Lý do: {self.chapter_strategy_note(spec['algorithm'])}",
            "- Cach choi: mua robot tren, Deploy tu tram, Mark Priority theo dung thu tu tren; neu co vat pham, uu tien Pin dự phòng cho robot dang cho nan nhan ve tram.",
        ])

    def build_rule_based_solution(self) -> str:
        rules = self.scenario.get("win_rules", {})
        all_victims = list(self.initial_known_victims) + list(self.initial_hidden_victims)
        required_algos = list(sorted(rules.get("required_rescue_algorithms", set())))
        min_distinct = int(rules.get("min_distinct_rescue_algorithms", max(1, len(required_algos))))
        allowed_specs = [ROBOTS[index] for index in self.allowed_robot_indices()]
        selected_algos = required_algos[:]
        if len(selected_algos) < min_distinct:
            extras = [spec["algorithm"] for spec in allowed_specs if spec["algorithm"] not in selected_algos]
            extras.sort(key=lambda algo: min(spec["cost"] for spec in allowed_specs if spec["algorithm"] == algo))
            selected_algos.extend(extras[: max(0, min_distinct - len(selected_algos))])
        if not selected_algos:
            selected_algos = [min(allowed_specs, key=lambda spec: spec["cost"])["algorithm"]]

        selected_specs = []
        for algo in selected_algos:
            specs = [spec for spec in allowed_specs if spec["algorithm"] == algo]
            if specs:
                selected_specs.append(min(specs, key=lambda spec: spec["cost"]))
        if not selected_specs:
            return "Lời giải tối ưu: không có robot nào phù hợp với điều kiện thắng."

        assignments: list[tuple[dict, tuple[int, int], int, float]] = []
        used_victims: set[tuple[int, int]] = set()
        for spec in selected_specs:
            candidates = []
            for victim in all_victims:
                if victim in used_victims:
                    continue
                metrics = self.route_metrics(spec, BASE, victim)
                if metrics is not None:
                    cost, steps = metrics
                    candidates.append((cost + steps * 0.15, victim, steps, cost))
            if not candidates:
                continue
            _score, victim, steps, cost = min(candidates, key=lambda item: item[0])
            assignments.append((spec, victim, steps, cost))
            used_victims.add(victim)

        while len(assignments) < self.victims_required and len(used_victims) < len(all_victims):
            candidates = []
            for spec in selected_specs:
                for victim in all_victims:
                    if victim in used_victims:
                        continue
                    metrics = self.route_metrics(spec, BASE, victim)
                    if metrics is not None:
                        cost, steps = metrics
                        candidates.append((cost + steps * 0.15, spec, victim, steps, cost))
            if not candidates:
                break
            _score, spec, victim, steps, cost = min(candidates, key=lambda item: item[0])
            assignments.append((spec, victim, steps, cost))
            used_victims.add(victim)

        if len(assignments) < self.victims_required:
            return "Lời giải tối ưu: không tìm đủ phân công thỏa điều kiện thắng trên bản đồ hiện tại."

        purchase_summary: dict[str, int] = {}
        for spec in selected_specs:
            purchase_summary[spec["name"]] = purchase_summary.get(spec["name"], 0) + 1
        budget_used = sum(int(spec["cost"]) for spec in selected_specs)
        compact = ", ".join(f"{count} x {name}" for name, count in purchase_summary.items())
        order_text = " -> ".join(f"{spec['algorithm']}:{victim}" for spec, victim, _steps, _cost in assignments[: self.victims_required])
        total_steps = sum(steps for _spec, _victim, steps, _cost in assignments[: self.victims_required])
        total_cost = sum(cost for _spec, _victim, _steps, cost in assignments[: self.victims_required])
        return "\n".join([
            "Lời giải tối ưu cho bản đồ hiện tại:",
            f"- Robot nên mua: {compact}",
            f"- Phân công ưu tiên: {order_text}",
            f"- Ước tính đường đi: {total_steps} bước, chi phí chiến thuật {total_cost:.1f}, ngân sách robot {budget_used}/{self.scenario['budget']}",
            f"- Dieu kien thang cần giu: {self.win_rule_text()}",
            "- Cach choi: mua dung doi hinh tren, Deploy theo dot nho, Mark Priority theo thu tu phan cong; dung vat pham chi khi no giup giu gioi han sát thương/pin/AI.",
        ])

    def build_csp_solution(self) -> str:
        required_team = self.csp_assignment_robot_count()
        preferred_specs = self.csp_main_robot_specs()
        team = [Robot(spec=spec, rid=i + 1) for i, spec in enumerate(preferred_specs)]
        for robot in team:
            robot.deployed = True
            robot.x, robot.y = BASE
            robot.csp_planning_method = self.selected_csp_assignment_method()
        method = self.selected_csp_assignment_method()
        assignments = self.compute_csp_rescue_plan(team, method=method) if len(team) >= required_team else []

        if not assignments:
            return f"Lời giải CSP: chọn phương thức lập kế hoạch CSP (hiện tại: {method}) trong Mục tiêu, rồi bấm ÁP DỤNG để hiện 3 robot chính, lập bảng kế hoạch theo từng nạn nhân và chạy A*."

        lines = [
            "Lời giải CSP đề xuất cho bản đồ hiện tại:",
            f"- Phương thức lập kế hoạch được chọn cho cả đội: {method}.",
            "- Bấm ÁP DỤNG: hệ thống hiện 3 robot chính trên bản đồ, lập bảng kế hoạch trước, sau đó từng robot dùng A* để thực hiện.",
            "- Bảng kế hoạch dự kiến:",
        ]
        for item in assignments:
            spec_name = item["robot"].spec["name"]
            pos = item["target"]
            lines.append(
                f"  + Dòng {item['global_order']}: {spec_name} | lượt {item['sequence']} -> {self.csp_task_text(pos)} tại {pos} | "
                f"đi {item['steps_to']} bước, về {item['steps_home']} bước, chi phí {item['cost']:.1f}"
            )
        lines.extend([
            "- Luồng chạy: chọn PP -> ÁP DỤNG -> hiện 3 robot -> in bảng kế hoạch -> A* lập pending_path -> robot mới di chuyển.",
            f"- Sau khi một robot đưa nạn nhân về trạm, robot đó nhận mục tiếp theo trong bảng của chính nó; phương thức lập kế hoạch vẫn là {method}, còn đường đi vẫn do A* tính theo chi phí.",
        ])
        return "\n".join(lines)

    def route_metrics(
        self,
        spec: dict,
        start: tuple[int, int],
        goal: tuple[int, int],
    ) -> tuple[float, int] | None:
        temp = Robot(spec=spec, rid=0)
        temp.x, temp.y = start
        path = self.plan_temp_path(temp, goal)
        if not path:
            return None
        return self.path_strategy_cost(temp, path), len(path)

    def estimate_solution_route_from_cache(
        self,
        route_cache: dict[tuple[tuple[int, int], tuple[int, int]], tuple[float, int]],
        order: tuple[tuple[int, int], ...],
    ) -> tuple[float, int] | None:
        total_cost = 0.0
        total_steps = 0
        current = BASE
        for target in order:
            out_metrics = route_cache.get((current, target))
            back_metrics = route_cache.get((target, BASE))
            if out_metrics is None or back_metrics is None:
                return None
            out_cost, out_steps = out_metrics
            back_cost, back_steps = back_metrics
            total_cost += out_cost + back_cost
            total_steps += out_steps + back_steps
            current = BASE
        total_cost += total_steps * 0.2
        return total_cost, total_steps

    def estimate_solution_route(
        self,
        spec: dict,
        order: tuple[tuple[int, int], ...],
    ) -> tuple[float, int] | None:
        temp = Robot(spec=spec, rid=0)
        temp.x, temp.y = BASE
        total_cost = 0.0
        total_steps = 0
        for target in order:
            out_path = self.plan_temp_path(temp, target)
            if not out_path:
                return None
            total_cost += self.path_strategy_cost(temp, out_path)
            total_steps += len(out_path)
            temp.x, temp.y = target
            back_path = self.plan_temp_path(temp, BASE)
            if not back_path:
                return None
            total_cost += self.path_strategy_cost(temp, back_path)
            total_steps += len(back_path)
            temp.x, temp.y = BASE
        total_cost += total_steps * 0.2 + temp.expanded * 0.03
        return total_cost, total_steps

    def plan_temp_path(self, robot: Robot, goal: tuple[int, int]) -> list[tuple[int, int]]:
        original_expanded = robot.expanded
        original_stuck = robot.stuck_ticks
        path = self.plan_path(robot, goal, count_expanded=False, mutate_execution_plan=False)
        robot.expanded = original_expanded
        robot.stuck_ticks = original_stuck
        return path

    def path_strategy_cost(self, robot: Robot, path: list[tuple[int, int]]) -> float:
        cost = 0.0
        for pos in path:
            tile = self.map[pos[1]][pos[0]]
            cost += self.tile_cost(robot, pos) + self.tile_damage(robot, tile) * 1.5
        return cost

    def chapter_strategy_note(self, algorithm: str) -> str:
        if "Khu Dân Cư" in self.scenario_name:
            return "BFS thường tối ưu vì bản đồ nhỏ có đường cụt; DFS rẻ nhưng dễ mất thời gian ở nhánh sai."
        if "Tầng Hầm" in self.scenario_name:
            return "IDS hợp bài học của chương: thử giới hạn độ sâu tăng dần để tránh DFS lao quá sâu vô ích."
        if "Mê Cung" in self.scenario_name:
            return "IDS/BFS ổn định hơn DFS vì mê cung có nhiều đường cụt dài và gần."
        if "Sàn Yếu" in self.scenario_name:
            return "AND-OR Search phù hợp vì robot thấy toàn bộ bản đồ nhưng phải chuẩn bị backup path cho outcome sàn yếu safe/collapse."
        if "Mất Tín Hiệu" in self.scenario_name:
            return "Conformant Search phù hợp vì robot không quan sát runtime; nó đi theo belief set các vị trí nghi ngờ thay vì mục tiêu chắc chắn."
        if "Khói Độc" in self.scenario_name:
            return "Belief-State AND-OR phù hợp vì robot có quan sát một phần, cập nhật belief và rẽ nhánh khi cảm biến bị khói làm nhiễu."
        if "Đường Hầm" in self.scenario_name:
            return "Greedy nhanh nhất khi mục tiêu rõ, nhưng cần Đánh dấu Ưu tiên đúng để tránh bị bẫy đường cụt lừa."
        if "Ngập" in self.scenario_name:
            return "A*/IDA* tính chi phí nước và đổ nát, nên đường tối ưu không nhất thiết là đường ngắn nhất."
        if "Bốc Cháy" in self.scenario_name:
            return "A*/IDA* né lửa tốt hơn Greedy, còn Greedy chỉ nên dùng khi cần cứu nhanh nạn nhân gần."
        if "Trung Tâm" in self.scenario_name:
            return "A* cân bằng chi phí và khoảng cách; IDA* phù hợp khi muốn tiết kiệm bộ nhớ trên bản đồ rộng."
        if "Bệnh Viện Sập" in self.scenario_name:
            return "CSP giúp phân công robot theo ràng buộc đường hẹp, sàn yếu và nhiều nạn nhân cùng lúc."
        if "Thành Phố" in self.scenario_name:
            return "Local Search so sánh tối ưu cục bộ với phương án thoát bẫy và kế hoạch toàn cục."
        if "AI" in self.scenario_name:
            return "Expectimax/Minimax/Alpha-Beta giảm rủi ro vì điện, lửa và cửa hẹp làm môi trường phản ứng khó đoán."
        return f"{algorithm} có tổng chi phí tốt nhất theo bản đồ biến thể #{self.variant_id}."

    def assign_target(
        self,
        robot: Robot,
        force: bool = False,
        avoid_target: tuple[int, int] | None = None,
        avoid_targets: set[tuple[int, int]] | None = None,
    ) -> None:
        avoid_targets = {target for target in (avoid_targets or set()) if target is not None}
        previous_target = robot.target
        if robot.carrying:
            if robot.target != BASE:
                setattr(robot, "level12_flow_attacked_target", None)
            robot.target = BASE
            robot.path = self.plan_path(robot, BASE)
            return
        algo = robot.spec["algorithm"]
        if self.is_csp_robot(robot) and robot.deployed:
            if self.csp_team_assignment_done and not robot.carrying:
                if self.assign_next_csp_planned_target(robot):
                    return
                robot.target = None
                robot.path = []
                robot.pending_path = []
                robot.searching = False
                robot.status = "CSP: đã hoàn thành các mục trong bảng kế hoạch"
                return
            if not self.csp_team_assignment_done:


                robot.target = None
                robot.path = []
                robot.pending_path = []
                robot.searching = False
                required = self.csp_assignment_robot_count()
                ready_count = len(self.csp_ready_assignment_team())
                robot.status = f"CSP: chờ ÁP DỤNG phương thức lập kế hoạch ({ready_count}/{required})"
                return
        targets = list(self.victims)
        if self.priority_target in self.victims:
            targets = [self.priority_target] + [v for v in targets if v != self.priority_target]


        if algo in {"AND-OR Search", "Conformant Search", "Belief-State AND-OR"}:
            targets = list(dict.fromkeys(targets + list(self.hidden_victims)))

        if not targets:
            frontier = self.find_frontier(robot.pos, robot)
            if frontier and frontier != robot.pos:
                path = self.plan_path(robot, frontier)
                if path:
                    robot.target = frontier
                    robot.path = path
                    robot.status = "đang mở sương mù"
                    return
            robot.target = None
            robot.path = []
            robot.pending_path = []
            robot.searching = False
            robot.stuck_ticks = 0
            if any(other is not robot and other.alive and other.carrying for other in self.active):
                robot.status = "đang chờ robot khác đưa nạn nhân về trạm"
            else:
                robot.status = "không còn mục tiêu"
            return
        if algo in BLIND_SEARCH_ALGORITHMS:


            priority = self.priority_target if self.priority_target in self.victims else None
            ordered = sorted(targets, key=lambda p: (p[1], p[0]))
            targets = ([priority] if priority else []) + [p for p in ordered if p != priority]
        elif self.is_csp_robot(robot):
            targets = [target for target in targets if self.csp_violation_reason(robot, target) is None]
            if not targets:
                robot.target = None
                robot.path = []
                robot.pending_path = []
                robot.searching = False
                robot.stuck_ticks = 0
                robot.status = "không có ca phù hợp với ràng buộc CSP"
                return
            targets.sort(key=lambda p: self.csp_target_score(robot, p))
        elif algo in {"AND-OR Search", "Conformant Search", "Belief-State AND-OR"}:


            if algo == "Conformant Search":
                targets.sort(key=lambda p: (p not in self.hidden_victims, self.conformant_target_score(robot, p)))
            elif algo == "AND-OR Search":
                targets.sort(key=lambda p: (p in self.hidden_victims, self.and_or_target_score(robot, p)))
            else:
                targets.sort(key=lambda p: self.belief_target_score(robot, p))
        elif algo in {"Backtracking", "Forward Checking", "AC-3"}:
            targets.sort(key=lambda p: self.assignment_score(robot, p))
        elif algo in {"Greedy", "Hill Climbing", "Local Beam Search", "Simulated Annealing"}:
            targets.sort(key=lambda p: (manhattan(robot.pos, p), self.local_score(robot, robot.pos, p)))
        elif algo in {"Minimax", "Alpha-Beta", "Expectimax"}:
            targets.sort(key=lambda p: self.risk_score_path(robot, p))
        elif algo == "IDA*":


            targets.sort(key=lambda p: (manhattan(robot.pos, p), self.tile_cost(robot, p)))
        else:
            targets.sort(key=lambda p: (self.estimated_cost(robot, p), manhattan(robot.pos, p)))


        if avoid_target in targets and len(targets) > 1:
            targets = [target for target in targets if target != avoid_target] + [avoid_target]


        if avoid_targets:
            free_targets = [target for target in targets if target not in avoid_targets]
            if free_targets:
                targets = free_targets
            else:
                robot.target = None
                robot.path = []
                robot.pending_path = []
                robot.searching = False
                robot.stuck_ticks = 0
                robot.status = "đang chờ mục tiêu chưa có robot khác nhận"
                return

        reachable_targets: list[tuple[int, int]] = []
        planned_paths: dict[tuple[int, int], list[tuple[int, int]]] = {}
        for target in targets:
            if target == robot.pos:
                reachable_targets.append(target)
                planned_paths[target] = []
                continue
            path = self.plan_path(robot, target, count_expanded=False, mutate_execution_plan=False)
            if path:
                reachable_targets.append(target)
                planned_paths[target] = path
                if algo == "IDA*":
                    break

        if not reachable_targets:
            robot.target = None
            robot.path = []
            robot.stuck_ticks = 0
            robot.status = "không có đường tới mục tiêu phù hợp"
            return

        robot.target = reachable_targets[0]
        if robot.target != previous_target:
            setattr(robot, "level12_flow_attacked_target", None)


        if robot.target == robot.pos:
            robot.path = []
        else:
            actual_path = self.plan_path(robot, robot.target)
            robot.path = actual_path if actual_path or robot.searching else planned_paths.get(robot.target, [])
        robot.recalcs += 1 if force else 0
        if robot.searching:
            display_algo = self.csp_display_label(robot) if self.is_csp_robot(robot) else (f"{algo} + A*" if algo in CSP_SEARCH_ALGORITHMS else algo)
            robot.status = f"{display_algo}: đang lập kế hoạch tới nạn nhân {ui_pos(robot.target)}"
        else:
            robot.status = f"tới nạn nhân {ui_pos(robot.target)}"

    def assignment_score(self, robot: Robot, target: tuple[int, int]) -> float:
        crowd = sum(1 for other in self.active if other is not robot and other.target == target)
        return self.estimated_cost(robot, target) + crowd * 12

    def uncertainty_penalty(self, pos: tuple[int, int]) -> float:
        tile = self.map[pos[1]][pos[0]]
        penalty = 0.0
        if pos not in self.revealed:
            penalty += 4.0
        penalty += float(TILES.get(tile, TILES["."]).get("sensor_penalty", 0)) * 3.0
        penalty += sum(1 for n in self.neighbors(pos) if n not in self.revealed) * 0.45
        return penalty

    def and_or_target_score(self, robot: Robot, target: tuple[int, int]) -> float:
        path = self.plan_path(robot, target, count_expanded=False, mutate_execution_plan=False)
        if not path and robot.pos != target:
            return 9999.0
        contingency = 0.0
        for pos in path:
            tile = self.map[pos[1]][pos[0]]
            if tile == "x":
                contingency += 8.0
            if pos not in self.revealed:
                contingency += 2.0
        crowd = sum(1 for other in self.active if other is not robot and other.target == target)
        return len(path) + contingency + crowd * 6

    def conformant_target_score(self, robot: Robot, target: tuple[int, int]) -> float:
        path = self.plan_path(robot, target, count_expanded=False, mutate_execution_plan=False)
        if not path and robot.pos != target:
            return 9999.0

        hidden_bonus = -6.0 if target in self.hidden_victims else 0.0
        return len(path) + manhattan(robot.pos, target) * 0.1 + hidden_bonus

    def belief_target_score(self, robot: Robot, target: tuple[int, int]) -> float:
        path = self.plan_path(robot, target, count_expanded=False, mutate_execution_plan=False)
        if not path and robot.pos != target:
            return 9999.0
        uncertainty = sum(self.uncertainty_penalty(pos) for pos in path[:18])
        hidden_bonus = -4.0 if target in self.hidden_victims else 0.0
        return len(path) + uncertainty * 0.2 + hidden_bonus

    def estimated_cost(self, robot: Robot, target: tuple[int, int]) -> float:
        path = self.plan_path(robot, target, count_expanded=False, mutate_execution_plan=False)
        return 9999 if not path else sum(self.tile_cost(robot, pos) for pos in path) + len(path) * 0.1

    def risk_score_path(self, robot: Robot, target: tuple[int, int]) -> float:
        path = self.plan_path(robot, target, count_expanded=False, mutate_execution_plan=False)
        if not path:
            return 9999
        move_cost = self.level12_path_base_cost(robot, path) if self.is_adversarial() else 0.0
        risk = move_cost
        for pos in path:
            tile = self.map[pos[1]][pos[0]]
            if not self.is_adversarial():
                risk += self.tile_damage(robot, tile) * 4 + self.tile_cost(robot, pos)
            risk += sum(1 for n in self.neighbors(pos) if self.map[n[1]][n[0]] == "F") * 2
            risk += self.adversary_heat.get(pos, 0) * 3
        if self.is_adversarial():
            algo = robot.spec["algorithm"]
            probs = getattr(self, "adversary_probabilities", {}) or {}
            if algo == "Minimax":

                worst = 0.0
                for pos in path:
                    if pos in probs or pos in self.adversary_heat:
                        worst = max(worst, self.level12_boss_impact_risk(robot, pos))
                risk += worst
            elif algo == "Alpha-Beta":

                risk += sum(1 for pos in path if self.adversary_heat.get(pos, 0) >= 3) * 8
            elif algo == "Expectimax":

                expected = self.level12_expected_path_risk(robot, path)
                risk += expected
        return risk * (0.95 if robot.spec["algorithm"] == "Alpha-Beta" else 1.0)

    def find_frontier(self, start: tuple[int, int], robot: Robot | None = None) -> tuple[int, int] | None:
        candidates = []
        for y, row in enumerate(self.map):
            for x, tile in enumerate(row):
                pos = (x, y)
                if pos not in self.revealed or not any(n not in self.revealed for n in self.neighbors(pos)):
                    continue
                if robot is not None:
                    if not self.passable(robot, pos):
                        continue
                elif TILES.get(tile, TILES["."]).get("blocked"):
                    continue
                candidates.append(pos)
        return min(candidates, key=lambda p: manhattan(start, p)) if candidates else None

    def plan_path(self, robot: Robot, goal: tuple[int, int], count_expanded: bool = True, mutate_execution_plan: bool = True) -> list[tuple[int, int]]:
        start = robot.pos
        self._reset_search_metrics()
        if start == goal:
            self._touch_search_memory(1, 0)
            return []
        algo = robot.spec["algorithm"]
        if self.is_csp_robot(robot):

            path, expanded = self.search_csp_guided(robot, start, goal)
        elif algo == "DFS":
            path, expanded = self.search_dfs(robot, start, goal)
        elif algo == "IDS":
            path, expanded = self.search_ids(robot, start, goal)
        elif algo == "BFS":
            path, expanded = self.search_bfs(robot, start, goal)
        elif algo == "Greedy":
            path, expanded = self.search_best_first(robot, start, goal, greedy=True)
        elif algo == "IDA*":
            path, expanded = self.search_ida_star(robot, start, goal)
            if not path and getattr(self, "_last_search_aborted", False):


                ida_events = list(getattr(self, "_last_search_events", []))
                ida_trace = list(getattr(self, "_last_search_trace", []))
                ida_expanded = expanded
                ida_memory = int(getattr(self, "_last_search_memory_peak", 0))
                ida_cycles = int(getattr(self, "_last_search_cycles", 0) or expanded)
                fallback_path, fallback_expanded = self.search_best_first(robot, start, goal, greedy=False)
                path = fallback_path
                expanded = ida_expanded + fallback_expanded
                self._last_search_events = ida_events + [{
                    "type": "fallback",
                    "algo": "IDA*",
                    "pos": start,
                    "threshold": round(float(getattr(self, "_last_search_ida_threshold", 0.0)), 1),
                    "expanded": ida_expanded,
                    "criterion": "IDA* vượt giới hạn node nên dùng A* dự phòng để tránh treo giao diện",
                }] + list(getattr(self, "_last_search_events", []))
                self._last_search_trace = (ida_trace + list(getattr(self, "_last_search_trace", [])))[:TRACE_LIMIT]
                self._last_search_memory_peak = max(ida_memory, int(getattr(self, "_last_search_memory_peak", 0)))
                self._last_search_cycles = ida_cycles + int(getattr(self, "_last_search_cycles", fallback_expanded) or fallback_expanded)
                self._last_search_note = "IDA* quá tải, đã dùng A* dự phòng"
        elif algo == "Hill Climbing":
            path, expanded = self.search_hill_climb(robot, start, goal)
        elif algo == "Local Beam Search":
            path, expanded = self.search_local_beam(robot, start, goal)
        elif algo == "Simulated Annealing":
            path, expanded = self.search_simulated_annealing(robot, start, goal)
        elif algo == "AND-OR Search":
            path, expanded = self.search_and_or(robot, start, goal)
        elif algo == "Conformant Search":
            path, expanded = self.search_conformant(robot, start, goal)
        elif algo == "Belief-State AND-OR":
            path, expanded = self.search_belief_and_or(robot, start, goal)
        elif algo in {"Backtracking", "Forward Checking", "AC-3"}:

            path, expanded = self.search_csp_guided(robot, start, goal)
        elif algo in {"Minimax", "Alpha-Beta", "Expectimax"}:
            path, expanded = self.search_adversarial_path(robot, start, goal)
        else:
            path, expanded = self.search_best_first(robot, start, goal)
        trace = list(getattr(self, "_last_search_trace", []))
        events = list(getattr(self, "_last_search_events", []))
        if algo == "AND-OR Search" and mutate_execution_plan:
            self.prepare_andor_execution_plan(robot, start, goal, path)
            plan_event = self.make_andor_plan_event(robot, start, goal, path)
            if plan_event:
                events.insert(0, plan_event)
        if count_expanded:
            robot.expanded += expanded
            self._commit_search_metrics(robot, expanded)
            if self.should_visualize_search(robot, count_expanded):
                self.start_search_visualization(robot, goal, path, trace, expanded, events)
                return []
            if not path:
                robot.stuck_ticks += 1
        return path

    def prepare_andor_execution_plan(self, robot: Robot, start: tuple[int, int], goal: tuple[int, int], path: list[tuple[int, int]]) -> None:
        robot.primary_path = list(path)
        robot.invalidated_path = []
        robot.last_collapse_pos = None
        robot.active_path_kind = "primary"
        robot.active_backup_index = None
        robot.andor_phase = "plan" if path else "idle"
        robot.visual_pause_ticks = 0
        robot.risk_check_pos = None
        robot.andor_confirmed_safe.clear()
        risk_cells = [pos for pos in path if self.map[pos[1]][pos[0]] == "x"]


        first_risk = {risk_cells[0]} if risk_cells else set()
        robot.backup_paths = self.build_andor_backup_paths(robot, start, goal, blocked=first_risk, limit=2) if risk_cells else []

    def make_andor_plan_event(self, robot: Robot, start: tuple[int, int], goal: tuple[int, int], path: list[tuple[int, int]]) -> dict | None:
        if not path:
            return None
        risk_cells = [pos for pos in path if self.map[pos[1]][pos[0]] == "x"]
        return {
            "type": "and_or_plan",
            "algo": "AND-OR Search",
            "pos": start,
            "goal": goal,
            "primary_path": list(path),
            "backup_paths": list(robot.backup_paths),
            "risk_cells": risk_cells,
            "chosen_next": path[0] if path else None,
            "criterion": "vàng=primary, xanh=backup, cam=ô rủi ro; nếu collapse thì hủy primary và bật backup",
        }

    def build_andor_backup_paths(
        self,
        robot: Robot,
        start: tuple[int, int],
        goal: tuple[int, int],
        blocked: set[tuple[int, int]] | None = None,
        limit: int = 2,
    ) -> list[dict]:
        if not goal:
            return []
        blocked = set(blocked or set())
        candidates: list[dict] = []
        seen_paths: set[tuple[tuple[int, int], ...]] = set()


        variants = [set(blocked)]


        weak_cells = {
            (x, y)
            for y, row in enumerate(self.map)
            for x, tile in enumerate(row)
            if tile == "x" and (x, y) not in blocked
        }
        if weak_cells:
            variants.append(set(blocked) | set(sorted(weak_cells, key=lambda p: manhattan(start, p))[:2]))
        variants.append(set(blocked))

        for avoid in variants:
            path = self.find_path_avoiding(robot, start, goal, avoid)
            key = tuple(path)
            if not path or key in seen_paths:
                continue
            seen_paths.add(key)
            score = self.score_andor_backup_path(robot, path)
            candidates.append({
                "index": len(candidates) + 1,
                "path": path,
                "score": round(score, 1),
                "reason": "tránh ô sập/rủi ro",
            })
            if len(candidates) >= limit:
                break

        candidates.sort(key=lambda item: (float(item.get("score", 9999)), len(item.get("path", []))))
        for i, item in enumerate(candidates, start=1):
            item["index"] = i
        return candidates[:limit]

    def find_path_avoiding(
        self,
        robot: Robot,
        start: tuple[int, int],
        goal: tuple[int, int],
        blocked: set[tuple[int, int]],
    ) -> list[tuple[int, int]]:
        if start == goal:
            return []
        heap: list[tuple[float, float, tuple[int, int]]] = [(manhattan(start, goal), 0.0, start)]
        came: dict[tuple[int, int], tuple[int, int] | None] = {start: None}
        costs: dict[tuple[int, int], float] = {start: 0.0}
        while heap:
            _prio, spent, current = heapq.heappop(heap)
            if current == goal:
                break
            for nxt in self.blind_neighbors(robot, current):
                if nxt in blocked:
                    continue
                tile = self.map[nxt[1]][nxt[0]]
                risk = 4.0 if tile == "x" else 0.0
                risk += 1.5 if tile == "S" else 0.0
                new_cost = spent + self.tile_cost(robot, nxt) + self.tile_damage(robot, tile) * 2.0 + risk
                if nxt not in costs or new_cost < costs[nxt]:
                    costs[nxt] = new_cost
                    came[nxt] = current
                    heapq.heappush(heap, (new_cost + manhattan(nxt, goal), new_cost, nxt))
        return self.reconstruct(came, start, goal)

    def score_andor_backup_path(self, robot: Robot, path: list[tuple[int, int]]) -> float:
        score = float(len(path))
        for pos in path:
            tile = self.map[pos[1]][pos[0]]
            score += self.tile_cost(robot, pos)
            score += self.tile_damage(robot, tile) * 2.0
            if tile == "x":
                score += 4.0
            if tile == "S":
                score += 1.5
        return score

    def passable(self, robot: Robot, pos: tuple[int, int], online: bool = False) -> bool:
        x, y = pos
        if not (0 <= y < len(self.map) and 0 <= x < len(self.map[0])):
            return False
        if online and pos not in self.revealed:
            return False
        info = TILES.get(self.map[y][x], TILES["."])
        return not info.get("blocked") and int(robot.spec["strength"]) >= int(info.get("strength_required", 0))

    def neighbors(self, pos: tuple[int, int]) -> list[tuple[int, int]]:
        x, y = pos
        return [
            (x + dx, y + dy)
            for dx, dy in BLIND_SEARCH_DIRECTIONS
            if 0 <= x + dx < len(self.map[0]) and 0 <= y + dy < len(self.map)
        ]

    def blind_neighbors(self, robot: Robot, pos: tuple[int, int], online: bool = False) -> list[tuple[int, int]]:
        return [n for n in self.neighbors(pos) if self.passable(robot, n, online=online)]

    def ordered_neighbors(self, robot: Robot, pos: tuple[int, int], goal: tuple[int, int], online: bool = False) -> list[tuple[int, int]]:
        options = self.blind_neighbors(robot, pos, online=online)
        options.sort(key=lambda p: (manhattan(p, goal), self.tile_cost(robot, p)))
        return options

    def tile_cost(self, robot: Robot, pos: tuple[int, int]) -> float:
        info = TILES.get(self.map[pos[1]][pos[0]], TILES["."])
        cost = float(info.get("cost", 1)) + (8 if pos in self.user_dangers else 0)
        algo = robot.spec["algorithm"]
        if algo in {"A*", "IDA*", "AND-OR Search", "Conformant Search", "Belief-State AND-OR", "Alpha-Beta", "Expectimax", "Minimax"}:
            cost += float(info.get("damage", 0)) * 0.8
        if self.is_adversarial() and pos in self.adversary_heat and algo in {"Minimax", "Alpha-Beta", "Expectimax"}:
            heat = self.adversary_heat[pos]
            factor = 2.0 if algo == "Minimax" else 1.4 if algo == "Alpha-Beta" else 1.0
            cost += heat * factor
        if algo == "Greedy":
            cost = 1 + float(info.get("damage", 0)) * 0.2
        if algo == "Simulated Annealing" and random.random() < 0.18:
            cost *= 0.55
        return cost

    def tile_damage(self, robot: Robot, tile: str) -> int:
        damage = int(TILES.get(tile, TILES["."]).get("damage", 0))
        if tile == "S" and robot.smoke_filter:
            damage = max(0, damage - 3)
        if robot.spec["algorithm"] in {"Minimax", "Alpha-Beta", "Expectimax"}:
            damage = max(0, damage - 2)
        return damage

    def search_bfs(self, robot: Robot, start: tuple[int, int], goal: tuple[int, int]) -> tuple[list[tuple[int, int]], int]:
        frontier = [start]
        came = {start: None}
        expanded = 0

        def append_event(evt: dict) -> None:
            events = getattr(self, "_last_search_events", None)
            if events is not None and len(events) < 900:
                events.append(evt)

        while frontier:
            memory = len(frontier) + len(came)
            self._touch_search_memory(memory, len(frontier))
            current = frontier.pop(0)
            expanded += 1
            self._append_search_trace(current)
            if current == goal:
                append_event({
                    "type": "goal", "algo": "BFS", "pos": current,
                    "memory": memory, "frontier_size": len(frontier),
                    "criterion": "BFS giữ queue + visited nên RAM tăng theo bề rộng frontier",
                })
                break
            generated = []
            for nxt in self.blind_neighbors(robot, current):
                if nxt not in came:
                    came[nxt] = current
                    frontier.append(nxt)
                    generated.append({"pos": nxt})
            append_event({
                "type": "expand", "algo": "BFS", "pos": current,
                "memory": memory, "frontier_size": len(frontier),
                "generated": generated[:10], "frontier": frontier[:80],
                "criterion": "mở rộng theo từng lớp; RAM = queue + visited",
            })
        return self.reconstruct(came, start, goal), expanded

    def search_dfs(self, robot: Robot, start: tuple[int, int], goal: tuple[int, int]) -> tuple[list[tuple[int, int]], int]:
        stack = [start]
        came = {start: None}
        expanded = 0

        def append_event(evt: dict) -> None:
            events = getattr(self, "_last_search_events", None)
            if events is not None and len(events) < 900:
                events.append(evt)

        while stack and expanded < 160:


            memory = len(stack) + 1
            self._touch_search_memory(memory, len(stack))
            current = stack.pop()
            expanded += 1
            self._append_search_trace(current)
            if current == goal:
                append_event({
                    "type": "goal", "algo": "DFS", "pos": current,
                    "memory": memory, "frontier_size": len(stack),
                    "criterion": "DFS giữ stack hẹp nên RAM thấp, nhưng dễ đi sâu vào nhánh sai",
                })
                break
            generated = []


            for nxt in reversed(self.blind_neighbors(robot, current)):
                if nxt not in came:
                    came[nxt] = current
                    stack.append(nxt)
                    generated.append({"pos": nxt})
            append_event({
                "type": "expand", "algo": "DFS", "pos": current,
                "memory": memory, "frontier_size": len(stack),
                "generated": generated[:10], "frontier": stack[-80:],
                "criterion": "đi sâu theo stack; RAM phụ thuộc stack hiện tại",
            })
        return self.reconstruct(came, start, goal), expanded

    def search_ids(self, robot: Robot, start: tuple[int, int], goal: tuple[int, int]) -> tuple[list[tuple[int, int]], int]:
        total_expanded = 0
        max_depth = len(self.map) * len(self.map[0])
        iterations = 0
        for depth_limit in range(self.ids_start_depth, min(max_depth, 48) + 1, 2):
            iterations += 1
            self._last_search_ids_iterations = iterations
            path, expanded = self.search_depth_limited(robot, start, goal, depth_limit)
            total_expanded += expanded
            if path:
                robot.status = f"IDS tim thay voi depth {depth_limit}"
                self._last_search_note = f"IDS: {iterations} vòng depth-limit, RAM thấp nhưng phải lặp lại"
                self._last_search_cycles = total_expanded
                return path, total_expanded
        self._last_search_note = f"IDS: {iterations} vòng depth-limit nhưng chưa tìm thấy"
        self._last_search_cycles = total_expanded
        return [], total_expanded

    def search_depth_limited(
        self,
        robot: Robot,
        start: tuple[int, int],
        goal: tuple[int, int],
        depth_limit: int,
    ) -> tuple[list[tuple[int, int]], int]:
        stack = [(start, 0)]
        came = {start: None}
        depth_seen = {start: 0}
        expanded = 0

        def append_event(evt: dict) -> None:
            events = getattr(self, "_last_search_events", None)
            if events is not None and len(events) < 900:
                events.append(evt)

        append_event({
            "type": "depth_limit_start", "algo": "IDS", "pos": start,
            "depth_limit": depth_limit, "memory": 1,
            "criterion": "IDS chạy DFS với giới hạn độ sâu rồi tăng dần",
        })
        while stack:
            current, depth = stack.pop()
            memory = depth + 1
            self._touch_search_memory(memory, len(stack))
            expanded += 1
            self._append_search_trace(current)
            if current == goal:
                append_event({
                    "type": "goal", "algo": "IDS", "pos": current,
                    "depth": depth, "depth_limit": depth_limit, "memory": memory,
                    "criterion": "tìm thấy trong giới hạn depth hiện tại",
                })
                return self.reconstruct(came, start, goal), expanded
            if depth >= depth_limit:
                append_event({
                    "type": "depth_prune", "algo": "IDS", "pos": current,
                    "depth": depth, "depth_limit": depth_limit, "memory": memory,
                    "criterion": "cắt nhánh vì chạm giới hạn độ sâu",
                })
                continue
            generated = []


            for nxt in reversed(self.blind_neighbors(robot, current)):
                next_depth = depth + 1
                if nxt not in depth_seen or next_depth < depth_seen[nxt]:
                    depth_seen[nxt] = next_depth
                    came[nxt] = current
                    stack.append((nxt, next_depth))
                    generated.append({"pos": nxt, "depth": next_depth})
            append_event({
                "type": "expand", "algo": "IDS", "pos": current,
                "depth": depth, "depth_limit": depth_limit, "memory": memory,
                "generated": generated[:10],
                "criterion": "DFS giới hạn độ sâu; RAM theo depth hiện tại",
            })
        return [], expanded

    def search_cost_based(self, robot: Robot, start: tuple[int, int], goal: tuple[int, int]) -> tuple[list[tuple[int, int]], int]:
        heap = [(0.0, start)]
        came = {start: None}
        costs = {start: 0.0}
        expanded = 0
        while heap:
            self._touch_search_memory(len(heap) + len(costs), len(heap))
            _, current = heapq.heappop(heap)
            expanded += 1
            self._append_search_trace(current)
            if current == goal:
                break
            for nxt in self.blind_neighbors(robot, current):
                new_cost = costs[current] + self.tile_cost(robot, nxt)
                if nxt not in costs or new_cost < costs[nxt]:
                    costs[nxt] = new_cost
                    came[nxt] = current
                    heapq.heappush(heap, (new_cost, nxt))
        return self.reconstruct(came, start, goal), expanded

    def search_csp_guided(self, robot: Robot, start: tuple[int, int], goal: tuple[int, int]) -> tuple[list[tuple[int, int]], int]:
        heap = [(float(manhattan(start, goal)), 0.0, start)]
        came = {start: None}
        costs = {start: 0.0}
        expanded = 0
        closed: set[tuple[int, int]] = set()
        method = self.robot_csp_method(robot) or "chưa gán"
        planner = str(robot.spec.get("planning_algorithm", self.scenario.get("planning_algorithm", "A*")))
        task = self.csp_tasks.get(goal, {})
        allowed = set(task.get("methods", task.get("algorithms", [])))
        explicit_constraints = [key for key in ("min_scan", "min_strength", "max_damage", "max_route") if key in task]
        domain_size = len(allowed) if allowed else len(self.csp_methods())
        constraint_text = self.csp_task_text(goal) if goal in self.csp_tasks else "không có ràng buộc đặc biệt"

        def r1(value: float) -> float:
            return round(float(value), 1)

        def append_event(evt: dict) -> None:
            events = getattr(self, "_last_search_events", None)
            if events is not None and len(events) < 900:
                events.append(evt)

        def step_cost(pos: tuple[int, int]) -> float:

            return self.csp_astar_step_cost(robot, pos)

        append_event({
            "type": "csp_plan_method",
            "algo": planner,
            "method": method,
            "pos": start,
            "g": 0,
            "h": r1(manhattan(start, goal)),
            "f": r1(manhattan(start, goal)),
            "domain_size": domain_size,
            "constraint": constraint_text,
            "explicit_constraints": explicit_constraints,
            "memory": len(heap) + len(costs) + max(0, domain_size),
            "criterion": f"Đội đã có bảng kế hoạch bằng CSP {method}; cố định {planner} lập đường theo chi phí trước khi robot chạy",
        })

        while heap:
            self._touch_search_memory(len(heap) + len(costs) + max(0, domain_size), len(heap))
            _priority, spent, current = heapq.heappop(heap)
            if current in closed:
                continue
            closed.add(current)
            expanded += 1
            self._append_search_trace(current)
            h_current = float(manhattan(current, goal))
            risk_here = self.tile_damage(robot, self.map[current[1]][current[0]])
            memory = len(heap) + len(costs) + max(0, domain_size)
            if current == goal:
                append_event({
                    "type": "goal",
                    "algo": planner,
                    "method": method,
                    "pos": current,
                    "g": r1(spent),
                    "h": r1(h_current),
                    "f": r1(spent + h_current),
                    "domain_size": domain_size,
                    "constraint": constraint_text,
                    "risk": risk_here,
                    "frontier": [item[2] for item in heap[:60]],
                    "memory": memory,
                    "criterion": f"{planner} đã lập xong path chi phí thấp; chuyển từ lập kế hoạch sang thực thi",
                })
                break
            generated: list[dict] = []
            for nxt in self.blind_neighbors(robot, current):
                new_cost = spent + step_cost(nxt)
                if nxt not in costs or new_cost < costs[nxt]:
                    costs[nxt] = new_cost
                    came[nxt] = current
                    h_cost = float(manhattan(nxt, goal))
                    priority = new_cost + h_cost
                    heapq.heappush(heap, (priority, new_cost, nxt))
                    generated.append({
                        "pos": nxt,
                        "g": r1(new_cost),
                        "h": r1(h_cost),
                        "f": r1(priority),
                        "domain": domain_size,
                    })
            frontier = []
            for _prio, _spent, pos in sorted(heap)[:80]:
                if pos not in closed and pos not in frontier:
                    frontier.append(pos)
            append_event({
                "type": "csp_step",
                "algo": planner,
                "method": method,
                "pos": current,
                "g": r1(spent),
                "h": r1(h_current),
                "f": r1(spent + h_current),
                "domain_size": domain_size,
                "constraint": constraint_text,
                "generated": generated[:10],
                "frontier": frontier,
                "chosen_next": frontier[0] if frontier else None,
                "risk": risk_here,
                "memory": memory,
                "criterion": f"{planner} chọn node có f=g+h nhỏ nhất; {method} là phương thức lập kế hoạch CSP chung của cả đội",
            })
        self._last_search_note = f"CSP lập bảng bằng {method}; {planner} lập kế hoạch theo chi phí xong mới cho robot chạy"
        return self.reconstruct(came, start, goal), expanded

    def adversarial_cell_risk(self, robot: Robot, pos: tuple[int, int]) -> float:
        tile = self.map[pos[1]][pos[0]]
        heat = float(self.adversary_heat.get(pos, 0))
        probs = getattr(self, "adversary_probabilities", {}) or {}
        impact = self.level12_boss_impact_risk(robot, pos) if (pos in probs or pos in self.adversary_heat) else 0.0
        risk = self.tile_damage(robot, tile) * 4.0 + self.tile_cost(robot, pos)
        risk += sum(1 for n in self.neighbors(pos) if self.map[n[1]][n[0]] == "F") * 2.0
        risk += heat * 2.0
        if pos in getattr(self, "level12_forced_avoid_cells", set()):

            risk += 999.0
        algo = robot.spec["algorithm"]
        if algo == "Minimax":

            if pos == getattr(self, "adversary_worst_cell", None):
                risk += max(impact, 1.0) * 2.2
            else:
                risk += impact * 1.1 + heat * 3.0
        elif algo == "Alpha-Beta":

            if heat >= 3 or impact >= 18:
                risk += 22.0
        elif algo == "Expectimax":

            probability = float(probs.get(pos, 0.0))
            risk += probability * impact

            risk += sum(float(probs.get(n, 0.0)) * self.level12_boss_impact_risk(robot, n) for n in self.neighbors(pos)) * 0.18
        return risk

    def search_adversarial_path(self, robot: Robot, start: tuple[int, int], goal: tuple[int, int]) -> tuple[list[tuple[int, int]], int]:
        heap = [(manhattan(start, goal), 0.0, start)]
        came = {start: None}
        costs = {start: 0.0}
        expanded = 0
        closed: set[tuple[int, int]] = set()

        def r1(value: float) -> float:
            return round(float(value), 1)

        def append_event(evt: dict) -> None:
            events = getattr(self, "_last_search_events", None)
            if events is not None and len(events) < 900:
                events.append(evt)

        while heap:
            self._touch_search_memory(len(heap) + len(costs), len(heap))
            _priority, spent, current = heapq.heappop(heap)
            if current in closed:
                continue
            closed.add(current)
            expanded += 1
            self._append_search_trace(current)
            h_current = float(manhattan(current, goal))
            current_heat = self.adversary_heat.get(current, 0)
            current_prob = float((getattr(self, "adversary_probabilities", {}) or {}).get(current, 0.0))
            current_impact = self.level12_boss_impact_risk(robot, current) if current_prob or current_heat else 0.0
            current_risk = self.adversarial_cell_risk(robot, current)
            if current == goal:
                append_event({
                    "type": "goal",
                    "algo": robot.spec["algorithm"],
                    "pos": current,
                    "g": r1(spent),
                    "h": r1(h_current),
                    "f": r1(spent + h_current),
                    "risk": r1(current_risk),
                    "heat": current_heat,
                    "probability": r1(current_prob * 100),
                    "impact": r1(current_impact),
                    "expected": r1(current_prob * current_impact),
                    "frontier": [item[2] for item in heap[:60]],
                })
                break
            generated: list[dict] = []
            alpha_beta_cuts_here = 0
            for nxt in self.blind_neighbors(robot, current):
                if robot.spec["algorithm"] == "Alpha-Beta" and self.adversary_heat.get(nxt, 0) >= 3:
                    alpha_beta_cuts_here += 1
                cell_risk = self.adversarial_cell_risk(robot, nxt)
                new_cost = spent + cell_risk
                if nxt not in costs or new_cost < costs[nxt]:
                    costs[nxt] = new_cost
                    came[nxt] = current
                    h_cost = float(manhattan(nxt, goal))
                    priority = new_cost + h_cost
                    heapq.heappush(heap, (priority, new_cost, nxt))
                    generated.append({
                        "pos": nxt,
                        "score": r1(cell_risk),
                        "risk": r1(cell_risk),
                        "heat": self.adversary_heat.get(nxt, 0),
                        "probability": r1(float((getattr(self, "adversary_probabilities", {}) or {}).get(nxt, 0.0)) * 100),
                        "impact": r1(self.level12_boss_impact_risk(robot, nxt) if nxt in (getattr(self, "adversary_probabilities", {}) or {}) else 0.0),
                        "f": r1(priority),
                    })
            frontier = []
            for _prio, _spent, pos in sorted(heap)[:80]:
                if pos not in closed and pos not in frontier:
                    frontier.append(pos)
            self._last_search_branch_cuts = int(getattr(self, "_last_search_branch_cuts", 0)) + alpha_beta_cuts_here
            append_event({
                "type": "adversarial_step",
                "algo": robot.spec["algorithm"],
                "pos": current,
                "g": r1(spent),
                "h": r1(h_current),
                "f": r1(spent + h_current),
                "risk": r1(current_risk),
                "heat": current_heat,
                "probability": r1(current_prob * 100),
                "impact": r1(current_impact),
                "expected": r1(current_prob * current_impact),
                "generated": generated[:10],
                "frontier": frontier,
                "chosen_next": frontier[0] if frontier else None,
                "branch_cuts": alpha_beta_cuts_here,
                "criterion": "Minimax né worst-case impact; Alpha-Beta cắt nhánh nguy hiểm; Expectimax so path_cost + ΣP×impact",
            })
        return self.reconstruct(came, start, goal), expanded

    def search_ida_star(self, robot: Robot, start: tuple[int, int], goal: tuple[int, int]) -> tuple[list[tuple[int, int]], int]:
        bound = float(manhattan(start, goal))
        max_bound = 320.0
        total_expanded = 0
        pruned_nodes = 0
        iterations = 0
        path_stack = [start]
        visited = {start}

        def r1(value: float) -> float:
            return round(float(value), 1)

        def append_event(evt: dict) -> None:
            events = getattr(self, "_last_search_events", None)
            if events is not None and len(events) < 900:
                events.append(evt)

        def dfs(current: tuple[int, int], g_cost: float, limit: float) -> tuple[float, list[tuple[int, int]] | None]:
            nonlocal total_expanded, pruned_nodes
            self._touch_search_memory(len(path_stack), 1)
            if total_expanded >= IDA_STAR_NODE_LIMIT:
                self._last_search_aborted = True
                append_event({
                    "type": "abort",
                    "algo": "IDA*",
                    "pos": current,
                    "threshold": r1(limit),
                    "expanded": total_expanded,
                    "criterion": "vượt giới hạn node an toàn; dùng A* dự phòng nếu cần",
                    "path": path_stack.copy(),
                })
                return float("inf"), None
            h_cost = float(manhattan(current, goal))
            f_cost = g_cost + h_cost
            if f_cost > limit:
                pruned_nodes += 1
                append_event({
                    "type": "prune",
                    "algo": "IDA*",
                    "pos": current,
                    "g": r1(g_cost),
                    "h": r1(h_cost),
                    "f": r1(f_cost),
                    "threshold": r1(limit),
                    "memory": len(path_stack),
                    "path": path_stack.copy(),
                })
                return f_cost, None
            total_expanded += 1
            self._append_search_trace(current)
            append_event({
                "type": "goal" if current == goal else "expand",
                "algo": "IDA*",
                "pos": current,
                "g": r1(g_cost),
                "h": r1(h_cost),
                "f": r1(f_cost),
                "threshold": r1(limit),
                "memory": len(path_stack),
                "path": path_stack.copy(),
            })
            if current == goal:
                return f_cost, path_stack[1:].copy()
            next_limit = float("inf")
            for nxt in self.ordered_neighbors(robot, current, goal):
                if nxt in visited:
                    continue
                visited.add(nxt)
                path_stack.append(nxt)
                over, result = dfs(nxt, g_cost + self.tile_cost(robot, nxt), limit)
                if result is not None:
                    return over, result
                if getattr(self, "_last_search_aborted", False):
                    path_stack.pop()
                    visited.remove(nxt)
                    return float("inf"), None
                next_limit = min(next_limit, over)
                path_stack.pop()
                visited.remove(nxt)
                append_event({
                    "type": "backtrack",
                    "algo": "IDA*",
                    "pos": current,
                    "from": nxt,
                    "threshold": r1(limit),
                    "memory": len(path_stack),
                    "path": path_stack.copy(),
                })
            return next_limit, None

        while bound <= max_bound:
            iterations += 1
            self._last_search_ida_iterations = iterations
            self._last_search_ida_threshold = bound
            append_event({"type": "threshold_start", "algo": "IDA*", "pos": start, "threshold": r1(bound), "path": [start]})
            path_stack[:] = [start]
            visited.clear()
            visited.add(start)
            next_bound, result = dfs(start, 0.0, bound)
            self._last_search_cycles = total_expanded
            self._last_search_pruned_nodes = pruned_nodes
            if result is not None:
                self._last_search_note = f"IDA*: {iterations} threshold, RAM stack thấp, cycles cao"
                return result, total_expanded
            if getattr(self, "_last_search_aborted", False):
                self._last_search_note = f"IDA*: quá {IDA_STAR_NODE_LIMIT} cycles, cần fallback"
                return [], total_expanded
            if next_bound == float("inf"):
                return [], total_expanded
            append_event({
                "type": "threshold_raise",
                "algo": "IDA*",
                "pos": start,
                "threshold": r1(bound),
                "new_threshold": r1(next_bound),
            })
            bound = next_bound
        self._last_search_cycles = total_expanded
        self._last_search_pruned_nodes = pruned_nodes
        return [], total_expanded

    def search_and_or(self, robot: Robot, start: tuple[int, int], goal: tuple[int, int]) -> tuple[list[tuple[int, int]], int]:
        heap = [(manhattan(start, goal), 0.0, start)]
        came = {start: None}
        costs = {start: 0.0}
        expanded = 0
        closed: set[tuple[int, int]] = set()

        def r1(value: float) -> float:
            return round(float(value), 1)

        def append_event(evt: dict) -> None:
            events = getattr(self, "_last_search_events", None)
            if events is not None and len(events) < 900:
                events.append(evt)

        while heap:
            _priority, spent, current = heapq.heappop(heap)
            if current in closed:
                continue
            closed.add(current)
            expanded += 1
            self._append_search_trace(current)
            if current == goal:
                append_event({"type": "goal", "algo": "AND-OR Search", "pos": current, "g": r1(spent)})
                break

            generated: list[dict] = []
            for nxt in self.ordered_neighbors(robot, current, goal):
                tile = self.map[nxt[1]][nxt[0]]
                outcomes = self.and_or_outcomes(current, nxt)
                risk = 0.0
                if tile == "x":


                    risk += float(self.scenario.get("andor_x_risk_penalty", 8.0))
                if nxt not in self.revealed:
                    risk += 3.0


                backup_options = [p for p in self.blind_neighbors(robot, current) if p != nxt]
                if any(item.get("name") in {"collapse", "blocked_or_danger"} for item in outcomes) and not backup_options:
                    risk += 20.0
                new_cost = spent + self.tile_cost(robot, nxt) + risk
                if nxt not in costs or new_cost < costs[nxt]:
                    costs[nxt] = new_cost
                    came[nxt] = current
                    heapq.heappush(heap, (new_cost + manhattan(nxt, goal), new_cost, nxt))
                    generated.append({"pos": nxt, "score": r1(new_cost), "f": r1(new_cost + manhattan(nxt, goal)), "outcomes": outcomes})

            frontier = []
            for _prio, _spent, pos in sorted(heap)[:80]:
                if pos not in closed and pos not in frontier:
                    frontier.append(pos)
            action = frontier[0] if frontier else (generated[0]["pos"] if generated else None)
            outcomes = self.and_or_outcomes(current, action) if isinstance(action, tuple) else []
            append_event({
                "type": "and_or_branch",
                "algo": "AND-OR Search",
                "pos": current,
                "action": action,
                "outcomes": outcomes,
                "generated": generated[:10],
                "frontier": frontier,
                "chosen_next": action,
                "backup": frontier[1] if len(frontier) > 1 else None,
                "criterion": "OR chọn hành động; AND kiểm tra các kết quả safe/collapse/blocked",
            })
        return self.reconstruct(came, start, goal), expanded

    def and_or_outcomes(self, current: tuple[int, int], action: tuple[int, int] | None) -> list[dict]:
        if not isinstance(action, tuple):
            return []
        tile = self.map[action[1]][action[0]]
        if tile == "x":
            return [
                {"name": "safe", "pos": action},
                {"name": "collapse", "pos": current},
            ]
        if action not in self.revealed:
            return [
                {"name": "passable", "pos": action},
                {"name": "blocked_or_danger", "pos": current},
            ]
        if tile == "S":
            return [
                {"name": "clear_sensor", "pos": action},
                {"name": "uncertain_sensor", "pos": action},
            ]
        return [{"name": "normal", "pos": action}]

    def search_conformant(self, robot: Robot, start: tuple[int, int], goal: tuple[int, int]) -> tuple[list[tuple[int, int]], int]:
        heap = [(manhattan(start, goal), 0.0, start)]
        came = {start: None}
        costs = {start: 0.0}
        expanded = 0
        closed: set[tuple[int, int]] = set()
        belief = sorted(set(self.hidden_victims) | ({goal} if goal in self.hidden_victims else set()))

        def r1(value: float) -> float:
            return round(float(value), 1)

        def append_event(evt: dict) -> None:
            events = getattr(self, "_last_search_events", None)
            if events is not None and len(events) < 900:
                events.append(evt)

        while heap:
            _priority, spent, current = heapq.heappop(heap)
            if current in closed:
                continue
            closed.add(current)
            expanded += 1
            self._append_search_trace(current)
            remaining = [p for p in belief if p not in closed]
            if current == goal:
                append_event({
                    "type": "goal",
                    "algo": "Conformant Search",
                    "pos": current,
                    "belief": remaining,
                    "belief_count": len(remaining),
                    "g": r1(spent),
                })
                break
            generated: list[dict] = []
            for nxt in self.blind_neighbors(robot, current):
                new_cost = spent + self.tile_cost(robot, nxt)
                if nxt not in costs or new_cost < costs[nxt]:
                    costs[nxt] = new_cost
                    came[nxt] = current
                    priority = new_cost + manhattan(nxt, goal)
                    heapq.heappush(heap, (priority, new_cost, nxt))
                    generated.append({"pos": nxt, "score": r1(new_cost), "f": r1(priority)})
            frontier = []
            for _prio, _spent, pos in sorted(heap)[:80]:
                if pos not in closed and pos not in frontier:
                    frontier.append(pos)
            append_event({
                "type": "belief_step",
                "algo": "Conformant Search",
                "pos": current,
                "belief": remaining,
                "belief_count": len(remaining),
                "generated": generated[:10],
                "frontier": frontier,
                "chosen_next": frontier[0] if frontier else None,
                "criterion": "không quan sát; đi theo kế hoạch bao phủ vị trí nghi ngờ",
            })
        return self.reconstruct(came, start, goal), expanded

    def search_belief_and_or(self, robot: Robot, start: tuple[int, int], goal: tuple[int, int]) -> tuple[list[tuple[int, int]], int]:
        heap = [(manhattan(start, goal), 0.0, start)]
        came = {start: None}
        costs = {start: 0.0}
        expanded = 0
        closed: set[tuple[int, int]] = set()
        belief_candidates = sorted(set(self.victims) | set(self.hidden_victims) | {goal}, key=lambda p: (manhattan(start, p), p[1], p[0]))

        def r1(value: float) -> float:
            return round(float(value), 1)

        def append_event(evt: dict) -> None:
            events = getattr(self, "_last_search_events", None)
            if events is not None and len(events) < 900:
                events.append(evt)

        while heap:
            _priority, spent, current = heapq.heappop(heap)
            if current in closed:
                continue
            closed.add(current)
            expanded += 1
            self._append_search_trace(current)
            visible_belief = [p for p in belief_candidates if p not in closed]
            uncertainty_here = self.uncertainty_penalty(current)
            if current == goal:
                append_event({
                    "type": "goal",
                    "algo": "Belief-State AND-OR",
                    "pos": current,
                    "belief": visible_belief,
                    "belief_count": len(visible_belief),
                    "uncertainty": r1(uncertainty_here),
                    "g": r1(spent),
                })
                break
            generated: list[dict] = []
            for nxt in self.blind_neighbors(robot, current):
                tile = self.map[nxt[1]][nxt[0]]
                uncertainty = self.uncertainty_penalty(nxt)
                percept_risk = 4.0 if tile == "S" else 0.0
                new_cost = spent + self.tile_cost(robot, nxt) + uncertainty + percept_risk
                if nxt not in costs or new_cost < costs[nxt]:
                    costs[nxt] = new_cost
                    came[nxt] = current
                    priority = new_cost + manhattan(nxt, goal)
                    heapq.heappush(heap, (priority, new_cost, nxt))
                    generated.append({"pos": nxt, "score": r1(new_cost), "f": r1(priority), "uncertainty": r1(uncertainty)})
            frontier = []
            for _prio, _spent, pos in sorted(heap)[:80]:
                if pos not in closed and pos not in frontier:
                    frontier.append(pos)
            chosen = frontier[0] if frontier else None
            append_event({
                "type": "belief_and_or_step",
                "algo": "Belief-State AND-OR",
                "pos": current,
                "belief": visible_belief[:8],
                "belief_count": len(visible_belief),
                "uncertainty": r1(uncertainty_here),
                "generated": generated[:10],
                "frontier": frontier,
                "chosen_next": chosen,
                "outcomes": self.and_or_outcomes(current, chosen),
                "criterion": "cập nhật belief từ vùng đã reveal và rẽ nhánh theo percept",
            })
        return self.reconstruct(came, start, goal), expanded

    def local_score(self, robot: Robot, pos: tuple[int, int], goal: tuple[int, int]) -> float:
        tile = self.map[pos[1]][pos[0]]
        danger = 5.0 if pos in self.user_dangers else 0.0
        return (
            float(manhattan(pos, goal))
            + self.tile_cost(robot, pos) * 0.45
            + self.tile_damage(robot, tile) * 1.2
            + danger
        )

    def search_simulated_annealing(self, robot: Robot, start: tuple[int, int], goal: tuple[int, int]) -> tuple[list[tuple[int, int]], int]:
        rng = random.Random((robot.rid + 1) * 104729 + self.tick_count * 37 + self.variant_id)
        current = start
        path: list[tuple[int, int]] = []
        expanded = 0
        temperature = 10.0
        cooling = 0.92
        max_steps = min(120, len(self.map) * len(self.map[0]))
        seen: set[tuple[int, int]] = {start}

        def r2(value: float) -> float:
            return round(float(value), 2)

        def append_event(evt: dict) -> None:
            events = getattr(self, "_last_search_events", None)
            if events is not None and len(events) < 900:
                events.append(evt)

        for _ in range(max_steps):
            self._touch_search_memory(len(path) + len(seen) + 1, 1)
            self._append_search_trace(current)
            expanded += 1
            current_score = self.local_score(robot, current, goal)
            if current == goal:
                append_event({"type": "goal", "algo": "Simulated Annealing", "pos": current, "score": r2(current_score)})
                return path, expanded

            options = self.blind_neighbors(robot, current)
            if not options:
                append_event({"type": "local_stuck", "algo": "Simulated Annealing", "pos": current, "score": r2(current_score)})
                return path, expanded


            candidate = rng.choice(options)
            candidate_score = self.local_score(robot, candidate, goal) + (1.5 if candidate in seen else 0.0)
            delta = candidate_score - current_score
            probability = 1.0 if delta <= 0 else math.exp(-delta / max(temperature, 0.01))
            accepted = delta <= 0 or rng.random() < probability
            append_event({
                "type": "anneal_step",
                "algo": "Simulated Annealing",
                "pos": current,
                "candidate": candidate,
                "generated": [{"pos": candidate, "score": r2(candidate_score), "f": r2(candidate_score)}],
                "chosen_next": candidate if accepted else None,
                "score": r2(current_score),
                "candidate_score": r2(candidate_score),
                "delta": r2(delta),
                "temperature": r2(temperature),
                "probability": r2(probability),
                "accepted": accepted,
                "criterion": "nhận bước tốt hơn hoặc nhận bước xấu theo xác suất exp(-Δ/T)",
            })
            if accepted:
                path.append(candidate)
                current = candidate
                seen.add(candidate)
            temperature *= cooling
        return path, expanded

    def search_local_beam(self, robot: Robot, start: tuple[int, int], goal: tuple[int, int], k: int = 3) -> tuple[list[tuple[int, int]], int]:
        beams: list[tuple[float, list[tuple[int, int]], tuple[int, int]]] = [(self.local_score(robot, start, goal), [], start)]
        expanded = 0
        max_rounds = min(90, len(self.map) * len(self.map[0]))

        def r2(value: float) -> float:
            return round(float(value), 2)

        def append_event(evt: dict) -> None:
            events = getattr(self, "_last_search_events", None)
            if events is not None and len(events) < 900:
                events.append(evt)

        for round_no in range(1, max_rounds + 1):
            candidates: list[tuple[float, list[tuple[int, int]], tuple[int, int], int]] = []
            beam_positions = [pos for _score, _path, pos in beams]
            self._touch_search_memory(len(beams) * max(1, k), len(beams))
            for beam_id, (_score, path, pos) in enumerate(beams, start=1):
                self._append_search_trace(pos)
                expanded += 1
                if pos == goal:
                    append_event({"type": "goal", "algo": "Local Beam Search", "pos": pos, "score": r2(_score), "beam_id": beam_id})
                    return path, expanded
                for nxt in self.blind_neighbors(robot, pos):
                    if nxt in path or nxt == start:
                        continue
                    new_path = path + [nxt]
                    score = self.local_score(robot, nxt, goal) + len(new_path) * 0.04
                    candidates.append((score, new_path, nxt, beam_id))

            if not candidates:
                best_score, best_path, best_pos = min(beams, key=lambda item: item[0])
                append_event({
                    "type": "local_stuck",
                    "algo": "Local Beam Search",
                    "pos": best_pos,
                    "score": r2(best_score),
                    "frontier": beam_positions,
                    "generated_count": 0,
                    "kept_count": len(beams),
                })
                return best_path, expanded

            candidates.sort(key=lambda item: (item[0], len(item[1]), manhattan(item[2], goal)))
            unique: list[tuple[float, list[tuple[int, int]], tuple[int, int], int]] = []
            seen_pos: set[tuple[int, int]] = set()
            for item in candidates:
                if item[2] in seen_pos:
                    continue
                seen_pos.add(item[2])
                unique.append(item)
                if len(unique) >= k:
                    break

            generated_events = [
                {"pos": pos, "score": r2(score), "f": r2(score), "beam": beam_id}
                for score, _path, pos, beam_id in candidates[:12]
            ]
            kept_positions = [pos for _score, _path, pos, _beam_id in unique]
            best_score, best_path, best_pos, best_beam_id = unique[0]
            append_event({
                "type": "beam_step",
                "algo": "Local Beam Search",
                "pos": best_pos,
                "score": r2(best_score),
                "round": round_no,
                "k": k,
                "beams": beam_positions,
                "frontier": kept_positions,
                "kept": kept_positions,
                "generated": generated_events,
                "generated_count": len(candidates),
                "kept_count": len(unique),
                "chosen_next": best_pos,
                "beam_id": best_beam_id,
                "criterion": "giữ k ứng viên có score thấp nhất",
            })

            for _score, path, pos, _beam_id in unique:
                if pos == goal:
                    append_event({"type": "goal", "algo": "Local Beam Search", "pos": pos, "score": r2(_score), "beam_id": _beam_id})
                    return path, expanded
            beams = [(score, path, pos) for score, path, pos, _beam_id in unique]

        best_score, best_path, best_pos = min(beams, key=lambda item: item[0])
        append_event({"type": "local_stuck", "algo": "Local Beam Search", "pos": best_pos, "score": r2(best_score), "kept_count": len(beams)})
        return best_path, expanded

    def search_best_first(self, robot: Robot, start: tuple[int, int], goal: tuple[int, int], greedy: bool = False, anneal: bool = False, online: bool = False) -> tuple[list[tuple[int, int]], int]:
        heap = [(0.0, 0.0, start)]
        came = {start: None}
        costs = {start: 0.0}
        expanded = 0
        closed: set[tuple[int, int]] = set()
        algo = robot.spec["algorithm"]
        record_events = algo in {"Greedy", "A*"}

        def r1(value: float) -> float:
            return round(float(value), 1)

        def append_event(evt: dict) -> None:
            events = getattr(self, "_last_search_events", None)
            if events is not None and len(events) < 900:
                events.append(evt)

        while heap:
            self._touch_search_memory(len(heap) + len(costs), len(heap))
            priority, spent, current = heapq.heappop(heap)
            if current in closed:
                continue
            closed.add(current)
            expanded += 1
            self._append_search_trace(current)
            generated: list[dict] = []
            h_current = float(manhattan(current, goal))
            current_f = h_current if greedy else spent + h_current
            if current == goal:
                if record_events:
                    append_event({
                        "type": "goal",
                        "algo": algo,
                        "pos": current,
                        "g": r1(spent),
                        "h": r1(h_current),
                        "f": r1(current_f),
                        "frontier": [item[2] for item in heap[:80]],
                        "closed": list(closed)[-100:],
                        "memory": len(heap) + len(costs),
                        "criterion": "h nhỏ nhất" if greedy else "f=g+h nhỏ nhất",
                    })
                break
            for nxt in self.ordered_neighbors(robot, current, goal, online=online):
                new_cost = spent + self.tile_cost(robot, nxt)
                if nxt not in costs or new_cost < costs[nxt]:
                    costs[nxt] = new_cost
                    came[nxt] = current
                    h_cost = float(manhattan(nxt, goal))
                    nxt_priority = h_cost if greedy else new_cost + h_cost
                    if anneal:
                        nxt_priority += random.uniform(-2.5, 2.5)
                    heapq.heappush(heap, (nxt_priority, new_cost, nxt))
                    generated.append({
                        "pos": nxt,
                        "g": r1(new_cost),
                        "h": r1(h_cost),
                        "f": r1(h_cost if greedy else new_cost + h_cost),
                    })
            if record_events:
                frontier = []
                for _prio, _spent, pos in sorted(heap)[:90]:
                    if pos not in closed and pos not in frontier:
                        frontier.append(pos)
                chosen_next = frontier[0] if frontier else None
                append_event({
                    "type": "expand",
                    "algo": algo,
                    "pos": current,
                    "g": r1(spent),
                    "h": r1(h_current),
                    "f": r1(current_f),
                    "frontier": frontier,
                    "generated": generated,
                    "chosen_next": chosen_next,
                    "closed": list(closed)[-100:],
                    "memory": len(heap) + len(costs),
                    "criterion": "h nhỏ nhất" if greedy else "f=g+h nhỏ nhất",
                })
        return self.reconstruct(came, start, goal), expanded

    def search_hill_climb(self, robot: Robot, start: tuple[int, int], goal: tuple[int, int]) -> tuple[list[tuple[int, int]], int]:
        current = start
        path: list[tuple[int, int]] = []
        seen: set[tuple[int, int]] = {start}
        expanded = 0

        def r2(value: float) -> float:
            return round(float(value), 2)

        def append_event(evt: dict) -> None:
            events = getattr(self, "_last_search_events", None)
            if events is not None and len(events) < 900:
                events.append(evt)

        for _ in range(80):
            self._touch_search_memory(len(path) + 1, 1)
            self._append_search_trace(current)
            current_score = self.local_score(robot, current, goal)
            if current == goal:
                append_event({"type": "goal", "algo": "Hill Climbing", "pos": current, "score": r2(current_score)})
                return path, expanded

            options = [n for n in self.blind_neighbors(robot, current) if n not in seen]
            expanded += len(options)
            scored = sorted((self.local_score(robot, n, goal), n) for n in options)
            generated = [{"pos": pos, "score": r2(score), "f": r2(score)} for score, pos in scored[:8]]
            if not scored:
                append_event({
                    "type": "local_stuck",
                    "algo": "Hill Climbing",
                    "pos": current,
                    "score": r2(current_score),
                    "generated": generated,
                    "criterion": "không còn hàng xóm hợp lệ chưa đi qua",
                })
                return path, expanded

            best_score, best = scored[0]
            improved = best_score < current_score
            append_event({
                "type": "local_step" if improved else "local_stuck",
                "algo": "Hill Climbing",
                "pos": current,
                "score": r2(current_score),
                "best_score": r2(best_score),
                "generated": generated,
                "frontier": [pos for _score, pos in scored[:6]],
                "chosen_next": best if improved else None,
                "criterion": "chỉ đi nếu score hàng xóm thấp hơn score hiện tại",
            })
            if not improved:
                return path, expanded
            path.append(best)
            seen.add(best)
            current = best
        return path, expanded

    def reconstruct(self, came: dict, start: tuple[int, int], goal: tuple[int, int]) -> list[tuple[int, int]]:
        if goal not in came:
            return []
        current = goal
        path = []
        while current != start:
            path.append(current)
            parent = came.get(current)
            if parent is None:
                return []
            current = parent
        path.reverse()
        return path

    def _reveal_entire_map(self) -> None:
        self.revealed = {(x, y) for y in range(len(self.map)) for x in range(len(self.map[0]))}
        if self.hidden_victims:
            self.victims.update(self.hidden_victims)
            self.hidden_victims.clear()

    def _reveal_area(self, center: tuple[int, int], radius: int) -> None:
        cx, cy = center
        for y in range(max(0, cy - radius), min(len(self.map), cy + radius + 1)):
            for x in range(max(0, cx - radius), min(len(self.map[0]), cx + radius + 1)):
                if manhattan((x, y), center) <= radius:
                    self.revealed.add((x, y))
                    if (x, y) in self.hidden_victims:
                        self.hidden_victims.remove((x, y))
                        self.victims.add((x, y))
                        self.log(f"Phát hiện nạn nhân ẩn tại {(x, y)}.", "DETECT", (x, y))
