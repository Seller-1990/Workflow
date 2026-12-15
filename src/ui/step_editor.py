# -*- coding: utf-8 -*-
"""步骤详情编辑器"""

import logging

from PySide6.QtWidgets import (
    QWidget,
    QFileDialog,
    QMessageBox,
    QMenu,
    QScrollArea,
)
import json
from PySide6.QtCore import QSignalBlocker, Signal, Slot, Qt, QTimer

from config import StepType
from database import (
    get_session, update_step, get_steps_by_workflow,
    list_workflows as list_workflows, update_recent_workflow,
    has_cross_workflow_cycle, list_stages, get_stage_order_map,
    get_step_by_id as get_step_by_id,
)
from models import Step
from ui import step_editor_build, step_editor_io, step_editor_state
from ui.text_utils import plain_text_tooltip
from ui.theme import (
    get_menu_stylesheet,
    msg_warning,
    msg_critical,
    msg_question,
)

logger = logging.getLogger(__name__)


class StepEditorPanel(QWidget):
    """步骤详情编辑器"""
    
    # 信号
    step_saved = Signal()
    step_delete_requested = Signal(int)
    step_run_requested = Signal(str, int)  # mode, step_id
    navigate_to_step = Signal(int)  # step_id（用于依赖摘要定位）
    
    def __init__(self, parent=None):
        super().__init__(parent)
        self._dark = False
        self._step_id = None
        self._invalid_dependencies = False
        self._loaded_step_type = None  # H3: 最近一次加载步骤的真实类型（退役类型迁移判定用）
        self._workflow_targets = []
        self._current_target_uid = None  # 当前选中的子工作流 UID
        self._current_workflow_id = None  # 当前步骤所属的工作流 ID
        self._edit_enabled = False
        self._parallel_available = True
        self._type_manual_override = False
        self._suppress_type_override = False
        self._prev_step_uid = None
        # 临时参数选择属于运行会话状态，不属于步骤配置，也不随选步加载重置。
        self._modify_run_args_for_session = False
        # #5: 脏标记 + 加载/保存抑制旗——加载时禁止 _mark_dirty 误置 True
        self._is_dirty = False
        self._suppress_dirty = False
        # 防抖定时器（依赖预览刷新）
        self._dep_refresh_timer = QTimer(self)
        self._dep_refresh_timer.setSingleShot(True)
        self._dep_refresh_timer.setInterval(300)
        self._dep_refresh_timer.timeout.connect(self._do_refresh_dependency_preview)
        self._setup_ui()
        self._apply_enabled_state()
        self.show_empty_state(None)
        self.refresh_theme(False)
        # #5: setup 完成后再接脏检测，避免初始化期间 setValue/setText 触发
        self._connect_dirty_tracking()
        self.check_modify_run_args.toggled.connect(self._on_modify_run_args_toggled)
    
    def _setup_ui(self):
        """设置 UI（实现在 ui.step_editor_build）"""
        step_editor_build.setup_ui(self)

    def closeEvent(self, event):
        self._dep_refresh_timer.stop()
        super().closeEvent(event)

    def refresh_theme(self, dark: bool):
        self._dark = dark
        self.dep_summary.refresh_theme(dark)
        self.advanced.refresh_theme(dark)
        self.mini_dag.refresh_theme(dark)
        step_editor_build.apply_theme(self, dark)
        self._update_action_tooltips()

    def show_empty_state(self, workflow_id, *, steps=None, stages=None):
        """未选中步骤时显示当前工作流的摘要。"""
        self._current_workflow_id = workflow_id
        self.show_empty_context()
        if workflow_id is None:
            return
        try:
            from database import get_latest_run_history
            steps = get_steps_by_workflow(workflow_id) if steps is None else steps
            stages = list_stages(workflow_id) if stages is None else stages
            last_run = get_latest_run_history(workflow_id)
        except Exception:
            logger.warning("读取步骤面板摘要失败", exc_info=True)
            self.empty_stats.setText("摘要暂不可用")
            self.empty_stats.show()
            return
        if not steps:
            self.empty_title.setText("工作流中暂无步骤")
        self.empty_stats.setText(f"{len(stages)} 个阶段 · {len(steps)} 个步骤")
        self.empty_stats.show()
        self.refresh_last_run(workflow_id, last_run)

    def refresh_last_run(self, workflow_id, last_run):
        if workflow_id != self._current_workflow_id or self._step_id is not None or self.empty_stats.isHidden():
            return
        if last_run is not None:
            status_map = {"success": "成功", "failure": "失败", "cancelled": "已取消", "running": "运行中", "pending": "等待"}
            raw = getattr(last_run, "status", "") or ""
            status = status_map.get(raw, raw)
            started = getattr(last_run, "start_time", "") or ""
            if hasattr(started, "strftime"):
                started = started.strftime("%Y-%m-%d %H:%M")
            self.empty_last_run.setText(f"最近运行  {status}  {started}".rstrip())
        else:
            self.empty_last_run.setText("暂无运行记录")
        self.empty_last_run.show()

    def show_step_context(self):
        self.empty_state_widget.hide()
        self.section.show()

    def show_empty_context(self):
        self.section.hide()
        self.empty_title.setText("请先选择工作流" if self._current_workflow_id is None else "选择步骤查看详情")
        self.empty_stats.clear()
        self.empty_stats.hide()
        self.empty_last_run.clear()
        self.empty_last_run.hide()
        self._update_empty_action()
        self.empty_state_widget.show()

    def _update_empty_action(self):
        can_create = self._current_workflow_id is not None and self._edit_enabled
        self.btn_empty_new_step.setVisible(can_create)
        self.btn_empty_new_step.setEnabled(can_create)

    def _new_step(self):
        window = self.window()
        create = getattr(window, "_on_shortcut_new_step", None)
        if create and self._edit_enabled and self._current_workflow_id == getattr(window, "_current_workflow_id", None):
            create()

    def _update_action_tooltips(self):
        self.btn_save.setToolTip("保存当前步骤配置")
        self.btn_delete.setToolTip("删除当前步骤")
        self.btn_browse.setToolTip("选择脚本或文件")
        self.btn_browse_cwd.setToolTip("选择工作目录")
        self.btn_dep_quick.setToolTip("设置上游依赖" if self._edit_enabled else "开启编辑后可设置上游依赖")
        self.btn_run_only_step.setToolTip("只运行当前步骤")
        self.btn_run_from_step.setToolTip("从当前步骤开始运行后续步骤")

    def _request_delete_step(self):
        if self._step_id is None:
            return
        self.step_delete_requested.emit(int(self._step_id))

    def _on_modify_run_args_toggled(self, checked: bool):
        self._modify_run_args_for_session = bool(checked)

    def should_modify_run_args(self) -> bool:
        """运行入口读取同一临时参数选择；不写步骤配置或数据库。"""
        return self._modify_run_args_for_session

    def _request_step_run(self, mode: str):
        if self._step_id is None:
            return
        self.step_run_requested.emit(mode, int(self._step_id))

    def set_edit_enabled(self, enabled: bool):
        self._edit_enabled = enabled
        if not enabled and (self.edit_target_search.text() or self.combo_target_scope.currentIndex()):
            self._reset_target_filters()
            self._refresh_target_options()
        self._apply_enabled_state()
        self._update_empty_action()

    def set_parallel_available(self, enabled: bool):
        self._parallel_available = enabled
        self._apply_enabled_state()

    def _safe_update_control_state(self, label: str, update) -> None:
        try:
            update()
        except Exception:
            logger.warning("更新步骤编辑器控件状态失败: %s", label, exc_info=True)

    def _apply_enabled_state(self):
        step_editor_state.apply_enabled_state(self)

    def _auto_detect_type_from_script(self):
        """根据脚本后缀自动识别步骤类型，保留用户手动选择。"""
        if self._type_manual_override or self.edit_script.isReadOnly():
            return
        current = self.combo_type.currentData()
        if current == "sub_workflow":
            return

        path = (self.edit_script.text() or "").strip().lower()
        if not path:
            return

        detected = None
        if path.endswith(".py"):
            detected = "python"

        if not detected or detected == current:
            return
        if step_editor_build.is_retired_step_type(detected):
            # 退役类型不再自动应用（避免把当前步骤静默改成已停用类型）
            return

        idx = self.combo_type.findData(detected)
        if idx < 0:
            return

        self._suppress_type_override = True
        try:
            self.combo_type.setCurrentIndex(idx)
        finally:
            self._suppress_type_override = False
        # 仍允许后续继续自动识别
        self._type_manual_override = False

    def _refresh_prev_dep_quick_toggle(self, step: Step):
        """根据当前步骤 order 计算「上一执行步骤」，用于依赖快捷菜单"""
        self._prev_step_uid = None

        # 与「执行阶段顺序 + step.order」的展示/执行心智一致：上一「执行步骤」应基于该顺序计算
        try:
            stage_map = get_stage_order_map(step.workflow_id)
        except Exception:
            stage_map = {}

        def _purpose_stage_order(s):
            return int(stage_map.get(getattr(s, "stage_uid", None), 0) or 0)

        steps = sorted(get_steps_by_workflow(step.workflow_id), key=lambda s: (_purpose_stage_order(s), s.order))
        current_idx = None
        for i, s in enumerate(steps):
            if s.id == step.id:
                current_idx = i
                break
        if current_idx is None or current_idx == 0:
            return

        prev_step = steps[current_idx - 1]
        self._prev_step_uid = prev_step.uid

    def _show_dep_quick_menu(self):
        menu = QMenu(self)
        menu.setStyleSheet(get_menu_stylesheet(self._dark))
        act_none = menu.addAction("（无）")
        act_prev = menu.addAction("依赖上一步")
        menu.addSeparator()
        act_custom = menu.addAction("自定义依赖…")

        if not self._prev_step_uid:
            act_prev.setEnabled(False)

        chosen = menu.exec(self.btn_dep_quick.mapToGlobal(self.btn_dep_quick.rect().bottomLeft()))
        menu.deleteLater()
        if not chosen:
            return
        if chosen == act_none:
            self._set_dep_quick_mode("none")
        elif chosen == act_prev:
            self._set_dep_quick_mode("prev")
        elif chosen == act_custom:
            self.advanced.set_collapsed(False)
            self.dep_list.setFocus()
            QTimer.singleShot(0, self._reveal_dependency_picker)

    def _reveal_dependency_picker(self):
        if self.dep_list.hasFocus():
            self._ensure_widget_visible(self.dep_list)

    def _set_dep_quick_mode(self, mode: str):
        """快捷设置依赖（通过高级依赖多选列表落地，保持能力一致）"""
        if mode == "prev" and not self._prev_step_uid:
            return
        selected = self._prev_step_uid if mode == "prev" else None
        changed = False
        with QSignalBlocker(self.dep_list):
            for i in range(self.dep_list.count()):
                item = self.dep_list.item(i)
                state = Qt.Checked if selected and item.data(Qt.UserRole) == selected else Qt.Unchecked
                if item.checkState() != state:
                    item.setCheckState(state)
                    changed = True
        if changed:
            self._mark_dirty()
            self._refresh_dep_quick_text()
            self._refresh_dependency_preview()

    def _refresh_dep_quick_text(self):
        deps = self._get_selected_dep_uids_from_ui()
        if not deps:
            self.btn_dep_quick.setText("未设置" if not self._invalid_dependencies else "需修复")
        elif self._prev_step_uid and deps == [self._prev_step_uid]:
            self.btn_dep_quick.setText("上一步")
        else:
            self.btn_dep_quick.setText(f"{len(deps)} 项")

    def _notify_status(self, message: str):
        try:
            win = self.window()
            if win and hasattr(win, "statusBar"):
                sb = win.statusBar()
                if sb:
                    sb.showMessage(message, 5000)
        except Exception:
            return

    def _get_selected_dep_uids_from_ui(self) -> list[str]:
        deps: list[str] = []
        for i in range(self.dep_list.count()):
            it = self.dep_list.item(i)
            if it.checkState() == Qt.CheckState.Checked:
                uid = it.data(Qt.ItemDataRole.UserRole)
                if uid:
                    deps.append(str(uid))
        return deps

    def _refresh_dependency_preview(self):
        """当 UI 中依赖选择发生变化时，启动防抖定时器刷新预览。"""
        if self._step_id is not None and not self._suppress_dirty:
            self._dep_refresh_timer.start()

    def _do_refresh_dependency_preview(self):
        """防抖后的实际刷新"""
        if self._step_id is None:
            return
        try:
            sid = int(self._step_id)
        except (ValueError, TypeError):
            return
        try:
            with get_session() as session:
                step = session.query(Step).filter(Step.id == sid).first()
                if not step:
                    return
                self._refresh_dependency_summary(step, override_dep_uids=self._get_selected_dep_uids_from_ui())
        except Exception as exc:
            logger.warning("刷新依赖预览失败: step_id=%s", sid, exc_info=True)
            self._show_dependency_preview_error(f"依赖预览刷新失败：{exc}")

    def _show_dependency_preview_error(self, message: str) -> None:
        try:
            self.dep_warning.setText(message)
            self.dep_warning.setToolTip(plain_text_tooltip(message))
            self.dep_warning.show()
            self.dep_counts.setText("预览失败")
            self.dep_summary.set_collapsed(False)
        except Exception:
            logger.warning("显示依赖预览错误失败", exc_info=True)

    def _ensure_widget_visible(self, widget: QWidget):
        """尽量把某个控件滚动到可见（用于「自定义依赖」后把依赖多选列表带到视口内）。"""
        try:
            p = self.parentWidget()
            while p:
                if isinstance(p, QScrollArea):
                    p.ensureWidgetVisible(widget)
                    break
                p = p.parentWidget()
        except Exception:
            pass

    def load_step(self, step_id: int):
        """加载步骤（实现在 ui.step_editor_io）"""
        step_editor_io.load_step(self, step_id)

    def _load_dependencies(self, step: Step):
        """加载上游依赖步骤列表（实现在 ui.step_editor_io）"""
        step_editor_io.load_dependencies(self, step)

    def _refresh_dependency_summary(self, step: Step, *, override_dep_uids: list[str] | None = None):
        """刷新依赖摘要（只读展示 + 定位）

        override_dep_uids:
          - 用于 UI 预览（未保存前也能看到「已选依赖」）
          - 不改变数据库中 step.depends_on
        """
        steps = get_steps_by_workflow(step.workflow_id)
        by_uid = {s.uid: s for s in steps}
        depends_uids = override_dep_uids
        if depends_uids is None:
            depends_uids = step_editor_io.dependencies_for_display(step) or []
        depends_steps = [by_uid[uid] for uid in depends_uids if uid in by_uid]
        dependents = [s for s in steps if step.uid in (step_editor_io.dependencies_for_display(s) or ())]

        # 执行阶段标签（用于 tooltip）
        try:
            stages = list_stages(step.workflow_id)
            stage_uid_to_label = {st.uid: f"S{i + 1} {st.name}" for i, st in enumerate(stages)}
            stage_order = get_stage_order_map(step.workflow_id)
        except Exception:
            stage_uid_to_label = {}
            stage_order = {}

        current_order = stage_order.get(self.combo_stage.currentData(), 0)
        future = [s.name for s in depends_steps if stage_order.get(s.stage_uid, 0) > current_order]
        warnings = []
        if self._invalid_dependencies:
            warnings.append("原上游依赖配置已损坏。请重新选择依赖后保存。")
        if future:
            warnings.append(f"上游包含未来阶段的步骤，无法运行。请调整依赖（{len(future)} 项）。")
        message = "\n".join(warnings)
        self.dep_warning.setText(message)
        self.dep_warning.setToolTip(plain_text_tooltip("\n".join(warnings + future)))
        self.dep_warning.setVisible(bool(message))
        counts = f"上游 {len(depends_steps)} · 下游 {len(dependents)}"
        self.dep_counts.setText("需调整" if message else counts)
        if message:
            self.dep_summary.set_collapsed(False)
        self.mini_dag.set_data(
            step, depends_steps, dependents,
            stage_labels=stage_uid_to_label, invalid=self._invalid_dependencies,
        )
    
    def clear(self):
        """清空表单"""
        # #5: 清空属于"非用户编辑"，抑制脏标记
        self._suppress_dirty = True
        try:
            self._dep_refresh_timer.stop()
            self._step_id = None
            self._current_workflow_id = getattr(self.window(), "_current_workflow_id", None)
            self._invalid_dependencies = False
            self._prev_step_uid = None
            self._current_target_uid = None
            self._workflow_targets = []
            self._loaded_step_type = None  # H3: 清空后复位，避免残留类型参与迁移判定
            self.edit_name.clear()
            self._type_manual_override = False
            self._suppress_type_override = True
            try:
                self.combo_type.setCurrentIndex(0)
                self._on_type_changed()
            finally:
                self._suppress_type_override = False
            self.edit_script.clear()
            self.edit_args.clear()
            self.edit_saved_run_args.clear()
            self.edit_output_paths.clear()
            self.edit_cwd.clear()
            self.edit_theme.clear()
            self.edit_timeout.setValue(0)
            self.edit_retry.setValue(0)
            self.check_gate.setChecked(False)
            self.btn_dep_quick.setText("未设置")
            self.dep_counts.clear()
            self.combo_stage.clear()
            self.check_skip_on_success.setChecked(False)
            self.dep_list.clear()
            self.dep_warning.setVisible(False)
            self.dep_warning.clear()
            self.dep_warning.setToolTip("")
            self.dep_summary.set_collapsed(True)
            self.advanced.set_collapsed(True)
            self.combo_target_workflow.clear()
            self._reset_target_filters()
            self._apply_enabled_state()
            self.show_empty_context()
            self.mini_dag.set_data(None, [], [])
        finally:
            self._suppress_dirty = False
        # clear 完毕复位脏标记
        self.reset_dirty_state()
    
    @Slot()
    def save_step(self) -> bool:
        """保存步骤

        R2-#2: 返回 bool。所有验证失败/异常分支返回 False，让外层（如未保存确认对话框）
        可以据此判断是否允许继续切换。
        """
        if not self._step_id:
            return False

        # 验证固定参数与已保存运行参数格式
        args_text = self.edit_args.text().strip()
        saved_run_args_text = self.edit_saved_run_args.text().strip()
        if args_text:
            try:
                args = json.loads(args_text)
                if not isinstance(args, list):
                    raise ValueError("参数必须是数组")
            except (json.JSONDecodeError, ValueError) as e:
                msg_warning(
                    self,
                    self._dark,
                    "参数格式错误",
                    f"固定参数必须是有效的 JSON 数组\n{e}",
                )
                return False
        if saved_run_args_text:
            try:
                saved_run_args = json.loads(saved_run_args_text)
                if not isinstance(saved_run_args, list) or not all(
                    isinstance(arg, str) for arg in saved_run_args
                ):
                    raise ValueError("保存运行参数必须是字符串数组")
            except (json.JSONDecodeError, ValueError) as e:
                msg_warning(
                    self,
                    self._dark,
                    "参数格式错误",
                    f"保存运行参数必须是有效的 JSON 字符串数组\n{e}",
                )
                return False

        # 验证超时时间（U-P2-5: QSpinBox 已限制 0..86400；M9: 0 落库为 NULL，由执行器按类型应用默认超时）
        timeout_value = int(self.edit_timeout.value())
        timeout = timeout_value if timeout_value > 0 else None

        # 验证重试次数（U-P2-5: QSpinBox 已限制 0..99）
        retry = int(self.edit_retry.value())

        # 更新步骤
        step_type = self.combo_type.currentData()
        # H3: 保存忠实读取 combo（加载期已保证当前值=步骤真实类型，结构上读不到残留值）；
        # 仅当「加载类型为退役类型且与保存类型不同」才视为主动迁移
        loaded_type = getattr(self, "_loaded_step_type", None)
        migrated_from_retired = bool(
            loaded_type
            and step_editor_build.is_retired_step_type(loaded_type)
            and loaded_type != step_type
        )
        script_path = self.edit_script.text().strip()
        if step_type == "sub_workflow":
            uid = self.combo_target_workflow.currentData()
            if not uid:
                msg_warning(self, self._dark, "输入错误", "请选择目标工作流")
                return False
            if not self._validate_sub_workflow_cycle(uid):
                return False
            script_path = uid
        else:
            # 非子工作流类型需要检查脚本路径
            if not script_path:
                msg_warning(self, self._dark, "输入错误", "请输入脚本路径")
                return False

        # 验证脚本路径存在性：允许跨机器同步场景，但必须由用户显式确认。
        import os
        if script_path and step_type != "sub_workflow":
            if not os.path.exists(script_path):
                reply = msg_question(
                    self, self._dark,
                    "路径提示",
                    f"脚本路径不存在：\n{script_path}\n\n仍要保存这个配置吗？",
                )
                if reply != QMessageBox.Yes:
                    return False

        if self.combo_stage.count() and self.combo_stage.currentIndex() < 0:
            msg_warning(self, self._dark, "阶段无效", "原执行阶段已失效，请选择一个执行阶段。")
            return False
        deps = self._get_selected_dep_uids_from_ui()
        if self._invalid_dependencies:
            reply = msg_question(
                self, self._dark, "修复上游依赖",
                f"原上游依赖配置已损坏。确定用当前选择的 {len(deps)} 个上游步骤覆盖原配置吗？",
            )
            if reply != QMessageBox.Yes:
                return False

        # ROI-2: 显式输出声明，分号分隔；留空保存为 NULL（监听冲突检测回退到推断）
        output_paths = [p.strip() for p in self.edit_output_paths.text().split(";") if p.strip()]

        try:
            update_step(
                self._step_id,
                name=self.edit_name.text().strip(),
                step_type=step_type,
                script_path=script_path,
                args=args_text if args_text else None,
                saved_run_args=saved_run_args_text if saved_run_args_text else None,
                cwd=self.edit_cwd.text().strip() or None,
                chart_theme=self.edit_theme.text().strip() or None,
                timeout_seconds=timeout,
                retry_count=retry,
                is_gate=self.check_gate.isChecked(),
                skip_on_success=self.check_skip_on_success.isChecked(),
                depends_on=json.dumps(deps, ensure_ascii=False) if deps else None,
                output_paths=json.dumps(output_paths, ensure_ascii=False) if output_paths else None,
                stage_uid=self.combo_stage.currentData() if self.combo_stage.count() else None,
            )
        except Exception as e:
            msg_critical(self, self._dark, "保存失败", str(e))
            return False
        if step_type == "sub_workflow" and script_path:
            update_recent_workflow(script_path)

        if self._invalid_dependencies:
            self._invalid_dependencies = False
            self._refresh_dep_quick_text()
            self._refresh_dependency_preview()
        # #5: 保存成功后复位脏标记
        self.reset_dirty_state()
        # H3: 保存成功后同步加载类型（迁移后第二次保存不再重复提示）
        self._loaded_step_type = step_type
        if migrated_from_retired:
            old_display = step_editor_build.retired_type_display(loaded_type)
            new_display = StepType.display_name(step_type)
            self._notify_status(f"类型已从已停用类型{old_display}迁移为{new_display}。")
        else:
            self._notify_status("已保存步骤配置。")
        self.step_saved.emit()
        return True

    # ==================== #5 脏标记 ====================
    def is_dirty(self) -> bool:
        """是否有未保存的编辑"""
        return self._is_dirty and self._step_id is not None

    def reset_dirty_state(self) -> None:
        self._is_dirty = False

    def discard_changes(self) -> None:
        if self._step_id:
            self.load_step(self._step_id)
            return
        self.clear()

    def _mark_dirty(self, *_args, **_kwargs):
        """所有可编辑控件信号都接到这里"""
        if self._suppress_dirty:
            return
        self._is_dirty = True

    def _connect_dirty_tracking(self) -> None:
        """把可编辑控件的变化信号都接到 _mark_dirty。
        signal 调用时机各异（textChanged / valueChanged / stateChanged / currentIndexChanged 等），
        统一变体签名用 *args / **kwargs 容忍。
        """
        # 文本输入
        for w in (
            self.edit_name,
            self.edit_script,
            self.edit_args,
            self.edit_saved_run_args,
            self.edit_output_paths,
            self.edit_cwd,
            self.edit_theme,
        ):
            try:
                w.textChanged.connect(self._mark_dirty)
            except Exception:
                pass
        # 数值
        for w in (self.edit_timeout, self.edit_retry):
            try:
                w.valueChanged.connect(self._mark_dirty)
            except Exception:
                pass
        # 复选
        for w in (self.check_gate, self.check_skip_on_success):
            try:
                w.stateChanged.connect(self._mark_dirty)
            except Exception:
                pass
        # 下拉
        for w in (self.combo_type, self.combo_stage, self.combo_target_workflow):
            try:
                w.currentIndexChanged.connect(self._mark_dirty)
            except Exception:
                pass
        # 依赖列表 itemChanged 覆盖勾选变化
        try:
            self.dep_list.itemChanged.connect(self._mark_dirty)
        except Exception:
            pass
    
    def _reset(self):
        """重置表单"""
        if self._step_id:
            self.load_step(self._step_id)
    
    def _browse_script(self):
        """浏览脚本文件"""
        step_type = self.combo_type.currentData()
        if step_type == "sub_workflow":
            return
        
        if step_type == "python":
            filter_str = "Python Files (*.py);;All Files (*)"
        elif step_type == "bat":
            filter_str = "Batch Files (*.bat *.cmd);;All Files (*)"
        elif step_type == "excel_powerquery":
            filter_str = "Excel Files (*.xlsx *.xlsm *.xlsb);;All Files (*)"
        elif step_type == "powerbi_refresh":
            filter_str = "Power BI Files (*.pbix);;All Files (*)"
        else:
            filter_str = "All Files (*)"
        
        file_path, _ = QFileDialog.getOpenFileName(
            self, "选择文件", "", filter_str
        )
        
        if file_path:
            self.edit_script.setText(file_path)
            self._auto_detect_type_from_script()
    
    def _browse_cwd(self):
        """浏览工作目录"""
        dir_path = QFileDialog.getExistingDirectory(
            self, "选择工作目录"
        )
        
        if dir_path:
            self.edit_cwd.setText(dir_path)

    def _load_workflow_targets(self, current_uid: str = None):
        """加载可选的子工作流列表（实现在 ui.step_editor_io）"""
        step_editor_io.load_workflow_targets(self, current_uid)

    def _refresh_target_options(self, text: str = ""):
        """刷新目标工作流下拉选项（实现在 ui.step_editor_io）"""
        step_editor_io.refresh_target_options(self, text)

    def _reset_target_filters(self):
        with QSignalBlocker(self.edit_target_search), QSignalBlocker(self.combo_target_scope):
            self.edit_target_search.clear()
            self.edit_target_search.setToolTip("")
            self.combo_target_scope.setCurrentIndex(0)

    def _on_type_changed(self):
        """步骤类型变更时更新 UI"""
        if (not self._suppress_type_override) and (self._step_id is not None):
            self._type_manual_override = True

        step_type = self.combo_type.currentData()
        is_sub = step_type == "sub_workflow"
        
        # 切换脚本行和子工作流选择行的可见性
        self.script_label.setVisible(not is_sub)
        self.script_row.setVisible(not is_sub)
        self.sub_workflow_label.setVisible(is_sub)
        self.combo_target_workflow.setVisible(is_sub)
        self.sub_workflow_filter_widget.setVisible(is_sub and self._edit_enabled)
        
        # 子工作流类型时隐藏工作目录（子工作流不需要）
        self.label_cwd.setVisible(not is_sub)
        self.cwd_row.setVisible(not is_sub)
        
    def _on_target_changed(self):
        self._current_target_uid = self.combo_target_workflow.currentData()

    def _validate_sub_workflow_cycle(self, target_uid: str) -> bool:
        with get_session() as session:
            step = session.query(Step).filter(Step.id == self._step_id).first()
            if not step:
                return False
            parent_id = step.workflow_id
        if has_cross_workflow_cycle(parent_id, target_uid):
            msg_warning(self, self._dark, "循环依赖", "检测到跨工作流循环依赖，请选择其他工作流")
            return False
        return True
