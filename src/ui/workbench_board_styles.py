# -*- coding: utf-8 -*-
"""Stylesheet helpers for the workbench board."""

from __future__ import annotations

from ui.workbench_card_styles import build_card_stylesheet
from ui.theme import CORNER_RADIUS, get_colors

_R = CORNER_RADIUS["default"]
_RS = CORNER_RADIUS["small"]


def board_tokens(dark: bool) -> dict:
    c = get_colors(dark)
    return {
        "panel": c["surface_card"],
        "panel_soft": c["surface"],
        "ink": c["text_primary"],
        "muted": c["text_secondary"],
        "subtle": c["text_tertiary"],
        "line": c["border"],
        "line_strong": c["divider_strong"],
        "blue": c["primary"],
        "blue_ink": c["primary_aa"],
        "blue_weak": c["indigo_weak"],
        # Legacy motion callers use 'green' for the default left edge.
        "green": c["border"],
        "success": c["success"],
        "success_ink": c["success_aa"],
        "success_weak": c["success_weak"],
        "amber": c["warning"],
        "amber_ink": c["warning_aa"],
        "amber_weak": c["warning_weak"],
        "red": c["danger"],
        "red_ink": c["danger_aa"],
        "red_weak": c["danger_weak"],
        "violet": c["violet"],
    }


# #11：StepCard 左条颜色单一来源（与下方 QSS 的 stepStatus/checkpoint 规则保持一致），
# 供卡片换色 200ms 过渡计算起止色。
_STEP_LEFT_KEYS = {
    "running": "blue",
    "failure": "red",
    "success": "success",
    "cancelled": "amber",
    "skipped": "amber",
}


def step_left_color(c: dict, status: str, checkpoint: bool = False, selected: bool = False) -> str:
    """与 QSS 层叠顺序一致：状态色、检查点、选中、普通边框。"""
    key = _STEP_LEFT_KEYS.get(status or "idle")
    if key:
        return c[key]
    if checkpoint:
        return c["violet"]
    return c["blue"] if selected else c["line"]


def build_board_stylesheet(c: dict) -> str:
    return f"""
        QFrame#BoardToolbar {{
            background: transparent;
            border: none;
        }}
        QLabel#SelectionHint {{
            color: {c["muted"]};
            font-size: 13px;
            font-weight: 500;
        }}
        QLabel#SelectionHint[keyboardFocus="true"] {{
            color: {c["blue_ink"]};
        }}
        QPushButton#GhostButton {{
            min-height: 29px;
            padding: 0 10px;
            color: {c["ink"]};
            background: {c["panel"]};
            border: 1px solid {c["line"]};
            border-radius: {_RS}px;
            font-weight: 500;
        }}
        QPushButton#GhostButton:hover, QPushButton#GhostButton:focus {{
            border-color: {c["blue"]};
            color: {c["blue_ink"]};
        }}
        QPushButton#GhostButton:pressed {{
            background: {c["blue_weak"]};
        }}
        QPushButton#GhostButton:disabled {{
            color: {c["subtle"]};
            background: transparent;
            border-color: {c["line"]};
        }}
        QScrollArea#StageBoardScroll, QWidget#StageBoard, QFrame#StageLane {{
            background: transparent;
            border: none;
        }}
        QFrame#StageLane[dragOver="true"] {{
            background: {c["blue_weak"]};
            border-radius: {_R}px;
        }}
        QLabel#BatchWarning {{
            padding: 8px 12px;
            color: {c["amber_ink"]};
            background: {c["amber_weak"]};
            border: 1px solid {c["amber"]};
            border-radius: {_R}px;
        }}
        QLabel#StageCode {{
            min-height: 22px;
            padding: 0 6px;
            color: {c["muted"]};
            background: {c["panel_soft"]};
            border-radius: {_RS}px;
            font-size: 12px;
            font-weight: 600;
        }}
        QLabel#StageCode[selected="true"] {{
            color: {c["blue_ink"]};
            background: {c["blue_weak"]};
        }}
        QLabel#StageTitle {{
            color: {c["ink"]};
            font-size: 14px;
            font-weight: 700;
        }}
        QLabel#StageCount {{
            color: {c["muted"]};
            font-size: 12px;
        }}
        QProgressBar#StageProgress {{
            background: {c["line"]};
            border: none;
            border-radius: 1px;
        }}
        QProgressBar#StageProgress::chunk {{
            background: {c["blue"]};
            border-radius: 1px;
        }}
        QProgressBar#StageProgress[stageStatus="success"]::chunk {{
            background: {c["success"]};
        }}
        QProgressBar#StageProgress[stageStatus="failure"]::chunk {{
            background: {c["red"]};
        }}
        QProgressBar#StageProgress[stageStatus="cancelled"]::chunk {{
            background: {c["amber"]};
        }}
        QLabel#EmptyLane, QLabel#EmptyState {{
            color: {c["muted"]};
            background: transparent;
        }}
        QLabel#EmptyLane {{
            border: 1px dashed {c["line_strong"]};
            border-radius: {_R}px;
        }}
        QFrame#StageLane[dragOver="true"] QLabel#EmptyLane {{
            border-color: {c["blue"]};
        }}
        {build_card_stylesheet(c, radius=_R, small_radius=_RS)}
    """
