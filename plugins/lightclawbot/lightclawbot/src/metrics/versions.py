"""指标版本信息：只做诊断展示，不参与命令执行或兼容性判断。"""

from functools import lru_cache
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path
import re


@lru_cache(maxsize=1)
def get_metric_versions() -> dict[str, str]:
    """缓存实际插件清单与 Hermes 包版本，解压安装不依赖插件的 pip 元数据。"""
    plugin_version = "unknown"
    try:
        manifest = Path(__file__).resolve().parents[2] / "plugin.yaml"
        match = re.search(r'''^version:\s*["']?([^\s"'#]+)''', manifest.read_text(), re.M)
        if match:
            plugin_version = match.group(1)
    except (OSError, UnicodeError):
        pass  # 清单读取失败不能影响命令或指标上报。

    try:
        runtime_version = version("hermes-agent")
    except (PackageNotFoundError, OSError, ValueError):
        runtime_version = "unknown"
    return {"plugin_version": plugin_version, "runtime_version": runtime_version}
