# -*- coding: utf-8 -*-
"""Compact, navigable dependency preview in execution order."""

from PySide6.QtCore import Qt, Signal
from PySide6.QtGui import QColor
from PySide6.QtWidgets import QHBoxLayout, QLabel, QListWidget, QListWidgetItem, QVBoxLayout, QWidget

from ui.text_utils import plain_text_tooltip
from ui.theme import get_colors, get_type_tokens


class MiniDagWidget(QWidget):
    """按上下游分行显示，双击可定位步骤。"""

    step_activated = Signal(int)

    def __init__(self, dark: bool = False, parent=None):
        super().__init__(parent)
        self.setObjectName("MiniDag")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(5)
        self.upstream = self._build_row("上游", "upstream")
        self.current = self._build_row("当前", "current")
        self.downstream = self._build_row("下游", "downstream")
        self.hint = QLabel("双击步骤可定位")
        self.hint.setObjectName("MiniDagHint")
        layout.addWidget(self.hint)
        self.refresh_theme(dark)

    def _build_row(self, title: str, name: str) -> QListWidget:
        row = QHBoxLayout()
        row.setSpacing(12)
        label = QLabel(title)
        label.setObjectName("MiniDagRowTitle")
        row.addWidget(label, alignment=Qt.AlignTop)
        steps = QListWidget()
        steps.setObjectName(f"MiniDagList_{name}")
        steps.setAccessibleName(title + "步骤")
        steps.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        steps.setTextElideMode(Qt.ElideRight)
        steps.itemDoubleClicked.connect(self._on_item_double_clicked)
        row.addWidget(steps, 1)
        self.layout().addLayout(row)
        return steps

    def _on_item_double_clicked(self, item):
        step_id = item.data(Qt.UserRole)
        if step_id is not None:
            self.step_activated.emit(int(step_id))

    def set_data(self, current_step, upstream_steps, downstream_steps, *, stage_labels=None, invalid=False):
        stage_labels = stage_labels or {}
        self.hint.setVisible(bool(upstream_steps or downstream_steps))
        current = [current_step] if current_step is not None else []
        for widget, steps, empty in (
            (self.upstream, upstream_steps, "原依赖无法读取" if invalid else "无上游依赖"),
            (self.current, current, "未选中步骤"),
            (self.downstream, downstream_steps, "无下游引用"),
        ):
            widget.clear()
            if not steps:
                item = QListWidgetItem(empty)
                item.setFlags(Qt.ItemIsEnabled)
                widget.addItem(item)
            for step in sorted(steps, key=lambda s: s.order):
                label = stage_labels.get(getattr(step, "stage_uid", None), "")
                widget.addItem(self._make_item(step, label))
            self._fit_rows(widget)

    def _make_item(self, step, stage_label: str) -> QListWidgetItem:
        text = f"{step.order + 1}. {step.name}"
        item = QListWidgetItem(text)
        item.setData(Qt.UserRole, step.id)
        details = [text, stage_label, f"uid={step.uid}"]
        item.setToolTip(plain_text_tooltip("\n".join(part for part in details if part)))
        tokens = get_type_tokens(self._dark)
        step_type = getattr(step, "step_type", "python")
        type_key = step_type if step_type in tokens else "python"
        item.setData(Qt.UserRole + 1, type_key)
        item.setBackground(QColor(tokens[type_key]["bg"]))
        return item

    @staticmethod
    def _fit_rows(widget: QListWidget):
        if widget.count():
            widget.setFixedHeight(widget.sizeHintForRow(0) * min(3, widget.count()) + 2 * widget.frameWidth())

    def refresh_theme(self, dark: bool):
        self._dark = dark
        colors = get_colors(dark)
        self.setStyleSheet(f"""
            QLabel#MiniDagRowTitle {{ color: {colors['text_secondary']}; padding-top: 4px; }}
            QLabel#MiniDagHint {{ color: {colors['text_secondary']}; font-size: 12px; }}
            QListWidget {{ background: transparent; border: none; padding: 0;
                font-size: 13px; color: {colors['text_primary']}; }}
            QListWidget::item {{ padding: 4px 7px; border-radius: 4px; }}
            QListWidget::item:hover {{ background: {colors['hover']}; }}
            QListWidget::item:selected {{ background: {colors['selected_bg']}; color: {colors['selected_text']}; }}
        """)
        tokens = get_type_tokens(dark)
        for widget in (self.upstream, self.current, self.downstream):
            for row in range(widget.count()):
                item = widget.item(row)
                type_key = item.data(Qt.UserRole + 1)
                if type_key:
                    item.setBackground(QColor(tokens[type_key]["bg"]))
            self._fit_rows(widget)
