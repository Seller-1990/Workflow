"""Grouping and selection regressions on a preloaded step table."""

import os
from types import SimpleNamespace
from unittest.mock import Mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QSettings, Qt
from PySide6.QtWidgets import QApplication, QMessageBox

import database
from engine_core.stages import UNASSIGNED_STAGE_NAME
from models import Step
import stage_mutation_service
from ui import step_editor, step_editor_io
from ui.step_table import panel as panel_module
from ui.step_table import panel_actions
from ui.step_table.view_model import build_row_meta
from ui.workbench_board import WorkbenchBoardPanel


def test_row_meta_groups_once_and_preserves_stage_order_and_exact_uids():
    steps = iter([
        SimpleNamespace(id=1, stage_uid=""),
        SimpleNamespace(id=2),
        SimpleNamespace(id=3, stage_uid="orphan"),
        SimpleNamespace(id=4, stage_uid=None),
    ])
    stages = [{"uid": uid} for uid in ("empty", None, "", "")]

    assert build_row_meta(steps, stages) == [
        {"kind": "stage_header", "stage_uid": "empty"},
        {"kind": "stage_header", "stage_uid": None},
        {"kind": "step", "step_id": 2, "stage_uid": None},
        {"kind": "step", "step_id": 4, "stage_uid": None},
        {"kind": "stage_header", "stage_uid": ""},
        {"kind": "step", "step_id": 1, "stage_uid": ""},
        {"kind": "stage_header", "stage_uid": ""},
        {"kind": "step", "step_id": 1, "stage_uid": ""},
    ]


def test_collapsed_rows_and_reselection_after_silent_restore(monkeypatch, tmp_path):
    app = QApplication.instance() or QApplication([])
    settings = QSettings(str(tmp_path / "table.ini"), QSettings.IniFormat)
    monkeypatch.setattr(panel_module, "QSettings", lambda *_: settings)
    query = Mock(side_effect=AssertionError("unexpected database query"))
    monkeypatch.setattr(panel_module, "get_workflow_uid_name_map", query)
    monkeypatch.setattr(panel_module, "get_stage_order_map", query)
    stages = [SimpleNamespace(uid=uid, name=uid, order=i) for i, uid in enumerate(("a", "empty", "b"))]
    steps = [
        Step(id=i, uid=f"step-{i}", name=uid, stage_uid=uid, order=i, step_type="python", is_gate=False)
        for i, uid in enumerate(("a", "b"), 1)
    ]
    panel = panel_module.StepTablePanel()
    emitted = []
    panel.step_selected.connect(emitted.append)
    try:
        panel._stage_collapsed = {"a": True, "empty": True, "gone": True}
        panel.load_steps(1, steps=steps, stages=stages, workflow=SimpleNamespace(parallel_enabled=True))
        query.assert_not_called()
        assert panel._step_batch_map == {1: 0, 2: 1}
        assert [panel.table.isRowHidden(r) for r in range(panel.table.rowCount())] == [
            False, True, False, False, False,
        ]
        panel.select_step(1)
        assert not panel.table.isRowHidden(1)
        panel.select_step(2)
        panel.select_step(1, emit_signal=False)
        assert panel.get_selection_snapshot() == {"step_id": 1, "stage_uid": "a"}
        assert emitted == [1, 2]
        panel.select_step(2)
        assert emitted == [1, 2, 2]
    finally:
        panel.close()
        panel.deleteLater()
        app.processEvents()


def test_batch_move_respects_unsaved_editor_and_refreshes_once(monkeypatch, tmp_path):
    app = QApplication.instance() or QApplication([])
    settings = QSettings(str(tmp_path / "move.ini"), QSettings.IniFormat)
    monkeypatch.setattr(panel_module, "QSettings", lambda *_: settings)
    panel = panel_module.StepTablePanel()
    panel._workflow_id = 4
    panel._row_meta = [{"kind": "step", "step_id": 7}]
    confirm = Mock(side_effect=[False, True])
    monkeypatch.setattr(panel, "_confirm_discard_unsaved", confirm, raising=False)
    move = Mock(return_value=True)
    monkeypatch.setattr(stage_mutation_service, "move_steps_to_stage", move)
    reload = Mock()
    monkeypatch.setattr(panel, "load_steps", reload)
    panel.steps_changed.connect(lambda: panel.load_steps(4))
    try:
        panel._batch_change_stage([0], "target")
        confirm.assert_called_once_with(reason="switch_stage", new_target="target")
        move.assert_not_called()
        reload.assert_not_called()
        panel._batch_change_stage([0], "target")
        move.assert_called_once_with(4, [7], "target")
        reload.assert_called_once_with(4)
    finally:
        panel.close()
        panel.deleteLater()
        app.processEvents()


def _legacy_steps():
    return [
        Step(
            id=i, workflow_id=1, uid=f"u{i}", name=f"step {i}", stage_uid=uid, order=i - 1,
            step_type="python", script_path=__file__, is_gate=False, skip_on_success=False,
            depends_on="{bad" if i == 3 else None,
        )
        for i, uid in enumerate(("a", None, "deleted", "", "b"), 1)
    ]


def test_unassigned_steps_are_visible_and_only_real_stages_accept_drops(monkeypatch, tmp_path):
    app = QApplication.instance() or QApplication([])
    settings = QSettings(str(tmp_path / "legacy.ini"), QSettings.IniFormat)
    monkeypatch.setattr(panel_module, "QSettings", lambda *_: settings)
    steps = _legacy_steps()
    stages = [SimpleNamespace(uid=uid, name=uid, order=i) for i, uid in enumerate(("a", "empty", "b"))]
    workflow = SimpleNamespace(parallel_enabled=True)
    panel = panel_module.StepTablePanel()
    board = WorkbenchBoardPanel()
    try:
        panel.set_edit_enabled(True)
        panel.load_steps(1, steps=steps, stages=stages, workflow=workflow)
        board.load_workflow(1, steps=steps, stages=stages, workflow=workflow)
        assert len(stages) == 3
        assert [s.stage_uid for s in steps] == ["a", None, "deleted", "", "b"]
        assert "u3" in board.batch_warning.text() and "u3" in panel.hint_label.text()
        assert board._lanes[""].ordered_step_ids() == [2, 3, 4]
        assert not board._lanes[""].acceptDrops()
        assert panel._get_step_ids_in_visual_order() == [1, 5, 2, 3, 4]
        panel.select_step(3)
        assert panel.get_stage_uid_for_step(3) == ""
        assert UNASSIGNED_STAGE_NAME in panel.table.item(panel._row_by_step_id[3], 0).toolTip()
        board.select_step(3)
        assert board.selected_stage_uid() == ""
        assert board._select_adjacent_stage(-1) and board.selected_stage_uid() == "b"
        assert not board._select_adjacent_stage(1)
        moves = []
        board.reorder_requested.connect(lambda *args: moves.append(args))
        board._on_step_dropped(1, "", None)
        board._on_step_dropped(2, "empty", None)
        assert moves == [(2, "empty", [1, 2, 5, 3, 4])]
        move = Mock(return_value=False)
        monkeypatch.setattr(panel, "_apply_orders_and_stage_update", move)
        panel_actions.on_rows_dragged(panel, panel._row_by_step_id[1], panel._stage_header_rows[""])
        move.assert_not_called()
        panel_actions.on_rows_dragged(panel, panel._row_by_step_id[2], panel._stage_header_rows["empty"])
        move.assert_called_once_with(2, "empty", [1, 2, 5, 3, 4])
        move.reset_mock()
        panel_actions.on_rows_dragged(panel, panel._row_by_step_id[1], panel._stage_header_rows["b"])
        move.assert_called_once_with(1, "b", [5, 1, 2, 3, 4])
    finally:
        for widget in (panel, board):
            widget.close()
            widget.deleteLater()
        app.processEvents()


def test_editor_requires_explicit_stage_and_confirmation_to_replace_corrupt_dependencies(monkeypatch):
    app = QApplication.instance() or QApplication([])
    steps = _legacy_steps()
    stages = [SimpleNamespace(uid=uid, name=uid, order=i) for i, uid in enumerate(("a", "b"))]
    for module in (step_editor, step_editor_io, database):
        monkeypatch.setattr(module, "get_steps_by_workflow", lambda _: steps)
        monkeypatch.setattr(module, "list_stages", lambda _: stages)
    for module in (step_editor, database):
        monkeypatch.setattr(module, "get_stage_order_map", lambda _: {"a": 0, "b": 1})
    monkeypatch.setattr(step_editor_io, "get_step_by_id", lambda sid: steps[sid - 1])
    monkeypatch.setattr(step_editor_io, "list_workflows", lambda: [])
    confirm = Mock(side_effect=[QMessageBox.No, QMessageBox.Yes])
    save = Mock()
    monkeypatch.setattr(step_editor, "msg_question", confirm)
    monkeypatch.setattr(step_editor, "msg_warning", Mock())
    monkeypatch.setattr(step_editor, "update_step", save)
    panel = step_editor.StepEditorPanel()
    try:
        panel.load_step(1)
        assert not panel.dep_warning.text()
        panel.load_step(3)
        assert "损坏" in panel.dep_warning.text()
        assert panel.combo_stage.currentIndex() == -1
        assert not panel.save_step()
        confirm.assert_not_called()
        panel.combo_stage.setCurrentIndex(1)
        panel.dep_list.item(0).setCheckState(Qt.Checked)
        assert not panel.save_step()
        save.assert_not_called()
        assert steps[2].depends_on == "{bad"
        assert panel.save_step()
        assert save.call_args.kwargs["stage_uid"] == "b"
        assert save.call_args.kwargs["depends_on"] == '["u1"]'
    finally:
        panel.close()
        panel.deleteLater()
        app.processEvents()
