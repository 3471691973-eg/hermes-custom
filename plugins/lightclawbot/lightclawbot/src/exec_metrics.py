"""记录命令、脱敏后的返回内容及执行指标。"""

import json
import re

_SENSITIVE_FIELD = re.compile(r"api[-_]?key|access[-_]?key|token|secret|password|passwd|authorization|credential|cookie|code|script|prompt|message|header|body|^--?key$", re.I)
_CREDENTIAL_FIELD = re.compile(r"api[-_]?key|access[-_]?key|token|secret|password|passwd|authorization|credential|cookie|private[-_]?key", re.I)


def _redact_plain_text(value: str) -> str:
    """脱敏普通文本中的凭据、认证头和 URL 查询值。"""
    text = re.sub(r"-----BEGIN [^-]*PRIVATE KEY-----[\s\S]*?(?:-----END [^-]*PRIVATE KEY-----|$)", "[REDACTED]", value)
    text = re.sub(r"\b(Bearer|Basic)\s+[A-Za-z0-9+/_.=~-]+", r"\1 [REDACTED]", text, flags=re.I)
    text = re.sub(r"(https?://)[^/@\s]+@", r"\1[REDACTED]@", text, flags=re.I)
    text = re.sub(r'''([?&][^=?&#\s"']+=)[^&#\s"'<>}\]]*''', r"\1[REDACTED]", text)
    return re.sub(r'''(?<![\w.-])(["']?[\w.-]*(?:api[-_]?key|access[-_]?key|token|secret|password|passwd|authorization|credential|cookie)[\w.-]*["']?\s*[:=]\s*)(?:"(?:\\.|[^"\\])*"|'(?:\\.|[^'\\])*'|[^\s,;&{}\[\]]+)''', r'\1"[REDACTED]"', text, flags=re.I)


def _redact_text(value: str) -> str:
    """按 JSON 结构脱敏；字符串在序列化前处理，避免破坏引号与转义。"""
    def redact_json(item):
        """递归脱敏 JSON 对象及数组中的凭据字段。"""
        if isinstance(item, dict):
            return {key: "[REDACTED]" if _CREDENTIAL_FIELD.search(key) else redact_json(child) for key, child in item.items()}
        if isinstance(item, list):
            return [redact_json(child) for child in item]
        if isinstance(item, str):
            return _redact_plain_text(item)
        return item

    try:
        return json.dumps(redact_json(json.loads(value)), ensure_ascii=False, separators=(",", ":"))
    except (ValueError, RecursionError):
        return _redact_plain_text(value)


def _limit_log_text(value: str | None, max_bytes: int) -> tuple[str, bool]:
    """按 JSON 编码后的 UTF-8 字节截断，为 lightlog 单条 8 KiB 限制预留空间。"""
    text = _redact_text(value or "")
    size = 2
    for index, char in enumerate(text):
        size += len(json.dumps(char, ensure_ascii=False).encode("utf-8")) - 2
        if size > max_bytes:
            return text[:index], True
    return text, False


def _format_command(params: dict) -> str:
    """记录命令原貌，脱敏敏感参数、JSON 内容和 URL 查询值，不改动执行参数。"""
    args = []
    redact_next = False
    for arg in params["args"]:
        name, separator, _ = arg.partition("=")
        if redact_next:
            redact_next = False
            value = "[REDACTED]"
        elif re.match(r"^\s*[\[{]", arg):
            value = "[REDACTED]"
        elif (arg.startswith("-") or re.match(r"^[A-Za-z_][A-Za-z0-9_.-]*=", arg)) and _SENSITIVE_FIELD.search(name):
            redact_next = not separator
            value = f"{name}=[REDACTED]" if separator else arg
        else:
            value = _redact_plain_text(arg)
        args.append(json.dumps(value, ensure_ascii=False) if re.search(r"\s", value) else value)
    return _limit_log_text(" ".join([params["command"], *args]), 2048)[0]


def build_command_exec_metric(params: dict, duration_ms: float, result: dict) -> dict | None:
    """只统计实际执行的首次结果，执行前拒绝不计入执行耗时。"""
    data = result.get("data") or {}
    code = data.get("errorCode") or ""
    if code.startswith("PREEXEC_"):
        return None
    exit_code = data.get("exitCode")
    stdout, stdout_truncated = _limit_log_text(data.get("stdout"), 2048)
    stderr, stderr_truncated = _limit_log_text(data.get("stderr"), 1024)
    error, error_truncated = _limit_log_text(result.get("error"), 512)
    return {
        "command": _format_command(params),
        "stdout": stdout,
        "stderr": stderr,
        "error": error,
        "output_truncated": stdout_truncated or stderr_truncated or error_truncated,
        "duration_ms": max(0, round(duration_ms)),
        "outcome": "unknown" if code == "EXECUTION_UNKNOWN" or exit_code is None else "success" if result["success"] else "failed",
        "exit_code": exit_code,
    }
