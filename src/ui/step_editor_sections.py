# -*- coding: utf-8 -*-
"""Step inspector fields and expandable details."""

from dataclasses import dataclass
from typing import Callable

from PySide6.QtCore import Qt
from PySide6.QtGui import QPainter, QPalette
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QGridLayout, QHBoxLayout, QLabel, QLineEdit, QListWidget,
    QPushButton, QSizePolicy, QSpinBox, QStyle, QStyleOptionFrame, QWidget,
)

from ui.collapsible_section import CollapsibleSection
from ui.mini_dag import MiniDagWidget
from ui.text_utils import plain_text_tooltip


class InspectorLineEdit(QLineEdit):
    """Elide only the unfocused rendering. Editing and copying use the original text."""

    def __init__(self, placeholder: str = "", *, path: bool = False):
        super().__init__()
        self._path = path
        self.setPlaceholderText(placeholder)
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        self.textChanged.connect(self._update_tooltip)

    def _update_tooltip(self, text: str):
        self.setToolTip(plain_text_tooltip(text))

    def _display_text(self, width: int) -> str:
        text = self.text()
        metrics = self.fontMetrics()
        if not self._path:
            return metrics.elidedText(text, Qt.ElideRight, width)
        # Preserve the full filename when it fits, even if the directory is very long.
        start = max(text.rfind("/"), text.rfind("\\")) + 1
        if start and metrics.horizontalAdvance(text) > width:
            filename = text[start:]
            available = width - metrics.horizontalAdvance(filename)
            if available >= metrics.horizontalAdvance("…"):
                return metrics.elidedText(text[:start], Qt.ElideRight, available) + filename
        return metrics.elidedText(text, Qt.ElideMiddle, width)

    def paintEvent(self, event):
        if self.hasFocus() or not self.text() or self.hasSelectedText():
            super().paintEvent(event)
            return
        option = QStyleOptionFrame()
        self.initStyleOption(option)
        style = self.style()
        rect = style.subElementRect(QStyle.SE_LineEditContents, option, self).adjusted(2, 0, -2, 0)
        if self.fontMetrics().horizontalAdvance(self.text()) <= rect.width():
            super().paintEvent(event)
            return
        painter = QPainter(self)
        style.drawPrimitive(QStyle.PE_PanelLineEdit, option, painter, self)
        painter.setPen(option.palette.color(QPalette.Text))
        painter.drawText(rect, Qt.AlignLeft | Qt.AlignVCenter, self._display_text(rect.width()))
        painter.end()


@dataclass
class DependencySummarySection:
    section: CollapsibleSection
    warning: QLabel
    counts: QLabel
    dag: MiniDagWidget


@dataclass
class AdvancedSettingsSection:
    section: CollapsibleSection
    cwd_row: QWidget
    cwd_label: QLabel
    cwd_edit: QLineEdit
    browse_cwd_button: QPushButton
    sub_workflow_filter: QWidget
    target_search_edit: QLineEdit
    target_scope_combo: QComboBox
    args_edit: QLineEdit
    saved_run_args_edit: QLineEdit
    output_paths_edit: QLineEdit
    theme_edit: QLineEdit
    timeout_spin: QSpinBox
    retry_spin: QSpinBox
    skip_on_success_check: QCheckBox
    dependency_list: QListWidget


def _section(title: str) -> CollapsibleSection:
    section = CollapsibleSection(
        title, collapsed=True, header_height=36, header_padding=0,
        body_padding=0, body_top_padding=3, title_font_size=10,
    )
    section.setObjectName("InspectorSection")
    section.title_label.setObjectName("InspectorSectionTitle")
    section.btn_toggle.setAccessibleName(title)
    section.body_layout.setSpacing(6)
    return section


def create_dependency_summary_section() -> DependencySummarySection:
    section = _section("依赖关系")
    counts = QLabel()
    section.header_actions_layout.addWidget(counts)
    warning = QLabel()
    warning.setObjectName("InspectorWarning")
    warning.setTextFormat(Qt.PlainText)
    warning.setWordWrap(True)
    warning.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
    warning.hide()
    section.body_layout.addWidget(warning)
    dag = MiniDagWidget()
    section.body_layout.addWidget(dag)
    return DependencySummarySection(section, warning, counts, dag)


def create_advanced_settings_section(
    browse_cwd: Callable,
    refresh_target_options: Callable[[str], None],
    refresh_dep_quick_text: Callable,
    refresh_dependency_preview: Callable,
) -> AdvancedSettingsSection:
    section = _section("高级设置")
    grid = QGridLayout()
    grid.setContentsMargins(0, 0, 0, 0)
    grid.setHorizontalSpacing(10)
    grid.setVerticalSpacing(8)
    grid.setColumnStretch(1, 1)
    section.body_layout.addLayout(grid)

    cwd_row = QWidget()
    cwd_layout = QHBoxLayout(cwd_row)
    cwd_layout.setContentsMargins(0, 0, 0, 0)
    cwd_layout.setSpacing(6)
    cwd_edit = InspectorLineEdit("脚本所在目录", path=True)
    cwd_edit.setAccessibleName("工作目录")
    cwd_layout.addWidget(cwd_edit, 1)
    browse_button = QPushButton("浏览")
    browse_button.setAccessibleName("浏览工作目录")
    browse_button.clicked.connect(browse_cwd)
    cwd_layout.addWidget(browse_button)
    cwd_label = QLabel("工作目录")
    grid.addWidget(cwd_label, 0, 0)
    grid.addWidget(cwd_row, 0, 1)

    target_filter, search, scope = _create_sub_workflow_filter(refresh_target_options)
    grid.addWidget(target_filter, 1, 0, 1, 2)
    args = InspectorLineEdit('["--format", "csv"]')
    saved_args = InspectorLineEdit('["--year", "2026"]')
    output = InspectorLineEdit("多个路径用 ; 分隔", path=True)
    theme = InspectorLineEdit("工作流默认主题")
    timeout = QSpinBox()
    timeout.setRange(0, 86_400)
    timeout.setSuffix(" 秒")
    timeout.setSpecialValueText("默认")
    timeout.setToolTip("使用默认超时：Python 7200s / Excel 300s / Power BI 600s / 子工作流 3600s")
    retry = QSpinBox()
    retry.setRange(0, 99)
    retry.setSuffix(" 次")
    fields = (
        ("固定参数", args, "每次运行都附加的 JSON 数组"),
        ("默认参数", saved_args, "已保存的运行参数，可在运行前临时覆盖。使用 JSON 字符串数组。"),
        ("输出路径", output, "声明写出的目录或文件，多个用半角分号分隔。留空时自动推断。"),
        ("图表主题", theme, "留空时继承工作流主题"),
        ("超时", timeout, timeout.toolTip()),
        ("重试", retry, "步骤失败后的自动重试次数"),
    )
    for row, (title, field, tip) in enumerate(fields, start=2):
        label = QLabel(title)
        label.setToolTip(tip)
        label.setBuddy(field)
        field.setAccessibleName(title)
        field.setAccessibleDescription(tip)
        grid.addWidget(label, row, 0)
        grid.addWidget(field, row, 1)
    skip = QCheckBox("上次运行成功时跳过")
    grid.addWidget(skip, 8, 0, 1, 2)
    grid.addWidget(QLabel("自定义上游依赖"), 9, 0, 1, 2)
    dependencies = QListWidget()
    dependencies.setObjectName("InspectorPicker")
    dependencies.setAccessibleName("自定义上游依赖")
    dependencies.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
    dependencies.setTextElideMode(Qt.ElideRight)
    dependencies.setFixedHeight(100)
    dependencies.itemChanged.connect(refresh_dep_quick_text)
    dependencies.itemChanged.connect(refresh_dependency_preview)
    grid.addWidget(dependencies, 10, 0, 1, 2)
    return AdvancedSettingsSection(
        section=section, cwd_row=cwd_row, cwd_label=cwd_label, cwd_edit=cwd_edit,
        browse_cwd_button=browse_button, sub_workflow_filter=target_filter,
        target_search_edit=search, target_scope_combo=scope, args_edit=args,
        saved_run_args_edit=saved_args, output_paths_edit=output, theme_edit=theme,
        timeout_spin=timeout, retry_spin=retry, skip_on_success_check=skip,
        dependency_list=dependencies,
    )


def _create_sub_workflow_filter(refresh_target_options: Callable) -> tuple[QWidget, QLineEdit, QComboBox]:
    widget = QWidget()
    layout = QHBoxLayout(widget)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.setSpacing(8)
    search = InspectorLineEdit("筛选目标工作流")
    search.setAccessibleName("筛选目标工作流")
    search.textChanged.connect(refresh_target_options)
    layout.addWidget(search, 1)
    scope = QComboBox()
    scope.setAccessibleName("目标工作流范围")
    scope.addItem("全部", "all")
    scope.addItem("最近使用", "recent")
    scope.currentIndexChanged.connect(lambda: refresh_target_options(search.text()))
    layout.addWidget(scope)
    widget.hide()
    return widget, search, scope
