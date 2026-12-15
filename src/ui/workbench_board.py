# -*- coding: utf-8 -*-
"""工作台式阶段编排面板。"""

import logging
import sys
import traceback
from types import SimpleNamespace

from PySide6.QtCore import QEvent, QMimeData, QPoint, Qt, QTimer, Signal
from PySide6.QtGui import QDrag, QPixmap
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from database import get_stage_order_map, get_steps_by_workflow, get_workflow_by_id, list_stages
from duration_utils import format_duration_short
from engine import WorkflowEngine
from engine_core.stages import UNASSIGNED_STAGE_NAME
from exceptions import WorkflowError
from ui import workbench_board_build, workbench_card_build
from ui.motion import SmoothProgressBar, can_animate, make_variant, mix_hex
from ui.text_utils import plain_text_tooltip
from ui.workbench_board_styles import board_tokens, build_board_stylesheet, step_left_color
from ui.workbench_board_constants import (
    COMPLETED_STATUSES,
    MIME_STEP_ID,
    QT_MAX_WIDGET_SIZE,
    STAGE_LANE_BORDER_HEIGHT,
    STAGE_LANE_COMPACT_WIDTH,
    STAGE_LANE_GAP,
    STAGE_LANE_MIN_HEIGHT,
    STAGE_LANE_MIN_WIDTH,
    STATUS_LABELS,
    TYPE_CLASSES,
    TYPE_LABELS,
)


logger = logging.getLogger(__name__)


class StepCard(QFrame):
    """可点击、可拖拽的步骤卡片。"""

    selected = Signal(int)
    ICON_SIZE_PX = 16

    def __init__(self, step, order_label: str, dep_text: str, parent=None, *, dark=False):
        super().__init__(parent)
        self.step_id = int(step.id)
        self.stage_uid = getattr(step, "stage_uid", "") or ""
        self._press_pos = QPoint()
        self._status = "idle"
        self._duration_seconds = None
        self._dark = dark
        self._left_anim = None
        self._left_pair = None
        self._left_t = 1.0
        self.setObjectName("StepCard")
        self.setProperty("selected", False)
        self.setProperty("stepStatus", "idle")
        self.setProperty("stepType", TYPE_CLASSES.get(step.step_type, step.step_type))
        if getattr(step, "is_gate", False):
            self.setProperty("checkpoint", True)
        self.setCursor(Qt.PointingHandCursor)
        self.setAcceptDrops(False)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Fixed)

        workbench_card_build.setup_card_content(self, step, order_label, dep_text, ui=sys.modules[__name__])

    def refresh_minimum_height(self) -> None:
        layout = self.layout()
        if layout is None:
            return
        self.setMinimumHeight(0)
        self.updateGeometry()
        self.setMinimumHeight(self.sizeHint().height())
        self.updateGeometry()

    def set_selected(self, selected: bool) -> None:
        if bool(self.property("selected")) == selected:
            return
        self.setProperty("selected", bool(selected))
        self.style().unpolish(self)
        self.style().polish(self)
        self.update()

    def set_status(self, status: str, *, refresh_geometry: bool = True) -> bool:
        next_status = status or "idle"
        if next_status == self._status:
            return False
        old_left = self._current_left_color()
        self._status = next_status
        self.setProperty("stepStatus", self._status)
        self.status_badge.setProperty("stepStatus", self._status)
        self.status_badge.setText(STATUS_LABELS.get(self._status, ""))
        self.status_badge.setVisible(bool(self.status_badge.text()))
        self.setAccessibleName(f"步骤：{self.step_name} {self.status_badge.text()}".rstrip())
        if self._status in {"idle", "running"}:
            self.set_duration_seconds(None, refresh_geometry=False)
        self.status_badge.style().unpolish(self.status_badge)
        self.status_badge.style().polish(self.status_badge)
        self.style().unpolish(self)
        self.style().polish(self)
        self._animate_left(old_left, self._left_color())
        if refresh_geometry:
            self.refresh_minimum_height()
        return True

    # ------------------------------------------------ #11 左条换色过渡
    def _left_color(self) -> str:
        return step_left_color(
            board_tokens(self._dark), self._status, self._is_gate, bool(self.property("selected"))
        )

    def _current_left_color(self) -> str:
        """动画进行中取当前插值色，避免连续换状态时跳色。"""
        anim = self._left_anim
        if anim is not None and anim.state() == anim.State.Running and self._left_pair:
            return mix_hex(self._left_pair[0], self._left_pair[1], self._left_t)
        return self._left_color()

    def _animate_left(self, start: str, end: str) -> None:
        if self._left_anim is not None:
            self._left_anim.stop()
        if start == end or not can_animate(self):
            # 不可见（构建/恢复/测试）或颜色未变：直接交给 QSS 终态
            self._clear_left_style()
            return
        if self._left_anim is None:
            self._left_anim = make_variant("base", self, self._on_left_value)
            self._left_anim.finished.connect(self._clear_left_style)
        self._left_pair = (start, end)
        self._on_left_value(0.0)
        self._left_anim.start()

    def _on_left_value(self, t: float) -> None:
        self._left_t = t
        if not self._left_pair:
            return
        color = mix_hex(self._left_pair[0], self._left_pair[1], t)
        self.setStyleSheet(f"#StepCard {{ border-left-color: {color}; }}")

    def _clear_left_style(self) -> None:
        self._left_t = 1.0
        if self.styleSheet():
            self.setStyleSheet("")

    @property
    def left_animation(self):
        return self._left_anim

    def set_duration_seconds(self, duration_seconds, *, refresh_geometry: bool = True) -> bool:
        duration_text = format_duration_short(duration_seconds)
        next_text = f"耗时 {duration_text}" if duration_text else ""
        if duration_seconds == self._duration_seconds and self.duration_badge.text() == next_text:
            return False
        self._duration_seconds = duration_seconds
        self.duration_badge.setText(next_text)
        self.duration_badge.setVisible(bool(duration_text))
        if refresh_geometry:
            self.refresh_minimum_height()
        return True

    def mousePressEvent(self, event):
        if event.button() == Qt.LeftButton:
            self._press_pos = event.position().toPoint()
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.selected.emit(self.step_id)
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def mouseMoveEvent(self, event):
        if not event.buttons() & Qt.LeftButton or not self.property("dragEnabled"):
            return
        distance = (event.position().toPoint() - self._press_pos).manhattanLength()
        if distance < 8:
            return

        drag = QDrag(self)
        mime = QMimeData()
        mime.setData(MIME_STEP_ID, str(self.step_id).encode("utf-8"))
        drag.setMimeData(mime)
        drag.exec(Qt.MoveAction)

    def _gate_pixmap(self, dark: bool) -> QPixmap:
        """检查点盾牌图标，按主题取 violet 色（与卡片检查点左侧边框同源）。"""
        from ui.icons import icon
        from ui.theme import get_colors

        return icon("step.gate", color=get_colors(dark)["violet"]).pixmap(
            self.ICON_SIZE_PX, self.ICON_SIZE_PX
        )

    def refresh_theme(self, dark: bool):
        """主题切换后按新主题重设图标颜色（颜色创建时烘焙，无法靠 QSS 更新）。"""
        from ui.icons import type_icon
        if self._left_anim is not None and self._dark != dark:
            self._left_anim.stop()
            self._clear_left_style()
        self._dark = bool(dark)
        self.type_icon_label.setPixmap(
            type_icon(self._step_type, dark=dark).pixmap(self.ICON_SIZE_PX, self.ICON_SIZE_PX)
        )
        if self._is_gate:
            self.gate_icon_label.setPixmap(self._gate_pixmap(dark))


class StageLane(QFrame):
    """阶段泳道，接收步骤拖放。"""

    selected = Signal(str)
    step_dropped = Signal(int, str, object)

    def __init__(self, stage, index: int, parent=None):
        super().__init__(parent)
        self.stage_uid = stage.uid
        self.stage_name = stage.name
        self.index = index
        self._cards: list[StepCard] = []
        self.setObjectName("StageLane")
        self.setProperty("selected", False)
        self.setAcceptDrops(bool(stage.uid))
        if stage.uid:
            self.setCursor(Qt.PointingHandCursor)
        self.setFixedWidth(STAGE_LANE_MIN_WIDTH)
        self.setMinimumHeight(STAGE_LANE_MIN_HEIGHT)
        self.setSizePolicy(QSizePolicy.Fixed, QSizePolicy.Fixed)

        workbench_board_build.setup_lane(self, ui=sys.modules[__name__])

    def add_card(self, card: StepCard) -> None:
        self.empty_label.hide()
        self._cards.append(card)
        self.cards_box.addWidget(card)

    def refresh_minimum_height(self) -> None:
        """Lay out the lane, not every card's already-computed geometry."""
        self.count_label.setText(f"{len(self._cards)} 步")
        self.update_progress()
        self.layout.invalidate()
        self.layout.activate()
        self.setMaximumHeight(QT_MAX_WIDGET_SIZE)
        content_height = max(
            STAGE_LANE_MIN_HEIGHT,
            self.layout.minimumSize().height() + STAGE_LANE_BORDER_HEIGHT,
            self.sizeHint().height(),
        )
        self.setFixedHeight(content_height)
        self.updateGeometry()

    def ordered_step_ids(self) -> list[int]:
        return [card.step_id for card in self._cards]

    def set_lane_width(self, width: int) -> bool:
        """单行标签的高度与列宽无关。"""
        target = max(STAGE_LANE_COMPACT_WIDTH, int(width))
        if target == self.width():
            return False
        self.setFixedWidth(target)
        return True

    def update_progress(self) -> bool:
        total = len(self._cards)
        completed = sum(1 for card in self._cards if card._status in COMPLETED_STATUSES)
        value = round((completed / total) * 100) if total else 0
        status = self._progress_status(total)
        tooltip = f"阶段进度：{completed}/{total}"
        if (
            self.progress.value() == value
            and self.progress.property("stageStatus") == status
            and self.progress.toolTip() == tooltip
        ):
            return False
        self.progress.setValue(value)
        self.progress.setProperty("stageStatus", status)
        self.progress.setToolTip(tooltip)
        self.progress.style().unpolish(self.progress)
        self.progress.style().polish(self.progress)
        return True

    def _progress_status(self, total: int) -> str:
        if total == 0:
            return "idle"
        statuses = {card._status for card in self._cards}
        if "failure" in statuses:
            return "failure"
        if "running" in statuses:
            return "running"
        if "cancelled" in statuses:
            return "cancelled"
        if all(status in COMPLETED_STATUSES for status in statuses):
            return "success"
        return "idle"

    def set_selected(self, selected: bool) -> None:
        if bool(self.property("selected")) == selected:
            return
        self.setProperty("selected", bool(selected))
        self.code.setProperty("selected", selected)
        self.code.style().unpolish(self.code)
        self.code.style().polish(self.code)
        self.code.update()

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.LeftButton:
            self.selected.emit(self.stage_uid)
        super().mouseReleaseEvent(event)

    def dragEnterEvent(self, event):
        if event.mimeData().hasFormat(MIME_STEP_ID):
            self.setProperty("dragOver", True)
            self.style().unpolish(self)
            self.style().polish(self)
            event.acceptProposedAction()
            return
        event.ignore()

    def dragMoveEvent(self, event):
        if event.mimeData().hasFormat(MIME_STEP_ID):
            event.acceptProposedAction()
            return
        event.ignore()

    def dragLeaveEvent(self, event):
        self.setProperty("dragOver", False)
        self.style().unpolish(self)
        self.style().polish(self)
        super().dragLeaveEvent(event)

    def dropEvent(self, event):
        self.setProperty("dragOver", False)
        self.style().unpolish(self)
        self.style().polish(self)
        if not event.mimeData().hasFormat(MIME_STEP_ID):
            event.ignore()
            return
        try:
            step_id = int(bytes(event.mimeData().data(MIME_STEP_ID)).decode("utf-8"))
        except ValueError:
            event.ignore()
            return
        before_step_id = self._step_before_y(event.position().toPoint().y())
        self.step_dropped.emit(step_id, self.stage_uid, before_step_id)
        event.acceptProposedAction()

    def _step_before_y(self, y: int):
        for card in self._cards:
            center_y = card.y() + card.height() // 2
            if y < center_y:
                return card.step_id
        return None


class WorkbenchBoardPanel(QWidget):
    """按阶段泳道展示和编排步骤。"""

    step_selected = Signal(int)
    stage_selected = Signal(str)
    add_step_requested = Signal(str)
    add_stage_requested = Signal(str)
    reorder_requested = Signal(int, str, list)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._dark = False
        self._workflow_id = None
        self._selected_stage_uid = ""
        self._selected_step_id = None
        self._edit_enabled = False
        self._lanes: dict[str, StageLane] = {}
        self._cards: dict[int, StepCard] = {}
        self._step_stage: dict[int, str] = {}
        self._ordered_step_ids: list[int] = []
        self._board_size_timer = QTimer(self)
        self._board_size_timer.setSingleShot(True)
        self._board_size_timer.timeout.connect(self._refresh_board_layout)
        self._setup_ui()

    def _setup_ui(self):
        workbench_board_build.setup_board_ui(self, ui=sys.modules[__name__])

    def showEvent(self, event):
        super().showEvent(event)
        self._queue_board_size_sync()

    def eventFilter(self, watched, event):
        if event.type() == QEvent.Resize and watched is self.scroll.viewport():
            self._queue_board_size_sync()
        return super().eventFilter(watched, event)

    def refresh_after_view_shown(self) -> None:
        self._refresh_board_layout()

    def focusInEvent(self, event):
        super().focusInEvent(event)
        self._show_keyboard_focus(event.reason() != Qt.MouseFocusReason)

    def focusOutEvent(self, event):
        super().focusOutEvent(event)
        self._show_keyboard_focus(False)

    def _show_keyboard_focus(self, visible: bool):
        self.selection_hint.setProperty("keyboardFocus", visible)
        self.selection_hint.style().polish(self.selection_hint)
        self.selection_hint.update()

    def refresh_theme(self, dark: bool):
        self._dark = bool(dark)
        colors = board_tokens(self._dark)
        self.setStyleSheet(build_board_stylesheet(colors))
        workbench_board_build.update_toolbar_icons(self, colors)
        for card in self._cards.values():
            card.refresh_theme(self._dark)
        self._refresh_button_state()

    def set_edit_enabled(self, enabled: bool):
        if self._edit_enabled != bool(enabled):
            self._edit_enabled = bool(enabled)
            for lane in self._lanes.values():
                lane.setAcceptDrops(self._edit_enabled and bool(lane.stage_uid))
            for card in self._cards.values():
                card.setProperty("dragEnabled", self._edit_enabled)
        self._refresh_button_state()

    def load_workflow(self, workflow_id: int, *, steps=None, stages=None, workflow=None):
        # P1-B: 切换工作流时由主窗口预加载 steps/stages/workflow 一次传入，
        # 避免与 step_table / header 各自重复 SELECT 同一批数据。
        self._workflow_id = workflow_id
        self._cards.clear()
        self._lanes.clear()
        self._step_stage.clear()
        self._ordered_step_ids.clear()
        self._clear_layout()

        stages = list_stages(workflow_id) if stages is None else stages
        steps = get_steps_by_workflow(workflow_id) if steps is None else steps
        workflow = get_workflow_by_id(workflow_id) if workflow is None else workflow
        stage_map = {s.uid: int(s.order or 0) for s in stages} if all(
            hasattr(s, "order") for s in stages
        ) else get_stage_order_map(workflow_id)

        stage_uids = {stage.uid for stage in stages}
        if self._selected_stage_uid not in stage_uids:
            self._selected_stage_uid = stages[0].uid if stages else ""
        batch_map, batch_error, batch_traceback = self._build_batch_map(workflow, steps, stage_map)
        ordered_steps = sorted(
            steps,
            key=lambda s: (int(stage_map.get(getattr(s, "stage_uid", ""), 0) or 0), s.order),
        )
        self._ordered_step_ids = [int(s.id) for s in ordered_steps]
        steps_by_stage: dict[str, list] = {}
        for step in ordered_steps:
            stage_uid = getattr(step, "stage_uid", "") or ""
            if stage_uid not in stage_uids:
                stage_uid = ""
            steps_by_stage.setdefault(stage_uid, []).append(step)

        if "" in steps_by_stage and "" not in stage_uids:
            stages = [*stages, SimpleNamespace(uid="", name=UNASSIGNED_STAGE_NAME)]
        for idx, stage in enumerate(stages):
            lane = StageLane(stage, idx)
            lane.setAcceptDrops(self._edit_enabled and bool(stage.uid))
            lane.selected.connect(self._on_lane_selected)
            lane.step_dropped.connect(self._on_step_dropped)
            self._lanes[stage.uid] = lane
            self.board_layout.addWidget(lane, 0, Qt.AlignTop)

            for step in steps_by_stage.get(stage.uid, []):
                dep_text = self._dep_summary(step)
                batch_index = batch_map.get(int(step.id))
                order_label = f"B{batch_index}" if batch_index is not None else "B?"
                card = StepCard(step, order_label, dep_text, dark=self._dark)
                card.setProperty("dragEnabled", self._edit_enabled)
                card.selected.connect(self._on_card_selected)
                lane.add_card(card)
                card.refresh_minimum_height()
                self._cards[int(step.id)] = card
                self._step_stage[int(step.id)] = stage.uid
            lane.refresh_minimum_height()

        self.batch_warning.setText(batch_error or "")
        self.batch_warning.setToolTip(plain_text_tooltip(batch_traceback))
        self.batch_warning.setVisible(bool(batch_error))
        self.scroll.setVisible(bool(stages))
        self.empty_state.setVisible(not stages)
        self._sync_board_minimum_size()
        if self._selected_step_id in self._cards:
            self.select_step(self._selected_step_id, emit_signal=False)
        elif self._selected_stage_uid:
            self.select_stage(self._selected_stage_uid, emit_signal=False)
        else:
            self._selected_step_id = None
            self._set_hint(UNASSIGNED_STAGE_NAME if stages else "暂无阶段")
        self._refresh_button_state()

    def clear(self):
        self._workflow_id = None
        self._selected_stage_uid = ""
        self._selected_step_id = None
        self.batch_warning.clear()
        self.batch_warning.setToolTip("")
        self.batch_warning.setVisible(False)
        self._cards.clear()
        self._lanes.clear()
        self._step_stage.clear()
        self._ordered_step_ids.clear()
        self._clear_layout()
        self._sync_board_minimum_size()
        self._set_hint("未选择工作流")
        self.scroll.hide()
        self.empty_state.show()
        self._refresh_button_state()

    def select_stage(self, stage_uid: str, emit_signal: bool = True):
        if not stage_uid or stage_uid not in self._lanes:
            return
        self._set_selection(stage_uid, None)
        self._queue_lane_scroll(stage_uid)
        if emit_signal:
            self.stage_selected.emit(stage_uid)

    def select_step(self, step_id: int, emit_signal: bool = True):
        if step_id not in self._cards:
            return
        self._set_selection(self._step_stage[step_id], int(step_id))
        self._queue_step_scroll(step_id)
        if emit_signal:
            self.step_selected.emit(step_id)

    def _set_selection(self, stage_uid: str, step_id: int | None) -> None:
        if self._selected_stage_uid != stage_uid and self._selected_stage_uid in self._lanes:
            self._lanes[self._selected_stage_uid].set_selected(False)
        if self._selected_step_id != step_id and self._selected_step_id in self._cards:
            self._cards[self._selected_step_id].set_selected(False)
        self._selected_stage_uid = stage_uid
        self._selected_step_id = step_id
        lane = self._lanes[stage_uid]
        lane.set_selected(True)
        hint = f"S{lane.index + 1}  {lane.stage_name}"
        if step_id is not None:
            card = self._cards[step_id]
            card.set_selected(True)
            name = getattr(card, "step_name", "")
            if name:
                hint += f"  /  {name}"
        self._set_hint(hint)

    def _set_hint(self, hint: str) -> None:
        self.selection_hint.setText(hint)
        self.setAccessibleName(f"阶段看板，{hint}")

    def selected_stage_uid(self) -> str:
        return self._selected_stage_uid or ""

    def _on_lane_selected(self, stage_uid: str) -> None:
        self.select_stage(stage_uid)
        self.setFocus(Qt.MouseFocusReason)

    def _on_card_selected(self, step_id: int) -> None:
        self.select_step(step_id)
        self.setFocus(Qt.MouseFocusReason)

    def reset_all_status(self):
        changed_stages = set()
        for step_id, card in self._cards.items():
            changed = card.set_status("idle", refresh_geometry=False)
            changed = card.set_duration_seconds(None, refresh_geometry=False) or changed
            if changed:
                card.refresh_minimum_height()
                changed_stages.add(self._step_stage.get(step_id, ""))
        self._refresh_stage_progress()
        for stage_uid in changed_stages:
            lane = self._lanes.get(stage_uid)
            if lane:
                lane.refresh_minimum_height()
        if changed_stages:
            self._sync_board_minimum_size()

    def highlight_step(self, step_id: int, status: str, duration_seconds=None):
        card = self._cards.get(int(step_id))
        if card:
            changed = card.set_status(status or "idle", refresh_geometry=False)
            if status != "running":
                changed = card.set_duration_seconds(duration_seconds, refresh_geometry=False) or changed
            if changed:
                card.refresh_minimum_height()
            stage_uid = self._step_stage.get(int(step_id), "")
            lane = self._lanes.get(stage_uid)
            if lane and changed:
                lane.update_progress()
                lane.refresh_minimum_height()
                self._sync_board_minimum_size()

    def keyPressEvent(self, event):
        key = event.key()
        if event.modifiers() != Qt.NoModifier:
            return super().keyPressEvent(event)
        if key in (Qt.Key_Left, Qt.Key_Right):
            self._select_adjacent_stage(-1 if key == Qt.Key_Left else 1)
        elif key in (Qt.Key_Up, Qt.Key_Down):
            self._select_adjacent_step(-1 if key == Qt.Key_Up else 1)
        else:
            return super().keyPressEvent(event)
        event.accept()

    def _select_adjacent_step(self, offset: int) -> None:
        lane = self._lanes.get(self._selected_stage_uid)
        if not lane:
            return
        ids = lane.ordered_step_ids()
        if self._selected_step_id in ids:
            index = ids.index(self._selected_step_id) + offset
        else:
            index = 0 if offset > 0 else len(ids) - 1
        if 0 <= index < len(ids):
            self.select_step(ids[index])

    def _request_add_step(self):
        if not self._workflow_id:
            return
        self.add_step_requested.emit(self._selected_stage_uid)

    def _request_add_stage(self):
        if not self._workflow_id:
            return
        self.add_stage_requested.emit(self._selected_stage_uid)

    def _on_step_dropped(self, step_id: int, target_stage_uid: str, before_step_id):
        if not self._workflow_id or step_id not in self._cards:
            return
        if not target_stage_uid or target_stage_uid not in self._lanes:
            return
        next_order = self._order_after_drop(step_id, target_stage_uid, before_step_id)
        self.reorder_requested.emit(step_id, target_stage_uid, next_order)

    def _order_after_drop(self, step_id: int, target_stage_uid: str, before_step_id) -> list[int]:
        stage_blocks: list[tuple[str, list[int]]] = []
        seen = set()
        for uid, lane in self._lanes.items():
            ids = [sid for sid in lane.ordered_step_ids() if sid != step_id]
            if uid == target_stage_uid:
                if before_step_id in ids:
                    ids.insert(ids.index(before_step_id), step_id)
                else:
                    ids.append(step_id)
            stage_blocks.append((uid, ids))
            seen.update(ids)

        missing = [sid for sid in self._ordered_step_ids if sid not in seen and sid != step_id]
        ordered = []
        for _uid, ids in stage_blocks:
            ordered.extend(ids)
        ordered.extend(missing)
        return ordered

    def _clear_layout(self):
        while self.board_layout.count():
            item = self.board_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.hide()
                widget.deleteLater()

    def _sync_board_minimum_size(self) -> None:
        stage_count = len(self._lanes)
        if stage_count <= 0:
            self.board_widget.setMinimumSize(0, 0)
            self.board_widget.resize(0, 0)
            self.board_widget.updateGeometry()
            return
        margins = self.board_layout.contentsMargins()
        lane_width = self._responsive_lane_width()
        for lane in self._lanes.values():
            lane.set_lane_width(lane_width)
        total_width = (
            margins.left()
            + margins.right()
            + stage_count * lane_width
            + max(0, stage_count - 1) * STAGE_LANE_GAP
        )
        total_height = (
            margins.top()
            + margins.bottom()
            + max(lane.minimumHeight() for lane in self._lanes.values())
        )
        self.board_widget.setMinimumSize(total_width, total_height)
        self.board_widget.resize(self.board_widget.minimumSize())
        self.board_widget.updateGeometry()

    def _responsive_lane_width(self) -> int:
        """Fit complete columns into the space left by the sidebars and scrollbars."""
        if not self._lanes or not self.scroll.isVisible():
            return STAGE_LANE_MIN_WIDTH
        span = self.scroll.viewport().width() + STAGE_LANE_GAP
        capacity = max(1, span // (STAGE_LANE_COMPACT_WIDTH + STAGE_LANE_GAP))
        columns = min(capacity, len(self._lanes))
        width = span // columns - STAGE_LANE_GAP
        if columns < capacity:
            return min(STAGE_LANE_MIN_WIDTH, width)
        return max(STAGE_LANE_COMPACT_WIDTH, width)

    def _queue_lane_scroll(self, stage_uid: str) -> None:
        QTimer.singleShot(0, self, lambda: self._scroll_lane_into_view(stage_uid))

    def _queue_step_scroll(self, step_id: int) -> None:
        QTimer.singleShot(0, self, lambda: self._scroll_step_into_view(step_id))

    def _queue_board_size_sync(self) -> None:
        if not self._board_size_timer.isActive():
            self._board_size_timer.start(0)

    def _refresh_board_layout(self) -> None:
        for lane in self._lanes.values():
            lane.refresh_minimum_height()
        self._sync_board_minimum_size()
        self._queue_selected_scroll()

    def _queue_selected_scroll(self) -> None:
        if self._selected_step_id in self._cards:
            self._queue_step_scroll(int(self._selected_step_id))
        elif self._selected_stage_uid in self._lanes:
            self._queue_lane_scroll(self._selected_stage_uid)

    def _scroll_lane_into_view(self, stage_uid: str) -> None:
        lane = self._lanes.get(stage_uid)
        if lane and stage_uid == self._selected_stage_uid and self._selected_step_id is None:
            self._scroll_widget_into_view(lane.code)

    def _scroll_step_into_view(self, step_id: int) -> None:
        card = self._cards.get(int(step_id))
        if card and step_id == self._selected_step_id:
            self._scroll_widget_into_view(card)

    def _scroll_widget_into_view(self, widget: QWidget) -> None:
        lane = self._lanes[self._selected_stage_uid]
        hbar = self.scroll.horizontalScrollBar()
        stride = lane.width() + STAGE_LANE_GAP
        columns = max(1, (self.scroll.viewport().width() + STAGE_LANE_GAP) // stride)
        # A splitter resize leaves the old pixel offset between two new columns.
        first = round(hbar.value() / stride)
        first = max(lane.index - columns + 1, min(first, lane.index))
        hbar.setValue(first * stride)
        self.scroll.ensureWidgetVisible(widget, 0, 10)

    def _select_adjacent_stage(self, offset: int) -> bool:
        stage_uids = list(self._lanes.keys())
        if not stage_uids:
            return False
        current = self._selected_stage_uid if self._selected_stage_uid in self._lanes else stage_uids[0]
        next_index = stage_uids.index(current) + offset
        if not 0 <= next_index < len(stage_uids) or not stage_uids[next_index]:
            return False
        self.select_stage(stage_uids[next_index])
        return True

    def _refresh_stage_progress(self) -> None:
        for lane in self._lanes.values():
            lane.update_progress()

    def _refresh_button_state(self):
        enabled = bool(self._workflow_id) and self._edit_enabled
        self.btn_add_step.setEnabled(enabled)
        self.btn_add_stage.setEnabled(enabled)
        suffix = "" if enabled else "（需要先选择工作流并开启编辑模式）"
        self.btn_add_step.setToolTip(f"添加步骤到当前选中的阶段{suffix}")
        self.btn_add_stage.setToolTip(f"在当前阶段之后新增阶段{suffix}")
        if not self._workflow_id:
            self.empty_state.setText("在左侧新建或导入工作流" if self._edit_enabled else "开启顶部编辑开关，再从左侧新建或导入工作流")
        elif not self._lanes:
            self.empty_state.setText("点击“新阶段”开始编排" if enabled else "开启编辑后可添加第一个阶段")

    def _dep_summary(self, step) -> str:
        try:
            deps = step.get_depends_on() if hasattr(step, "get_depends_on") else []
        except WorkflowError:
            return "上游依赖配置无效"
        if deps:
            return f"上游依赖：{len(deps)} 个步骤"
        return "本阶段检查点" if getattr(step, "is_gate", False) else "无显式上游依赖"

    def _build_batch_map(self, workflow, steps, stage_map: dict) -> tuple[dict[int, int], str, str]:
        if not workflow or not steps:
            return {}, "", ""
        try:
            batches = WorkflowEngine.compute_batches(workflow, steps, stage_map)
        except WorkflowError as exc:
            logger.warning("看板批次计算失败: %s", exc, exc_info=True)
            diagnostic = f"批次计算失败：{exc}（请检查依赖/阶段配置）；看板已按顺序展示。"
            return {}, diagnostic, traceback.format_exc()
        except Exception as exc:
            logger.exception("看板批次计算异常")
            return {}, f"批次计算异常：{exc}（看板已按顺序展示）。", traceback.format_exc()
        batch_map = {}
        for idx, batch in enumerate(batches, start=1):
            for step in batch:
                batch_map[int(step.id)] = idx
        return batch_map, "", ""
