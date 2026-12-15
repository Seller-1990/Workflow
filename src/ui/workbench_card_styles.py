# -*- coding: utf-8 -*-
"""Card-only QSS, preserving the board selector cascade."""


def build_card_stylesheet(c: dict, *, radius: int, small_radius: int) -> str:
    return f"""        QFrame#StepCard {{
            background: {c["panel"]};
            border: 1px solid {c["line"]};
            border-radius: {radius}px;
        }}
        QFrame#StepCard:hover {{
            border-color: {c["line_strong"]};
        }}
        QFrame#StepCard[selected="true"] {{
            border-color: {c["blue"]};
            background: {c["blue_weak"]};
        }}
        QFrame#StepCard[checkpoint="true"] {{
            border-left: 3px solid {c["violet"]};
        }}
        QFrame#StepCard[stepStatus="running"] {{
            border-left: 3px solid {c["blue"]};
        }}
        QFrame#StepCard[stepStatus="failure"] {{
            border-left: 3px solid {c["red"]};
        }}
        QFrame#StepCard[stepStatus="success"] {{
            border-left: 3px solid {c["success"]};
        }}
        QFrame#StepCard[stepStatus="cancelled"], QFrame#StepCard[stepStatus="skipped"] {{
            border-left: 3px solid {c["amber"]};
        }}
        QLabel#StepOrder {{
            min-height: 19px;
            padding: 0 6px;
            color: {c["muted"]};
            background: {c["panel_soft"]};
            border-radius: {small_radius}px;
            font-size: 12px;
            font-weight: 600;
        }}
        QLabel#StatusBadge {{
            padding: 1px 6px;
            border-radius: {small_radius}px;
            font-size: 12px;
            font-weight: 600;
        }}
        QLabel#StatusBadge[stepStatus="running"] {{
            color: {c["blue_ink"]};
            background: {c["blue_weak"]};
        }}
        QLabel#StatusBadge[stepStatus="success"] {{
            color: {c["success_ink"]};
            background: {c["success_weak"]};
        }}
        QLabel#StatusBadge[stepStatus="failure"] {{
            color: {c["red_ink"]};
            background: {c["red_weak"]};
        }}
        QLabel#StatusBadge[stepStatus="cancelled"], QLabel#StatusBadge[stepStatus="skipped"] {{
            color: {c["amber_ink"]};
            background: {c["amber_weak"]};
        }}
        QLabel#StepTitle {{
            color: {c["ink"]};
            font-size: 14px;
            font-weight: 700;
        }}
        QLabel#StepSubtitle, QLabel#StepType, QLabel#DurationBadge {{
            color: {c["muted"]};
            font-size: 12px;
        }}
"""
