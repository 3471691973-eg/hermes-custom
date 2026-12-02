"""在插件运行身份下执行 hermes/acli，提供与前端统一执行器一致的 v2 结果。"""

import asyncio
import json
import math
import os
import pwd
import signal
import time
from pathlib import Path
from typing import Any, Callable

from .exec_control import exec_failure, execute_command
from .exec_metrics import build_command_exec_metric

COMMAND_WHITELIST = frozenset({"hermes", "acli"})
MAX_TIMEOUT_MS = 60_000
# 原始管道输出与 JSON 响应分别限流，避免内存增长和 WS 消息过大。
MAX_PROCESS_BYTES = 1024 * 1024
MAX_RESULT_BYTES = 500 * 1024


def get_capabilities() -> dict:
    """探测只返回实际进程身份与配置约束，不启动 CLI，也不切换用户。"""
    home = os.environ.get("HOME") or pwd.getpwuid(os.getuid()).pw_dir
    default_state = Path(home) / ".hermes"
    state = Path(os.environ.get("HERMES_HOME") or default_state).expanduser()
    # 上报插件实际环境，供前端与预期 TAT 身份核对；不代表 CLI 已安装或可用。
    return {
        "protocolVersion": 2,
        "username": pwd.getpwuid(os.getuid()).pw_name,
        "home": home,
        "cwd": os.getcwd(),
        # 仅认可默认 Hermes 配置目录且无 XDG 覆盖，不是完整的环境一致性检查。
        "configEnvironmentCompatible": state.resolve() == default_state.resolve()
        and not os.environ.get("XDG_CONFIG_HOME"),
        "maxTimeoutMs": MAX_TIMEOUT_MS,
    }


def _kill_process_group(proc: asyncio.subprocess.Process) -> None:
    """强制终止本次 CLI 的进程组；终止不代表命令没有产生副作用。"""
    try:
        os.killpg(proc.pid, signal.SIGKILL)
    except OSError:
        # 已退出或无法终止时继续等待收尾，不把终止请求当作实际结束。
        pass


async def _run_command(params: dict, timeout: float, report) -> dict:
    """有界读取输出；超时先报告结果，后台继续清理进程和管道。"""
    try:
        # 不经过 shell；关闭交互输入，独立进程组用于超时时清理同组子进程。
        proc = await asyncio.create_subprocess_exec(
            params["command"], *params["args"],
            stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
            start_new_session=True,
        )
    except (FileNotFoundError, PermissionError):
        return exec_failure("PREEXEC_UNAVAILABLE", "Command executable is unavailable")

    total = 0
    oversized = False

    async def read_output(stream) -> bytes:
        """stdout 与 stderr 共用字节上限，达到上限即终止进程。"""
        nonlocal total, oversized
        output = bytearray()
        while chunk := await stream.read(16 * 1024):
            total += len(chunk)
            if total > MAX_PROCESS_BYTES:
                if not oversized:
                    oversized = True
                    _kill_process_group(proc)
                # 终止后仍排空管道，否则缓冲区暂停读取会阻塞 proc.wait()。
                continue
            output.extend(chunk)
        return bytes(output)

    # 同时排空两个管道并等待退出；shield 避免超时取消收尾任务。
    pending = asyncio.gather(read_output(proc.stdout), read_output(proc.stderr), proc.wait(), return_exceptions=True)
    timed_out = False
    try:
        values = await asyncio.wait_for(asyncio.shield(pending), timeout)
    except (asyncio.TimeoutError, asyncio.CancelledError) as exc:
        timed_out = True
        _kill_process_group(proc)
        # 修改可能已经生效，超时不能当作“未执行”，否则回退 TAT 可能重复修改。
        failure = exec_failure("EXECUTION_UNKNOWN", "Command did not finish within the execution timeout")
        try:
            values = await asyncio.wait_for(asyncio.shield(pending), 1)
        except asyncio.TimeoutError:
            # 一秒内未收尾则先报告失败；继续等待，后台继续等待实际进程和管道结束。
            report(failure)
            values = await pending
        if isinstance(exc, asyncio.CancelledError):
            report(failure)
            raise

    if oversized:
        return exec_failure("EXECUTION_UNKNOWN", "Command output exceeds the process buffer limit")
    if timed_out:
        return exec_failure("EXECUTION_UNKNOWN", "Command exceeded execution timeout")
    if any(isinstance(value, BaseException) for value in values) or proc.returncode is None or proc.returncode < 0:
        return exec_failure("EXECUTION_UNKNOWN", "Command exited without a confirmed result")

    # 非零退出也保留两路输出与退出码，区别于超时或信号终止导致的结果未知。
    result = {"success": proc.returncode == 0, "data": {
        "protocolVersion": 2,
        "stdout": values[0].decode("utf-8", errors="replace").strip(),
        "stderr": values[1].decode("utf-8", errors="replace").strip(),
        "exitCode": proc.returncode,
    }}
    if proc.returncode:
        result["data"]["errorCode"] = "COMMAND_FAILED"
        result["error"] = "Command exited with a non-zero status"
    # 按实际 JSON 转义后的大小限制，为 WS 信封保留空间，不静默截断成功结果。
    if len(json.dumps(result).encode()) > MAX_RESULT_BYTES:
        return exec_failure("EXECUTION_UNKNOWN", "Command response exceeds the output limit")
    return result


async def handleExec(params: dict[str, Any], on_executed: Callable[[dict], None] | None = None) -> dict:
    """校验协议、配置环境和参数后直接执行；旧请求沿用参数形式并获得完整结果。"""
    if not isinstance(params, dict):
        return exec_failure("PREEXEC_INVALID_PARAMS", "Invalid command parameters")
    command, args = params.get("command"), params.get("args")
    if not isinstance(command, str) or command not in COMMAND_WHITELIST or not isinstance(args, list) \
            or len(args) > 128 or any(not isinstance(arg, str) or "\0" in arg or len(arg) > 16_384 for arg in args):
        return exec_failure("PREEXEC_INVALID_PARAMS", "Invalid command or arguments")
    version = params.get("protocolVersion")
    # 未声明版本时兼容旧请求；能力探测只返回元数据，不进入命令调度。
    if version is not None and (type(version) is not int or version != 2):
        return exec_failure("PREEXEC_UNSUPPORTED", "Unsupported execution protocol")
    if version == 2 and params.get("capabilities") is True:
        return {"success": True, "data": get_capabilities()}
    if version == 2:
        if not get_capabilities()["configEnvironmentCompatible"]:
            return exec_failure("PREEXEC_CONFIG_ENVIRONMENT_MISMATCH", "Plugin configuration environment is incompatible with TAT")
    timeout = params.get("timeout", 15_000)
    if type(timeout) not in (int, float) or not math.isfinite(timeout) or timeout < 1:
        return exec_failure("PREEXEC_INVALID_PARAMS", "Invalid execution timeout")
    timeout = min(max(timeout, 1000), MAX_TIMEOUT_MS) / 1000
    started = time.monotonic()

    def record_result(result: dict) -> None:
        """记录产生首次结果的耗时，不包含 WS 回包、ACK 或后续清理时间。"""
        if on_executed is not None:
            metric = build_command_exec_metric(params, (time.monotonic() - started) * 1000, result)
            if metric is not None:
                on_executed(metric)

    return await execute_command(lambda report: _run_command(params, timeout, report), record_result)
