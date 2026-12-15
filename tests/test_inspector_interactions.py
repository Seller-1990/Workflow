"""Exercise the real inspector and selection slots with in-memory workflow fixtures."""

import os
from types import SimpleNamespace
from unittest.mock import MagicMock, Mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import Qt
from PySide6.QtGui import QTextDocumentFragment
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QScrollArea, QVBoxLayout, QWidget

import database
from ui import main_window, main_window_setup, step_editor, step_editor_io
from ui.theme import get_colors, get_stylesheet


def _step(number, name, dependencies, *, target=None):
    return SimpleNamespace(
        id=number, uid=f"u{number}", order=number - 1, workflow_id=7, name=name,
        stage_uid="stage", step_type="sub_workflow" if target else "python",
        script_path=target or "D:/报表/<b>  &amp;/" + "很长的工作目录/" * 7 + "monthly.py",
        args='["--fixed"]', saved_run_args='["--year", "2026"]', cwd="D:/报表",
        chart_theme="", timeout_seconds=60, retry_count=2, is_gate=True, skip_on_success=False,
        get_output_paths=lambda: [], get_depends_on=lambda: dependencies,
    )


@pytest.fixture
def inspector(monkeypatch):
    app = QApplication.instance() or QApplication([])
    steps = [_step(1, "导入 <b>  &amp;", []), _step(2, "汇总", ["u1"]),
             _step(3, "发布", ["u2"], target="report")]
    stages = [SimpleNamespace(uid="stage", name="准备 <b>  &amp;" * 5, order=0)]
    for module in (main_window, step_editor, step_editor_io):
        monkeypatch.setattr(module, "get_steps_by_workflow", lambda _: steps)
        monkeypatch.setattr(module, "list_stages", lambda _: stages)
        monkeypatch.setattr(module, "get_step_by_id", lambda sid: steps[sid - 1])
    workflow = SimpleNamespace(id=7, name="月报", parallel_enabled=True)
    monkeypatch.setattr(main_window, "get_workflow_by_id", lambda _: workflow)
    monkeypatch.setattr(step_editor, "get_stage_order_map", lambda _: {"stage": 0})
    monkeypatch.setattr(database, "get_latest_run_history", lambda _: None)
    monkeypatch.setattr(step_editor_io, "list_workflows", lambda: [
        SimpleNamespace(id=8, name="发布报表", uid="report"),
    ])
    window = QWidget()
    window._current_workflow_id = None
    window._confirm_discard_unsaved = Mock(return_value=True)
    window._on_shortcut_new_step = Mock()
    window.engine = SimpleNamespace(is_running=False)
    for name in ("workflow_config", "step_table", "workbench_board", "log_panel", "run_control",
                 "statusbar", "_refresh_run_lock_panels", "_refresh_workbench_header", "_async_load_history"):
        setattr(window, name, Mock())
    window.step_table.get_stage_uid_for_step.return_value = "stage"
    layout = QVBoxLayout(window)
    layout.setContentsMargins(0, 0, 0, 0)
    layout.addWidget(main_window_setup.create_right_panel(window))
    try:
        yield window, window.step_editor, app
    finally:
        window.close()
        window.deleteLater()
        app.processEvents()


@pytest.mark.parametrize("width", [320, 390])
@pytest.mark.parametrize("dark", [False, True])
def test_inspector_workflow_loaded_select_clear_and_reselect(inspector, width, dark):
    window, panel, app = inspector
    window.setStyleSheet(get_stylesheet(dark))
    panel.refresh_theme(dark)
    window.resize(width, 560)
    window.show()
    main_window.MainWindow._on_workflow_selected(window, 7)
    app.processEvents()
    assert panel.empty_state_widget.isVisible() and not panel.section.isVisible()
    assert "3 个步骤" in panel.empty_stats.text()
    assert not panel.btn_empty_new_step.isVisible()
    panel.set_edit_enabled(True)
    QTest.mouseClick(panel.btn_empty_new_step, Qt.LeftButton)
    window._on_shortcut_new_step.assert_called_once_with()

    main_window.MainWindow._on_step_selected(window, 2)
    app.processEvents()
    scroll = window.findChild(QScrollArea, "InspectorScroll")
    assert panel.section.isVisible() and not panel.empty_state_widget.isVisible()
    assert panel.width() <= scroll.viewport().width() < width
    assert panel.combo_type.geometry().bottom() < panel.combo_stage.geometry().top()
    assert panel.combo_stage.width() == panel.combo_type.width() >= 190
    for button in (panel.btn_run_only_step, panel.btn_run_from_step, panel.btn_save, panel.btn_delete):
        assert button.width() >= button.sizeHint().width()
    assert panel.grab().toImage().pixelColor(0, 0).name().lower() == get_colors(dark)["surface_card"].lower()
    path = panel.edit_script.text()
    assert panel.edit_script._display_text(panel.edit_script.width() - 24).endswith("monthly.py")
    for field, value in ((panel.edit_script, path), (panel.combo_stage, panel.combo_stage.currentText())):
        assert QTextDocumentFragment.fromHtml(field.toolTip()).toPlainText() == value
    assert panel.check_gate.isChecked() and not panel.is_dirty()
    assert panel.mini_dag.upstream.item(0).data(Qt.UserRole) == 1
    assert panel.mini_dag.downstream.item(0).data(Qt.UserRole) == 3

    main_window.MainWindow._on_step_selected(window, 3)
    assert panel.combo_target_workflow.isVisible() and not panel.script_row.isVisible()
    assert panel.combo_target_workflow.currentData() == "report"
    panel.clear()
    assert panel.empty_state_widget.isVisible() and not panel.section.isVisible()
    assert not panel.edit_script.toolTip() and not panel.combo_target_workflow.toolTip()
    assert not panel.is_dirty() and not panel._dep_refresh_timer.isActive()
    main_window.MainWindow._on_step_selected(window, 2)
    assert panel.edit_script.isVisible() and not panel.combo_target_workflow.isVisible()
    assert panel.edit_script.text() == path
    main_window.MainWindow._on_workflow_selected(window, 9)
    assert panel._step_id is None and panel._current_workflow_id == 9
    assert panel.empty_state_widget.isVisible() and not panel.section.isVisible()


def test_inspector_read_only_actions_and_dependency_navigation(inspector):
    window, panel, app = inspector
    window.resize(320, 510)
    window.setStyleSheet(get_stylesheet(False))
    main_window.MainWindow._on_workflow_selected(window, 7)
    main_window.MainWindow._on_step_selected(window, 2)
    panel.dep_summary.set_collapsed(False)
    panel.advanced.set_collapsed(False)
    window.show()
    app.processEvents()
    scroll = window.findChild(QScrollArea, "InspectorScroll")
    assert scroll.verticalScrollBar().maximum() > 0 and panel.width() <= scroll.viewport().width()
    assert not panel.btn_save.isVisible() and not panel.btn_delete.isVisible()
    assert panel.edit_args.isEnabled() and panel.edit_args.isReadOnly()
    assert not panel.check_gate.isEnabled() and not panel.dep_list.isEnabled()
    runs, jumps = [], []
    panel.step_run_requested.connect(lambda mode, sid: runs.append((mode, sid)))
    panel.navigate_to_step.connect(jumps.append)
    panel.check_modify_run_args.click()
    panel.btn_run_only_step.click()
    panel.btn_run_from_step.click()
    assert runs == [("only_step", 2), ("from_step", 2)]
    assert panel.should_modify_run_args() and not panel.is_dirty()
    upstream = panel.mini_dag.upstream
    scroll.ensureWidgetVisible(upstream)
    point = upstream.visualItemRect(upstream.item(0)).center()
    QTest.mouseClick(upstream.viewport(), Qt.LeftButton, pos=point)
    QTest.mouseDClick(upstream.viewport(), Qt.LeftButton, pos=point)
    assert jumps == [1]
    panel.set_edit_enabled(True)
    panel.check_gate.click()
    assert panel.is_dirty() and panel.btn_save.isEnabled()
    window._confirm_discard_unsaved.return_value = False
    main_window.MainWindow._on_step_selected(window, 1)
    assert panel._step_id == 2 and panel.is_dirty()


def test_stage_preview_and_closing_cancel_pending_refresh(inspector, monkeypatch):
    window, panel, app = inspector
    panel.set_edit_enabled(True)
    main_window.MainWindow._on_workflow_selected(window, 7)
    main_window.MainWindow._on_step_selected(window, 2)
    panel.combo_stage.addItem("更早阶段", "earlier")
    monkeypatch.setattr(step_editor, "get_stage_order_map", lambda _: {"earlier": 0, "stage": 1})
    session = MagicMock()
    session.__enter__.return_value.query.return_value.filter.return_value.first.return_value = (
        step_editor_io.get_step_by_id(2)
    )
    monkeypatch.setattr(step_editor, "get_session", lambda: session)
    panel.combo_stage.setCurrentIndex(1)
    assert panel._dep_refresh_timer.isActive()
    panel._do_refresh_dependency_preview()
    assert "未来阶段" in panel.dep_warning.text() and not panel.dep_summary.is_collapsed
    assert "导入 <b>  &amp;" in QTextDocumentFragment.fromHtml(panel.dep_warning.toolTip()).toPlainText()
    main_window.MainWindow._on_stage_selected(window, "stage")
    assert panel._step_id is None and not panel._dep_refresh_timer.isActive()
    assert not panel.dep_warning.text() and not panel.dep_warning.toolTip()
    main_window.MainWindow._on_step_selected(window, 2)
    panel._set_dep_quick_mode("none")
    assert panel._dep_refresh_timer.isActive() and panel.is_dirty()
    panel.close()
    app.processEvents()
    assert not panel._dep_refresh_timer.isActive()
