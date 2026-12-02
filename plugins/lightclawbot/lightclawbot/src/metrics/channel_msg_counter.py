"""
LightClaw— 各通道入站消息数量统计器
"""

from __future__ import annotations

import asyncio
import logging
import time
from typing import Callable, Dict, Optional, Tuple

from .reporter import report_metrics_batch
from .versions import get_metric_versions

logger = logging.getLogger(__name__)

RUNTIME = "hermes"


def now_iso() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


def today_date_string() -> str:
    """返回当前日期字符串（YYYY-MM-DD 格式）"""
    return time.strftime("%Y-%m-%d", time.localtime())


class ChannelMsgCounter:
    """各通道入站消息数量统计器，按 platform 维度上报 metric.message_stats。"""

    def __init__(
        self,
        *,
        instance_id_fn: Callable[[], str],
        api_base_url_fn: Callable[[], str],
        get_sessions: Callable[[], Dict[str, object]],
        get_aiohttp_session: Callable[[], object],
        get_consent_agreed: Callable[[], bool],
    ) -> None:
        self._instance_id_fn = instance_id_fn
        self._api_base_url_fn = api_base_url_fn
        self._get_sessions = get_sessions
        self._get_aiohttp_session = get_aiohttp_session
        self._get_consent_agreed = get_consent_agreed

    # ------------------------------------------------------------------
    # 计数入口（由 pre_gateway_dispatch hook 调用）
    # ------------------------------------------------------------------

    def record(self, platform: str) -> None:
        """记录一条入站消息。"""
        if not platform:
            return
        logger.info("[channel_msg_counter] record called: platform=%s", platform)
        asyncio.create_task(self.report_one(platform))

    # ------------------------------------------------------------------
    # 内部：单条消息上报
    # ------------------------------------------------------------------

    async def report_one(self, platform: str) -> None:
        """构造单条 metric.message_stats item 并上报"""
        target = self.pick_authorized_uin()
        if target is None:
            logger.info(
                "[channel_msg_counter] no authorized uin (sessions=%s), skip report: platform=%s",
                list(self._get_sessions().keys()), platform,
            )
            return

        uin, api_key = target
        instance_id = self._instance_id_fn() or "unknown"
        api_base_url = self._api_base_url_fn()
        if not api_base_url:
            logger.info(
                "[channel_msg_counter] api_base_url not ready (instance_id=%s), skip report: platform=%s",
                instance_id, platform,
            )
            return

        item = {
            "type": "metric.message_stats",
            "instance_id": instance_id,
            "runtime": RUNTIME,
            **get_metric_versions(),
            "uin": uin,
            "timestamp": now_iso(),
            "channel": platform,
            "date": today_date_string(),
        }
        aiohttp_session = self._get_aiohttp_session()
        ok = await report_metrics_batch(api_base_url, aiohttp_session, [item], api_key)
        if ok:
            logger.info(
                "[channel_msg_counter] reported: channel=%s, uin=%s",
                platform, uin,
            )
        else:
            logger.warning(
                "[channel_msg_counter] report failed: channel=%s", platform
            )

    def pick_authorized_uin(self) -> Optional[Tuple[str, str]]:
        """挑选任一持有 api_key 的 uin，用于挂载进程级指标上报。"""
        for uin, sess in dict(self._get_sessions()).items():
            api_key = getattr(sess, "api_key", "")
            if api_key:
                return uin, api_key
        return None
