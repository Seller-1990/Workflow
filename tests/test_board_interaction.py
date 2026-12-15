"""Offscreen checks for board reflow, focus and literal step metadata."""

import os
from types import SimpleNamespace

import pytest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QMimeData, QPoint, Qt
from PySide6.QtGui import QDragEnterEvent, QDropEvent, QTextDocumentFragment
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QLabel

from ui.theme import get_colors
from ui.workbench_board import MIME_STEP_ID, STAGE_LANE_COMPACT_WIDTH, WorkbenchBoardPanel, WorkflowEngine


def _settle():
    # Qt lays out the viewport, then the board timer positions the selection.
    for _ in range(4):
        QApplication.processEvents()


@pytest.fixture
def board(monkeypatch):
    app = QApplication.instance() or QApplication([])
    monkeypatch.setattr(WorkflowEngine, "compute_batches", staticmethod(
        lambda workflow, steps, stage_map: [[step] for step in steps]
    ))
    stages = [SimpleNamespace(uid=uid, name=uid, order=i) for i, uid in enumerate(("A", "B", "C"))]
    steps = [
        SimpleNamespace(id=i, name=f"步骤 {i}", stage_uid=uid, order=i, step_type="python", script_path="s.py")
        for i, uid in enumerate(("A", "A", "A", "C"), start=1)
    ]
    steps[1].step_type = "bat"
    steps[1].name = '<b>汇总</b> &amp; <img src="a">\n  报告   归档' * 4
    steps[1].script_path = "scripts/" + "日报明细" * 10 + ".bat"
    panel = WorkbenchBoardPanel()
    panel.resize(440, 265)
    panel.load_workflow(1, stages=stages, steps=steps, workflow=object())
    panel.show()
    panel.setFocus(Qt.TabFocusReason)
    _settle()
    try:
        yield panel
    finally:
        panel.close()
        panel.deleteLater()
        app.processEvents()


def test_resize_fits_whole_columns_even_after_scrolling(board):
    for width, count in [(760, 3), (440, 2), (540, 2), (760, 3)]:
        if width == 540:
            board.select_stage("C")
            _settle()
            board.select_stage("B")
        board.resize(width, 265)
        _settle()
        viewport = board.scroll.viewport()
        visible = []
        for uid, lane in board._lanes.items():
            left = lane.mapTo(viewport, QPoint()).x()
            right = left + lane.width()
            assert lane.width() >= STAGE_LANE_COMPACT_WIDTH
            if right > 0 and left < viewport.width():
                assert left >= 0 and right <= viewport.width()
                visible.append(uid)
        assert len(visible) == count
        assert board.selected_stage_uid() in visible
        assert (board.scroll.horizontalScrollBar().maximum() > 0) == (count < 3)


def test_arrows_follow_stage_order_empty_lanes_and_click_focus(board):
    steps, stages = [], []
    board.step_selected.connect(steps.append)
    board.stage_selected.connect(stages.append)
    QTest.keyClick(board, Qt.Key_Up)
    _settle()
    assert steps == [3]
    assert board.scroll.verticalScrollBar().value() > 0
    QTest.keyClick(board, Qt.Key_Down)
    QTest.keyClick(board, Qt.Key_Up)
    assert steps == [3, 2]
    assert board._cards[2].step_name in board.selection_hint.text()
    QTest.keyClick(board, Qt.Key_Right)
    QTest.keyClick(board, Qt.Key_Down)
    assert stages == ["B"] and board._selected_step_id is None
    assert board._lanes["B"].empty_label.isVisible()
    QTest.keyClick(board, Qt.Key_Right)
    QTest.keyClick(board, Qt.Key_Down)
    _settle()
    assert steps == [3, 2, 4]
    assert board.scroll.horizontalScrollBar().value() > 0
    board.set_edit_enabled(True)
    board.btn_add_step.setFocus()
    QTest.mouseClick(board._cards[4], Qt.LeftButton)
    assert board.hasFocus()
    QTest.keyClick(QApplication.focusWidget(), Qt.Key_Left)
    assert stages == ["B", "C", "B"]


def test_bat_card_keeps_single_line_and_theme_aware_status(board):
    card = board._cards[2]
    title = card.findChild(QLabel, "StepTitle")
    assert card.findChild(QLabel, "StepType").text() == "BAT"
    assert not card.type_icon_label.pixmap().isNull()
    assert card.type_icon_label.pixmap().toImage() != board._cards[1].type_icon_label.pixmap().toImage()
    assert card.height() == board._cards[1].height()
    assert title.textFormat() == Qt.PlainText
    tooltip = QTextDocumentFragment.fromHtml(card.toolTip()).toPlainText()
    assert title.text() in tooltip and f"scripts/{card.subtitle.text()}" in tooltip
    assert card.subtitle.text().endswith(".bat")
    for dark in (False, True):
        board.refresh_theme(dark)
        colors = get_colors(dark)
        assert card._left_color() == colors["border"]
        board.highlight_step(2, "success", 1.2)
        assert card._left_color() == colors["success"]
        assert card.duration_badge.isVisible()
        board.highlight_step(2, "running")
        _settle()
        assert not card.duration_badge.isVisible()
        assert card.status_badge.text() == "运行中"
        assert not title.geometry().intersects(card.status_badge.geometry())
        assert card.status_badge.width() >= card.status_badge.sizeHint().width()
        board.reset_all_status()
        assert not card.status_badge.isVisible()
        assert "运行中" not in card.accessibleName()


def test_drop_in_empty_stage_emits_reordered_ids_and_clear_resets_context(board):
    board.set_edit_enabled(True)
    board.select_step(2)
    moves = []
    board.reorder_requested.connect(lambda *args: moves.append(args))
    target = board._lanes["B"]
    mime = QMimeData()
    mime.setData(MIME_STEP_ID, b"2")
    args = (target.rect().center(), Qt.MoveAction, mime, Qt.LeftButton, Qt.NoModifier)
    enter = QDragEnterEvent(*args)
    QApplication.sendEvent(target, enter)
    assert enter.isAccepted() and target.property("dragOver")
    drop = QDropEvent(*args)
    QApplication.sendEvent(target, drop)
    assert drop.isAccepted() and not target.property("dragOver")
    assert moves == [(2, "B", [1, 3, 2, 4])]
    board.load_workflow(2, stages=[], steps=[], workflow=object())
    _settle()
    assert board.empty_state.isVisible() and board._selected_step_id is None
    assert "汇总" not in board.selection_hint.toolTip()
    board.clear()
    assert not board.btn_add_step.isEnabled() and not board.btn_add_stage.isEnabled()
    assert "汇总" not in board.accessibleName()
