# -*- coding: utf-8 -*-
"""Tab and run-splitter styles for the central workspace."""

def build_mode_tabs_stylesheet(tokens: dict, *, radius: int) -> str:
    w = tokens
    return f"""
        QTabWidget::pane {{
            border: none; border-top: 1px solid {w["line"]}; background: transparent;
        }}
        QTabBar::tab {{
            height: 37px; padding: 0 12px; margin-right: 4px;
            color: {w["muted"]}; background: transparent;
            border: none; border-bottom: 2px solid transparent;
            font-size: 14px; font-weight: 600;
        }}
        QTabBar::tab:hover:!selected {{ color: {w["ink"]}; }}
        QTabBar::tab:selected {{ color: {w["blue"]}; border-bottom-color: {w["accent"]}; }}
        QTabWidget::right-corner {{ padding-bottom: 4px; }}
        QScrollArea {{
            background: transparent;
            border: none;
        }}
        QSplitter#RunSplitter::handle {{
            background: {w["line"]};
            border-radius: 2px;
            margin: 2px 160px;
        }}
        QSplitter#RunSplitter::handle:hover {{
            background: {w["line_strong"]};
        }}
    """
