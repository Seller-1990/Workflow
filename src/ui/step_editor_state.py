# -*- coding: utf-8 -*-
"""Apply write permissions while keeping details accessible for inspection."""

from PySide6.QtWidgets import QAbstractSpinBox


def apply_enabled_state(panel):
    has_step = panel._step_id is not None
    can_edit = panel._edit_enabled and has_step
    panel.edit_actions.setVisible(can_edit)
    for button in (panel.btn_browse, panel.btn_browse_cwd):
        button.setVisible(can_edit)
    for field in (
        panel.edit_name, panel.edit_script, panel.edit_args, panel.edit_saved_run_args,
        panel.edit_output_paths, panel.edit_cwd, panel.edit_theme, panel.edit_timeout,
        panel.edit_retry,
    ):
        panel._safe_update_control_state(field.accessibleName(), lambda w=field: w.setReadOnly(not can_edit))
    for spin in (panel.edit_timeout, panel.edit_retry):
        spin.setButtonSymbols(QAbstractSpinBox.UpDownArrows if can_edit else QAbstractSpinBox.NoButtons)
    for control in (
        panel.btn_save, panel.btn_delete, panel.btn_browse, panel.btn_browse_cwd,
        panel.btn_dep_quick, panel.combo_stage, panel.combo_type, panel.check_gate,
        panel.check_skip_on_success, panel.dep_list, panel.combo_target_workflow,
        panel.edit_target_search, panel.combo_target_scope,
    ):
        panel._safe_update_control_state(control.accessibleName(), lambda w=control: w.setEnabled(can_edit))
    panel.sub_workflow_filter_widget.setVisible(can_edit and panel.combo_type.currentData() == "sub_workflow")
    for control in (panel.btn_run_only_step, panel.btn_run_from_step, panel.check_modify_run_args):
        control.setEnabled(has_step)
    panel._update_action_tooltips()
