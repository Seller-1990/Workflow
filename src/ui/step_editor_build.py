# -*- coding: utf-8 -*-
"""Build the step inspector inside the main window's scroll area."""

from PySide6.QtCore import QSize, Qt
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QGridLayout, QHBoxLayout, QLabel, QPushButton,
    QSizePolicy, QStyle, QVBoxLayout, QWidget,
)

from config import StepType
from ui.icons import icon
from ui.step_editor_sections import (
    InspectorLineEdit, create_advanced_settings_section, create_dependency_summary_section,
)
from ui.step_run_controls import create_step_run_controls
from ui.text_utils import plain_text_tooltip
from ui.theme import get_colors

# 历史 Excel 和 Power BI 步骤仍可编辑展示，但不允许新建或自动应用。
RETIRED_STEP_TYPES = {
    "excel_powerquery": "Excel",
    "powerbi_refresh": "Power BI",
}


def is_retired_step_type(value: str) -> bool:
    """类型是否已退役（不在当前可选类型中，含未知历史类型）。"""
    return value not in {choice[0] for choice in StepType.choices()}


def retired_type_display(value: str) -> str:
    """退役类型的展示名（未知历史类型回退为原始值）。"""
    return RETIRED_STEP_TYPES.get(value, value)


def add_retired_type_placeholder(combo: QComboBox, step_type: str) -> int:
    """禁用的占位项仍携带原始类型，保存历史步骤时可忠实回写。"""
    combo.addItem(f"已停用(原类型:{retired_type_display(step_type)})", step_type)
    index = combo.count() - 1
    item = combo.model().item(index)
    if item is not None:
        item.setEnabled(False)
    return index


def setup_ui(panel):
    panel.setObjectName("StepInspector")
    panel.setAttribute(Qt.WA_StyledBackground)
    layout = QVBoxLayout(panel)
    layout.setContentsMargins(2, 4, 2, 8)
    layout.setSpacing(0)
    panel.empty_state_widget = _empty_state(panel)
    layout.addWidget(panel.empty_state_widget)

    panel.section = QWidget()
    form = QVBoxLayout(panel.section)
    form.setContentsMargins(0, 0, 0, 0)
    form.setSpacing(10)
    form.addLayout(_basic_fields(panel))
    form.addWidget(create_step_run_controls(panel))

    summary = create_dependency_summary_section()
    panel.dep_summary = summary.section
    panel.dep_warning = summary.warning
    panel.dep_counts = summary.counts
    panel.mini_dag = summary.dag
    panel.mini_dag.step_activated.connect(panel.navigate_to_step)
    form.addWidget(panel.dep_summary)
    _bind_advanced_settings(panel)
    form.addWidget(panel.advanced)
    panel.edit_actions = _edit_actions(panel)
    form.addWidget(panel.edit_actions)
    form.addStretch(1)
    layout.addWidget(panel.section)


def _empty_state(panel) -> QWidget:
    widget = QWidget()
    widget.setObjectName("InspectorEmptyState")
    layout = QVBoxLayout(widget)
    layout.setContentsMargins(0, 24, 0, 24)
    layout.setSpacing(8)
    layout.addStretch(1)
    panel.empty_icon = QLabel()
    panel.empty_title = QLabel()
    panel.empty_title.setObjectName("InspectorPrompt")
    panel.empty_stats = QLabel()
    panel.empty_last_run = QLabel()
    for label in (panel.empty_icon, panel.empty_title, panel.empty_stats, panel.empty_last_run):
        label.setAlignment(Qt.AlignCenter)
        label.setTextFormat(Qt.PlainText)
        label.setWordWrap(True)
        layout.addWidget(label)
    panel.btn_empty_new_step = QPushButton("新建步骤")
    panel.btn_empty_new_step.setObjectName("InspectorPrimary")
    panel.btn_empty_new_step.setMinimumSize(124, 34)
    panel.btn_empty_new_step.clicked.connect(panel._new_step)
    layout.addWidget(panel.btn_empty_new_step, alignment=Qt.AlignHCenter)
    layout.addStretch(2)
    return widget


class _InspectorCombo(QComboBox):
    def initStyleOption(self, option):
        super().initStyleOption(option)
        rect = self.style().subControlRect(QStyle.CC_ComboBox, option, QStyle.SC_ComboBoxEditField, self)
        option.currentText = self.fontMetrics().elidedText(option.currentText, Qt.ElideRight, max(0, rect.width() - 6))


def _combo(label: str) -> QComboBox:
    combo = _InspectorCombo()
    combo.setAccessibleName(label)
    combo.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
    combo.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
    combo.currentTextChanged.connect(lambda text: combo.setToolTip(plain_text_tooltip(text)))
    return combo


def _basic_fields(panel) -> QGridLayout:
    grid = QGridLayout()
    grid.setHorizontalSpacing(12)
    grid.setVerticalSpacing(9)
    grid.setColumnStretch(1, 1)
    panel.edit_name = InspectorLineEdit()
    panel.edit_name.setAccessibleName("步骤名称")
    panel.combo_type = _combo("步骤类型")
    for value, display in StepType.choices():
        panel.combo_type.addItem(display, value)
    for retired in RETIRED_STEP_TYPES:
        add_retired_type_placeholder(panel.combo_type, retired)
    panel.combo_type.currentIndexChanged.connect(panel._on_type_changed)
    panel.combo_stage = _combo("执行阶段")
    panel.combo_stage.currentIndexChanged.connect(panel._refresh_dependency_preview)
    fields = (("名称", panel.edit_name), ("类型", panel.combo_type), ("阶段", panel.combo_stage))
    for row, (text, field) in enumerate(fields):
        label = QLabel(text)
        label.setBuddy(field)
        grid.addWidget(label, row, 0)
        grid.addWidget(field, row, 1)

    panel.sub_workflow_label = QLabel("目标")
    panel.combo_target_workflow = _combo("目标工作流")
    panel.combo_target_workflow.setPlaceholderText("请选择工作流")
    panel.combo_target_workflow.currentIndexChanged.connect(panel._on_target_changed)
    grid.addWidget(panel.sub_workflow_label, 3, 0)
    grid.addWidget(panel.combo_target_workflow, 3, 1)
    panel.sub_workflow_label.hide()
    panel.combo_target_workflow.hide()

    panel.script_label = QLabel("脚本")
    panel.script_row = QWidget()
    script = QHBoxLayout(panel.script_row)
    script.setContentsMargins(0, 0, 0, 0)
    script.setSpacing(6)
    panel.edit_script = InspectorLineEdit(path=True)
    panel.edit_script.setAccessibleName("脚本或文件路径")
    panel.edit_script.setPlaceholderText("选择脚本或文件")
    panel.edit_script.editingFinished.connect(panel._auto_detect_type_from_script)
    script.addWidget(panel.edit_script, 1)
    panel.btn_browse = QPushButton("浏览")
    panel.btn_browse.setAccessibleName("浏览脚本或文件")
    panel.btn_browse.clicked.connect(panel._browse_script)
    script.addWidget(panel.btn_browse)
    grid.addWidget(panel.script_label, 4, 0)
    grid.addWidget(panel.script_row, 4, 1)

    grid.addWidget(QLabel("依赖"), 5, 0)
    dependency = QHBoxLayout()
    dependency.setSpacing(12)
    panel.btn_dep_quick = QPushButton("未设置")
    panel.btn_dep_quick.setAccessibleName("上游依赖快速设置")
    panel.btn_dep_quick.setObjectName("InspectorDependency")
    panel.btn_dep_quick.clicked.connect(panel._show_dep_quick_menu)
    dependency.addWidget(panel.btn_dep_quick, 1)
    panel.check_gate = QCheckBox("检查点")
    panel.check_gate.setToolTip("单独先执行，同阶段普通步骤等待检查点完成。")
    dependency.addWidget(panel.check_gate)
    grid.addLayout(dependency, 5, 1)
    return grid


def _bind_advanced_settings(panel):
    settings = create_advanced_settings_section(
        panel._browse_cwd, panel._refresh_target_options, panel._refresh_dep_quick_text,
        panel._refresh_dependency_preview,
    )
    panel.advanced = settings.section
    panel.cwd_row = settings.cwd_row
    panel.label_cwd = settings.cwd_label
    panel.edit_cwd = settings.cwd_edit
    panel.btn_browse_cwd = settings.browse_cwd_button
    panel.sub_workflow_filter_widget = settings.sub_workflow_filter
    panel.edit_target_search = settings.target_search_edit
    panel.combo_target_scope = settings.target_scope_combo
    panel.edit_args = settings.args_edit
    panel.edit_saved_run_args = settings.saved_run_args_edit
    panel.edit_output_paths = settings.output_paths_edit
    panel.edit_theme = settings.theme_edit
    panel.edit_timeout = settings.timeout_spin
    panel.edit_retry = settings.retry_spin
    panel.check_skip_on_success = settings.skip_on_success_check
    panel.dep_list = settings.dependency_list
    panel.advanced.collapsed_changed.connect(panel._reveal_dependency_picker)


def _edit_actions(panel) -> QWidget:
    actions = QWidget()
    layout = QHBoxLayout(actions)
    layout.setContentsMargins(0, 4, 0, 0)
    panel.btn_delete = QPushButton("删除步骤")
    panel.btn_delete.setObjectName("InspectorDelete")
    panel.btn_delete.clicked.connect(panel._request_delete_step)
    layout.addWidget(panel.btn_delete)
    layout.addStretch(1)
    panel.btn_save = QPushButton("保存更改")
    panel.btn_save.setObjectName("InspectorSave")
    panel.btn_save.setMinimumWidth(108)
    panel.btn_save.clicked.connect(panel.save_step)
    layout.addWidget(panel.btn_save)
    return actions


def apply_theme(panel, dark: bool):
    c = get_colors(dark)
    pixmap = icon("workflow", c["primary"]).pixmap(34, 34)
    panel.empty_icon.setPixmap(pixmap)
    panel.empty_icon.setVisible(not pixmap.isNull())
    for button, key, color in (
        (panel.btn_empty_new_step, "action.add", "text_inverse"),
        (panel.btn_run_only_step, "run.start", "text_inverse"),
        (panel.btn_run_from_step, "run.from", "text_secondary"),
        (panel.btn_delete, "action.delete", "danger_aa"),
        (panel.btn_save, "action.save", "primary_aa"),
        (panel.btn_dep_quick, "run.more", "text_secondary"),
    ):
        button.setIcon(icon(key, c[color]))
        button.setIconSize(QSize(14, 14))
    panel.setStyleSheet(f"""
        QWidget#StepInspector {{ background: {c['surface_card']}; }}
        QLabel, QCheckBox:disabled {{ color: {c['text_secondary']}; font-size: 13px; }}
        QLabel#InspectorPrompt {{ color: {c['text_primary']}; font-size: 15px; font-weight: 600; }}
        QLabel#InspectorWarning {{ color: {c['warning_aa']}; }}
        QLineEdit, QComboBox, QSpinBox, QPushButton {{ min-height: 30px; border-radius: 6px;
            padding: 0 8px; font-size: 13px; }}
        QPushButton#InspectorPrimary, QPushButton#InspectorRunFrom {{ min-height: 34px; }}
        QComboBox:disabled, QLineEdit:read-only, QSpinBox:read-only, QPushButton#InspectorDependency:disabled {{
            color: {c['text_primary']}; background: {c['surface_primary']}; border: 1px solid {c['border_subtle']}; }}
        QPushButton#InspectorDependency {{ text-align: left; }}
        QPushButton#InspectorPrimary {{ color: {c['text_inverse']}; background: {c['primary']}; font-weight: 600; }}
        QPushButton#InspectorPrimary:hover {{ background: {c['primary_hover']}; }}
        QPushButton#InspectorPrimary:pressed {{ background: {c['primary_pressed']}; }}
        QPushButton#InspectorSave {{ color: {c['primary_aa']}; background: {c['selected_bg']}; font-weight: 600; }}
        QPushButton#InspectorSave:hover {{ border: 1px solid {c['primary']}; }}
        QPushButton#InspectorDelete {{ color: {c['danger_aa']}; background: transparent; }}
        QPushButton#InspectorDelete:hover {{ background: {c['hover']}; }}
        QPushButton#InspectorPrimary:disabled, QPushButton#InspectorRunFrom:disabled,
        QPushButton#InspectorDelete:disabled, QPushButton#InspectorSave:disabled {{
            background: {c['surface_primary']}; color: {c['text_tertiary']}; }}
        QFrame#InspectorSection {{ background: transparent; border: none;
            border-top: 1px solid {c['border_subtle']}; border-radius: 0; }}
        QLabel#InspectorSectionTitle {{ color: {c['text_primary']}; font-weight: 600; }}
        QListWidget#InspectorPicker {{ color: {c['text_primary']}; background: {c['surface_card']};
            border: 1px solid {c['border']}; border-radius: 6px; }}
        QListWidget#InspectorPicker::item {{ padding: 4px; }}
    """)
