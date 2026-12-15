"""Run history refresh ordering and rendering regressions."""

import os
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace
from unittest.mock import Mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

import pytest
from PySide6.QtCore import QEvent, QSettings
from PySide6.QtWidgets import QApplication
from shiboken6 import isValid

from models import RunHistory
from ui import run_history


def record(number, status="success"):
    return RunHistory(id=number, run_id=f"run-{number}", status=status, reason="manual")


@pytest.fixture
def panel(monkeypatch, tmp_path):
    app = QApplication.instance() or QApplication([])
    settings = QSettings(str(tmp_path / "history.ini"), QSettings.IniFormat)
    monkeypatch.setattr(run_history, "QSettings", lambda *_: settings)
    monkeypatch.setattr(run_history, "get_step_log_summary_by_runs",
                        lambda ids: {key: {"success": key} for key in ids})
    widget = run_history.RunHistoryPanel()
    widget.PAGE_SIZE = 2
    yield widget
    if isValid(widget):
        widget.deleteLater()
        app.sendPostedEvents(widget, QEvent.DeferredDelete)


@pytest.fixture
def workers(monkeypatch):
    # Capture only this module's starts so tests choose the exact completion order.
    pending = []

    def defer(*, target, daemon):
        return SimpleNamespace(start=lambda: pending.append(target))

    monkeypatch.setattr(run_history, "threading", SimpleNamespace(Thread=defer))
    return pending


def test_sync_pages_render_once_with_active_filters(panel, monkeypatch):
    rows = [record(10), record(11, "failure"), record(2), record(12)]
    monkeypatch.setattr(run_history, "get_run_histories_by_workflow",
                        lambda workflow_id, limit, offset: rows[offset:offset + limit])
    panel.cmb_status.setCurrentIndex(1)
    panel.txt_search.setText(" RUN-1 ")
    panel._search_timer.stop()
    panel._on_search_timeout()
    render = Mock(wraps=panel._render_table)
    monkeypatch.setattr(panel, "_render_table", render)

    panel.load_history(7)
    panel.btn_load_more.click()

    assert [call.args[0] for call in render.call_args_list] == [[rows[0]], [rows[0], rows[3]]]
    assert panel._all_histories == rows
    assert set(panel._history_step_summary) == {10, 11, 2, 12}
    assert panel.btn_load_more.isHidden()


@pytest.mark.parametrize("workflows", [(7, 7), (7, 8, 7)])
def test_newest_request_wins_when_workers_finish_in_reverse(panel, workers, monkeypatch, workflows):
    queried = []

    def fetch(workflow_id, limit, offset):
        queried.append(workflow_id)
        return [record(9)] if len(queried) == 1 else [record(1), record(2), record(3)]

    monkeypatch.setattr(run_history, "get_run_histories_by_workflow", fetch)
    for workflow_id in workflows:
        panel.load_history_async(workflow_id)
    for worker in reversed(workers):
        worker()

    assert queried == list(reversed(workflows))
    assert [row.id for row in panel._all_histories] == [9]
    assert panel._history_step_summary == {9: {"success": 9}}
    assert panel.table.item(0, 0).text() == "run-9"
    assert panel.btn_load_more.isHidden()


@pytest.mark.parametrize("action", ["clear", "reload"])
def test_queued_page_is_stale_after_clear_or_sync_reload(panel, workers, monkeypatch, action):
    fetch = Mock(side_effect=[[record(1)], [record(2)]])
    monkeypatch.setattr(run_history, "get_run_histories_by_workflow", fetch)
    panel.load_history_async(7)
    with ThreadPoolExecutor(max_workers=1) as pool:
        pool.submit(workers.pop()).result(timeout=5)
    assert panel.table.rowCount() == 0

    if action == "clear":
        panel.clear()
        expected = []
    else:
        panel.load_history(7)
        expected = [2]
    QApplication.processEvents()
    assert [row.id for row in panel._all_histories] == expected
    assert list(panel._history_step_summary) == expected
    assert panel.table.rowCount() == len(expected)


@pytest.mark.parametrize("asynchronous", [False, True])
def test_reload_drops_previous_summary_even_when_query_fails(panel, workers, monkeypatch, asynchronous, caplog):
    monkeypatch.setattr(run_history, "get_run_histories_by_workflow", Mock(return_value=[record(4)]))
    panel.load_history(7)
    assert "成功4" in panel.table.item(0, 0).toolTip()
    monkeypatch.setattr(run_history, "get_step_log_summary_by_runs", Mock(side_effect=RuntimeError("db")))
    if asynchronous:
        panel.load_history_async(7)
        workers.pop()()
    else:
        panel.load_history(7)
    assert "加载运行历史统计失败: workflow_id=7" in caplog.text
    assert panel._history_step_summary == {}
    assert "成功4" not in panel.table.item(0, 0).toolTip()


def test_async_error_is_visible_and_first_page_can_be_retried(panel, workers, monkeypatch, caplog):
    fetch = Mock(side_effect=[RuntimeError("db"), [record(5)]])
    monkeypatch.setattr(run_history, "get_run_histories_by_workflow", fetch)
    panel.load_history_async(7)
    workers.pop()()
    assert "读取运行历史失败: workflow_id=7" in caplog.text
    assert "读取运行历史失败" in panel.table.item(0, 0).text()
    assert not panel.btn_load_more.isHidden()
    panel.btn_load_more.click()
    assert panel.table.item(0, 0).text() == "run-5"
    assert panel.btn_load_more.isHidden()


def test_worker_can_finish_after_panel_destruction(panel, workers, monkeypatch):
    monkeypatch.setattr(run_history, "get_run_histories_by_workflow", Mock(return_value=[record(1)]))
    panel.load_history_async(7)
    panel.deleteLater()
    QApplication.sendPostedEvents(panel, QEvent.DeferredDelete)
    assert not isValid(panel)
    workers.pop()()
