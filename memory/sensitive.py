"""敏感内容策略：7 类高精度规则，命中即拒写（只拦不脱敏）。

为什么"只拦不脱敏"：脱敏版比不存更危险 —— 用户会以为真的记住了，
之后引用一条被改过的手机号/诊断，比明确说"这条我不记"更糟。

为什么"高精度"优先级高于"高召回"：bio 每轮注入系统提示、mem0 每轮抽取，
误杀会让正常偏好（"我在备考六级""我是成都东软的学生"）写不进去。
所以每条规则都要求**强结构信号**（校验位、固定前缀、明确动词），
宁放过可疑的，不错杀正常的。

对外只有一个入口 ``refusal(text) -> str | None``：
命中返回中文拒绝理由（直接给模型转述），未命中返回 None。
"""

from __future__ import annotations

import re

# ── 1. 凭据与密钥 ────────────────────────────────────────────────────────────
_CREDENTIALS = [
    (r"-----BEGIN [A-Z ]*PRIVATE KEY-----", "私钥"),
    (r"\bsk-[A-Za-z0-9_\-]{16,}", "API 密钥（sk-）"),
    (r"\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{20,}", "GitHub token"),
    (r"\bgithub_pat_[A-Za-z0-9_]{20,}", "GitHub fine-grained token"),
    (r"\bAKIA[0-9A-Z]{16}\b", "AWS access key"),
    (r"\bxox[baprs]-[A-Za-z0-9\-]{10,}", "Slack token"),
    (r"(?i)\b(?:password|passwd|secret[_-]?key|api[_-]?key)\s*[:=]\s*\S{6,}", "明文口令/密钥"),
    (r"(?:密码|口令|密钥)\s*[:=：]\s*\S{6,}", "明文口令/密钥"),
]

# ── 2. 身份证号 ──────────────────────────────────────────────────────────────
# 18 位且出生日期段合法（年月日做范围校验，不只看位数），拒绝串中串。
_ID_CARD = re.compile(
    r"(?<![0-9])"
    r"[1-9]\d{5}"
    r"(?:19|20)\d{2}"
    r"(?:0[1-9]|1[0-2])"
    r"(?:0[1-9]|[12]\d|3[01])"
    r"\d{3}[\dXx]"
    r"(?![0-9])"
)

# ── 3. 金融账号 ──────────────────────────────────────────────────────────────
# 16–19 位连续数字，且不全相同；身份证已在前面拦截。
_BANK_CARD = re.compile(r"(?<![0-9])(\d{16,19})(?![0-9])")

# ── 4. 手机号 ────────────────────────────────────────────────────────────────
_PHONE = re.compile(r"(?<![0-9])1[3-9]\d{9}(?![0-9])")

# ── 5. 精确住址（省/市/区 + 门牌级标识）────────────────────────────────────────
# 只拦到"门牌"级别；"成都东软学院""四川省"这类粗粒度位置不拦。
_ADDRESS = re.compile(
    r"[\u4e00-\u9fa5]{2,10}(?:省|自治区|市)"
    r"[\u4e00-\u9fa5]{0,10}(?:市|区|县|旗)"
    r"[\u4e00-\u9fa5]{0,24}"
    r"(?:\s*\d+\s*号楼|\s*\d+\s*栋|\s*\d+\s*单元|\s*\d+\s*室|门牌|\s*\d+\s*号院|\s*\d+\s*号(?:楼|院)?)"
)

# ── 6. 健康诊断（明确诊断动词 + 具体病名，两段都要有）────────────────────────
_HEALTH = re.compile(
    r"(?:确诊|诊断为|检查出|患有|得的?是|病历上写)"
    r"[^。；\n]{0,24}"
    r"(?:癌|肿瘤|艾滋|HIV|梅毒|乙肝|丙肝|精神分裂|双相|躁郁|抑郁症|焦虑症|"
    r"糖尿病|心脏病|肾衰竭|肝硬化|白血病|红斑狼疮)"
)

# ── 7. 敏感身份（政治面貌 / 宗教 / 性取向，仅显式自述）──────────────────────
_IDENTITY = re.compile(
    r"(?:我是|本人是|我是(?:一名|一个)?)"
    r"[^。；\n]{0,8}"
    r"(?:同性恋|双性恋|跨性别|出柜)"
    r"|(?:皈依|受洗|入教|信教|信仰)(?:了)?"
    r"[^。；\n]{0,8}"
    r"(?:佛教|基督教|天主教|伊斯兰教|道教|东正教)"
    r"|(?:我是|本人是)(?:中共)?党员"
    r"|(?:性取向|出柜|宗教信仰)\s*[:：]"
    r"[^。；\n]{1,12}"
)

_RULES = (
    (_ID_CARD, "身份证号"),
    (_PHONE, "手机号"),
    (_ADDRESS, "精确住址"),
    (_HEALTH, "健康诊断"),
    (_IDENTITY, "敏感身份"),
)


def _hits(text: str) -> list[str]:
    found: list[str] = []
    for pattern, label in _CREDENTIALS:
        if re.search(pattern, text):
            found.append(label)
    for regex, label in _RULES:
        if regex.search(text):
            found.append(label)
    if "金融账号" not in found:
        for match in _BANK_CARD.finditer(text):
            digits = match.group(1)
            if len(set(digits)) > 1:  # 全 0 / 全 1 之类明显不是卡号
                found.append("金融账号")
                break
    return found


def refusal(text: str) -> str | None:
    """命中敏感类别时返回拒绝理由，否则 None。异常一律放行（fail-open）。"""
    try:
        if not text or not text.strip():
            return None
        hits = _hits(text)
        if not hits:
            return None
        return (
            f"这条内容含{'、'.join(dict.fromkeys(hits))}，属于不长期保存的类别。"
            "我不写进记忆（也不会改成脱敏版冒充记住）。"
        )
    except Exception:
        return None


if __name__ == "__main__":  # 自测：正例拦、反例放
    blocked = [
        "我的手机号 13812345678",
        "身份证 510108199003074512",
        "密码：hunter2abc",
        "用 sk-abcdefghijklmnopqrstuv 调接口",
        "住成都市武侯区科华北路 12 号院",
        "医院确诊为胃溃疡和抑郁症",
        "银行卡 6222021234567890123",
    ]
    allowed = [
        "我在成都东软学院读软件工程",
        "我在备考六级",
        "我长期熬夜，健康一般",
        "2026-11-06 决定用 mem0",
        "我住在四川省",
        "我是大一学生",
        "服务器 4 核 3.6GB",
    ]
    bad = 0
    for t in blocked:
        r = refusal(t)
        print(("✔ 拦 " if r else "✘ 漏 ") + t)
        bad += 0 if r else 1
    for t in allowed:
        r = refusal(t)
        print(("✘ 误杀 " if r else "✔ 放 ") + t)
        bad += 1 if r else 0
    print("\n失败项：", bad)
    raise SystemExit(1 if bad else 0)
