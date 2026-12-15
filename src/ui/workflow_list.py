# -*- coding: utf-8 -*-
"""工作流列表面板"""

from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QListWidget, QListWidgetItem,
    QPushButton, QMessageBox, QMenu, QLabel, QLineEdit
)
from PySide6.QtCore import Qt, Signal, Slot, QSize, QSignalBlocker
from PySide6.QtGui import QKeySequence, QShortcut

from ui.icons import icon
from ui.text_utils import plain_text_tooltip

from database import (
    list_workflows, create_workflow, delete_workflow,
    update_workflow, clone_workflow
)
from ui.theme import get_colors, get_menu_stylesheet, msg_information, msg_warning, msg_question, input_get_text


class WorkflowListPanel(QWidget):
    """工作流列表面板"""
    
    # 信号
    workflow_selected = Signal(int)  # workflow_id
    workflow_deleted = Signal(int)   # workflow_id
    workflow_renamed = Signal(int, str)
    
    def __init__(self, parent=None):
        super().__init__(parent)
        self._dark = False
        self._edit_enabled = False
        self._all_items = []
        self._setup_ui()
    
    def _setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 14, 0, 8)
        layout.setSpacing(8)
        self.search_input = QLineEdit()
        self.search_input.setAccessibleName("搜索工作流")
        self.search_input.setPlaceholderText("搜索工作流")
        self.search_input.setToolTip("Ctrl+K 搜索工作流，回车打开，Esc 清空")
        self.search_input.setClearButtonEnabled(True)
        self.search_icon = self.search_input.addAction(icon("action.search"), QLineEdit.LeadingPosition)
        self.search_input.textChanged.connect(self._filter_workflows)
        self.search_input.returnPressed.connect(self._open_result)
        escape = QShortcut(QKeySequence(Qt.Key_Escape), self.search_input, self.search_input.clear)
        escape.setContext(Qt.WidgetShortcut)
        layout.addWidget(self.search_input)

        heading = QHBoxLayout()
        self.heading = QLabel("工作流")
        heading.addWidget(self.heading, stretch=1)
        self.btn_new = QPushButton(" 新建")
        self.btn_new.setAccessibleName("新建工作流")
        self.btn_new.setObjectName("wfPill")
        self.btn_new.setFixedHeight(28)
        self.btn_new.clicked.connect(self.create_workflow)
        heading.addWidget(self.btn_new)
        layout.addLayout(heading)

        self.list_widget = QListWidget()
        self.list_widget.setAccessibleName("工作流列表")
        self.list_widget.setIconSize(QSize(16, 16))
        self.list_widget.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.list_widget.setTextElideMode(Qt.ElideRight)
        self.list_widget.setContextMenuPolicy(Qt.CustomContextMenu)
        self.list_widget.customContextMenuRequested.connect(self._show_context_menu)
        self.list_widget.currentRowChanged.connect(self._on_selection_changed)
        layout.addWidget(self.list_widget, stretch=1)
        self.no_results = QLabel()
        self.no_results.setWordWrap(True)
        self.no_results.setAlignment(Qt.AlignHCenter | Qt.AlignTop)
        self.no_results.hide()
        layout.addWidget(self.no_results, stretch=1)

        actions = QHBoxLayout()
        self.btn_copy = QPushButton(" 克隆")
        self.btn_copy.setAccessibleName("克隆工作流")
        self.btn_copy.setObjectName("wfPill")
        self.btn_copy.clicked.connect(self._copy_workflow)
        self.btn_delete = QPushButton(" 删除")
        self.btn_delete.setAccessibleName("删除工作流")
        self.btn_delete.setObjectName("wfDangerPill")
        self.btn_delete.clicked.connect(self._delete_workflow)
        for button in (self.btn_copy, self.btn_delete):
            button.setFixedHeight(30)
            actions.addWidget(button)
        layout.addLayout(actions)
        self.refresh_theme(False)
        self.set_edit_enabled(False)

    def refresh_theme(self, dark: bool):
        self._dark = dark
        c = get_colors(dark)
        self.search_icon.setIcon(icon("action.search", c["text_tertiary"]))
        self._workflow_icon = icon("workflow", c["text_tertiary"])
        for item in self._all_items:
            item.setIcon(self._workflow_icon)
        for button, name in ((self.btn_new, "add"), (self.btn_copy, "copy"), (self.btn_delete, "delete")):
            button.setIcon(icon("action." + name, c["danger_aa" if name == "delete" else "text_secondary"]))
            button.setIconSize(QSize(12, 12))
        self.heading.setStyleSheet(f"color: {c['text_secondary']}; font-weight: 600; padding-left: 5px;")
        self.no_results.setStyleSheet(f"color: {c['text_tertiary']}; padding: 24px 6px;")
        self.setStyleSheet(f"""
            QLineEdit {{ background: {c['surface_primary']}; padding: 0 5px; min-height: 34px; }}
            QLineEdit:focus {{ border: 1px solid {c['border_focus']}; }}
            QListWidget {{ border: none; background: transparent; }}
            QListWidget::item {{
                height: 38px; margin: 2px 0; padding: 0 8px;
                border: 1px solid transparent; border-radius: 7px; color: {c['text_primary']};
            }}
            QListWidget::item:hover {{ background: {c['hover']}; }}
            QListWidget::item:selected {{ background: {c['selected_bg']}; color: {c['selected_text']}; }}
            QListWidget::item:selected:focus {{ border-color: {c['border_focus']}; }}
            QPushButton:disabled {{ background: {c['surface_primary']}; color: {c['text_tertiary']}; }}
        """)

    def set_edit_enabled(self, enabled: bool):
        self._edit_enabled = enabled
        self.btn_new.setEnabled(enabled)
        self.btn_new.setToolTip("新建工作流" if enabled else "开启顶部编辑开关后新建工作流")
        self._update_actions()

    def _update_actions(self):
        item = self.list_widget.currentItem()
        selected = item is not None and not item.isHidden()
        for button in (self.btn_copy, self.btn_delete):
            button.setEnabled(self._edit_enabled and selected)
            tip = button.accessibleName() if selected else "请先选择工作流"
            button.setToolTip(tip if self._edit_enabled else "请先开启顶部编辑开关")

    def _require_edit_enabled(self, action_name: str) -> bool:
        if self._edit_enabled:
            return True
        msg_information(self, self._dark, "需要开启编辑", f"{action_name} 前请先开启顶部「编辑」开关。")
        return False

    def load_workflows(self, selected_workflow_id=None):
        workflows = list_workflows()
        with QSignalBlocker(self.list_widget):
            self._all_items.clear()
            self.list_widget.clear()
            selected = None
            for workflow in workflows:
                item = QListWidgetItem(self._workflow_icon, workflow.name)
                item.setData(Qt.UserRole, workflow.id)
                item.setToolTip(plain_text_tooltip(
                    f"{workflow.name}\nID: {workflow.uid}\n创建时间: {workflow.created_at}"
                ))
                self.list_widget.addItem(item)
                self._all_items.append(item)
                if workflow.id == selected_workflow_id:
                    selected = item
            self._filter_workflows()
            if selected is not None and selected.isHidden():
                self.search_input.clear()
            if selected is None:
                selected = next((item for item in self._all_items if not item.isHidden()), None)
        if selected is not None:
            self.list_widget.setCurrentItem(selected)
        self._update_actions()

    def _filter_workflows(self):
        query = self.search_input.text().strip().casefold()
        count = 0
        for item in self._all_items:
            matches = query in item.text().casefold()
            item.setHidden(not matches)
            count += matches
        self.heading.setText(f"工作流  {count}")
        self.list_widget.setVisible(count > 0)
        self.no_results.setVisible(count == 0)
        self.no_results.setText("没有匹配的工作流" if query else "暂无工作流")
        self._update_actions()

    def _open_result(self):
        match = next((item for item in self._all_items if not item.isHidden()), None)
        if match is not None:
            self.list_widget.setCurrentItem(match)
            if self.list_widget.currentItem() is match:
                self.list_widget.setFocus(Qt.ShortcutFocusReason)

    @Slot()
    def create_workflow(self):
        """新建工作流"""
        if not self._require_edit_enabled("新建工作流"):
            return
        name, ok = input_get_text(
            self, self._dark, "新建工作流", "工作流名称:",
            text="新工作流"
        )
        
        if ok and name.strip():
            workflow = create_workflow(name.strip())
            self.load_workflows(selected_workflow_id=workflow.id)

    def _copy_workflow(self):
        """克隆工作流（含阶段和步骤）"""
        if not self._require_edit_enabled("克隆工作流"):
            return
        current = self.list_widget.currentItem()
        if not current or current.isHidden():
            return

        workflow_id = current.data(Qt.UserRole)
        old_name = current.text()

        new_name, ok = input_get_text(
            self, self._dark, "克隆工作流", "新工作流名称:",
            text=f"{old_name} 副本"
        )

        if ok and new_name.strip():
            cloned = clone_workflow(workflow_id, new_name.strip())
            if cloned:
                self.load_workflows(selected_workflow_id=cloned.id)
            else:
                msg_warning(self, self._dark, "克隆失败", "工作流克隆失败，请重试。")
    
    def _delete_workflow(self):
        """删除工作流"""
        if not self._require_edit_enabled("删除工作流"):
            return
        current = self.list_widget.currentItem()
        if not current or current.isHidden():
            return
        
        workflow_id = current.data(Qt.UserRole)
        name = current.text()
        
        reply = msg_question(
            self, self._dark, "确认删除",
            f"确定要删除工作流 '{name}' 吗？\n此操作不可恢复！",
        )
        
        if reply == QMessageBox.Yes:
            delete_workflow(workflow_id)
            self.workflow_deleted.emit(workflow_id)
            self.load_workflows()
    
    def _rename_workflow(self):
        """重命名工作流"""
        if not self._require_edit_enabled("重命名工作流"):
            return
        current = self.list_widget.currentItem()
        if not current or current.isHidden():
            return
        
        workflow_id = current.data(Qt.UserRole)
        old_name = current.text()
        
        new_name, ok = input_get_text(
            self, self._dark, "重命名工作流", "新名称:",
            text=old_name
        )
        
        if ok and new_name.strip():
            update_workflow(workflow_id, name=new_name.strip())
            self.load_workflows(selected_workflow_id=workflow_id)
            self.workflow_renamed.emit(workflow_id, new_name.strip())
    
    def _show_context_menu(self, pos):
        """显示右键菜单"""
        item = self.list_widget.itemAt(pos)
        if not item:
            return
        self.list_widget.setCurrentItem(item)
        if self.list_widget.currentItem() is not item:
            return

        menu = QMenu(self)
        menu.setStyleSheet(get_menu_stylesheet(self._dark))

        action_rename = menu.addAction("重命名")
        action_rename.setEnabled(self._edit_enabled)
        if not self._edit_enabled:
            action_rename.setToolTip("请先开启编辑模式")

        action_copy = menu.addAction("复制")
        action_copy.setEnabled(self._edit_enabled)
        if not self._edit_enabled:
            action_copy.setToolTip("请先开启编辑模式")

        menu.addSeparator()

        action_delete = menu.addAction("删除")
        action_delete.setEnabled(self._edit_enabled)
        if not self._edit_enabled:
            action_delete.setToolTip("请先开启编辑模式")

        # 连接信号
        action_rename.triggered.connect(self._rename_workflow)
        action_copy.triggered.connect(self._copy_workflow)
        action_delete.triggered.connect(self._delete_workflow)

        menu.exec(self.list_widget.viewport().mapToGlobal(pos))
        menu.deleteLater()
    
    @Slot(int)
    def _on_selection_changed(self, row: int):
        """选择变化"""
        if row < 0:
            self._update_actions()
            return
        
        item = self.list_widget.item(row)
        if item is None:
            return
        workflow_id = item.data(Qt.UserRole)
        if workflow_id is None:
            return
        self.workflow_selected.emit(workflow_id)
        # A cancelled switch restores the old row with signals blocked.
        self._update_actions()
