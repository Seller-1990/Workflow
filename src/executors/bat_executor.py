# -*- coding: utf-8 -*-
"""批处理脚本执行器（.bat / .cmd）"""

import os
import sys
import subprocess
import threading
from pathlib import Path
from typing import Dict, List

from executors.base import ExecutorResult
from executors.python_executor import ScriptExecutor
from runtime.process_runner import start_process
from constants import BAT_STEP_TIMEOUT


def _decode_line(raw: bytes) -> str:
    """解码输出行（Windows cmd 默认 GBK/CP936）"""
    for enc in ('gbk', 'cp936', 'utf-8', 'gb18030'):
        try:
            return raw.decode(enc)
        except (UnicodeDecodeError, LookupError):
            continue
    return raw.decode('utf-8', errors='replace')


class BatExecutor(ScriptExecutor):
    """批处理脚本执行器（.bat / .cmd）"""

    SUPPORTED_SUFFIXES = {".bat", ".cmd"}
    SUFFIX_HINT = "（需要 .bat 或 .cmd）"

    def execute(
        self,
        script_path: str,
        args: List[str] = None,
        cwd: str = None,
        env: Dict[str, str] = None,
        log_dir: Path = None,
        timeout: int = None,
        cancel_event: threading.Event = None,
        **kwargs
    ) -> ExecutorResult:
        """执行批处理脚本

        Args:
            script_path: .bat/.cmd 脚本路径
            args: 命令行参数
            cwd: 工作目录
            env: 额外环境变量
            log_dir: 日志目录
            timeout: 超时时间（秒）；None 使用默认 BAT_STEP_TIMEOUT，0 不限制
            cancel_event: 取消事件

        Returns:
            ExecutorResult
        """
        try:
            script, work_dir, args = self._prepare_script(script_path, cwd, args)
        except ValueError as exc:
            return ExecutorResult(success=False, exit_code=1, error_message=str(exc))

        log_dir, stdout_path, stderr_path = self.build_log_dir(log_dir)

        if timeout is None:
            timeout = BAT_STEP_TIMEOUT

        # 构建环境变量
        run_env = os.environ.copy()
        run_env['WORKFLOW_STEP_LOG_DIR'] = str(log_dir)
        if env:
            run_env.update(env)

        return self._run_script(
            ["cmd.exe", "/c", str(script), *args],
            work_dir=work_dir,
            run_env=run_env,
            creation_flags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            stdout_path=stdout_path,
            stderr_path=stderr_path,
            header=f"[BatExecutor] script: {script}\n",
            timeout=timeout,
            cancel_event=cancel_event,
            open_log=open,
            launch=start_process,
            decode_line=_decode_line,
        )
