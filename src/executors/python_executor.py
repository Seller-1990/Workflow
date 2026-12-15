# -*- coding: utf-8 -*-
"""Python 脚本执行器及 Python/BAT 共用的脚本进程生命周期。"""

import os
import sys
import shutil
import subprocess
import threading
from contextlib import ExitStack
from datetime import datetime
from pathlib import Path
from typing import Dict, List, Optional

from executors.base import BaseExecutor, ExecutorResult
from executors.result_policy import build_cancelled_extra
from executors.output_capture import OutputCapture
from runtime.process_runner import build_subprocess_kwargs, start_process
from constants import PYTHON_STEP_TIMEOUT


def _get_python_executable() -> Optional[str]:
    """获取 Python 解释器路径

    在打包后的 exe 中，sys.executable 指向 exe 本身，
    需要使用系统的 Python 解释器来运行脚本。
    打包环境下找不到可用解释器时返回 None，由调用方给出明确错误。
    """
    # 检查是否在打包环境中运行
    if getattr(sys, 'frozen', False):
        # 打包环境：查找系统 Python
        for command in ('python', 'python3', 'py'):
            python_path = shutil.which(command)
            if python_path:
                return python_path
        # 备选：尝试常见路径
        for candidate in [
            r'C:\Python312\python.exe',
            r'C:\Python311\python.exe',
            r'C:\Python310\python.exe',
            os.path.expandvars(r'%LOCALAPPDATA%\Programs\Python\Python312\python.exe'),
            os.path.expandvars(r'%LOCALAPPDATA%\Programs\Python\Python311\python.exe'),
        ]:
            if os.path.exists(candidate):
                return candidate
        # 未找到系统 Python：返回 None，由 execute() 返回明确错误而非晦涩的 WinError
        return None
    else:
        # 开发环境：使用当前 Python
        return sys.executable


def _decode_line(raw: bytes) -> str:
    """解码输出行

    L7 修复：移除 latin-1 兜底（会把 UTF-8 字节当 latin-1 解码导致中文乱码）。
    所有候选编码失败后统一使用 utf-8 + replace（不可解码字节渲染为 �），
    避免出现"乱码字符串通过校验"的假阳性。
    """
    for enc in ('utf-8', 'gbk', 'gb2312', 'gb18030'):
        try:
            return raw.decode(enc)
        except (UnicodeDecodeError, LookupError):
            continue
    return raw.decode('utf-8', errors='replace')


_ENV_REMOVE_KEYS = {
    'PYTHONHOME',
    'PYTHONPATH',
    'PYTHONSTARTUP',
    'PYTHONUSERBASE',
    'PYTHONEXECUTABLE',
}


def _build_subprocess_env(log_dir: Path, chart_theme: Optional[str] = None, env: Optional[Dict[str, str]] = None) -> Dict[str, str]:
    """构建子进程环境，避免继承会污染解释器/模块解析的 Python 变量。"""
    run_env = os.environ.copy()
    for key in _ENV_REMOVE_KEYS:
        run_env.pop(key, None)

    run_env['PYTHONIOENCODING'] = 'utf-8'
    run_env['PYTHONUTF8'] = '1'
    run_env['PYTHONUNBUFFERED'] = '1'
    run_env['WORKFLOW_STEP_LOG_DIR'] = str(log_dir)

    if chart_theme:
        run_env['CHART_THEME'] = chart_theme

    if env:
        for key, value in env.items():
            if key in _ENV_REMOVE_KEYS:
                continue
            run_env[key] = str(value)

    return run_env


def _read_stderr_excerpt(stderr_path: Path, max_lines: int = 8, max_chars: int = 400) -> str:
    """读取 stderr 末尾摘要，用于把真实错误回传到 UI/CLI。"""
    try:
        if not stderr_path.exists() or stderr_path.stat().st_size == 0:
            return ""
        content = stderr_path.read_text(encoding="utf-8-sig", errors="replace")
    except Exception:
        return ""

    lines = [line.strip() for line in content.splitlines() if line.strip()]
    if not lines:
        return ""
    excerpt = "\n".join(lines[-max_lines:]).strip()
    if len(excerpt) > max_chars:
        excerpt = excerpt[-max_chars:].lstrip()
    return excerpt


class ScriptExecutor(BaseExecutor):
    """执行带独立 stdout/stderr 日志的脚本，子类负责构建命令和环境。"""

    SUPPORTED_SUFFIXES: set[str]
    SUFFIX_HINT = ""
    STREAM_JOIN_TIMEOUT_SECONDS = 5
    PROCESS_WAIT_TIMEOUT_SECONDS = 3

    def _normalize_args(self, args: List[str] = None) -> List[str]:
        """标准化并校验命令行参数。"""
        if args is None:
            return []
        normalized = [args] if isinstance(args, str) else list(args)
        if not all(isinstance(arg, str) for arg in normalized):
            raise ValueError("参数必须全部为字符串")
        if any("\x00" in arg for arg in normalized):
            raise ValueError("参数中不能包含空字符")
        return normalized

    def _resolve_work_dir(self, script: Path, cwd: str = None) -> Path:
        """解析并校验工作目录。"""
        if cwd:
            work_dir = Path(cwd)
            if not work_dir.is_absolute():
                work_dir = script.parent / cwd
        else:
            work_dir = script.parent
        work_dir = work_dir.resolve()
        if not work_dir.exists():
            raise ValueError(f"工作目录不存在: {work_dir}")
        if not work_dir.is_dir():
            raise ValueError(f"工作目录不是文件夹: {work_dir}")
        return work_dir

    def _prepare_script(self, script_path, cwd, args) -> tuple[Path, Path, List[str]]:
        script = self.get_absolute_path(script_path)
        if not script.exists():
            raise ValueError(f"脚本不存在: {script}")
        if not script.is_file():
            raise ValueError(f"脚本路径不是文件: {script}")
        if script.suffix.lower() not in self.SUPPORTED_SUFFIXES:
            raise ValueError(f"不支持的脚本类型: {script.suffix or '无扩展名'}{self.SUFFIX_HINT}")
        return script, self._resolve_work_dir(script, cwd), self._normalize_args(args)

    def _cleanup_process_resources(self, proc: subprocess.Popen, capture: OutputCapture) -> None:
        """只终止/等待进程；管道始终由原输出线程读取和关闭。"""
        try:
            if proc.poll() is None:
                self.kill_process_tree(proc)
        except Exception as exc:
            capture.cleanup_failed(f"终止进程失败: {exc}")
        try:
            proc.wait(timeout=self.PROCESS_WAIT_TIMEOUT_SECONDS)
        except Exception as exc:
            capture.cleanup_failed(f"未确认进程退出: {exc}")

    def _run_script(
        self,
        cmd: List[str],
        *,
        work_dir: Path,
        run_env: Dict[str, str],
        creation_flags: int,
        stdout_path: Path,
        stderr_path: Path,
        header: str,
        timeout: int,
        cancel_event: Optional[threading.Event],
        open_log,
        launch,
        decode_line,
    ) -> ExecutorResult:
        """每次调用独占进程、管道和日志，启动与文件操作由调用模块提供。"""
        start_time = datetime.now()
        exit_code = -1
        error_message = None
        extra = {}
        capture_extra = {}
        try:
            with ExitStack() as setup_logs:
                f_out = setup_logs.enter_context(open_log(stdout_path, 'w', encoding='utf-8-sig'))
                f_err = setup_logs.enter_context(open_log(stderr_path, 'w', encoding='utf-8-sig'))
                f_out.write(header)
                proc = launch(
                    cmd,
                    **build_subprocess_kwargs(
                        cwd=work_dir,
                        stdout=subprocess.PIPE,
                        stderr=subprocess.PIPE,
                        text=False,
                        env=run_env,
                        bufsize=0,
                        creationflags=creation_flags,
                    ),
                )
                capture = OutputCapture(proc, f_out, f_err, sys.stdout, sys.stderr, decode_line)
                # 启动读取线程前移交关闭权，允许在途写入结束后再关闭日志。
                setup_logs.pop_all()

            completed = False
            try:
                capture.start()
                if cancel_event is None:
                    proc.wait(timeout=timeout or None)
                    completed = True
                else:
                    normal, cancelled = self.wait_with_cancel(proc, timeout or 0, cancel_event)
                    if cancelled:
                        error_message = "用户取消"
                        extra = build_cancelled_extra()
                    elif not normal:
                        raise subprocess.TimeoutExpired(cmd, timeout)
                    else:
                        completed = True
                if completed:
                    exit_code = proc.returncode
            finally:
                # 部分线程启动失败或等待异常时也要分离已启动的读取线程。
                if not completed:
                    self._cleanup_process_resources(proc, capture)
                capture_extra = capture.finish(self.STREAM_JOIN_TIMEOUT_SECONDS)

            if exit_code != 0 and error_message is None:
                stderr_excerpt = _read_stderr_excerpt(stderr_path)
                error_message = f"退出码: {exit_code}"
                if stderr_excerpt:
                    error_message += f"\n{stderr_excerpt}"
        except subprocess.TimeoutExpired:
            error_message = f"执行超时 ({timeout}秒)"
        except Exception as exc:
            exit_code = -1
            error_message = str(exc)

        if capture_extra:
            note = capture_extra["note"]
            error_message = f"{error_message}\n{note}" if error_message else note
            extra.update(capture_extra)
        return ExecutorResult(
            success=exit_code == 0,
            exit_code=exit_code,
            start_time=start_time,
            end_time=datetime.now(),
            stdout_path=str(stdout_path) if stdout_path.exists() else None,
            stderr_path=str(stderr_path) if stderr_path.exists() else None,
            error_message=error_message,
            extra=extra,
        )


class PythonExecutor(ScriptExecutor):
    """Python 脚本执行器"""

    SUPPORTED_SUFFIXES = {".py", ".pyw"}

    def execute(
        self,
        script_path: str,
        args: List[str] = None,
        cwd: str = None,
        env: Dict[str, str] = None,
        log_dir: Path = None,
        timeout: int = None,
        chart_theme: str = None,
        cancel_event: threading.Event = None,
        **kwargs
    ) -> ExecutorResult:
        """执行 Python 脚本。timeout=None 使用 PYTHON_STEP_TIMEOUT，0 不限时。"""
        try:
            script, work_dir, args = self._prepare_script(script_path, cwd, args)
        except ValueError as exc:
            return ExecutorResult(success=False, exit_code=1, error_message=str(exc))

        log_dir, stdout_path, stderr_path = self.build_log_dir(log_dir)
        if timeout is None:
            timeout = PYTHON_STEP_TIMEOUT
        run_env = _build_subprocess_env(log_dir, chart_theme=chart_theme, env=env)
        python_exe = _get_python_executable()
        if python_exe is None:
            return ExecutorResult(
                success=False,
                exit_code=1,
                error_message="未找到系统 Python 解释器：请安装 Python 并加入 PATH，或在打包环境旁提供 python.exe"
            )
        return self._run_script(
            [python_exe, '-u', str(script), *args],
            work_dir=work_dir,
            run_env=run_env,
            creation_flags=subprocess.CREATE_NO_WINDOW if sys.platform == 'win32' else 0,
            stdout_path=stdout_path,
            stderr_path=stderr_path,
            header=f"[PythonExecutor] interpreter: {python_exe}\n",
            timeout=timeout if cancel_event or timeout > 0 else 0,
            cancel_event=cancel_event,
            open_log=open,
            launch=start_process,
            decode_line=_decode_line,
        )
