# -*- coding: utf-8 -*-
"""步骤详情编辑器加载与目标工作流选项。"""

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QListWidgetItem

from database import (
    get_step_by_id,
    get_steps_by_workflow,
    list_stages,
    list_workflows,
)
from exceptions import ConfigurationError
from models import Step
from ui import step_editor_build
from ui.text_utils import plain_text_tooltip


def load_step(panel, step_id: int):
    """加载步骤"""
    panel._dep_refresh_timer.stop()
    panel._suppress_dirty = True
    try:
        panel._step_id = step_id

        step = get_step_by_id(step_id)
        if not step:
            panel.clear()
            return

        panel._current_workflow_id = step.workflow_id
        panel.edit_name.setText(step.name)

        index = panel.combo_type.findData(step.step_type)
        if index < 0:
            index = step_editor_build.add_retired_type_placeholder(panel.combo_type, step.step_type)
        panel._loaded_step_type = step.step_type
        panel._suppress_type_override = True
        try:
            panel.combo_type.setCurrentIndex(index)
        finally:
            panel._suppress_type_override = False
        panel._type_manual_override = False

        panel.edit_script.setText(step.script_path or "")
        panel.edit_args.setText(step.args or "")
        panel.edit_saved_run_args.setText(step.saved_run_args or "")
        # ROI-2: 显式输出声明用「; 」拼接展示，保存时按「;」拆分
        panel.edit_output_paths.setText("; ".join(str(p) for p in step.get_output_paths()))
        panel.edit_cwd.setText(step.cwd or "")
        panel.edit_theme.setText(step.chart_theme or "")
        panel.edit_timeout.setValue(int(step.timeout_seconds) if step.timeout_seconds else 0)
        panel.edit_retry.setValue(int(step.retry_count) if step.retry_count else 0)
        panel.check_gate.setChecked(step.is_gate)
        panel.check_skip_on_success.setChecked(getattr(step, 'skip_on_success', False))

        # 执行阶段
        panel.combo_stage.blockSignals(True)
        try:
            panel.combo_stage.clear()
            stages = list_stages(step.workflow_id)
            for idx, st in enumerate(stages, start=1):
                label = f"S{idx} {st.name}"
                panel.combo_stage.addItem(label, st.uid)
                panel.combo_stage.setItemData(idx - 1, plain_text_tooltip(label), Qt.ToolTipRole)
            panel.combo_stage.setPlaceholderText("请选择执行阶段")
            panel.combo_stage.setCurrentIndex(panel.combo_stage.findData(getattr(step, "stage_uid", None)))
        finally:
            panel.combo_stage.blockSignals(False)
        panel.combo_stage.setToolTip(plain_text_tooltip(panel.combo_stage.currentText()))

        # 上游依赖列表
        panel._load_dependencies(step)
        panel.dep_summary.set_collapsed(True)
        panel._refresh_dependency_summary(step)
        panel._reset_target_filters()
        panel._load_workflow_targets(step.script_path)
        panel._refresh_prev_dep_quick_toggle(step)
        panel._refresh_dep_quick_text()
        panel._apply_enabled_state()
        panel.show_step_context()
    finally:
        panel._suppress_dirty = False
    panel.reset_dirty_state()


def dependencies_for_display(step: Step) -> list[str] | None:
    try:
        return step.get_depends_on()
    except ConfigurationError:
        return None


def load_dependencies(panel, step: Step):
    panel.dep_list.clear()
    deps = dependencies_for_display(step)
    panel._invalid_dependencies = deps is None
    selected = set(deps or ())
    for s in get_steps_by_workflow(step.workflow_id):
        if s.id == step.id:
            continue
        item = QListWidgetItem(f"{s.order + 1}. {s.name}")
        item.setToolTip(plain_text_tooltip(f"{item.text()}\nuid={s.uid}"))
        item.setData(Qt.UserRole, s.uid)
        item.setFlags(item.flags() | Qt.ItemIsUserCheckable)
        item.setCheckState(Qt.Checked if s.uid in selected else Qt.Unchecked)
        panel.dep_list.addItem(item)
    panel.dep_list.setFixedHeight(max(1, min(4, panel.dep_list.count())) * 28 + 4)


def load_workflow_targets(panel, current_uid: str = None):
    """加载可选的子工作流列表"""
    workflows = list_workflows()
    # 排除当前步骤所属的工作流（避免自引用）
    panel._workflow_targets = [
        (wf.name, wf.uid) for wf in workflows
        if panel._current_workflow_id is None or wf.id != panel._current_workflow_id
    ]
    panel._current_target_uid = current_uid  # 保存当前选中的 UID
    panel._refresh_target_options()


def refresh_target_options(panel, text: str = ""):
    """刷新目标工作流下拉选项"""
    keyword = (text or "").strip().lower()
    scope = panel.combo_target_scope.currentData()
    recent_uids = set()
    if scope == "recent":
        from database import list_recent_workflows
        recent_uids = set(list_recent_workflows())

    combo = panel.combo_target_workflow
    combo.blockSignals(True)
    try:
        combo.clear()

        for name, uid in panel._workflow_targets:
            if scope == "recent" and uid not in recent_uids:
                continue
            if keyword and keyword not in name.lower():
                continue
            combo.addItem(name, uid)
            combo.setItemData(combo.count() - 1, plain_text_tooltip(name), Qt.ToolTipRole)

        combo.setCurrentIndex(combo.findData(panel._current_target_uid))
        combo.setToolTip(plain_text_tooltip(combo.currentText()))
    finally:
        combo.blockSignals(False)
