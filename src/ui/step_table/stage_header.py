# -*- coding: utf-8 -*-
"""Stage header row renderer for StepTablePanel."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

from PySide6.QtCore import QPoint, QSize, Qt
from PySide6.QtWidgets import (
    QFrame,
    QHBoxLayout,
    QLabel,
    QTableWidget,
    QTableWidgetItem,
    QToolButton,
    QWidget,
)

from ui.icons import icon
from ui.workspace_controls import WorkspaceTitle


@dataclass(frozen=True)
class StageHeaderState:
    row: int
    column_count: int
    stage_uid: str
    stage_idx: int
    stage_name: str
    step_count: int
    selected: bool
    can_edit: bool
    is_first: bool
    is_last: bool
    is_collapsed: bool
    colors: dict


@dataclass(frozen=True)
class StageHeaderActions:
    toggle_collapse: Callable[[str], None]
    move_stage_order: Callable[[str, int], None]
    insert_stage_after: Callable[[str], None]
    show_stage_menu: Callable[[str, QPoint], None]


def render_stage_header_row(
    table: QTableWidget,
    state: StageHeaderState,
    actions: StageHeaderActions,
) -> None:
    _clear_stage_row(table, state.row, state.column_count)
    table.setSpan(state.row, 0, 1, state.column_count)
    table.setRowHeight(state.row, 40)

    header_widget = _create_header_widget(state, actions)
    item = QTableWidgetItem("")
    item.setFlags(Qt.ItemIsEnabled)
    table.setItem(state.row, 0, item)
    table.setCellWidget(state.row, 0, header_widget)


def _clear_stage_row(table: QTableWidget, row: int, column_count: int) -> None:
    for col in range(column_count):
        table.takeItem(row, col)
        table.setCellWidget(row, col, None)


def _create_header_widget(
    state: StageHeaderState,
    actions: StageHeaderActions,
) -> QWidget:
    header_widget = QWidget()
    header_widget.setObjectName("stageHeader")
    header_widget.setCursor(Qt.PointingHandCursor)
    header_widget.setToolTip("点击整行可选中阶段，新增步骤将默认进入该阶段")
    header_widget.setProperty("selected", bool(state.selected))

    layout = QHBoxLayout(header_widget)
    layout.setContentsMargins(10, 4, 10, 4)
    layout.setSpacing(8)
    layout.setAlignment(Qt.AlignVCenter)
    layout.addWidget(_create_accent())
    layout.addWidget(_create_collapse_button(state, actions))
    layout.addWidget(_create_title_label(state), stretch=1)
    layout.addWidget(_create_actions_pill(state, actions))
    return header_widget


def _create_accent() -> QFrame:
    accent = QFrame()
    accent.setObjectName("StageHeaderAccent")
    accent.setFixedSize(3, 18)
    return accent


def _create_collapse_button(state: StageHeaderState, actions: StageHeaderActions) -> QToolButton:
    tip = "展开阶段" if state.is_collapsed else "折叠阶段"
    button = QToolButton()
    button.setObjectName("stagePillBtn")
    button.setAutoRaise(True)
    button.setIcon(icon("fold.right" if state.is_collapsed else "action.down", state.colors["text_secondary"]))
    button.setIconSize(QSize(12, 12))
    button.setFixedSize(24, 24)
    button.setToolTip(tip)
    button.setAccessibleName(tip)
    button.clicked.connect(lambda _=False: actions.toggle_collapse(state.stage_uid))
    return button


def _create_title_label(state: StageHeaderState) -> QLabel:
    text = f"S{state.stage_idx + 1}  {state.stage_name}  ·  {state.step_count} 步"
    return WorkspaceTitle(text, "StageHeaderTitle")


def _create_actions_pill(
    state: StageHeaderState,
    actions: StageHeaderActions,
) -> QFrame:
    pill = QFrame()
    pill.setObjectName("stagePill")
    layout = QHBoxLayout(pill)
    layout.setContentsMargins(4, 0, 4, 0)
    layout.setSpacing(4)

    def add_button(name, tip, callback, *, enabled=True):
        button = QToolButton()
        button.setObjectName("stagePillBtn")
        button.setAutoRaise(True)
        button.setFixedSize(26, 24)
        button.setIconSize(QSize(13, 13))
        button.setIcon(icon(name, state.colors["text_secondary"]))
        button.setToolTip(tip if state.can_edit else f"{tip}（需要先开启编辑）")
        button.setAccessibleName(tip)
        button.setEnabled(state.can_edit and enabled)
        button.clicked.connect(callback)
        layout.addWidget(button)

    uid = state.stage_uid
    add_button("action.up", "上移阶段", lambda: actions.move_stage_order(uid, -1), enabled=not state.is_first)
    add_button("action.down", "下移阶段", lambda: actions.move_stage_order(uid, 1), enabled=not state.is_last)
    add_button("action.add", "在此阶段后插入新阶段", lambda: actions.insert_stage_after(uid))
    add_button("action.more", "阶段操作", lambda: actions.show_stage_menu(uid, pill.mapToGlobal(pill.rect().bottomLeft())))
    return pill
