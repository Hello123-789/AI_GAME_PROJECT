from __future__ import annotations

import time
from tkinter import messagebox

from .config import CELL, COLS, ITEMS, ROBOTS, ROWS
from .models import MissionModel, Robot
from .views import GameView


class GameController:

    def __init__(self, model: MissionModel, view: GameView) -> None:
        self.model = model
        self.view = view
        self.selected_robot: Robot | None = None
        self.mode = "select"
        self.pending_item: str | None = None
        self.logic_interval = 0.22
        self.render_interval_ms = 40
        self.last_logic_time = time.monotonic()
        self.view.bind(
            scenario_select=self.select_scenario,
            toggle=self.toggle_running,
            replay=self.replay,
            reset=self.reset,
            reload_assets=self.reload_assets,
            shop_select=self.update_shop_detail,
            buy_robot=self.buy_robot,
            roster_select=self.select_roster_robot,
            deploy=self.deploy_selected,
            recall=self.recall_selected,
            wave=self.create_wave,
            retarget=self.retarget_selected,
            mode=self.set_mode,
            use_item=self.use_item,
            analysis=self.show_analysis,
            canvas_click=self.on_canvas_click,
            andor_decision=self.andor_decision,
            node_speed=self.adjust_node_speed,
            csp_method=self.cycle_csp_method,
            csp_apply=self.apply_csp_method,
        )
        self.update_shop_detail()
        self.refresh()
        self.loop()

    def toggle_running(self) -> None:
        self.model.toggle_running()
        self.refresh()

    def replay(self) -> None:
        self.model.replay_same_layout()
        self.selected_robot = None
        self.mode = "select"
        self.pending_item = None
        self.last_logic_time = time.monotonic()
        self.view.reset_animation()
        self.view.clear_log()
        self.view.set_mode(self.mode)
        self.refresh()

    def reset(self) -> None:
        self.model.reset()
        self.selected_robot = None
        self.mode = "select"
        self.pending_item = None
        self.last_logic_time = time.monotonic()
        self.view.reset_animation()
        self.view.clear_log()
        self.view.set_mode(self.mode)
        self.refresh()

    def select_scenario(self) -> None:
        self.model.reset(self.view.selected_scenario_index())
        self.selected_robot = None
        self.mode = "select"
        self.pending_item = None
        self.last_logic_time = time.monotonic()
        self.view.reset_animation()
        self.view.clear_log()
        self.view.set_mode(self.mode)
        self.refresh()


        self.view.show_mission_briefing(self.model.mission_briefing_text())

    def reload_assets(self) -> None:
        self.view.reload_assets()
        self.model.message = "Đã tải lại PNG từ thư mục assets."
        self.model.log("Tải lại PNG: các tệp thiếu/không hợp lệ vẫn dùng hình vẽ mặc định.")
        self.refresh()

    def update_shop_detail(self) -> None:
        self.view.update_shop_detail(self.view.selected_shop_index())

    def buy_robot(self) -> None:
        robot = self.model.buy_robot(self.view.selected_shop_index())
        if robot:
            self.selected_robot = robot
        self.refresh()

    def select_roster_robot(self) -> None:
        index = self.view.selected_roster_index()
        robots = self.model.robots
        if index is not None and 0 <= index < len(robots):
            self.selected_robot = robots[index]
        self.refresh()

    def deploy_selected(self) -> None:
        self.model.deploy(self.selected_robot)
        self.refresh()

    def recall_selected(self) -> None:
        self.model.recall(self.selected_robot)
        self.refresh()

    def create_wave(self) -> None:
        wave = self.model.create_wave()
        if wave:
            self.selected_robot = wave[-1]
        self.refresh()

    def retarget_selected(self) -> None:
        self.model.retarget(self.selected_robot)
        self.refresh()

    def set_mode(self, mode: str) -> None:
        self.mode = mode
        self.pending_item = None
        if mode == "danger":
            self.model.message = "Bam mot ô tren ban do de danh dau nguy hiem."
        elif mode == "priority":
            self.model.message = "Bấm nạn nhân để đánh dấu ưu tiên."
        elif mode == "explain":
            self.model.message = "Chế độ giải thích: xem đường đi, chi phí và lý do robot chọn mục tiêu."
        else:
            self.model.message = "Bam ô tren ban do de xem thong tin."
        self.view.set_mode(mode)
        self.refresh()

    def use_item(self) -> None:
        name = self.view.item_name.get()
        if name in {"Máy quét khu vực", "Cầu tạm", "Bình dập lửa"}:
            if self.model.buy_point_item(name):
                self.pending_item = name
                self.mode = f"item:{name}"
                self.view.set_mode(self.mode)
        else:
            self.model.use_robot_item(name, self.selected_robot)
        self.refresh()

    def andor_decision(self, outcome: str) -> None:
        collapse = str(outcome).lower() == "collapse"
        self.model.resolve_andor_decision(collapse)
        self.refresh()

    def adjust_node_speed(self, direction: int = 1) -> None:
        self.model.adjust_search_visual_speed(int(direction))
        self.refresh()

    def cycle_csp_method(self, direction: int = 1) -> None:
        self.model.cycle_csp_assignment_method(int(direction))
        self.refresh()

    def apply_csp_method(self) -> None:
        self.model.apply_csp_planning_method()
        self.refresh()

    def on_canvas_click(self, event) -> None:
        x = int(event.x // CELL)
        y = int(event.y // CELL)
        if not (0 <= x < COLS and 0 <= y < ROWS):
            return
        pos = (x, y)
        if self.pending_item:
            self.model.apply_point_item(self.pending_item, pos)
            self.pending_item = None
            self.mode = "select"
            self.view.set_mode(self.mode)
        elif self.mode == "danger":
            self.model.mark_danger(pos)
        elif self.mode == "priority":
            self.model.mark_priority(pos)
        else:
            robot = self.robot_at(pos)
            if robot:
                self.selected_robot = robot
                self.model.message = f"Đã chọn {robot.label}."
            else:
                self.model.inspect_cell(pos)
        self.refresh()

    def robot_at(self, pos: tuple[int, int]) -> Robot | None:
        for robot in self.model.active:
            if robot.pos == pos:
                return robot
        return None

    def show_analysis(self) -> None:
        if not self.model.last_summary:
            self.model.last_summary = self.model.build_analysis(False, "Nhiệm vụ đang hoặc chưa hoàn tất.", self.model.score())
        messagebox.showinfo("Bảng phân tích thuật toán", self.model.last_summary)

    def loop(self) -> None:
        now = time.monotonic()
        if now - self.last_logic_time >= self.logic_interval:
            self.last_logic_time = now
            ended, _won, summary = self.model.tick()
            self.refresh()
            if ended and summary:
                messagebox.showinfo("Kết quả màn chơi", summary)
        else:
            self.view.render(self.model, self.selected_robot)
        self.view.root.after(self.render_interval_ms, self.loop)

    def refresh(self) -> None:
        if self.selected_robot and self.selected_robot not in self.model.robots:
            self.selected_robot = None
        self.view.update_scenario_detail(self.model)
        self.view.refresh_shop(self.model)
        self.view.append_log(self.model.consume_events())
        self.view.append_event_entries(self.model.consume_event_entries())
        self.view.refresh_roster(self.model, self.selected_robot)
        self.view.render(self.model, self.selected_robot)
