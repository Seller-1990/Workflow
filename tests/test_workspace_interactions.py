"""Cross-panel interactions with a real Qt window and an isolated workflow store."""

import os

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QSettings, Qt
from PySide6.QtGui import QTextCursor
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QCheckBox

from _schema_guard_utils import _use_temp_database
from ui import main_window, run_history, theme, ui_state, workflow_list
from ui.step_table import panel


@pytest.fixture
def workspace(monkeypatch, tmp_path):
    app = QApplication.instance() or QApplication([])
    settings = QSettings(str(tmp_path / "ui.ini"), QSettings.IniFormat)
    settings.setValue("edit_mode_guide_shown", True)
    for module in (main_window, run_history, ui_state, panel):
        monkeypatch.setattr(module, "QSettings", lambda *_: settings)
    db = _use_temp_database(monkeypatch, tmp_path)
    other = db.create_workflow("归档")
    flow = db.create_workflow("日报")
    first = db.list_stages(flow.id)[0]
    second = db.create_stage(flow.id, "汇总")
    steps = [db.create_step(flow.id, name, "python", __file__, i, stage.uid)
             for i, (name, stage) in enumerate([("读取", first), ("统计", second)])]
    monkeypatch.setattr(main_window.MainWindow, "_async_load_history", lambda *_: None)
    window = main_window.MainWindow()
    window.workflow_list.load_workflows(flow.id)
    window.resize(1024, 680)
    window.show()
    app.processEvents()
    try:
        yield window, db, other, steps
    finally:
        window.engine.shutdown(wait=True)
        window.hide()
        window.deleteLater()
        app.processEvents()
        db.cleanup_session()
        db.init_db().dispose()


def test_search_keeps_current_workflow_until_return_and_guards_hidden_target(workspace, monkeypatch):
    window, _, other, steps = workspace
    sidebar = window.workflow_list
    window.check_edit_mode.click()
    window.workbench_board.select_step(steps[0].id)
    window.step_editor.edit_name.setText("未保存")
    sidebar.search_input.setText("归档")
    assert window._current_workflow_id == steps[0].workflow_id
    assert not sidebar.btn_delete.isEnabled() and not sidebar.btn_copy.isEnabled()
    assert window.step_editor.is_dirty()
    monkeypatch.setattr(theme, "msg_custom_buttons", lambda *args, **kwargs: 2)
    QTest.keyClick(sidebar.search_input, Qt.Key_Return)
    assert window._current_workflow_id == steps[0].workflow_id
    assert window.step_editor.edit_name.text() == "未保存"
    assert not sidebar.btn_delete.isEnabled()
    monkeypatch.setattr(theme, "msg_custom_buttons", lambda *args, **kwargs: 1)
    QTest.keyClick(sidebar.search_input, Qt.Key_Return)
    assert window._current_workflow_id == other.id
    assert window.step_editor._step_id is None
    assert not window.btn_header_run.isEnabled()
    assert not window.run_control.btn_run_range.isEnabled()


def test_stage_menu_follows_board_and_table_even_without_a_selected_step(workspace):
    window, _, _, steps = workspace
    controls = window.run_control
    assert not window.step_table.table.dragEnabled()
    controls.run_requested.disconnect(window._on_run_requested)
    controls.dry_run_clicked.disconnect(window._on_dry_run)
    calls = []
    controls.run_requested.connect(lambda mode, target: calls.append((mode, target)))
    controls.dry_run_clicked.connect(lambda: calls.append(("dry", None)))
    menu = window.btn_run_menu.menu()
    window.workbench_board.select_stage(steps[1].stage_uid)
    assert window.lbl_inspector_title.text() == "S2 汇总"
    menu.aboutToShow.emit()
    for action in menu.actions():
        if not action.isSeparator():
            action.trigger()
    assert calls == [("dry", None), ("only_stage", steps[1].stage_uid),
                     ("from_stage", steps[1].stage_uid), ("retry_failed", None)]
    window.btn_view_table.click()
    table = window.step_table.table
    QTest.mouseClick(table.viewport(), Qt.LeftButton, pos=table.visualItemRect(table.item(0, 0)).center())
    assert controls._selected_stage_uid == window.workbench_board.selected_stage_uid() == steps[0].stage_uid
    controls.set_running(True)
    menu.aboutToShow.emit()
    assert not any(action.isEnabled() for action in menu.actions() if not action.isSeparator())


def test_save_during_navigation_cannot_restore_previous_run_target(workspace, monkeypatch):
    window, db, other, steps = workspace
    first, second = steps
    window.workbench_board.select_step(first.id)
    assert not window.btn_inspector_copy.isEnabled()
    window.check_edit_mode.click()
    window.step_editor.edit_name.setText("改名")
    monkeypatch.setattr(theme, "msg_custom_buttons", lambda *args, **kwargs: 2)
    window.btn_inspector_copy.click()
    assert len(db.get_steps_by_workflow(first.workflow_id)) == 2
    assert window.step_editor.is_dirty()
    monkeypatch.setattr(theme, "msg_custom_buttons", lambda *args, **kwargs: 0)
    window.btn_inspector_copy.click()
    QApplication.processEvents()
    copied = window.step_editor._step_id
    assert copied not in (None, first.id, second.id)
    assert db.get_step_by_id(copied).name.startswith("改名")
    window.step_editor.edit_name.setText("已保存的副本")
    window.workbench_board.select_step(second.id)
    QApplication.processEvents()
    assert db.get_step_by_id(copied).name == "已保存的副本"
    assert window.step_editor._step_id == window.run_control._selected_step_id == second.id
    assert window.lbl_inspector_title.text() == second.name
    window.step_editor.edit_name.setText("已保存的统计")
    window.workflow_list.load_workflows(other.id)
    QApplication.processEvents()
    assert window.lbl_inspector_title.text() == other.name
    assert window.run_control._selected_stage_uid == db.list_stages(other.id)[0].uid


def test_log_keeps_reading_position_and_selection_until_return_to_bottom(workspace):
    window, _, _, _ = workspace
    window.mode_tabs.setCurrentIndex(1)
    log = window.log_panel
    for n in range(100):
        log.append_log(f"日志 {n}")
    log._flush_pending()
    QApplication.processEvents()
    scroll = log.log_text.verticalScrollBar()
    assert scroll.maximum() > 0
    cursor = log.log_text.textCursor()
    cursor.movePosition(QTextCursor.Start)
    cursor.movePosition(QTextCursor.EndOfBlock, QTextCursor.KeepAnchor)
    log.log_text.setTextCursor(cursor)
    previous = scroll.value()
    log.append_log("新日志")
    log._flush_pending()
    assert scroll.value() == previous < scroll.maximum()
    assert log.log_text.textCursor().selectedText() == "日志 0"
    scroll.setValue(scroll.maximum())
    log.append_log("新日志 2")
    log._flush_pending()
    assert scroll.value() == scroll.maximum()
    log.btn_compact.click()
    log.refresh_theme(True)
    assert log.log_text.styleSheet() == log._log_text_style(True)


def test_config_uses_original_chart_identifiers_and_preserves_step_selection(workspace):
    window, db, _, steps = workspace
    window.workbench_board.select_step(steps[1].id)
    window.check_edit_mode.click()
    window.mode_tabs.setCurrentIndex(2)
    config = window.workflow_config
    config.combo_theme.setCurrentIndex(config.combo_theme.findData("print_bw"))
    config.btn_save.click()
    assert db.get_workflow_by_id(steps[1].workflow_id).chart_theme == "print_bw"
    assert window.step_table.get_selection_snapshot()["step_id"] == steps[1].id
    assert not config.is_dirty()


def test_overview_tracks_rename_and_history_without_discarding_config_edits(workspace, monkeypatch):
    window, db, _, steps = workspace
    wid = steps[0].workflow_id
    window.check_edit_mode.click()
    window.workflow_config.spin_workers.setValue(5)
    monkeypatch.setattr(workflow_list, "input_get_text", lambda *args, **kwargs: ("运营日报", True))
    window.workflow_list._rename_workflow()
    assert window.lbl_workflow_title.text() == window.lbl_inspector_title.text() == "运营日报"
    assert window.workflow_config.edit_name.text() == "运营日报"
    assert window.workflow_config.is_dirty() and window.workflow_config.spin_workers.value() == 5
    run = db.create_run_history(wid)
    db.update_run_history(run.id, status="success")
    window.run_history.load_history(wid)
    assert "成功" in window.step_editor.empty_last_run.text()
    window.workbench_board.select_step(steps[0].id)
    monkeypatch.setattr(workflow_list, "input_get_text", lambda *args, **kwargs: ("日结", True))
    window.workflow_list._rename_workflow()
    window.run_history.load_history(wid)
    assert window.lbl_inspector_title.text() == steps[0].name
    assert not window.step_editor.empty_last_run.isVisible()


def test_cross_stage_drag_reloads_current_step_and_respects_cancel(workspace, monkeypatch):
    window, db, _, (first, second) = workspace
    board = window.workbench_board
    assert not board._lanes[second.stage_uid].acceptDrops()
    window.check_edit_mode.click()
    board.select_step(first.id)
    window.step_editor.edit_name.setText("草稿")
    monkeypatch.setattr(theme, "msg_custom_buttons", lambda *args, **kwargs: 2)
    board._on_step_dropped(first.id, second.stage_uid, None)
    assert db.get_step_by_id(first.id).stage_uid == first.stage_uid
    assert window.step_editor.edit_name.text() == "草稿"
    monkeypatch.setattr(theme, "msg_custom_buttons", lambda *args, **kwargs: 0)
    board._on_step_dropped(first.id, second.stage_uid, None)
    assert db.get_step_by_id(first.id).stage_uid == second.stage_uid
    assert window.step_editor.combo_stage.currentData() == second.stage_uid
    assert window.run_control._selected_stage_uid == board.selected_stage_uid() == second.stage_uid
    assert window.step_table.get_selection_snapshot() == {"step_id": first.id, "stage_uid": second.stage_uid}


def test_gate_checkbox_persists_both_states_and_respects_cancel(workspace, monkeypatch):
    window, db, _, (first, _) = workspace
    window.check_edit_mode.click()
    window.btn_view_table.click()

    def gate():
        return window.step_table.table.cellWidget(1, 5).findChild(QCheckBox)

    gate().click()
    assert db.get_step_by_id(first.id).is_gate and window.step_editor.check_gate.isChecked()
    window.step_editor.edit_name.setText("保留草稿")
    monkeypatch.setattr(theme, "msg_custom_buttons", lambda *args, **kwargs: 2)
    gate().click()
    assert gate().isChecked() and db.get_step_by_id(first.id).is_gate
    assert window.step_editor.edit_name.text() == "保留草稿"
    monkeypatch.setattr(theme, "msg_custom_buttons", lambda *args, **kwargs: 1)
    gate().click()
    assert not db.get_step_by_id(first.id).is_gate and not window.step_editor.check_gate.isChecked()
