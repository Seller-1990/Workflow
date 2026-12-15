"""Shared controls for the desktop workbench header."""

from PySide6.QtCore import QSignalBlocker, QSize, Qt
from PySide6.QtWidgets import QLabel, QMenu, QSizePolicy, QStylePainter, QToolButton

from ui.icons import icon
from ui.text_utils import plain_text_tooltip


class WorkspaceTitle(QLabel):
    """Keep literal text available to Qt and assistive tools, eliding only at paint time."""

    def __init__(self, text, name, *, elide=Qt.ElideRight):
        super().__init__()
        self._elide = elide
        self.setObjectName(name)
        self.setTextFormat(Qt.PlainText)
        self.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        self.setText(text)

    def setText(self, text):
        super().setText(text)
        self.setToolTip(plain_text_tooltip(text))

    def sizeHint(self):
        return QSize(0, self.fontMetrics().height())

    def minimumSizeHint(self):
        return self.sizeHint()

    def paintEvent(self, event):
        rect = self.contentsRect()
        text = " ".join(self.text().splitlines())
        visible = self.fontMetrics().elidedText(text, self._elide, rect.width())
        painter = QStylePainter(self)
        painter.drawItemText(
            rect, self.alignment(), self.palette(), self.isEnabled(), visible, self.foregroundRole()
        )
        painter.end()


def create_run_menu(window):
    """Use the same buttons, selected IDs and running locks as the plan page."""
    button = QToolButton()
    button.setObjectName("RunMenu")
    button.setAccessibleName("更多运行方式")
    button.setToolTip("更多运行方式")
    button.setFixedSize(30, 34)
    button.setIconSize(QSize(12, 12))
    button.setPopupMode(QToolButton.InstantPopup)
    menu = QMenu(button)
    button.setMenu(menu)
    controls = window.run_control

    def populate():
        menu.clear()
        for source in (controls.btn_dry_run, None, controls.btn_run_stage,
                       controls.btn_run_from_stage, None, controls.btn_retry):
            if source is None:
                menu.addSeparator()
                continue
            action = menu.addAction(source.icon(), source.text().strip())
            action.setEnabled(source.isEnabled() and bool(window._current_workflow_id))
            action.setToolTip(source.toolTip())
            action.triggered.connect(source.click)

    menu.aboutToShow.connect(populate)
    return button


def update_run_target(window, available):
    """Keep the stop action reachable when switching views during a run."""
    controls = getattr(window, "run_control", None)
    if controls is None:
        return
    controls.has_run_target = available
    controls.set_running(controls._is_running)
    if not controls._is_running:
        window.btn_header_run.setEnabled(available)
        window.btn_run_menu.setEnabled(available)
        window.lbl_run_state.setText("● 就绪" if available else "● 待配置")


def refresh_edit_actions(window):
    editable = window._edit_mode and window.step_table.isEnabled()
    window.workbench_board.set_edit_enabled(editable)
    window.btn_save.setEnabled(editable and window._current_workflow_id is not None)
    window.btn_inspector_copy.setEnabled(editable and window.step_editor._step_id is not None)
    window.btn_inspector_copy.setToolTip("复制当前步骤" if editable else "开启编辑后可复制步骤")


def refresh_workflow_name(window, workflow_id, name):
    if window._current_workflow_id != workflow_id:
        return
    window.lbl_workflow_title.setText(name)
    if window.step_editor._step_id is None and not window.step_editor.empty_stats.isHidden():
        window.lbl_inspector_title.setText(name)
    field = window.workflow_config.edit_name
    with QSignalBlocker(field):
        field.setText(name)


def refresh_workspace_icons(window, colors):
    muted = colors["text_secondary"]
    window.btn_inspector_copy.setIcon(icon("action.copy", muted))
    window.btn_save.setIcon(icon("action.save", muted))
    window.btn_run_menu.setIcon(icon("run.more", colors["text_inverse"]))
    window.btn_view_board.setIcon(icon("view.board", muted))
    window.btn_view_table.setIcon(icon("view.list", muted))
    for button in (window.btn_view_board, window.btn_view_table, window.btn_header_run):
        button.setIconSize(QSize(14, 14))


def focus_workflow_search(window):
    if window.left_panel.isHidden():
        window._toggle_left_panel()
    search = window.workflow_list.search_input
    search.setFocus(Qt.ShortcutFocusReason)
    search.selectAll()
