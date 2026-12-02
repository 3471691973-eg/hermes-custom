"""exec 的进程内去重与后台任务生命周期；命令不按读写分类调度。"""

import asyncio
import hashlib
import json
import time
from dataclasses import dataclass
from typing import Any, Awaitable, Callable

Result = dict[str, Any]


def exec_failure(code: str, message: str) -> Result:
    """返回可供前端区分未执行、业务失败和结果未知的固定错误。"""
    return {"success": False, "error": message, "data": {
        "protocolVersion": 2, "stdout": "", "stderr": "",
        "exitCode": None, "errorCode": code,
    }}


# 保持后台任务引用，调用方取消或提前返回未知结果后仍继续清理进程。
_running_commands: set[asyncio.Task] = set()


async def execute_command(run: Callable[[Callable[[Result], None]], Awaitable[Result]], on_result: Callable[[Result], None] | None = None) -> Result:
    """立即启动命令，不区分读写；结果可提前报告，后台任务仍负责收尾。"""
    result = asyncio.get_running_loop().create_future()

    def report(value: Result) -> None:
        """只结算一次，防止清理完成覆盖已报告的未知结果。"""
        if not result.done():
            # 首次结果上报一次；调用方取消等待或后台清理不会重复统计。
            if on_result is not None:
                try:
                    on_result(value)
                except Exception:
                    pass  # 指标失败不能改变命令结果。
            result.set_result(value)

    async def execute() -> None:
        """调用方取消等待不取消远端执行；异常统一标记为结果未知。"""
        try:
            report(await run(report))
        except (Exception, asyncio.CancelledError):
            report(exec_failure("EXECUTION_UNKNOWN", "Execution ended without a confirmed result"))

    task = asyncio.create_task(execute())
    _running_commands.add(task)
    task.add_done_callback(_running_commands.discard)
    return await asyncio.shield(result)


@dataclass
class _CachedExec:
    """执行中不淘汰；完成结果保留五分钟，缓存正文有独立大小限制。"""
    fingerprint: str
    future: asyncio.Future
    expires: float = float("inf")
    size: int = 0


class ExecDedup:
    """同一认证来源和 msgId 只执行一次；保护范围限当前插件进程。"""

    def __init__(self):
        self.entries: dict[tuple[str, str], _CachedExec] = {}
        self.bytes = 0

    async def execute(self, sender: str, msg_id: str, params: Any, run: Callable) -> Result:
        """重复请求共享任务；同 ID 不同参数在执行前拒绝。"""
        now = time.monotonic()
        for key, entry in list(self.entries.items()):
            if entry.expires <= now:
                self.entries.pop(key)
                self.bytes -= entry.size
        fingerprint = hashlib.sha256(json.dumps(params, sort_keys=True).encode()).hexdigest()
        key = (sender, msg_id)
        previous = self.entries.get(key)
        if previous:
            if previous.fingerprint != fingerprint:
                return exec_failure("PREEXEC_REQUEST_CONFLICT", "Request ID already belongs to another command")
            return await asyncio.shield(previous.future)
        if len(self.entries) >= 1024:
            return exec_failure("PREEXEC_BUSY", "Execution replay cache is full")

        async def execute_and_cache() -> Result:
            """缓存满时保留已执行标记，不能通过淘汰记录重新执行修改。"""
            try:
                result = await run()
            except (Exception, asyncio.CancelledError):
                result = exec_failure("EXECUTION_UNKNOWN", "Execution ended without a confirmed result")
            entry.expires = time.monotonic() + 300
            size = len(json.dumps(result).encode())
            if self.bytes + size <= 16 * 1024 * 1024:
                entry.size = size
                self.bytes += size
            else:
                entry.future = asyncio.get_running_loop().create_future()
                entry.future.set_result(exec_failure("REPLAY_UNAVAILABLE", "Request already executed; cached output is unavailable"))
            return result

        task = asyncio.create_task(execute_and_cache())
        entry = _CachedExec(fingerprint, task)
        self.entries[key] = entry
        return await asyncio.shield(task)


# 所有 UIN 共用同一插件进程的去重记录。
exec_dedup = ExecDedup()
